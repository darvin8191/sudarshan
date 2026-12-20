/**
 * The calls the Positions and Orders pages make for one position or one order
 * (M6.9), in one place, so another screen that offers the same action makes the
 * very same call and says the very same things (the phone chart's line sheet,
 * M4.7 C6). Moved here from the pages unchanged: nothing in this file is a new
 * way to send an order.
 *
 * Each returns what became of it, so the caller can hold its button
 * (`books/sent.ts`). An answer that may have reached the broker is
 * "not confirmed", never "failed": a second exit would reverse the position.
 * `refresh` is the caller's own book read.
 */
import { tradingApi } from '@/api/trading'
import { units } from '@/sudarshan/books/cards/format'
import { spokenContract } from '@/sudarshan/watchlist/rows'
import type { Order, Position } from '@/types/trading'
import { showToast } from '@/utils/toast'
import {
  answerBody,
  answeredHeld,
  type HeldOutcome,
  heldText,
  refusalReason,
  sentOrderIds,
  stillPlacing,
  thrownOutcome,
  withoutCode,
} from './sendOutcome'
import type { SendOutcome, SentAnswer } from './sent'

/** Exit one position at market: the Positions page's Close. */
export async function closePositionSend(
  position: Position,
  refresh: () => void
): Promise<SendOutcome | SentAnswer> {
  try {
    const response = await tradingApi.closePosition(
      position.symbol,
      position.exchange,
      position.product
    )
    if (response.status === 'success') {
      // SUDARSHAN: says what was sent, from the position, in the confirmation's words; the
      // server's sentence read "BUY Order Placed ... Qty: 0" for a long being sold.
      const held = Number(position.quantity) || 0
      const contract = spokenContract(position.symbol, position.exchange)
      showToast.success(
        held === 0
          ? `Exit sent: ${contract}`
          : `Exit sent: ${held > 0 ? 'sell' : 'buy'} ${units(Math.abs(held))} ${contract}`,
        'positions'
      )
      refresh()
      // The orders this placed are the exit's own, not any other on its side.
      return { outcome: 'sent', orderids: sentOrderIds(response) }
    }
    const held = answeredHeld(response)
    if (held) {
      showToast.warning(heldText('exit', held, response), 'positions')
      refresh()
      return held
    }
    showToast.error(response.message || 'Failed to close position', 'positions')
  } catch (err) {
    const outcome = thrownOutcome(err)
    if (outcome !== 'refused') {
      showToast.warning(heldText('exit', outcome, answerBody(err)), 'positions')
      refresh()
      return outcome
    }
    showToast.error(refusalReason(err) ?? 'Failed to close position', 'positions')
    // An earlier exit for it is still being placed (the app's 409): that one holds the row.
    if (stillPlacing(err)) return 'placing'
  }
  return 'refused'
}

/** How long after a cancel or a modify the book is read again, giving the broker a moment. */
const ORDER_REFRESH_MS = 1000

/**
 * The book's read a moment after a cancel or a modify (v0.25.0): dropped, timer and all, once the
 * screen that asked has gone (`gone`, the chart's own signal, `useChartBooks`), so a chart left
 * meanwhile reads nothing. Without one, read as before.
 */
function readSoon(refresh: () => void, gone?: AbortSignal): void {
  if (gone?.aborted) return
  const stop = () => clearTimeout(timer)
  const timer = setTimeout(() => {
    gone?.removeEventListener('abort', stop)
    refresh()
  }, ORDER_REFRESH_MS)
  gone?.addEventListener('abort', stop, { once: true })
}

/** Cancel one working order: the Orders page's Cancel. */
export async function cancelOrderSend(
  orderid: string,
  refresh: () => void,
  gone?: AbortSignal
): Promise<SendOutcome> {
  try {
    const response = await tradingApi.cancelOrder(orderid)
    if (response.status === 'success') {
      // A sentence, never the order's id (v0.23.0 phone review L8): the row itself says which.
      showToast.success('Cancel sent. The order shows as cancelled once Orders has it.', 'orders')
      readSoon(refresh, gone)
      return 'sent'
    }
    const held = answeredHeld(response)
    if (held) {
      showToast.warning(heldText('cancel', held, response), 'orders')
      readSoon(refresh, gone)
      return held
    }
    showToast.error(response.message || 'Failed to cancel order', 'orders')
  } catch (error) {
    const outcome = thrownOutcome(error)
    if (outcome !== 'refused') {
      showToast.warning(heldText('cancel', outcome, answerBody(error)), 'orders')
      readSoon(refresh, gone)
      return outcome
    }
    showToast.error(refusalReason(error) ?? 'Failed to cancel order', 'orders')
  }
  return 'refused'
}

/** What a modify may change; the rest of the order goes back as it is. */
export interface ModifyForm {
  pricetype: string
  quantity: number
  price: number
  trigger_price: number
}

/**
 * What became of a modify: accepted (`sent`), refused before anything went, or
 * not a refusal (no answer, or one the app could not confirm): the broker may
 * have taken it, so it is never called failed (v0.22.0 phone review M1).
 */
export type ModifyOutcome = 'sent' | 'refused' | HeldOutcome

/**
 * Modify one working order: the Orders page's Modify Order. `sent` once the
 * modification was accepted. A caller closes its form on anything but
 * `refused`; whatever the outcome, nothing is sent again from here.
 */
export async function modifyOrderSend(
  order: Order,
  form: ModifyForm,
  refresh: () => void,
  /** v0.25.0: the screen's own life: the book's read after it is dropped once it has gone. */
  gone?: AbortSignal
): Promise<ModifyOutcome> {
  const pt = form.pricetype
  const sendsPrice = pt === 'LIMIT' || pt === 'SL'
  const sendsTrigger = pt === 'SL' || pt === 'SL-M'

  try {
    const response = await tradingApi.modifyOrder(order.orderid, {
      symbol: order.symbol,
      exchange: order.exchange,
      action: order.action,
      product: order.product,
      pricetype: pt,
      quantity: form.quantity,
      ...(sendsPrice && { price: form.price }),
      ...(sendsTrigger && { trigger_price: form.trigger_price }),
    })
    if (response.status === 'success') {
      showToast.success(`Order modified: ${order.orderid}`, 'orders')
      readSoon(refresh, gone)
      return 'sent'
    }
    const held = answeredHeld(response)
    if (held) {
      showToast.warning(heldText('modify', held, response), 'orders')
      readSoon(refresh, gone)
      return held
    }
    showToast.error(withoutCode(response.message) || 'Failed to modify order', 'orders')
  } catch (error) {
    const outcome = thrownOutcome(error)
    if (outcome !== 'refused') {
      showToast.warning(heldText('modify', outcome, answerBody(error)), 'orders')
      readSoon(refresh, gone)
      return outcome
    }
    showToast.error(withoutCode(refusalReason(error)) || 'Failed to modify order', 'orders')
  }
  return 'refused'
}
