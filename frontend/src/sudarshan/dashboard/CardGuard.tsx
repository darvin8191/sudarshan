/**
 * One card of the Dashboard behind a guard of its own (M1.11, v0.29.0): a card that cannot be drawn
 * says so in its place, by its name, and the page and every other card stay. Until now one broken
 * card took the whole home page down, the P&L with it.
 *
 * Try again lets go of what the card had read first. What a broken card asked for is inactive by
 * then (the guard has taken the card off the page), and what the other cards use is not touched.
 */
import { useQueryClient } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { PartBoundary, readAfresh } from '../journal/PartBoundary'

/** As the app's own guard says it: the sheet of a position, with its Exit, opens from the P&L. */
export const SENT_FIRST = 'If you had just sent an order, look at Orders before you send it again.'

export function CardGuard({
  name,
  note,
  onRetry,
  children,
}: {
  /** The card as the page calls it, at the start of a sentence: "Holdings could not be shown." */
  name: string
  note?: string
  /** For a card whose figures the page itself reads: the card is drawn again when they came. */
  onRetry?: () => unknown
  children: ReactNode
}) {
  const client = useQueryClient()
  return (
    <PartBoundary
      name={name}
      note={note}
      onRetry={() => {
        readAfresh(client)
        return onRetry?.()
      }}
    >
      {children}
    </PartBoundary>
  )
}
