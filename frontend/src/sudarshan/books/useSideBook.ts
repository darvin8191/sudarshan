/**
 * The book a page does not hold itself (M5.20): the order book on Positions,
 * the positions on Orders, so each can say which closing orders stand behind
 * which position. Read once when the page opens and again by `useBookSync`'s
 * rules for events: after every order event, on a Socket.IO reconnect and on
 * coming back after 15 s. There is no timer: an order or a position changes
 * only with an order event, and the page's own book keeps its slow re-sync. A
 * book is not market data: this is the REST re-sync the fork's rules allow. A
 * pushed order update changes its row at once, before the re-read confirms it.
 *
 * `at` is null until a read has answered, and again after a switch between Live
 * and Analyze until the other mode's book is read: an unread book is "not
 * checked", never "nothing there".
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { tradingApi } from '@/api/trading'
import { onModeChange, useThemeStore } from '@/stores/themeStore'
import type { Order, Position } from '@/types/trading'
import {
  foldOrderUpdate,
  frameFitsMode,
  holdPushed,
  noteOrderBook,
  pushedStatuses,
  useOrderUpdates,
} from './orderFold'
import { useBookSync, useLatestRead } from './useBookSync'

export interface SideBook<Row> {
  rows: Row[]
  /** When the shown book was asked for; null until a read has answered. */
  at: number | null
  /** The last read failed: the rows are as of `at`. */
  failed: boolean
  /**
   * How many reads have been shown, for a caller that decides on its own (v0.26.0): once it has
   * called `refresh`, only that read or a newer one can raise it. Left out by a book held elsewhere.
   */
  reads?: number
  refresh: () => Promise<void>
}

interface Options {
  apiKey: string | null
  enabled?: boolean
}

function useSideBook<Row>(
  read: (apiKey: string, askedAt: number) => Promise<Row[] | null>,
  { apiKey, enabled = true }: Options
): SideBook<Row> & { setRows: (update: (rows: Row[]) => Row[]) => void } {
  const [rows, setRows] = useState<Row[]>([])
  const [at, setAt] = useState<number | null>(null)
  const [failed, setFailed] = useState(false)
  const [reads, setReads] = useState(0)
  const beginRead = useLatestRead()
  const on = enabled && apiKey !== null
  const reader = useRef(read)
  reader.current = read

  const refresh = useCallback(async () => {
    if (!on || apiKey === null) return
    const isLatest = beginRead()
    const askedAt = Date.now()
    let answer: Row[] | null = null
    try {
      answer = await reader.current(apiKey, askedAt)
    } catch {
      answer = null
    }
    if (!isLatest()) return
    if (answer !== null) {
      setRows(answer)
      setAt(askedAt)
      setReads((count) => count + 1)
    }
    setFailed(answer === null)
  }, [on, apiKey, beginRead])

  useEffect(() => {
    void refresh()
  }, [refresh])
  useBookSync(refresh, { enabled: on, resyncMs: null })
  // The other mode's book is another book: nothing of this one's is shown meanwhile.
  const refreshNow = useRef(refresh)
  refreshNow.current = refresh
  useEffect(
    () =>
      onModeChange(() => {
        beginRead()
        setRows([])
        setAt(null)
        setFailed(false)
        void refreshNow.current()
      }),
    [beginRead]
  )
  return { rows, at, failed, reads, refresh, setRows }
}

/** One read of the order book, as every side book takes it; null when it did not answer. */
async function readOrders(apiKey: string, askedAt: number): Promise<Order[] | null> {
  const response = await tradingApi.getOrders(apiKey)
  if (response.status !== 'success' || !response.data) return null
  const orders = response.data.orders ?? []
  noteOrderBook(orders, askedAt)
  return holdPushed(orders, pushedStatuses(), Date.now())
}

async function readPositions(apiKey: string): Promise<Position[] | null> {
  const response = await tradingApi.getPositions(apiKey)
  if (response.status !== 'success' || !response.data) return null
  return response.data
}

/** The order book, for a page that does not hold it. */
export function useOrdersBook(options: Options): SideBook<Order> {
  const appMode = useThemeStore((state) => state.appMode)
  const { setRows, ...book } = useSideBook(readOrders, options)
  useOrderUpdates(
    (frame) => {
      if (frameFitsMode(frame, appMode)) setRows((current) => foldOrderUpdate(current, frame))
    },
    (options.enabled ?? true) && options.apiKey !== null
  )
  return book
}

/** The positions, for a page that does not hold them. */
export function usePositionsBook(options: Options): SideBook<Position> {
  const { setRows: _set, ...book } = useSideBook(readPositions, options)
  return book
}
