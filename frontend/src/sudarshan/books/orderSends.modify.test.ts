/**
 * The Orders page's modify, shared with the phone chart (v0.22.0 phone review M1): an answer
 * that was lost, or that the app could not confirm, is "not confirmed", never "Failed to modify
 * order", because Upstox may have taken it. Only an answer given before anything was sent is a
 * refusal. Nothing here sends twice.
 */
import { AxiosError, AxiosHeaders } from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ modifyOrder: vi.fn() }))
const toast = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('@/api/trading', () => ({ tradingApi: api }))
vi.mock('@/utils/toast', () => ({ showToast: toast }))

import type { Order } from '@/types/trading'
import { modifyOrderSend } from './orderSends'
import { NO_ANSWER, NOT_CONFIRMED } from './sendOutcome'

const ORDER = {
  orderid: 'A1',
  symbol: 'ACME',
  exchange: 'NSE',
  action: 'BUY',
  product: 'MIS',
} as Order
const FORM = { pricetype: 'LIMIT', quantity: 10, price: 802.1, trigger_price: 0 }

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
  vi.useFakeTimers()
  api.modifyOrder.mockReset()
  for (const each of Object.values(toast)) each.mockReset()
})

async function send() {
  const refresh = vi.fn()
  const outcome = await modifyOrderSend(ORDER, FORM, refresh)
  vi.advanceTimersByTime(1000)
  return { outcome, refresh }
}

describe('a modify', () => {
  it('that was accepted is sent, and the book is read again', async () => {
    api.modifyOrder.mockResolvedValue({ status: 'success', orderid: 'A1' })
    const { outcome, refresh } = await send()
    expect(outcome).toBe('sent')
    expect(refresh).toHaveBeenCalledTimes(1)
  })

  it('whose answer never came is not confirmed, never failed, and the book is read again', async () => {
    api.modifyOrder.mockRejectedValue(new AxiosError('timeout of 45000ms exceeded', 'ECONNABORTED'))
    const { outcome, refresh } = await send()
    expect(outcome).toBe('unanswered')
    expect(toast.warning).toHaveBeenCalledWith(NO_ANSWER.modify, 'orders')
    expect(NO_ANSWER.modify).toBe(
      'No answer came for this change: it may still be going through. Check the order in Orders before changing it again.'
    )
    expect(toast.error).not.toHaveBeenCalled()
    expect(refresh).toHaveBeenCalledTimes(1)
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)
  })

  it('that the app could not confirm says so in our words, never the failure’s own', async () => {
    api.modifyOrder.mockRejectedValue(
      answered(500, { status: 'error', message: "HTTPSConnectionPool(host='x'): Read timed out." })
    )
    const { outcome, refresh } = await send()
    expect(outcome).toBe('unconfirmed')
    expect(toast.warning).toHaveBeenCalledWith(NOT_CONFIRMED.modify, 'orders')
    expect(NOT_CONFIRMED.modify).toBe(
      'This change is not confirmed: it may have gone through. Check the order in Orders before changing it again.'
    )
    expect(toast.error).not.toHaveBeenCalled()
    expect(refresh).toHaveBeenCalledTimes(1)
  })

  it('answered by a page under a 5xx, or by something that is not the app, is not confirmed', async () => {
    api.modifyOrder.mockRejectedValue(answered(502, '<html>Bad Gateway</html>'))
    expect((await send()).outcome).toBe('unanswered')
    api.modifyOrder.mockResolvedValue('<html>a page</html>')
    expect((await send()).outcome).toBe('unanswered')
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('that Upstox refused is refused, in Upstox’s words without its code', async () => {
    api.modifyOrder.mockRejectedValue(
      answered(400, { status: 'error', message: 'UDAPI100041: Price is out of the day range' })
    )
    const { outcome, refresh } = await send()
    expect(outcome).toBe('refused')
    expect(toast.error).toHaveBeenCalledWith('Price is out of the day range', 'orders')
    expect(toast.warning).not.toHaveBeenCalled()
    expect(refresh).not.toHaveBeenCalled()
  })
})
