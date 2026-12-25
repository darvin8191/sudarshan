/**
 * The books behind the quick-order screen (D22): the positions and the order book of the mode on
 * the screen, read as every page reads them (when it opens, after an order event, on a reconnect
 * and on return, and the positions every 45 s while a market is open), and told to whatever waits
 * on them: the exits held (`books/sent.ts`), the halves, and the last buy (`buys.ts`).
 *
 * A book is told to the mode it was read in: Live and the sandbox switch in one moment, and the
 * rows still on the screen then are the other mode's.
 */
import { useCallback, useEffect, useMemo, useRef } from 'react'
import { type PositionCover, usePositionCover } from '@/sudarshan/books/cards/PositionActions'
import { positionId } from '@/sudarshan/books/cards/PositionCards'
import { useSandbox } from '@/sudarshan/books/cards/parts'
import { useExitOrderReads } from '@/sudarshan/books/exitOrders'
import { noteExitBook } from '@/sudarshan/books/sent'
import { type SideBook, usePositionsBook } from '@/sudarshan/books/useSideBook'
import { RESYNC_MS } from '@/sudarshan/dashboard/live'
import type { Position } from '@/types/trading'
import { noteBuyBook } from './buys'
import { bookForHolds } from './halves'

export interface QuickBooks {
  positions: SideBook<Position>
  cover: PositionCover
  /** The orders the book lists, once it has been read; null before. */
  orderIds: string[] | null
  refresh: () => void
}

/** The mode a book was read in: it changes only with the next read, never with the switch alone. */
function useBookMode(at: number | null, sandbox: boolean): () => boolean {
  const read = useRef({ at, sandbox })
  return useCallback(() => {
    if (read.current.at !== at) read.current = { at, sandbox }
    return read.current.sandbox
  }, [at, sandbox])
}

export function useQuickBooks({
  apiKey,
  marketOpen,
}: {
  apiKey: string | null
  marketOpen: () => boolean | null
}): QuickBooks {
  const sandbox = useSandbox()
  const positions = usePositionsBook({ apiKey })
  const cover = usePositionCover({ positions: positions.rows, bookAt: positions.at, apiKey })
  const { orders } = cover
  useExitOrderReads(sandbox, apiKey)

  const positionsIn = useBookMode(positions.at, sandbox)
  useEffect(() => {
    const inSandbox = positionsIn()
    if (positions.at === null) return
    const rows = positions.rows.map((row) => ({
      id: positionId(row),
      quantity: Number(row.quantity) || 0,
    }))
    noteExitBook(inSandbox, bookForHolds(inSandbox, rows, positions.at), positions.at)
  }, [positions.rows, positions.at, positionsIn])

  const ordersIn = useBookMode(orders.at, sandbox)
  useEffect(() => {
    const inSandbox = ordersIn()
    if (orders.at !== null) noteBuyBook(inSandbox, orders.rows, orders.at)
  }, [orders.rows, orders.at, ordersIn])

  const reads = useRef({ positions: positions.refresh, orders: orders.refresh, marketOpen })
  reads.current = { positions: positions.refresh, orders: orders.refresh, marketOpen }
  const refresh = useCallback(() => {
    void reads.current.positions()
    void reads.current.orders()
  }, [])
  useEffect(() => {
    if (apiKey === null) return
    const timer = setInterval(() => {
      if (document.visibilityState === 'hidden' || reads.current.marketOpen() === false) return
      void reads.current.positions()
    }, RESYNC_MS)
    return () => clearInterval(timer)
  }, [apiKey])

  const orderIds = useMemo(
    () => (orders.at === null ? null : orders.rows.map((order) => String(order.orderid))),
    [orders.rows, orders.at]
  )
  return { positions, cover, orderIds, refresh }
}
