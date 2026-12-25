/**
 * The price an order is sorted and exported by in the wide Order Book (v0.26.0): the one its Price
 * column shows. A market order, or a stop-loss market order, has no price of its own; the sandbox
 * keeps the last price it used for the margin in the order's `price`, and Upstox sends 0. The
 * column says "Market" with the average once something filled (v0.25.0), while sorting put it at
 * that kept price and the export wrote it as if it were the fill.
 */
export interface PricedOrder {
  pricetype?: unknown
  price?: unknown
  average_price?: unknown
}

/** The limit price, or a market order's average once something filled; null when it has neither. */
export function shownPrice(order: PricedOrder): number | null {
  const type = String(order.pricetype ?? '').toUpperCase()
  const value = Number(type === 'MARKET' || type === 'SL-M' ? order.average_price : order.price)
  return Number.isFinite(value) && value > 0 ? value : null
}

/** Orders by the price shown; one with no price yet goes last whichever way the column is sorted. */
export function byShownPrice(a: PricedOrder, b: PricedOrder, direction: 'asc' | 'desc'): number {
  const [first, second] = [shownPrice(a), shownPrice(b)]
  if (first === null || second === null) {
    return first === second ? 0 : first === null ? 1 : -1
  }
  return direction === 'asc' ? first - second : second - first
}
