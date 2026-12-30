// SUDARSHAN N17.3 (M2.7): what protects a position on the family's read-only card, "Stop
// ₹88.00 for 65" or "No stop", from the member's own two books as the service masked them,
// through the owner's card's own rule (`books/coverBooks.ts` over `books/cover.ts`), never a
// copy of it. Pure: it reads nothing, sends nothing and opens nothing.
//
// Said only where the member may see orders and quantities (without them the rule cannot be
// asked); a trigger price the mask removed is never named, the line then says "Stop for 65". The
// owner is "you" on his own card; here he is not the reader, so nothing says "you hold".
import { units } from '@/sudarshan/books/cards/format'
import { price } from '@/sudarshan/books/cards/parts'
import { coverOfBooks, instrumentKey, rowCovered } from '@/sudarshan/books/coverBooks'
import { PRICE_SCALE, QTY_SCALE } from '@/sudarshan/portfolio/types'
import type { Order, Position } from '@/types/trading'
import type { MaskedPosition } from './books'
import type { MaskedOrder } from './ordersView'

export interface FamilyCover {
  text: string
  /** `none`: no stop; `over`: stops for more than is held. */
  state: 'none' | 'ok' | 'over'
}

const qty = (u: number | null | undefined) =>
  typeof u === 'number' && Number.isFinite(u) ? u / QTY_SCALE : undefined
const rupees = (u: number | null | undefined) =>
  typeof u === 'number' && Number.isFinite(u) ? u / PRICE_SCALE : undefined
const CASH = new Set(['NSE', 'BSE'])

/** Upstox's product letters as the rule reads them (CNC tells a sale from holdings). */
function productOf(product: string, exchange: string): string {
  const word = product.trim().toUpperCase()
  if (word === 'I') return 'MIS'
  if (word === 'D') return CASH.has(exchange.toUpperCase()) ? 'CNC' : 'NRML'
  return word
}

/** Only a stop has a trigger price: one that has triggered may be listed as the limit or market
 * order it became, and is the position's stop still, as the owner's own pages read it (E67). */
function kindOf(order: MaskedOrder): string {
  const kind = String(order.order_type ?? '').toUpperCase()
  if (!((order.trigger_price_u ?? 0) > 0)) return kind
  return kind === 'LIMIT' ? 'SL' : kind === 'MARKET' ? 'SL-M' : kind
}

/** One instrument's rows, joined on Upstox's instrument key, in the shapes the rule reads. */
function asBooks(
  row: MaskedPosition,
  positions: readonly MaskedPosition[],
  orders: readonly MaskedOrder[]
) {
  const exchange = row.exchange ?? ''
  const key = row.instrument_key ?? `${exchange}:${row.symbol}`
  const same = (other: {
    instrument_key?: string
    exchange: string | null
    symbol: string | null
  }) => (other.instrument_key ?? `${other.exchange}:${other.symbol}`) === key
  const rows = positions.filter(same).map((other) => ({
    symbol: key,
    exchange,
    product: productOf(other.product, exchange),
    quantity: qty(other.qty_u),
    day_buy_quantity: qty(other.day_buy_qty_u),
    day_sell_quantity: qty(other.day_sell_qty_u),
  }))
  const book = orders.filter(same).map((order) => ({
    orderid: order.order_id,
    symbol: key,
    exchange,
    action: order.transaction_type,
    quantity: qty(order.qty_u),
    filled_quantity: qty(order.filled_qty_u),
    pending_quantity: qty(order.pending_qty_u),
    pricetype: kindOf(order),
    product: productOf(order.product, exchange),
    trigger_price: rupees(order.trigger_price_u),
    price: rupees(order.price_u),
    order_status: order.status,
    timestamp: typeof order.placed_at === 'number' ? new Date(order.placed_at).toISOString() : '',
  }))
  return { key, rows: rows as unknown as Position[], book: book as unknown as Order[] }
}

/**
 * The card's line for one open position row, or null when it cannot be said: orders not given
 * (not shared, or not read), a quantity hidden, or books the rule cannot work out.
 */
export function familyCover(
  row: MaskedPosition,
  positions: readonly MaskedPosition[],
  orders: readonly MaskedOrder[] | null
): FamilyCover | null {
  const held = Math.abs(qty(row.qty_u) ?? 0)
  if (orders === null || held === 0 || !row.exchange) return null
  const { key, rows, book } = asBooks(row, positions, orders)
  const entry = coverOfBooks(rows, book).get(instrumentKey(row.exchange, key))
  if (!entry?.answer.checked) return null
  const ids = entry.answer.stops.filter((id) => entry.working.has(id))
  const covered = rowCovered(entry, productOf(row.product, row.exchange), 'stop')
  if (ids.length === 0 || covered === 0) return { text: 'No stop', state: 'none' }
  const trigger = rupees(orders.find((order) => order.order_id === ids[0])?.trigger_price_u)
  const lead =
    ids.length > 1
      ? `${ids.length} stops`
      : `Stop${trigger !== undefined ? ` ₹${price(trigger, row.exchange)}` : ''}`
  if (covered > held) {
    const more = `${units(covered - held)} more than is held`
    return { text: `${lead} for ${units(covered)}, ${more}`, state: 'over' }
  }
  if (covered === held) return { text: `${lead} for ${units(covered)}`, state: 'ok' }
  const verb = ids.length === 1 ? 'covers' : 'cover'
  return { text: `${lead} ${verb} ${units(covered)} of ${units(held)}`, state: 'ok' }
}
