import {
  type CancelAllToast,
  cancelAllToast,
  cancelAllToastOptions,
  cancelReasons,
  contractOf,
  described,
  type SandboxToast,
  units,
} from './sandboxToast'
import {
  answerBody,
  answeredHeld,
  heldText,
  refusalReason,
  thrownOutcome,
  withoutCode,
} from './sendOutcome'

/**
 * SUDARSHAN v0.26.0: what a Live order's toasts say, in the words the sandbox's use
 * (`sandboxToast.ts`), and which of them are one toast. The server announces an order it placed
 * (`order_event`) and an exit it sent (`close_position_event`) to every open tab, and the page
 * that sent it has its own answer:
 *
 * - An Exit in Live showed two toasts, "Exit sent: sell 130 NIFTY 25,900 CE · 15 Dec" and
 *   "Position close order placed successfully.", which names nothing. The event now names the
 *   position, its order and what went, so both say the first sentence under one id.
 * - A placed order read "SELL Order Placed for Symbol: NIFTY15DEC2625900CE, Order ID: 2612...",
 *   in the style of a refusal for every sell, and Holdings' Sell showed that beside its own
 *   "Order placed: sell 10 SBIN at market". One toast now, in the second's words.
 * - Exit all said "All Open Positions Squared Off" as its orders went, before a fill (v0.30.0).
 * - A cancel or a change Upstox refused read "Failed to cancel order": the cause, in Upstox's own
 *   words without its code, and what to do next.
 *
 * Words only: nothing here sends or decides anything, and no order id reaches a trader's screen.
 */

/** Text of a value, trimmed; '' for none. */
const text = (value: unknown): string =>
  value === null || value === undefined ? '' : String(value).trim()

/** The one toast a Live order's page and its server event share, by the order's id. */
export function orderToastId(orderid: unknown): string | undefined {
  const id = text(orderid)
  return id ? `live-order:${id}` : undefined
}

// ---------------------------------------------------------------------------
// An exit of one position.

/** What an exit sent: the position as its page has it, or the server's own word on it. */
export interface ExitSent {
  symbol?: unknown
  exchange?: unknown
  /** The side and quantity that went, when known. */
  sent?: { action?: unknown; quantity?: unknown } | null
}

/** "Exit sent: sell 65 NIFTY 25,900 CE · 15 Dec"; without what went, the contract alone. */
export function exitSentWords({ symbol, exchange, sent }: ExitSent): string {
  const contract = contractOf({ symbol, exchange })
  const side = text(sent?.action).toUpperCase()
  const quantity = Number(sent?.quantity)
  if ((side !== 'BUY' && side !== 'SELL') || !Number.isFinite(quantity) || quantity <= 0) {
    return `Exit sent: ${contract}`
  }
  return `Exit sent: ${side.toLowerCase()} ${units(quantity)} ${contract}`
}

/** The server's own sentence for an Exit all that went, which programs read too: kept as it is there. */
const SQUARED_OFF = 'All Open Positions Squared Off'

/**
 * What Exit all says in Live once its orders have gone (v0.30.0). "All Open Positions Squared Off"
 * was on the screen before any of them had filled, and a market order can rest unfilled (price
 * protection, a thin strike): a trader who reads that he is flat looks no further. What the server
 * could not check (its note) is kept, and any other sentence of its is said as it came.
 */
export function exitAllSentWords(message: unknown): string {
  const said = text(message)
  if (said && !said.startsWith(SQUARED_OFF)) return said
  const note = said.slice(SQUARED_OFF.length).replace(/^[.\s]+/, '')
  const sent = 'Exit all sent. Each position shows as closed once its exit has filled.'
  return note ? `${sent} ${note}` : sent
}

// ---------------------------------------------------------------------------
// An order the server placed.

/** The server's `order_event`: one order, or the count of a batch (subscribers/socketio_subscriber.py). */
export interface OrderPlacedEvent {
  symbol?: unknown
  action?: unknown
  orderid?: unknown
  exchange?: unknown
  price_type?: unknown
  quantity?: unknown
  price?: unknown
  trigger_price?: unknown
  /** A smart order: its request's quantity is the alert's, so only `sent` says what went. */
  smart?: unknown
  sent?: { action?: unknown; quantity?: unknown; closes?: unknown } | null
  batch_order?: unknown
}

/** A Live order's toast: its sentence, its style and the id it shares. */
export interface LiveToast {
  text: string
  style: 'success' | 'warning' | 'error'
  id?: string
}

/** "3/4" in a batch's action ("3/4 orders") or id ("3/4 legs"): how many went, of how many. */
function batchCount(
  event: OrderPlacedEvent
): { placed: number; total: number; what: string } | null {
  for (const said of [event.action, event.orderid]) {
    const found = /^(\d+)\s*\/\s*(\d+)\s*(orders|legs)?/i.exec(text(said))
    if (found) {
      return {
        placed: Number(found[1]),
        total: Number(found[2]),
        what: (found[3] ?? 'orders').toLowerCase(),
      }
    }
  }
  return null
}

function batchToast(event: OrderPlacedEvent): LiveToast | null {
  const count = batchCount(event)
  if (!count) return null
  const { placed, total, what } = count
  const type = text(event.price_type).toUpperCase()
  const side = text(event.action).toUpperCase()
  const named = side === 'BUY' || side === 'SELL' ? `${side.toLowerCase()} ` : ''
  // A basket and a strategy of legs name no one contract; a split order does.
  const lead =
    type === 'BASKET'
      ? 'Basket'
      : what === 'legs'
        ? `Multi-leg order on ${text(event.symbol)}`
        : `Split order, ${named}${contractOf({ symbol: event.symbol, exchange: event.exchange })}`
  const all = placed === total
  return {
    text: `${lead}: ${all ? '' : `${placed} of `}${total} ${total === 1 ? what.replace(/s$/, '') : what} placed${all ? '' : '. Check Orders for the rest.'}`,
    style: placed === 0 ? 'error' : all ? 'success' : 'warning',
  }
}

/**
 * The toast for the server's word that it placed an order in Live: "Order placed: sell 10 SBIN at
 * market", a stop as a stop, a smart order by what it sent. Null for an event that names nothing.
 */
export function orderPlacedToast(event: OrderPlacedEvent): LiveToast | null {
  if (event.batch_order) return batchToast(event)
  const sent = event.sent ?? null
  const smart = event.smart === true
  const order = described(
    {
      symbol: event.symbol,
      exchange: event.exchange,
      action: event.action,
      quantity: event.quantity,
      pricetype: event.price_type,
      price: event.price,
      trigger_price: event.trigger_price,
    },
    smart ? { action: sent?.action, quantity: sent?.quantity ?? null } : {}
  )
  const id = orderToastId(event.orderid)
  if (!order) return null
  if (smart && sent?.closes === true) {
    return { text: exitSentWords({ ...event, sent }), style: 'success', id }
  }
  return {
    text: `${order.stop ? 'Stop' : 'Order'} placed: ${order.words}`,
    style: 'success',
    id,
  }
}

// ---------------------------------------------------------------------------
// A cancel or a change that was refused.

/** What the server says when Upstox refused one and gave no reason. */
const NO_REASON = /^failed to (cancel|modify) order\.?$/i

/** How long a refusal of a working order's cancel stays: it is still working, and the words say so. */
export const REFUSED_READ_MS = 8_000

const REFUSED_WORDS = {
  cancel: {
    lead: 'Not cancelled',
    unsaid: 'Not cancelled: it was refused and no reason was given.',
    unsent: 'Not cancelled: the cancel could not be sent.',
    next: 'It may have filled or ended already. Your orders are being read again: if this one still works, cancel it again.',
    resend: 'The order still stands. Check your connection, then cancel it again.',
  },
  modify: {
    lead: 'Not changed',
    unsaid: 'Not changed: it was refused and no reason was given.',
    unsent: 'Not changed: the change could not be sent.',
    next: 'The order stands as it was. Correct the figures and send it again, or check it in Orders: it may have filled or ended already.',
    resend: 'The order stands as it was. Check your connection, then change it again.',
  },
} as const

/**
 * What a refused cancel or change says: the cause (Upstox's own words without their code, or the
 * app's sentence), and under it what to do next. `body` is an answer that came with a 2xx, `error`
 * what the call threw. One that never left (no answer, and not a lost one: the caller has asked
 * `thrownOutcome`) says that it was not sent.
 */
export function refusedToast(
  kind: 'cancel' | 'modify',
  { body, error }: { body?: unknown; error?: unknown }
): Required<Pick<SandboxToast, 'text' | 'detail'>> {
  const words = REFUSED_WORDS[kind]
  const said =
    typeof body === 'object' && body !== null ? (body as { message?: unknown }).message : null
  const reason = withoutCode(said ?? refusalReason(error))
  if (reason && !NO_REASON.test(reason)) {
    return {
      text: `${words.lead}: ${/[.!?]$/.test(reason) ? reason : `${reason}.`}`,
      detail: words.next,
    }
  }
  if (!reason && answerBody(error) === undefined && body === undefined) {
    return { text: words.unsent, detail: words.resend }
  }
  return { text: words.unsaid, detail: words.next }
}

// ---------------------------------------------------------------------------
// Cancel all, for a screen with no words of its own (the scalping terminal's F7).

/** A Cancel all's toast with the options every sender of it uses. */
export interface SaidCancelAll extends CancelAllToast {
  options: ReturnType<typeof cancelAllToastOptions>
}

/**
 * What a Live Cancel all answered, in the Orders page's words, a plain success too: "2 orders
 * cancelled.", "No working orders to cancel.", or what it left working.
 */
export function liveCancelAll(answer: unknown): SaidCancelAll {
  // The service lists a cancel with no usable answer among the failed ones: it may have gone.
  const unsure = (answer as { not_confirmed_cancellations?: unknown } | null)
    ?.not_confirmed_cancellations
  if (Array.isArray(unsure) && unsure.length > 0) {
    return {
      text: heldText('cancelAll', 'unconfirmed'),
      style: 'warning',
      options: cancelAllToastOptions('warning'),
    }
  }
  const said = cancelAllToast(answer)
  const held = said ? null : answeredHeld(answer)
  const toast: CancelAllToast = said ??
    (held && { text: heldText('cancelAll', held, answer), style: 'warning' }) ?? {
      text:
        withoutCode((answer as { message?: unknown } | null)?.message) ||
        'No order was cancelled. Check Orders, then try again.',
      style: 'error',
    }
  return { ...toast, options: cancelAllToastOptions(toast.style) }
}

/** The same for one that threw: refused with its reason, or one that may have gone. */
export function liveCancelAllFailed(error: unknown): SaidCancelAll {
  const outcome = thrownOutcome(error)
  const body = answerBody(error)
  if (outcome !== 'refused') {
    const reasons = cancelReasons(body)
    return {
      text: `${heldText('cancelAll', outcome, body)}${reasons ? ` ${reasons}` : ''}`,
      style: 'warning',
      options: cancelAllToastOptions('warning', outcome !== 'unanswered'),
    }
  }
  return {
    text:
      cancelAllToast(body)?.text ||
      withoutCode(refusalReason(error)) ||
      'No order was cancelled. Check your connection, then try again.',
    style: 'error',
    options: cancelAllToastOptions('error'),
  }
}
