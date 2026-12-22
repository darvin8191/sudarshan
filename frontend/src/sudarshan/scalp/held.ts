/**
 * The option positions the quick-order screen lists (D22), free of React: which rows, in which
 * order, and the day's P&L on them. A row keeps its place for the whole visit, closed or not, so
 * an Exit that has worked never slides the next row's Exit under the same finger.
 */
import { positionId } from '@/sudarshan/books/cards/PositionCards'
import type { Position } from '@/types/trading'

const OPTION = /^(.+?)\d{2}[A-Z]{3}\d{2}\d+(?:\.\d+)?(?:CE|PE)$/

/** The underlying of an option of the two index-option exchanges, or null for any other row. */
export function optionOf(position: Pick<Position, 'symbol' | 'exchange'>): string | null {
  if (position.exchange !== 'NFO' && position.exchange !== 'BFO') return null
  return OPTION.exec(position.symbol)?.[1] ?? null
}

export const isOpenRow = (position: Pick<Position, 'quantity'>): boolean =>
  (Number(position.quantity) || 0) !== 0

/** The rows of a book the screen prices: its options, those closed today included. */
export function optionRows(rows: readonly Position[]): Position[] {
  return rows.filter((row) => optionOf(row) !== null)
}

/**
 * The ids to list, in order: those listed already that the book still has, closed or not, then the
 * open ones that are new, the index on the screen first.
 */
export function listOrder(
  before: readonly string[],
  rows: readonly Position[],
  underlying: string
): string[] {
  const inBook = new Set(rows.map(positionId))
  const kept = before.filter((id) => inBook.has(id))
  const fresh = rows.filter((row) => isOpenRow(row) && !kept.includes(positionId(row)))
  const mine = (row: Position) => (optionOf(row) === underlying ? 0 : 1)
  return [...kept, ...fresh.sort((a, b) => mine(a) - mine(b)).map(positionId)]
}

/** The day's P&L of the options, open and closed; null until every one has a figure. */
export function dayTotal(rows: ReadonlyArray<{ pnl: number | null }>): number | null {
  let total = 0
  for (const { pnl } of rows) {
    if (pnl === null) return null
    total += pnl
  }
  return rows.length === 0 ? null : total
}
