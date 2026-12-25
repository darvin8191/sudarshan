/**
 * When a contract's positions row is missing, not late (v0.27.0): the same
 * rule as the server's (`sudarshan/books/fills.py`, `row_overdue`), on the same
 * vectors (`sudarshan/books/tests/vectors/row_overdue.json`).
 *
 * The order book holds today's orders only. A position bought a moment ago
 * can be in it before the broker's positions list the contract, so its fills
 * say what is held. But with no row long after a fill, the row is missing:
 * what was carried from yesterday is then in no book, and 65 carried and 65
 * sold today would read as "short 65". Past the time the broker may take to
 * list a trade, nothing is worked out from the fills alone.
 */

/** How long the broker's positions may take to show a fill (the server's `SHOWS_WITHIN_S`). */
export const SHOWS_WITHIN_MS = 150_000

/** Nothing is carried overnight as a position here: an intraday one is closed, a delivery one is a holding. */
const CASH = new Set(['NSE', 'BSE'])

export interface TodaysFill {
  /** Quantity filled; null when the book does not say. */
  filled: number | null
  /** When it filled, in epoch milliseconds; null when that is not known. */
  at: number | null
}

/**
 * Whether what is held of a contract cannot be told from today's orders.
 * `listed`: the positions list it in some product. `now` null: no clock.
 */
export function rowOverdue(
  exchange: string,
  listed: boolean,
  fills: readonly TodaysFill[],
  now: number | null
): boolean {
  if (listed || CASH.has(exchange.trim().toUpperCase())) return false
  return fills.some(
    (fill) =>
      fill.filled !== null &&
      fill.filled > 0 &&
      (now === null || fill.at === null || now - fill.at > SHOWS_WITHIN_MS)
  )
}
