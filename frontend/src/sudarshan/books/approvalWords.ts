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

export type WaitKind = 'order' | 'orders' | 'exit' | 'close' | 'closes' | 'protect'

const AT = 'for your approval in the Action Center'

export const WAITS: Readonly<Record<WaitKind, string>> = {
  order: `Nothing has gone out yet: this order waits ${AT}.`,
  orders: `Nothing has gone out yet: these orders wait ${AT}.`,
  exit: `Nothing has gone out yet: this exit waits ${AT}.`,
  close: `Nothing has gone out yet: this close waits ${AT}. Approved, it closes only what you still hold then. To be out now, use Exit in Positions.`,
  closes: `Nothing has gone out yet: these closes wait ${AT}. Approved, each closes only what you still hold then. To be out now, use Exit all in Positions.`,
  protect: `Protect is not set yet: it waits ${AT}.`,
}

/** Thrown where a caller reports by throwing (the /trading chart's own feed): it is no failure. */
export class OrderWaits extends Error {
  constructor(kind: WaitKind = 'order') {
    super(WAITS[kind])
    this.name = 'OrderWaits'
  }
}

/**
 * Under one of the app's own orders in the Action Center: the mode it was placed in, since approved
 * in the other one it goes nowhere, and that a close is not sent at the quantity beside it, which is
 * what was held as it was pressed (`kept.py`, `approved.py`). Null for an alert's or a script's.
 */
export function waitsNote(order: { placed_in?: string; closes?: true }): string | null {
  const said = [
    order.placed_in && `Placed in ${order.placed_in}.`,
    order.closes && 'A close: it goes at what you still hold when you approve it.',
  ].filter(Boolean)
  return said.length > 0 ? said.join(' ') : null
}

/** How long the Action Center's page shows why an approval placed nothing, or not all of it. */
export const APPROVAL_READ_MS = { duration: 12_000 }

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
