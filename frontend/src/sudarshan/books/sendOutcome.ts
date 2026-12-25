import axios, { AxiosError, AxiosHeaders } from 'axios'
import type { EachAnswer, SendOutcome, SentAnswer } from './sent'

/**
 * What the answer to an exit or a cancel says about the order (M6.9). Anything
 * that may have reached the broker is "not confirmed", never "failed": a
 * trader told it failed sends it again, and a second exit sized from a book
 * that has not caught up reverses the position instead of closing it.
 *
 * - No answer from the app at all (the network dropped, the 45 s wait ran
 *   out, or something in between answered for it): `unanswered`. The server
 *   may still be placing the order (one Upstox call can take 120 s), so the
 *   hold is longer (books/sent.ts).
 * - The app's own 5xx, and any answer it marks `not_confirmed` whatever its
 *   code: `unconfirmed`. Its view has ended, and the order may have gone: a
 *   read timeout or a dropped connection after Upstox took it is the app's
 *   JSON 500; Upstox taking it without naming an order is its 502; a close-all
 *   that sent some exits before the rest were refused is marked.
 * - Refused: any other 4xx that is the app's own answer, which it gives only
 *   before anything was sent (a missing field, the login, no position to
 *   exit, an exit for it still being placed, the rate limit), and a request
 *   that never left.
 * - A 400, 401 or 403 that is not the app's own answer is a gate in front of
 *   the view saying no before the request reached it (the security token
 *   step, the login check, the web server refusing the request): refused.
 * - Any other 4xx that is not the app's own answer (a page, or anything that is not
 *   its JSON with a status word) says nothing about the order: `unanswered`,
 *   like a page under a 5xx. Something in between wrote it, and it may have
 *   written it over an answer that was lost: a web server whose error page
 *   is missing answers "404 Not Found" for the app's "bad gateway" while the
 *   app restarts (review M2). Read as a refusal, that released the hold of an
 *   exit that may have gone. The cost of holding is one wait before a retry.
 */

/** A send that is not a refusal: the app could not confirm it, or no answer came at all. */
export type HeldOutcome = 'unconfirmed' | 'unanswered'

/**
 * The sends the books make, for the words their toasts use; a GTT's cancel from B1, the Action
 * Center's approvals from v0.28.0.
 */
export type SendKind =
  | 'exit'
  | 'exitAll'
  | 'cancel'
  | 'cancelAll'
  | 'gttCancel'
  | 'modify'
  | 'approve'
  | 'approveAll'

/** Whether a body is the app's own answer: a JSON object with its status word. */
export function appAnswered(body: unknown): body is { status: string; message?: unknown } {
  return (
    typeof body === 'object' &&
    body !== null &&
    typeof (body as { status?: unknown }).status === 'string'
  )
}

/** Whether the app says this answer may have reached the broker. */
export function notConfirmed(body: unknown): boolean {
  return appAnswered(body) && (body as { not_confirmed?: unknown }).not_confirmed === true
}

/**
 * What a send that threw says: `refused` when the app itself answered no
 * before anything was sent, or when the request never left (the security
 * token step before it failed); `unconfirmed` when the app answered and could
 * not confirm it; `unanswered` when no answer of the app's own came back,
 * under any status.
 */
/** Codes a gate in front of the order view answers with before anything is sent. */
const GATE_REFUSALS = new Set([400, 401, 403])

export function thrownOutcome(error: unknown): 'refused' | HeldOutcome {
  if (!axios.isAxiosError(error)) return 'refused'
  const response = error.response
  if (!response) return 'unanswered'
  if (!appAnswered(response.data)) {
    // A gate in front of the order view said no before the request reached it: the security
    // token step (Flask's own 400 page), the login check (401) or the web server refusing the
    // request itself (400, 403). Nothing was sent, and a hold would only delay a retry of an exit
    // that never left. No web server here writes these codes over a lost answer.
    if (GATE_REFUSALS.has(response.status)) return 'refused'
    // Any other code with a body that is not the app's own is no answer about the order.
    return 'unanswered'
  }
  if (response.status >= 500 || notConfirmed(response.data)) return 'unconfirmed'
  return 'refused'
}

/**
 * What a 2xx says when it is not the success it should be: `unanswered` when
 * it is not the app's own answer (a page from something in between),
 * `unconfirmed` when the app marks it, null when it is the app saying no.
 */
export function answeredHeld(body: unknown): HeldOutcome | null {
  if (!appAnswered(body)) return 'unanswered'
  return notConfirmed(body) ? 'unconfirmed' : null
}

/**
 * Whether the app refused because it is still placing an earlier exit for the
 * same position, or an Exit all (its 409, sudarshan/books/exit_guard.py): the
 * earlier one holds the row.
 */
export function stillPlacing(error: unknown): boolean {
  return (
    axios.isAxiosError(error) && error.response?.status === 409 && appAnswered(error.response.data)
  )
}

/**
 * What a request through axios would have thrown, for one that did not go through it or that never
 * left: every screen reads it the same way. Without `answer`, none came.
 */
export function asThrown(message: string, answer?: { status: number; data: unknown }): AxiosError {
  return new AxiosError(
    message,
    undefined,
    undefined,
    undefined,
    answer && { ...answer, statusText: '', headers: {}, config: { headers: new AxiosHeaders() } }
  )
}

/** Whether an answer is the sandbox's own (Analyze mode), which its event says too. */
export function fromSandbox(body: unknown): boolean {
  return (
    typeof body === 'object' && body !== null && (body as { mode?: unknown }).mode === 'analyze'
  )
}

/** The body of the answer a send threw with, if one came. */
export function answerBody(error: unknown): unknown {
  return axios.isAxiosError(error) ? error.response?.data : undefined
}

/** The app's own reason for a refusal, when it gave one. */
export function refusalReason(error: unknown): string | null {
  if (!axios.isAxiosError(error)) return null
  const data: unknown = error.response?.data
  const message =
    typeof data === 'object' && data !== null ? (data as { message?: unknown }).message : null
  return typeof message === 'string' && message.trim() ? message.trim() : null
}

/** An error code the way Upstox writes one before its words ("UDAPI1150: "). */
const ERROR_CODE = /\b[A-Z]{3,}\d{3,}\s*:\s*/g

/**
 * Upstox's own words without its error code, which a trader cannot act on: the
 * page's side of the server's `_refusal_words`, for an answer that still
 * carries one (a GTT's refusal does). Empty when nothing is left.
 */
export function withoutCode(text: unknown): string {
  if (typeof text !== 'string') return ''
  return text.replace(ERROR_CODE, '').split(/\s+/).filter(Boolean).join(' ')
}

/** An order id as the app names it, or null. */
function orderIdText(id: unknown): string | null {
  if (typeof id === 'number') return String(id)
  return typeof id === 'string' && id.trim() ? id.trim() : null
}

/** The order an exit's answer says it placed, when it names one. */
export function sentOrderId(body: unknown): string | null {
  if (typeof body !== 'object' || body === null) return null
  return orderIdText((body as { orderid?: unknown }).orderid)
}

/**
 * Every order an exit's answer says it placed: one per slice when the broker
 * sliced it (`orderids`), else the one it names.
 */
export function sentOrderIds(body: unknown): string[] {
  if (typeof body !== 'object' || body === null) return []
  const all = (body as { orderids?: unknown }).orderids
  const named = Array.isArray(all) ? all.map(orderIdText).filter((id) => id !== null) : []
  if (named.length > 0) return named as string[]
  const one = sentOrderId(body)
  return one ? [one] : []
}

/**
 * v0.28.0: whether an answer says the order waits for the owner's approval in the Action Center
 * (Semi-Auto) and named no order: nothing has left this machine, so it was not sent, and nothing is
 * held for it. The server reads an answer the same way (`sudarshan/books/surface_exits.py`,
 * `queued`); both are held to `sudarshan/books/tests/vectors/queued_answers.json`.
 */
export function waitsForApproval(body: unknown): boolean {
  if (!appAnswered(body) || body.status !== 'success') return false
  if ((body as { mode?: unknown }).mode !== 'semi_auto' || sentOrderId(body)) return false
  const parts = (body as { results?: unknown }).results
  return !(Array.isArray(parts) && parts.some((part) => sentOrderId(part) !== null))
}

/**
 * What an Exit all's answer says became of each position (its `positions`),
 * by the row's id (`exchange:symbol:product`, as the cards key a position):
 * sent with its orders, not confirmed (it may have gone), or nothing sent, with
 * the app's reason. Null when the answer does not say (an older server, the
 * sandbox's Exit all, or "Exit all is still being placed").
 */
export function exitAllEach(body: unknown): Record<string, EachAnswer> | null {
  if (typeof body !== 'object' || body === null) return null
  const positions = (body as { positions?: unknown }).positions
  if (!Array.isArray(positions)) return null
  const each: Record<string, EachAnswer> = {}
  for (const item of positions) {
    if (typeof item !== 'object' || item === null) continue
    const { exchange, symbol, product, outcome, reason } = item as Record<string, unknown>
    if (typeof exchange !== 'string' || typeof symbol !== 'string' || typeof product !== 'string') {
      continue
    }
    const id = `${exchange}:${symbol}:${product}`
    if (outcome === 'sent') each[id] = { outcome: 'sent', orderids: sentOrderIds(item) }
    else if (outcome === 'not_confirmed') each[id] = { outcome: 'unconfirmed' }
    else if (outcome === 'not_sent') {
      each[id] = {
        outcome: 'refused',
        ...(typeof reason === 'string' && reason.trim() ? { reason: reason.trim() } : {}),
      }
    }
  }
  return Object.keys(each).length > 0 ? each : null
}

/**
 * v0.25.0: what a Cancel all's answer says became of each order it names, by the order's id: a
 * cancel sent (`canceled_orders`), one not confirmed (`not_confirmed_cancellations`, or every
 * refused one when the answer is marked not confirmed and does not say which), or one refused
 * (`failed_cancellations`, the sandbox's with its reason). Null when the answer names no
 * `canceled_orders` at all (a refusal made before anything was sent, an answer of another shape).
 */
export function cancelAllEach(body: unknown): Record<string, EachAnswer> | null {
  if (typeof body !== 'object' || body === null) return null
  const said = body as {
    canceled_orders?: unknown
    failed_cancellations?: unknown
    not_confirmed_cancellations?: unknown
    not_confirmed?: unknown
  }
  if (!Array.isArray(said.canceled_orders)) return null
  const unsure = Array.isArray(said.not_confirmed_cancellations)
    ? new Set(said.not_confirmed_cancellations.map(orderIdText))
    : null
  const each: Record<string, EachAnswer> = {}
  for (const id of said.canceled_orders.map(orderIdText)) {
    if (id) each[id] = { outcome: 'sent' }
  }
  const failed = Array.isArray(said.failed_cancellations) ? said.failed_cancellations : []
  for (const item of failed) {
    const id = orderIdText(
      typeof item === 'object' && item !== null ? (item as { orderid?: unknown }).orderid : item
    )
    if (!id || each[id]) continue
    const maybe = unsure ? unsure.has(id) : notConfirmed(body)
    each[id] = { outcome: maybe ? 'unconfirmed' : 'refused' }
  }
  return each
}

/**
 * v0.25.0: how a Cancel all's hold settles on its answer. When the answer names its orders, each
 * named one by its own outcome, and an order it does not name (no cancel was sent for it: Upstox's
 * own Cancel all leaves an after-market order, say) as nothing sent, keeping its state. Otherwise
 * `fallback` for every order held, as before.
 */
export function cancelAllSettled(fallback: SendOutcome, body: unknown): SendOutcome | SentAnswer {
  const each = cancelAllEach(body)
  return each ? { outcome: 'refused', each } : fallback
}

/** What the toast says when it is not confirmed and the app said nothing of its own. */
export const NOT_CONFIRMED = {
  exit: 'This exit is not confirmed: it may have gone through. Check Orders before sending it again.',
  exitAll:
    'Exit all is not confirmed: some exits may have gone through. Check Orders before sending it again.',
  cancel:
    'This cancel is not confirmed: it may have gone through. Check the order’s status before cancelling it again.',
  cancelAll:
    'Cancel all is not confirmed: some cancels may have gone through. Check the orders’ status before cancelling again.',
  gttCancel:
    'This GTT cancel is not confirmed: it may have gone through. Check the GTT tab before cancelling it again.',
  modify:
    'This change is not confirmed: it may have gone through. Check the order in Orders before changing it again.',
  approve:
    'This approval is not confirmed: it may have gone through. Look at Orders before you approve or place the order again.',
  approveAll:
    'Approve All is not confirmed: some orders may have gone through. Look at Orders before you approve or place any of them again.',
} as const

/**
 * What the toast says when no answer came: the server may still be at it, and
 * an order still being placed does not show in Orders yet.
 */
export const NO_ANSWER = {
  exit: 'No answer came for this exit: it may still be going through. Wait for Positions or Orders to show it before sending another.',
  exitAll:
    'No answer came for Exit all: its exits may still be going through. Wait for Positions or Orders to show them before sending again.',
  cancel:
    'No answer came for this cancel: it may still be going through. Wait for the order’s status to change before cancelling again.',
  cancelAll:
    'No answer came for Cancel all: its cancels may still be going through. Wait for the orders’ status to change before cancelling again.',
  gttCancel:
    'No answer came for this GTT cancel: it may still be going through. Wait for the GTT tab to show it gone before cancelling again.',
  modify:
    'No answer came for this change: it may still be going through. Check the order in Orders before changing it again.',
  approve:
    'No answer came for this approval: it may still be going through. Look at Orders before you approve or place the order again.',
  approveAll:
    'No answer came for Approve All: its orders may still be going through. Look at Orders before you approve or place any of them again.',
} as const

/**
 * The toast for a send that is not a refusal. Without an answer, ours. With
 * one the app marks not confirmed, the app's own sentence (it writes them for
 * a trader, and says how many of an Exit all went); with any other, ours,
 * never an exception's words.
 */
export function heldText(kind: SendKind, outcome: HeldOutcome, body?: unknown): string {
  if (outcome === 'unanswered') return NO_ANSWER[kind]
  if (notConfirmed(body)) {
    const message = (body as { message?: unknown }).message
    if (typeof message === 'string' && message.trim()) return message.trim()
  }
  return NOT_CONFIRMED[kind]
}

/** What the app says when an earlier exit for a position is still being placed (its 409). */
export const EXIT_STILL_PLACING =
  'An exit for this position is still being placed. Wait for it, then check Orders.'

/**
 * The one toast an Exit all's result shows: the page's answer and the
 * close_position_event the server sends for the same result share it.
 */
export const EXIT_ALL_TOAST = 'sudarshan-exit-all-result'
