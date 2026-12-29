/**
 * SUDARSHAN M4.1 (v0.26.0): /trading closes a session's last candle at its closing value, and
 * names it, as the phone chart does since v0.25.0, by the same rule (`closingValue.ts`). The
 * terminal's own socket, frames, live bar and marker are real; painting, the REST answers and the
 * market calendar's source are replaced. History ends Thursday 10 December 2026 at the 15:29
 * value, 25,885.85; NSE's closing value is 25,931.50, sent at 15:44:49.
 */
import {
  AlertController,
  type Bar,
  createChart,
  type SeriesApi,
  SessionCalendar,
} from 'openalgo-charts'
import { parseExpression, type SymbolExpression } from 'openalgo-charts/transform'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { feedWords } from '@/sudarshan/dashboard/LiveLine'
import { FakeProxySocket } from '@/test/tickTape'

vi.mock('./sessionHours', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./sessionHours')>()),
  sessionCalendarFor: async () =>
    new SessionCalendar({
      timezone: 'Asia/Kolkata',
      sessions: ['0915-1530:23456'],
      preMarketMinutes: 15,
    }),
}))

import { resetInstrumentSessions } from './instrumentSession'
import type { LiveStatus } from './liveStatus'
import { type SymbolView, TradingTerminal } from './terminal'

/** UTC seconds of a time in India on a day of December 2026. */
const dec = (day: number, h: number, mi: number, s = 0) =>
  Date.UTC(2026, 11, day, h, mi, s) / 1000 - 19_800
const VALUE_1529 = 25_885.85
const CLOSING = 25_931.5

type TerminalState = {
  chart: ReturnType<typeof createChart>
  price: SeriesApi
  volume: SeriesApi
  rawBars: Bar[]
  sym: SymbolView
  interval: string
  data: unknown
  expr: SymbolExpression | null
  exprFeed: { legBars: Record<string, readonly Bar[]> } | null
  exprLegExchange: string
  setPriceData(): void
  connectLive(): void
  connectExpressionLive(expr: SymbolExpression): void
}

const terminals: TradingTerminal[] = []
/** The quotes the terminal asked for, by symbol; and what each answers. */
let quoted: string[] = []
let quotes: Record<string, number>
/** The server's facts for Friday: its own window and Thursday's, or none. */
const window = (day: number) => ({
  from: dec(day, 15, 30) * 1000,
  until: dec(day, 15, 45) * 1000,
})
let facts: { closing: object | null; last_closing: object | null }
const FRIDAY = {
  closing: window(11),
  last_closing: { ...window(10), day: '2026-12-10', holds_until: dec(11, 9, 0) * 1000 },
}
const THURSDAY = { closing: window(10), last_closing: null }

beforeEach(() => {
  vi.useFakeTimers()
  localStorage.clear()
  FakeProxySocket.all = []
  quoted = []
  quotes = {}
  facts = FRIDAY
  resetInstrumentSessions()
  vi.stubGlobal('WebSocket', FakeProxySocket)
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => ({
      ok: true,
      status: 200,
      json: async () => ({
        status: 'success',
        data: String(url).startsWith('/sudarshan/session/instrument?')
          ? { day: '2026-12-11', stops_at: null, ...facts }
          : {},
      }),
    }))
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
  for (const terminal of terminals.splice(0)) terminal.destroy()
  vi.clearAllTimers()
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

const candle = (time: number, close = VALUE_1529): Bar => ({
  time,
  open: 25_880,
  high: 25_890,
  low: 25_870,
  close,
})

const settle = async () => {
  for (let i = 0; i < 8; i++) await vi.advanceTimersByTimeAsync(0)
}

/** A pane on NIFTY 5m, or on a combination of indices, opened at `now` with `bars` as history. */
async function openPane(
  now: number,
  bars: Bar[],
  expression?: string,
  prepare: (state: TerminalState) => void = () => {}
) {
  vi.setSystemTime(now * 1000)
  const seen: LiveStatus[] = []
  const ltps: number[] = []
  const container = document.createElement('div')
  const terminal = new TradingTerminal({
    apiKey: 'test',
    wsUrl: 'ws://test.invalid',
    container,
    legendEl: document.createElement('div'),
    getTheme: () => ({ mode: 'light', appMode: 'live' }),
    callbacks: {
      onReady() {},
      onToast() {},
      onWsState() {},
      onSymbolLoaded() {},
      onLtp: (ltp) => ltps.push(ltp),
      onLiveStatus: (status) => seen.push(status),
    },
  })
  terminals.push(terminal)
  const state = terminal as unknown as TerminalState
  state.chart = createChart(container, {
    shortcuts: false,
    timeNavigator: false,
    raf: {
      schedule: (cb) => {
        cb()
        return 1
      },
      cancel() {},
    },
  })
  state.chart.applySize(800, 600)
  state.price = state.chart.addSeries('candlestick')
  state.volume = state.chart.addSeries('histogram', { priceScaleId: '' })
  vi.spyOn(terminal, 'api').mockImplementation(async (path: string, body?: unknown) => {
    if (path !== 'quotes') return { data: { minutes: ['5m'] } } as never
    const symbol = String((body as { symbol?: unknown }).symbol)
    quoted.push(symbol)
    if (!(symbol in quotes)) throw new Error('no quote')
    return { data: { ltp: quotes[symbol], prev_close: 0, volume: 0 } } as never
  })
  vi.spyOn(terminal, 'search').mockResolvedValue([])
  await terminal.init()
  state.sym = {
    symbol: expression ?? 'NIFTY',
    exchange: expression ? '' : 'NSE_INDEX',
    name: '',
    lotsize: 1,
    lots: false,
    tick: 0.05,
    freezeQty: 0,
    quoteOnly: true,
    synthetic: expression !== undefined,
    productOptions: [],
    product: '',
  } as unknown as SymbolView
  state.interval = '5m'
  state.rawBars = bars
  state.setPriceData()
  state.chart.setDataContext({ symbol: state.sym.symbol, exchange: 'NSE_INDEX', interval: '5m' })
  prepare(state)
  ;(state.data as { destroy(): void } | null)?.destroy()
  state.data = {
    pushBar() {},
    refresh: async () => state.rawBars,
    bars: () => state.rawBars,
    setVisible() {},
    getState: () => ({ request: null }),
    destroy() {},
  }
  if (expression) {
    state.exprLegExchange = 'NSE_INDEX'
    state.expr = parseExpression(expression)
    state.exprFeed = { legBars: {} }
    state.connectExpressionLive(state.expr)
  } else state.connectLive()
  const socket = FakeProxySocket.latest() as FakeProxySocket
  // The proxy answers every ping, so the stream client keeps the socket through the quiet minutes.
  const send = socket.send.bind(socket)
  socket.send = (data: string) => {
    send(data)
    if (JSON.parse(data).action === 'ping') queueMicrotask(() => socket.pong())
  }
  socket.accept()
  await settle()
  /** The proxy hands an index's LTP subscription a Quote frame: its day count is 0. */
  const frame = (ltp: number, at: number, prev_close: number, symbol = 'NIFTY') =>
    socket.receive({
      type: 'market_data',
      symbol,
      exchange: 'NSE_INDEX',
      mode: 1,
      data: {
        ltp,
        prev_close,
        volume: 0,
        last_trade_quantity: 0,
        last_trade_time: at * 1000,
        timestamp: Date.now(),
      },
    })
  const words = () => {
    const line = seen.at(-1)?.line
    if (!line || line.kind === 'idle') return ''
    return line.kind === 'live' ? 'Real-time' : feedWords(line, Date.now())
  }
  return { state, frame, words, ltps, drawn: () => state.price.getData() }
}

const THURSDAYS = [15, 20, 25].map((mi) => candle(dec(10, 15, mi)))

describe("/trading: an index's closing value (v0.26.0)", () => {
  it('closes the 15:25 candle as the value comes, names it, and never says Real-time after 15:30', async () => {
    facts = THURSDAY
    const pane = await openPane(dec(10, 15, 29, 50), [...THURSDAYS])
    pane.frame(VALUE_1529, dec(10, 15, 29, 55), 25_840)
    pane.frame(VALUE_1529, dec(10, 15, 29, 59), 25_840)
    expect(pane.words()).toBe('Real-time')
    const said: string[] = []
    for (const [at, value] of [
      [dec(10, 15, 43, 0), 25_931],
      [dec(10, 15, 43, 20), 25_931.2],
      [dec(10, 15, 44, 49), CLOSING],
    ]) {
      await vi.advanceTimersByTimeAsync(at * 1000 - Date.now())
      pane.frame(value, at, 25_840)
      said.push(pane.words())
    }
    expect(said).toEqual([
      'Closing value · 15:43',
      'Closing value · 15:43',
      'Closing value · 15:44',
    ])
    expect(pane.state.rawBars.at(-1)).toMatchObject({ time: dec(10, 15, 25), close: CLOSING })
    expect(pane.state.rawBars).toHaveLength(3)
    // After 15:45 a value changes no candle and opens none.
    await vi.advanceTimersByTimeAsync(60_000)
    pane.frame(25_990, dec(10, 15, 45, 40), 25_840)
    pane.frame(25_991, dec(10, 15, 45, 48), 25_840)
    expect(pane.state.rawBars.at(-1)).toMatchObject({ time: dec(10, 15, 25), close: CLOSING })
    expect(pane.words()).toBe('Closing value · 15:44')
    expect(quoted).toEqual([])
  })

  it('Fri 08:45: the stream’s first frame closes Thursday’s candle, and the marker names it with its day', async () => {
    quotes = { NIFTY: CLOSING }
    const pane = await openPane(dec(11, 8, 45), [...THURSDAYS])
    // No price had come when the facts did: one quote gave the closing value.
    expect(quoted).toEqual(['NIFTY'])
    expect(pane.ltps.at(-1)).toBe(CLOSING)
    expect(pane.words()).toBe('Closing value · Thu') // a quote carries no time of its own
    pane.frame(CLOSING, dec(10, 15, 44, 49), 25_840)
    expect(pane.state.rawBars.at(-1)).toMatchObject({ time: dec(10, 15, 25), close: CLOSING })
    expect(pane.drawn().at(-1)).toMatchObject({ time: dec(10, 15, 25), close: CLOSING })
    expect(pane.words()).toBe('Closing value · Thu 15:44')
    // Another timeframe of the same instrument: the price is known, so no second quote.
    pane.state.rawBars = [...THURSDAYS]
    pane.state.setPriceData()
    pane.state.connectLive()
    await settle()
    expect(quoted).toEqual(['NIFTY'])
    expect(pane.state.rawBars.at(-1)).toMatchObject({ time: dec(10, 15, 25), close: CLOSING })
  })

  it('a quote that closes the candle of a pane opened later is history: no alert takes it for a price', async () => {
    quotes = { NIFTY: CLOSING }
    const fired: unknown[] = []
    const level = (state: TerminalState) => {
      const alerts = new AlertController(state.chart as never)
      alerts.add({
        source: { kind: 'price', price: 25_900 },
        condition: 'crossing',
        policy: 'onTouch',
        repeat: 'once',
        scope: { symbol: 'NIFTY', exchange: 'NSE_INDEX', interval: '5m' },
      } as never)
      state.chart.on('alert:triggered', (event: unknown) => fired.push(event))
    }
    const morning = await openPane(dec(11, 8, 45), [...THURSDAYS], undefined, level)
    expect(morning.drawn().at(-1)).toMatchObject({ time: dec(10, 15, 25), close: CLOSING })
    expect(fired).toEqual([])
    // The value as it comes that evening does cross the level.
    facts = THURSDAY
    quotes = {}
    resetInstrumentSessions()
    const evening = await openPane(dec(10, 15, 42), [...THURSDAYS], undefined, level)
    evening.frame(CLOSING, dec(10, 15, 42, 1), 25_840)
    expect(evening.drawn().at(-1)).toMatchObject({ close: CLOSING })
    expect(fired).toHaveLength(1)
  })

  it('Fri 09:05 and 10:00: Thursday’s last candle closes by the previous close, today’s price never touches it', async () => {
    const early = await openPane(dec(11, 9, 5), [...THURSDAYS])
    expect(quoted).toEqual([]) // the pre-open: a quote could not say whose previous close it gives
    early.frame(26_002.55, dec(11, 9, 4, 58), CLOSING)
    expect(early.state.rawBars.at(-1)).toMatchObject({ time: dec(10, 15, 25), close: CLOSING })
    expect(early.words()).toBe('Pre-open · opens 09:15')

    const later = await openPane(dec(11, 10, 0, 10), [
      ...THURSDAYS,
      candle(dec(11, 9, 55), 26_005),
      candle(dec(11, 10, 0), 26_008),
    ])
    later.frame(26_010.2, dec(11, 10, 0, 11), CLOSING)
    const bars = later.state.rawBars
    expect(bars.find((bar) => bar.time === dec(10, 15, 25))).toMatchObject({ close: CLOSING })
    expect(bars.find((bar) => bar.time === dec(11, 9, 55))).toMatchObject({ close: 26_005 })
    expect(bars.at(-1)).toMatchObject({ time: dec(11, 10, 0), close: 26_010.2 })
    expect(later.words()).toBe('Real-time')
  })

  it('a computed chart of two indices closes at their closing values, that evening and the next pre-open', async () => {
    facts = THURSDAY
    quotes = { NIFTY: CLOSING, BANKNIFTY: 57_900 }
    const ratio = [15, 20, 25].map((mi) => ({ ...candle(dec(10, 15, mi)), close: 0.4472 }))
    const evening = await openPane(dec(10, 19, 0), ratio, 'NIFTY/BANKNIFTY')
    expect(quoted).toEqual(['NIFTY', 'BANKNIFTY'])
    expect(evening.state.rawBars.at(-1)?.time).toBe(dec(10, 15, 25))
    expect(evening.state.rawBars.at(-1)?.close).toBeCloseTo(CLOSING / 57_900, 9)

    facts = FRIDAY
    quoted = []
    resetInstrumentSessions()
    const again = [15, 20, 25].map((mi) => ({ ...candle(dec(10, 15, mi)), close: 0.4472 }))
    const morning = await openPane(dec(11, 9, 6), again, 'NIFTY/BANKNIFTY')
    morning.frame(26_002.55, dec(11, 9, 5, 58), CLOSING)
    expect(morning.state.rawBars.at(-1)?.close).toBe(0.4472) // one leg's close is not the line's
    morning.frame(58_010, dec(11, 9, 5, 59), 57_900, 'BANKNIFTY')
    expect(morning.state.rawBars.at(-1)?.close).toBeCloseTo(CLOSING / 57_900, 9)
    expect(quoted).toEqual([])
  })
})
