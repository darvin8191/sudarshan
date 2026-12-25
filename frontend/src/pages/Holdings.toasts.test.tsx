/**
 * Holdings' Buy more and Sell, after the ticket answered (v0.25.0). A placed order read "Order
 * 2612... placed", the id first, and a refusal showed twice: the ticket's toast and the page's
 * own copy of it. A placed order now says what was placed, as the ticket sent it; in Analyze mode
 * the sandbox's own toast says that, so the page says nothing more; a refusal is the ticket's
 * toast alone.
 */
import { act } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Holding } from '@/types/trading'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))

const getHoldings = vi.fn()
const getMultiQuotes = vi.fn()
vi.mock('@/api/trading', () => ({
  tradingApi: {
    getHoldings: (...args: unknown[]) => getHoldings(...args),
    getMultiQuotes: (...args: unknown[]) => getMultiQuotes(...args),
  },
}))

/** The props the page gives the ticket, as the ticket last saw them. */
const ticket = vi.hoisted(() => ({ props: null as Record<string, unknown> | null }))
vi.mock('@/components/trading', () => ({
  PlaceOrderDialog: (props: Record<string, unknown>) => {
    ticket.props = props
    return null
  },
}))
vi.mock('@/stores/authStore', () => ({
  useAuthStore: () => ({ apiKey: 'test-api-key', user: { broker: 'upstox' } }),
}))
const mode = vi.hoisted(() => ({ appMode: 'live' }))
vi.mock('@/stores/themeStore', () => ({
  onModeChange: () => () => {},
  useThemeStore: (pick: (state: { appMode: string }) => unknown) => pick(mode),
}))
vi.mock('@/hooks/useMarketStatus', () => ({
  useMarketStatus: () => ({
    isMarketOpen: () => true,
    isAnyMarketOpen: () => true,
    isLoading: false,
    error: null,
  }),
}))
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({
    playAlertSound: () => {},
    socket: { on: () => {}, off: () => {} },
  }),
}))
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), info: vi.fn() }))
vi.mock('@/utils/toast', () => ({ showToast: toast }))

import { render } from '@/test/test-utils'
import Holdings from './Holdings'

const SBIN: Holding = {
  symbol: 'SBIN',
  exchange: 'NSE',
  product: 'CNC',
  quantity: 10,
  average_price: 800,
  ltp: 820,
  pnl: 200,
  pnlpercent: 2.5,
} as Holding

const STATS = {
  totalholdingvalue: 8200,
  totalinvvalue: 8000,
  totalprofitandloss: 200,
  totalpnlpercentage: 2.5,
}

/** Sell, as the ticket sends it: the whole holding at market, in CNC. */
const SELL = {
  exchange: 'NSE',
  symbol: 'SBIN',
  action: 'SELL',
  quantity: 10,
  pricetype: 'MARKET',
  product: 'CNC',
}

async function shown() {
  render(<Holdings />)
  await act(async () => {
    await Promise.resolve()
  })
  const props = ticket.props
  if (!props) throw new Error('the page renders the ticket')
  return props as {
    onSuccess: (orderId: string, order: Record<string, unknown>) => void
    onError?: unknown
  }
}

beforeEach(() => {
  ticket.props = null
  mode.appMode = 'live'
  for (const fn of Object.values(toast)) fn.mockClear()
  getHoldings
    .mockReset()
    .mockResolvedValue({ status: 'success', data: { holdings: [SBIN], statistics: STATS } })
  getMultiQuotes.mockReset().mockResolvedValue({ status: 'success', results: [] })
})
afterEach(() => {
  mode.appMode = 'live'
})

describe('Holdings, after the ticket answered', () => {
  it('says what Sell and Buy more placed, never the order id first', async () => {
    const page = await shown()
    act(() => page.onSuccess('26122100000042', SELL))
    // v0.26.0: under the order's id, so the server's own word on it is this toast, not a second
    // one with the id in it (hooks/useSocket.live.test.tsx).
    expect(toast.success).toHaveBeenCalledWith('Order placed: sell 10 SBIN at market', 'orders', {
      id: 'live-order:26122100000042',
    })
    // The ticket's own boxes decide: a limit buy of one share reads as one.
    act(() =>
      page.onSuccess('26122100000043', {
        ...SELL,
        action: 'BUY',
        quantity: 1,
        pricetype: 'LIMIT',
        price: 803,
      })
    )
    expect(toast.success).toHaveBeenLastCalledWith(
      'Order placed: buy 1 SBIN, limit 803.00',
      'orders',
      { id: 'live-order:26122100000043' }
    )
    // One the ticket could not describe still shows no id: where to look instead.
    act(() => page.onSuccess('26122100000044', { ...SELL, symbol: '' }))
    expect(toast.success).toHaveBeenLastCalledWith('Order placed. See it in Orders.', 'orders', {
      id: 'live-order:26122100000044',
    })
    for (const [text] of toast.success.mock.calls) expect(text).not.toMatch(/2612210000004/)
  })

  it("says nothing of its own in Analyze mode, where the sandbox's toast says it", async () => {
    mode.appMode = 'analyzer'
    const page = await shown()
    act(() => page.onSuccess('26122100000042', SELL))
    expect(toast.success).not.toHaveBeenCalled()
  })

  it("leaves a refusal to the ticket's own toast, which says it once", async () => {
    const page = await shown()
    expect(page.onError).toBeUndefined()
  })
})
