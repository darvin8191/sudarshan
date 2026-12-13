/**
 * The positions book as the payoff reads it (M11.7, N11.2): read when the view opens and again by
 * `useBookSync`'s rules (after an order event, on a reconnect, on return, every 45 s while a
 * market is open), never on a timer of its own. The other mode's book is another book: nothing of
 * this one's is shown while it is read.
 *
 * The Chain tab reads the same book to mark the legs held (N15.4), without the 45 s re-read
 * (`resync: false`): when the chain opens, after an order event, on a reconnect and on return.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { tradingApi } from '@/api/trading'
import { onModeChange } from '@/stores/themeStore'
import { useBookSync, useLatestRead } from '@/sudarshan/books/useBookSync'
import { keyOf } from '@/sudarshan/dashboard/live'
import { type Product, productsFor } from '@/sudarshan/ticket/productPref'
import type { Position } from '@/types/trading'

/** One product's open quantity of a contract, signed: + held long, − held short (N15.4). */
export interface HeldMark {
  quantity: number
  product: string
}

/**
 * The open positions of a book by contract (EXCHANGE:SYMBOL, the chain's own key): each
 * product's signed quantity, the products in name order. A row at 0 is closed and not marked,
 * and a quantity that is not a whole number is left out, never guessed. Working orders are not
 * positions and are not here (owner decision O4).
 */
export function heldMarks(rows: readonly Position[] | null): ReadonlyMap<string, HeldMark[]> {
  const marks = new Map<string, HeldMark[]>()
  for (const row of rows ?? []) {
    const quantity = Number(row.quantity)
    if (!Number.isInteger(quantity) || quantity === 0) continue
    const key = keyOf(row.symbol, row.exchange)
    const list = marks.get(key) ?? []
    const product = String(row.product ?? '').toUpperCase()
    const same = list.find((each) => each.product === product)
    if (same) same.quantity += quantity
    else list.push({ quantity, product })
    marks.set(key, list)
  }
  for (const [key, list] of marks) {
    const open = list.filter((each) => each.quantity !== 0)
    if (open.length === 0) marks.delete(key)
    else
      marks.set(
        key,
        open.sort((a, b) => a.product.localeCompare(b.product))
      )
  }
  return marks
}

/**
 * The product a held leg's ticket opens with (v0.24.0 phone review H1): an order on something
 * already held uses its product, so a leg held in one product opens in it. Null for a leg not
 * held, one held in two products, or a product the exchange's ticket does not take: the ticket's
 * own rule (`ticketProduct`) then stands.
 */
export function heldProduct(
  marks: readonly HeldMark[] | undefined,
  exchange: string
): Product | null {
  if (!marks || marks.length !== 1) return null
  const product = marks[0].product as Product
  return productsFor(exchange).includes(product) ? product : null
}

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
  /** The books' 45 s re-read while a market is open; false for none (the Chain tab's marks). */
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
