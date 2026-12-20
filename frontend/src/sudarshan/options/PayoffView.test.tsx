/**
 * The payoff view (M11.7, N11.2) on the market-data harness, through the options page's own
 * branch: the reads answered by the test, real subscriptions, ticks pushed by hand.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
vi.mock('./api', async (original) => ({
  ...(await original<typeof import('./api')>()),
  readListing: vi.fn(),
  readChain: vi.fn(),
  readFallback: vi.fn(),
}))
const calendar = vi.hoisted(() => {
  const state = { open: true as boolean }
  return {
    state,
    value: {
      isLoading: false,
      error: null,
      isMarketOpen: () => state.open,
      isAnyMarketOpen: () => state.open,
    },
  }
})
vi.mock('@/hooks/useMarketStatus', () => ({ useMarketStatus: () => calendar.value }))
vi.mock('@/components/trading/PlaceOrderDialog', () => ({ PlaceOrderDialog: () => null }))
vi.mock('@/components/auth/AuthSync', () => ({ syncSession: vi.fn(async () => {}) }))
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket: null }),
}))
const post = vi.hoisted(() => vi.fn())
vi.mock('@/api/client', () => ({ apiClient: { post }, webClient: {} }))
const book = vi.hoisted(() => ({ getPositions: vi.fn() }))
vi.mock('@/api/trading', () => ({ tradingApi: { getPositions: book.getPositions } }))

import { useAuthStore } from '@/stores/authStore'
import { frames } from '@/test/frames'
import { feed } from '@/test/marketDataHarness'
import { readChain, readFallback, readListing } from './api'
import { chainOf, LISTING, NOW, symbolOf } from './fixtures'
import OptionsPage from './OptionsPage'
import { payoffPath } from './payoff'
import { FOLLOW_CAP } from './window'

const listingRead = vi.mocked(readListing)
const chainRead = vi.mocked(readChain)
const MINUS = '−'
let clock = NOW + 2000

const held = (symbol: string, quantity: number, average: number) => ({
  symbol,
  exchange: 'NFO',
  product: 'NRML',
  quantity,
  average_price: average,
  ltp: 0,
  pnl: 0,
  pnlpercent: 0,
})
const SPREAD = [held(symbolOf(25_900, 'CE'), 65, 102.4), held(symbolOf(26_000, 'CE'), -65, 58.2)]
const HELD = payoffPath({ exchange: 'NFO', underlying: 'NIFTY' })

async function open(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/options" element={<OptionsPage />} />
          <Route path="*" element={<p>another page</p>} />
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

const tick = async (symbol: string, exchange: string, data: Record<string, number>) => {
  act(() => feed.push(symbol, exchange, data, 'websocket', clock))
  act(() => frames.flush())
}
const figure = (label: RegExp | string) =>
  screen.getByText(label).closest('div')?.querySelector('dd')?.textContent
const state = () => document.querySelector('[data-payoff-state]')?.getAttribute('data-payoff-state')

vi.setConfig({ testTimeout: 30_000 })

beforeEach(() => {
  localStorage.clear()
  feed.reset()
  frames.install()
  clock = NOW + 2000
  vi.spyOn(Date, 'now').mockImplementation(() => clock)
  calendar.state.open = true
  useAuthStore.setState({ apiKey: 'test-key', sessionChecked: true, brokerSessionExpired: false })
  listingRead.mockReset().mockResolvedValue({ state: 'ok', words: null, listing: LISTING })
  chainRead.mockReset().mockResolvedValue({ state: 'ok', words: null, chain: chainOf() })
  vi.mocked(readFallback).mockReset().mockResolvedValue(null)
  post.mockReset().mockResolvedValue({ data: { status: 'error' } })
  book.getPositions.mockReset().mockResolvedValue({ status: 'success', data: SPREAD })
})

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('the payoff of what is held', () => {
  it("draws the spread's figures from the book's averages and the chain's spot", async () => {
    await open(HELD)
    expect(screen.getByRole('heading', { level: 1, name: 'Payoff · NIFTY' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'At expiry (Tue 17 Nov)' })).toBeInTheDocument()
    expect(figure('Break-even')).toBe('25,944.20')
    expect(figure('Most it can make')).toBe('₹3,627.00')
    expect(figure('Most it can lose')).toBe('₹2,873.00')
    // 25,912.35 is 12.35 over the bought strike: (12.35 - 102.40 + 58.20) x 65.
    expect(figure(/If it stops at 25,912.35/)).toBe(`${MINUS}₹2,070.25`)
    expect(document.querySelectorAll('[data-payoff-leg]')).toHaveLength(2)
    // What is held is already traded: no margin line and no tickets.
    expect(document.querySelector('[data-payoff-margin]')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Trade the legs' })).toBeNull()
    expect(screen.getByText(/at ₹102.40/)).toBeInTheDocument()
    expect(chainRead.mock.calls[0].slice(0, 3)).toEqual(['NFO', 'NIFTY', '2026-11-17'])
  })

  it('never colour alone: the loss is hatched and named, and a figure carries its sign', async () => {
    await open(HELD)
    const loss = document.querySelector('[data-region="loss"]')
    expect(loss?.getAttribute('fill')).toMatch(/^url\(#.+-hatch\)$/)
    expect(screen.getByText('+ Profit')).toBeInTheDocument()
    expect(screen.getByText(`${MINUS} Loss`)).toBeInTheDocument()
    expect(document.querySelector('[data-line="expiry"]')).not.toBeNull()
    expect(document.querySelectorAll('[data-breakeven]')).toHaveLength(1)
  })

  it('follows two strikes either side of the money and the legs, and lets all of it go on leaving', async () => {
    const far = symbolOf(27_400, 'CE')
    book.getPositions.mockResolvedValue({ status: 'success', data: [...SPREAD, held(far, 65, 12)] })
    const view = await open(HELD)
    const live = feed.live()
    expect(live).toContain(`NFO:${far}:Quote`)
    // 5 strikes of two legs, the far leg, the future; the spot in LTP.
    expect(live).toHaveLength(13)
    expect(live.length).toBeLessThanOrEqual(FOLLOW_CAP)
    view.unmount()
    expect(feed.live()).toEqual([])
  })

  it('moves its figures on a tick, with no read of the chain or the book', async () => {
    await open(HELD)
    const reads = [chainRead.mock.calls.length, book.getPositions.mock.calls.length]
    await tick('NIFTY', 'NSE_INDEX', { ltp: 26_050 })
    // Past the sold strike the spread is at its most: 3,627.00.
    expect(figure(/If it stops at 26,050.00/)).toBe('+₹3,627.00')
    await tick(symbolOf(25_900, 'CE'), 'NFO', { ltp: 110 })
    expect(screen.getByText(/last ₹110.00/)).toBeInTheDocument()
    expect([chainRead.mock.calls.length, book.getPositions.mock.calls.length]).toEqual(reads)
  })

  it('draws the line for today when every option has an IV', async () => {
    await open(HELD)
    expect(document.querySelector('[data-line="today"]')).not.toBeNull()
    expect(screen.getByText('Today (est.)')).toBeInTheDocument()
    expect(screen.queryByText(/needs every option's IV/)).toBeNull()
  })

  it('draws the expiry line alone when one option has no IV, and says which', async () => {
    const deep = symbolOf(25_000, 'CE')
    book.getPositions.mockResolvedValue({
      status: 'success',
      data: [...SPREAD, held(deep, 65, 950)],
    })
    await open(HELD)
    // 900.00 is under the call's intrinsic value (912.35), so no volatility prices it.
    await tick(deep, 'NFO', { ltp: 900 })
    expect(document.querySelector('[data-line="today"]')).toBeNull()
    expect(document.querySelector('[data-line="expiry"]')).not.toBeNull()
    expect(
      screen.getByText(
        "The line for today needs every option's IV. NIFTY 25,000 CE has none yet, so only the expiry line is drawn."
      )
    ).toBeInTheDocument()
    expect(screen.getByText(/IV none yet/)).toBeInTheDocument()
  })

  it('greys the line for today and names the leg once it has been quiet for 15 s', async () => {
    await open(HELD)
    await tick(symbolOf(25_900, 'CE'), 'NFO', { ltp: 110 })
    await tick(symbolOf(26_000, 'CE'), 'NFO', { ltp: 60 })
    expect(document.querySelector('[data-payoff-quiet]')).toBeNull()
    clock += 16_000
    await tick(symbolOf(25_900, 'CE'), 'NFO', { ltp: 111 })
    await waitFor(() => expect(document.querySelector('[data-payoff-quiet]')).not.toBeNull(), {
      timeout: 3000,
    })
    expect(screen.getByText(/No tick from 26,000 CE for 15 s/)).toBeInTheDocument()
    expect(document.querySelector('[data-line="today"]')?.getAttribute('stroke')).toBe(
      'var(--stale)'
    )
  })

  it('reads one price under the finger, and by the arrow keys', async () => {
    await open(HELD)
    const chart = screen.getByRole('slider', { name: 'Read the payoff at a price' })
    expect(chart).toHaveClass('touch-none')
    expect(screen.getByText('Touch the chart to read a price.')).toBeInTheDocument()
    vi.spyOn(chart, 'getBoundingClientRect').mockReturnValue({
      left: 0,
      width: 300,
      top: 0,
      height: 200,
      right: 300,
      bottom: 200,
      x: 0,
      y: 0,
      toJSON: () => ({}),
    })
    fireEvent.pointerDown(chart, { clientX: 300, pointerType: 'touch' })
    const read = document.querySelector('[data-payoff-read="price"]')
    // The right edge is past the sold strike: the spread's most.
    expect(read?.textContent).toMatch(/^At [\d,]+\.\d\d: \+₹3,627\.00 at expiry/)
    fireEvent.pointerDown(chart, { clientX: 0, pointerType: 'touch' })
    expect(read?.textContent).toMatch(new RegExp(`${MINUS}₹2,873\\.00 at expiry`))
    fireEvent.keyDown(chart, { key: 'ArrowRight' })
    expect(chart.getAttribute('aria-valuetext')).toMatch(/^At /)
    fireEvent.keyDown(chart, { key: 'Escape' })
    expect(chart.getAttribute('aria-valuetext')).toBe('Underlying at 25,912.35')
  })

  it('says a quantity that is not whole lots is left out', async () => {
    book.getPositions.mockResolvedValue({
      status: 'success',
      data: [held(symbolOf(25_900, 'CE'), 100, 102.4), SPREAD[1]],
    })
    await open(HELD)
    expect(
      screen.getByText('NIFTY 25,900 CE is left out: 100 is not a whole number of lots of 65.')
    ).toBeInTheDocument()
    expect(figure('Most it can lose')).toBe('not limited')
  })

  it('says so when nothing is held in the underlying, and when the book cannot be read', async () => {
    book.getPositions.mockResolvedValue({ status: 'success', data: [] })
    const view = await open(HELD)
    expect(state()).toBe('empty')
    expect(screen.getByText('No open option or future position in NIFTY.')).toBeInTheDocument()
    expect(feed.live()).toEqual([])
    view.unmount()

    book.getPositions.mockRejectedValue(new Error('network'))
    await open(HELD)
    expect(state()).toBe('unavailable')
    book.getPositions.mockResolvedValue({ status: 'success', data: SPREAD })
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await settle()
    expect(figure('Most it can make')).toBe('₹3,627.00')
  })
})

describe('the payoff of picked legs', () => {
  it('takes each leg at its last price, and reads the positions once for its tickets’ products', async () => {
    const path = payoffPath({
      picks: [
        { exchange: 'NFO', symbol: symbolOf(25_900, 'CE'), side: 1, lots: 1 },
        { exchange: 'NFO', symbol: symbolOf(25_900, 'PE'), side: 1, lots: 2 },
      ],
    })
    await open(path)
    expect(document.querySelector('[data-payoff-view]')?.getAttribute('data-payoff-view')).toBe(
      'picks'
    )
    expect(screen.getByText('Picked legs, at their last prices')).toBeInTheDocument()
    expect(screen.getByText(/2 x 25,900 PE/)).toBeInTheDocument()
    expect(figure('Most it can make')).toBe('not limited')
    // v0.25.0: the margin line and the tickets price a held leg in its own product: one read.
    expect(book.getPositions).toHaveBeenCalledTimes(1)
    // N11.3: a picked set says its margin and offers its tickets.
    expect(document.querySelector('[data-payoff-margin]')).not.toBeNull()
    expect(screen.getByRole('button', { name: 'Trade the legs' })).toBeEnabled()
  })

  it('a link that names no legs says where to pick them', async () => {
    await open('/options?view=payoff&legs=junk')
    expect(state()).toBe('none')
    expect(listingRead).not.toHaveBeenCalled()
  })
})
