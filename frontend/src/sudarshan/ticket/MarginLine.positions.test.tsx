/**
 * E45 through the real position actions and the real ticket (from the independent review of
 * 30 Dec 2026): what the margin line and the outcome say of an order opened from a position, and
 * that both follow the boxes the trader can change. Every REST answer is made here.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useThemeStore } from '@/stores/themeStore'
import { PositionActions, type PositionCover } from '@/sudarshan/books/cards/PositionActions'
import { coverOfBooks } from '@/sudarshan/books/coverBooks'
import { resetSentForTests } from '@/sudarshan/books/sent'
import { OPEN_GUARD } from '@/sudarshan/watchlist/openGuard'
import { cleanup, fireEvent, render, screen, waitFor } from '@/test/test-utils'
import type { Order, Position } from '@/types/trading'

const post = vi.hoisted(() => vi.fn())
vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<Record<string, unknown>>('@/api/client')
  return { ...actual, apiClient: { ...(actual.apiClient as object), post } }
})
vi.mock('@/sudarshan/watchlist/api', () => ({
  contractOf: async (_key: string, symbol: string) => ({
    lotSize: symbol.startsWith('NIFTY') ? 65 : 1,
    tickSize: 0.05,
  }),
}))
vi.mock('@/stores/authStore', () => ({ useAuthStore: () => ({ apiKey: 'k' }) }))
vi.mock('@/hooks/useLiveQuote', () => ({
  useLiveQuote: () => ({
    data: { ltp: 118, close: 112, change: 6, changePercent: 5.36, depth: undefined },
    isLive: false,
    isConnected: false,
    isLoading: false,
    isPaused: false,
    isFallbackMode: false,
    dataSource: 'none',
    refresh: async () => {},
  }),
}))

const CALL = 'NIFTY05JAN2725900CE'
const ABOVE = 'NIFTY05JAN2726000CE'
const position = (over: Partial<Position> = {}): Position =>
  ({
    symbol: CALL,
    exchange: 'NFO',
    product: 'MIS',
    quantity: 65,
    average_price: 110,
    ltp: 118,
    pnl: 520,
    pnlpercent: 7,
    ...over,
  }) as Position
const STOP = {
  symbol: CALL,
  exchange: 'NFO',
  action: 'SELL',
  quantity: 65,
  price: 98,
  trigger_price: 99,
  pricetype: 'SL',
  product: 'MIS',
  orderid: 'O1',
  order_status: 'trigger pending',
  timestamp: '2026-12-30 09:21:00',
} as Order

function show(mine: Position, all: Position[] = [mine], orders: Order[] = [], sandbox = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const cover: PositionCover = {
    orders: { rows: orders, at: 1, failed: false, refresh: async () => {} },
    state: 'ready',
    byInstrument: coverOfBooks(all, orders),
  }
  render(
    <QueryClientProvider client={client}>
      <PositionActions
        position={mine}
        ltp={118}
        apiKey="k"
        sandbox={sandbox}
        cover={cover}
        exitHeld={false}
        modifyHere
      />
    </QueryClientProvider>
  )
}
const open = async (name: string) => {
  const button = await screen.findByRole('button', { name: new RegExp(`^${name}`) })
  await waitFor(() => expect(button).toBeEnabled())
  fireEvent.click(button)
  await screen.findByRole('dialog', { name: /^Place Order/ })
}
const pick = async (box: string, value: string) => {
  await userEvent.click(screen.getByRole('combobox', { name: box }))
  await userEvent.click(await screen.findByRole('option', { name: value }))
}
const line = () => screen.getByTestId('margin-line')
const CLOSES = 'No new margin: this closes what you hold'

beforeEach(() => {
  OPEN_GUARD.ms = 0
  resetSentForTests()
  localStorage.clear()
  useThemeStore.setState({ appMode: 'live' } as never)
  post
    .mockReset()
    .mockImplementation(async (url: string) =>
      url === '/funds'
        ? { data: { status: 'success', data: { availablecash: '40000.00' } } }
        : { data: { status: 'success', data: { total_margin_required: 198000 } } }
    )
})
afterEach(() => {
  cleanup()
  useThemeStore.setState({ appMode: 'live' } as never)
})

describe('the margin line of a ticket opened from a position', () => {
  it.each([
    false,
    true,
  ])('is a promise only for the product it is held in (Analyze: %s)', async (sandbox) => {
    useThemeStore.setState({ appMode: sandbox ? 'analyzer' : 'live' } as never)
    show(position(), undefined, undefined, sandbox)
    await open('Stop')
    expect(line()).toHaveTextContent(CLOSES)
    expect(screen.getByTestId('ticket-outcome')).toHaveTextContent('this closes 65')
    await pick('Product', 'NRML')
    await waitFor(() => expect(line()).toHaveTextContent('Margin needed ₹1,98,000.00'))
    expect(screen.queryByTestId('ticket-outcome')).toBeNull()
  })

  it('and only on the exchange it is held on', async () => {
    show(position({ symbol: 'SBIN', exchange: 'NSE', quantity: 10, average_price: 100 }))
    await open('Target')
    expect(line()).toHaveTextContent(CLOSES)
    await pick('Exchange', 'BSE')
    await waitFor(() => expect(line()).toHaveTextContent('Margin needed ₹1,98,000.00'))
  })

  it('says that a second exit beside a stop that waits may be asked margin, and how much', async () => {
    show(position(), undefined, [STOP])
    await open('Target')
    await waitFor(() =>
      expect(line()).toHaveTextContent(
        'Your other exit still waits, so Upstox may ask margin for this one: ₹1,98,000.00'
      )
    )
  })

  it('promises nothing for the bought leg of a spread, and says why', async () => {
    const bought = position({ product: 'NRML' })
    show(bought, [bought, position({ symbol: ABOVE, product: 'NRML', quantity: -65 })])
    await open('Stop')
    expect(line()).toHaveTextContent(
      'You have also sold NIFTY: without this leg Upstox may ask more margin for it'
    )
  })

  it('still does beside a sold leg of another underlying, and for the sold leg itself', async () => {
    const bought = position({ product: 'NRML' })
    show(bought, [bought, position({ symbol: 'BANKNIFTY27JAN2759000CE', quantity: -30 })])
    await open('Stop')
    expect(line()).toHaveTextContent(CLOSES)
    cleanup()
    const sold = position({ symbol: ABOVE, product: 'NRML', quantity: -65 })
    show(sold, [bought, sold])
    await open('Stop')
    expect(line()).toHaveTextContent(CLOSES)
  })
})
