/**
 * The index strip, live. The market-data manager is replaced by the shared
 * test harness and everything above it is real, `useMarketData` included, so
 * these pin what the owner sees: levels that move with each tick, a change
 * that stays on the previous close, a stale mark that appears only when ticks
 * are due and missing, and subscriptions that close when the strip goes away.
 */
import { act, render as renderBare, screen } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))

const getMultiQuotes = vi.fn()
vi.mock('@/api/trading', () => ({
  tradingApi: { getMultiQuotes: (...args: unknown[]) => getMultiQuotes(...args) },
}))
// v0.25.0: the daily candles a tile reads its last session's base from, when nothing else has it.
const loadDailyBars = vi.fn()
vi.mock('@/sudarshan/chart/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/chart/api')>()),
  loadDailyBars: (...args: unknown[]) => loadDailyBars(...args),
}))

import { sessionBases } from '@/sudarshan/live/sessionBase'
import { at, serverFacts } from '@/test/dayFacts'
import { feed } from '@/test/marketDataHarness'
import { IndexStrip, SNAPSHOT_MAX_AGE_MS } from './IndexStrip'
import { resetDashboardIndicesForTests, setDashboardIndex } from './indexChoice'
import { STALE_MS } from './live'
import { readDayFacts } from './marketPhase'

const MINUS = '−'

/** Inside a router, since each tile links to its index's phone chart. */
const render = (ui: ReactElement) => renderBare(ui, { wrapper: MemoryRouter })
const OPEN = () => true
const CLOSED = () => false

function quote(symbol: string, ltp: number, prev_close: number) {
  return {
    symbol,
    exchange: 'NSE_INDEX',
    data: { ltp, prev_close, open: 0, high: 0, low: 0, volume: 0, oi: 0, bid: 0, ask: 0 },
  }
}

const ANSWER = {
  status: 'success',
  results: [
    quote('NIFTY', 25874.3, 25714.85),
    quote('BANKNIFTY', 57912.15, 58016.6),
    quote('INDIAVIX', 11.42, 11.79),
  ],
}

const SUBSCRIPTIONS = ['NSE_INDEX:NIFTY:LTP', 'NSE_INDEX:BANKNIFTY:LTP', 'NSE_INDEX:INDIAVIX:LTP']

/** Let the quote call's promise settle inside React's act. */
async function settle() {
  await act(async () => {
    for (let i = 0; i < 5; i += 1) await Promise.resolve()
  })
}

/** Move the fake clock on, running every timer due on the way. */
async function pass(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

function tick(symbol: string, ltp: number, source: 'websocket' | 'rest' = 'websocket') {
  act(() => feed.push(symbol, 'NSE_INDEX', { ltp }, source))
}

const tiles = () => screen.getAllByRole('listitem')
const line = (container: HTMLElement) => container.querySelector('[data-feed]')

/** The three the strip always showed, which these tests were written on: chosen, as in Display. */
const THREE = ['NIFTY', 'BANKNIFTY', 'INDIAVIX']
const choose = (symbols: string[]) => {
  localStorage.setItem('sudarshan-dashboard-indices', JSON.stringify(symbols))
  resetDashboardIndicesForTests()
}

beforeEach(() => {
  feed.reset()
  getMultiQuotes.mockReset()
  getMultiQuotes.mockResolvedValue(ANSWER)
  loadDailyBars.mockReset()
  loadDailyBars.mockResolvedValue(null)
  sessionBases.reset()
  choose(THREE)
})

afterEach(() => {
  vi.useRealTimers()
})

describe('IndexStrip', () => {
  it('says the pre-open, not Market closed, from 09:00 to 09:15 while the tiles move (v0.25.0)', async () => {
    vi.useFakeTimers()
    vi.setSystemTime(at('2026-11-16', '09:04'))
    const facts = readDayFacts(serverFacts('2026-11-16'))
    const { container } = render(<IndexStrip apiKey="key" marketOpen={CLOSED} dayFacts={facts} />)
    await settle()
    tick('NIFTY', 25890.5)
    expect(tiles()[0]).toHaveTextContent('NIFTY 5025,890.50')
    expect(line(container)).toHaveAttribute('data-feed', 'pre-open')
    expect(line(container)).toHaveTextContent('Pre-open · opens 09:15')
    // From the open, the calendar's word: the line follows the market as it opens.
    await pass(at('2026-11-16', '09:15') - Date.now())
    expect(line(container)).not.toHaveTextContent('Pre-open')
    // Before 09:00 and on a day that does not trade, the market is closed.
    vi.setSystemTime(at('2026-11-16', '08:30'))
    await pass(1000)
    expect(line(container)).toHaveTextContent('Market closed')
  })

  it('shows the REST read until the first tick, with the change on the previous close', async () => {
    const { container } = render(<IndexStrip apiKey="key" marketOpen={CLOSED} />)
    await settle()

    expect(tiles().map((tile) => tile.textContent)).toEqual([
      'NIFTY 5025,874.30+0.62%',
      `NIFTY BANK57,912.15${MINUS}0.18%`,
      `INDIA VIX11.42${MINUS}3.14%`,
    ])
    expect(tiles()[0].querySelector('[data-direction]')).toHaveAttribute('data-direction', 'up')
    expect(tiles()[1].querySelector('[data-direction]')).toHaveAttribute('data-direction', 'down')
    expect(getMultiQuotes).toHaveBeenCalledWith('key', [
      { symbol: 'NIFTY', exchange: 'NSE_INDEX' },
      { symbol: 'BANKNIFTY', exchange: 'NSE_INDEX' },
      { symbol: 'INDIAVIX', exchange: 'NSE_INDEX' },
    ])
    expect(line(container)).toHaveTextContent('Market closed')
  })

  it('moves with every tick on the shared feed, and keeps the change on the previous close', async () => {
    const { container } = render(<IndexStrip apiKey="key" marketOpen={OPEN} />)
    await settle()
    expect(feed.live()).toEqual(SUBSCRIPTIONS)

    tick('NIFTY', 25900)
    expect(tiles()[0]).toHaveTextContent('NIFTY 5025,900.00+0.72%')
    expect(line(container)).toHaveAttribute('data-feed', 'live')
    expect(line(container)).toHaveTextContent('Real-time')

    tick('NIFTY', 25650.5)
    expect(tiles()[0]).toHaveTextContent(`NIFTY 5025,650.50${MINUS}0.25%`)
    expect(tiles()[0].querySelector('[data-direction]')).toHaveAttribute('data-direction', 'down')
    // One read for the previous close, then ticks only.
    expect(getMultiQuotes).toHaveBeenCalledTimes(1)
  })

  it("measures the change from a tick's previous close once a tick carries one (M11.3)", async () => {
    render(<IndexStrip apiKey="key" marketOpen={OPEN} />)
    await settle()

    act(() => feed.push('NIFTY', 'NSE_INDEX', { ltp: 25900, prev_close: 25800 }))
    expect(tiles()[0]).toHaveTextContent('NIFTY 5025,900.00+0.39%')
    // A later frame without it keeps it: the manager keeps every field.
    tick('NIFTY', 25750)
    expect(tiles()[0]).toHaveTextContent(`NIFTY 5025,750.00${MINUS}0.19%`)
    // The other tiles, whose ticks carry none, keep the read's.
    tick('BANKNIFTY', 58016.6)
    expect(tiles()[1]).toHaveTextContent('NIFTY BANK58,016.600.00%')
  })

  it('ignores a tick older than the REST read, which is newer', async () => {
    render(<IndexStrip apiKey="key" marketOpen={OPEN} />)
    await settle()

    act(() => feed.push('NIFTY', 'NSE_INDEX', { ltp: 25000 }, 'websocket', Date.now() - 5000))
    expect(tiles()[0]).toHaveTextContent('25,874.30')
  })

  it('never says "Live" on a REST fallback price, however fresh', async () => {
    const { container } = render(<IndexStrip apiKey="key" marketOpen={OPEN} />)
    await settle()

    tick('NIFTY', 25901, 'rest')
    expect(tiles()[0]).toHaveTextContent('25,901.00')
    expect(line(container)).toHaveAttribute('data-feed', 'delayed')
    expect(line(container)).toHaveTextContent(/^Updated \ds ago$/)
  })

  it('mutes a level and marks it with a clock once NSE is open and nothing has come for ten seconds', async () => {
    vi.useFakeTimers()
    const { container } = render(<IndexStrip apiKey="key" marketOpen={OPEN} />)
    await settle()
    tick('NIFTY', 25900)
    expect(container.querySelectorAll('[data-stale]')).toHaveLength(0)

    await pass(STALE_MS + 1000)
    expect(container.querySelectorAll('[data-stale]')).toHaveLength(3)
    expect(screen.getAllByText('Stale')).toHaveLength(3)
    expect(tiles()[0].querySelector('.sd-display')).toHaveClass('text-muted-foreground')
    expect(line(container)).toHaveAttribute('data-feed', 'stale')
    expect(line(container)).toHaveTextContent('Stale · updated 11s ago')

    tick('NIFTY', 25901)
    expect(tiles()[0]).not.toHaveAttribute('data-stale')
    expect(line(container)).toHaveTextContent('Real-time')
  })

  it('leaves a quiet index unmarked while the others tick, and marks every one when the feed stops', async () => {
    vi.useFakeTimers()
    const { container } = render(<IndexStrip apiKey="key" marketOpen={OPEN} />)
    await settle()
    tick('INDIAVIX', 11.4)
    for (let second = 0; second < 20; second += 2) {
      tick('NIFTY', 25900 + second)
      tick('BANKNIFTY', 57900 + second)
      await pass(2000)
    }
    expect(container.querySelectorAll('[data-stale]')).toHaveLength(0)
    expect(line(container)).toHaveTextContent('Real-time')

    await pass(STALE_MS + 1000)
    expect(container.querySelectorAll('[data-stale]')).toHaveLength(3)
  })

  it('says it is reconnecting while the feed is down, and is Live again with the next tick', async () => {
    const { container } = render(<IndexStrip apiKey="key" marketOpen={OPEN} />)
    await settle()
    tick('NIFTY', 25900)
    expect(line(container)).toHaveTextContent('Real-time')

    act(() =>
      feed.setState({ connectionState: 'connecting', isConnected: false, isAuthenticated: false })
    )
    expect(line(container)).toHaveAttribute('data-feed', 'connecting')
    expect(line(container)).toHaveTextContent(/^Reconnecting · updated \ds ago$/)

    act(() =>
      feed.setState({ connectionState: 'authenticated', isConnected: true, isAuthenticated: true })
    )
    tick('NIFTY', 25901)
    expect(line(container)).toHaveTextContent('Real-time')
  })

  it('says it is connecting before the first tick, not reconnecting', async () => {
    feed.setState({ connectionState: 'connecting', isConnected: false, isAuthenticated: false })
    const { container } = render(<IndexStrip apiKey="key" marketOpen={OPEN} />)
    await settle()
    expect(line(container)).toHaveTextContent(/^Connecting$/)
  })

  it('marks nothing stale while the market is closed, and says it is closed', async () => {
    vi.useFakeTimers()
    const { container } = render(<IndexStrip apiKey="key" marketOpen={CLOSED} />)
    await settle()

    await pass(60_000)
    expect(container.querySelectorAll('[data-stale]')).toHaveLength(0)
    expect(line(container)).toHaveTextContent('Market closed')
  })

  it("opens each index's phone chart from its tile (M4.15)", async () => {
    render(<IndexStrip apiKey="key" marketOpen={CLOSED} />)
    await settle()

    const links = tiles().map((tile) => tile.querySelector('a'))
    expect(links.map((link) => link?.getAttribute('href'))).toEqual([
      '/chart/NSE_INDEX/NIFTY',
      '/chart/NSE_INDEX/BANKNIFTY',
      '/chart/NSE_INDEX/INDIAVIX',
    ])
    expect(screen.getByRole('link', { name: 'Open the chart for NIFTY on NSE_INDEX' })).toBe(
      links[0]
    )
    // The figures stay outside the link, read as they are.
    expect(links[0]).toHaveTextContent(/^NIFTY 50$/)
  })

  it('closes every subscription when it goes away', async () => {
    const { unmount } = render(<IndexStrip apiKey="key" marketOpen={OPEN} />)
    await settle()
    expect(feed.live()).toEqual(SUBSCRIPTIONS)

    unmount()
    expect(feed.live()).toEqual([])
    expect(feed.closed.sort()).toEqual([...SUBSCRIPTIONS].sort())
  })

  it('asks nothing, opens nothing and shows nothing without an API key', async () => {
    const { container } = render(<IndexStrip apiKey={null} marketOpen={OPEN} />)
    await settle()

    expect(container).toBeEmptyDOMElement()
    expect(getMultiQuotes).not.toHaveBeenCalled()
    expect(feed.opened).toEqual([])
  })

  it('shows no change rather than a wrong one when the previous close is missing', async () => {
    getMultiQuotes.mockResolvedValue({ status: 'success', results: [quote('NIFTY', 25874.3, 0)] })
    render(<IndexStrip apiKey="key" marketOpen={CLOSED} />)
    await settle()

    const [nifty, bank] = tiles()
    expect(nifty).toHaveTextContent(/^NIFTY 5025,874\.30$/)
    expect(bank).toHaveTextContent('Not available')
  })

  it('says so when the quotes cannot be read and nothing has ticked', async () => {
    getMultiQuotes.mockRejectedValue(new Error('network'))
    render(<IndexStrip apiKey="key" marketOpen={OPEN} />)
    await settle()

    expect(screen.getByText('Index prices are not available right now.')).toBeInTheDocument()
    expect(screen.getAllByText('Not available')).toHaveLength(3)

    tick('NIFTY', 25900)
    expect(screen.queryByText('Index prices are not available right now.')).toBeNull()
    expect(tiles()[0]).toHaveTextContent(/^NIFTY 5025,900\.00$/)
  })

  it('never reads on a timer, only when NSE opens or closes and on a reconnect after ten minutes', async () => {
    vi.useFakeTimers()
    const { rerender } = render(<IndexStrip apiKey="key" marketOpen={CLOSED} />)
    await settle()
    expect(getMultiQuotes).toHaveBeenCalledTimes(1)

    await pass(5 * 60_000)
    expect(getMultiQuotes).toHaveBeenCalledTimes(1)

    // A reconnect soon after a read changes nothing.
    act(() => feed.setState({ connectionEpoch: 2 }))
    await settle()
    expect(getMultiQuotes).toHaveBeenCalledTimes(1)

    // The open: the previous close moves on.
    rerender(<IndexStrip apiKey="key" marketOpen={OPEN} />)
    await settle()
    expect(getMultiQuotes).toHaveBeenCalledTimes(2)

    await pass(SNAPSHOT_MAX_AGE_MS + 1000)
    expect(getMultiQuotes).toHaveBeenCalledTimes(2)
    act(() => feed.setState({ connectionEpoch: 3 }))
    await settle()
    expect(getMultiQuotes).toHaveBeenCalledTimes(3)
  })

  it('shows NIFTY 50, NIFTY BANK, INDIA VIX and SENSEX until the owner chooses (D8)', async () => {
    localStorage.clear()
    resetDashboardIndicesForTests()
    render(<IndexStrip apiKey="key" marketOpen={CLOSED} />)
    await settle()
    expect(screen.getAllByRole('link').map((link) => link.textContent)).toEqual([
      'NIFTY 50',
      'NIFTY BANK',
      'INDIA VIX',
      'SENSEX',
    ])
    expect(getMultiQuotes).toHaveBeenCalledWith('key', [
      { symbol: 'NIFTY', exchange: 'NSE_INDEX' },
      { symbol: 'BANKNIFTY', exchange: 'NSE_INDEX' },
      { symbol: 'INDIAVIX', exchange: 'NSE_INDEX' },
      { symbol: 'SENSEX', exchange: 'BSE_INDEX' },
    ])
    // More than three: the strip scrolls inside itself, three and a part to a phone's width.
    expect(screen.getByTestId('index-strip').className).toContain('overflow-x-auto')
    expect(screen.getByTestId('index-strip').className).toContain('no-scrollbar')
    expect(screen.getAllByRole('link')[3].getAttribute('href')).toContain('BSE_INDEX/SENSEX')
  })

  it("gives the three long-named indices their contracts' name, which a phone's tile holds whole", async () => {
    choose(['FINNIFTY', 'MIDCPNIFTY', 'NIFTYNXT50'])
    render(<IndexStrip apiKey="key" marketOpen={CLOSED} />)
    await settle()
    expect(screen.getAllByRole('link').map((link) => link.textContent)).toEqual([
      'FINNIFTY',
      'MIDCPNIFTY',
      'NIFTYNXT50',
    ])
  })

  it('follows the choice as it changes, reading and subscribing the new set once', async () => {
    render(<IndexStrip apiKey="key" marketOpen={CLOSED} />)
    await settle()
    expect(tiles()).toHaveLength(3)
    expect(screen.getByTestId('index-strip').className).toContain('grid-cols-3')
    getMultiQuotes.mockClear()
    act(() => void setDashboardIndex('BANKEX', true))
    await settle()
    expect(screen.getAllByRole('link').map((link) => link.textContent)).toEqual([
      'NIFTY 50',
      'NIFTY BANK',
      'INDIA VIX',
      'BANKEX',
    ])
    expect(getMultiQuotes).toHaveBeenCalledTimes(1)
    act(() => feed.push('BANKEX', 'BSE_INDEX', { ltp: 61_250.4 }, 'websocket'))
    expect(tiles()[3]).toHaveTextContent('61,250.40')
  })

  it('reads nothing while the page is hidden, and reads once when it is shown (SCR-F)', async () => {
    vi.useFakeTimers()
    let visibility: DocumentVisibilityState = 'visible'
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      get: () => visibility,
    })
    const page = (state: DocumentVisibilityState) => {
      visibility = state
      act(() => {
        document.dispatchEvent(new Event('visibilitychange'))
      })
    }
    try {
      const { rerender } = render(<IndexStrip apiKey="key" marketOpen={CLOSED} />)
      await settle()
      expect(getMultiQuotes).toHaveBeenCalledTimes(1)

      page('hidden')
      // Left open overnight in a hidden tab: NSE opens, and the feed signs in again later.
      rerender(<IndexStrip apiKey="key" marketOpen={OPEN} />)
      await settle()
      await pass(SNAPSHOT_MAX_AGE_MS + 1000)
      act(() => feed.setState({ connectionEpoch: 2 }))
      await settle()
      expect(getMultiQuotes).toHaveBeenCalledTimes(1)

      page('visible')
      await settle()
      expect(getMultiQuotes).toHaveBeenCalledTimes(2)
    } finally {
      Reflect.deleteProperty(document, 'visibilityState')
    }
  })

  it('reads the open it missed while hidden on a quick return, though the last read is young (SCR-F)', async () => {
    vi.useFakeTimers()
    let visibility: DocumentVisibilityState = 'visible'
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      get: () => visibility,
    })
    const page = (state: DocumentVisibilityState) => {
      visibility = state
      act(() => {
        document.dispatchEvent(new Event('visibilitychange'))
      })
    }
    try {
      const { rerender } = render(<IndexStrip apiKey="key" marketOpen={CLOSED} />)
      await settle()
      page('hidden')
      rerender(<IndexStrip apiKey="key" marketOpen={OPEN} />)
      await pass(10_000)
      expect(getMultiQuotes).toHaveBeenCalledTimes(1)
      page('visible')
      await settle()
      // The previous close moved on at the open: that read is owed, however young the last.
      expect(getMultiQuotes).toHaveBeenCalledTimes(2)
    } finally {
      Reflect.deleteProperty(document, 'visibilityState')
    }
  })
})

/**
 * v0.25.0: on Mon 14 Dec INDIA VIX lost its change line after the close, and after 16:00 no tile
 * had one (NIFTY 50 showed +0.04% at 15:42). A previous close that reads 0, or the session's own
 * close, measures nothing: a tile keeps the day's change until the next session brings its own.
 */
describe("IndexStrip after the close: the day's change stays (v0.25.0)", () => {
  const facts = readDayFacts(serverFacts('2026-11-17'))
  const BARS = [
    { day: '2026-11-12', close: 25700.1 },
    { day: '2026-11-13', close: 25750.25 },
    { day: '2026-11-16', close: 25920 },
  ].map((bar) => ({ ...bar, open: null, high: null, low: null, volume: null, oi: null }))

  it('keeps the change it had when a later read or tick carries no previous close', async () => {
    vi.useFakeTimers()
    vi.setSystemTime(at('2026-11-17', '15:42'))
    getMultiQuotes.mockResolvedValue({
      status: 'success',
      results: [quote('NIFTY', 25931.5, 25920), quote('INDIAVIX', 14.22, 14.97)],
    })
    const { rerender } = render(<IndexStrip apiKey="key" marketOpen={OPEN} dayFacts={facts} />)
    await settle()
    act(() => feed.push('NIFTY', 'NSE_INDEX', { ltp: 25931.5, prev_close: 25920 }))
    expect(tiles()[0]).toHaveTextContent('NIFTY 5025,931.50+0.04%')
    expect(tiles()[2]).toHaveTextContent(`INDIA VIX14.22${MINUS}5.01%`)
    // After the close: the quote fallback and the next read carry 0, the feed the session's own close.
    getMultiQuotes.mockResolvedValue({
      status: 'success',
      results: [quote('NIFTY', 25931.5, 0), quote('INDIAVIX', 14.22, 0)],
    })
    await pass(at('2026-11-17', '16:05') - Date.now())
    rerender(<IndexStrip apiKey="key" marketOpen={CLOSED} dayFacts={facts} />)
    await settle()
    act(() => feed.push('NIFTY', 'NSE_INDEX', { ltp: 25931.5, prev_close: 0 }, 'rest'))
    act(() => feed.push('INDIAVIX', 'NSE_INDEX', { ltp: 14.22, prev_close: 14.22 }))
    expect(getMultiQuotes).toHaveBeenCalledTimes(2)
    expect(tiles()[0]).toHaveTextContent('NIFTY 5025,931.50+0.04%')
    expect(tiles()[2]).toHaveTextContent(`INDIA VIX14.22${MINUS}5.01%`)
    expect(tiles()[2].querySelector('[data-direction]')).toHaveAttribute('data-direction', 'down')
    expect(loadDailyBars).not.toHaveBeenCalled()
  })

  it("a page opened after the close reads the last session's base from the daily candles", async () => {
    vi.useFakeTimers()
    vi.setSystemTime(at('2026-11-17', '16:30'))
    getMultiQuotes.mockResolvedValue({
      status: 'success',
      results: [quote('NIFTY', 25931.5, 0), quote('INDIAVIX', 14.22, 14.22)],
    })
    loadDailyBars.mockResolvedValue(BARS)
    render(<IndexStrip apiKey="key" marketOpen={CLOSED} dayFacts={facts} />)
    await settle()
    await settle()
    // Today traded and has closed: its change is from the last daily close before today.
    expect(tiles()[0]).toHaveTextContent('NIFTY 5025,931.50+0.04%')
    expect(loadDailyBars).toHaveBeenCalledWith(
      'key',
      'NIFTY',
      'NSE_INDEX',
      '2026-11-07',
      '2026-11-16'
    )
  })

  it("before the open the base is the close before the last session's, so a tile shows that session's change", async () => {
    vi.useFakeTimers()
    vi.setSystemTime(at('2026-11-17', '08:30'))
    getMultiQuotes.mockResolvedValue({
      status: 'success',
      results: [quote('NIFTY', 25920, 25920)],
    })
    loadDailyBars.mockResolvedValue(BARS)
    render(<IndexStrip apiKey="key" marketOpen={CLOSED} dayFacts={facts} />)
    await settle()
    await settle()
    // Monday 16 Nov closed at 25,920.00, from Friday's 25,750.25.
    expect(tiles()[0]).toHaveTextContent('NIFTY 5025,920.00+0.66%')
  })
})

/**
 * v0.26.0: INDIA VIX first seen after the close, with the feed's previous close already its own
 * last value, had no change line; and nothing said whose change a tile shows while the market is
 * shut. Monday 16 and Tuesday 17 November 2026, invented prices.
 */
describe("IndexStrip while the market is shut: the last session's change, named (v0.26.0)", () => {
  const facts = readDayFacts(serverFacts('2026-11-17'))
  const bars = (...closes: Array<[string, number]>) =>
    closes.map(([day, close]) => ({
      day,
      close,
      open: null,
      high: null,
      low: null,
      volume: null,
      oi: null,
    }))
  const CANDLES: Record<string, ReturnType<typeof bars>> = {
    NIFTY: bars(['2026-11-13', 25750.25], ['2026-11-16', 25920]),
    BANKNIFTY: bars(['2026-11-13', 58000], ['2026-11-16', 57900]),
    INDIAVIX: bars(['2026-11-13', 14.5], ['2026-11-16', 14.97]),
  }
  const words = () => screen.queryByTestId('index-change-of')?.textContent ?? null
  /** An index's frame: its value, the feed's previous close and when the value was made. */
  const frame = (symbol: string, ltp: number, prev: number, when: number) =>
    act(() => feed.push(symbol, 'NSE_INDEX', { ltp, prev_close: prev, last_trade_time: when }))
  /** Quotes as they are after 16:00: no previous close. */
  const evening = (nifty: number, bank: number, vix: number) =>
    getMultiQuotes.mockResolvedValue({
      status: 'success',
      results: [quote('NIFTY', nifty, 0), quote('BANKNIFTY', bank, 0), quote('INDIAVIX', vix, 0)],
    })

  beforeEach(() => {
    vi.useFakeTimers()
    // Daily candles up to the day asked for, as the server answers.
    loadDailyBars.mockImplementation(async (_key, symbol, _exchange, _from, to) =>
      CANDLES[symbol as string].filter((bar) => bar.day <= to)
    )
  })

  it("opened in the evening: every tile, INDIA VIX too, has the day's change, and the line names the day", async () => {
    vi.setSystemTime(at('2026-11-17', '18:30'))
    evening(25931.5, 57842.1, 14.22)
    render(<IndexStrip apiKey="key" marketOpen={CLOSED} dayFacts={facts} />)
    await settle()
    const closed = at('2026-11-17', '15:44')
    frame('NIFTY', 25931.5, 25931.5, closed) // moved on to its own closing value
    frame('BANKNIFTY', 57842.1, 57900, closed) // not moved on
    frame('INDIAVIX', 14.22, 14.22, closed)
    await pass(2000)
    expect(tiles().map((tile) => tile.textContent)).toEqual([
      'NIFTY 5025,931.50+0.04%',
      `NIFTY BANK57,842.10${MINUS}0.10%`,
      `INDIA VIX14.22${MINUS}5.01%`,
    ])
    expect(words()).toBe('· change on Tue 17 Nov')
    expect(loadDailyBars).toHaveBeenCalledTimes(3)
  })

  it("followed through the close it reads no candles, and at night the day's name stays", async () => {
    vi.setSystemTime(at('2026-11-17', '15:28'))
    const { rerender } = render(<IndexStrip apiKey="key" marketOpen={OPEN} dayFacts={facts} />)
    await settle()
    const open = at('2026-11-17', '15:27')
    frame('NIFTY', 25931.5, 25920, open)
    frame('BANKNIFTY', 57842.1, 57900, open)
    frame('INDIAVIX', 14.22, 14.97, open)
    expect(words()).toBeNull() // the market is open: the change is the day's
    await pass(at('2026-11-17', '15:50') - Date.now())
    rerender(<IndexStrip apiKey="key" marketOpen={CLOSED} dayFacts={facts} />)
    await settle()
    for (const [symbol, value] of [
      ['NIFTY', 25931.5],
      ['BANKNIFTY', 57842.1],
      ['INDIAVIX', 14.22],
    ] as const)
      frame(symbol, value, value, at('2026-11-17', '15:44'))
    await pass(1000)
    expect(tiles()[2]).toHaveTextContent(`INDIA VIX14.22${MINUS}5.01%`)
    expect(words()).toBe('· change on Tue 17 Nov')
    // Past midnight, before Wednesday's session: still Tuesday's change, still named.
    vi.setSystemTime(at('2026-11-18', '00:30'))
    await pass(1000)
    expect(tiles()[2]).toHaveTextContent(`INDIA VIX14.22${MINUS}5.01%`)
    expect(words()).toBe('· change on Tue 17 Nov')
    expect(loadDailyBars).not.toHaveBeenCalled()
  })

  it("in the pre-open a tile that has not moved keeps its last session's change, named beside the line", async () => {
    vi.setSystemTime(at('2026-11-17', '09:05'))
    evening(25960, 57950, 14.97)
    const { container } = render(<IndexStrip apiKey="key" marketOpen={CLOSED} dayFacts={facts} />)
    await settle()
    const monday = at('2026-11-16', '15:30')
    frame('NIFTY', 25960, 25920, at('2026-11-17', '09:04'))
    frame('BANKNIFTY', 57950, 57900, at('2026-11-17', '09:04'))
    frame('INDIAVIX', 14.97, 14.97, monday) // rolled: 0.00% on the old rule
    await pass(2000)
    expect(tiles().map((tile) => tile.textContent)).toEqual([
      'NIFTY 5025,960.00+0.15%',
      'NIFTY BANK57,950.00+0.09%',
      'INDIA VIX14.97+3.24%',
    ])
    expect(line(container)).toHaveTextContent('Pre-open · opens 09:15')
    expect(words()).toBe('· INDIA VIX: change on Mon 16 Nov')
  })

  it('with quotes alone before the open the daily candles name the last session (E42)', async () => {
    vi.setSystemTime(at('2026-11-17', '08:30'))
    evening(25920, 57900, 14.97)
    render(<IndexStrip apiKey="key" marketOpen={CLOSED} dayFacts={facts} />)
    await settle()
    await pass(2000)
    expect(tiles()[0]).toHaveTextContent('NIFTY 5025,920.00+0.66%')
    expect(tiles()[2]).toHaveTextContent('INDIA VIX14.97+3.24%')
    expect(words()).toBe('· change on Mon 16 Nov')
  })

  it('in the pre-open a tile that only a quote gives is measured from where it moved (E42)', async () => {
    vi.setSystemTime(at('2026-11-17', '09:05'))
    evening(25960, 57950, 14.97) // no previous close, and no frame: the feed is not there yet
    render(<IndexStrip apiKey="key" marketOpen={CLOSED} dayFacts={facts} />)
    await settle()
    await pass(2000)
    expect(tiles().map((tile) => tile.textContent)).toEqual([
      'NIFTY 5025,960.00+0.15%',
      'NIFTY BANK57,950.00+0.09%',
      'INDIA VIX14.97+3.24%',
    ])
    expect(words()).toBe('· INDIA VIX: change on Mon 16 Nov')
  })

  it('names nothing where no tile has a change', async () => {
    vi.setSystemTime(at('2026-11-17', '18:30'))
    loadDailyBars.mockResolvedValue(null)
    evening(25931.5, 57842.1, 14.22)
    render(<IndexStrip apiKey="key" marketOpen={CLOSED} dayFacts={facts} />)
    await settle()
    await pass(2000)
    expect(tiles()[0]).toHaveTextContent(/^NIFTY 5025,931\.50$/)
    expect(words()).toBeNull()
  })
})
