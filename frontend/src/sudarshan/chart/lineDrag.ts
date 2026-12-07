/**
 * Where a dragged order line may go (M4.7, N7): the rule behind moving a
 * working order by sliding its label on the phone chart. Pure: every input is
 * an argument, nothing is read and nothing is sent. What it returns is the form
 * the Orders page's own modify already takes (`books/orderSends.ts`), with the
 * question to ask first and what to warn of.
 *
 * - A LIMIT order's line is its price; an SL-M order's is its trigger.
 * - A stop-limit order has two lines. Sliding its trigger moves the limit with
 *   it, the same distance away as before; sliding its limit moves the limit
 *   alone, and never across the trigger.
 * - The price dropped on is snapped to the instrument's tick. A move of less
 *   than one tick is no move: nothing is asked.
 *
 * Prices are worked as whole numbers (ten-thousandths of a rupee), so a tick of
 * 0.05 or of 0.0025 lands exactly. `lineDrag.vectors.json` is the contract.
 */
import { units } from '@/sudarshan/books/cards/format'
import type { ModifyForm } from '@/sudarshan/books/orderSends'
import type { HeldOutcome } from '@/sudarshan/books/sendOutcome'
import { formatPrice } from '@/sudarshan/dashboard/format'
import type { Order } from '@/types/trading'

/** The tick used when the instrument's own is not known. */
export const DEFAULT_TICK = 0.05
/** How long a move waits for the order book to show it, with no book read. */
export const MOVE_WAIT_MS = 15_000
/** How long a move with no answer at all is held: one Upstox call can take 120 s. */
export const NO_ANSWER_WAIT_MS = 150_000
/** How many book reads may still show the old price before the line goes back. */
export const MOVE_READS = 2

const UNIT = 10_000
const whole = (price: number): number => Math.round(price * UNIT)

export type LinePart = 'price' | 'trigger'

export interface MoveTarget {
  /** What the existing modify is sent: quantity and type as they are. */
  form: ModifyForm
  /** The dragged line's price before and after. */
  from: number
  to: number
  /** "Move BUY 65 LIMIT from ₹102.50 to ₹104.05?" */
  question: string
  /** Said under the question; a warning never stops the move. */
  warnings: string[]
}

export type MoveAnswer = MoveTarget | { problem: string } | null

const WORKING = new Set(['open', 'pending', 'trigger pending'])

/**
 * Whether an order's line may be moved at all, and if not, the sentence that
 * says why; null when it may.
 */
export function unmovable(
  order: Pick<Order, 'pricetype' | 'order_status'>,
  { cancelSent = false, moving = false }: { cancelSent?: boolean; moving?: boolean } = {}
): string | null {
  const status = String(order.order_status ?? '').toLowerCase()
  if (status === 'complete') return 'This order has filled, so it cannot be moved.'
  if (!WORKING.has(status)) return 'This order is no longer open, so it cannot be moved.'
  if (order.pricetype === 'MARKET') return 'A market order has no price to move.'
  if (cancelSent)
    return 'A cancel was sent for this order. Wait for Orders to show what became of it.'
  if (moving) return 'A move was sent for this order. Wait for Orders to show it.'
  return null
}

const rupees = (value: number, decimals: number): string => `₹${formatPrice(value, decimals)}`

/**
 * What dropping an order's line at `toPrice` asks for: the modify's form, the
 * question and its warnings; a problem, when the drop cannot be an order; or
 * null, when it is no move (under one tick, or a line this order does not have).
 */
export function target(
  order: Order,
  part: LinePart,
  toPrice: number,
  tick: number | null,
  ltp: number | null
): MoveAnswer {
  const step = whole(tick && tick > 0 ? tick : DEFAULT_TICK)
  if (!(step > 0) || !Number.isFinite(toPrice)) return null
  const decimals = step % 100 === 0 ? 2 : 4
  const type = order.pricetype
  const price = whole(Number(order.price) || 0)
  const trigger = whole(Number(order.trigger_price) || 0)
  const hasLine =
    (type === 'LIMIT' && part === 'price') ||
    (type === 'SL-M' && part === 'trigger') ||
    type === 'SL'
  if (!hasLine) return null
  const from = part === 'price' ? price : trigger
  if (!(from > 0)) return null
  // The nearest tick, and never under one tick.
  const to = Math.max(step, Math.round(whole(toPrice) / step) * step)
  if (Math.abs(to - from) < step) return null

  let nextPrice = price
  let nextTrigger = trigger
  if (part === 'price') nextPrice = to
  else {
    nextTrigger = to
    // A stop-limit's limit keeps its distance from the trigger (owner decision D2).
    if (type === 'SL') nextPrice = Math.max(step, to + (price - trigger))
  }
  if (type === 'SL' && part === 'price') {
    if (order.action === 'BUY' && nextPrice < nextTrigger)
      return { problem: "A buy stop's limit cannot be under its trigger." }
    if (order.action === 'SELL' && nextPrice > nextTrigger)
      return { problem: "A sell stop's limit cannot be over its trigger." }
  }

  const say = (value: number) => rupees(value / UNIT, decimals)
  const pending = Number((order as Order & { pending_quantity?: unknown }).pending_quantity)
  const size = units(pending > 0 ? pending : Number(order.quantity) || 0)
  const question =
    type === 'SL' && part === 'trigger'
      ? `Move the stop of ${order.action} ${size}: trigger ${say(trigger)} to ${say(nextTrigger)}, limit ${say(price)} to ${say(nextPrice)}?`
      : type === 'SL'
        ? `Move the limit of ${order.action} ${size} SL from ${say(price)} to ${say(nextPrice)}? Its trigger stays at ${say(trigger)}.`
        : `Move ${order.action} ${size} ${type} from ${say(from)} to ${say(to)}?`

  const warnings: string[] = []
  const last = ltp !== null && Number.isFinite(ltp) && ltp > 0 ? whole(ltp) : null
  if (last !== null) {
    if (type === 'LIMIT') {
      if (order.action === 'BUY' && to >= last)
        warnings.push(
          `${say(to)} is ${to === last ? 'at' : 'above'} the last price ${say(last)}: it may fill at once.`
        )
      if (order.action === 'SELL' && to <= last)
        warnings.push(
          `${say(to)} is ${to === last ? 'at' : 'below'} the last price ${say(last)}: it may fill at once.`
        )
    } else if (
      part === 'trigger' &&
      (order.action === 'BUY' ? nextTrigger <= last : nextTrigger >= last)
    ) {
      warnings.push(
        `This trigger is on the other side of the last price ${say(last)}. The broker may refuse it or act on it at once.`
      )
    }
  }

  return {
    form: {
      pricetype: type,
      quantity: Number(order.quantity) || 0,
      price: nextPrice / UNIT,
      trigger_price: nextTrigger / UNIT,
    },
    from: from / UNIT,
    to: to / UNIT,
    question,
    warnings,
  }
}

/** A move the existing modify accepted, waiting for the order book to show it. */
export interface SentMove {
  orderid: string
  part: LinePart
  from: number
  to: number
  /** When the modify was accepted, epoch ms. */
  sentAt: number
  /** Book reads asked for after `sentAt` that still showed the old price. */
  reads: number
  /** The modify was not confirmed, or no answer came: the broker may have taken it. */
  held?: HeldOutcome
}

/** How long a sent move waits for the book before its line goes back. */
export function waitOf(move: Pick<SentMove, 'held'>): number {
  return move.held === 'unanswered' ? NO_ANSWER_WAIT_MS : MOVE_WAIT_MS
}

/**
 * What became of a sent move, by the order as the book now has it:
 *
 * - `done`: the book shows the order at the new price, or final, or no longer
 *   lists it. The book's own line is the truth again.
 * - `back`: two book reads, or 15 s, still show the old price. The line goes
 *   back and the screen says so. Nothing is sent again. A move that was not
 *   confirmed waits its whole time whatever the reads show (150 s when no
 *   answer came), because the book may not have it yet.
 * - `moving`: still waiting; the line stays at the new price, marked as sent.
 */
export function settle(
  move: SentMove,
  order: Pick<Order, 'price' | 'trigger_price' | 'order_status' | 'pricetype'> | null,
  now: number
): 'moving' | 'done' | 'back' {
  if (!order || unmovable(order) !== null) return 'done'
  const shown = whole(Number(move.part === 'price' ? order.price : order.trigger_price) || 0)
  if (shown === whole(move.to)) return 'done'
  const read = move.held === undefined && move.reads >= MOVE_READS
  if (read || now - move.sentAt >= waitOf(move)) return 'back'
  return 'moving'
}

/**
 * "Moving to ₹104.05 · sent": a sent move's label on the chart, and "To ₹104.05 · not
 * confirmed" when the modify may have gone. No time: with one the label ran past a 320 px
 * screen with Larger text (v0.22.0 phone review M6), and the wait is seconds.
 */
export function movingWords(move: SentMove, decimals: number): string {
  return move.held
    ? `To ${rupees(move.to, decimals)} · not confirmed`
    : `Moving to ${rupees(move.to, decimals)} · sent`
}

/** What is said when the book kept the old price. */
export function backWords(move: SentMove, decimals: number, sandbox: boolean): string {
  if (move.held)
    return `This move was not confirmed, and ${sandbox ? 'the sandbox' : 'Upstox'} still shows ${rupees(move.from, decimals)} for this order. Open Orders to check it before moving it again.`
  return `${sandbox ? 'The sandbox' : 'Upstox'} still shows ${rupees(move.from, decimals)} for this order. Open Orders to check it.`
}
