/**
 * The full-screen combination chart (M4.13, N1.3) at /chart?legs=: the branch that mounts it in
 * place of the phone chart, the address, the value and its freshness, and the legs' strike sheets.
 * The computed chart, the page's subscription and the market's hours are fakes.
 */
import { act, fireEvent, render, screen } from '@testing-library/react'
import { SessionCalendar } from 'openalgo-charts'
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { SymbolData } from '@/lib/MarketDataManager'

const made = vi.hoisted(() => ({
  phoneCharts: 0,
  charts: [] as Array<{
    options: { clock?: { seconds(): number }; name?: string }
    loads: Array<{ legs: unknown[]; interval: string; name?: string }>
    ticks: Array<[number, number, number | null, number | undefined]>
    studies: Array<{ vwap: boolean; ema: boolean }>
    /** How many times the chart was told the market's hours arrived. */
    hours?: number
  }>,
  lines: new Map<string, SymbolData>(),
  feed: { connected: true, fallback: false, epoch: 1 },
  subscribed: [] as Array<{ instruments: unknown[]; mode: string }>,
}))

vi.mock('./phoneChart', () => ({
  isQuoteOnly: () => false,
  PhoneChart: class {
    constructor() {
      made.phoneCharts += 1
    }
  },
}))
vi.mock('./computedChart', () => ({
  ComputedChart: class {
    self: (typeof made.charts)[number]
    constructor(options: (typeof made.charts)[number]['options']) {
      this.self = { options, loads: [], ticks: [], studies: [] }
      made.charts.push(this.self)
    }
    async loadComputed(spec: { legs: unknown[] }, interval: string, name?: string) {
      this.self.loads.push({ legs: [...spec.legs], interval, name })
    }
    tick(leg: number, price: number, time: number | null, volume?: number) {
      this.self.ticks.push([leg, price, time, volume])
    }
    resync() {}
    hoursArrived() {
      this.self.hours = (this.self.hours ?? 0) + 1
    }
    setStudies(studies: { vwap: boolean; ema: boolean }) {
      this.self.studies.push({ ...studies })
    }
    setAppMode() {}
    destroy() {}
  },
}))
vi.mock('@/sudarshan/live/useFrameLines', () => ({
  useFrameLines: (args: { instruments: unknown[]; mode: string }) => {
    made.subscribed.push(args)
    return { lines: made.lines, directions: new Map(), feed: made.feed }
  },
}))
/** The market's hours: how many reads were made, and how many more come back empty (failed). */
const hours = vi.hoisted(() => ({ reads: 0, failing: 0 }))
vi.mock('@/lib/trading/sessionHours', () => ({
  sessionCalendarFor: async () => {
    hours.reads += 1
    if (hours.failing > 0) {
      hours.failing -= 1
      return null
    }
    return new SessionCalendar({ timezone: 'Asia/Kolkata', sessions: ['0915-1530:23456'] })
  },
  // No failed fetch is cooling off in the book: the screen's own waits apply.
  sessionHoursRetryAt: () => null,
}))
vi.mock('@/sudarshan/access', () => ({
  usePriceAccess: () => ({ state: 'ready', apiKey: 'test-key' }),
}))

import ChartPage from './ChartPage'
// Loaded before the branch asks for it, so its lazy import answers from the module cache.
import './ComboChartPage'
import { CARRY_HELP, comboNow, NOT_TRADABLE_LINE } from './ComboParts'
import { SIDEWAYS_QUERY } from './usePhoneLayout'

/** The phone held on its side: the screen asks the browser, as a phone answers it. Restore it. */
function onItsSide() {
  return vi.spyOn(window, 'matchMedia').mockImplementation(
    (query: string) =>
      ({
        matches: query === SIDEWAYS_QUERY,
        media: query,
        addEventListener: () => {},
        removeEventListener: () => {},
      }) as unknown as MediaQueryList
  )
}

/** Epoch ms of a time in India on Tuesday 1 December 2026, a trading day. */
const ist = (h: number, m: number, s = 0) => Date.UTC(2026, 11, 1, h, m, s) - 19_800_000
const CE = 'NIFTY02DEC2625900CE'
const PE = 'NIFTY02DEC2625900PE'
const STRADDLE = `/chart?legs=NFO:${CE}*1,NFO:${PE}*1&tf=5m`

function line(symbol: string, ltp: number, prev: number, at: number): SymbolData {
  return {
    symbol,
    exchange: 'NFO',
    data: { ltp, prev_close: prev, volume: 12_000, last_trade_time: at, timestamp: String(at) },
    lastUpdate: at,
    updateSource: 'websocket',
  }
}

let where = ''
function Where() {
  const location = useLocation()
  where = `${location.pathname}${location.search}|${JSON.stringify(location.state ?? null)}`
  return null
}
let goBack: () => void = () => {}
function Back() {
  const navigate = useNavigate()
  goBack = () => navigate(-1)
  return null
}

async function show(path: string, before: string[] = []) {
  const view = render(
    <MemoryRouter initialEntries={[...before, path]}>
      <Routes>
        <Route path="/chart" element={<ChartPage />} />
        <Route path="/chart/:exchange/:symbol" element={<ChartPage />} />
        <Route path="*" element={<p>Elsewhere</p>} />
      </Routes>
      <Where />
      <Back />
    </MemoryRouter>
  )
  for (let i = 0; i < 5; i += 1) await act(async () => vi.advanceTimersByTimeAsync(10))
  return view
}

beforeEach(() => {
  vi.useFakeTimers({
    now: ist(10, 2),
    toFake: ['Date', 'setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'],
  })
  made.phoneCharts = 0
  made.charts.length = 0
  made.subscribed.length = 0
  made.lines = new Map([
    [`NFO:${CE}`, line(CE, 142.35, 130, ist(10, 1, 58))],
    [`NFO:${PE}`, line(PE, 88.1, 95, ist(10, 1, 59))],
  ])
  made.feed = { connected: true, fallback: false, epoch: 1 }
  hours.reads = 0
  hours.failing = 0
})
afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
  localStorage.clear()
})

describe('the branch at /chart?legs=', () => {
  it('mounts the combination chart and never the phone chart', async () => {
    await show(STRADDLE)
    expect(document.querySelector('[data-combo-chart]')).not.toBeNull()
    expect(made.phoneCharts).toBe(0)
    expect(
      screen.getByRole('heading', { name: 'NIFTY 25,900 straddle · 2 Dec' })
    ).toBeInTheDocument()
    expect(made.charts).toHaveLength(1)
    expect(made.charts[0].loads.at(-1)).toMatchObject({
      interval: '5m',
      legs: [
        { exchange: 'NFO', symbol: CE, side: 1, ratio: 1 },
        { exchange: 'NFO', symbol: PE, side: 1, ratio: 1 },
      ],
    })
    expect(made.subscribed.at(-1)?.mode).toBe('Quote')
    expect(screen.getByText(NOT_TRADABLE_LINE)).toBeInTheDocument()
    expect(screen.getByText(CARRY_HELP)).toBeInTheDocument()
  })

  it('says why a link cannot be read, and leads back to the Options page', async () => {
    await show(`/chart?legs=NSE:${CE}*1,NSE:${PE}*1`)
    expect(screen.getByRole('alert')).toHaveTextContent(
      'NSE is not an exchange an option combination trades on. Open a combination from the Options page.'
    )
    expect(screen.getByRole('link', { name: 'Back to Options' })).toHaveAttribute(
      'href',
      '/options'
    )
    expect(made.charts).toHaveLength(0)
  })

  it('hands each leg its tick once, with the running volume, and the server clock to the chart', async () => {
    await show(STRADDLE)
    const chart = made.charts[0]
    expect(chart.options.clock).toBeDefined()
    expect(chart.ticks).toEqual([
      [0, 142.35, Math.floor(ist(10, 1, 58) / 1000), 12_000],
      [1, 88.1, Math.floor(ist(10, 1, 59) / 1000), 12_000],
    ])
  })
})

describe('the value and its freshness', () => {
  it('shows the net premium and its change on the day, real-time while every leg ticks', async () => {
    await show(STRADDLE)
    const value = document.querySelector('[data-combo-value]')
    expect(value).toHaveTextContent('Net premium230.45+5.45 (+2.4%)')
    expect(screen.getByText('Real-time')).toBeInTheDocument()
  })

  it('never says real-time while one leg is quiet, and names it with its age', async () => {
    made.lines.set(`NFO:${PE}`, line(PE, 88.1, 95, ist(10, 1, 46)))
    await show(STRADDLE)
    expect(screen.queryByText('Real-time')).toBeNull()
    expect(screen.getByText(/No tick from 25,900 PE for 14s/)).toBeInTheDocument()
  })

  it('says the feed is reconnecting with the age when the connection is down', async () => {
    made.feed = { connected: false, fallback: false, epoch: 1 }
    await show(STRADDLE)
    expect(screen.queryByText('Real-time')).toBeNull()
    expect(screen.getByText(/Reconnecting/)).toBeInTheDocument()
  })

  it('says the market is closed, and when it opens', async () => {
    vi.setSystemTime(ist(16, 10))
    await show(STRADDLE)
    expect(screen.getByText('Market closed')).toBeInTheDocument()
    expect(screen.getByText('Opens Wed 09:15')).toBeInTheDocument()
    expect(screen.queryByText('Real-time')).toBeNull()
  })

  it('names the quiet leg on its side too, in the one strip (review L2)', async () => {
    const sideways = onItsSide()
    try {
      made.lines.set(`NFO:${PE}`, line(PE, 88.1, 95, ist(10, 1, 46)))
      await show(STRADDLE)
      const strip = screen.getByTestId('combo-strip')
      expect(strip).toHaveTextContent(/Stale · updated 14s ago/)
      expect(strip).toHaveTextContent('No tick from 25,900 PE')
      expect(screen.queryByText('Real-time')).toBeNull()
    } finally {
      sideways.mockRestore()
    }
  })

  it('reads the market hours again when a read fails, calmly, and stops once it has them (review L7)', async () => {
    vi.setSystemTime(ist(16, 10))
    hours.failing = 5
    await show(STRADDLE)
    expect(hours.reads).toBe(1)
    expect(screen.queryByText('Market closed')).toBeNull()
    // 30 s, 60 s, 120 s, 300 s apart, never sooner.
    const reads: number[] = []
    for (const wait of [30_000, 60_000, 120_000, 300_000]) {
      await act(async () => vi.advanceTimersByTimeAsync(wait - 1_000))
      reads.push(hours.reads)
      await act(async () => vi.advanceTimersByTimeAsync(1_000))
      reads.push(hours.reads)
    }
    expect(reads).toEqual([1, 2, 2, 3, 3, 4, 4, 5])
    expect(made.charts.at(-1)?.hours).toBeUndefined()
    expect(screen.queryByText('Market closed')).toBeNull()
    // The next try, five minutes on, has the hours: the screen says so, and asks no more.
    await act(async () => vi.advanceTimersByTimeAsync(300_000))
    expect(hours.reads).toBe(6)
    expect(screen.getByText('Market closed')).toBeInTheDocument()
    // The chart's candle clock is told, once: its own read failed with the first of these.
    expect(made.charts.at(-1)?.hours).toBe(1)
    await act(async () => vi.advanceTimersByTimeAsync(3_600_000))
    expect(hours.reads).toBe(6)
  })

  it('works out the line from each leg and its previous close, sold legs minus', () => {
    const spread = {
      legs: [
        { exchange: 'NFO', symbol: 'NIFTY02DEC2626000CE', side: 1 as const, ratio: 1 },
        { exchange: 'NFO', symbol: CE, side: -1 as const, ratio: 2 },
      ],
    }
    const lines = [line('NIFTY02DEC2626000CE', 40, 35, 0), line(CE, 142.35, 130, 0)]
    expect(comboNow(spread, lines)).toEqual({ value: -244.7, change: -19.7, percent: null })
    expect(comboNow(spread, [lines[0], undefined])).toBeNull()
  })
})

describe('Trade the legs', () => {
  it("opens a leg's strike sheet on the Options page, and Back comes back to the chart", async () => {
    await show(STRADDLE, ['/options/NFO/NIFTY'])
    fireEvent.click(screen.getByRole('button', { name: /^Trade 25,900 PE · 2 Dec: buy 1/ }))
    await act(async () => vi.advanceTimersByTimeAsync(10))
    expect(where).toBe(
      '/options/NFO/NIFTY?expiry=2026-12-02&strike=25900|{"sheet":"strike","strike":25900,"side":"pe"}'
    )
    await act(async () => goBack())
    for (let i = 0; i < 3; i += 1) await act(async () => vi.advanceTimersByTimeAsync(10))
    expect(where.startsWith(STRADDLE)).toBe(true)
  })

  it('changes the timeframe in the address, the legs kept', async () => {
    await show(STRADDLE)
    fireEvent.click(screen.getByRole('button', { name: '15m' }))
    for (let i = 0; i < 3; i += 1) await act(async () => vi.advanceTimersByTimeAsync(10))
    expect(where.split('|')[0]).toBe(`/chart?legs=NFO%3A${CE}*1%2CNFO%3A${PE}*1&tf=15m`)
    expect(made.charts.at(-1)?.loads.at(-1)?.interval).toBe('15m')
  })
})

describe('the studies row (N1.4, C2)', () => {
  it('starts with both off, and keeps a pick on this phone across a reload', async () => {
    const view = await show(STRADDLE)
    const vwap = screen.getByRole('button', { name: /^VWAP/ })
    expect(vwap).toHaveAttribute('aria-pressed', 'false')
    expect(made.charts[0].studies.at(-1)).toEqual({ vwap: false, ema: false })
    fireEvent.click(vwap)
    await act(async () => vi.advanceTimersByTimeAsync(10))
    expect(made.charts[0].studies.at(-1)).toEqual({ vwap: true, ema: false })
    expect(
      screen.getByText(/VWAP here is worked out from each leg's candles since 09:15/)
    ).toBeInTheDocument()
    view.unmount()
    await show(STRADDLE)
    expect(screen.getByRole('button', { name: /^VWAP/ })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: /^EMA 20/ })).toHaveAttribute('aria-pressed', 'false')
    expect(made.charts.at(-1)?.studies.at(-1)).toEqual({ vwap: true, ema: false })
  })

  it('keeps a pick for the visit when the phone refuses to store it', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('refused')
    })
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('refused')
    })
    await show(STRADDLE)
    fireEvent.click(screen.getByRole('button', { name: /^EMA 20/ }))
    await act(async () => vi.advanceTimersByTimeAsync(10))
    expect(screen.getByRole('button', { name: /^EMA 20/ })).toHaveAttribute('aria-pressed', 'true')
    expect(made.charts[0].studies.at(-1)).toEqual({ vwap: false, ema: true })
  })
})
