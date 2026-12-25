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
 *
 * v0.25.0: in Analyze mode the sandbox says each result in a toast of its own as well
 * (`analyzer_update`, hooks/useSocket.ts), so the trader read a modify, a cancel and an Exit
 * twice, the Exit's contract in two forms. An answer from the sandbox (its `mode`) is said here
 * in the sandbox's words and with its toast's id (books/sandboxToast.ts), so it shows once,
 * whichever comes first; no answer at all keeps a toast of its own. Words only: what is sent and
 * what each returns are unchanged.
 */
import { tradingApi } from '@/api/trading'
import type { Order, Position } from '@/types/trading'
import { showToast } from '@/utils/toast'
import { sayWaits } from './approvalWords'
import { exitSentWords, orderToastId, REFUSED_READ_MS, refusedToast } from './liveToast'
import {
  APP_EXIT_STRATEGY,
  changeSentToast,
  type SandboxRequest,
  type SandboxToast,
  sandboxOrderToast,
  sandboxRefusal,
  sandboxToastId,
} from './sandboxToast'
import {
  answerBody,
  answeredHeld,
  type HeldOutcome,
  heldText,
  refusalReason,
  sentOrderId,
  sentOrderIds,
  stillPlacing,
  thrownOutcome,
  waitsForApproval,
  withoutCode,
} from './sendOutcome'
import type { SendOutcome, SentAnswer } from './sent'

type Category = 'orders' | 'positions'
type Style = 'success' | 'info' | 'warning' | 'error'

/** Whether an answer is the sandbox's own (Analyze mode), which its event says too. */
function fromSandbox(body: unknown): boolean {
  return (
    typeof body === 'object' && body !== null && (body as { mode?: unknown }).mode === 'analyze'
  )
}

/** One toast, with the id another sender of the same result shares and a line under it. */
function say(
  style: Style,
  text: string,
  category: Category,
  id?: string,
  detail?: string,
  duration?: number
) {
  if (id || detail || duration) {
    showToast[style](text, category, {
      ...(id ? { id } : {}),
      ...(detail ? { description: detail } : {}),
      ...(duration ? { duration } : {}),
    })
  } else showToast[style](text, category)
}

/**
 * v0.26.0: a refused cancel or change: the cause and what to do next (`liveToast.ts`), on screen
 * long enough to read. It read "Failed to cancel order", and the order was still working.
 */
function sayRefused(kind: 'cancel' | 'modify', answer: { body?: unknown; error?: unknown }) {
  const { text, detail } = refusedToast(kind, answer)
  say('error', text, 'orders', undefined, detail, REFUSED_READ_MS)
}

/** What a Live cancel that went says: the row says which order, so never its id. */
export const CANCEL_SENT = 'Cancel sent. The order shows as cancelled once Orders has it.'

/** A sandbox answer's toast, as the sandbox's own event says it (books/sandboxToast.ts). */
function sayAsSandbox(said: SandboxToast, style: Style, category: Category, id?: string) {
  say(said.style ?? style, said.text, category, id, said.detail)
}

/**
 * A refusal the sandbox gave, as its event says it (the contract in words under it) and with that
 * toast's id. False, having said nothing, when the answer is not the sandbox's or gave no reason.
 */
function sayRefusedAsSandbox(
  request: SandboxRequest,
  body: unknown,
  reason: string | null,
  category: Category
): boolean {
  if (!reason || !fromSandbox(body)) return false
  const said = sandboxRefusal(request, { message: reason })
  if (!said) return false
  sayAsSandbox(said, 'error', category, sandboxToastId(request))
  return true
}

/** The id an answer the app could not confirm shares with the sandbox's own toast for it. */
function heldId(request: SandboxRequest, outcome: HeldOutcome, body: unknown): string | undefined {
  // With no answer at all, the sandbox's toast may be the answer that never came: its own toast.
  return outcome === 'unconfirmed' && fromSandbox(body) ? sandboxToastId(request) : undefined
}

/**
 * The request blueprints/orders.py's close route sends the sandbox for this Exit in Analyze mode,
 * as far as its toast reads it.
 */
function exitRequest(position: Position): SandboxRequest {
  return {
    api_type: 'placesmartorder',
    strategy: APP_EXIT_STRATEGY,
    symbol: position.symbol,
    exchange: position.exchange,
    product: position.product,
    pricetype: 'MARKET',
    quantity: '0',
    position_size: '0',
  }
}

/**
 * Exit one position at market: the Positions page's Close. `expectedMode` (D22, the quick-order
 * screen) names the mode the exit was decided in: the server sends nothing in the other.
 */
export async function closePositionSend(
  position: Position,
  refresh: () => void,
  expectedMode?: 'analyze' | 'live'
): Promise<SendOutcome | SentAnswer> {
  try {
    const response = await (expectedMode
      ? tradingApi.closePosition(position.symbol, position.exchange, position.product, expectedMode)
      : tradingApi.closePosition(position.symbol, position.exchange, position.product))
    const request = exitRequest(position)
    // v0.28.0: kept for approval (a server from before it went at once): not sent, nothing held.
    if (waitsForApproval(response)) {
      sayWaits('exit')
      return 'refused'
    }
    if (response.status === 'success') {
      // SUDARSHAN: says what was sent, from the position, in the confirmation's words; the
      // server's sentence read "BUY Order Placed ... Qty: 0" for a long being sold.
      // v0.25.0: the contract as every toast names it (contractInWords), and in Analyze mode
      // the sandbox's own words and toast (an answer naming no order says it sent nothing).
      const held = Number(position.quantity) || 0
      const side = held > 0 ? 'SELL' : 'BUY'
      const sent = { action: side, quantity: Math.abs(held), closes: true }
      const said = fromSandbox(response)
        ? sandboxOrderToast(
            request,
            sentOrderId(response) && held ? { ...response, sent } : response
          )
        : null
      if (said) sayAsSandbox(said, 'success', 'positions', sandboxToastId(request))
      else {
        // v0.26.0: one toast with the server's own word on this exit (hooks/useSocket.ts), which
        // showed a second one: the same words under the order's id.
        const went = held === 0 ? null : sent
        const words = exitSentWords({ ...position, sent: went })
        say('success', words, 'positions', orderToastId(sentOrderId(response)))
      }
      refresh()
      // The orders this placed are the exit's own, not any other on its side.
      return { outcome: 'sent', orderids: sentOrderIds(response) }
    }
    const held = answeredHeld(response)
    if (held) {
      say('warning', heldText('exit', held, response), 'positions', heldId(request, held, response))
      refresh()
      return held
    }
    showToast.error(response.message || 'Failed to close position', 'positions')
  } catch (err) {
    const outcome = thrownOutcome(err)
    const body = answerBody(err)
    const request = exitRequest(position)
    if (outcome !== 'refused') {
      say('warning', heldText('exit', outcome, body), 'positions', heldId(request, outcome, body))
      refresh()
      return outcome
    }
    const reason = refusalReason(err)
    if (!sayRefusedAsSandbox(request, body, reason, 'positions')) {
      showToast.error(reason ?? 'Failed to close position', 'positions')
    }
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
  // v0.25.0: the cancel as the sandbox's event names it, for the one toast they share.
  const request: SandboxRequest = { api_type: 'cancelorder', orderid }
  try {
    const response = await tradingApi.cancelOrder(orderid)
    if (response.status === 'success') {
      const said = fromSandbox(response) ? sandboxOrderToast(request, response) : null
      if (said) sayAsSandbox(said, 'success', 'orders', sandboxToastId(request))
      // A sentence, never the order's id (v0.23.0 phone review L8): the row itself says which.
      else showToast.success(CANCEL_SENT, 'orders')
      readSoon(refresh, gone)
      return 'sent'
    }
    const held = answeredHeld(response)
    if (held) {
      say('warning', heldText('cancel', held, response), 'orders', heldId(request, held, response))
      readSoon(refresh, gone)
      return held
    }
    sayRefused('cancel', { body: response })
  } catch (error) {
    const outcome = thrownOutcome(error)
    const body = answerBody(error)
    if (outcome !== 'refused') {
      say('warning', heldText('cancel', outcome, body), 'orders', heldId(request, outcome, body))
      readSoon(refresh, gone)
      return outcome
    }
    const reason = refusalReason(error)
    if (!sayRefusedAsSandbox(request, body, reason, 'orders')) sayRefused('cancel', { error })
  }
  // v0.26.0: a refused cancel is most often for an order that has filled or ended: the book on
  // screen is read again, so the row says so.
  readSoon(refresh, gone)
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
  const body = {
    symbol: order.symbol,
    exchange: order.exchange,
    action: order.action,
    product: order.product,
    pricetype: pt,
    quantity: form.quantity,
    ...(sendsPrice && { price: form.price }),
    ...(sendsTrigger && { trigger_price: form.trigger_price }),
  }
  // v0.25.0: the change as the sandbox's event names it, for the one toast they share.
  const request: SandboxRequest = { api_type: 'modifyorder', orderid: order.orderid, ...body }

  try {
    const response = await tradingApi.modifyOrder(order.orderid, body)
    if (response.status === 'success') {
      // v0.25.0: the order as it now stands ("Order modified: <id>" before), in Analyze mode in
      // the sandbox's own words and toast.
      const said = fromSandbox(response) ? sandboxOrderToast(request, response) : null
      if (said) sayAsSandbox(said, 'success', 'orders', sandboxToastId(request))
      else {
        const sent = changeSentToast(request)
        say('success', sent.text, 'orders', undefined, sent.detail)
      }
      readSoon(refresh, gone)
      return 'sent'
    }
    const held = answeredHeld(response)
    if (held) {
      say('warning', heldText('modify', held, response), 'orders', heldId(request, held, response))
      readSoon(refresh, gone)
      return held
    }
    sayRefused('modify', { body: response })
  } catch (error) {
    const outcome = thrownOutcome(error)
    const answer = answerBody(error)
    if (outcome !== 'refused') {
      say(
        'warning',
        heldText('modify', outcome, answer),
        'orders',
        heldId(request, outcome, answer)
      )
      readSoon(refresh, gone)
      return outcome
    }
    const reason = withoutCode(refusalReason(error))
    if (!sayRefusedAsSandbox(request, answer, reason, 'orders')) sayRefused('modify', { error })
  }
  return 'refused'
}
