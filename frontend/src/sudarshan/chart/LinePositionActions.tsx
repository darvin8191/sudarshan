/**
 * Stop, Target and Exit part on a position's line on the phone chart (M5.20, M4.7; N9.4): the
 * same three the position's sheet on Positions has, from the same file
 * (`books/cards/PositionActions.tsx`), over the books the chart already holds. Entry points
 * only: each opens the app's own order ticket, which sends what its boxes hold after its Place.
 * Modify stop (or target) for the one order covering the position opens that order's modify
 * sheet over this one, as on Positions (N14.2): the Orders page's own call, `modifyOrderSend`,
 * with the chart's order book read after it. Several covering orders link to Orders.
 *
 * Kept in a component of its own so that a tick redraws these three and not the whole sheet.
 */
import { useMemo, useSyncExternalStore } from 'react'
import { coverFromBooks, PositionActions } from '@/sudarshan/books/cards/PositionActions'
import { ServerWatch } from '@/sudarshan/bracket/ServerWatch' // SUDARSHAN M5.20
import type { Position } from '@/types/trading'
import type { PriceStore } from './prices'
import type { ChartBooks } from './useChartLines'

export function LinePositionActions({
  position,
  books,
  apiKey,
  sandbox,
  prices,
  exitHeld,
}: {
  position: Position
  books: ChartBooks
  apiKey: string | null
  sandbox: boolean
  prices: PriceStore
  /** An exit for the position is on its way: nothing more is offered for it meanwhile. */
  exitHeld: boolean
}) {
  const { tick } = useSyncExternalStore(prices.subscribe, prices.get)
  const { positions, orders, bookAt, failed, refresh } = books
  const cover = useMemo(
    () => coverFromBooks({ positions, orders, at: bookAt, failed, refresh }),
    [positions, orders, bookAt, failed, refresh]
  )
  const last = tick?.ltp
  const ltp = typeof last === 'number' && last > 0 ? last : null
  return (
    <>
      <PositionActions
        position={position}
        ltp={ltp}
        apiKey={apiKey}
        sandbox={sandbox}
        cover={cover}
        exitHeld={exitHeld}
        modifyHere
      />
      {/* SUDARSHAN M5.20: the stop, target and trail the server keeps; nothing while off. */}
      <ServerWatch {...{ position, ltp, apiKey, sandbox, cover }} />
    </>
  )
}
