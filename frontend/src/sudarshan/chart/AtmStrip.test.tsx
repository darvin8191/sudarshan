/**
 * The strip under an index chart (M4.15, N13.2) on the market-data harness: the two reads answered
 * by the test, real subscriptions, the chart's own price and the legs' ticks pushed by hand.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { SessionCalendar } from 'openalgo-charts'
import { useState } from 'react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
vi.mock('@/sudarshan/options/api', async (original) => ({
  ...(await original<typeof import('@/sudarshan/options/api')>()),
  readListing: vi.fn(),
  readChain: vi.fn(),
}))

import { readChain, readListing } from '@/sudarshan/options/api'
import { chainOf, LISTING, NOW, symbolOf } from '@/sudarshan/options/fixtures'
import type { OrderRequest } from '@/sudarshan/watchlist/SymbolSheet'
import { frames } from '@/test/frames'
import { feed } from '@/test/marketDataHarness'
import { AtmStrip } from './AtmStrip'
import type { PhoneTick } from './phoneChart'
import { PriceStore } from './prices'

const listingRead = vi.mocked(readListing)
const chainRead = vi.mocked(readChain)
const MINUS = '−'
let clock = NOW + 2000
let prices: PriceStore

function Where() {
  const location = useLocation()
  return (
    <output data-testid="where">
      {location.pathname + location.search} {JSON.stringify(location.state)}
    </output>
  )
}

/** What the strike sheet's Buy and Sell handed to the page (N15.2). */
let ordered: OrderRequest[] = []

/** The strip with its sheet's state held as the chart page holds it (one open strike, or none). */
function Host(props: Partial<Parameters<typeof AtmStrip>[0]>) {
  const [open, setOpen] = useState<{ strike: number; side: 'ce' | 'pe' } | null>(null)
  return (
    <AtmStrip
      symbol="NIFTY"
      exchange="NSE_INDEX"
      prices={prices}
      enabled
      closed={false}
      quiet={false}
      sheet={{
        open,
        marketOpen: true,
        onOpen: (strike, side) => setOpen({ strike, side }),
        onClose: () => setOpen(null),
        onOrder: (order) => ordered.push(order),
      }}
      {...props}
    />
  )
}

async function open(props: Partial<Parameters<typeof AtmStrip>[0]> = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/chart/NSE_INDEX/NIFTY']}>
        <Routes>
          <Route path="/chart/*" element={<Host {...props} />} />
          <Route path="*" element={<Where />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>
  )
  await settle()
  return view
}

async function settle() {
  for (let turn = 0; turn < 5; turn += 1) {
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
  }
  act(() => frames.flush())
}

/** The chart's own tick of the index. */
const spot = async (ltp: number) => {
  act(() => prices.set({ ltp, time: null, tradeTime: null, at: clock, polled: false } as PhoneTick))
  await settle()
}
const tick = (symbol: string, data: Record<string, number>, exchange = 'NFO') => {
  act(() => feed.push(symbol, exchange, data, 'websocket', clock))
  act(() => frames.flush())
}
const legs = () =>
  [...document.querySelectorAll('[data-atm-leg]')].map((el) => el.getAttribute('data-atm-leg'))
const pair = (strike: number) => [symbolOf(strike, 'CE'), symbolOf(strike, 'PE')]
const followed = (strike: number) => pair(strike).map((symbol) => `NFO:${symbol}:LTP`)

vi.setConfig({ testTimeout: 30_000 })

beforeEach(() => {
  localStorage.clear()
  feed.reset()
  frames.install()
  clock = NOW + 2000
  vi.spyOn(Date, 'now').mockImplementation(() => clock)
  prices = new PriceStore((run) => run())
  ordered = []
  listingRead.mockReset().mockResolvedValue({ state: 'ok', words: null, listing: LISTING })
  chainRead.mockReset().mockResolvedValue({ state: 'ok', words: null, chain: chainOf() })
})

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('the strip under an index chart', () => {
  it('reads the expiries and the chain once, and follows the two at-the-money legs in LTP mode', async () => {
    const view = await open()
    expect(listingRead.mock.calls.map((call) => call.slice(0, 2))).toEqual([['NFO', 'NIFTY']])
    expect(chainRead.mock.calls.map((call) => call.slice(0, 3))).toEqual([
      ['NFO', 'NIFTY', '2026-11-17'],
    ])
    expect(legs()).toEqual(pair(25_900))
    expect(feed.live()).toEqual(followed(25_900))
    expect(screen.getByText('17 Nov', { exact: false })).toBeInTheDocument()
    // Leaving the chart lets both go: the count is back where it was.
    view.unmount()
    expect(feed.live()).toEqual([])
  })

  it('moves each price with its tick, the change signed beside an arrow, with no read', async () => {
    await open()
    const [call, put] = pair(25_900)
    tick(call, { ltp: 110, prev_close: 100 })
    tick(put, { ltp: 90, prev_close: 100 })
    const chips = [...document.querySelectorAll<HTMLElement>('[data-atm-leg]')]
    expect(chips[0].textContent).toBe('25,900 CE₹110.00+10.0%')
    expect(chips[1].textContent).toBe(`25,900 PE₹90.00${MINUS}10.0%`)
    expect(chips[0].querySelector('[data-direction="up"]')).not.toBeNull()
    expect(chips[1].querySelector('[data-direction="down"]')).not.toBeNull()
    expect(chips[0]).toHaveAttribute('data-atm-state', 'current')
    expect(chips[0].className).toContain('h-12')
    expect(chips[0]).toHaveAccessibleName(
      '25,900 CE, expiry 17 Nov: ₹110.00, +10.0%. Open its sheet'
    )
    expect(chainRead).toHaveBeenCalledTimes(1)
  })

  it('re-points only past the middle by a tenth of the step, follows the new pair and drops the old', async () => {
    await open()
    await spot(25_925)
    expect(legs()).toEqual(pair(25_900))
    await spot(25_929)
    expect(legs()).toEqual(pair(25_900))
    expect(document.querySelector('[data-atm-note="moved"]')).toBeNull()
    await spot(25_930)
    expect(legs()).toEqual(pair(25_950))
    expect(feed.live()).toEqual(followed(25_950))
    expect(feed.closed).toEqual(followed(25_900))
    // 16 Nov 2026, 10:42 in India.
    expect(screen.getByText('ATM moved to 25,950 at 10:42')).toBeInTheDocument()
    // Back just under the middle: a nearest-strike rule would flick back to 25,900.
    await spot(25_921)
    expect(legs()).toEqual(pair(25_950))
    expect(feed.live()).toEqual(followed(25_950))
    expect(chainRead).toHaveBeenCalledTimes(1)
  })

  // N15.2: the sheet opens over the chart, which stays where it is; Buy and Sell hand the leg to
  // the page, which opens the app's own ticket for it.
  it("a tap opens that strike's sheet over the chart, the tapped side first; Buy and Sell hand the leg over", async () => {
    await open()
    const put = document.querySelector('[data-atm-leg$="PE"]') as HTMLElement
    expect(put).toHaveAttribute('aria-haspopup', 'dialog')
    fireEvent.click(put)
    const sheet = await screen.findByRole('dialog', { name: 'NIFTY 25,900' })
    expect(screen.queryByTestId('where')).toBeNull()
    expect(within(sheet).getByText('ATM')).toBeInTheDocument()
    expect(within(sheet).getByText(/NFO · 17 Nov/)).toBeInTheDocument()
    const actions = within(sheet)
      .getAllByRole('button')
      .map((each) => each.textContent)
      .filter((words) => /^(Buy|Sell) (CE|PE)$/.test(words ?? ''))
    expect(actions).toEqual(['Buy PE', 'Sell PE', 'Buy CE', 'Sell CE'])
    expect(within(sheet).getByRole('link', { name: 'Open option chain' })).toHaveAttribute(
      'href',
      '/options/NFO/NIFTY?expiry=2026-11-17&strike=25900'
    )
    fireEvent.click(within(sheet).getByRole('button', { name: 'Buy CE' }))
    fireEvent.click(within(sheet).getByRole('button', { name: 'Sell PE' }))
    expect(
      ordered.map((each) => [
        each.action,
        each.item.symbol,
        each.item.exchange,
        each.contract,
        each.product,
      ])
    ).toEqual([
      ['BUY', symbolOf(25_900, 'CE'), 'NFO', { lotSize: 65, tickSize: 0.05 }, 'MIS'],
      ['SELL', symbolOf(25_900, 'PE'), 'NFO', { lotSize: 65, tickSize: 0.05 }, 'MIS'],
    ])
  })

  it('the sheet follows its two legs in Quote mode while it is open and lets them go when it closes', async () => {
    await open()
    fireEvent.click(document.querySelector('[data-atm-leg$="CE"]') as HTMLElement)
    const sheet = await screen.findByRole('dialog', { name: 'NIFTY 25,900' })
    await settle()
    const quoted = pair(25_900).map((symbol) => `NFO:${symbol}:Quote`)
    expect([...feed.live()].sort()).toEqual([...followed(25_900), ...quoted].sort())
    // Open interest and the price come with the Quote ticks.
    tick(symbolOf(25_900, 'CE'), { ltp: 120, prev_close: 100, oi: 650_000 })
    await settle()
    expect(within(sheet).getByText('6,50,000')).toBeInTheDocument()
    fireEvent.click(within(sheet).getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(feed.live()).toEqual(followed(25_900))
  })

  it('stays on its strike when the strip moves to another, and says so with Show', async () => {
    await open()
    fireEvent.click(document.querySelector('[data-atm-leg$="CE"]') as HTMLElement)
    const sheet = await screen.findByRole('dialog', { name: 'NIFTY 25,900' })
    await spot(25_930)
    expect(legs()).toEqual(pair(25_950))
    expect(screen.getByRole('dialog', { name: 'NIFTY 25,900' })).toBe(sheet)
    expect(within(sheet).getByText('ATM −1')).toBeInTheDocument()
    expect(within(sheet).getByText('ATM moved to 25,950')).toBeInTheDocument()
    fireEvent.click(within(sheet).getByRole('button', { name: 'Show' }))
    expect(await screen.findByRole('dialog', { name: 'NIFTY 25,950' })).toBeInTheDocument()
  })

  it('draws a leg as old, with a clock, once it has had no tick for 15 s; never colour alone', async () => {
    await open()
    const [call, put] = pair(25_900)
    tick(call, { ltp: 110, prev_close: 100 })
    tick(put, { ltp: 90, prev_close: 100 })
    clock += 16_000
    tick(call, { ltp: 111, prev_close: 100 })
    await waitFor(
      () =>
        expect(document.querySelector(`[data-atm-leg="${put}"]`)).toHaveAttribute(
          'data-atm-state',
          'old'
        ),
      { timeout: 3000 }
    )
    const old = document.querySelector(`[data-atm-leg="${put}"]`) as HTMLElement
    expect(old.className).toContain('var(--stale)')
    expect(old.querySelector('svg.lucide-clock')).not.toBeNull()
    expect(old).toHaveAccessibleName(/not current/)
    expect(document.querySelector(`[data-atm-leg="${call}"]`)).toHaveAttribute(
      'data-atm-state',
      'current'
    )
  })

  it('says the market is closed, with the time of the last trade once a leg gives it, greyed', async () => {
    await open({ closed: true })
    // When the figures were read is no trade's time: at 20:20 the strip said "last 20:20".
    expect(document.querySelector('[data-atm-note="closed"]')).toHaveTextContent(/^Market closed$/)
    const [call, put] = pair(25_900)
    tick(call, { ltp: 110, prev_close: 100, last_trade_time: NOW - 65 * 60_000 })
    tick(put, { ltp: 90, prev_close: 100, last_trade_time: NOW - 62 * 60_000 })
    expect(document.querySelector('[data-atm-note="closed"]')).toHaveTextContent(
      /^Market closed · last 09:40$/
    )
    for (const chip of document.querySelectorAll<HTMLElement>('[data-atm-leg]')) {
      expect(chip).toHaveAttribute('data-atm-state', 'closed')
      expect(chip.className).toContain('var(--stale)')
    }
  })

  it('when the chain cannot be read: one quiet line, Try again reads it once more', async () => {
    chainRead.mockResolvedValue({ state: 'unavailable', words: 'no answer', chain: null })
    await open()
    expect(document.querySelector('[data-atm-strip]')).toHaveAttribute('data-atm-strip', 'unread')
    expect(screen.getByText(/Options not read/)).toBeInTheDocument()
    expect(feed.live()).toEqual([])
    chainRead.mockResolvedValue({ state: 'ok', words: null, chain: chainOf() })
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await settle()
    expect(legs()).toEqual(pair(25_900))
    expect(chainRead).toHaveBeenCalledTimes(2)
  })

  it("on an index future's chart it follows the index too, three instruments in all", async () => {
    await open({ symbol: 'NIFTY24NOV26FUT', exchange: 'NFO' })
    expect([...feed.live()].sort()).toEqual([...followed(25_900), 'NSE_INDEX:NIFTY:LTP'].sort())
    // The future's own price is not the spot: only the index moves the strip.
    await spot(26_100)
    expect(legs()).toEqual(pair(25_900))
    tick('NIFTY', { ltp: 25_990 }, 'NSE_INDEX')
    await settle()
    expect(legs()).toEqual(pair(26_000))
  })

  it('reads and follows nothing for a share, an option, or while prices cannot be read', async () => {
    const share = await open({ symbol: 'SBIN', exchange: 'NSE' })
    share.unmount()
    const option = await open({ symbol: symbolOf(25_900, 'CE'), exchange: 'NFO' })
    option.unmount()
    await open({ enabled: false })
    expect(listingRead).not.toHaveBeenCalled()
    expect(chainRead).not.toHaveBeenCalled()
    expect(feed.opened).toEqual([])
    expect(document.querySelector('[data-atm-strip]')).toBeNull()
  })

  it('moves to the next expiry once the first has stopped', async () => {
    clock = LISTING.expiries[0].stops_at + 1000
    await open()
    expect(chainRead.mock.calls[0][2]).toBe('2026-11-24')
  })

  it('on its side: the two chips alone', async () => {
    await open({ compact: true })
    expect(legs()).toEqual(pair(25_900))
    expect(document.querySelector('[data-atm-strip]')).toBeNull()
  })
})

/**
 * v0.25.0: before 09:15 the strip under an index chart showed the last session's option prices
 * and changes beside an index moving with its pre-open, with nothing saying so; and from the cash
 * close to F&O's, the index chart's "Market closed" greyed options that were still trading. The
 * strip follows its options' own hours and marks a price from the last session in words.
 */
describe("the strip's prices and the options' own hours (v0.25.0)", () => {
  /** NFO's hours on Mon 16 Nov 2026: 09:15 to 15:40. */
  const nfo = () =>
    new SessionCalendar({ timezone: 'Asia/Kolkata', sessions: ['0915-1540:23456'], exceptions: {} })
  /** Epoch ms of a time in India on Mon 16 Nov 2026, or on Fri 13 Nov. */
  const ist = (h: number, mi: number, s = 0, day = 16) =>
    Date.UTC(2026, 10, day, h, mi, s) - 19_800_000
  const chip = (symbol: string) =>
    document.querySelector(`[data-atm-leg="${symbol}"]`) as HTMLElement

  it("says before the open that the prices are the last session's, greyed, in words", async () => {
    clock = ist(9, 5)
    chainRead.mockResolvedValue({ state: 'ok', words: null, chain: chainOf({ asOf: clock }) })
    // The index moves with the pre-open, as the chart's header says Real-time.
    await open({ hours: nfo() })
    await spot(25_905)
    const [call, put] = pair(25_900)
    tick(call, { ltp: 110, prev_close: 100, last_trade_time: ist(15, 29, 58, 13) })
    tick(put, { ltp: 90, prev_close: 100, last_trade_time: ist(15, 29, 59, 13) })
    expect(screen.getByText("Last session's prices · opens 09:15")).toBeInTheDocument()
    for (const leg of [call, put]) {
      expect(chip(leg)).toHaveAttribute('data-atm-state', 'last')
      expect(chip(leg).className).toContain('var(--stale)')
      expect(chip(leg)).toHaveAccessibleName(/last session's price/)
    }
    expect(screen.queryByText(/Market closed/)).toBeNull()
  })

  it('says it on each chip on the phone on its side, where the strip has no line under it', async () => {
    clock = ist(9, 5)
    chainRead.mockResolvedValue({ state: 'ok', words: null, chain: chainOf({ asOf: clock }) })
    await open({ hours: nfo(), compact: true })
    for (const leg of pair(25_900)) {
      expect(chip(leg)).toHaveAttribute('data-atm-state', 'last')
      expect(chip(leg)).toHaveTextContent(/prev$/)
    }
  })

  it('marks a leg until its first trade of the session, and lets it go then', async () => {
    clock = ist(9, 15, 20)
    chainRead.mockResolvedValue({ state: 'ok', words: null, chain: chainOf({ asOf: ist(9, 5) }) })
    await open({ hours: nfo() })
    const [call, put] = pair(25_900)
    tick(call, { ltp: 112, prev_close: 100, last_trade_time: ist(9, 15, 5) })
    tick(put, { ltp: 90, prev_close: 100, last_trade_time: ist(15, 29, 59, 13) })
    expect(chip(call)).toHaveAttribute('data-atm-state', 'current')
    expect(chip(put)).toHaveAttribute('data-atm-state', 'last')
    expect(screen.getByText("Last session's prices · no trade yet today")).toBeInTheDocument()
    tick(put, { ltp: 88.5, prev_close: 100, last_trade_time: ist(9, 15, 21) })
    await waitFor(() => expect(chip(put)).toHaveAttribute('data-atm-state', 'current'))
    expect(screen.queryByText(/Last session's prices/)).toBeNull()
  })

  it('keeps trading options live after the cash close, though the index chart says closed', async () => {
    clock = ist(15, 35)
    chainRead.mockResolvedValue({ state: 'ok', words: null, chain: chainOf({ asOf: ist(15, 34) }) })
    await open({ hours: nfo(), closed: true })
    const [call, put] = pair(25_900)
    tick(call, { ltp: 112, prev_close: 100, last_trade_time: ist(15, 34, 58) })
    tick(put, { ltp: 90, prev_close: 100, last_trade_time: ist(15, 34, 59) })
    expect(chip(call)).toHaveAttribute('data-atm-state', 'current')
    expect(chip(put)).toHaveAttribute('data-atm-state', 'current')
    expect(screen.queryByText(/Market closed|Last session/)).toBeNull()
  })
})
