/**
 * What moves NIFTY after the close, on a phone that did not see the session (D24, review 3, 4): the
 * market-data manager is the shared harness, and everything above it is real.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
const getMultiQuotes = vi.fn()
vi.mock('@/api/trading', () => ({
  tradingApi: { getMultiQuotes: (...args: unknown[]) => getMultiQuotes(...args) },
}))
const loadDailyBars = vi.fn()
vi.mock('@/sudarshan/chart/api', () => ({
  loadDailyBars: (...args: unknown[]) => loadDailyBars(...args),
}))
const list = (name: string, shares: string[]) => ({
  name,
  label: name,
  shares,
  shares_as_of: null,
  weights: [{ symbol: shares[0], weight: 10 }],
  weights_as_of: '2026-11-30',
  weights_from: null,
})
vi.mock('./api', () => ({
  readIndexShares: async (name: string) =>
    name === 'NIFTY' ? list('NIFTY', ['INFY', 'TCS', 'ITC']) : list('BANKNIFTY', ['SBIN', 'PNB']),
}))

import type { DayFacts } from '@/sudarshan/dashboard/marketPhase'
import { sessionBases } from '@/sudarshan/live/sessionBase'
import { feed } from '@/test/marketDataHarness'
import { MovesCard } from './MovesCard'

const at = (clock: string) => Date.parse(`2026-12-22T${clock}:00+05:30`)
const FACTS: DayFacts = {
  day: '2026-12-22',
  tradingDay: true,
  note: null,
  occasion: null,
  exchanges: {
    NSE: { preOpen: at('09:00'), open: at('09:15'), close: at('15:30'), auctionUntil: null },
  },
  expiries: [],
  stockExpiries: [],
  nextOpen: null,
}
type Asked = Array<{ symbol: string; exchange: string }>
/** After the close a quote's previous close is 0: the daily candles have it. */
const quotes = (symbols: Asked) => ({
  status: 'success',
  results: symbols.map((each) => ({ ...each, data: { ltp: 101, prev_close: 0 } })),
})
/** Time goes by in small steps: a screen is drawn, and its next read begins, after each. */
const pass = async (ms: number) => {
  for (let gone = 0; gone < ms; gone += 100)
    await act(async () => void (await vi.advanceTimersByTimeAsync(100)))
}

async function open() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MovesCard apiKey="key" marketOpen={() => false} dayFacts={FACTS} />
    </QueryClientProvider>
  )
  await pass(50)
  return screen.getByRole('region')
}

beforeEach(() => {
  vi.useFakeTimers({ now: at('19:30') })
  feed.reset()
  sessionBases.reset()
  getMultiQuotes.mockReset().mockImplementation(async (_key, symbols) => quotes(symbols))
  loadDailyBars.mockReset().mockResolvedValue([{ day: '2026-12-21', close: 100 }])
})
afterEach(() => {
  vi.useRealTimers()
  sessionBases.reset()
})

describe('what moves an index after the close', () => {
  it('counts nothing and names no part before the closes are read, then all of them', async () => {
    const waiting: Array<(bars: unknown) => void> = []
    loadDailyBars.mockImplementation(() => new Promise((resolve) => waiting.push(resolve)))
    const card = await open()
    expect(card).toHaveTextContent('Reading the closes before it: 0 of 3 shares')
    expect(card).not.toHaveTextContent(/0 up|0 down|None|Pulling/)
    loadDailyBars.mockResolvedValue([{ day: '2026-12-21', close: 100 }])
    await act(async () => {
      for (const land of waiting) land([{ day: '2026-12-21', close: 100 }])
    })
    await pass(3_000)
    expect(card).toHaveTextContent('3 up')
    expect(card).toHaveTextContent('INFY+0.1')
  })

  it('says it when the prices could not be read, and Try again reads them', async () => {
    getMultiQuotes.mockRejectedValue(new Error('down'))
    const card = await open()
    expect(screen.getByRole('alert')).toHaveTextContent(
      "The prices behind NIFTY 50's move could not be read."
    )
    expect(card).not.toHaveTextContent(/\d (up|down)|None/)
    getMultiQuotes.mockImplementation(async (_key, symbols) => quotes(symbols))
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await pass(3_000)
    expect(card).toHaveTextContent('3 up')
  })

  it('says in the pre-open that the shares have not traded yet, never that a read failed (E43)', async () => {
    vi.setSystemTime(at('09:05'))
    loadDailyBars.mockResolvedValue([
      { day: '2026-12-18', close: 99 },
      { day: '2026-12-21', close: 100 },
    ])
    const card = await open()
    const evening = Date.parse('2026-12-21T15:59:30+05:30')
    const frame = (symbol: string, exchange: string, ltp: number, last_trade_time: number) =>
      act(() => feed.push(symbol, exchange, { ltp, prev_close: 100, last_trade_time }))
    // As Upstox sends them at 09:05: the index is this morning's, a share still stands on its close.
    frame('NIFTY', 'NSE_INDEX', 101, at('09:05'))
    for (const share of ['INFY', 'TCS', 'ITC']) frame(share, 'NSE', 100, evening)
    await pass(3_000)
    expect(card).toHaveTextContent('101.00+1.0 (+1.00%)')
    expect(card).toHaveTextContent('Its shares have not traded yet this morning.')
    expect(card).not.toHaveTextContent(/could not be read|Try again|\d (up|down)/)
    // The first of them trades in the pre-open's match.
    frame('INFY', 'NSE', 102, at('09:08'))
    await pass(1_000)
    expect(card).toHaveTextContent('1 up0 downno figure for 2')
  })

  it('still says it in the pre-open when no price came at all', async () => {
    vi.setSystemTime(at('09:05'))
    getMultiQuotes.mockRejectedValue(new Error('down'))
    await open()
    expect(screen.getByRole('alert')).toHaveTextContent('could not be read')
  })

  it("reads NIFTY BANK's own prices when it is picked while NIFTY 50's are still being read", async () => {
    getMultiQuotes.mockImplementationOnce(() => new Promise(() => {}))
    const card = await open()
    fireEvent.click(screen.getByRole('button', { name: 'NIFTY BANK' }))
    await pass(3_000)
    const asked = getMultiQuotes.mock.calls.map((call) => (call[1] as Asked)[0].symbol)
    expect(asked).toEqual(['NIFTY', 'BANKNIFTY'])
    expect(card).toHaveTextContent('101.00')
    expect(card).toHaveTextContent('2 up')
  })
})
