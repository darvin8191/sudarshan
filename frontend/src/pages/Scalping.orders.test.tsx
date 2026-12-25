/**
 * What the scalping terminal sends and says (SUDARSHAN v0.28.0, M6.9): in Semi-Auto its Buy, its
 * Close and its Close all wait for approval in the Action Center, and it said nothing at all; a Buy
 * that waited had its stop set, for a position that was not there.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
vi.mock('@/components/scalping/ScalpChart', () => ({ ScalpChart: () => null }))
vi.mock('@/components/scalping/SetSLDialog', () => ({ SetSLDialog: () => null }))

const { CALL, api } = vi.hoisted(() => {
  const CALL = 'NIFTY29DEC2625900CE'
  const leg = (symbol: string) => ({ symbol, label: 'ATM', lotsize: 65, tick_size: 0.05 })
  const none = async () => ({ status: 'success', data: [] as unknown[] })
  return {
    CALL,
    api: {
      search: none,
      getAllUnderlyings: none,
      getExpiry: async () => ({ status: 'success', data: ['29DEC26'] }),
      getStrikes: async () => ({
        status: 'success',
        fo_exchange: 'NFO',
        atm_strike: 25900,
        chain: [{ strike: 25900, ce: leg(CALL), pe: leg('NIFTY29DEC2625900PE') }],
      }),
      futures: none,
      getTracked: async () => ({
        status: 'success',
        data: [{ symbol: CALL, exchange: 'NFO', product: 'MIS' }],
      }),
      getSLStates: none,
      saveSL: vi.fn(none),
      deleteSL: vi.fn(none),
      placeOrder: vi.fn(),
      closeAll: vi.fn(),
      cancelAll: vi.fn(),
      closeLeg: vi.fn(),
    },
  }
})
vi.mock('@/api/scalping', () => ({ scalpingApi: api }))
vi.mock('@/api/trading', () => {
  const book = (data: unknown) => async () => ({ status: 'success', data })
  const held = { symbol: CALL, exchange: 'NFO', product: 'MIS', quantity: 65 }
  return {
    tradingApi: {
      getPositions: book([{ ...held, average_price: 100, ltp: 101, pnl: 65 }]),
      getOrders: book({ orders: [], statistics: {} }),
      getTrades: book([]),
      getMultiQuotes: async () => ({ status: 'success', results: [] }),
    },
  }
})
const toasts = vi.hoisted(() => ({
  success: vi.fn(),
  warning: vi.fn(),
  error: vi.fn(),
  info: vi.fn(),
}))
vi.mock('@/utils/toast', () => ({ showToast: toasts }))
vi.mock('@/stores/authStore', () => ({
  useAuthStore: (pick?: (state: { apiKey: string }) => unknown) =>
    pick ? pick({ apiKey: 'test-api-key' }) : { apiKey: 'test-api-key' },
}))
const theme = vi.hoisted(() => ({ appMode: 'live', setAppMode: vi.fn() }))
vi.mock('@/stores/themeStore', () => ({
  useThemeStore: Object.assign((pick: (state: typeof theme) => unknown) => pick(theme), {
    getState: () => theme,
  }),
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
  useSocketContext: () => ({ playAlertSound: () => {}, socket: null }),
}))

import { WAITS } from '@/sudarshan/books/approvalWords'
import { feed } from '@/test/marketDataHarness'
import { render } from '@/test/test-utils'
import Scalping from './Scalping'

const KEPT = {
  status: 'success',
  message: 'Order queued for approval in Action Center',
  mode: 'semi_auto',
  pending_order_id: 7,
}

async function pass(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}
const key = async (name: string) => {
  await act(async () => {
    document.body.dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true }))
  })
  await pass()
}

async function terminal() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <Scalping />
    </QueryClientProvider>
  )
  for (let step = 0; step < 6; step++) await pass()
  act(() => feed.push(CALL, 'NFO', { ltp: 101 }))
  await pass(50)
  // A stop of 5 points on every entry, as he set it.
  fireEvent.click(screen.getAllByRole('checkbox')[0])
  fireEvent.change(screen.getAllByRole('spinbutton')[0], { target: { value: '5' } })
}

beforeEach(() => {
  vi.useFakeTimers()
  localStorage.clear()
  localStorage.setItem('scalping.armed', '1') // One-Click on
  feed.reset()
  theme.appMode = 'live'
  for (const each of [api.placeOrder, api.closeAll, api.cancelAll, api.closeLeg, api.saveSL]) {
    each.mockClear()
  }
  for (const each of [...Object.values(toasts), theme.setAppMode]) each.mockClear()
})
afterEach(() => vi.useRealTimers())

const said = () => toasts.warning.mock.calls.map(([text]) => text)

describe('in Semi-Auto the terminal says that its order waits', () => {
  it('a Buy: and no stop is set for a position that is not there', async () => {
    api.placeOrder.mockResolvedValue(KEPT)
    await terminal()
    await key('ArrowUp')
    expect(api.placeOrder).toHaveBeenCalledTimes(1)
    expect(said()).toEqual([WAITS.order])
    expect(api.saveSL).not.toHaveBeenCalled()
    expect(toasts.success).not.toHaveBeenCalled()
  })

  it('a Buy that went keeps its stop, as before', async () => {
    api.placeOrder.mockResolvedValue({ status: 'success', orderid: 'L1' })
    await terminal()
    await key('ArrowUp')
    expect(api.saveSL).toHaveBeenCalledTimes(1)
    expect(said()).toEqual([])
  })

  it('Close all, and Close of one row', async () => {
    api.closeAll.mockResolvedValue({ ...KEPT, results: [{ symbol: CALL, status: 'waiting' }] })
    api.closeLeg.mockResolvedValue(KEPT)
    await terminal()
    await key('F6')
    expect(said()).toEqual([WAITS.closes])
    fireEvent.click(screen.getAllByRole('button', { name: /^Close/ }).at(-1) as HTMLElement)
    await pass()
    expect(api.closeLeg).toHaveBeenCalledTimes(1)
    expect(said()).toEqual([WAITS.closes, WAITS.close])
  })
})
