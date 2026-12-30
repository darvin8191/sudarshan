/**
 * What the Upstox tab reads and when (M7.1, cross-design P18).
 *
 * The service reads Upstox; the page asks the service for the parts of the shown view: on open,
 * after an `order_update` that can change them (the way books/useBookSync.ts does it, one read per
 * burst, once more when the broker has caught up), when Upstox's stream says that the book changed
 * (D27: a delivery that arrived, a pledge, a conversion in Upstox's app), on a reconnect, on coming back after 15 seconds,
 * and as a slow re-sync of account state while the market is open and the page is shown. Never on
 * an `analyzer_update`: the sandbox's orders are not in the real Upstox account. Prices, values
 * and P&L between reads come only from ticks.
 */
import { useQuery } from '@tanstack/react-query'
import { useCallback, useRef } from 'react'
import { holdingsMayChange, type StreamBook, useBookSync } from '@/sudarshan/books/useBookSync'
import { PortfolioError, portfolioCall, problemOf } from '../api'
import { PORTFOLIO_KEY } from '../tab/ActivityTab'
import type { UpstoxBook, UpstoxFund, UpstoxPart, UpstoxPartName } from '../types'
import type { UpstoxView } from '../usePortfolioOverlay'

/** Holdings change slowly: a re-sync every 5 minutes. Positions and funds every 45 seconds. */
export const HOLDINGS_RESYNC_MS = 300_000
export const ACCOUNT_RESYNC_MS = 45_000
/** A fund's NAV changes once a day, and its units with no order of ours (D27). */
export const FUNDS_RESYNC_MS = 1_800_000
/** A part read this recently is answered from memory; an event asks for a read this fresh. */
export const EVENT_MAX_AGE_S = 2

/** The views that read the account book; History, Trades and P&L read their own records, and
 *  Allocation and Performance (M7.15) read the holdings as the Holdings view does. */
export type BookView = Exclude<
  UpstoxView,
  'history' | 'trades' | 'pnl' | 'allocation' | 'performance'
>

export const PARTS_OF: Record<BookView, UpstoxPartName[]> = {
  holdings: ['holdings'],
  positions: ['positions', 'mtf'],
  funds: ['funds'],
}

/** The books of Upstox's stream each view stands on (D27); the money moves with the positions. */
const BOOKS_OF: Record<BookView, readonly StreamBook[]> = {
  holdings: ['holdings'],
  positions: ['positions'],
  funds: ['positions'],
}

export function useUpstoxBook(view: BookView, marketOpen: () => boolean | null) {
  const maxAge = useRef<number | undefined>(undefined)
  const parts = PARTS_OF[view]
  const query = useQuery({
    queryKey: [...PORTFOLIO_KEY, 'upstox', view],
    queryFn: async (): Promise<UpstoxBook> => {
      const asked = maxAge.current
      maxAge.current = undefined
      const result = await portfolioCall('upstox_book', { parts, max_age: asked })
      if (!result.enabled) {
        throw new PortfolioError({ code: 'unavailable', message: result.message, entryId: null })
      }
      return result.data
    },
    retry: false,
    staleTime: 0,
    refetchOnWindowFocus: false,
  })
  const { refetch } = query
  const read = useCallback(() => {
    maxAge.current = EVENT_MAX_AGE_S
    return refetch()
  }, [refetch])
  useBookSync(read, {
    events: ['order_update'],
    books: BOOKS_OF[view],
    resyncMs: view === 'holdings' ? HOLDINGS_RESYNC_MS : ACCOUNT_RESYNC_MS,
    marketOpen,
    // A holding changes only with an equity delivery order; positions and funds with any fill.
    accept: view === 'holdings' ? holdingsMayChange : undefined,
  })
  return query
}

/**
 * The mutual funds held at Upstox (D27), read beside the shares and apart from them: a slow answer
 * holds nothing up, and a refusal is a sentence in the funds' own section. Undefined until the first
 * answer; a read that failed on the way is a part with the sentence and no figures.
 */
export function useUpstoxFunds(
  enabled: boolean,
  marketOpen: () => boolean | null
): UpstoxPart<UpstoxFund[]> | undefined {
  const { data, error, refetch } = useQuery({
    queryKey: [...PORTFOLIO_KEY, 'upstox', 'mutual_funds'],
    queryFn: async () => {
      const result = await portfolioCall('upstox_book', { parts: ['mutual_funds'] })
      if (!result.enabled) {
        throw new PortfolioError({ code: 'unavailable', message: result.message, entryId: null })
      }
      return result.data.mutual_funds ?? null
    },
    retry: false,
    staleTime: 0,
    refetchOnWindowFocus: false,
    enabled,
  })
  useBookSync(refetch, { enabled, events: [], resyncMs: FUNDS_RESYNC_MS, marketOpen })
  if (data) return data
  if (!error) return undefined
  return { state: 'unavailable', read_at: null, note: problemOf(error).message, data: null }
}
