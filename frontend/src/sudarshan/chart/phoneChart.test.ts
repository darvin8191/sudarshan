/**
 * The phone chart's host, with the real chart engine and the real live-bar
 * pipeline. Only canvas painting, the network (history, quotes, the
 * market-data socket) and the market calendar's source are replaced.
 */
import { type Bar, SessionCalendar } from 'openalgo-charts'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ChartStateView } from '@/lib/trading/chartState'
import type { LiveStatus } from '@/lib/trading/liveStatus'

const mocks = vi.hoisted(() => ({
  calendar: null as unknown,
  /** The calendar asked for with a contract's own stop (review M3), when a test sets one. */
  stopped: null as unknown,
  previousClose: vi.fn(async (..._args: unknown[]) => null as number | null),
}))

vi.mock('@/lib/trading/sessionHours', () => ({
  applySessionHours: () => {},
  sessionCalendar: () => null,
  sessionCalendarFor: async (_exchange: string, _key: string, stopsAt?: number | null) =>
    stopsAt ? (mocks.stopped ?? mocks.calendar) : mocks.calendar,
}))
vi.mock('@/lib/trading/previousClose', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/trading/previousClose')>()),
  previousClose: mocks.previousClose,
}))

import { resetInstrumentSessions } from '@/lib/trading/instrumentSession'
import { PROBE_TIMEOUT_MS } from '@/lib/trading/liveTicks'
import { PhoneChart, type PhoneTick, QUOTE_FALLBACK_MS, WAKE_RECONNECT_MS } from './phoneChart'

/** UTC seconds for a time of day in India on Tuesday 20 October 2026, a trading day. */
const ist = (h: number, mi: number, s = 0) => Date.UTC(2026, 9, 20, h, mi, s) / 1000 - 19_800

const nse = () =>
  new SessionCalendar({
    timezone: 'Asia/Kolkata',
    sessions: ['0915-1530:23456'],
    exceptions: { '2026-10-21': [] },
  })

/** Five-minute bars from the open to the one forming at ten. */
const fiveMinuteBars = (): Bar[] =>
  Array.from({ length: 10 }, (_, i) => {
    const close = 100 + i
    return {
      time: ist(9, 15 + i * 5),
      open: close - 0.5,
      high: close + 1,
      low: close - 1,
      close,
      volume: 1000 + i,
    }
  })

class FakeSocket {
  static all: FakeSocket[] = []
  readyState = 0
  sent: Array<Record<string, unknown>> = []
  onopen: (() => void) | null = null
  onclose: (() => void) | null = null
  onerror: (() => void) | null = null
  onmessage: ((event: { data: string }) => void) | null = null
  constructor(readonly url: string) {
    FakeSocket.all.push(this)
  }
  send(data: string) {
    this.sent.push(JSON.parse(data))
  }
  close() {
    if (this.readyState === 3) return
    this.readyState = 3
    this.onclose?.()
  }
  /** The proxy accepts the connection and the key. */
  accept() {
    this.readyState = 1
    this.onopen?.()
    this.receive({ type: 'auth', status: 'success' })
  }
  /** The connection drops from the far end. */
  drop() {
    this.readyState = 3
    this.onclose?.()
  }
  receive(message: Record<string, unknown>) {
    this.onmessage?.({ data: JSON.stringify(message) })
  }
  subscriptions() {
    return this.sent.filter((m) => m.action === 'subscribe')
  }
  pings() {
    return this.sent.filter((m) => m.action === 'ping')
  }
  /** The proxy answers the last ping, its clock `aheadMs` ahead of the phone's. */
  pong(aheadMs = 0) {
    const ping = this.pings().at(-1)
    if (!ping) throw new Error('no ping to answer')
    this.receive({
      type: 'pong',
      status: 'success',
      server_timestamp: Date.now() + aheadMs,
      client_timestamp: ping.timestamp,
      _pingId: ping._pingId,
    })
  }
}

const latestSocket = () => FakeSocket.all[FakeSocket.all.length - 1]

type Reply = { status?: string; data?: unknown; message?: string }
let historyReply: (body: Record<string, unknown>) => Reply | 'fail'
let quoteReply: (body: Record<string, unknown>) => Reply
/** SUDARSHAN: the instrument's own session facts (GET /sudarshan/session/instrument). */
let factsReply: (query: URLSearchParams) => Reply
const calls: Array<{ path: string; body: Record<string, unknown> }> = []

function respond(reply: Reply | 'fail') {
  if (reply === 'fail') return { ok: false, status: 500, json: async () => ({}) }
  return { ok: true, status: 200, json: async () => reply }
}

let visibility: 'visible' | 'hidden' = 'visible'
function setVisibility(state: 'visible' | 'hidden') {
  visibility = state
  document.dispatchEvent(new Event('visibilitychange'))
}

interface Heard {
  ticks: PhoneTick[]
  prevClose: number[]
  statuses: LiveStatus[]
  loads: ChartStateView[]
  closes: Array<number | null>
}

const charts: PhoneChart[] = []

function mount(): { chart: PhoneChart; heard: Heard; container: HTMLDivElement } {
  const heard: Heard = { ticks: [], prevClose: [], statuses: [], loads: [], closes: [] }
  const container = document.createElement('div')
  Object.defineProperty(container, 'clientWidth', { configurable: true, value: 390 })
  Object.defineProperty(container, 'clientHeight', { configurable: true, value: 520 })
  document.body.appendChild(container)
  const chart = new PhoneChart({
    container,
    apiKey: 'test-key',
    wsUrl: 'ws://test.invalid',
    appMode: 'live',
    callbacks: {
      onTick: (tick) => heard.ticks.push(tick),
      onPrevClose: (value) => heard.prevClose.push(value),
      onStatus: (status) => heard.statuses.push(status),
      onLoad: (state) => heard.loads.push(state),
      onSessionClose: (at) => heard.closes.push(at),
    },
  })
  charts.push(chart)
  return { chart, heard, container }
}

const internals = (chart: PhoneChart) =>
  chart as unknown as {
    bars: Bar[]
    volume: unknown
    interval: string
    chart: { axisChromeOptions(): { barCountdown?: boolean } }
  }
const countdown = (chart: PhoneChart) => internals(chart).chart.axisChromeOptions().barCountdown

const lastLine = (heard: Heard) => heard.statuses.at(-1)?.line

/** A depth frame as the proxy forwards it, with the day's volume beside the book. */
const depthFrame = (
  symbol: string,
  exchange: string,
  ltp: number,
  at: number,
  volume?: number,
  /** The exchange's time of the last trade, as the complete feed sends it (UTC seconds). */
  tradeAt?: number
) => ({
  type: 'market_data',
  symbol,
  exchange,
  mode: 3,
  data: {
    ltp,
    timestamp: Math.round(at * 1000),
    depth: { buy: [{ price: ltp - 0.05, quantity: 65 }], sell: [{ price: ltp, quantity: 65 }] },
    ...(volume === undefined ? {} : { volume }),
    ...(tradeAt === undefined ? {} : { last_trade_time: Math.round(tradeAt * 1000) }),
  },
})

beforeEach(() => {
  vi.useFakeTimers({ now: ist(10, 0, 30) * 1000 })
  FakeSocket.all = []
  calls.length = 0
  visibility = 'visible'
  mocks.calendar = nse()
  mocks.stopped = null
  mocks.previousClose.mockReset()
  mocks.previousClose.mockResolvedValue(null)
  Object.defineProperty(document, 'visibilityState', {
    configurable: true,
    get: () => visibility,
  })
  historyReply = () => ({
    status: 'success',
    data: fiveMinuteBars().map((bar) => ({ ...bar, timestamp: bar.time })),
  })
  quoteReply = () => ({ status: 'success', data: { ltp: 109.4, prev_close: 98.5, volume: 12_000 } })
  factsReply = () => ({
    status: 'success',
    data: { day: '2026-10-20', stops_at: null, closing: null },
  })
  resetInstrumentSessions()
  vi.stubGlobal('WebSocket', FakeSocket)
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: { body?: string }) => {
      if (String(url).startsWith('/sudarshan/session/instrument?'))
        return respond(factsReply(new URL(String(url), 'http://test.invalid').searchParams))
      const body = JSON.parse(init?.body ?? '{}') as Record<string, unknown>
      const path = String(url).replace(/^.*\/api\/v1\//, '')
      calls.push({ path, body })
      if (path === 'history') return respond(historyReply(body))
      if (path === 'quotes') return respond(quoteReply(body))
      return respond({ status: 'error', message: 'not here' })
    })
  )
  const context = new Proxy(
    {
      measureText: (text: string) => ({ width: text.length * 7 }),
      createLinearGradient: () => ({ addColorStop() {} }),
      getImageData: () => ({ data: new Uint8ClampedArray([0, 0, 0, 255]) }),
    },
    { get: (target, key) => target[key as keyof typeof target] ?? (() => {}) }
  )
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
    context as unknown as CanvasRenderingContext2D
  )
})

afterEach(() => {
  for (const chart of charts.splice(0)) chart.destroy()
  document.body.innerHTML = ''
  vi.clearAllTimers()
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  Reflect.deleteProperty(document, 'visibilityState')
})

describe('opening an instrument', () => {
  it('draws history, shows its last price, and subscribes to the book', async () => {
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    expect(heard.loads[0]).toMatchObject({ kind: 'loading', symbol: 'SBIN', interval: '5m' })
    expect(heard.loads.at(-1)).toMatchObject({ kind: 'ready' })
    expect(internals(chart).bars).toHaveLength(10)
    expect(internals(chart).volume).not.toBeNull()
    // The last close stands in until the first tick, marked as not from the stream.
    expect(heard.ticks[0]).toMatchObject({ ltp: 109, polled: true })
    const history = calls.find((call) => call.path === 'history')
    expect(history?.body).toMatchObject({ symbol: 'SBIN', exchange: 'NSE', interval: '5m' })

    latestSocket().accept()
    expect(latestSocket().subscriptions()).toEqual([
      expect.objectContaining({ symbol: 'SBIN', exchange: 'NSE', mode: 3 }),
    ])
  })

  it('subscribes an index to its last price only, with no volume pane', async () => {
    const { chart } = mount()
    await chart.load('NIFTY', 'NSE_INDEX', '1D')
    expect(internals(chart).interval).toBe('D')
    expect(internals(chart).volume).toBeNull()
    latestSocket().accept()
    expect(latestSocket().subscriptions()).toEqual([
      expect.objectContaining({ symbol: 'NIFTY', exchange: 'NSE_INDEX', mode: 1 }),
    ])
  })

  it("takes the previous close from the quote when it is the previous session's", async () => {
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    expect(heard.prevClose).toEqual([98.5])
    expect(mocks.previousClose).not.toHaveBeenCalled()
    // The quote's price is newer than the last bar's close, so the header takes it.
    expect(heard.ticks.at(-1)).toMatchObject({ ltp: 109.4, polled: true })
  })

  it("asks daily history when the quote's previous close is today's price", async () => {
    quoteReply = () => ({ status: 'success', data: { ltp: 109.4, prev_close: 109.4 } })
    mocks.previousClose.mockResolvedValue(97.25)
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    expect(mocks.previousClose).toHaveBeenCalledWith('test-key', 'SBIN', 'NSE', true)
    expect(heard.prevClose).toEqual([97.25])
  })

  it('says why history did not load, in words, and keeps the price streaming', async () => {
    historyReply = () => 'fail'
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    const failed = heard.loads.at(-1)
    expect(failed).toMatchObject({ kind: 'error', symbol: 'SBIN', interval: '5m' })
    expect(failed?.message).not.toMatch(/\d{3}|history request|api/i)
    latestSocket().accept()
    expect(latestSocket().subscriptions()).toHaveLength(1)
  })

  it('shows the first candle a tick forms when history had none', async () => {
    historyReply = () => ({ status: 'success', data: [] })
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    expect(heard.loads.at(-1)).toMatchObject({ kind: 'empty' })
    latestSocket().accept()
    latestSocket().receive(depthFrame('SBIN', 'NSE', 101, ist(10, 0, 31)))
    expect(heard.loads.at(-1)).toMatchObject({ kind: 'ready' })
    expect(internals(chart).bars.at(-1)).toMatchObject({ time: ist(10, 0), close: 101 })
  })
})

describe('real-time', () => {
  it('moves the forming candle and its volume on every tick, and says Real-time', async () => {
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    const socket = latestSocket()
    socket.accept()
    socket.receive(depthFrame('SBIN', 'NSE', 110.5, ist(10, 0, 31), 50_000))
    socket.receive(depthFrame('SBIN', 'NSE', 111, ist(10, 0, 32), 50_400))
    expect(heard.ticks.at(-1)).toMatchObject({ ltp: 111, polled: false, time: ist(10, 0, 32) })
    expect(lastLine(heard)).toEqual({ kind: 'live' })
    const forming = internals(chart).bars.at(-1)
    expect(forming).toMatchObject({ time: ist(10, 0), close: 111, high: 111 })
    // The day's count moved by 400 between the two frames.
    expect(forming?.volume).toBe(1009 + 400)
  })

  it('opens the next candle on the clock, flat at the last price, with no tick', async () => {
    vi.setSystemTime(ist(10, 4, 50) * 1000)
    const { chart } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    latestSocket().accept()
    latestSocket().receive(depthFrame('SBIN', 'NSE', 110.5, ist(10, 4, 51)))
    await vi.advanceTimersByTimeAsync(9_000)
    expect(internals(chart).bars.at(-1)?.time).toBe(ist(10, 0))
    await vi.advanceTimersByTimeAsync(1_200)
    expect(internals(chart).bars.at(-1)).toMatchObject({
      time: ist(10, 5),
      open: 110.5,
      high: 110.5,
      low: 110.5,
      close: 110.5,
      volume: 0,
    })
  })

  it('gives a late trade to the bar it belongs to, and the first trade after the boundary opens the next', async () => {
    vi.setSystemTime(ist(10, 4, 50) * 1000)
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    const socket = latestSocket()
    socket.accept()
    socket.receive(depthFrame('SBIN', 'NSE', 110.5, ist(10, 4, 51), 50_000, ist(10, 4, 51)))
    await vi.advanceTimersByTimeAsync(10_200) // 10:05:00.2: the clock has opened 10:05
    expect(internals(chart).bars.at(-1)).toMatchObject({ time: ist(10, 5), close: 110.5 })
    // The last trade of 10:00 to 10:05, at 10:04:59.7, arrives after the boundary.
    socket.receive(depthFrame('SBIN', 'NSE', 110.8, ist(10, 5, 0.4), 50_300, ist(10, 4, 59.7)))
    // The book moves again with no trade: still the same last trade.
    socket.receive(depthFrame('SBIN', 'NSE', 110.8, ist(10, 5, 0.6), 50_300, ist(10, 4, 59.7)))
    const [closed, forming] = internals(chart).bars.slice(-2)
    expect(closed).toMatchObject({ time: ist(10, 0), close: 110.8, volume: 1_009 + 300 })
    expect(forming).toEqual({
      time: ist(10, 5),
      open: 110.8,
      high: 110.8,
      low: 110.8,
      close: 110.8,
      volume: 0,
    })
    // The first trade of 10:05 is its open; one bar for the bucket, where it belongs.
    socket.receive(depthFrame('SBIN', 'NSE', 111, ist(10, 5, 1.1), 50_450, ist(10, 5, 1)))
    const bars = internals(chart).bars
    expect(bars.at(-1)).toMatchObject({ time: ist(10, 5), open: 111, close: 111, volume: 150 })
    expect(bars.filter((b) => b.time === ist(10, 5))).toHaveLength(1)
    expect(heard.ticks.at(-1)).toMatchObject({ ltp: 111, tradeTime: ist(10, 5, 1) })
  })

  it('says Reconnecting when the stream drops, then Delayed with quotes, never Real-time', async () => {
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    latestSocket().accept()
    latestSocket().receive(depthFrame('SBIN', 'NSE', 110.5, ist(10, 0, 31)))
    expect(lastLine(heard)).toEqual({ kind: 'live' })

    const dropped = heard.statuses.length
    latestSocket().drop()
    expect(lastLine(heard)).toMatchObject({ kind: 'connecting', again: true })
    await vi.advanceTimersByTimeAsync(QUOTE_FALLBACK_MS)
    expect(heard.ticks.at(-1)).toMatchObject({ ltp: 109.4, polled: true })
    expect(lastLine(heard)).toMatchObject({ kind: 'polling', stale: false })
    // A quote fills the gap; it is never called real-time.
    expect(heard.statuses.slice(dropped).map((s) => s.line.kind)).not.toContain('live')
  })

  it('replaces a socket that does not answer when the phone wakes, saying Reconnecting meanwhile', async () => {
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    const first = latestSocket()
    first.accept()
    first.receive(depthFrame('SBIN', 'NSE', 110.5, ist(10, 0, 30)))

    setVisibility('hidden')
    await vi.advanceTimersByTimeAsync(WAKE_RECONNECT_MS + 1000)
    const pings = first.pings().length
    setVisibility('visible')
    // Asked at once, and shown as reconnecting while the answer is awaited.
    expect(first.pings()).toHaveLength(pings + 1)
    expect(lastLine(heard)).toMatchObject({ kind: 'connecting', again: true })
    expect(latestSocket()).toBe(first)
    await vi.advanceTimersByTimeAsync(PROBE_TIMEOUT_MS)
    const second = latestSocket()
    expect(second).not.toBe(first)
    expect(first.readyState).toBe(3)
    second.accept()
    expect(second.subscriptions()).toEqual([
      expect.objectContaining({ symbol: 'SBIN', exchange: 'NSE', mode: 3 }),
    ])
    second.receive(depthFrame('SBIN', 'NSE', 110.75, ist(10, 0, 38)))
    expect(lastLine(heard)).toEqual({ kind: 'live' })
  })

  it('keeps a socket that answers when the phone wakes', async () => {
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    const socket = latestSocket()
    socket.accept()
    socket.receive(depthFrame('SBIN', 'NSE', 110.5, ist(10, 0, 30)))
    setVisibility('hidden')
    await vi.advanceTimersByTimeAsync(10_000)
    setVisibility('visible')
    await vi.advanceTimersByTimeAsync(150)
    socket.pong()
    await vi.advanceTimersByTimeAsync(PROBE_TIMEOUT_MS * 2)
    expect(FakeSocket.all).toEqual([socket])
    expect(socket.readyState).toBe(1)
    expect(lastLine(heard)).toEqual({ kind: 'live' })
  })

  it('keeps a socket that delivered while the page was hidden, without asking', async () => {
    const { chart } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    const socket = latestSocket()
    socket.accept()
    const pings = socket.pings().length
    setVisibility('hidden')
    await vi.advanceTimersByTimeAsync(8_000)
    socket.receive(depthFrame('SBIN', 'NSE', 110.5, ist(10, 0, 38)))
    await vi.advanceTimersByTimeAsync(2_000)
    setVisibility('visible')
    await vi.advanceTimersByTimeAsync(PROBE_TIMEOUT_MS * 2)
    expect(socket.pings()).toHaveLength(pings)
    expect(FakeSocket.all).toEqual([socket])
  })

  it('stops asking for quotes the moment the stream is back, before its first tick', async () => {
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    latestSocket().accept()
    latestSocket().drop()
    await vi.advanceTimersByTimeAsync(QUOTE_FALLBACK_MS)
    expect(lastLine(heard)).toMatchObject({ kind: 'polling' })
    // The client reconnects; the instrument is quiet, so no tick comes.
    await vi.advanceTimersByTimeAsync(2_000)
    latestSocket().accept()
    // The fallback itself is stopped, not left running as a no-op.
    expect((chart as unknown as { fallback: unknown }).fallback).toBeNull()
    const asked = calls.filter((call) => call.path === 'quotes').length
    await vi.advanceTimersByTimeAsync(QUOTE_FALLBACK_MS * 3)
    expect(calls.filter((call) => call.path === 'quotes')).toHaveLength(asked)
    expect(lastLine(heard)?.kind).not.toBe('polling')
  })

  it('drops a quote that answers after the stream is back', async () => {
    let answer: (() => void) | null = null
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    latestSocket().accept()
    latestSocket().drop()
    // The next quote is slow to answer.
    vi.mocked(fetch).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          answer = () =>
            resolve(
              respond({ status: 'success', data: { ltp: 90, volume: 1 } }) as unknown as Response
            )
        })
    )
    await vi.advanceTimersByTimeAsync(QUOTE_FALLBACK_MS)
    await vi.advanceTimersByTimeAsync(2_000)
    latestSocket().accept()
    latestSocket().receive(depthFrame('SBIN', 'NSE', 110.5, ist(10, 0, 37)))
    ;(answer as unknown as () => void)()
    await vi.advanceTimersByTimeAsync(0)
    expect(heard.ticks.at(-1)).toMatchObject({ ltp: 110.5, polled: false })
    expect(internals(chart).bars.at(-1)?.close).toBe(110.5)
    expect(lastLine(heard)).toEqual({ kind: 'live' })
  })

  it('opens candles by the server clock, not a phone clock running twenty seconds fast', async () => {
    // The phone reads 10:05:10; the exchange, 10:04:50.
    vi.setSystemTime((ist(10, 4, 50) + 20) * 1000)
    const { chart } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    const socket = latestSocket()
    socket.accept()
    socket.pong(-20_000)
    socket.receive(depthFrame('SBIN', 'NSE', 110.5, ist(10, 4, 50), 50_000, ist(10, 4, 50)))
    // 10:04:59 by the exchange: 10:00 is still forming.
    await vi.advanceTimersByTimeAsync(9_000)
    expect(internals(chart).bars.at(-1)?.time).toBe(ist(10, 0))
    await vi.advanceTimersByTimeAsync(2_000)
    expect(internals(chart).bars.at(-1)).toMatchObject({ time: ist(10, 5), close: 110.5 })
  })

  it('carries nothing a frame said across a reconnect', async () => {
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    latestSocket().accept()
    latestSocket().receive(depthFrame('SBIN', 'NSE', 110.5, ist(10, 0, 30), 50_000, ist(10, 0, 30)))
    expect(heard.ticks.at(-1)?.tradeTime).toBe(ist(10, 0, 30))
    latestSocket().drop()
    await vi.advanceTimersByTimeAsync(3_000)
    latestSocket().accept()
    // The first frame on the new connection says nothing of the last trade.
    latestSocket().receive(depthFrame('SBIN', 'NSE', 110.6, ist(10, 0, 34)))
    expect(heard.ticks.at(-1)).toMatchObject({ ltp: 110.6, tradeTime: null })
  })

  it('takes no previous close from a frame that carries the price as one', async () => {
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    const before = heard.prevClose.length
    latestSocket().accept()
    const frame = depthFrame('SBIN', 'NSE', 110.5, ist(10, 0, 31))
    latestSocket().receive({ ...frame, data: { ...frame.data, prev_close: 110.5 } })
    expect(heard.prevClose).toHaveLength(before)
    latestSocket().receive({ ...frame, data: { ...frame.data, prev_close: 98.5 } })
    expect(heard.prevClose.at(-1)).toBe(98.5)
  })

  it('keeps the stream it has after a short glance away', async () => {
    const { chart } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    latestSocket().accept()
    const before = FakeSocket.all.length
    setVisibility('hidden')
    await vi.advanceTimersByTimeAsync(2000)
    setVisibility('visible')
    expect(FakeSocket.all).toHaveLength(before)
  })

  it('says Market closed outside the session', async () => {
    vi.setSystemTime(ist(16, 0) * 1000)
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    latestSocket().accept()
    expect(lastLine(heard)).toEqual({ kind: 'closed' })
    expect(heard.statuses.at(-1)?.opensAt).toBe(ist(9, 15) + 2 * 86_400)
  })
})

describe('switching', () => {
  it('keeps the subscription, the feed state and the price across a timeframe change', async () => {
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    const socket = latestSocket()
    socket.accept()
    socket.receive(depthFrame('SBIN', 'NSE', 110.5, ist(10, 0, 30)))
    const sent = socket.sent.length
    const ticks = heard.ticks.length
    await chart.load('SBIN', 'NSE', '1m')
    await vi.advanceTimersByTimeAsync(0)
    expect(socket.sent.slice(sent)).toEqual([])
    expect(lastLine(heard)).toEqual({ kind: 'live' })
    // History's last close does not stand in for the streamed price.
    expect(heard.ticks.slice(ticks)).toEqual([])
    expect(calls.filter((call) => call.path === 'quotes')).toHaveLength(1)
  })

  it('moves the subscription to a new instrument', async () => {
    const { chart } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    const socket = latestSocket()
    socket.accept()
    const sent = socket.sent.length
    await chart.load('INFY', 'NSE', '5m')
    expect(socket.sent.slice(sent)).toEqual([
      expect.objectContaining({ action: 'unsubscribe', symbol: 'SBIN', exchange: 'NSE' }),
      expect.objectContaining({ action: 'subscribe', symbol: 'INFY', exchange: 'NSE', mode: 3 }),
    ])
  })
})

describe('the countdown to the bar close', () => {
  it('runs while the session is open, and moves each second without a tick', async () => {
    const { chart } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    latestSocket().accept()
    expect(countdown(chart)).toBe(true)
    const repaint = vi.spyOn(
      internals(chart).chart as never as { invalidate(): void },
      'invalidate'
    )
    await vi.advanceTimersByTimeAsync(3_000)
    expect(repaint.mock.calls.length).toBeGreaterThanOrEqual(3)
  })

  it('is not shown in a closed market, where no bar is coming', async () => {
    vi.setSystemTime(ist(16, 0) * 1000)
    const { chart } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    expect(countdown(chart)).toBe(false)
  })

  it('is not shown for a day bar, which closes with the session and not at midnight', async () => {
    const { chart } = mount()
    await chart.load('NIFTY', 'NSE_INDEX', '1D')
    await vi.advanceTimersByTimeAsync(0)
    latestSocket().accept()
    expect(countdown(chart)).toBe(false)
  })

  it('gives way to the session close when the last bar is cut short by it', async () => {
    vi.setSystemTime(ist(15, 14, 50) * 1000)
    historyReply = () => ({
      status: 'success',
      data: [9, 10, 11, 12, 13, 14].map((h) => ({ ...barAt(ist(h, 15)), timestamp: ist(h, 15) })),
    })
    const { chart, heard } = mount()
    await chart.load('SBIN', 'NSE', '1h')
    await vi.advanceTimersByTimeAsync(0)
    latestSocket().accept()
    expect(countdown(chart)).toBe(true)
    expect(heard.closes).toEqual([])
    // 15:15: the bar would run to 16:15; the session closes at 15:30.
    await vi.advanceTimersByTimeAsync(11_000)
    expect(internals(chart).bars.at(-1)?.time).toBe(ist(15, 15))
    expect(countdown(chart)).toBe(false)
    expect(heard.closes).toEqual([ist(15, 30)])
    await vi.advanceTimersByTimeAsync(15 * 60_000)
    expect(heard.closes).toEqual([ist(15, 30), null])
  })
})

const barAt = (time: number): Bar => ({
  time,
  open: 99,
  high: 101,
  low: 98,
  close: 100,
  volume: 10,
})

describe('the rest of its life', () => {
  it('redraws in the other mode with the same candles', async () => {
    const { chart } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    const bars = [...internals(chart).bars]
    chart.setAppMode('analyzer')
    expect(internals(chart).bars).toEqual(bars)
  })

  it('closes its socket when the page closes, and opens no other', async () => {
    const { chart } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    const socket = latestSocket()
    socket.accept()
    chart.destroy()
    expect(socket.readyState).toBe(3)
    await vi.advanceTimersByTimeAsync(30_000)
    expect(FakeSocket.all).toEqual([socket])
  })

  it('leaves nothing running once closed', async () => {
    const { chart } = mount()
    await chart.load('SBIN', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    latestSocket().accept()
    latestSocket().drop()
    chart.destroy()
    await vi.advanceTimersByTimeAsync(60_000)
    expect(vi.getTimerCount()).toBe(0)
  })
})

/**
 * SUDARSHAN review M1 and M2: from Thu 10 Dec 2026 a stock with futures prints
 * its closing auction after the cash close, and the server says when it may
 * (the instrument's facts). The print goes to the day's last candle.
 */
describe('the closing print after the cash close (review M1, M2)', () => {
  /** UTC seconds for a time of day in India on Thursday 10 December 2026. */
  const dec10 = (h: number, mi: number, s = 0) => Date.UTC(2026, 11, 10, h, mi, s) / 1000 - 19_800
  const lateBars = (): Bar[] =>
    Array.from({ length: 4 }, (_, i) => ({
      time: dec10(15, 10 + i * 5),
      open: 100,
      high: 100.75,
      low: 99.5,
      close: 100.25,
      volume: 5000,
    })).slice(1)

  it('takes the auction print into the 15:25 candle, opens none after it, and moves the header', async () => {
    vi.setSystemTime(dec10(15, 35) * 1000)
    historyReply = () => ({
      status: 'success',
      data: lateBars().map((bar) => ({ ...bar, timestamp: bar.time })),
    })
    factsReply = (query) => ({
      status: 'success',
      data: {
        day: '2026-12-10',
        stops_at: null,
        closing:
          query.get('symbol') === 'RELIANCE'
            ? { from: dec10(15, 30) * 1000, until: dec10(15, 45) * 1000 }
            : null,
      },
    })
    const { chart, heard } = mount()
    const socket = latestSocket()
    socket.accept()
    await chart.load('RELIANCE', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    socket.receive(depthFrame('RELIANCE', 'NSE', 100.5, dec10(15, 29, 59), 1_000_000))
    socket.receive(depthFrame('RELIANCE', 'NSE', 103.25, dec10(15, 39, 40), 1_250_000))
    const bars = internals(chart).bars
    expect(bars.at(-1)?.time).toBe(dec10(15, 25))
    expect(bars.at(-1)?.close).toBe(103.25)
    expect(bars.some((bar) => bar.time > dec10(15, 25))).toBe(false)
    expect(heard.ticks.at(-1)?.ltp).toBe(103.25)
  })

  it("closes an index's 15:25 candle at its last closing value, from the frames the proxy hands its LTP subscription (v0.25.0)", async () => {
    vi.setSystemTime(dec10(15, 29, 20) * 1000)
    historyReply = () => ({
      status: 'success',
      data: [15, 20, 25].map((mi) => ({
        time: dec10(15, mi),
        timestamp: dec10(15, mi),
        open: 25880,
        high: 25890,
        low: 25870,
        close: 25885.85,
      })),
    })
    factsReply = () => ({
      status: 'success',
      data: {
        day: '2026-12-10',
        stops_at: null,
        closing: { from: dec10(15, 30) * 1000, until: dec10(15, 45) * 1000 },
      },
    })
    const { chart, heard } = mount()
    const socket = latestSocket()
    socket.accept()
    await chart.load('NIFTY', 'NSE_INDEX', '5m')
    await vi.advanceTimersByTimeAsync(0)
    // Another screen follows NIFTY in Quote mode, and the proxy hands its frames to this LTP
    // subscription too: an index's day count in them is 0, and never rises.
    const frame = (ltp: number, at: number) => ({
      type: 'market_data',
      symbol: 'NIFTY',
      exchange: 'NSE_INDEX',
      mode: 1,
      data: {
        ltp,
        open: 25700,
        high: 25890,
        low: 25690,
        close: 25840,
        volume: 0,
        last_trade_quantity: 0,
        prev_close: 25840,
        last_trade_time: at * 1000,
        timestamp: at * 1000,
      },
    })
    socket.receive(frame(25886, dec10(15, 29, 30)))
    socket.receive(frame(25885.85, dec10(15, 29, 59)))
    vi.setSystemTime(dec10(15, 43, 0) * 1000)
    socket.receive(frame(25931, dec10(15, 43, 0)))
    vi.setSystemTime(dec10(15, 44, 49) * 1000)
    socket.receive(frame(25931.5, dec10(15, 44, 49)))
    const last = internals(chart).bars.at(-1)
    expect(last).toMatchObject({ time: dec10(15, 25), close: 25931.5, high: 25931.5 })
    expect(heard.ticks.at(-1)?.ltp).toBe(25931.5)
    // After 15:45 nothing changes it, and no candle opens after 15:30.
    vi.setSystemTime(dec10(15, 45, 20) * 1000)
    socket.receive(frame(25950, dec10(15, 45, 20)))
    socket.receive(frame(25960, dec10(15, 45, 50)))
    expect(internals(chart).bars.at(-1)).toEqual(last)
    expect(internals(chart).bars.some((bar) => bar.time > dec10(15, 25))).toBe(false)
  })

  it("closes the day's last candle at the closing value on a chart opened after it came, and again for another timeframe (v0.25.0)", async () => {
    vi.setSystemTime(dec10(16, 10) * 1000)
    // History's 15:25 candle ends at the 15:29 value; the quote is the closing value.
    historyReply = () => ({
      status: 'success',
      data: [15, 20, 25].map((mi) => ({
        time: dec10(15, mi),
        timestamp: dec10(15, mi),
        open: 25880,
        high: 25890,
        low: 25870,
        close: 25885.85,
      })),
    })
    quoteReply = () => ({ status: 'success', data: { ltp: 25931.5, prev_close: 25840 } })
    factsReply = (query) => ({
      status: 'success',
      data: {
        day: '2026-12-10',
        stops_at: null,
        closing:
          query.get('symbol') === 'NIFTY'
            ? { from: dec10(15, 30) * 1000, until: dec10(15, 45) * 1000 }
            : null,
      },
    })
    const { chart, heard } = mount()
    latestSocket().accept()
    await chart.load('NIFTY', 'NSE_INDEX', '5m')
    await vi.advanceTimersByTimeAsync(0)
    expect(heard.ticks.at(-1)?.ltp).toBe(25931.5)
    expect(internals(chart).bars.at(-1)).toMatchObject({
      time: dec10(15, 25),
      close: 25931.5,
      high: 25931.5,
    })
    expect(internals(chart).bars.some((bar) => bar.time > dec10(15, 25))).toBe(false)
    // Built again for another timeframe: the same instrument, no new quote, the same close.
    await chart.load('NIFTY', 'NSE_INDEX', '5m')
    await vi.advanceTimersByTimeAsync(0)
    expect(internals(chart).bars.at(-1)).toMatchObject({ time: dec10(15, 25), close: 25931.5 })
    // A share with no closing window keeps history's close, whatever its quote says.
    await chart.load('TCS', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    expect(internals(chart).bars.at(-1)).toMatchObject({ time: dec10(15, 25), close: 25885.85 })
  })

  it("calls an index's values after 15:30 its closing value and never says Real-time then (v0.25.0)", async () => {
    vi.setSystemTime(dec10(15, 29, 20) * 1000)
    factsReply = () => ({
      status: 'success',
      data: {
        day: '2026-12-10',
        stops_at: null,
        closing: { from: dec10(15, 30) * 1000, until: dec10(15, 45) * 1000 },
      },
    })
    const { chart, heard } = mount()
    latestSocket().accept()
    await chart.load('NIFTY', 'NSE_INDEX', '5m')
    await vi.advanceTimersByTimeAsync(0)
    const value = async (ltp: number, at: number) => {
      await vi.advanceTimersByTimeAsync(at * 1000 - Date.now())
      latestSocket().receive({
        type: 'market_data',
        symbol: 'NIFTY',
        exchange: 'NSE_INDEX',
        mode: 1,
        data: { ltp, last_trade_time: at * 1000, timestamp: at * 1000 },
      })
    }
    await value(25886, dec10(15, 29, 30))
    await value(25885.85, dec10(15, 29, 59))
    expect(lastLine(heard)).toEqual({ kind: 'live' })
    const before = heard.statuses.length
    // NSE's closing value, sent a few seconds apart: once read as trading, flipping the marker.
    await value(25931, dec10(15, 30, 40))
    await value(25931.2, dec10(15, 31, 0))
    await value(25931.5, dec10(15, 31, 20))
    const after = heard.statuses.slice(before).map((status) => status.line)
    expect(after.map((line) => line.kind)).not.toContain('live')
    expect(lastLine(heard)).toEqual({ kind: 'closed', closingAt: dec10(15, 31, 20) * 1000 })
  })

  it('leaves a stock without the window as it was: its trade after 15:30 moves no candle', async () => {
    vi.setSystemTime(dec10(15, 35) * 1000)
    historyReply = () => ({
      status: 'success',
      data: lateBars().map((bar) => ({ ...bar, timestamp: bar.time })),
    })
    const { chart } = mount()
    const socket = latestSocket()
    socket.accept()
    await chart.load('TCS', 'NSE', '5m')
    await vi.advanceTimersByTimeAsync(0)
    socket.receive(depthFrame('TCS', 'NSE', 100.5, dec10(15, 29, 59), 1_000_000))
    socket.receive(depthFrame('TCS', 'NSE', 103.25, dec10(15, 39, 40), 1_250_000))
    expect(internals(chart).bars.at(-1)?.close).toBe(100.5)
  })
})

/**
 * SUDARSHAN (v0.25.0): a chart of an index opened after its session (after midnight, the next
 * morning before the pre-open, a weekend, a holiday) when Upstox's history ends the session's
 * last candle at the 15:29 value. The server gives the last session's closing window until the
 * next pre-open begins, and the chart closes that candle with the closing value it shows, on
 * every timeframe, as it does the same evening with today's. From the pre-open on, nothing
 * changes an earlier day's candles.
 */
describe("the last session's closing value on a chart opened later (v0.25.0)", () => {
  /** UTC seconds of a time in India on a day of December 2026. */
  const dec = (day: number, h: number, mi: number, s = 0) =>
    Date.UTC(2026, 11, day, h, mi, s) / 1000 - 19_800
  /** Midnight in India of a UTC date (epoch ms), in UTC seconds. */
  const midnight = (utcMs: number) => utcMs / 1000 - 19_800
  const VALUE_1529 = 25_885.85
  const CLOSING = 25_931.5
  /** Each timeframe's last candle of the session on `day`, and the two before it. */
  const lastCandles: Record<string, (day: number) => number[]> = {
    '1m': (day) => [27, 28, 29].map((mi) => dec(day, 15, mi)),
    '5m': (day) => [15, 20, 25].map((mi) => dec(day, 15, mi)),
    '15m': (day) => [dec(day, 14, 45), dec(day, 15, 0), dec(day, 15, 15)],
    '1h': (day) => [dec(day, 13, 15), dec(day, 14, 15), dec(day, 15, 15)],
    D: (day) => [day - 2, day - 1, day].map((d) => dec(d, 0, 0)),
    // weeks from Monday and months, stamped at midnight in India: the last holds the session
    W: () => [Date.UTC(2026, 10, 23), Date.UTC(2026, 10, 30), Date.UTC(2026, 11, 7)].map(midnight),
    M: () => [Date.UTC(2026, 9, 1), Date.UTC(2026, 10, 1), Date.UTC(2026, 11, 1)].map(midnight),
  }
  /** History as Upstox gives it: the session's last candle closes at the 15:29 value. */
  const historyUntil = (day: number) => (body: Record<string, unknown>) => ({
    status: 'success',
    data: lastCandles[String(body.interval)](day).map((time) => ({
      time,
      timestamp: time,
      open: 25_870,
      high: 25_890,
      low: 25_860,
      close: VALUE_1529,
    })),
  })
  /** The server's facts for `day`: its own window, and the last session's while it holds. */
  const factsFor = (day: number, last: { day: number; holdsUntil: number } | null) => () => ({
    status: 'success',
    data: {
      day: `2026-12-${String(day).padStart(2, '0')}`,
      stops_at: null,
      closing: [12, 13, 25].includes(day)
        ? null
        : { from: dec(day, 15, 30) * 1000, until: dec(day, 15, 45) * 1000 },
      last_closing: last && {
        day: `2026-12-${String(last.day).padStart(2, '0')}`,
        from: dec(last.day, 15, 30) * 1000,
        until: dec(last.day, 15, 45) * 1000,
        holds_until: last.holdsUntil * 1000,
      },
    },
  })

  beforeEach(() => {
    quoteReply = () => ({ status: 'success', data: { ltp: CLOSING, prev_close: 25_840 } })
  })

  async function open(interval: string) {
    const view = mount()
    const socket = latestSocket()
    socket.accept()
    await view.chart.load('NIFTY', 'NSE_INDEX', interval)
    await vi.advanceTimersByTimeAsync(0)
    return { ...view, socket }
  }

  it.each([
    '1m',
    '5m',
    '15m',
    '1h',
    'D',
    'W',
    'M',
  ])("Fri 11 Dec 08:45, %s: Thursday's last candle closes at its closing value, and the marker says closed", async (interval) => {
    vi.setSystemTime(dec(11, 8, 45) * 1000)
    historyReply = historyUntil(10)
    factsReply = factsFor(11, { day: 10, holdsUntil: dec(11, 9, 0) })
    const { chart, heard } = await open(interval)
    const bars = internals(chart).bars
    const last = lastCandles[interval](10)[2]
    expect(bars.at(-1)).toMatchObject({ time: last, close: CLOSING, high: CLOSING })
    expect(bars.some((bar) => bar.time > last)).toBe(false)
    expect(heard.ticks.at(-1)?.ltp).toBe(CLOSING)
    expect(lastLine(heard)?.kind).toBe('closed') // never Real-time over the closing value
  })

  it("Sat 12 Dec: Friday's last candle closes at its closing value, on 5m and 1D", async () => {
    for (const interval of ['5m', 'D']) {
      vi.setSystemTime(dec(12, 11, 0) * 1000)
      resetInstrumentSessions()
      historyReply = historyUntil(11)
      factsReply = factsFor(12, { day: 11, holdsUntil: dec(14, 9, 0) })
      const { chart, heard } = await open(interval)
      const last = lastCandles[interval](11)[2]
      expect(internals(chart).bars.at(-1)).toMatchObject({ time: last, close: CLOSING })
      expect(lastLine(heard)?.kind).toBe('closed')
      chart.destroy()
    }
  })

  it("the stream's own frame of the closing value, come before the facts, closes it as well", async () => {
    vi.setSystemTime(dec(11, 8, 45) * 1000)
    historyReply = historyUntil(10)
    quoteReply = () => ({ status: 'error', message: 'no quote' })
    factsReply = factsFor(11, { day: 10, holdsUntil: dec(11, 9, 0) })
    // The facts answer late, after the stream's first frame.
    let release: () => void = () => {}
    const gate = new Promise<void>((resolve) => {
      release = resolve
    })
    const answer = vi.mocked(fetch).getMockImplementation()
    vi.mocked(fetch).mockImplementation(async (url, init) => {
      if (String(url).startsWith('/sudarshan/session/instrument?')) await gate
      return (answer as NonNullable<typeof answer>)(url, init)
    })
    const { chart, socket } = await open('5m')
    // The proxy hands the subscription its last frame: NSE's closing value, stamped 15:44:49.
    // Without the window yet it is a value of a shut market: noted, no candle moved.
    socket.receive({
      type: 'market_data',
      symbol: 'NIFTY',
      exchange: 'NSE_INDEX',
      mode: 1,
      data: {
        ltp: CLOSING,
        last_trade_time: dec(10, 15, 44, 49) * 1000,
        timestamp: dec(10, 15, 44, 49) * 1000,
      },
    })
    expect(internals(chart).bars.at(-1)).toMatchObject({ close: VALUE_1529 })
    release()
    await vi.advanceTimersByTimeAsync(0)
    expect(internals(chart).bars.at(-1)).toMatchObject({ time: dec(10, 15, 25), close: CLOSING })
  })

  /** The proxy's frame of NIFTY: a price with its own time, and Upstox's previous close beside it. */
  const niftyFrame = (ltp: number, at: number, prev_close?: number) => ({
    type: 'market_data',
    symbol: 'NIFTY',
    exchange: 'NSE_INDEX',
    mode: 1,
    data: {
      ltp,
      last_trade_time: at * 1000,
      timestamp: Date.now(),
      ...(prev_close === undefined ? {} : { prev_close }),
    },
  })

  it("Fri 11 Dec 08:45: the marker names Thursday's closing value and its time, not Market closed (v0.26.0)", async () => {
    vi.setSystemTime(dec(11, 8, 45) * 1000)
    historyReply = historyUntil(10)
    factsReply = factsFor(11, { day: 10, holdsUntil: dec(11, 9, 0) })
    const { heard, socket } = await open('5m')
    expect(lastLine(heard)).toEqual({ kind: 'closed' }) // a quote alone carries no time
    socket.receive(niftyFrame(CLOSING, dec(10, 15, 44, 49), 25_840))
    expect(lastLine(heard)).toEqual({ kind: 'closed', closingAt: dec(10, 15, 44, 49) * 1000 })
    await vi.advanceTimersByTimeAsync(dec(11, 9, 0, 1) * 1000 - Date.now())
    expect(lastLine(heard)).toEqual({ kind: 'closed', preOpenUntil: dec(11, 9, 15) * 1000 })
  })

  it.each([
    '1m',
    '5m',
    '15m',
    '1h',
    'D',
  ])("Fri 11 Dec 09:05, %s: opened in the pre-open, Thursday's last candle closes by the previous close the stream sends (v0.26.0)", async (interval) => {
    vi.setSystemTime(dec(11, 9, 5) * 1000)
    // The market's own calendar, whose pre-open opens no candle however its values advance.
    mocks.calendar = new SessionCalendar({
      timezone: 'Asia/Kolkata',
      sessions: ['0915-1530:23456'],
      preMarketMinutes: 15,
    })
    historyReply = historyUntil(10)
    factsReply = factsFor(11, { day: 10, holdsUntil: dec(11, 9, 0) })
    quoteReply = () => ({ status: 'success', data: { ltp: 26_002.55, prev_close: CLOSING } })
    const { chart, heard, socket } = await open(interval)
    const last = lastCandles[interval](10)[2]
    // The quote does not say whose previous close it carries: nothing yet.
    expect(internals(chart).bars.at(-1)).toMatchObject({ time: last, close: VALUE_1529 })
    socket.receive(niftyFrame(26_002.55, dec(11, 9, 4, 58), CLOSING))
    expect(internals(chart).bars.at(-1)).toMatchObject({
      time: last,
      close: CLOSING,
      high: CLOSING,
    })
    expect(lastLine(heard)).toEqual({ kind: 'closed', preOpenUntil: dec(11, 9, 15) * 1000 })
    // Today's pre-open price is the header's, never a candle's.
    socket.receive(niftyFrame(26_004, dec(11, 9, 5, 2), CLOSING))
    expect(heard.ticks.at(-1)?.ltp).toBe(26_004)
    expect(internals(chart).bars.at(-1)).toMatchObject({
      time: last,
      close: CLOSING,
      high: CLOSING,
    })
  })

  it('Fri 11 Dec 10:00: opened in the session, and kept when history is read again (v0.26.0)', async () => {
    vi.setSystemTime(dec(11, 10, 0, 10) * 1000)
    const both = (body: Record<string, unknown>) => {
      const today = [9 * 60 + 50, 9 * 60 + 55, 10 * 60]
        .map((minute) => dec(11, 0, minute))
        .map((time) => ({
          time,
          timestamp: time,
          open: 26_000,
          high: 26_010,
          low: 25_990,
          close: 26_005,
        }))
      return { status: 'success', data: [...historyUntil(10)(body).data, ...today] }
    }
    historyReply = both
    factsReply = factsFor(11, { day: 10, holdsUntil: dec(11, 9, 0) })
    quoteReply = () => ({ status: 'success', data: { ltp: 26_008, prev_close: CLOSING } })
    const { chart, socket } = await open('5m')
    const at = (time: number) => internals(chart).bars.find((bar) => bar.time === time)
    expect(at(dec(10, 15, 25))).toMatchObject({ close: VALUE_1529 })
    socket.receive(niftyFrame(26_010, dec(11, 10, 0, 11), CLOSING))
    expect(at(dec(10, 15, 25))).toMatchObject({ close: CLOSING, high: CLOSING })
    expect(at(dec(11, 9, 55))).toMatchObject({ close: 26_005 })
    expect(internals(chart).bars.at(-1)).toMatchObject({ time: dec(11, 10, 0), close: 26_010 })
    // The stream drops and comes back: history is read again, still ending Thursday at 15:29.
    socket.drop()
    await vi.advanceTimersByTimeAsync(2_000)
    latestSocket().accept()
    await vi.advanceTimersByTimeAsync(0)
    expect(calls.filter((call) => call.path === 'history').length).toBeGreaterThan(1)
    expect(at(dec(10, 15, 25))).toMatchObject({ close: CLOSING })
  })

  it("from the pre-open on, a price shown is the new session's: nothing changes Thursday's candles", async () => {
    // Opened at 08:45: Thursday's candle closed. Left open, the pre-open's values come from 09:00.
    vi.setSystemTime(dec(11, 8, 45) * 1000)
    historyReply = historyUntil(10)
    factsReply = factsFor(11, { day: 10, holdsUntil: dec(11, 9, 0) })
    const { chart, socket } = await open('5m')
    const closed = internals(chart).bars.at(-1)
    expect(closed).toMatchObject({ close: CLOSING })
    vi.setSystemTime(dec(11, 9, 5) * 1000)
    socket.receive({
      type: 'market_data',
      symbol: 'NIFTY',
      exchange: 'NSE_INDEX',
      mode: 1,
      data: { ltp: 25_990, last_trade_time: dec(11, 9, 5) * 1000, timestamp: dec(11, 9, 5) * 1000 },
    })
    // Built again for another timeframe at 09:05 with the same day's facts (asked once a day).
    await chart.load('NIFTY', 'NSE_INDEX', '1m')
    await vi.advanceTimersByTimeAsync(0)
    expect(internals(chart).bars.at(-1)).toMatchObject({ time: dec(10, 15, 29), close: VALUE_1529 })
    // A chart opened at 09:05 has no last window from the server, and its quote is the pre-open's.
    resetInstrumentSessions()
    factsReply = factsFor(11, null)
    quoteReply = () => ({ status: 'success', data: { ltp: 25_990, prev_close: CLOSING } })
    await chart.load('NIFTY', 'NSE_INDEX', '5m')
    await vi.advanceTimersByTimeAsync(0)
    expect(internals(chart).bars.at(-1)).toMatchObject({ time: dec(10, 15, 25), close: VALUE_1529 })
    expect(internals(chart).bars.some((bar) => bar.close === 25_990)).toBe(false)
    expect(closed?.close).toBe(CLOSING)
  })
})

/**
 * SUDARSHAN review M3: on Tue 8 Dec 2026 the expiring NIFTY contract stops at
 * 15:30 while F&O runs to 15:45. The clock invented a flat candle at 15:30 and
 * the marker said Stale; the server's stop ends the contract's own session.
 */
describe("an expiring contract's own stop (review M3)", () => {
  const dec8 = (h: number, mi: number, s = 0) => Date.UTC(2026, 11, 8, h, mi, s) / 1000 - 19_800
  const contract = 'NIFTY08DEC2625900CE'

  it('opens no candle after 15:30 and says the contract stopped trading, never Stale', async () => {
    vi.setSystemTime(dec8(15, 29, 40) * 1000)
    mocks.calendar = new SessionCalendar({
      timezone: 'Asia/Kolkata',
      sessions: ['0915-1545:23456'],
      exceptions: {},
    })
    mocks.stopped = new SessionCalendar({
      timezone: 'Asia/Kolkata',
      sessions: ['0915-1545:23456'],
      exceptions: { '2026-12-08': ['0915-1530'] },
    })
    historyReply = () => ({
      status: 'success',
      data: [15, 20, 25].map((mi) => ({
        time: dec8(15, mi),
        timestamp: dec8(15, mi),
        open: 100,
        high: 101,
        low: 99,
        close: 100,
        volume: 500,
      })),
    })
    factsReply = (query) => ({
      status: 'success',
      data: {
        day: '2026-12-08',
        stops_at: query.get('symbol') === contract ? dec8(15, 30) * 1000 : null,
        closing: null,
      },
    })
    const { chart, heard } = mount()
    const socket = latestSocket()
    socket.accept()
    await chart.load(contract, 'NFO', '5m')
    await vi.advanceTimersByTimeAsync(0)
    await vi.advanceTimersByTimeAsync(19_000)
    socket.receive(depthFrame(contract, 'NFO', 100.5, dec8(15, 29, 59), 50_000)) // the last trade
    expect(lastLine(heard)?.kind).toBe('live')
    const shown = heard.statuses.length
    await vi.advanceTimersByTimeAsync(90_000) // to 15:31:29: F&O trades on, this contract does not
    expect(internals(chart).bars.some((bar) => bar.time >= dec8(15, 30))).toBe(false)
    expect(lastLine(heard)).toEqual({ kind: 'closed', stoppedAt: dec8(15, 30) * 1000 })
    const after = heard.statuses.slice(shown)
    expect(after.some(({ line }) => 'stale' in line && line.stale)).toBe(false)
    expect(heard.statuses.at(-1)?.opensAt).toBeNull()
  })
})

/**
 * SUDARSHAN review N3: a chart of the contract expiring on Tue 8 Dec, opened on Mon 7 Dec and
 * left on screen overnight, asked the instrument's facts once, on Monday, which said no stop. On
 * Tuesday it got none, opened flat candles after 15:30 and said Stale. It asks again when the date
 * in India changes. The clock here moves only when the test moves it.
 */
describe('a chart left open past midnight in India (review N3)', () => {
  const at = (day: number, h: number, mi: number, s = 0) =>
    Date.UTC(2026, 11, day, h, mi, s) / 1000 - 19_800
  const contract = 'NIFTY08DEC2625900CE'
  const factsAsked = () =>
    vi
      .mocked(fetch)
      .mock.calls.filter(([url]) => String(url).startsWith('/sudarshan/session/instrument?')).length

  beforeEach(() => {
    mocks.calendar = new SessionCalendar({
      timezone: 'Asia/Kolkata',
      sessions: ['0915-1545:23456'],
      exceptions: {},
    })
    mocks.stopped = new SessionCalendar({
      timezone: 'Asia/Kolkata',
      sessions: ['0915-1545:23456'],
      exceptions: { '2026-12-08': ['0915-1530'] },
    })
    historyReply = () => ({
      status: 'success',
      data: [15, 20, 25].map((mi) => ({
        time: at(7, 15, mi),
        timestamp: at(7, 15, mi),
        open: 100,
        high: 101,
        low: 99,
        close: 100,
        volume: 500,
      })),
    })
    // The server answers for the day it is asked on: the stop is Tuesday's.
    factsReply = () => ({
      status: 'success',
      data: {
        day: new Date(Date.now() + 19_800_000).toISOString().slice(0, 10),
        stops_at: Date.now() + 19_800_000 >= Date.UTC(2026, 11, 8) ? at(8, 15, 30) * 1000 : null,
        closing: null,
      },
    })
  })

  async function openMonday() {
    vi.setSystemTime(at(7, 23, 59, 50) * 1000)
    const view = mount()
    const socket = latestSocket()
    socket.accept()
    await view.chart.load(contract, 'NFO', '5m')
    await vi.advanceTimersByTimeAsync(0)
    return { ...view, socket }
  }

  it('asks the facts again at midnight, not a second before, and stops the contract at 15:30', async () => {
    const { chart, heard, socket } = await openMonday()
    expect(factsAsked()).toBe(1)
    await vi.advanceTimersByTimeAsync(9_000) // 23:59:59
    expect(factsAsked()).toBe(1)
    await vi.advanceTimersByTimeAsync(1_000) // 00:00:00, the timer waits a moment more
    expect(factsAsked()).toBe(1)
    await vi.advanceTimersByTimeAsync(1_000) // 00:00:01
    expect(factsAsked()).toBe(2)
    vi.setSystemTime(at(8, 15, 29, 40) * 1000) // the same open page, Tuesday afternoon
    await vi.advanceTimersByTimeAsync(19_000)
    socket.receive(depthFrame(contract, 'NFO', 100.5, at(8, 15, 29, 59), 50_000))
    await vi.advanceTimersByTimeAsync(90_000) // 15:31:29: F&O trades on, this contract does not
    expect(internals(chart).bars.some((bar) => bar.time >= at(8, 15, 30))).toBe(false)
    expect(lastLine(heard)).toEqual({ kind: 'closed', stoppedAt: at(8, 15, 30) * 1000 })
    expect(factsAsked()).toBe(2) // once for the day change, no poll
  })

  it('asks again when a phone that slept past midnight wakes, once', async () => {
    const { chart } = await openMonday()
    vi.setSystemTime(at(8, 9, 0) * 1000) // asleep through the timer
    expect(factsAsked()).toBe(1)
    setVisibility('hidden')
    await vi.advanceTimersByTimeAsync(0)
    expect(factsAsked()).toBe(1) // not while hidden
    setVisibility('visible')
    await vi.advanceTimersByTimeAsync(0)
    expect(factsAsked()).toBe(2)
    window.dispatchEvent(new Event('focus'))
    await vi.advanceTimersByTimeAsync(0)
    expect(factsAsked()).toBe(2) // the facts are today's now
    chart.destroy()
    expect(vi.getTimerCount()).toBe(0)
  })

  it('drops the stop a day carried when the next day has none', async () => {
    factsReply = () => ({
      status: 'success',
      data: {
        day: new Date(Date.now() + 19_800_000).toISOString().slice(0, 10),
        stops_at: Date.now() + 19_800_000 < Date.UTC(2026, 11, 8) ? at(7, 15, 30) * 1000 : null,
        closing: null,
      },
    })
    const { heard } = await openMonday()
    await vi.advanceTimersByTimeAsync(2_000)
    vi.setSystemTime(at(8, 10, 0) * 1000)
    await vi.advanceTimersByTimeAsync(0)
    setVisibility('visible')
    await vi.advanceTimersByTimeAsync(0)
    expect(factsAsked()).toBe(2)
    expect(lastLine(heard)?.kind).not.toBe('closed')
  })
})
