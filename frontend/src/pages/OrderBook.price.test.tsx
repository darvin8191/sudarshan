/**
 * The wide Order Book's Price column (v0.25.0). The owner's sandbox MARKET buy (14 Dec) showed
 * ₹102.95 there, the price when it was placed, while the trade book said it filled at 103.15
 * and the phone's Orders said "Market · Avg 103.15". A market order has no price of its own: the
 * column says "Market", and once something filled, the average, labelled as one.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Order } from '@/types/trading'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))

const getOrders = vi.fn()
vi.mock('@/api/trading', () => ({
  tradingApi: {
    getOrders: (...args: unknown[]) => getOrders(...args),
    getMultiQuotes: vi.fn().mockResolvedValue({ status: 'success', results: [] }),
    getQuotes: vi.fn().mockResolvedValue({ status: 'success', data: {} }),
    getDepth: vi.fn().mockResolvedValue({ status: 'success', data: { bids: [], asks: [] } }),
    getPositions: vi.fn().mockResolvedValue({ status: 'success', data: [] }),
    cancelOrder: vi.fn(),
    cancelAllOrders: vi.fn(),
    modifyOrder: vi.fn(),
  },
}))
vi.mock('@/components/trading/GttTab', () => ({ default: () => null }))
vi.mock('@/stores/authStore', () => ({
  useAuthStore: () => ({ apiKey: 'test-api-key', user: { broker: 'upstox' } }),
}))
vi.mock('@/stores/themeStore', () => ({
  onModeChange: () => () => {},
  useThemeStore: (pick: (state: { appMode: string }) => unknown) => pick({ appMode: 'analyzer' }),
}))
vi.mock('@/hooks/useSupportedExchanges', () => ({
  useSupportedExchanges: () => ({ isCrypto: false }),
}))
vi.mock('@/hooks/useMarketStatus', () => ({
  useMarketStatus: () => ({
    isMarketOpen: () => false,
    isAnyMarketOpen: () => false,
    isLoading: false,
    error: null,
  }),
}))
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket: null }),
}))

import { resetOrderMemoryForTests } from '@/sudarshan/books/orderFold'
import { resetSentForTests } from '@/sudarshan/books/sent'
import { fakeScreen } from '@/test/screenWidth'
import { render, screen, within } from '@/test/test-utils'
import OrderBook from './OrderBook'

/** An order as the sandbox's book sends it, with its fill. */
type BookRow = Order & { average_price?: number; filled_quantity?: number }

const BUY: BookRow = {
  symbol: 'NIFTY15DEC2625900CE',
  exchange: 'NFO',
  action: 'BUY',
  quantity: 130,
  // The sandbox keeps the last price it used for the margin as a market order's price.
  price: 102.95,
  trigger_price: 0,
  pricetype: 'MARKET',
  product: 'NRML',
  orderid: '26121442317001',
  order_status: 'complete',
  timestamp: '2026-12-14 11:40:02',
  average_price: 103.15,
  filled_quantity: 130,
}

const STATS = {
  total_buy_orders: 1,
  total_sell_orders: 0,
  total_completed_orders: 1,
  total_open_orders: 0,
  total_rejected_orders: 0,
}

/** The Price cell of an order's row: the fifth, after symbol, exchange, side and quantity. */
async function priceCell(...orders: BookRow[]) {
  getOrders.mockResolvedValue({ status: 'success', data: { orders, statistics: STATS } })
  render(<OrderBook />)
  const row = (await screen.findByText(orders[0].orderid)).closest('tr') as HTMLElement
  return within(row).getAllByRole('cell')[4]
}

beforeEach(() => {
  fakeScreen('wide')
  getOrders.mockReset()
  resetOrderMemoryForTests()
  resetSentForTests()
})
afterEach(() => {
  vi.restoreAllMocks()
})

describe("the wide Order Book's Price column", () => {
  it('THE DEFECT: a filled market order says Market and its average, never its placing price', async () => {
    const cell = await priceCell(BUY)

    expect(cell).toHaveTextContent(/^Market\s*Avg ₹103\.15$/)
    expect(cell).not.toHaveTextContent('102.95')
  })

  it('says Market alone while a market order has filled nothing', async () => {
    const cell = await priceCell({
      ...BUY,
      order_status: 'open',
      average_price: 0,
      filled_quantity: 0,
    })

    expect(cell).toHaveTextContent(/^Market$/)
  })

  it('says Market for a stop-loss market order, never ₹0.00', async () => {
    const cell = await priceCell({
      ...BUY,
      action: 'SELL',
      pricetype: 'SL-M',
      price: 0,
      trigger_price: 82.5,
      order_status: 'trigger pending',
      average_price: 0,
      filled_quantity: 0,
    })

    expect(cell).toHaveTextContent(/^Market$/)
    // Its trigger keeps its own column.
    expect(cell.nextElementSibling).toHaveTextContent('₹82.50')
  })

  it('keeps a limit order its price, with the average under it once it filled', async () => {
    const limit = { ...BUY, pricetype: 'LIMIT' as const, price: 104 }
    expect(await priceCell({ ...limit, average_price: 103.6 })).toHaveTextContent(
      /^₹104\.00\s*Avg ₹103\.60$/
    )
  })

  it('keeps a working limit order its price alone, as upstream shows it', async () => {
    // A pin: upstream's own behaviour, unchanged (it passes before and after).
    const cell = await priceCell({
      ...BUY,
      pricetype: 'LIMIT',
      price: 104,
      order_status: 'open',
      average_price: 0,
      filled_quantity: 0,
    })

    expect(cell).toHaveTextContent(/^₹104\.00$/)
  })
})
