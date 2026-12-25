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

/** Long enough to read: nothing else on the screen says it. */
const READ_MS = 12_000

/** Say that it waits, and give the sentence back. One toast however often it is asked. */
export function sayWaits(kind: WaitKind): string {
  const category = kind === 'exit' || kind === 'close' || kind === 'closes' ? 'positions' : 'orders'
  showToast.warning(WAITS[kind], category, { id: `sudarshan-waits:${kind}`, duration: READ_MS })
  return WAITS[kind]
}
