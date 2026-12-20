import { Clock } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { type QuotesData, tradingApi } from '@/api/trading'
import { Skeleton } from '@/components/ui/skeleton'
import { useMarketData } from '@/hooks/useMarketData'
import { cn } from '@/lib/utils'
import { type DailyBar, loadDailyBars } from '@/sudarshan/chart/api'
import { SymbolChartLink } from '@/sudarshan/chart/SymbolChartLink'
import { shiftDay } from '@/sudarshan/watchlist/dailyFigures'
import { directionOf, formatPercent, formatPrice } from './format'
import { useNow } from './hooks'
import { INDEX_CHOICES, useDashboardIndices } from './indexChoice'
import { LiveLine } from './LiveLine'
import {
  feedLine,
  type IndexView,
  indexView,
  isStale,
  istDay,
  keyOf,
  lastSessionBase,
  latest,
  type MarketOpen,
  priceOf,
  usableClose,
} from './live'
import { type DayFacts, preOpenUntil } from './marketPhase'
import { TREND_TEXT, TrendArrow } from './Trend'

/** An instrument as the feed and the quote call take it. */
type IndexSymbol = { symbol: string; exchange: string }

/** A read older than this is made again when the page comes back into view or the feed reconnects. */
export const SNAPSHOT_MAX_AGE_MS = 10 * 60_000

type Status = 'loading' | 'ready' | 'error'

interface Snapshot {
  quotes: Map<string, QuotesData>
  /** When the read that gave these quotes was sent. */
  at: number | null
  status: Status
}

/**
 * One REST read of the chosen indices' quotes, for what the ticks do not give: a level
 * before the first tick (and all day when the market is shut and nothing
 * ticks), and the previous close until a tick brings its own (`indexView`
 * prefers the tick's, M11.3). Read on arrival; again when NSE opens or closes,
 * since at the open the previous close becomes yesterday's; and when the page
 * comes back into view or the feed reconnects, if the last good read is over
 * ten minutes old. Never on a timer: the ticks keep the levels current.
 * Never while the page is hidden either (SCR-F): a read asked for then is made
 * once, when the page is shown.
 */
export function useIndexSnapshot(
  apiKey: string | null,
  nseOpen: boolean | null,
  connectionEpoch: number,
  /** The indices to read: one array while the choice stands, so nothing is read twice. */
  symbols: readonly IndexSymbol[]
): Snapshot {
  const [snapshot, setSnapshot] = useState<Snapshot>(() => ({
    quotes: new Map(),
    at: null,
    status: 'loading',
  }))
  const alive = useRef(true)
  const busy = useRef(false)
  const readAt = useRef<number | null>(null)
  /** A read a hidden page was asked for, made when it is shown (SCR-F). */
  const owed = useRef(false)

  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  const load = useCallback(async () => {
    if (!apiKey || busy.current) return
    // Nothing is read while the page is hidden: nobody is looking (SCR-F).
    if (document.visibilityState === 'hidden') {
      owed.current = true
      return
    }
    owed.current = false
    busy.current = true
    const at = Date.now()
    const failed = () =>
      setSnapshot((previous) =>
        previous.status === 'ready' ? previous : { ...previous, status: 'error' }
      )
    try {
      const response = await tradingApi.getMultiQuotes(apiKey, [...symbols])
      if (!alive.current) return
      if (response.status === 'success' && response.results) {
        const quotes = new Map<string, QuotesData>()
        for (const result of response.results) {
          if (result.data) quotes.set(keyOf(result.symbol, result.exchange), result.data)
        }
        readAt.current = at
        setSnapshot({ quotes, at, status: 'ready' })
      } else {
        failed()
      }
    } catch {
      if (alive.current) failed()
    } finally {
      busy.current = false
    }
  }, [apiKey, symbols])

  useEffect(() => {
    load()
  }, [load])

  const loadIfOld = useCallback(() => {
    if (readAt.current === null || Date.now() - readAt.current > SNAPSHOT_MAX_AGE_MS) load()
  }, [load])

  // NSE opening or closing.
  const lastOpen = useRef(nseOpen)
  useEffect(() => {
    const before = lastOpen.current
    lastOpen.current = nseOpen
    if (before !== null && nseOpen !== null && before !== nseOpen) load()
  }, [nseOpen, load])

  // A new connection to the feed.
  const lastEpoch = useRef(connectionEpoch)
  useEffect(() => {
    if (lastEpoch.current === connectionEpoch) return
    lastEpoch.current = connectionEpoch
    loadIfOld()
  }, [connectionEpoch, loadIfOld])

  // Back into view.
  useEffect(() => {
    const shown = () => {
      if (document.visibilityState !== 'visible') return
      if (owed.current) load()
      else loadIfOld()
    }
    document.addEventListener('visibilitychange', shown)
    return () => document.removeEventListener('visibilitychange', shown)
  }, [load, loadIfOld])

  return snapshot
}

/** How far back the daily candles for a last session's base are read: a long weekend and more. */
const BASE_DAYS = 10

/**
 * v0.25.0: the daily candles of the indices whose tiles have no previous close to measure from,
 * read once per index and day while this strip is shown (a first snapshot, never on a timer):
 * after the close, or before the open, when neither the feed nor the quote carries one.
 */
function useBaseCandles(
  apiKey: string | null,
  wanted: ReadonlyArray<{ symbol: string; exchange: string }>,
  today: string
): Map<string, DailyBar[] | null> {
  const [found, setFound] = useState(() => new Map<string, DailyBar[] | null>())
  const asked = useRef(new Set<string>())
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])
  const ask = wanted.map(({ symbol, exchange }) => `${keyOf(symbol, exchange)}|${today}`).join(',')
  // biome-ignore lint/correctness/useExhaustiveDependencies: `ask` names what `wanted` holds
  useEffect(() => {
    if (!apiKey) return
    for (const { symbol, exchange } of wanted) {
      const id = `${keyOf(symbol, exchange)}|${today}`
      if (asked.current.has(id)) continue
      asked.current.add(id)
      void loadDailyBars(
        apiKey,
        symbol,
        exchange,
        shiftDay(today, -BASE_DAYS),
        shiftDay(today, -1)
      ).then(
        (bars) => {
          if (alive.current) setFound((before) => new Map(before).set(id, bars))
        },
        () => {}
      )
    }
  }, [apiKey, ask, today])
  return found
}

function IndexTile({
  symbol,
  exchange,
  label,
  view,
  loading,
  stale,
}: {
  symbol: string
  exchange: string
  label: string
  view: IndexView
  loading: boolean
  stale: boolean
}) {
  const change =
    view.ltp !== null && view.prevClose !== null
      ? ((view.ltp - view.prevClose) / view.prevClose) * 100
      : null
  const direction = change === null ? 'flat' : directionOf(change)

  return (
    <li
      data-stale={stale || undefined}
      className="relative flex min-w-0 snap-start flex-col gap-px rounded-[0.875rem] border bg-card px-2 pt-2.5 pb-2 min-[360px]:px-2.5"
    >
      <span className="truncate text-[0.6875rem] font-semibold tracking-[0.05em] text-muted-foreground">
        {/* The whole tile opens the index's phone chart (M4.15); the figures
            stay plain text, read as they are rather than as a link's name. */}
        <SymbolChartLink
          symbol={symbol}
          exchange={exchange}
          className="after:absolute after:inset-0 after:rounded-[0.875rem] focus-visible:ring-0 focus-visible:after:ring-2 focus-visible:after:ring-ring"
        >
          {label}
        </SymbolChartLink>
      </span>
      {loading ? (
        <Skeleton className="my-1 h-5 w-[4.5rem] max-w-full" />
      ) : view.ltp !== null ? (
        <span
          className={cn(
            'sd-display text-[clamp(1rem,5.2vw,1.3125rem)] leading-[1.15] font-semibold',
            stale && 'text-muted-foreground'
          )}
        >
          {formatPrice(view.ltp)}
        </span>
      ) : (
        <span className="sd-display text-[1.3125rem] leading-[1.15] font-semibold text-muted-foreground">
          <span aria-hidden="true">&mdash;</span>
          <span className="sr-only">Not available</span>
        </span>
      )}
      <span
        className={cn(
          'flex min-h-4 items-center gap-[3px] text-xs font-bold',
          stale ? 'text-muted-foreground' : TREND_TEXT[direction]
        )}
      >
        {change !== null && (
          <>
            <TrendArrow direction={direction} className="size-2" />
            {formatPercent(change)}
          </>
        )}
        {stale && (
          <span className="ml-auto flex items-center">
            <Clock aria-hidden="true" className="size-3" />
            <span className="sr-only">Stale</span>
          </span>
        )}
      </span>
    </li>
  )
}

/**
 * The indices the owner chose (M3.3, D8: one to six, NIFTY 50, NIFTY BANK,
 * INDIA VIX and SENSEX until he chooses in Profile, Display), tick by tick: the
 * level and the change on the previous close, with sign and arrow. Three fit a
 * phone's width; more make the strip scroll sideways inside itself, the page
 * never. The levels stream through the one
 * market-data connection the whole app shares (`useMarketData`, LTP mode),
 * starting from a REST read that also gives the previous close. While NSE is
 * open, a level that has stopped arriving is muted and marked with a clock;
 * the line underneath says "Real-time" only while ticks are coming in, and
 * "Reconnecting" with the age of the levels while the socket is down (after
 * the phone wakes, say). A tile opens its index's phone chart (M4.15). Shown
 * only with a key to read with, which the feed and the quote call need; the
 * dashboard passes one once Upstox is logged in and says why when it cannot
 * (AccessNotice).
 */
export function IndexStrip({
  apiKey,
  marketOpen,
  dayFacts = null,
}: {
  apiKey: string | null
  marketOpen: MarketOpen
  /** v0.25.0: the day's facts, so the line under the tiles says the pre-open while it runs. */
  dayFacts?: DayFacts | null
}) {
  const nseOpen = marketOpen('NSE_INDEX')
  const chosen = useDashboardIndices()
  const indices = useMemo(
    () => INDEX_CHOICES.filter((choice) => chosen.includes(choice.symbol)),
    [chosen]
  )
  // One array while the choice stands, so the subscription never churns.
  const symbols = useMemo(
    () => indices.map(({ symbol, exchange }) => ({ symbol, exchange })),
    [indices]
  )
  const {
    data: prices,
    connectionEpoch,
    isAuthenticated,
    isPaused,
  } = useMarketData({
    symbols,
    mode: 'LTP',
    enabled: apiKey !== null,
  })
  const snapshot = useIndexSnapshot(apiKey, nseOpen, connectionEpoch, symbols)
  const now = useNow()
  // v0.25.0: each index's day's change stays until the next session brings its own previous
  // close: a usable one from the feed or the read is kept, and one that reads 0 or the session's
  // own close later never wipes it. Where none has come, the daily candles give the base.
  const kept = useRef(new Map<string, number>())
  const today = istDay(now)
  const nse = dayFacts?.exchanges.NSE
  const todayOpened = dayFacts?.tradingDay === true && nse !== undefined && now >= nse.open
  const measured = indices.map((index) => {
    const key = keyOf(index.symbol, index.exchange)
    const view = indexView(snapshot.quotes.get(key), snapshot.at, prices.get(key))
    const fresh =
      usableClose(prices.get(key)?.data.prev_close, view.ltp) ??
      usableClose(snapshot.quotes.get(key)?.prev_close, view.ltp)
    if (fresh !== null) kept.current.set(key, fresh)
    return { index, key, view, base: fresh ?? kept.current.get(key) ?? null }
  })
  // Only with the day's facts: without them a session's base cannot be told from the last one's.
  const wanted =
    dayFacts === null
      ? []
      : measured
          .filter((row) => row.base === null && row.view.ltp !== null)
          .map(({ index }) => ({ symbol: index.symbol, exchange: index.exchange }))
  const candles = useBaseCandles(apiKey, wanted, today)
  if (!apiKey) return null

  const rows = measured.map(({ index, key, view, base }) => {
    const tick = priceOf(prices.get(key))
    const bars = candles.get(`${key}|${today}`)
    const prevClose =
      base ?? (bars && dayFacts !== null ? lastSessionBase(bars, today, todayOpened) : null)
    return {
      ...index,
      view: { ...view, prevClose },
      tickAt: tick?.live ? tick.at : null,
    }
  })
  const feedTickAt = latest(...rows.map((row) => row.tickAt))
  const empty = rows.every((row) => row.view.ltp === null)

  return (
    <section aria-label="Indices">
      <ul
        // Three to a phone's width; a fourth and on are reached by scrolling the strip itself.
        className={cn(
          'grid gap-2',
          rows.length <= 3
            ? 'grid-cols-3'
            : 'snap-x grid-flow-col auto-cols-[calc((100%-1.5rem)/3.25)] overflow-x-auto overscroll-x-contain pb-1 sm:auto-cols-fr'
        )}
        data-testid="index-strip"
      >
        {rows.map((row) => (
          <IndexTile
            key={row.symbol}
            symbol={row.symbol}
            exchange={row.exchange}
            label={row.label}
            view={row.view}
            loading={empty && snapshot.status === 'loading'}
            stale={isStale(row.view, now, marketOpen(row.exchange), feedTickAt)}
          />
        ))}
      </ul>
      {empty && snapshot.status === 'error' ? (
        <p className="mt-1.5 px-1 text-xs font-medium text-muted-foreground">
          Index prices are not available right now.
        </p>
      ) : (
        <LiveLine
          className="mt-1.5 flex px-1"
          now={now}
          line={feedLine({
            now,
            marketOpen: nseOpen,
            lastTickAt: feedTickAt,
            lastUpdateAt: latest(...rows.map((row) => row.view.at)),
            connected: isAuthenticated && !isPaused,
            preOpenUntil: preOpenUntil(dayFacts, now),
          })}
        />
      )}
    </section>
  )
}
