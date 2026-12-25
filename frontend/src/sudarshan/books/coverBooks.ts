/**
 * The two books as the cover rule's inputs (M5.20): for every instrument with a
 * position or a working order, what is held in each product, its working
 * orders and its newest fill, and the rule's answer (`cover.ts`). Pure: the
 * books are arguments.
 *
 * What is held is the positions row, corrected by the order book's fills when
 * that can be done exactly: the broker's positions can show a fill a minute
 * late, while its push says "complete" at once, and a stop left behind should
 * be named when the target fills, not a minute after. The correction is the
 * server's own (`sudarshan/books/fills.py`): for one product,
 *
 *     held = quantity + (filled buys - bought today) - (filled sells - sold today)
 *
 * It is made only when every row of the instrument says what it bought and
 * sold today and every order of it says how much has filled; otherwise the
 * rows are used as read, and the next positions read catches up.
 *
 * An instrument with fills today that the positions do not list at all is
 * read from its fills only while they are fresh (`rowOverdue.ts`, the
 * server's rule): past that the row is missing, what was carried from
 * yesterday is in no book, and the answer is "not checked", never "flat".
 */
import { figure, momentOf } from '@/sudarshan/books/cards/format'
import type { Order, Position } from '@/types/trading'
import { type Cover, type CoverFill, type CoverOrder, cover, heldForRule } from './cover'
import { type BookOrder, bookStatus, isFinalStatus } from './orderFold'
import { rowOverdue, type TodaysFill } from './rowOverdue'

export interface InstrumentCover {
  exchange: string
  symbol: string
  /**
   * Signed quantity held in each product, as worked out; null when the positions were not read,
   * or list no row of an instrument whose fills are too old to stand for one (`rowOverdue`).
   */
  held: Record<string, number> | null
  answer: Cover
  /** The instrument's working orders, by id, as the book has them. */
  working: Map<string, BookOrder>
  /** What is left to fill of each working order. */
  remaining: Map<string, number>
}

export const instrumentKey = (exchange: string, symbol: string): string =>
  `${exchange.toUpperCase()}:${symbol.toUpperCase()}`

const CASH = new Set(['NSE', 'BSE'])

type DayPosition = Position & { day_buy_quantity?: unknown; day_sell_quantity?: unknown }

const product = (value: unknown): string =>
  String(value ?? '')
    .trim()
    .toUpperCase()

/** A count that is a whole number of zero or more; null when the row does not say. */
function count(value: unknown): number | null {
  const number = figure(value)
  return number !== null && Number.isInteger(number) && number >= 0 ? number : null
}

/** How much of an order has filled, or null when the book does not say. */
export function filledOf(order: BookOrder): number | null {
  const said = count(order.filled_quantity)
  const status = bookStatus(order.order_status)
  if (status === 'complete') return count(order.quantity)
  if (said !== null) return said
  // Refused, not yet at the exchange, or a stop still waiting for its trigger: nothing has filled.
  if (status === 'rejected' || status === 'pending' || status === 'trigger pending') return 0
  return null
}

/** What is left of a working order to fill. */
function remainingOf(order: BookOrder): number | null {
  const total = count(order.quantity)
  if (total === null) return null
  const pending = count(order.pending_quantity)
  if (pending !== null && pending <= total) return pending
  const filled = count(order.filled_quantity)
  return filled !== null && filled <= total ? total - filled : total
}

/** The signed quantity held in each product of one instrument (see the file's text). */
export function heldOf(
  rows: readonly DayPosition[],
  orders: readonly BookOrder[]
): Record<string, number> {
  const asRead: Record<string, number> = {}
  for (const row of rows) {
    const key = product(row.product)
    asRead[key] = (asRead[key] ?? 0) + (Number(row.quantity) || 0)
  }
  const day = new Map<string, { buy: number; sell: number }>()
  for (const row of rows) {
    const key = product(row.product)
    const buy = count(row.day_buy_quantity)
    const sell = count(row.day_sell_quantity)
    if (buy === null || sell === null || day.has(key)) return asRead
    day.set(key, { buy, sell })
  }
  const filled = new Map<string, { buy: number; sell: number }>()
  for (const order of orders) {
    const units = filledOf(order)
    const side = product(order.action)
    if (units === null || (side !== 'BUY' && side !== 'SELL')) return asRead
    const key = product(order.product)
    const sum = filled.get(key) ?? { buy: 0, sell: 0 }
    if (side === 'BUY') sum.buy += units
    else sum.sell += units
    filled.set(key, sum)
  }
  const corrected: Record<string, number> = {}
  for (const key of new Set([...day.keys(), ...filled.keys()])) {
    const row = day.get(key) ?? { buy: 0, sell: 0 }
    const book = filled.get(key) ?? { buy: 0, sell: 0 }
    // A row showing more than the order book lists: a conversion, or books out of step.
    if (book.buy < row.buy || book.sell < row.sell) return asRead
    corrected[key] = (asRead[key] ?? 0) + (book.buy - row.buy) - (book.sell - row.sell)
  }
  return corrected
}

/**
 * Every instrument's cover, from the two books. `positions` or `orders` null
 * (not read yet, or another mode's): nothing can be checked, and the map is
 * empty or its answers say so.
 *
 * `filledAt` gives the moment the app heard an order fill, when it did: the
 * book's own time for an order is when it was placed, which for a target that
 * rested an hour is long before its fill.
 */
export function coverOfBooks(
  positions: readonly Position[] | null,
  orders: readonly Order[] | null,
  filledAt: (orderid: string) => number | null = () => null,
  now: number | null = Date.now()
): Map<string, InstrumentCover> {
  const out = new Map<string, InstrumentCover>()
  if (orders === null) return out
  const rowsOf = new Map<string, DayPosition[]>()
  const ordersOf = new Map<string, BookOrder[]>()
  const names = new Map<string, { exchange: string; symbol: string }>()
  for (const row of positions ?? []) {
    const key = instrumentKey(row.exchange, row.symbol)
    names.set(key, { exchange: row.exchange, symbol: row.symbol })
    rowsOf.set(key, [...(rowsOf.get(key) ?? []), row])
  }
  for (const order of orders) {
    const key = instrumentKey(order.exchange, order.symbol)
    if (!names.has(key)) names.set(key, { exchange: order.exchange, symbol: order.symbol })
    ordersOf.set(key, [...(ordersOf.get(key) ?? []), order as BookOrder])
  }
  for (const [key, name] of names) {
    const rows = rowsOf.get(key) ?? []
    const book = ordersOf.get(key) ?? []
    let held = positions === null ? null : heldOf(rows, book)
    const cash = CASH.has(name.exchange.toUpperCase())
    const working = new Map<string, BookOrder>()
    const remaining = new Map<string, number>()
    const inputs: CoverOrder[] = []
    let lastFill: CoverFill | null = null
    const todays: TodaysFill[] = []
    for (const order of book) {
      const at = momentOf(order.timestamp)
      const filled = filledOf(order)
      if (filled !== null && filled > 0) {
        const heard = filledAt(String(order.orderid))
        const when = Math.max(heard ?? 0, at)
        todays.push({ filled, at: when > 0 ? when : null })
        if (when > 0 && (lastFill === null || when >= lastFill.at)) {
          lastFill = { side: order.action, at: when, quantity: filled }
        }
      }
      if (isFinalStatus(order.order_status)) continue
      working.set(String(order.orderid), order)
      const left = remainingOf(order)
      if (left !== null) remaining.set(String(order.orderid), left)
      const delivery = product(order.product) === 'CNC'
      inputs.push({
        id: String(order.orderid),
        side: order.action,
        remaining: left ?? Number.NaN,
        pricetype: order.pricetype,
        product: order.product,
        placed_at: at > 0 ? at : null,
        trigger: Number(order.trigger_price) || 0,
        price: Number(order.price) || 0,
        // A delivery sale with no delivery position bought today behind it sells from holdings.
        holdings: cash && delivery && product(order.action) === 'SELL' && !((held?.CNC ?? 0) > 0),
      })
    }
    if (rows.length === 0 && working.size === 0) continue
    // No row of it at all, long after a fill: today's orders alone cannot say what is held.
    if (held !== null && rowOverdue(name.exchange, rows.length > 0, todays, now)) held = null
    // A cash delivery quantity below zero is a sale from holdings, not a short (server review M2).
    const answer = cover(heldForRule(name.exchange, held), inputs, lastFill)
    out.set(key, { ...name, held, answer, working, remaining })
  }
  return out
}

/**
 * How much of one positions row its working stops or targets cover. An
 * instrument held in one product is covered by every closing order of it,
 * whatever product the order names (a conversion leaves the order behind);
 * held in two products at once, each row counts only its own product's orders.
 */
export function rowCovered(
  entry: InstrumentCover,
  rowProduct: string,
  kind: 'stop' | 'target'
): number {
  const ids = kind === 'stop' ? entry.answer.stops : entry.answer.targets
  const products = Object.values(entry.held ?? {}).filter((quantity) => quantity !== 0).length
  if (products <= 1)
    return kind === 'stop' ? entry.answer.covered_stop : entry.answer.covered_target
  let sum = 0
  for (const id of ids) {
    if (product(entry.working.get(id)?.product) === product(rowProduct)) {
      sum += entry.remaining.get(id) ?? 0
    }
  }
  return sum
}
