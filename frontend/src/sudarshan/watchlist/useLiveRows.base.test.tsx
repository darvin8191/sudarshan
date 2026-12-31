/**
 * v0.26.0: what a row's change is measured from, through the hook. Upstox's previous close moves on
 * to the session's own close after it, and a row then read 0.00%: the close before the session is
 * kept from the session, and a list first opened after it reads the daily candles, paced.
 */
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
/** What the quote read answers for each symbol, its previous close 0 as Upstox's is in the evening. */
const quotes = vi.hoisted(() => ({ prev: 0, ltp: 824 }))
vi.mock('@/api/trading', () => ({
  tradingApi: {
    getMultiQuotes: vi.fn(async (_key: string, symbols: Array<Record<string, string>>) => ({
      status: 'success',
      results: symbols.map((each) => ({
        ...each,
        data: {
          ltp: quotes.ltp,
          prev_close: quotes.prev,
          open: 0,
          high: 0,
          low: 0,
          volume: 0,
          oi: 0,
          bid: 0,
          ask: 0,
        },
      })),
    })),
  },
}))
const loadDailyBars = vi.fn()
vi.mock('@/sudarshan/chart/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/chart/api')>()),
  loadDailyBars: (...args: unknown[]) => loadDailyBars(...args),
}))

import type { WatchlistItem } from '@/api/watchlist'
import type { DayFacts } from '@/sudarshan/dashboard/marketPhase'
import { STORE_KEY, sessionBases } from '@/sudarshan/live/sessionBase'
import { MAX_READS, READS_PER_SECOND } from '@/sudarshan/live/useBaseReads'
import { frames, manualClock } from '@/test/frames'
import { feed } from '@/test/marketDataHarness'
import { cellsOf } from './figures'
import { entryFromSnapshot } from './sort'
import { useLiveRows } from './useLiveRows'

/** A time in India on a day of December 2026. */
const ist = (day: number, h: number, m: number, s = 0) =>
  Date.UTC(2026, 11, day, h, m, s) - 19_800_000
const bar = (day: string, close: number) => ({
  day,
  close,
  open: null,
  high: null,
  low: null,
  volume: null,
  oi: null,
})
const itemsOf = (count: number): WatchlistItem[] =>
  Array.from({ length: count }, (_, index) => ({
    id: index + 1,
    symbol: `S${index}`,
    exchange: 'NSE',
    position: index,
  }))

const market = { open: true as boolean | null }
const mount = (items: WatchlistItem[], dayFacts?: DayFacts | null) =>
  renderHook(() => useLiveRows({ items, apiKey: 'k', marketOpen: () => market.open, dayFacts }))
/** The hours of a day of December 2026, as the server gives them. */
const hoursOf = (day: number, tradingDay = true): DayFacts => ({
  day: `2026-12-${day}`,
  tradingDay,
  note: null,
  occasion: null,
  exchanges: tradingDay
    ? {
        NSE: {
          preOpen: ist(day, 9, 0),
          open: ist(day, 9, 15),
          close: ist(day, 15, 30),
          auctionUntil: null,
        },
      }
    : {},
  expiries: null,
  stockExpiries: null,
  nextOpen: null,
})

const pass = async (ms: number) => {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
    frames.flush()
  })
}
const goTo = async (at: number) => {
  vi.setSystemTime(at)
  await pass(1000)
}
/** A frame of a symbol, its price traded at `traded`. */
const push = async (symbol: string, ltp: number, prev: number, traded: number) => {
  act(() => feed.push(symbol, 'NSE', { ltp, prev_close: prev, last_trade_time: traded }))
  await pass(0)
}

beforeEach(() => {
  feed.reset()
  frames.install()
  manualClock()
  sessionBases.reset()
  market.open = true
  quotes.prev = 0
  quotes.ltp = 824
  loadDailyBars.mockReset()
  loadDailyBars.mockResolvedValue([bar('2026-12-15', 790), bar('2026-12-16', 800)])
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('an index that only a quote gives (E42)', () => {
  const NIFTY: WatchlistItem = { id: 1, symbol: 'NIFTY', exchange: 'NSE_INDEX', position: 0 }
  const MCX: WatchlistItem = { id: 1, symbol: 'GOLD', exchange: 'MCX', position: 0 }
  /** The list opened at a time while the market is shut, the quote at a level, its previous close 0. */
  const openAt = async (
    at: number,
    ltp: number,
    item = NIFTY,
    facts: DayFacts | null = hoursOf(17)
  ) => {
    market.open = false
    quotes.ltp = ltp
    vi.setSystemTime(at)
    const { result } = mount([item], facts)
    await pass(1000)
    return { view: result.current.rows[0].view, whose: result.current.whose }
  }

  it.each([
    ['before the open', ist(17, 8, 48), hoursOf(17)],
    ['in the pre-open, while it stands on its close', ist(17, 9, 5), hoursOf(17)],
    ['on a Sunday', ist(20, 8, 48), hoursOf(20, false)],
  ])("has the last session's change %s", async (_when, at, facts) => {
    const { view, whose } = await openAt(at, 800, NIFTY, facts)
    // The candles end with that session: its change is from the close before it.
    expect(view).toMatchObject({ ltp: 800, prevClose: 790, change: 10 })
    expect(whose).toBe('change on Wed 16 Dec')
    expect(loadDailyBars).toHaveBeenCalledTimes(1)
  })

  it('is measured from the last close once it moves in the pre-open, never from the one before', async () => {
    const { view, whose } = await openAt(ist(17, 9, 5), 808)
    expect(view).toMatchObject({ ltp: 808, prevClose: 800, change: 8 })
    expect(whose).toBe('change on Thu 17 Dec')
  })

  it('says the pre-open while it is under way, not that the market is closed (E76)', async () => {
    market.open = false
    const lineAt = async (at: number, facts: DayFacts | null) => {
      vi.setSystemTime(at)
      const { result, unmount } = mount([NIFTY], facts)
      await pass(1000)
      const { line } = result.current
      unmount()
      return line
    }
    const opens = ist(17, 9, 15)
    expect(await lineAt(ist(17, 9, 1), hoursOf(17))).toEqual({
      kind: 'closed',
      preOpenUntil: opens,
    })
    expect(await lineAt(ist(17, 8, 58), hoursOf(17))).toEqual({ kind: 'closed' })
    expect(await lineAt(ist(17, 9, 1), null)).toEqual({ kind: 'closed' }) // the hours are not read
    expect(await lineAt(ist(20, 9, 1), hoursOf(20, false))).toEqual({ kind: 'closed' })
  })

  it('is measured right by night too, before the candles have the last session', async () => {
    loadDailyBars.mockResolvedValue([bar('2026-12-14', 780), bar('2026-12-15', 790)])
    const { view, whose } = await openAt(ist(17, 0, 20), 800)
    expect(view).toMatchObject({ ltp: 800, prevClose: 790, change: 10 })
    expect(whose).toBeNull() // which day that was, nothing says
  })

  it("has the day's own change in the evening, before its first frame", async () => {
    const { view, whose } = await openAt(ist(17, 20, 0), 824)
    expect(view).toMatchObject({ prevClose: 800, change: 24 })
    expect(whose).toBe('change on Thu 17 Dec')
  })

  it.each([
    ['the hours are not read yet', NIFTY, null],
    ['it may trade on a day NSE does not', MCX, hoursOf(17)],
  ])('has none while %s', async (_why, item, facts) => {
    const { view } = await openAt(ist(17, 8, 48), 800, item, facts)
    expect(view).toMatchObject({ ltp: 800, prevClose: null, change: null })
    expect(loadDailyBars).not.toHaveBeenCalled()
  })

  it("leaves a mixed list's words as they were, also when the page is opened again", async () => {
    market.open = false
    quotes.ltp = 800
    vi.setSystemTime(ist(20, 8, 48)) // a Sunday: the last session is not the day before
    const items = [NIFTY, { ...itemsOf(1)[0], id: 2 }]
    const first = mount(items, hoursOf(20, false))
    await pass(0)
    await push('S0', 800, 800, ist(16, 15, 29, 58))
    await pass(1000)
    expect(first.result.current.rows.map((row) => row.view.prevClose)).toEqual([790, 790])
    expect(first.result.current.whose).toBe('change on Wed 16 Dec')
    expect(loadDailyBars).toHaveBeenCalledTimes(2)
    first.unmount()
    // Another visit: only what the phone kept is known.
    const kept = window.localStorage.getItem(STORE_KEY) as string
    sessionBases.reset()
    window.localStorage.setItem(STORE_KEY, kept)
    const again = mount(items, hoursOf(20, false))
    await pass(0)
    await push('S0', 800, 800, ist(16, 15, 29, 58))
    await pass(1000)
    expect(again.result.current.rows.map((row) => row.view.prevClose)).toEqual([790, 790])
    expect(again.result.current.whose).toBe('change on Wed 16 Dec')
    expect(loadDailyBars).toHaveBeenCalledTimes(2)
  })

  it('reads nothing for a share, whose first frame says its day', async () => {
    market.open = false
    vi.setSystemTime(ist(17, 8, 48))
    const { result } = mount(itemsOf(3), hoursOf(17))
    await pass(1000)
    expect(result.current.rows.map((row) => row.view.change)).toEqual([null, null, null])
    expect(loadDailyBars).not.toHaveBeenCalled()
  })
})

describe("a row's change after the close", () => {
  it("stays when the feed's previous close moves on to the session's own, and reads nothing", async () => {
    vi.setSystemTime(ist(17, 15, 28))
    quotes.prev = 800 // a quote carries it while the market is open
    const { result } = mount(itemsOf(1))
    await pass(0)
    await push('S0', 824, 800, ist(17, 15, 27, 59))
    expect(result.current.rows[0].view).toMatchObject({ ltp: 824, prevClose: 800, change: 24 })
    expect(result.current.whose).toBeNull() // the market is open: the change is the day's
    market.open = false
    quotes.prev = 0
    await goTo(ist(17, 15, 46))
    await push('S0', 824, 824, ist(17, 15, 44, 49))
    const [row] = result.current.rows
    expect(row.view.changePercent).toBeCloseTo(3)
    expect(row.base).toEqual({ close: 800, session: '2026-12-17', ask: false })
    expect(result.current.whose).toBe('change on Thu 17 Dec')
    // Overnight and in the next pre-open, until the share itself trades.
    await goTo(ist(18, 9, 5))
    await push('S0', 824, 824, ist(17, 15, 44, 49))
    expect(result.current.rows[0].view.changePercent).toBeCloseTo(3)
    await push('S0', 832.24, 824, ist(18, 9, 8))
    expect(result.current.rows[0].view.changePercent).toBeCloseTo(1)
    expect(loadDailyBars).not.toHaveBeenCalled()
  })

  it('shows a true 0.00% while the market is open, and after it closed there', async () => {
    vi.setSystemTime(ist(17, 15, 28))
    const { result } = mount(itemsOf(1))
    await pass(0)
    await push('S0', 800, 800, ist(17, 15, 27, 59))
    expect(result.current.rows[0].view).toMatchObject({ change: 0, changePercent: 0 })
    market.open = false
    await goTo(ist(17, 15, 46))
    await push('S0', 800, 800, ist(17, 15, 44, 49))
    expect(result.current.rows[0].view).toMatchObject({ change: 0, changePercent: 0 })
  })

  it('first seen in the evening: no change, then the one from the daily candles, read once', async () => {
    market.open = false
    vi.setSystemTime(ist(17, 20, 0))
    let land: (bars: unknown) => void = () => {}
    loadDailyBars.mockReturnValueOnce(
      new Promise((resolve) => {
        land = resolve
      })
    )
    const items = itemsOf(1)
    const { result, unmount } = mount(items)
    await pass(0)
    await push('S0', 824, 824, ist(17, 15, 29, 58))
    expect(result.current.rows[0].view).toMatchObject({ ltp: 824, prevClose: null, change: null })
    expect(loadDailyBars).toHaveBeenCalledWith('k', 'S0', 'NSE', '2026-12-07', '2026-12-16')
    land([bar('2026-12-15', 790), bar('2026-12-16', 800)])
    await pass(0)
    const [row] = result.current.rows
    expect(row.view.changePercent).toBeCloseTo(3)
    // The "Prev" figure and a sort on the change take the same close.
    const [prev] = cellsOf(['prev'], 'S0', 'NSE', row.snap, row.line, undefined, row.view.prevClose)
    expect(prev).toMatchObject({ state: 'value', text: '800.00' })
    expect(entryFromSnapshot(row, row.snap, 'close').changePercent).toBeCloseTo(3)
    await pass(5_000)
    unmount()
    // The list opened again: a line starts empty, as the real manager's does, until its first frame.
    const again = mount(items)
    await pass(0)
    await push('S0', 824, 824, ist(17, 15, 29, 58))
    await pass(1000)
    expect(again.result.current.rows[0].view.changePercent).toBeCloseTo(3)
    expect(loadDailyBars).toHaveBeenCalledTimes(1)
  })

  it("a share's official close that is not its last trade is not taken for the day before's", async () => {
    market.open = false
    vi.setSystemTime(ist(17, 20, 0))
    const { result } = mount(itemsOf(1))
    await pass(0)
    await push('S0', 824, 825.65, ist(17, 15, 29, 58))
    await pass(0)
    expect(result.current.rows[0].view.changePercent).toBeCloseTo(3)
  })

  it("a share that did not trade in the exchange's last session shows no change of an older one", async () => {
    market.open = false
    vi.setSystemTime(ist(17, 20, 0))
    // S0 last traded on Wednesday, listed before S1, whose frame says Thursday had a session.
    loadDailyBars.mockImplementation(async (_key: string, symbol: string) =>
      symbol === 'S0'
        ? [bar('2026-12-15', 50), bar('2026-12-16', 55)]
        : [bar('2026-12-15', 790), bar('2026-12-16', 800)]
    )
    const { result } = mount(itemsOf(2))
    await pass(0)
    act(() => {
      feed.push('S0', 'NSE', { ltp: 55, prev_close: 55, last_trade_time: ist(16, 15, 19) })
      feed.push('S1', 'NSE', { ltp: 824, prev_close: 824, last_trade_time: ist(17, 15, 29) })
    })
    await pass(0) // both frames are drawn, and the first read goes out
    await pass(1000) // the second a quarter of a second later
    expect(result.current.rows.map((row) => row.base?.session)).toEqual([
      '2026-12-17',
      '2026-12-17',
    ])
    expect(result.current.rows[0].view).toMatchObject({ change: 0, changePercent: 0 })
    expect(result.current.rows[1].view.changePercent).toBeCloseTo(3)
    expect(loadDailyBars).toHaveBeenCalledTimes(2)
  })

  it('a read that fails leaves the row as it is, and is not repeated while the list is open', async () => {
    market.open = false
    vi.setSystemTime(ist(17, 20, 0))
    loadDailyBars.mockResolvedValue(null)
    const { result } = mount(itemsOf(2))
    await pass(0)
    await push('S0', 824, 824, ist(17, 15, 29, 58)) // nothing to show
    await push('S1', 824, 810, ist(17, 15, 29, 58)) // a figure that may be right
    await pass(10_000)
    expect(result.current.rows.map((row) => row.view.prevClose)).toEqual([null, 810])
    expect(loadDailyBars).toHaveBeenCalledTimes(2)
  })
})

describe('the daily reads behind it', () => {
  it(`are ${READS_PER_SECOND} a second and at most ${MAX_READS} for a list, rows with nothing to show first`, async () => {
    market.open = false
    vi.setSystemTime(ist(17, 20, 0))
    loadDailyBars.mockResolvedValue(null)
    const count = MAX_READS + 10
    const { result } = mount(itemsOf(count))
    await pass(0)
    act(() => {
      for (let i = 0; i < count; i += 1)
        feed.push(`S${i}`, 'NSE', {
          ltp: 824,
          prev_close: i % 2 === 0 ? 810 : 824,
          last_trade_time: ist(17, 15, 29, 58),
        })
    })
    await pass(0)
    const first = loadDailyBars.mock.calls.length
    await pass(1000)
    expect(loadDailyBars.mock.calls.length - first).toBe(READS_PER_SECOND)
    expect(loadDailyBars.mock.calls.slice(0, 5).map((call) => call[1])).toEqual([
      'S1',
      'S3',
      'S5',
      'S7',
      'S9',
    ])
    await pass(60_000)
    expect(loadDailyBars).toHaveBeenCalledTimes(MAX_READS)
    expect(result.current.rows).toHaveLength(count)
  })

  it('wait while the page is hidden', async () => {
    market.open = false
    vi.setSystemTime(ist(17, 20, 0))
    let visibility: DocumentVisibilityState = 'hidden'
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      get: () => visibility,
    })
    try {
      mount(itemsOf(1))
      await pass(0)
      await push('S0', 824, 824, ist(17, 15, 29, 58))
      await pass(5_000)
      expect(loadDailyBars).not.toHaveBeenCalled()
      visibility = 'visible'
      act(() => void document.dispatchEvent(new Event('visibilitychange')))
      await pass(1000)
      expect(loadDailyBars).toHaveBeenCalledTimes(1)
    } finally {
      Reflect.deleteProperty(document, 'visibilityState')
    }
  })

  it('are not made for a list whose change is from today’s open', async () => {
    market.open = false
    vi.setSystemTime(ist(17, 20, 0))
    const items = itemsOf(1)
    renderHook(() =>
      useLiveRows({ items, apiKey: 'k', marketOpen: () => market.open, basis: 'open' })
    )
    await pass(0)
    await push('S0', 824, 824, ist(17, 15, 29, 58))
    await pass(2_000)
    expect(loadDailyBars).not.toHaveBeenCalled()
  })
})
