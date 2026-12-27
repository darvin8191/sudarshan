import type { ScalpingAction } from '@/types/scalping'

/**
 * Whether the stop that is set stays when an order of the scalping terminal has gone (M6.9, v0.29.0).
 *
 * The terminal sets its stop for every entry after any order, a Sell of one lot of two included. That
 * put a short's stop, above the price and with its target below, in the place of the long's own. The
 * server's watch never acts on a position of the other side, so the lot that was left had no stop.
 * An order that leaves some of what is held the other way sets none: the stop that is set is the rest's.
 *
 * What is held is the page's own book, which can show a fill late. So what this page has sent against a
 * position counts until its figure changes, and the order after the last lot, which opens a position,
 * gets its stop. What adds to one does not count: Upstox may refuse it a moment later, and a short sold
 * then would be taken for a part of it. In doubt a stop is set, as before.
 */
export class SentAgainst {
  private readonly sent: Record<string, { held: number; quantity: number }> = {}

  /** Whether some of `held` (signed) is left once an order for `quantity` has gone, too. */
  leavesSome(leg: string, held: number, action: ScalpingAction, quantity: number): boolean {
    const against = action === 'SELL' ? held : -held
    return against - this.of(leg, held) - quantity > 0
  }

  /** An order for `quantity` has gone. */
  note(leg: string, held: number, action: ScalpingAction, quantity: number): void {
    if ((action === 'SELL' ? held : -held) <= 0) return
    this.sent[leg] = { held, quantity: this.of(leg, held) + quantity }
  }

  /** The close of all of `held` has gone. */
  closed(leg: string, held: number): void {
    this.note(leg, held, held > 0 ? 'SELL' : 'BUY', Math.abs(held))
  }

  private of(leg: string, held: number): number {
    const before = this.sent[leg]
    return before?.held === held ? before.quantity : 0
  }
}
