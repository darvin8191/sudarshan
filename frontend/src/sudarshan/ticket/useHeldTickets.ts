/**
 * The positions a screen reads for its sheets' tickets (`held.ts`), and the read a moment after
 * a Place. A screen that already reads the positions (the chart's books) uses `useRereadAfterPlace`
 * with its own read; any other uses `useHeldTickets`, which reads them as the option chain does:
 * when the screen opens, after an order event, on a reconnect and on return, never on a timer.
 */
import { useCallback, useEffect, useMemo, useRef } from 'react'
import type { TicketFailure } from '@/components/trading/PlaceOrderDialog'
import { useHeldRows } from '@/sudarshan/options/useHeldRows'
import type { Position } from '@/types/trading'
import { HELD_REREAD_MS, type HeldBook, type HeldMark, heldMarks } from './held'

/** The two things a ticket tells the screen under it: spread them on `PlaceOrderDialog`. */
export interface PlacedHandlers {
  onSuccess: () => void
  onError: (message: string, outcome?: TicketFailure) => void
}

/**
 * A Place that went, or may have gone (not confirmed), is read back once the broker's book
 * should show it; a refusal reached no broker and reads nothing. One read however many Places
 * fall inside the wait.
 */
export function useRereadAfterPlace(refresh: () => Promise<void> | void): PlacedHandlers {
  const read = useRef(refresh)
  read.current = refresh
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  useEffect(
    () => () => {
      if (timer.current !== null) clearTimeout(timer.current)
    },
    []
  )
  return useMemo(() => {
    const placed = () => {
      if (timer.current !== null) clearTimeout(timer.current)
      timer.current = setTimeout(() => {
        timer.current = null
        void read.current()
      }, HELD_REREAD_MS)
    }
    return {
      onSuccess: placed,
      onError: (_message, outcome) => {
        if (outcome !== undefined && outcome !== 'refused') placed()
      },
    }
  }, [])
}

export interface HeldTickets {
  /** For `HeldContext.Provider`; null while nothing is read (no key, not enabled). */
  book: HeldBook | null
  marks: ReadonlyMap<string, HeldMark[]>
  rows: Position[] | null
  /** The last read failed. */
  failed: boolean
  refresh: () => Promise<void>
  ticket: PlacedHandlers
}

export function useHeldTickets({
  apiKey,
  enabled,
  marketOpen,
}: {
  apiKey: string | null
  enabled: boolean
  marketOpen?: () => boolean | null
}): HeldTickets {
  const unknown = useCallback(() => null, [])
  const read = useHeldRows({ apiKey, enabled, marketOpen: marketOpen ?? unknown, resync: false })
  const marks = useMemo(() => heldMarks(read.rows), [read.rows])
  const on = enabled && apiKey !== null
  const unread = read.failed ? true : read.rows === null ? 'reading' : false
  const book = useMemo<HeldBook | null>(() => (on ? { marks, unread } : null), [on, marks, unread])
  const ticket = useRereadAfterPlace(read.refresh)
  return { book, marks, rows: read.rows, failed: read.failed, refresh: read.refresh, ticket }
}
