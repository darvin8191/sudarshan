/**
 * Build-up by strike (M11.11, N6.5) on the market-data harness: the chain answered by the test,
 * real subscriptions, ticks pushed by hand. Every symbol and figure is made up.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
vi.mock('./api', async (original) => ({
  ...(await original<typeof import('./api')>()),
  readFutures: vi.fn(),
  readListing: vi.fn(),
  readChain: vi.fn(),
  readFallback: vi.fn(),
  readOiRecord: vi.fn(),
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

import { useAuthStore } from '@/stores/authStore'
import { frames } from '@/test/frames'
import { feed } from '@/test/marketDataHarness'
import { readChain, readFallback, readFutures, readListing, readOiRecord } from './api'
import { chainOf, EXPIRY, LISTING, NOW, symbolOf } from './fixtures'
import OptionsPage from './OptionsPage'

function Where() {
  const location = useLocation()
  return <output data-testid="where">{location.pathname + location.search}</output>
}

async function settle() {
  for (let turn = 0; turn < 5; turn += 1) {
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
  }
  act(() => frames.flush())
}

async function open(path = '/options?view=buildup&of=NIFTY') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/options" element={<OptionsPage />} />
          <Route path="*" element={<p>another page</p>} />
        </Routes>
        <Where />
      </MemoryRouter>
    </QueryClientProvider>
  )
  await settle()
  return view
}

const rowOf = (strike: number, side: 'CE' | 'PE') =>
  document.querySelector(`[data-board-row="NFO:${symbolOf(strike, side)}"]`) as HTMLElement
const tag = (strike: number, side: 'CE' | 'PE') =>
  rowOf(strike, side).querySelector('[data-buildup]') as HTMLElement
const rows = () => document.querySelectorAll('[data-board-row]')

vi.setConfig({ testTimeout: 30_000 })

beforeEach(() => {
  localStorage.clear()
  feed.reset()
  frames.install()
  vi.spyOn(Date, 'now').mockReturnValue(NOW + 2000)
  calendar.state.open = true
  useAuthStore.setState({ apiKey: 'test-key', sessionChecked: true, brokerSessionExpired: false })
  vi.mocked(readFutures).mockReset()
  vi.mocked(readOiRecord).mockReset().mockResolvedValue({ state: 'off' })
  vi.mocked(readListing)
    .mockReset()
    .mockResolvedValue({ state: 'ok', words: null, listing: LISTING })
  vi.mocked(readChain).mockReset().mockResolvedValue({ state: 'ok', words: null, chain: chainOf() })
  vi.mocked(readFallback).mockReset().mockResolvedValue(null)
})

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('build-up by strike', () => {
  it('lists the calls and puts of the followed strikes of the nearest expiry, and not the futures', async () => {
    await open()
    expect(readFutures).not.toHaveBeenCalled()
    expect(vi.mocked(readListing).mock.calls[0].slice(0, 2)).toEqual(['NFO', 'NIFTY'])
    expect(vi.mocked(readChain).mock.calls[0].slice(0, 3)).toEqual(['NFO', 'NIFTY', EXPIRY])
    expect(screen.getByText(/NIFTY options · 17 Nov/)).toBeInTheDocument()
    expect(rows().length).toBeGreaterThan(20)
    expect(rows().length % 2).toBe(0)
    // Only strikes the page follows on the socket are listed: every key shown is subscribed.
    const followed = new Set(feed.live().map((key) => key.replace(/:(Quote|LTP)$/, '')))
    for (const row of rows())
      expect(followed.has(row.getAttribute('data-board-row') ?? '')).toBe(true)
    expect(screen.getByRole('button', { name: 'NIFTY strikes' })).toHaveAttribute(
      'aria-pressed',
      'true'
    )
  })

  it('names each leg’s state from the chain’s own yesterday, in words with arrows', async () => {
    await open()
    // The made-up chain: every call is up on more open interest, every put down on less.
    expect(tag(25_900, 'CE')).toHaveTextContent('Long build-up: price up, open interest up')
    expect(tag(25_900, 'PE')).toHaveTextContent('Long unwinding: price down, open interest down')
    const half = rows().length / 2
    expect(screen.getByRole('button', { name: `Long build-up ${half}` })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: `Long unwinding ${half}` })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Short covering 0' })).toBeInTheDocument()
    expect(rowOf(25_900, 'CE')).toHaveTextContent('25,900 CE')
    expect(rowOf(25_900, 'CE').querySelector('a')).toHaveAttribute(
      'href',
      `/chart/NFO/${symbolOf(25_900, 'CE')}`
    )
    expect(document.querySelector('[data-buildup-record]')).toHaveTextContent(
      "OI change is since the last session's close, as Upstox's chain gives it."
    )
  })

  it('moves a leg to another state with its next tick', async () => {
    await open()
    const leg = chainOf().strikes.find((each) => each.strike === 25_900)?.ce
    if (!leg?.oi || !leg.prev_oi || !leg.ltp) throw new Error('the fixture lost its leg')
    act(() => {
      // Still up on the day, now on less open interest than yesterday: short covering.
      feed.push(
        leg.symbol,
        'NFO',
        { ltp: leg.ltp, oi: Math.round(leg.prev_oi * 0.9) },
        'websocket',
        NOW + 1500
      )
      frames.flush()
    })
    expect(tag(25_900, 'CE')).toHaveTextContent('Short covering: price up, open interest down')
    expect(screen.getByRole('button', { name: 'Short covering 1' })).toBeInTheDocument()
    expect(screen.getByText('Real-time')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Short covering 1' }))
    expect(rows()).toHaveLength(1)
  })

  it('names no state when the chain cannot give the last session’s open interest', async () => {
    vi.mocked(readChain).mockResolvedValue({
      state: 'unavailable',
      words: 'The option chain could not be read.',
      chain: null,
    })
    await open()
    expect(document.querySelector('[data-buildup]')).toBeNull()
    expect(document.querySelector('[data-buildup-record]')).toHaveTextContent(
      "The option chain could not be read. The last session's open interest is not known, so no state is named."
    )
    // Review M4: never "yesterday" (it may be Friday's), and no Real-time over a list with no row.
    expect(document.body).not.toHaveTextContent(/yesterday/i)
    expect(screen.queryByText('Real-time')).toBeNull()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('switches between the futures and an index, and lets the other’s ticks go', async () => {
    vi.mocked(readFutures).mockResolvedValue({
      state: 'ok',
      words: null,
      futures: [
        {
          symbol: 'ACME29DEC26FUT',
          exchange: 'NFO',
          underlying: 'ACME',
          expiry: '2026-12-29',
          index: false,
        },
      ],
      left_out: 0,
      now: NOW,
    })
    await open()
    expect(feed.live().length).toBeGreaterThan(20)
    fireEvent.click(screen.getByRole('button', { name: 'Futures' }))
    await settle()
    expect(screen.getByTestId('where')).toHaveTextContent('/options?view=buildup')
    expect(feed.live()).toEqual(['NFO:ACME29DEC26FUT:Quote'])
    fireEvent.click(screen.getByRole('button', { name: 'SENSEX strikes' }))
    await settle()
    expect(screen.getByTestId('where')).toHaveTextContent('/options?view=buildup&of=SENSEX')
    expect(vi.mocked(readListing).mock.calls.at(-1)?.slice(0, 2)).toEqual(['BFO', 'SENSEX'])
    expect(feed.live()).not.toContain('NFO:ACME29DEC26FUT:Quote')
  })
})
