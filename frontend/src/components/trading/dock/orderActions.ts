/**
 * The dock's order actions, as plain functions: cancel one order, close one
 * position, cancel every order, close every position.
 *
 * They lived inside the dock component. The chart's right-click menu offers
 * the same cancel and close for the symbol on the chart, and it must not grow
 * a second order path beside this one, so both call these. Each goes through
 * the session web routes the dock always used, which read the platform's
 * analyzer switch on the server: in analyzer mode the order goes to the
 * sandbox, in live mode to the broker, and nothing here decides which.
 *
 * Toasts follow the scalping terminal's split. In analyzer mode the
 * analyzer_update event toasts every outcome globally, so these only speak
 * when that handler will not: live mode, or a transport error.
 */

import { tradingApi } from '@/api/trading'
import type { AppMode } from '@/stores/themeStore'
// SUDARSHAN v0.28.0: an order that waits for approval is never called sent.
import { sayWaits } from '@/sudarshan/books/approvalWords'
// SUDARSHAN M6.9: a send that may have gone says so in the app's words, never the transport's.
// SUDARSHAN v0.26.0: a refused cancel or change says why and what next, in the Orders page's words.
import { REFUSED_READ_MS, refusedToast } from '@/sudarshan/books/liveToast'
import { saidBySandbox } from '@/sudarshan/books/namedMode' // SUDARSHAN D22
import { CANCEL_SENT } from '@/sudarshan/books/orderSends'
// SUDARSHAN v0.25.0: Cancel all's result in the Orders page's words, as long (phone review 2, M2).
import { cancelAllToast, cancelAllToastOptions } from '@/sudarshan/books/sandboxToast'
import {
  answerBody,
  heldText,
  type SendKind,
  thrownOutcome,
  waitsForApproval,
} from '@/sudarshan/books/sendOutcome'
import { showToast } from '@/utils/toast'
import type { DockOrder, DockPosition } from './blotter'

export interface OrderActionContext {
  appMode: AppMode
  /**
   * True when trading is locked (a replay on screen, a workspace switching),
   * having already told the trader why. Asked first, every time.
   */
  refuse(): boolean
  /** Refetch the books once the action has been sent. */
  refresh(): void
}

/**
 * The trader-facing reason out of an API error, falling back to the
 * transport's message.
 */
export function apiErrorMessage(e: unknown): string {
  const err = e as { response?: { data?: { message?: string } }; message?: string }
  return err.response?.data?.message || err.message || 'Request failed'
}

/** Whether the analyzer_update handler already toasts this failure. */
function handledGlobally(ctx: OrderActionContext, e: unknown): boolean {
  return saidBySandbox(ctx.appMode, e) // SUDARSHAN D22: but not a refusal for the mode
}

/**
 * SUDARSHAN M6.9: a send that threw. Refused, the reason given; otherwise (no
 * answer, the 45 s wait run out, or not confirmed) it may have gone, said in
 * the app's words: never "timeout of 45000ms exceeded" in red.
 */
function sendFailed(kind: SendKind, e: unknown): void {
  const outcome = thrownOutcome(e)
  if (outcome === 'refused') showToast.error(apiErrorMessage(e), 'orders')
  else showToast.warning(heldText(kind, outcome, answerBody(e)), 'orders')
}

/** SUDARSHAN v0.26.0: a refused cancel or change: the cause, and what to do next under it. */
export function sayDockRefusal(
  kind: 'cancel' | 'modify',
  answer: { body?: unknown; error?: unknown }
): void {
  const { text, detail } = refusedToast(kind, answer)
  showToast.error(text, 'orders', { description: detail, duration: REFUSED_READ_MS })
}

/** Cancel one working order. True when the server accepted the cancel. */
export async function cancelDockOrder(order: DockOrder, ctx: OrderActionContext): Promise<boolean> {
  if (ctx.refuse()) return false
  let ok = false
  try {
    const res = await tradingApi.cancelOrder(order.orderid)
    ok = res.status === 'success'
    if (ok) {
      // cancel_order_event only plays the sound in live mode.
      // SUDARSHAN v0.26.0: the Orders page's sentence, never the order's id.
      if (ctx.appMode === 'live') showToast.success(CANCEL_SENT, 'orders')
    } else if (ctx.appMode === 'live') {
      sayDockRefusal('cancel', { body: res }) // SUDARSHAN v0.26.0
    }
  } catch (e) {
    if (!handledGlobally(ctx, e)) {
      // SUDARSHAN v0.26.0
      if (thrownOutcome(e) === 'refused') sayDockRefusal('cancel', { error: e })
      else sendFailed('cancel', e)
    }
  }
  ctx.refresh()
  return ok
}

/**
 * Square off one position through the per-position web route. Success is
 * toasted by the close_position_event it raises, in both modes. True when
 * the server accepted the square-off.
 */
export async function closeDockPosition(
  p: DockPosition,
  ctx: OrderActionContext
): Promise<boolean> {
  if (ctx.refuse()) return false
  let ok = false
  try {
    const res = await tradingApi.closePosition(p.symbol, p.exchange, p.product)
    const waits = waitsForApproval(res) // SUDARSHAN v0.28.0
    if (waits) sayWaits('exit')
    ok = res.status === 'success' && !waits
    if (!ok && !waits && ctx.appMode === 'live') {
      showToast.error(res.message || 'Close failed', 'orders')
    }
  } catch (e) {
    if (!handledGlobally(ctx, e)) sendFailed('exit', e)
  }
  ctx.refresh()
  return ok
}

export async function cancelAllDockOrders(ctx: OrderActionContext): Promise<void> {
  if (ctx.refuse()) return
  try {
    const res = await tradingApi.cancelAllOrders()
    // SUDARSHAN v0.25.0 (phone review 2, M2): one that left orders working (a broker's own Cancel
    // all can leave an after-market order) or had a cancel refused says so, as the Orders page
    // does, for as long (`cancelAllToastOptions`); it said nothing, the order still OPEN here. A
    // plain success is still silent: the rows say it. In Analyze mode the sandbox's own
    // analyzer_update says every outcome.
    const said = cancelAllToast(res)
    if (ctx.appMode === 'live') {
      if (said && (said.style === 'warning' || said.style === 'error')) {
        showToast[said.style](said.text, 'orders', cancelAllToastOptions(said.style))
      } else if (res.status === 'info') {
        // SUDARSHAN M6.9: none open is not a failure; one that failed answers a 4xx or 5xx.
        showToast.info(res.message || 'No open orders to cancel', 'orders')
      } else if (res.status !== 'success') {
        showToast.error(
          res.message || 'Cancel all failed',
          'orders',
          cancelAllToastOptions('error')
        )
      }
    }
  } catch (e) {
    if (!handledGlobally(ctx, e)) {
      // SUDARSHAN v0.25.0 (phone review 2, M1): its refusal or "not confirmed" stays as long.
      const outcome = thrownOutcome(e)
      if (outcome === 'refused')
        showToast.error(apiErrorMessage(e), 'orders', cancelAllToastOptions('error'))
      else
        showToast.warning(
          heldText('cancelAll', outcome, answerBody(e)),
          'orders',
          cancelAllToastOptions('warning', outcome !== 'unanswered')
        )
    }
  }
  ctx.refresh()
}

export async function closeAllDockPositions(ctx: OrderActionContext): Promise<void> {
  if (ctx.refuse()) return
  try {
    const res = await tradingApi.closeAllPositions()
    if (res.status !== 'success' && ctx.appMode === 'live') {
      showToast.error(res.message || 'Close all failed', 'orders')
    }
  } catch (e) {
    if (!handledGlobally(ctx, e)) sendFailed('exitAll', e)
  }
  ctx.refresh()
}
