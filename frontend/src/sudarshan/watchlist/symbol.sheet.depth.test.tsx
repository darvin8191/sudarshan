/**
 * The order book in a row's sheet once prices are not current (M8.2): grey with the reason, as on the
 * chart, and nothing said of what Upstox is sending. The chart's sheet is held to the same words.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
vi.mock('./api', async (original) => ({
  ...(await original<typeof import('./api')>()),
  contractOf: async () => ({ lotSize: 65, tickSize: 0.05 }),
}))
vi.mock('@/api/oi-profile', () => ({
  oiProfileApi: { getUnderlyings: async () => ({ status: 'success', underlyings: [] }) },
}))

import { DepthSheet } from '@/sudarshan/chart/DepthStrip'
import { PriceStore } from '@/sudarshan/chart/prices'
import { DEEP_WAIT_MS } from '@/sudarshan/depth/DepthLadder'
import { feed } from '@/test/marketDataHarness'
import { OPEN_GUARD } from './openGuard'
import { rowView } from './rows'
import { SymbolSheet } from './SymbolSheet'

const CALL = 'TEST17NOV2625900CE'
const CLOSED = 'Market closed: the book as the session left it.'
const side = (quantity: number) =>
  Array.from({ length: 5 }, (_, i) => ({ price: 100 + i, quantity, orders: 0 }))

function rowSheet(marketOpen: boolean) {
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter>
        <SymbolSheet
          row={{
            item: { id: 7, symbol: CALL, exchange: 'NFO', position: 0 },
            key: `NFO:${CALL}`,
            view: rowView(undefined, undefined),
            direction: null,
            stale: false,
            tickAt: null,
          }}
          listName="Core"
          apiKey="test-key"
          marketOpen={marketOpen}
          feed={{ connected: true, fallback: false, epoch: 1 }}
          now={Date.now()}
          onClose={() => {}}
          onOrder={() => {}}
          onAlert={() => {}}
        />
      </MemoryRouter>
    </QueryClientProvider>
  )
  act(() => {
    feed.push(CALL, 'NFO', { ltp: 100, depth: { buy: side(200), sell: side(100) } })
    vi.advanceTimersByTime(50)
  })
}

function chartSheet(quiet: string) {
  const prices = new PriceStore((run) => run())
  const levels = (best: number) =>
    side(100).map((level) => ({ price: best + level.price, qty: 100 }))
  prices.setDepth({ bids: levels(0), asks: levels(10), ltp: 100 })
  render(
    <DepthSheet
      open
      onOpenChange={() => {}}
      prices={prices}
      exchange="NFO"
      decimals={2}
      quiet={quiet}
      onLevels={() => {}}
    />
  )
}

const sheet = () => screen.getByRole('dialog')
const table = () => within(sheet()).getByRole('table')
const askFor30 = () => {
  fireEvent.click(within(sheet()).getByRole('button', { name: '30 levels' }))
  act(() => void vi.advanceTimersByTime(DEEP_WAIT_MS + 1000))
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  OPEN_GUARD.ms = 0
  localStorage.clear()
})
afterEach(() => vi.useRealTimers())

describe('a book that is not current', () => {
  it('in a row’s sheet: grey with the reason once the market has closed, in colour before', () => {
    rowSheet(false)
    expect(table()).toHaveAttribute('data-stale', 'true')
    expect(within(sheet()).getByText(CLOSED)).toBeVisible()
    askFor30()
    expect(sheet()).not.toHaveTextContent('Upstox')
  })

  it('in a row’s sheet: in colour and with no such line while the market is open', () => {
    rowSheet(true)
    expect(table()).not.toHaveAttribute('data-stale')
    expect(within(sheet()).queryByText(CLOSED)).toBeNull()
  })

  it.each([CLOSED, 'Reconnecting: the book is not current.'])('on the chart: %s', (quiet) => {
    chartSheet(quiet)
    askFor30()
    expect(sheet()).toHaveTextContent(quiet)
    expect(table()).toHaveAttribute('data-stale', 'true')
    expect(sheet()).not.toHaveTextContent('Upstox')
  })
})
