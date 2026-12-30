/**
 * An index and all its shares, tick by tick (D24): one subscription for the lot (LTP mode, at most
 * 65 instruments), only while the page that uses this is open, drawn once a frame.
 *
 * The first figures, and all of them while the market is shut, come from one quote read; the
 * change of each is measured from the close before the session of its price, by the rule every row
 * and tile of the app uses (`live/sessionBase.ts`), so a share here and on the watchlist never show
 * two changes. Where this phone did not see that session, the daily candles settle it
 * (`useBaseReads`), the index and the heaviest shares first. A share whose price is of another
 * session than the index's counts as not known: its change is not a part of this move.
 */
import { useMemo } from 'react'
import { useMarketData } from '@/hooks/useMarketData'
import { useNow } from '@/sudarshan/dashboard/hooks'
import { useIndexSnapshot } from '@/sudarshan/dashboard/IndexStrip'
import {
  type FeedLine,
  feedLine,
  indexView,
  istDay,
  keyOf,
  latest,
  type MarketOpen,
  priceOf,
} from '@/sudarshan/dashboard/live'
import { type DayFacts, openedToday, preOpenUntil } from '@/sudarshan/dashboard/marketPhase'
import { baseShown } from '@/sudarshan/live/sessionBase'
import { useBaseReads } from '@/sudarshan/live/useBaseReads'
import type { IndexShares } from './api'
import type { IndexMove, ShareChange } from './moves'

export const MAX_FOLLOWED = 65
/**
 * How an evening's first visit reads the closes its changes are measured from: one candle read a
 * share, once a session, a little slower than OpenAlgo releases them (one each 0.35 s for every
 * screen and strategy together, `services/history_service.py`). Asked faster they only stand in
 * that queue, ahead of a chart opened meanwhile. The index and its ten heaviest shares come first,
 * in about 4 seconds, and all 51 in about 20; a read that was refused is made again.
 */
export const CLOSES = { perSecond: 2.5, tries: 3 }

export interface IndexNow {
  level: number | null
  /** Null while either the level or the close it is measured from is not known. */
  move: IndexMove | null
  shares: ShareChange[]
  line: FeedLine
  now: number
  /** The session the figures are of (YYYY-MM-DD), null where its day is not known. */
  session: string | null
  stale: boolean
  /**
   * `reading`: more may come by itself; `failed`: the move is not known and nothing more comes.
   * `early` (E43): the pre-open, when the index moves before any of its shares has traded.
   */
  status: 'reading' | 'ready' | 'failed' | 'early'
}

const NONE: Array<{ symbol: string; exchange: string }> = []

/**
 * Whether two prices are of one session. Out of hours one may name its day and the other only say
 * "the one before today" (`before:`, no trade of its own seen yet): that is the same last session,
 * unless the named one is today's, as in the pre-open.
 */
export function sameSession(a: string | null, b: string | null, today: string): boolean {
  if (a === null || b === null || a === b) return a !== null && a === b
  const named = [a, b].filter((session) => !session.startsWith('before:'))
  return named.length === 1 && named[0] < today
}

export function useIndexMoves(
  apiKey: string | null,
  index: IndexShares | null,
  marketOpen: MarketOpen,
  dayFacts: DayFacts | null
): IndexNow {
  // The index, then the shares with a weight, heaviest first, then the rest.
  const symbols = useMemo(() => {
    if (index === null) return NONE
    const order = new Set([...index.weights.map((each) => each.symbol), ...index.shares])
    return [
      { symbol: index.name, exchange: 'NSE_INDEX' },
      ...[...order].map((symbol) => ({ symbol, exchange: 'NSE' })),
    ].slice(0, MAX_FOLLOWED)
  }, [index])
  const enabled = apiKey !== null && index !== null
  const {
    data: prices,
    connectionEpoch,
    isAuthenticated,
    isPaused,
  } = useMarketData({ symbols, mode: 'LTP', enabled, perFrame: true })
  const nseOpen = marketOpen('NSE')
  const snapshot = useIndexSnapshot(enabled ? apiKey : null, nseOpen, connectionEpoch, symbols)
  const now = useNow()
  const today = istDay(now)

  const rows = symbols.map(({ symbol, exchange }) => {
    const key = keyOf(symbol, exchange)
    const line = prices.get(key)
    const quote = snapshot.quotes.get(key)
    const base = baseShown({
      symbol,
      exchange,
      line,
      snapshot: quote && snapshot.at !== null ? { quote, at: snapshot.at } : undefined,
      open: marketOpen(exchange),
      now,
      openedToday: openedToday(dayFacts, 'NSE', now),
    })
    const tick = priceOf(line)
    const view = indexView(quote, snapshot.at, line)
    return {
      symbol,
      exchange,
      base,
      level: view.ltp,
      at: view.at,
      tickAt: tick?.live ? tick.at : null,
    }
  })
  const closing = useBaseReads(
    enabled ? apiKey : null,
    rows.flatMap(({ symbol, exchange, base, level }) =>
      base.ask && base.session !== null && level !== null
        ? [{ symbol, exchange, session: base.session, missing: base.close === null }]
        : []
    ),
    `${today}:${index?.name ?? ''}`,
    CLOSES
  )

  const [own, ...others] = rows
  const session = own?.base.session ?? null
  const shares = others.map(({ symbol, base, level }): ShareChange => {
    const { close } = base
    const known = level !== null && close !== null && sameSession(base.session, session, today)
    return { symbol, percent: known ? ((level - close) / close) * 100 : null }
  })
  const opens = preOpenUntil(dayFacts, now)
  const line = feedLine({
    now,
    marketOpen: nseOpen,
    lastTickAt: latest(...rows.map((row) => row.tickAt)),
    lastUpdateAt: latest(...rows.map((row) => row.at)),
    connected: isAuthenticated && !isPaused,
    preOpenUntil: opens,
  })
  const level = own?.level ?? null
  const close = own?.base.close ?? null
  const move = level !== null && close !== null ? { level, base: close } : null
  const known = shares.filter((share) => share.percent !== null).length
  const whole = move !== null && known === shares.length
  const read = others.some((row) => row.level !== null && row.base.close !== null)
  return {
    level,
    move,
    shares,
    line,
    now,
    session: session !== null && !session.startsWith('before:') ? session : null,
    stale: 'stale' in line && line.stale === true,
    status:
      !whole && (closing || snapshot.status === 'loading')
        ? 'reading'
        : move !== null && known > 0
          ? 'ready'
          : opens !== null && read
            ? 'early'
            : 'failed',
  }
}
