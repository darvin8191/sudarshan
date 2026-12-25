/**
 * The order book as the depth sheets draw it (M8.2, M4.15): five levels a side, or 30 where Upstox
 * sends them (NSE shares and NSE F&O, with Upstox Plus, for 50 symbols at a time).
 *
 * The proxy pads a side with empty levels to what Upstox is sending, 5 or 30, so a book's length
 * says which of the two it is, also for a contract with three orders in it.
 */
import { formatAmount } from '@/sudarshan/dashboard/format'

export type Levels = 5 | 30

export interface Level {
  price: number
  quantity: number
}

export interface Book {
  bids: readonly Level[]
  asks: readonly Level[]
}

/** Said over a grey book once the market has closed. */
export const CLOSED_BOOK = 'Market closed: the book as the session left it.'

/** Upstox sends 30 levels of NSE shares and NSE F&O; of every other market it sends five. */
export const hasDeepBook = (exchange: string): boolean => /^(NSE|NFO)$/i.test(exchange)

/** How many levels a side Upstox is sending of this book. */
export const sentLevels = (book: Book): Levels =>
  Math.max(book.bids.length, book.asks.length) > 5 ? 30 : 5

export interface Ladder {
  /** Best first; a side with no order at that place is null. */
  rows: { bid: Level | null; ask: Level | null }[]
  /** The quantity bid and offered in the rows shown. */
  bid: number
  ask: number
  /** The largest quantity on either side: a full bar. */
  most: number
}

const real = (level: Level | undefined): Level | null =>
  level && level.price > 0 && level.quantity > 0 ? level : null

const total = (levels: (Level | null)[]) =>
  levels.reduce((sum, level) => sum + (level?.quantity ?? 0), 0)

/** The rows to draw: the empty ones below the last order are left out, but never fewer than five. */
export function ladderOf(book: Book, levels: Levels): Ladder {
  const all = Array.from({ length: levels }, (_, i) => ({
    bid: real(book.bids[i]),
    ask: real(book.asks[i]),
  }))
  const last = all.reduce((found, row, i) => (row.bid || row.ask ? i + 1 : found), 0)
  const rows = all.slice(0, Math.max(last, 5))
  const bids = rows.map((row) => row.bid)
  const asks = rows.map((row) => row.ask)
  return {
    rows,
    bid: total(bids),
    ask: total(asks),
    most: Math.max(0, ...[...bids, ...asks].map((level) => level?.quantity ?? 0)),
  }
}

/** Which side is larger, in words, and in how many levels: this is not the whole order book. */
export function leanWords(bid: number, ask: number, levels: Levels): string {
  const here = `in these ${levels} levels`
  if (bid === 0 && ask === 0) return `Nothing is bid or offered ${here}.`
  if (ask === 0) return `Only bids ${here}: nothing is offered.`
  if (bid === 0) return `Only offers ${here}: nothing is bid.`
  const times = Math.max(bid, ask) / Math.min(bid, ask)
  if (times < 1.05) return `About as much is bid as offered ${here}.`
  const more = `${formatAmount(times, times < 10 ? 1 : 0).replace(/\.0$/, '')} times`
  return bid > ask
    ? `More is bid ${here}: ${more} what is offered.`
    : `More is offered ${here}: ${more} what is bid.`
}
