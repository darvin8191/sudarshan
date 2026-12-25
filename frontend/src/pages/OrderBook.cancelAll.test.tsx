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
/**
 * Phone review 2, M1: a warning or a refusal stays long enough to read (`CANCEL_ALL_READ_MS`), at
 * the foot of the screen, clear of the Cancel all button: on the wide book too from v0.26.0, whose
 * tools lie in the toaster's corner.
 */
const LONG = { id: ID, duration: 12_000, position: 'bottom-center' }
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
      ['error', '1 order cancelled; 1 could not be cancelled. Check Orders for it.', LONG],
    ])
    // Phone review 2, M1: both senders give it the time to be read, so whichever speaks last
    // leaves it 12 s; the toaster's own 3 s took it at once.
    expect(asked().map((call) => call[2])).toEqual([LONG, LONG])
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

/**
 * v0.25.0 (livecancel): Live Cancel all held every order the page counted as working and marked
 * each "Cancel sent", whatever the answer said. Upstox's own Cancel all sends no cancel for an
 * after-market order (nor for ten more of the statuses the order book shows as open), so such an
 * order read as cancelled while it still worked. Now only the orders the answer says a cancel was
 * sent for are held as sent; one it does not name keeps its state and its own Cancel, and the toast
 * says how many it left and what to do. The answers are the Orders page route's own
 * (blueprints/orders.py), as sudarshan/books/tests/test_books_upstox_cancel_all.py pins them.
 */
describe('Live Cancel all marks only the orders it sent a cancel for (v0.25.0)', () => {
  /** Upstox's book shows every working status as "open" (broker/upstox/mapping/order_data.py). */
  const live = (order: Order) => ({ ...order, order_status: 'open' }) as Order
  /** An after-market order: Upstox's own Cancel all sends it no cancel. */
  const AMO = {
    ...LIMIT,
    symbol: 'SBIN',
    price: 785,
    orderid: '2003',
    order_status: 'open',
    timestamp: '2026-11-23 11:32:00',
  } as Order
  const ONE_LEFT =
    '1 working order was not included. Cancel it on its own in Orders, or wait a moment if it was placed, changed or cancelled just now.'
  const row = (orderid: string) =>
    screen.getByRole('button', { name: `Cancel order ${orderid}` }).closest('tr') as HTMLElement

  beforeEach(() => {
    theme.appMode = 'live'
  })

  it('holds the orders it cancelled, leaves the one it skipped working, and says so', async () => {
    api.cancelAllOrders.mockResolvedValue({
      status: 'success',
      message: `Successfully canceled 2 orders. ${ONE_LEFT}`,
      canceled_orders: ['2001', '2002'],
      failed_cancellations: [],
      skipped_orders: ['2003'],
    })
    await cancelAll(live(STOP), live(LIMIT), AMO)
    expect(within(row('2001')).getByText('Cancel sent')).toBeVisible()
    expect(within(row('2002')).getByText('Cancel sent')).toBeVisible()
    // It said "Cancel sent" here too, while the order kept working at the exchange.
    expect(within(row('2003')).queryByText('Cancel sent')).toBeNull()
    expect(asked()).toEqual([['warning', `2 orders cancelled. ${ONE_LEFT}`, LONG]])
    // Cancel All offers the one left, and the row's own Cancel asks for it.
    const tap = user()
    await tap.click(screen.getByRole('button', { name: 'Cancel All' }))
    expect(screen.getByRole('dialog', { name: 'Cancel all open orders?' })).toHaveTextContent(
      'This will cancel all 1 open order. This cannot be undone.'
    )
  })

  it('with only such orders working holds nothing and says none was cancelled', async () => {
    api.cancelAllOrders.mockResolvedValue({
      status: 'info',
      message: `No order was cancelled. ${ONE_LEFT}`,
      canceled_orders: [],
      failed_cancellations: [],
      skipped_orders: ['2003'],
    })
    await cancelAll(AMO)
    expect(within(row('2003')).queryByText('Cancel sent')).toBeNull()
    // It said "No working orders to cancel." with the order still working.
    expect(asked()).toEqual([['warning', `No order was cancelled. ${ONE_LEFT}`, LONG]])
  })

  it('holds the one it cancelled when another was refused, and gives the reason', async () => {
    api.cancelAllOrders.mockRejectedValue(
      answered(400, {
        status: 'error',
        message:
          "Cancel all did not cancel every order. Of 2 open orders, 1 was cancelled and 1 was refused. Check the orders' status before cancelling again.",
        canceled_orders: ['2002'],
        failed_cancellations: ['2001'],
        refusals: [{ orderid: '2001', message: 'Order is being modified. Try again later.' }],
      })
    )
    await cancelAll(live(STOP), live(LIMIT))
    // It let go of both: the cancelled one read as working, with its Cancel offered again.
    expect(within(row('2002')).getByText('Cancel sent')).toBeVisible()
    expect(within(row('2001')).queryByText('Cancel sent')).toBeNull()
    expect(shown()).toEqual([
      [
        'error',
        '1 order cancelled; 1 could not be cancelled. Reason: Order is being modified. Try again later. Check Orders for it.',
        LONG,
      ],
    ])
  })

  it('marks as not confirmed only the cancel that may have gone', async () => {
    const message =
      "Cancel all did not cancel every order. Of 3 open orders, 1 was cancelled, 1 was refused and 1 is not confirmed and may have gone through. Check the orders' status before cancelling again."
    api.cancelAllOrders.mockRejectedValue(
      answered(502, {
        status: 'error',
        message,
        canceled_orders: ['2001'],
        failed_cancellations: ['2002', '2003'],
        not_confirmed: true,
        not_confirmed_cancellations: ['2003'],
      })
    )
    await cancelAll(live(STOP), live(LIMIT), AMO)
    // Each was held as not confirmed.
    expect(within(row('2001')).getByText('Cancel sent')).toBeVisible()
    expect(within(row('2002')).queryByText(/Cancel sent|Not confirmed/)).toBeNull()
    expect(
      within(row('2003')).getByText('Not confirmed: check its status before cancelling again')
    ).toBeVisible()
    expect(asked()).toEqual([['warning', message, LONG]])
  })

  it('on a phone, marks the cards the same way', async () => {
    fakeScreen('phone')
    api.cancelAllOrders.mockResolvedValue({
      status: 'success',
      message: `Successfully canceled 2 orders. ${ONE_LEFT}`,
      canceled_orders: ['2001', '2002'],
      failed_cancellations: [],
      skipped_orders: ['2003'],
    })
    const tap = user()
    api.getOrders.mockResolvedValue({
      status: 'success',
      data: { orders: [live(STOP), live(LIMIT), AMO], statistics: {} },
    })
    renderBook('/orderbook', <OrderBook />)
    await settle()
    await tap.click(screen.getByRole('button', { name: 'Cancel all (3)' }))
    await pass(600)
    const question = screen.getByRole('dialog', { name: 'Cancel all open orders?' })
    await tap.click(within(question).getByRole('button', { name: 'Cancel all' }))
    await settle()
    const card = (orderid: string) =>
      document.querySelector(`li[data-order="${orderid}"]`) as HTMLElement
    expect(card('2001')).toHaveTextContent('Cancel sent')
    expect(card('2002')).toHaveTextContent('Cancel sent')
    expect(card('2003')).not.toHaveTextContent('Cancel sent')
    expect(screen.getByRole('button', { name: 'Cancel all (1)' })).toBeInTheDocument()
    // Phone review 2, M1: on a phone it rises from the foot, clear of the Cancel all button.
    expect(asked()).toEqual([['warning', `2 orders cancelled. ${ONE_LEFT}`, LONG]])
  })
})

/**
 * v0.25.0 phone review 2, M1: Cancel all's warning that orders were left working was on screen for
 * the toaster's 3 s, and at 320 x 640 with Larger text it was 287 px tall at the top of the screen,
 * over the Cancel all button it talks about. A warning or a refusal now stays 12 s from every
 * sender of the one toast, and on a phone it rises from the screen's foot. A success, or nothing
 * working, keeps the toaster's own time and place. What is sent and the holds are unchanged.
 */
describe('Cancel all that left orders working stays long enough to read (phone review 2, M1)', () => {
  const REFUSED = {
    status: 'error',
    message:
      "Cancel all did not cancel every order. Of 2 open orders, 1 was cancelled and 1 was refused. Check the orders' status before cancelling again.",
    canceled_orders: ['2002'],
    failed_cancellations: [{ orderid: '2001', message: 'This order was already cancelled.' }],
  }
  const SAID = '1 order cancelled; 1 could not be cancelled. Check Orders for it.'

  it('from the sandbox and the page alike, whichever speaks first, at the foot of a phone', async () => {
    fakeScreen('phone')
    api.cancelAllOrders.mockImplementation(async () => {
      sandboxSays({ ...REFUSED, status: 'success', message: SAID })
      throw answered(400, REFUSED)
    })
    const tap = user()
    api.getOrders.mockResolvedValue({
      status: 'success',
      data: { orders: [STOP, LIMIT], statistics: {} },
    })
    renderBook('/orderbook', <OrderBook />)
    await settle()
    await tap.click(screen.getByRole('button', { name: 'Cancel all (2)' }))
    await pass(600)
    const question = screen.getByRole('dialog', { name: 'Cancel all open orders?' })
    await tap.click(within(question).getByRole('button', { name: 'Cancel all' }))
    await settle()
    expect(api.cancelAllOrders).toHaveBeenCalledTimes(1)
    expect(asked()).toEqual([
      ['error', SAID, LONG],
      ['error', SAID, LONG],
    ])
    expect(shown()).toHaveLength(1)
  })

  it('says a Cancel all that got no answer at all for as long, in a toast of its own', async () => {
    theme.appMode = 'live'
    api.cancelAllOrders.mockRejectedValue(
      new AxiosError('timeout of 45000ms exceeded', AxiosError.ECONNABORTED)
    )
    await cancelAll(LIMIT)
    expect(asked()).toEqual([
      [
        'warning',
        'No answer came for Cancel all: its cancels may still be going through. Wait for the orders’ status to change before cancelling again.',
        { duration: 12_000, position: 'bottom-center' },
      ],
    ])
  })

  it('leaves a plain success to the toaster’s own time and place, on a phone too', async () => {
    fakeScreen('phone')
    theme.appMode = 'live'
    api.cancelAllOrders.mockResolvedValue({
      status: 'success',
      message: 'Successfully canceled 1 orders',
      canceled_orders: ['2002'],
      failed_cancellations: [],
    })
    const tap = user()
    api.getOrders.mockResolvedValue({
      status: 'success',
      data: { orders: [LIMIT], statistics: {} },
    })
    renderBook('/orderbook', <OrderBook />)
    await settle()
    await tap.click(screen.getByRole('button', { name: 'Cancel all (1)' }))
    await pass(600)
    const question = screen.getByRole('dialog', { name: 'Cancel all open orders?' })
    await tap.click(within(question).getByRole('button', { name: 'Cancel all' }))
    await settle()
    expect(asked()).toEqual([['success', '1 order cancelled.', { id: ID }]])
  })
})
