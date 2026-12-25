import { AxiosError, AxiosHeaders } from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { DockOrder, DockPosition } from './blotter'
import {
  cancelAllDockOrders,
  cancelDockOrder,
  closeDockPosition,
  type OrderActionContext,
} from './orderActions'

const fake = vi.hoisted(() => ({
  api: { cancelOrder: vi.fn(), closePosition: vi.fn(), cancelAllOrders: vi.fn() },
  toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))
vi.mock('@/api/trading', () => ({ tradingApi: fake.api }))
vi.mock('@/utils/toast', () => ({ showToast: fake.toast }))

const order = { orderid: '42', symbol: 'SBIN', exchange: 'NSE' } as DockOrder
const position = { symbol: 'SBIN', exchange: 'NSE', product: 'MIS', quantity: 10 } as DockPosition
const ctx = (over: Partial<OrderActionContext> = {}): OrderActionContext => ({
  appMode: 'live',
  refuse: vi.fn(() => false),
  refresh: vi.fn(),
  ...over,
})

beforeEach(() => {
  vi.clearAllMocks()
  fake.api.cancelOrder.mockResolvedValue({ status: 'success' })
  fake.api.closePosition.mockResolvedValue({ status: 'success' })
})

describe('the dock order actions', () => {
  it('cancel sends the order id and reports success', async () => {
    const c = ctx()
    expect(await cancelDockOrder(order, c)).toBe(true)
    expect(fake.api.cancelOrder).toHaveBeenCalledWith('42')
    expect(c.refresh).toHaveBeenCalled()
  })

  it('close sends symbol, exchange and product to the square-off route', async () => {
    expect(await closeDockPosition(position, ctx())).toBe(true)
    expect(fake.api.closePosition).toHaveBeenCalledWith('SBIN', 'NSE', 'MIS')
  })

  it('sends nothing while trading is locked', async () => {
    const c = ctx({ refuse: vi.fn(() => true) })
    expect(await cancelDockOrder(order, c)).toBe(false)
    expect(await closeDockPosition(position, c)).toBe(false)
    expect(fake.api.cancelOrder).not.toHaveBeenCalled()
    expect(fake.api.closePosition).not.toHaveBeenCalled()
  })

  it('leaves analyzer outcomes to the global analyzer toast', async () => {
    fake.api.closePosition.mockResolvedValue({ status: 'error', message: 'No position' })
    expect(await closeDockPosition(position, ctx({ appMode: 'analyzer' }))).toBe(false)
    expect(fake.toast.error).not.toHaveBeenCalled()
    expect(await closeDockPosition(position, ctx({ appMode: 'live' }))).toBe(false)
    expect(fake.toast.error).toHaveBeenCalledWith('No position', 'orders')
  })

  // SUDARSHAN v0.28.0: a refusal of the app's own never reached the sandbox, so its event said
  // nothing, and neither did the dock or the × on the chart.
  it.each([
    [409, 'An exit for NIFTY 25900 CE is already on its way (sent 10:15:00).'],
    [403, 'Invalid openalgo apikey'],
  ])('says in Analyze what the app itself refused (%s), and leaves the sandbox’s to it', async (status, message) => {
    const no = (data: object) =>
      new AxiosError('x', 'ERR', undefined, undefined, {
        status,
        statusText: '',
        headers: {},
        config: { headers: new AxiosHeaders() },
        data: { status: 'error', message, ...data },
      })
    fake.api.closePosition.mockRejectedValueOnce(no({ mode: 'analyze' }))
    await closeDockPosition(position, ctx({ appMode: 'analyzer' }))
    expect(fake.toast.error).not.toHaveBeenCalled()
    fake.api.closePosition.mockRejectedValueOnce(no({}))
    await closeDockPosition(position, ctx({ appMode: 'analyzer' }))
    expect(fake.toast.error.mock.calls).toEqual([[message, 'orders']])
  })

  it('says a send that may still be going through in the app’s words, never the transport’s', async () => {
    // SUDARSHAN M6.9: what axios throws when the 45 s wait runs out.
    const timedOut = new AxiosError('timeout of 45000ms exceeded', AxiosError.ECONNABORTED)
    fake.api.closePosition.mockRejectedValueOnce(timedOut)
    expect(await closeDockPosition(position, ctx())).toBe(false)
    fake.api.cancelOrder.mockRejectedValueOnce(timedOut)
    expect(await cancelDockOrder(order, ctx())).toBe(false)

    expect(fake.toast.error).not.toHaveBeenCalled()
    expect(fake.toast.warning.mock.calls).toEqual([
      [
        'No answer came for this exit: it may still be going through. Wait for Positions or Orders to show it before sending another.',
        'orders',
      ],
      [
        'No answer came for this cancel: it may still be going through. Wait for the order’s status to change before cancelling again.',
        'orders',
      ],
    ])
  })

  it('still shows a refusal in red, with the reason the app gave', async () => {
    fake.api.closePosition.mockRejectedValueOnce(
      new AxiosError('Request failed', 'ERR_BAD_REQUEST', undefined, undefined, {
        status: 409,
        statusText: '',
        headers: {},
        config: { headers: new AxiosHeaders() },
        data: {
          status: 'error',
          message:
            'An exit for this position is still being placed. Wait for it, then check Orders.',
        },
      })
    )
    expect(await closeDockPosition(position, ctx())).toBe(false)
    expect(fake.toast.error).toHaveBeenCalledWith(
      'An exit for this position is still being placed. Wait for it, then check Orders.',
      'orders'
    )
  })

  // SUDARSHAN v0.26.0: it read "Order cancelled: 42" and "Failed to cancel order".
  it('says a cancel went in a sentence, and a refused one with its cause and the next step', async () => {
    await cancelDockOrder(order, ctx())
    expect(fake.toast.success.mock.calls).toEqual([
      ['Cancel sent. The order shows as cancelled once Orders has it.', 'orders'],
    ])
    fake.api.cancelOrder.mockRejectedValueOnce(
      new AxiosError('Request failed', 'ERR_BAD_REQUEST', undefined, undefined, {
        status: 400,
        statusText: '',
        headers: {},
        config: { headers: new AxiosHeaders() },
        data: { status: 'error', message: 'UDAPI100050: Order is complete' },
      })
    )
    const c = ctx()
    expect(await cancelDockOrder(order, c)).toBe(false)
    expect(fake.toast.error.mock.calls).toEqual([
      [
        'Not cancelled: Order is complete.',
        'orders',
        {
          description:
            'It may have filled or ended already. Your orders are being read again: if this one still works, cancel it again.',
          duration: 8_000,
        },
      ],
    ])
    expect(c.refresh).toHaveBeenCalled()
  })

  it('says Cancel all found none open without calling it a failure', async () => {
    // SUDARSHAN M6.9: the app answers "info" only when there were no open orders.
    fake.api.cancelAllOrders.mockResolvedValueOnce({
      status: 'info',
      message: 'No open orders to cancel',
    })
    await cancelAllDockOrders(ctx())
    expect(fake.toast.info).toHaveBeenCalledWith('No open orders to cancel', 'orders')
    expect(fake.toast.error).not.toHaveBeenCalled()
  })
})

/**
 * v0.25.0 phone review 2, M2: in Live mode the dock's Cancel all said nothing when it left orders
 * working (an after-market order a broker's own Cancel all does not include), with one order still
 * OPEN in its Orders tab. It now says what the Orders page says, for as long (12 s); a plain
 * success stays silent, and in Analyze mode the sandbox's own event still says every outcome.
 */
describe('the dock Cancel all that left orders working (phone review 2, M2)', () => {
  const LONG = { id: 'sudarshan-cancel-all-result', duration: 12_000 }
  const ONE_LEFT =
    '1 working order was not included. Cancel it on its own in Orders, or wait a moment if it was placed, changed or cancelled just now.'

  it('says how many it left working, as the Orders page says it', async () => {
    fake.api.cancelAllOrders.mockResolvedValueOnce({
      status: 'success',
      message: `Successfully canceled 1 orders. ${ONE_LEFT}`,
      canceled_orders: ['D1'],
      failed_cancellations: [],
      skipped_orders: ['D2'],
    })
    const c = ctx()
    await cancelAllDockOrders(c)
    expect(fake.toast.warning.mock.calls).toEqual([
      [`1 order cancelled. ${ONE_LEFT}`, 'orders', LONG],
    ])
    expect(fake.toast.success).not.toHaveBeenCalled()
    expect(c.refresh).toHaveBeenCalled()
  })

  it('says none was cancelled with only such orders working', async () => {
    fake.api.cancelAllOrders.mockResolvedValueOnce({
      status: 'info',
      message: `No order was cancelled. ${ONE_LEFT}`,
      canceled_orders: [],
      failed_cancellations: [],
      skipped_orders: ['D2'],
    })
    await cancelAllDockOrders(ctx())
    expect(fake.toast.warning.mock.calls).toEqual([
      [`No order was cancelled. ${ONE_LEFT}`, 'orders', LONG],
    ])
    expect(fake.toast.info).not.toHaveBeenCalled()
  })

  it('stays silent on a plain success: its rows say it', async () => {
    fake.api.cancelAllOrders.mockResolvedValueOnce({
      status: 'success',
      message: 'Successfully canceled 2 orders',
      canceled_orders: ['D1', 'D2'],
      failed_cancellations: [],
    })
    await cancelAllDockOrders(ctx())
    for (const each of Object.values(fake.toast)) expect(each).not.toHaveBeenCalled()
  })

  it('leaves every outcome to the sandbox’s own toast in Analyze mode', async () => {
    fake.api.cancelAllOrders.mockResolvedValueOnce({
      status: 'success',
      message: 'Successfully canceled 1 orders',
      canceled_orders: ['D1'],
      failed_cancellations: [],
      skipped_orders: ['D2'],
    })
    await cancelAllDockOrders(ctx({ appMode: 'analyzer' }))
    for (const each of Object.values(fake.toast)) expect(each).not.toHaveBeenCalled()
  })

  it('keeps a refusal on screen as long, in the reason the app gave', async () => {
    const message =
      "Cancel all did not cancel every order. Of 2 open orders, 1 was cancelled and 1 was refused. Check the orders' status before cancelling again."
    fake.api.cancelAllOrders.mockRejectedValueOnce(
      new AxiosError('Request failed', 'ERR_BAD_REQUEST', undefined, undefined, {
        status: 400,
        statusText: '',
        headers: {},
        config: { headers: new AxiosHeaders() },
        data: { status: 'error', message, canceled_orders: ['D1'], failed_cancellations: ['D2'] },
      })
    )
    await cancelAllDockOrders(ctx())
    expect(fake.toast.error.mock.calls).toEqual([[message, 'orders', LONG]])
  })

  it('keeps "no answer came" as long, in a toast of its own', async () => {
    fake.api.cancelAllOrders.mockRejectedValueOnce(
      new AxiosError('timeout of 45000ms exceeded', AxiosError.ECONNABORTED)
    )
    await cancelAllDockOrders(ctx())
    expect(fake.toast.warning.mock.calls).toEqual([
      [
        'No answer came for Cancel all: its cancels may still be going through. Wait for the orders’ status to change before cancelling again.',
        'orders',
        { duration: 12_000 },
      ],
    ])
  })
})
