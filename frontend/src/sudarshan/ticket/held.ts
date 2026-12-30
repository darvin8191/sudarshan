/**
 * What is held of a contract, for every sheet that opens the order ticket on one (v0.24.0 phone
 * review H1, v0.25.0): an order on something already held uses its product. One rule, kept here:
 * the option chain's strike sheet, a watchlist row's sheet, the strip's sheet under an index
 * chart, a screener row's sheet and the chart's own Buy and Sell all read it. Nothing here sends
 * anything: it decides which product a ticket starts on and what the sheet says of it.
 */
import { createContext, useContext } from 'react'
import { soldFromHoldings } from '@/sudarshan/books/cover'
import type { PositionTicket } from '@/sudarshan/books/positionOrders'
import { CONFIRM_MS } from '@/sudarshan/books/useBookSync'
import { formatAmount } from '@/sudarshan/dashboard/format'
import { keyOf } from '@/sudarshan/dashboard/live'
import {
  PRODUCT_MEANING,
  type Product,
  productsFor,
  readProduct,
  segmentOf,
  ticketProduct,
} from '@/sudarshan/ticket/productPref'
import { describe, isDerivative } from '@/sudarshan/watchlist/rows'
import type { Position } from '@/types/trading'

/** One product's open quantity of a contract, signed: + held long, − held short (N15.4). */
export interface HeldMark {
  quantity: number
  product: string
}

/** A held quantity as the marks write it: "+65", "−130". */
export const heldFigure = (quantity: number) =>
  `${quantity > 0 ? '+' : '−'}${formatAmount(Math.abs(quantity), 0)}`

/** A positions row as the marks read it: the books' rows and the terminal dock's both fit. */
export type HeldRow = Pick<Position, 'symbol' | 'exchange'> & {
  product?: unknown
  quantity: unknown
}

/**
 * The open positions of a book by contract (EXCHANGE:SYMBOL, the chain's own key): each
 * product's signed quantity, the products in name order. A row at 0 is closed and not marked,
 * and a quantity that is not a whole number is left out, never guessed; shares sold out of the
 * holdings are not held (E61). Working orders are not
 * positions and are not here (owner decision O4).
 */
export function heldMarks(rows: readonly HeldRow[] | null): ReadonlyMap<string, HeldMark[]> {
  const marks = new Map<string, HeldMark[]>()
  for (const row of rows ?? []) {
    const quantity = Number(row.quantity)
    if (!Number.isInteger(quantity) || quantity === 0) continue
    if (soldFromHoldings({ exchange: row.exchange, product: row.product, quantity })) continue
    const key = keyOf(row.symbol, row.exchange)
    const list = marks.get(key) ?? []
    const product = String(row.product ?? '').toUpperCase()
    const same = list.find((each) => each.product === product)
    if (same) same.quantity += quantity
    else list.push({ quantity, product })
    marks.set(key, list)
  }
  for (const [key, list] of marks) {
    const open = list.filter((each) => each.quantity !== 0)
    if (open.length === 0) marks.delete(key)
    else
      marks.set(
        key,
        open.sort((a, b) => a.product.localeCompare(b.product))
      )
  }
  return marks
}

/**
 * The product a held contract's ticket opens with: an order on something already held uses its
 * product, so a contract held in one product opens in it. Null for one not held, one held in two
 * products, or a product the exchange's ticket does not take: the ticket's own rule
 * (`ticketProduct`) then stands.
 */
export function heldProduct(
  marks: readonly HeldMark[] | undefined,
  exchange: string
): Product | null {
  if (!marks || marks.length !== 1) return null
  const product = marks[0].product as Product
  return productsFor(exchange).includes(product) ? product : null
}

/**
 * How the positions stand for a sheet: read (`false`), still being read for the first time
 * (`'reading'`), or the last read failed (`true`), when what is held is not known.
 */
export type HeldUnread = boolean | 'reading'

/**
 * What a sheet says of its contracts held, and the product their Buy and Sell open the ticket
 * with. A contract held in one product opens in it ("You hold CE +65 (NRML): its ticket opens in
 * NRML."); one held in two says both and opens as every ticket does (`ticketProduct`), saying
 * so. A sheet with a product picker passes what was picked there: a pick that differs from the
 * held product stands, and the line says it opens a new position. When the positions could not
 * be read, or are not read yet, what is held is not known: it says to check the product.
 */
export function heldSheetWords(
  legs: ReadonlyArray<{
    /** "CE" or "PE" on a sheet of two legs; null where the sheet shows one contract. */
    side: string | null
    exchange: string
    marks?: readonly HeldMark[]
    /** The product picked on the sheet itself, when it has a picker and one was picked. */
    picked?: Product
  }>,
  unread: HeldUnread
): string | null {
  const said: string[] = []
  for (const { side, exchange, marks, picked } of legs) {
    if (!marks || marks.length === 0) continue
    const each = marks.map((mark) => `${heldFigure(mark.quantity)} (${mark.product})`)
    const hold = `You hold ${side ? `${side} ` : ''}${each.join(' and ')}`
    const product = heldProduct(marks, exchange)
    if (picked && picked !== product)
      said.push(
        product
          ? `${hold}: you picked ${picked}, so its ticket opens in ${picked} and would open a new ${picked} position, not change the ${product} one.`
          : `${hold}: its ticket opens in ${picked}, as picked, so check the product.`
      )
    else
      said.push(
        product
          ? `${hold}: its ticket opens in ${product}.`
          : `${hold}: its ticket opens in ${ticketProduct(exchange) ?? 'the usual product'} as usual, so check the product.`
      )
  }
  if (unread === 'reading')
    said.push('Your positions are still being read, so check the product in the ticket.')
  else if (unread)
    said.push('Your positions could not be read just now, so check the product in the ticket.')
  return said.length > 0 ? said.join(' ') : null
}

/**
 * What a ticket opened on one contract starts with, on a screen with no sheet before its ticket
 * (the chart's Buy and Sell, the wide option chain, the terminal's chart and chain panel): the
 * product that holds the contract when it is held in one product, else `fresh`, and the line that
 * says what is held. `fresh` is the ticket's own rule (`ticketProduct`) unless the screen keeps a
 * pick of its own (the terminal's product switch); a held contract opens in its product whatever
 * was picked. Decided as the ticket opens, never changed under it. Under no book: `fresh`, no line.
 *
 * `oneClick` is the product a terminal pane's switch shows, which One-Click sends (v0.25.0 phone
 * review M5, the owner's default, which he can reverse): One-Click and the switch are left as
 * they are, and where the ticket opens in another product the line says which, why, and that the
 * switch's is what One-Click sends.
 */
export function heldTicket(
  book: HeldBook | null,
  symbol: string,
  exchange: string,
  fresh: Product | undefined = ticketProduct(exchange),
  oneClick?: string
): { product: Product | undefined; note: string | undefined } {
  const marks = book?.marks.get(keyOf(symbol, exchange))
  const product = heldProduct(marks, exchange)
  // Held in two products, the ticket opens as a fresh one does: the line names a pick of the
  // screen's own as picked, not as usual.
  const picked = product === null && fresh !== ticketProduct(exchange) ? fresh : undefined
  const note = book
    ? heldSheetWords([{ side: null, exchange, marks, ...(picked ? { picked } : {}) }], book.unread)
    : null
  const opens = product ?? fresh
  const sends =
    oneClick && opens && opens !== oneClick
      ? oneClickWords(opens, oneClick, exchange, (marks?.length ?? 0) > 0)
      : null
  return { product: opens, note: [note, sends].filter(Boolean).join(' ') || undefined }
}

/**
 * The line for a terminal ticket that opens in another product than its pane's switch shows. A
 * held contract's line has already said why it opens in its product; any other says it here.
 */
function oneClickWords(opens: Product, oneClick: string, exchange: string, held: boolean): string {
  const sends = `The toolbar's ${oneClick} is what One-Click sends.`
  if (held) return sends
  const why =
    readProduct(exchange) === opens
      ? 'as last picked on this device'
      : segmentOf(exchange) === 'cash'
        ? 'as usual for a share'
        : 'as usual'
  return `Opens in ${opens} (${PRODUCT_MEANING[opens]}), ${why}. ${sends}`
}

/**
 * How long after a Place the positions are read again for what is held: the books' own wait for
 * the broker's book to show a fill (`CONFIRM_MS`). With the push connection down no order event
 * comes, so this read is what moves the mark.
 */
export const HELD_REREAD_MS = CONFIRM_MS

/** What the screen under a sheet knows of the positions; null where it reads none. */
export interface HeldBook {
  /** The open positions by contract (EXCHANGE:SYMBOL). */
  marks: ReadonlyMap<string, readonly HeldMark[]>
  unread: HeldUnread
}

/**
 * The positions of the screen a sheet is opened on. A sheet under no provider (a family render,
 * a screen that reads no positions) says nothing of holdings and opens its ticket as it always
 * did.
 */
export const HeldContext = createContext<HeldBook | null>(null)

/**
 * The underlying of an F&O contract when another contract of it is sold too (a spread's other leg):
 * the one may be what covers the other. Null when none is, and for a share.
 */
export function soldAmong(
  others: Iterable<{
    symbol: string
    exchange: string
    held?: Readonly<Record<string, number>> | null
  }>,
  exchange: string,
  symbol: string
): string | null {
  if (!isDerivative(exchange)) return null
  const mine = describe(symbol, exchange).underlying
  for (const other of others) {
    if (other.symbol === symbol || other.exchange !== exchange.toUpperCase()) continue
    if (describe(other.symbol, other.exchange).underlying !== mine) continue
    if (Object.values(other.held ?? {}).some((quantity) => quantity < 0)) return mine
  }
  return null
}

/** What a ticket's order may close: a position of its own contract, in its own product. */
export type Holding = Pick<PositionTicket, 'held' | 'product' | 'exchange'> & {
  /** `resting` is null where the screen reads the positions and not the orders. */
  beside?: { resting: number | null; sold: string | null } | null
}

/**
 * E52: the same for a ticket that was not opened from a position (the option chain's own Buy and
 * Sell, a watchlist row's, the phone chart's), from the positions the screen under it has read.
 * Undefined when the contract is not held in the order's product, or that is not known.
 */
export function holdingOf(
  book: HeldBook | null,
  order: { symbol: string; exchange: string; product: string }
): Holding | undefined {
  if (book === null || book.unread !== false) return undefined
  const product = order.product.toUpperCase()
  const mark = book.marks
    .get(keyOf(order.symbol, order.exchange))
    ?.find((each) => each.product === product)
  if (!mark) return undefined
  const others = Array.from(book.marks, ([key, marks]) => {
    const at = key.indexOf(':')
    return {
      exchange: key.slice(0, at),
      symbol: key.slice(at + 1),
      held: Object.fromEntries(marks.map((each) => [each.product, each.quantity])),
    }
  })
  return {
    held: mark.quantity,
    product,
    exchange: order.exchange,
    beside: { resting: null, sold: soldAmong(others, order.exchange, order.symbol) },
  }
}

/** What is held of one contract, as the sheet over it reads it; null under no provider. */
export function useHeldOf(
  symbol: string,
  exchange: string
): { marks: readonly HeldMark[] | undefined; unread: HeldUnread; product: Product | null } | null {
  const book = useContext(HeldContext)
  if (!book) return null
  const marks = book.marks.get(keyOf(symbol, exchange))
  return { marks, unread: book.unread, product: heldProduct(marks, exchange) }
}
