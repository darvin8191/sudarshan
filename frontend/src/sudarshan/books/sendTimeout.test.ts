/**
 * An exit or a cancel waits 45 s for its answer and no longer (M6.9): past it,
 * the request is given up and reads as "not confirmed", never as failed. The
 * web client sets no timeout of its own, so without this an exit in flight said
 * "Sending exit" for as long as the request hung (nginx ends it at 300 s).
 */
import { AxiosError, type AxiosRequestConfig } from 'axios'
import { afterEach, describe, expect, it, vi } from 'vitest'

const toast = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('@/utils/toast', () => ({ showToast: toast }))

import { webClient } from '@/api/client'
import { SEND_TIMEOUT_MS, tradingApi } from '@/api/trading'
import type { Order } from '@/types/trading'
import { modifyHeldNow, sendModifyHeld } from './modifyHold'
import { modifyOrderSend } from './orderSends'
import { NO_ANSWER, thrownOutcome } from './sendOutcome'
import { resetSentForTests } from './sent'

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
  resetSentForTests()
})

describe('an exit or a cancel', () => {
  it.each([
    [
      'Exit',
      () => tradingApi.closePosition('NIFTY27OCT2625900CE', 'NFO', 'MIS'),
      '/close_position',
    ],
    ['Exit all', () => tradingApi.closeAllPositions(), '/close_all_positions'],
    ['Cancel', () => tradingApi.cancelOrder('1001'), '/cancel_order'],
    ['Cancel all', () => tradingApi.cancelAllOrders(), '/cancel_all_orders'],
  ])('%s waits 45 s for its answer', async (_, send, path) => {
    const post = vi.spyOn(webClient, 'post').mockResolvedValue({ data: { status: 'success' } })
    await send()
    expect(post).toHaveBeenCalledWith(path, expect.anything(), { timeout: 45_000 })
    expect(SEND_TIMEOUT_MS).toBe(45_000)
  })

  it('given up at 45 s, has no answer: it may still be going through', () => {
    // What axios throws when its timeout runs out: no answer at all.
    const timedOut = new AxiosError('timeout of 45000ms exceeded', AxiosError.ECONNABORTED)
    expect(thrownOutcome(timedOut)).toBe('unanswered')
  })
})

// v0.25.0 held review F2: the change of a working order was posted with no timeout, so one that
// got no answer held every Modify of the order for as long as the request lived (still held at
// 600 s), not the 150 s from the tap the hold says.
describe('a change of a working order', () => {
  const ORDER = {
    orderid: '1001',
    symbol: 'NIFTY29DEC2626000CE',
    exchange: 'NFO',
    action: 'SELL',
    product: 'NRML',
    quantity: 65,
    price: 0,
    trigger_price: 88,
  } as Order
  const FORM = { pricetype: 'SL-M', quantity: 65, price: 0, trigger_price: 92 }

  /** A server that never answers: the request ends only when its own timeout, if any, runs out. */
  const noAnswer = (_url: string, _body?: unknown, config?: AxiosRequestConfig) =>
    new Promise<never>((_resolve, reject) => {
      const ms = config?.timeout
      if (ms)
        setTimeout(
          () => reject(new AxiosError(`timeout of ${ms}ms exceeded`, AxiosError.ECONNABORTED)),
          ms
        )
    })

  it('waits 45 s for its answer, as an exit or a cancel does', async () => {
    const post = vi.spyOn(webClient, 'post').mockResolvedValue({ data: { status: 'success' } })
    await tradingApi.modifyOrder('1001', {
      symbol: ORDER.symbol,
      exchange: 'NFO',
      action: 'SELL',
      product: 'NRML',
      pricetype: 'SL-M',
      quantity: 65,
      trigger_price: 92,
    })
    expect(post).toHaveBeenCalledWith(
      '/modify_order',
      {
        orderid: '1001',
        symbol: ORDER.symbol,
        exchange: 'NFO',
        action: 'SELL',
        product: 'NRML',
        pricetype: 'SL-M',
        quantity: 65,
        trigger_price: 92,
        expected_mode: 'live',
      },
      { timeout: 45_000 }
    )
  })

  it('with no answer at all, holds a second change 150 s from the tap and no longer, sending nothing again', async () => {
    vi.useFakeTimers()
    const post = vi.spyOn(webClient, 'post').mockImplementation(noAnswer)
    const refresh = vi.fn()
    const first = sendModifyHeld(false, ORDER, () => modifyOrderSend(ORDER, FORM, refresh))
    expect(first).not.toBeNull()
    let outcome: unknown = null
    void first?.then((said) => {
      outcome = said
    })
    const again = vi.fn(async () => 'sent' as const)

    await vi.advanceTimersByTimeAsync(149_000)
    expect(sendModifyHeld(false, ORDER, again)).toBeNull()
    const at149 = modifyHeldNow(false, '1001')

    await vi.advanceTimersByTimeAsync(2_000)
    expect(modifyHeldNow(false, '1001')).toBeNull()
    expect(sendModifyHeld(false, ORDER, again)).not.toBeNull()
    expect(again).toHaveBeenCalledTimes(1)
    expect(post).toHaveBeenCalledTimes(1)
    // Given up at 45 s: no answer, in the words a change with no answer has always had.
    expect(outcome).toBe('unanswered')
    expect(toast.warning).toHaveBeenCalledWith(NO_ANSWER.modify, 'orders')
    expect(at149).toBe(
      'Change not confirmed: no answer came, and it may still be going through. Wait for the order to show it before changing it again.'
    )
  })
})
