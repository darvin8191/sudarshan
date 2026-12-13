// SUDARSHAN P6 D4 (M3.1): the member's view of the owner's positions. Read only; the marked
// `readOnly` path of PositionCards carries it.
import { useMemo } from 'react'
import { PositionCards } from '@/sudarshan/books/cards/PositionCards'
import { type MaskedPosition, rowsOf } from '../books'
import type { MaskedOrder } from '../ordersView'
import { useFamilyBoard } from '../useBoard'
import { useFamilyBook, useFamilyScreen } from '../useBook'

export default function FamilyPositions() {
  useFamilyScreen('positions')
  const board = useFamilyBoard<MaskedPosition>('positions')
  // SUDARSHAN N17.3: each card's stop comes from the orders the member may see, read through
  // the same viewer route as their Orders page, and read again after every positions read.
  const shown = !board.loading && !board.hidden.includes('orders')
  const book = useFamilyBook('orders', { enabled: shown, after: 'positions' }).data
  const orders = useMemo<MaskedOrder[] | null>(() => {
    if (!shown || !book || (book.state !== 'ok' && book.state !== 'closed')) return null
    return rowsOf<MaskedOrder>(book)
  }, [shown, book])
  return <PositionCards {...board} orders={orders} />
}
