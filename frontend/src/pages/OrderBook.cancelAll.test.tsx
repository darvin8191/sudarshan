/**
 * v0.25.0: Cancel all's result is one toast. In Analyze mode the Orders page said it from its
 * answer ("Successfully canceled 2 orders") and the sandbox from its `analyzer_update` ("2 orders
 * cancelled."), two toasts, both in the success style even when nothing was working. Through the
 * real Orders page and the real socket handler, against one sonner as in the app: both say it in
 * the same words under one id, so it shows once; with nothing working it is neutral, "No working
 * orders to cancel.". What is sent and the hold are unchanged.
 */
import { renderHook, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { AxiosError, AxiosHeaders } from 'axios'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Order } from '@/types/trading'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))

const api = vi.hoisted(() => ({
  getOrders: vi.fn(),
  getPositions: vi.fn(),
  getMultiQuotes: vi.fn(),
  cancelOrder: vi.fn(),
  cancelAllOrders: vi.fn(),
  modifyOrder: vi.fn(),
}))
vi.mock('@/api/trading', () => ({
  tradingApi: {
    getOrders: (...args: unknown[]) => api.getOrders(...args),
    getPositions: (...args: unknown[]) => api.getPositions(...args),
    getMultiQuotes: (...args: unknown[]) => api.getMultiQuotes(...args),
    getQuotes: vi.fn().mockResolvedValue({ status: 'success', data: {} }),
    getDepth: vi.fn().mockResolvedValue({ status: 'success', data: { bids: [], asks: [] } }),
    cancelOrder: (...args: unknown[]) => api.cancelOrder(...args),
    cancelAllOrders: (...args: unknown[]) => api.cancelAllOrders(...args),
    modifyOrder: (...args: unknown[]) => api.modifyOrder(...args),
  },
}))
vi.mock('@/components/trading/GttTab', async () => {
  const { createElement } = await import('react')
  return { default: () => createElement('p', null, 'GTT book') }
})
vi.mock('@/stores/authStore', () => ({
  useAuthStore: () => ({
    apiKey: 'test-api-key',
    user: { broker: 'upstox' },
    isAuthenticated: true,
  }),
}))
const theme = vi.hoisted(() => ({ appMode: 'analyzer' }))
vi.mock('@/stores/themeStore', () => ({
  onModeChange: () => () => {},
  useThemeStore: (pick: (state: { appMode: string }) => unknown) => pick(theme),
}))
vi.mock('@/hooks/useSupportedExchanges', () => ({
  useSupportedExchanges: () => ({ isCrypto: false }),
}))
vi.mock('@/hooks/useMarketStatus', () => ({
  useMarketStatus: () => ({
    isMarketOpen: () => true,
    isAnyMarketOpen: () => true,
    isLoading: false,
    error: null,
  }),
}))
/** The one sonner both the page (through utils/toast) and the socket handler speak to. */
const toast = vi.hoisted(() => ({
  success: vi.fn(),
  error: vi.fn(),
  info: vi.fn(),
  warning: vi.fn(),
}))
vi.mock('sonner', () => ({ toast, Toaster: () => null }))
/** The page's own order updates. */
const socket = vi.hoisted(() => {
  const handlers = new Map<string, Set<(...args: unknown[]) => void>>()
  return {
    on(event: string, handler: (...args: unknown[]) => void) {
      handlers.set(event, (handlers.get(event) ?? new Set()).add(handler))
      return this
    },
    off(event: string, handler: (...args: unknown[]) => void) {
      handlers.get(event)?.delete(handler)
      return this
    },
    clear: () => handlers.clear(),
  }
})
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket }),
}))
/** The connection the socket handler (hooks/useSocket.ts) listens on for the sandbox's events. */
const server = vi.hoisted(() => {
  const handlers = new Map<string, Array<(...args: unknown[]) => void>>()
  const connection = {
    on(event: string, handler: (...args: unknown[]) => void) {
      handlers.set(event, [...(handlers.get(event) ?? []), handler])
      return connection
    },
    off() {
      return connection
    },
  }
  return { handlers, connection }
})
vi.mock('socket.io-client', () => ({ io: () => server.connection }))
vi.mock('@/sudarshan/books/sharedSocket', () => ({
  acquireSharedSocket: (make: () => unknown) => make(),
  releaseSharedSocket: () => {},
}))
vi.mock('@/sudarshan/alerts/marketAlerts', () => ({ installMarketAlerts: () => {} }))

import { useSocket } from '@/hooks/useSocket'
import OrderBook from '@/pages/OrderBook'
import { resetOrderMemoryForTests } from '@/sudarshan/books/orderFold'
import { resetSentForTests } from '@/sudarshan/books/sent'
import { OPEN_GUARD } from '@/sudarshan/watchlist/openGuard'
import { pass, renderBook, settle } from '@/test/bookPages'
import { fakeClock, frames } from '@/test/frames'
import { fakeScreen } from '@/test/screenWidth'

vi.setConfig({ testTimeout: 20_000 })

const STOP = {
  symbol: 'NIFTY24NOV2625800PE',
  exchange: 'NFO',
  action: 'SELL',
  quantity: 65,
  price: 0,
  trigger_price: 96,
  pricetype: 'SL-M',
  product: 'MIS',
  orderid: '2001',
  order_status: 'trigger pending',
  timestamp: '2026-11-23 11:34:00',
} as Order
const LIMIT = {
  symbol: 'RELIANCE',
  exchange: 'NSE',
  action: 'BUY',
  quantity: 1,
  price: 1355,
  trigger_price: 0,
  pricetype: 'LIMIT',
  product: 'MIS',
  orderid: '2002',
  order_status: 'open',
  timestamp: '2026-11-23 11:33:00',
} as Order
const ID = 'sudarshan-cancel-all-result'
type Style = keyof typeof toast

const user = () => userEvent.setup({ advanceTimers: vi.advanceTimersByTime })

/** Every toast sonner was asked for, in order: its style, its words and its options. */
function asked(): Array<[Style, string, Record<string, unknown> | undefined]> {
  const all: Array<[Style, string, Record<string, unknown> | undefined, number]> = []
  for (const style of Object.keys(toast) as Style[]) {
    const calls = toast[style].mock.calls as Array<[string, Record<string, unknown>?]>
    toast[style].mock.invocationCallOrder.forEach((at, n) => {
      all.push([style, calls[n][0], calls[n][1], at])
    })
  }
  return all.sort((a, b) => a[3] - b[3]).map(([style, text, options]) => [style, text, options])
}

/** What sonner shows: a toast per id, as the last call with it left it, and one per call without. */
function shown() {
  const byId = new Map<unknown, [Style, string, Record<string, unknown> | undefined]>()
  const loose: Array<[Style, string, Record<string, unknown> | undefined]> = []
  for (const call of asked()) {
    if (call[2]?.id) byId.set(call[2].id, call)
    else loose.push(call)
  }
  return [...byId.values(), ...loose]
}

/** The sandbox's own event for a Cancel all, as cancel_all_order_service publishes it. */
function sandboxSays(response: Record<string, unknown>) {
  const fire = server.handlers.get('analyzer_update')?.[0]
  expect(fire).toBeTypeOf('function')
  fire?.({ request: { api_type: 'cancelallorder' }, response: { ...response, mode: 'analyze' } })
}

async function cancelAll(...orders: Order[]) {
  const tap = user()
  api.getOrders.mockResolvedValue({ status: 'success', data: { orders, statistics: {} } })
  renderBook('/orderbook', <OrderBook />)
  await settle()
  await tap.click(screen.getByRole('button', { name: 'Cancel All' }))
  await pass(600) // past the half second a question takes no tap
  const question = screen.getByRole('dialog', { name: 'Cancel all open orders?' })
  await tap.click(within(question).getByRole('button', { name: 'Cancel all' }))
  await settle()
  expect(api.cancelAllOrders).toHaveBeenCalledTimes(1)
}

function answered(status: number, data: unknown) {
  return new AxiosError('Request failed', 'ERR_BAD_RESPONSE', undefined, undefined, {
    status,
    statusText: '',
    headers: {},
    config: { headers: new AxiosHeaders() },
    data,
  })
}

beforeEach(() => {
  fakeClock()
  vi.setSystemTime(new Date('2026-11-23T06:05:00Z'))
  frames.install()
  fakeScreen('wide')
  theme.appMode = 'analyzer'
  socket.clear()
  server.handlers.clear()
  resetSentForTests()
  resetOrderMemoryForTests()
  vi.stubGlobal(
    'Audio',
    class {
      play = () => Promise.resolve()
    }
  )
  api.getOrders.mockReset()
  api.getPositions.mockReset().mockResolvedValue({ status: 'error', message: 'not read here' })
  api.getMultiQuotes.mockReset().mockResolvedValue({ status: 'success', results: [] })
  api.cancelAllOrders.mockReset()
  for (const each of Object.values(toast)) each.mockReset()
  renderHook(() => useSocket(), {
    wrapper: ({ children }: { children: ReactNode }) => <MemoryRouter>{children}</MemoryRouter>,
  })
})

afterEach(() => {
  OPEN_GUARD.ms = 0
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('Cancel all in Analyze mode', () => {
  it('is one toast, counted in the same words by the page and the sandbox', async () => {
    api.cancelAllOrders.mockResolvedValue({
      status: 'success',
      message: 'Successfully canceled 2 orders',
      canceled_orders: ['2001', '2002'],
      failed_cancellations: [],
    })
    await cancelAll(STOP, LIMIT)
    sandboxSays({
      status: 'success',
      message: '2 orders cancelled.',
      canceled_orders: ['2001', '2002'],
      failed_cancellations: [],
    })
    // It showed "Successfully canceled 2 orders" and "2 orders cancelled.", two toasts.
    expect(asked()).toEqual([
      ['success', '2 orders cancelled.', { id: ID }],
      ['success', '2 orders cancelled.', { id: ID }],
    ])
    expect(shown()).toHaveLength(1)
  })

  it('with nothing working is one neutral toast, never a success, whichever speaks first', async () => {
    // The book still showed an order working that the sandbox had already filled.
    api.cancelAllOrders.mockImplementation(async () => {
      sandboxSays({
        status: 'success',
        message: 'No working orders to cancel.',
        canceled_orders: [],
        failed_cancellations: [],
      })
      return { status: 'info', message: 'No open orders to cancel' }
    })
    await cancelAll(LIMIT)
    expect(asked()).toEqual([
      ['info', 'No working orders to cancel.', { id: ID }],
      ['info', 'No working orders to cancel.', { id: ID }],
    ])
    expect(toast.success).not.toHaveBeenCalled()
  })

  it('that left an order working is one toast in the refusal style', async () => {
    // The page's own answer when a cancel among them was refused: its 400, with the lists.
    api.cancelAllOrders.mockRejectedValue(
      answered(400, {
        status: 'error',
        message:
          "Cancel all did not cancel every order. Of 2 open orders, 1 was cancelled and 1 was refused. Check the orders' status before cancelling again.",
        canceled_orders: ['2002'],
        failed_cancellations: [{ orderid: '2001', message: 'This order was already cancelled.' }],
      })
    )
    await cancelAll(STOP, LIMIT)
    sandboxSays({
      status: 'success',
      message: '1 order cancelled; 1 could not be cancelled. Check Orders for it.',
      canceled_orders: ['2002'],
      failed_cancellations: [{ orderid: '2001', message: 'This order was already cancelled.' }],
    })
    expect(shown()).toEqual([
      ['error', '1 order cancelled; 1 could not be cancelled. Check Orders for it.', { id: ID }],
    ])
  })
})

describe('Cancel all in Live mode', () => {
  it('counts what it cancelled in the same words, the page alone speaking', async () => {
    theme.appMode = 'live'
    api.cancelAllOrders.mockResolvedValue({
      status: 'success',
      message: 'Successfully canceled 1 orders',
      canceled_orders: ['2002'],
      failed_cancellations: [],
    })
    await cancelAll(LIMIT)
    expect(asked()).toEqual([['success', '1 order cancelled.', { id: ID }]])
  })
})
