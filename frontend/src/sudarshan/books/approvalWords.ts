/**
 * An order that waits for the owner's approval in the Action Center (Semi-Auto), as every screen
 * says it (M6.9, v0.28.0).
 *
 * The server answers such an order "success" and names no order. A screen that read only the
 * "success" said "Exit sent", "Basket placed: 0/0 orders" or "Protect set" of something that had not
 * left this machine. Whether an answer is one of those is `waitsForApproval` (sendOutcome.ts), and
 * what is said is here: never "sent", "placed" or "failed", and always where it waits.
 */
import { showToast } from '@/utils/toast'
import { answerBody, answeredHeld, heldText, refusalReason, thrownOutcome } from './sendOutcome'

export type WaitKind =
  | 'order'
  | 'orderNoStop'
  | 'orders'
  | 'exit'
  | 'close'
  | 'closes'
  | 'closeAtPrice'
  | 'notCompared'
  | 'protect'
  | 'protectHeld'

const AT = 'for your approval in the Action Center'

export const WAITS: Readonly<Record<WaitKind, string>> = {
  order: `Nothing has gone out yet: this order waits ${AT}.`,
  // The scalping terminal, with its stop or target for every entry switched on.
  orderNoStop: `Nothing has gone out yet: this order waits ${AT}. Your stop and target are not set for it: set them on the position once you have approved it.`,
  orders: `Nothing has gone out yet: these orders wait ${AT}.`,
  exit: `Nothing has gone out yet: this exit waits ${AT}.`,
  close: `Nothing has gone out yet: this close waits ${AT}. Approved, it closes only what you still hold then. To be out now, use Exit in Positions.`,
  closes: `Nothing has gone out yet: these closes wait ${AT}. Approved, each closes only what you still hold then. To be out now, use Exit all in Positions.`,
  // A limit order, a stop or a target: it is not out at the moment he approves it.
  closeAtPrice: `Nothing has gone out yet: this order waits ${AT}. Approved, it is sized to close only what you still hold then, and waits at its price.`,
  // The server could not read what is held, so it cannot say that the order opens a position.
  notCompared: `Nothing has gone out yet: this order waits ${AT}. What you hold could not be read just now, so approved it goes only if it closes what you hold then. If it is meant to open a position, reject it there and place it again.`,
  protect: `Protect is not set yet: it waits ${AT}.`,
  protectHeld: `Protect is not set yet: it waits ${AT}. Approved, it is set for no more than you still hold then.`,
}

/** Thrown where a caller reports by throwing (the /trading chart's own feed): it is no failure. */
export class OrderWaits extends Error {
  readonly kind: WaitKind

  constructor(kind: WaitKind = 'order') {
    super(WAITS[kind])
    this.name = 'OrderWaits'
    this.kind = kind
  }
}

/** What the server says beside "it waits" of an order it looked at (`kept.told`). */
interface Found {
  closes?: unknown
  not_compared?: unknown
}

/**
 * Which sentence is said of one order that waits: the server compared it with what is held as it
 * kept it (`compared.py`), and says so in its answer. `plain` is for one that opens a position.
 */
export function waitKindOf(
  answer: unknown,
  priceType: string,
  plain: 'order' | 'orderNoStop' = 'order'
): WaitKind {
  const found = answer as Found | null | undefined
  if (found?.closes === true) return priceType === 'MARKET' ? 'close' : 'closeAtPrice'
  return found?.not_compared === true ? 'notCompared' : plain
}

/** Why the close of a scalping stop does not go by itself, as the server says it (`scalp_stops.py`). */
export type ClosesWait = 'semi_auto' | 'mode_unread'

/** Beside a stop, a target or a trail of the scalping terminal, before one is hit. */
export const STOP_WAITS: Readonly<Record<ClosesWait, string>> = {
  semi_auto:
    'Semi-Auto is on: when a stop, a target or a trail set here is hit, its close waits for your approval in the Action Center. Until you approve it, nothing goes out and the position stays open.',
  mode_unread:
    'The app could not read whether your orders wait for your approval. Until it can, a stop, a target or a trail that is hit closes nothing.',
}

/** What the answer to the terminal's stops says of it; null when their closes go at once. */
export function closesWaitOf(answer: unknown): ClosesWait | null {
  const why = (answer as { closes_wait?: unknown } | null | undefined)?.closes_wait
  return why === 'semi_auto' || why === 'mode_unread' ? why : null
}

/** What the Action Center's row carries of a waiting order (`approved.shown`, and the order itself). */
interface WaitingOrder {
  placed_in?: string
  closes?: true
  not_compared?: true
  /** Of a basket: how many of its orders closed something when it was kept (`approved_basket.py`). */
  closing_legs?: number
  api_type?: string
  price_type?: string
  status?: string
}

/** What the approval of a waiting order will do, where that is not simply the order beside it. */
function approvalDoes(order: WaitingOrder): string | null {
  if (order.status && order.status !== 'pending') return null
  if (order.not_compared) {
    return 'Approved, it goes only if it closes what you hold then. If not, nothing goes out and it stays here.'
  }
  if (order.closing_legs) {
    const some =
      order.closing_legs === 1
        ? 'One of its orders closes'
        : `${order.closing_legs} of its orders close`
    return `${some} what you held. Approved, it goes whole only while you still hold that. If not, nothing goes out and it stays here.`
  }
  if (!order.closes) return null
  if (order.api_type === 'placegttorder') {
    return 'Approved, it is set for no more than you still hold in Holdings then.'
  }
  return (order.price_type ?? 'MARKET') === 'MARKET'
    ? 'A close: it goes at what you still hold when you approve it.'
    : 'A close: approved, it waits at its price for no more than you still hold then.'
}

/**
 * Under one of the app's own orders in the Action Center: the mode it was placed in, since approved
 * in the other one it goes nowhere, and what its approval will do, since that can be less than the
 * quantity beside it, or nothing (`approved.terms`). Null for an alert's or a script's order.
 */
export function waitsNote(order: WaitingOrder): string | null {
  const placed = order.placed_in ? `Placed in ${order.placed_in}.` : null
  return [placed, approvalDoes(order)].filter(Boolean).join(' ') || null
}

/** How long the Action Center's page shows why an approval placed nothing, or not all of it. */
export const APPROVAL_READ_MS = { duration: 12_000 }

const NOT_APPROVED = {
  approve: 'Failed to approve order',
  approveAll: 'Failed to approve all orders',
} as const

/**
 * An approval that threw. The server says why nothing went, or that it cannot say (`approved.py`), and
 * its words stand. With no answer of its own (the network, a page of the web server) the order may
 * have gone: that is said, and never that it failed, or the owner approves or places it again.
 */
export function sayNotApproved(kind: keyof typeof NOT_APPROVED, error: unknown): void {
  const outcome = thrownOutcome(error)
  const said = outcome === 'unanswered' ? null : refusalReason(error)
  if (outcome === 'refused' || said) {
    showToast.error(said ?? NOT_APPROVED[kind], 'actionCenter', APPROVAL_READ_MS)
  } else
    showToast.warning(heldText(kind, outcome, answerBody(error)), 'actionCenter', APPROVAL_READ_MS)
}

/** An answer of "yes" that is not the app's own (its error page, for a view that broke). */
export function sayIfNotAnswered(kind: keyof typeof NOT_APPROVED, body: unknown): boolean {
  if (answeredHeld(body) !== 'unanswered') return false
  showToast.warning(heldText(kind, 'unanswered'), 'actionCenter', APPROVAL_READ_MS)
  return true
}

/**
 * What an approved order that names no order at Upstox (or in the sandbox) says of itself in the
 * Approved list: approved is not placed. `no_action`: it needed no order, so none went; `rejected`:
 * it was refused, or its answer never came, and the row cannot say which. Null for every other.
 */
export function notPlaced(order: {
  status: string
  broker_status?: string | null
  broker_order_id?: string | null
}): string | null {
  if (order.status !== 'approved' || order.broker_order_id) return null
  if (order.broker_status === 'no_action') return 'Nothing sent'
  return order.broker_status === 'rejected' ? 'Not confirmed' : null
}

/** Long enough to read: nothing else on the screen says it. */
const READ_MS = 12_000

/** Say that it waits, and give the sentence back. One toast however often it is asked. */
export function sayWaits(kind: WaitKind): string {
  const category = kind === 'exit' || kind === 'close' || kind === 'closes' ? 'positions' : 'orders'
  showToast.warning(WAITS[kind], category, { id: `sudarshan-waits:${kind}`, duration: READ_MS })
  return WAITS[kind]
}

/**
 * A set of orders of which not all went out (a basket, a spread), with the first reason given. A leg
 * whose answer was lost may have gone, so none is ever called failed: it read "1 ok, 1 failed", and
 * a spread's one leg "placed: 1/2 legs" in green.
 */
export function partlyWent(went: number, all: number, why?: string): string {
  const said = why?.trim() ?? ''
  return [
    went > 0
      ? `${went} of the ${all} orders went out.`
      : `${all === 1 ? 'The order is not' : `None of the ${all} orders is`} confirmed.`,
    said && (/[.!?]$/.test(said) ? said : `${said}.`),
    'Look at Orders before you place any of them again.',
  ]
    .filter(Boolean)
    .join(' ')
}
