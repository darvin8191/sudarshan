import { useEffect, useRef } from 'react'
import { useLocation, useNavigationType } from 'react-router'

/**
 * SUDARSHAN (v0.26.0, F3 of the v0.25.0 review): an order ticket opens only from a tap.
 *
 * The chart, the option pages, the Watchlist and the Screener give an open ticket a history entry,
 * so the phone's Back closes it. What was decided at the tap (the product, the "You hold" line, a
 * price) stays with that entry or with the page behind it. A laptop's Forward, or a Back from a
 * later page, lands on it again with those old words, whatever was bought or closed since. Each
 * screen already closes one brought back with the page (a reload, the phone bringing the app back);
 * this closes one a history move lands on.
 *
 * `ticket` says whether the entry in front holds a ticket, `close` is the screen's own way out of it.
 * True means it was not opened by a tap: the screen draws none, not even for the moment it takes to
 * go back.
 */
export function useOldTicket(ticket: boolean, close: () => void): boolean {
  const { key } = useLocation()
  const old = useNavigationType() === 'POP' && ticket
  /** The entry already being left, so one arrival goes back once. */
  const leaving = useRef<string | null>(null)
  useEffect(() => {
    if (!old) {
      leaving.current = null
      return
    }
    if (leaving.current === key) return
    leaving.current = key
    close()
  }, [old, key, close])
  return old
}
