/**
 * The positions book as the payoff reads it (M11.7, N11.2): read when the view opens and again by
 * `useBookSync`'s rules (after an order event, on a reconnect, on return, every 45 s while a
 * market is open), never on a timer of its own. The other mode's book is another book: nothing of
 * this one's is shown while it is read.
 *
 * The Chain tab reads the same book to mark the legs held (N15.4), by the same rules since v0.26.0
 * (through `ticket/useHeldTickets.ts`). A sheet that reads as it opens leaves the 45 s re-read out
 * (`resync: false`): it is not open long enough to need it.
 * While the read is off nothing is kept: each time it is switched on, the rows are null until
 * that opening's read answers.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { tradingApi } from '@/api/trading'
import { onModeChange } from '@/stores/themeStore'
import { useBookSync, useLatestRead } from '@/sudarshan/books/useBookSync'
import type { Position } from '@/types/trading'

// The marks and the product rule live with the ticket (`ticket/held.ts`): every sheet reads them.
export { type HeldMark, heldMarks, heldProduct } from '@/sudarshan/ticket/held'

export interface HeldRows {
  /** Null until a read has answered. */
  rows: Position[] | null
  /** The last read failed: the rows are the ones held before it, if any. */
  failed: boolean
  refresh: () => Promise<void>
}

export function useHeldRows({
  apiKey,
  enabled,
  marketOpen,
  resync = true,
}: {
  apiKey: string | null
  enabled: boolean
  marketOpen: () => boolean | null
  /** The books' 45 s re-read while a market is open; false for none (a sheet's own read). */
  resync?: boolean
}): HeldRows {
  const [rows, setRows] = useState<Position[] | null>(null)
  const [failed, setFailed] = useState(false)
  const beginRead = useLatestRead()
  const on = enabled && apiKey !== null

  const refresh = useCallback(async () => {
    if (!on || apiKey === null) return
    const isLatest = beginRead()
    try {
      const answer = await tradingApi.getPositions(apiKey)
      if (!isLatest()) return
      const ok = answer.status === 'success' && Array.isArray(answer.data)
      if (ok) setRows(answer.data ?? [])
      setFailed(!ok)
    } catch {
      if (isLatest()) setFailed(true)
    }
  }, [on, apiKey, beginRead])

  useEffect(() => {
    void refresh()
  }, [refresh])
  // v0.25.0 held review F1: switched off (a sheet closed, the Chain tab left), the rows are
  // forgotten and a read still on its way is dropped, so the next opening starts as the first
  // does: "still being read" until its own read lands, never the positions of an earlier opening.
  useEffect(() => {
    if (on) return
    beginRead()
    setRows(null)
    setFailed(false)
  }, [on, beginRead])
  useBookSync(refresh, { enabled: on, marketOpen, ...(resync ? {} : { resyncMs: null }) })
  const again = useRef(refresh)
  again.current = refresh
  useEffect(
    () =>
      onModeChange(() => {
        beginRead()
        setRows(null)
        setFailed(false)
        void again.current()
      }),
    [beginRead]
  )
  return { rows, failed, refresh }
}
