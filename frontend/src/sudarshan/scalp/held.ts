/**
 * The option positions the quick-order screen lists (D22), free of React: which rows, in which
 * order, the day's P&L on them, and the option buys still waiting to be filled. A row keeps its
 * place, and one that has closed stays for a few seconds more, so an Exit that has worked does not
 * slide the next row's Exit under the same finger.
 */
import { positionId } from '@/sudarshan/books/cards/PositionCards'
import { isFinalStatus } from '@/sudarshan/books/orderFold'
import type { Order, Position } from '@/types/trading'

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

/** A position that has closed stays on the list this long, then goes. */
export const LINGER_MS = 10_000

export interface Listed {
  id: string
  /** When it was first seen closed; null while it is open. */
  closedAt: number | null
}

/**
 * The rows to list, in order: those listed already, each in its place, a closed one for
 * `LINGER_MS` more; then the open ones that are new, the index on the screen first.
 */
export function listRows(
  before: readonly Listed[],
  rows: readonly Position[],
  underlying: string,
  now: number
): Listed[] {
  const byId = new Map(rows.map((row) => [positionId(row), row]))
  const kept = before.flatMap(({ id, closedAt }): Listed[] => {
    const row = byId.get(id)
    if (!row) return []
    if (isOpenRow(row)) return [{ id, closedAt: null }]
    const since = closedAt ?? now
    return now - since < LINGER_MS ? [{ id, closedAt: since }] : []
  })
  const known = new Set(kept.map((each) => each.id))
  const fresh = rows.filter((row) => isOpenRow(row) && !known.has(positionId(row)))
  const mine = (row: Position) => (optionOf(row) === underlying ? 0 : 1)
  fresh.sort((a, b) => mine(a) - mine(b))
  return [...kept, ...fresh.map((row) => ({ id: positionId(row), closedAt: null }))]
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

/**
 * The option buys still working in the order book: a limit the price ran away from, or the rest of
 * one filled in part. An Exit does not cancel them, and each can still fill after it.
 */
export function waitingBuys(orders: readonly Order[]): Order[] {
  return orders.filter(
    (order) =>
      order.action === 'BUY' && optionOf(order) !== null && !isFinalStatus(order.order_status)
  )
}
