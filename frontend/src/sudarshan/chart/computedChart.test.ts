/**
 * The computed chart's host (M4.13, C11), with the real chart engine and the real live-bar
 * pipeline; only canvas painting, the network and the market calendar's source are replaced.
 * It opens no socket: the screen hands each leg's price over.
 */
import { type Bar, SessionCalendar } from 'openalgo-charts'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ChartStateView } from '@/lib/trading/chartState'
import { ServerClock } from '@/lib/trading/liveTicks'
import { FakeProxySocket } from '@/test/tickTape'
import type { ComboTick } from './combination'
import type { ComputedSpec } from './computed'
import { type ChartClock, ComputedChart } from './computedChart'
import { historyOf, host, installHost, removeHost, setVisibility } from './testing/host'

/** The market's hours: whether a read comes back empty (failed), and how many were made. */
const hours = vi.hoisted(() => ({ failing: false, reads: 0, shaded: 0 }))
vi.mock('@/lib/trading/sessionHours', () => ({
  applySessionHours: () => {
    hours.shaded += 1
  },
  sessionCalendar: () => null,
  sessionCalendarFor: async () => {
    hours.reads += 1
    return hours.failing
      ? null
      : new SessionCalendar({ timezone: 'Asia/Kolkata', sessions: ['0915-1530:23456'] })
  },
}))

/** UTC seconds for a time of day in India on Tuesday 20 October 2026, a trading day. */
const ist = (h: number, mi: number, s = 0) => Date.UTC(2026, 9, 20, h, mi, s) / 1000 - 19_800
const CE = { symbol: 'NIFTY27OCT2625900CE', exchange: 'NFO', side: 1, ratio: 1 } as const
const PE = { symbol: 'NIFTY27OCT2625900PE', exchange: 'NFO', side: 1, ratio: 1 } as const
const spec: ComputedSpec = { legs: [CE, PE] }

/** Five-minute candles from 09:15 up to the one forming at `until`, closing at `close`. */
function legBars(until: number, close: number): Bar[] {
  const bars: Bar[] = []
  for (let t = ist(9, 15); t <= until; t += 300)
    bars.push({ time: t, open: close, high: close + 2, low: close - 2, close, volume: 500 })
  return bars
}

/** History as the exchange has it at the moment it is read: the call at 140, the put at 90. */
function answerHistory(prices: Record<string, number> = { [CE.symbol]: 140, [PE.symbol]: 90 }) {
  host.replies.history = (body) => {
    const close = prices[String(body.symbol)]
    return close === undefined
      ? { status: 'success', data: [] }
      : historyOf(legBars(Math.floor(Date.now() / 1000), close))
  }
}

const charts: ComputedChart[] = []
function mount(clock?: ChartClock) {
  const heard = { loads: [] as ChartStateView[], values: [] as ComboTick[] }
  const container = document.createElement('div')
  Object.defineProperty(container, 'clientWidth', { configurable: true, value: 328 })
  Object.defineProperty(container, 'clientHeight', { configurable: true, value: 260 })
  document.body.appendChild(container)
  const chart = new ComputedChart({
    container,
    apiKey: 'test-key',
    appMode: 'live',
    name: 'NIFTY 25,900 straddle',
    clock,
    callbacks: {
      onLoad: (state) => heard.loads.push(state),
      onValue: (tick) => heard.values.push(tick),
    },
  })
  charts.push(chart)
  return { chart, heard }
}
const barsOf = (chart: ComputedChart): Bar[] => (chart as unknown as { bars: Bar[] }).bars
const historyCalls = () => host.calls.filter((call) => call.path === 'history')

beforeEach(() => {
  Object.assign(hours, { failing: false, reads: 0, shaded: 0 })
  installHost(ist(10, 2, 0) * 1000)
  answerHistory()
})
afterEach(() => {
  for (const chart of charts.splice(0)) chart.destroy()
  removeHost()
})

describe('ComputedChart.loadComputed', () => {
  it("draws the sum of the two legs' candles, one read a leg", async () => {
    const { chart, heard } = mount()
    await chart.loadComputed(spec, '5m')
    expect(heard.loads.at(-1)?.kind).toBe('ready')
    const bars = barsOf(chart)
    expect(bars.at(-1)).toMatchObject({ time: ist(10, 0), close: 230 })
    expect(bars).toHaveLength(10)
    expect(historyCalls().map((call) => call.body.symbol)).toEqual([CE.symbol, PE.symbol])
    expect(historyCalls().every((call) => call.body.interval === '5m')).toBe(true)
  })

  it('opens no socket and subscribes to nothing: it adds no instrument to the feed', async () => {
    const { chart } = mount()
    await chart.loadComputed(spec, '5m')
    chart.tick(0, 141, ist(10, 2, 5))
    await vi.advanceTimersByTimeAsync(400_000)
    expect(FakeProxySocket.all).toHaveLength(0)
  })

  it('moves the forming bar on a tick of either leg, the other at its last price', async () => {
    const { chart, heard } = mount()
    await chart.loadComputed(spec, '5m')
    chart.tick(0, 143, ist(10, 2, 10))
    expect(barsOf(chart).at(-1)).toMatchObject({ time: ist(10, 0), close: 233, high: 233 })
    chart.tick(1, 86, ist(10, 2, 11))
    expect(barsOf(chart).at(-1)).toMatchObject({ time: ist(10, 0), close: 229, high: 233 })
    expect(heard.values.at(-1)).toEqual({ price: 229, time: ist(10, 2, 11), volumes: [null, null] })
    expect(barsOf(chart)).toHaveLength(10)
  })

  it('opens the next candle on time though neither leg trades', async () => {
    const { chart } = mount()
    await chart.loadComputed(spec, '5m')
    chart.tick(0, 142, ist(10, 2, 30))
    await vi.advanceTimersByTimeAsync(3 * 60_000 + 2_000)
    const last = barsOf(chart).at(-1)
    expect(last?.time).toBe(ist(10, 5))
    expect(last).toMatchObject({ open: 232, close: 232 })
  })

  it('opens candles on the minute again once the hours arrive after a failed read (no reload)', async () => {
    hours.failing = true
    const { chart } = mount()
    await chart.loadComputed(spec, '5m')
    chart.tick(0, 142, ist(10, 2, 30))
    await vi.advanceTimersByTimeAsync(3 * 60_000 + 2_000)
    // No hours, no candle clock: the 10:05 candle does not open without a tick.
    expect(barsOf(chart).at(-1)?.time).toBe(ist(10, 0))
    chart.hoursArrived() // the book still has nothing: asked once more, nothing changes
    await vi.advanceTimersByTimeAsync(1_000)
    expect(hours.reads).toBe(2)
    // The screen's retry found the hours: the chart reads them and its clock starts.
    const reads = historyCalls().length
    hours.failing = false
    chart.hoursArrived()
    chart.hoursArrived() // told twice at once: one read
    await vi.advanceTimersByTimeAsync(1_000)
    expect(hours.reads).toBe(3)
    expect(hours.shaded).toBe(3) // the load, and each time it was told while it had none
    // The tail was read once (each leg), so the forming candle is the one of now, and the
    // clock opens the next on its minute though neither leg trades.
    expect(historyCalls()).toHaveLength(reads + 2)
    expect(barsOf(chart).at(-1)?.time).toBe(ist(10, 5))
    await vi.advanceTimersByTimeAsync(5 * 60_000)
    expect(barsOf(chart).at(-1)?.time).toBe(ist(10, 10))
    // It has its hours: told again, it reads nothing.
    chart.hoursArrived()
    await vi.advanceTimersByTimeAsync(1_000)
    expect(hours.reads).toBe(3)
  })

  it('puts a tick stamped in the next bucket into its own candle', async () => {
    const { chart } = mount()
    await chart.loadComputed(spec, '5m')
    vi.setSystemTime(ist(10, 5, 1) * 1000)
    chart.tick(1, 95, ist(10, 5, 1))
    const bars = barsOf(chart)
    expect(bars.at(-1)).toMatchObject({ time: ist(10, 5), open: 235, close: 235 })
    expect(bars.at(-2)).toMatchObject({ time: ist(10, 0), close: 230 })
  })

  it('says a side has no candles in a sentence, and draws nothing', async () => {
    answerHistory({ [CE.symbol]: 140 })
    const { chart, heard } = mount()
    await chart.loadComputed(spec, '5m')
    const state = heard.loads.at(-1)
    expect(state?.kind).toBe('error')
    expect(state?.message).toMatch(/No candles were returned for NIFTY27OCT2625900PE/)
    expect(state?.message).not.toMatch(/\(\d{3}\)|\/api|failed/i)
    expect(barsOf(chart)).toHaveLength(0)
  })

  it('refuses one leg, five, or a leg twice with a sentence, without a read', async () => {
    const { chart, heard } = mount()
    await chart.loadComputed({ legs: [CE] }, '5m')
    expect(heard.loads.at(-1)).toMatchObject({ kind: 'empty' })
    expect(heard.loads.at(-1)?.message).toMatch(/two legs at least/)
    const five = [25700, 25800, 25900, 26000, 26100].map((k) => ({
      ...CE,
      symbol: `NIFTY27OCT26${k}CE`,
    }))
    await chart.loadComputed({ legs: five }, '5m')
    expect(heard.loads.at(-1)?.message).toMatch(/Four legs at most/)
    await chart.loadComputed({ legs: [CE, PE, CE] }, '5m')
    expect(heard.loads.at(-1)?.message).toMatch(/Each leg once/)
    expect(historyCalls()).toHaveLength(0)
    chart.tick(0, 100, null) // nothing loaded: a tick is dropped
    expect(heard.values).toHaveLength(0)
  })

  it('re-points to another pair: the first pair’s late answer and ticks are dropped', async () => {
    const other: ComputedSpec = {
      legs: [
        { ...CE, symbol: 'NIFTY27OCT2625950CE' },
        { ...PE, symbol: 'NIFTY27OCT2625950PE' },
      ],
    }
    answerHistory({
      [CE.symbol]: 140,
      [PE.symbol]: 90,
      NIFTY27OCT2625950CE: 110,
      NIFTY27OCT2625950PE: 115,
    })
    const { chart, heard } = mount()
    const first = chart.loadComputed(spec, '5m')
    const second = chart.loadComputed(other, '5m')
    await Promise.all([first, second])
    expect(barsOf(chart).at(-1)?.close).toBe(225)
    expect(heard.loads.at(-1)?.kind).toBe('ready')
    chart.tick(0, 111, ist(10, 2, 20))
    expect(barsOf(chart).at(-1)?.close).toBe(226)
  })

  it('reads another interval for both legs and keeps one candle a bucket', async () => {
    host.replies.history = (body) =>
      historyOf(
        legBars(Math.floor(Date.now() / 1000), body.symbol === CE.symbol ? 140 : 90).filter(
          (bar) => body.interval === '5m' || (bar.time - ist(9, 15)) % 900 === 0
        )
      )
    const { chart } = mount()
    await chart.loadComputed(spec, '15m')
    expect(historyCalls().every((call) => call.body.interval === '15m')).toBe(true)
    chart.tick(0, 150, ist(10, 2, 0))
    const times = barsOf(chart).map((bar) => bar.time)
    expect(new Set(times).size).toBe(times.length)
    expect(times.at(-1)).toBe(ist(10, 0))
  })
})

// v0.21.0 polish: the engine makes the container take the finger (`touch-action: none`), and a
// pan let go while moving left Chromium a fling that swallowed the next tap on the screen.
describe('ComputedChart and the finger', () => {
  it('takes the touch moves of a finger on it while it lives, and lets go once destroyed', async () => {
    const { chart } = mount()
    await chart.loadComputed(spec, '5m')
    const container = (chart as unknown as { container: HTMLElement }).container
    const drawn = container.querySelector('canvas') ?? container
    const moved = (on: Element) => {
      const event = new Event('touchmove', { bubbles: true, cancelable: true })
      on.dispatchEvent(event)
      return event.defaultPrevented
    }
    expect(moved(drawn)).toBe(true)
    expect(moved(document.body), 'a touch begun elsewhere is left to the page').toBe(false)
    chart.destroy()
    expect(moved(drawn)).toBe(false)
  })
})

describe('ComputedChart with signed legs and the server clock (N1.2)', () => {
  it('draws a short straddle hedged by a long strangle as its net premium, below 0 too', async () => {
    answerHistory({
      [CE.symbol]: 140,
      [PE.symbol]: 90,
      NIFTY27OCT2626100CE: 60,
      NIFTY27OCT2625700PE: 40,
    })
    const fly: ComputedSpec = {
      legs: [
        { ...CE, symbol: 'NIFTY27OCT2626100CE' },
        { ...PE, symbol: 'NIFTY27OCT2625700PE' },
        { ...CE, side: -1 },
        { ...PE, side: -1 },
      ],
    }
    const { chart, heard } = mount()
    await chart.loadComputed(fly, '5m')
    expect(barsOf(chart).at(-1)).toMatchObject({ time: ist(10, 0), close: -130 })
    chart.tick(2, 150, ist(10, 2, 10))
    expect(barsOf(chart).at(-1)).toMatchObject({ close: -140, low: -140 })
    expect(heard.values.at(-1)?.price).toBe(-140)
    // The next candle opens on time at the line's own level, below 0.
    await vi.advanceTimersByTimeAsync(3 * 60_000 + 2_000)
    expect(barsOf(chart).at(-1)).toMatchObject({ time: ist(10, 5), open: -140, close: -140 })
  })

  it("opens candles on the server's minute when the phone's clock is 90 s behind", async () => {
    // The phone reads 10:02:00; the server, by its frames, 10:03:30.
    const server = new ServerClock()
    server.noteStamp(Date.now() + 90_000, Date.now())
    const { chart } = mount(server)
    await chart.loadComputed(spec, '1m')
    chart.tick(0, 141, null)
    // 31 s on the phone is past the server's 10:04:00, and well before the phone's 10:03:00.
    await vi.advanceTimersByTimeAsync(31_000)
    expect(barsOf(chart).at(-1)?.time).toBe(ist(10, 4))
  })

  it("aims the next open again when the server's clock moves", async () => {
    let lead = 0
    const listeners = new Set<() => void>()
    const clock: ChartClock = {
      seconds: () => (Date.now() + lead) / 1000,
      onChange: (listener) => {
        listeners.add(listener)
        return () => listeners.delete(listener)
      },
    }
    const { chart } = mount(clock)
    await chart.loadComputed(spec, '1m')
    chart.tick(0, 141, null)
    // The phone reads 10:02:00. The server is found to be 50 s ahead: its 10:03 opens in 10 s.
    lead = 50_000
    for (const listener of listeners) listener()
    await vi.advanceTimersByTimeAsync(11_000)
    expect(barsOf(chart).at(-1)?.time).toBe(ist(10, 3))
  })
})

describe('ComputedChart studies: the combined VWAP and the EMA 20 (N1.4)', () => {
  type Lines = { vwapLine: { getData(): Bar[] } | null; emaLine: { getData(): Bar[] } | null }
  const lines = (chart: ComputedChart) => chart as unknown as Lines
  const values = (series: { getData(): Bar[] } | null) =>
    (series?.getData() ?? []).filter((bar) => Number.isFinite(bar.close)).map((bar) => bar.close)

  it('draws nothing until picked, then the VWAP of each leg since the open added', async () => {
    const { chart } = mount()
    await chart.loadComputed(spec, '5m')
    expect(lines(chart).vwapLine).toBeNull()
    expect(lines(chart).emaLine).toBeNull()
    chart.setStudies({ vwap: true, ema: false })
    // Each leg's candles sit at their typical price: 140 and 90, so the VWAP is 230 throughout.
    const drawn = values(lines(chart).vwapLine)
    expect(drawn).toHaveLength(10)
    expect(new Set(drawn)).toEqual(new Set([230]))
    chart.setStudies({ vwap: false, ema: false })
    expect(lines(chart).vwapLine).toBeNull()
  })

  it("moves the VWAP's forming point with the volume a leg trades after its candles were read", async () => {
    const { chart } = mount()
    await chart.loadComputed(spec, '5m')
    chart.setStudies({ vwap: true, ema: false })
    // The call's ten candles hold 5,000; its running volume says 1,000 more traded, at 150.
    chart.tick(0, 150, ist(10, 2, 10), 6_000)
    const last = values(lines(chart).vwapLine).at(-1) ?? 0
    expect(last).toBeCloseTo((140 * 5_000 + 150 * 1_000) / 6_000 + 90, 4)
  })

  it('seeds the EMA from the first 20 closes and moves its forming point with the line', async () => {
    host.replies.history = (body) => {
      const close = body.symbol === CE.symbol ? 140 : 90
      const bars: Bar[] = []
      for (let t = ist(9, 15); t <= ist(10, 2); t += 60)
        bars.push({ time: t, open: close, high: close, low: close, close, volume: 100 })
      return historyOf(bars)
    }
    const { chart } = mount()
    await chart.loadComputed(spec, '1m')
    chart.setStudies({ vwap: false, ema: true })
    const drawn = values(lines(chart).emaLine)
    expect(drawn.length).toBe(barsOf(chart).length - 19)
    expect(drawn.at(-1)).toBe(230)
    chart.tick(0, 150, ist(10, 2, 10))
    expect(values(lines(chart).emaLine).at(-1)).toBeCloseTo(230 + (10 * 2) / 21, 5)
  })

  it('keeps the studies picked when Analyze mode redraws the chart', async () => {
    const { chart } = mount()
    await chart.loadComputed(spec, '5m')
    chart.setStudies({ vwap: true, ema: true })
    chart.setAppMode('analyzer')
    expect(values(lines(chart).vwapLine)).toHaveLength(10)
    expect(lines(chart).emaLine).not.toBeNull()
  })
})

describe('ComputedChart after the phone sleeps', () => {
  it('reads nothing while hidden, and the gap on coming back', async () => {
    const { chart } = mount()
    await chart.loadComputed(spec, '5m')
    const before = historyCalls().length
    setVisibility('hidden')
    await vi.advanceTimersByTimeAsync(12 * 60_000)
    expect(historyCalls()).toHaveLength(before)
    setVisibility('visible')
    await vi.advanceTimersByTimeAsync(1_000)
    expect(historyCalls().length).toBeGreaterThan(before)
    const bars = barsOf(chart)
    const times = bars.map((bar) => bar.time)
    expect(new Set(times).size).toBe(times.length)
    expect(times.at(-1)).toBe(ist(10, 10))
    expect(times).toContain(ist(10, 5))
  })

  it('reads each leg once on a return from sleep, however many things say "come back" (review L1)', async () => {
    const { chart } = mount()
    await chart.loadComputed(spec, '5m')
    setVisibility('hidden')
    await vi.advanceTimersByTimeAsync(12 * 60_000)
    const before = historyCalls().length
    // The page is shown, then the socket signs in again and the screen says so, twice.
    setVisibility('visible')
    await vi.advanceTimersByTimeAsync(200)
    chart.resync()
    await vi.advanceTimersByTimeAsync(300)
    chart.resync()
    await vi.advanceTimersByTimeAsync(500)
    expect(historyCalls().length - before).toBe(2)
    // A reconnect later on is its own return and reads again.
    await vi.advanceTimersByTimeAsync(10_000)
    const later = historyCalls().length
    chart.resync()
    await vi.advanceTimersByTimeAsync(500)
    expect(historyCalls().length - later).toBe(2)
  })

  it("reads the tail again when the screen's connection comes back", async () => {
    const { chart } = mount()
    await chart.loadComputed(spec, '5m')
    const before = historyCalls().length
    chart.resync()
    await vi.advanceTimersByTimeAsync(500)
    expect(historyCalls().length).toBeGreaterThan(before)
  })

  it('stops for good on destroy: no timer, no read, no tick', async () => {
    const { chart, heard } = mount()
    await chart.loadComputed(spec, '5m')
    chart.destroy()
    const before = historyCalls().length
    chart.tick(0, 150, ist(10, 3))
    chart.resync()
    await vi.advanceTimersByTimeAsync(20 * 60_000)
    expect(historyCalls()).toHaveLength(before)
    expect(heard.values).toHaveLength(0)
  })
})
