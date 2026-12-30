/**
 * The IV tab's context card (M11.10, N2.1; owner decisions V1 to V3): India VIX now, from the
 * page's own subscription, and where it stands in its last year; the underlying's realised
 * volatility over 20 sessions; and the tab's ATM IV against it. Every figure says what it is from:
 * the year and realised come from daily closes up to yesterday, read once a day
 * (`useVolContext.ts`), and "Real-time" is said of VIX only while its ticks arrive.
 */
import type { SymbolData } from '@/lib/MarketDataManager'
import { cn } from '@/lib/utils'
import { directionOf, formatAmount, formatPercent } from '@/sudarshan/dashboard/format'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import { type FeedLine, feedLine, istDay } from '@/sudarshan/dashboard/live'
import { TREND_TEXT, TrendArrow } from '@/sudarshan/dashboard/Trend'
import type { FeedState } from '@/sudarshan/live/useFrameLines'
import { type RecordedIv, recordedWords } from './useRecordedIv'
import { useDailyCloses } from './useVolContext'
import { ordinal, realised, spreadWords, VIX, VIX_KEY, yearOf } from './volContext'
import { expiryDay } from './words'

/** What the page hands the card, beside the tab's ATM IV. */
export interface VolFeed {
  apiKey: string | null
  /** The chain's underlying as the feed names it: NIFTY on NSE_INDEX, a share on NSE. */
  underlying: { symbol: string; exchange: string }
  /** India VIX's line on the page's own subscription, once a frame has come. */
  vix: SymbolData | undefined
  feed: FeedState
  /** Whether NSE is open now; null while the calendar is not read. */
  marketOpen: boolean | null
  now: number
}

const positive = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : null

const shift = (day: string, days: number) =>
  new Date(Date.parse(`${day}T12:00:00Z`) + days * 86_400_000).toISOString().slice(0, 10)

const LINE = 'text-sm font-semibold text-[color:var(--text-primary)]'
const NOTE = 'text-xs font-medium text-[color:var(--text-tertiary)]'

/** VIX now, the session it belongs to, its change, and whether its ticks are arriving. */
function vixNow(feed: VolFeed, lastClose: { day: string; close: number } | null) {
  const { vix, now, marketOpen } = feed
  const today = istDay(now)
  const ltp = positive(vix?.data.ltp)
  const tickAt = vix?.updateSource === 'websocket' ? (vix.lastUpdate ?? null) : null
  const line: FeedLine = feedLine({
    now,
    marketOpen,
    lastTickAt: tickAt,
    lastUpdateAt: vix?.lastUpdate ?? null,
    connected: feed.feed.connected,
    polling: feed.feed.fallback,
  })
  if (ltp !== null) {
    const traded = positive(vix?.data.last_trade_time)
    const session = traded !== null && istDay(traded) < today ? istDay(traded) : today
    const previous = positive(vix?.data.prev_close) ?? positive(vix?.data.close)
    const change = previous === null ? null : ltp - previous
    return { value: ltp, session, change, previous, line, fromClose: false }
  }
  // No frame yet: the last close, said as that, never as now.
  const none = { change: null, previous: null, line, fromClose: true }
  if (lastClose === null) return { ...none, value: null, session: today }
  return { ...none, value: lastClose.close, session: lastClose.day }
}

export function VolContext({
  atmIv,
  record,
  ...feed
}: VolFeed & {
  atmIv: number | null
  /** The underlying's own IV from the daily record, as the tab read it. */
  record: RecordedIv
}) {
  const name = feed.underlying.symbol
  const nifty = name === 'NIFTY' && feed.underlying.exchange === 'NSE_INDEX'
  const underKey = `${feed.underlying.exchange}:${feed.underlying.symbol}`
  const daily = useDailyCloses(feed.apiKey, [VIX, feed.underlying])
  const recorded = recordedWords(name, record)
  const vixCloses = daily.get(VIX_KEY) ?? { state: 'reading' as const }
  const underCloses = daily.get(underKey) ?? { state: 'reading' as const }
  const newest = vixCloses.state === 'ok' ? (vixCloses.closes.at(-1) ?? null) : null
  const now = vixNow(feed, newest)
  const quiet =
    now.fromClose ||
    now.line.kind === 'connecting' ||
    now.line.kind === 'polling' ||
    (now.line.kind === 'delayed' && now.line.stale)
  const direction = now.change === null ? 'flat' : directionOf(now.change)
  const place =
    vixCloses.state === 'ok' && now.value !== null
      ? yearOf(vixCloses.closes, now.value, now.session)
      : null
  const vol = underCloses.state === 'ok' ? realised(underCloses.closes) : null
  const today = istDay(feed.now)
  const yearFrom =
    place?.kind === 'placed'
      ? place.lastDay === shift(today, -1)
        ? "yesterday's closes"
        : `the closes up to ${expiryDay(place.lastDay)}`
      : "yesterday's closes"
  const asOf =
    now.line.kind === 'live'
      ? '; VIX is real-time.'
      : now.line.kind === 'closed' && now.value !== null
        ? `; VIX is at ${now.session === today ? "today's" : `the ${expiryDay(now.session)}`} close.`
        : '.'

  return (
    <section
      aria-label="Volatility in context"
      data-vol-context="true"
      className="flex flex-col gap-1.5 rounded-[1.125rem] border bg-card px-4 py-3 shadow-[var(--shadow-card)]"
    >
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <p data-vix-now="true" className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
          <span className="text-xs font-semibold text-[color:var(--text-secondary)]">
            India VIX
          </span>
          {now.value === null ? (
            <span className="text-sm font-medium text-muted-foreground">
              {vixCloses.state === 'failed' ? 'not read' : 'waiting for the first tick'}
            </span>
          ) : (
            <>
              <span className={cn('text-base font-bold', quiet && 'text-muted-foreground')}>
                {formatAmount(now.value)}
              </span>
              {now.fromClose && <span className={NOTE}>at the {expiryDay(now.session)} close</span>}
              {now.change !== null && now.previous !== null && (
                <span
                  className={cn(
                    'inline-flex items-center gap-1 text-sm font-bold',
                    quiet ? 'text-muted-foreground' : TREND_TEXT[direction]
                  )}
                >
                  <TrendArrow direction={direction} className="size-2.5" />
                  {direction === 'down' ? '−' : direction === 'up' ? '+' : ''}
                  {formatAmount(now.change)} ({formatPercent((now.change / now.previous) * 100)})
                </span>
              )}
            </>
          )}
        </p>
        <LiveLine line={now.line} now={feed.now} />
      </div>
      <p data-vix-year="true" className={LINE}>
        {vixCloses.state === 'failed'
          ? 'The year could not be read just now. It is read again when you open this tab.'
          : place === null
            ? vixCloses.state === 'reading'
              ? "Reading India VIX's year."
              : "India VIX's year is placed once its value is known."
            : place.kind === 'few'
              ? `Too few sessions to place today's VIX: ${place.sessions} read.`
              : `${ordinal(place.percentile)} percentile of the last year${place.rank === null ? '' : ` · rank ${place.rank}`} · year ${formatAmount(place.low)} to ${formatAmount(place.high)}${place.sessions < 200 ? ` · from ${place.sessions} sessions` : ''}`}
      </p>
      {place?.kind === 'placed' && (
        <p className={NOTE}>
          India VIX closed lower on {place.percentile}% of the last {place.sessions} sessions.
        </p>
      )}
      <p data-realised="true" className={LINE}>
        {underCloses.state === 'failed'
          ? `${name}'s daily closes could not be read just now. They are read again when you open this tab.`
          : vol === null
            ? `Reading ${name}'s daily closes.`
            : vol.kind === 'few'
              ? `Realised volatility needs 21 daily closes; ${vol.closes} read.`
              : `${name} realised (20 sessions) ${formatAmount(vol.value, 1)}% · ${
                  atmIv === null
                    ? 'ATM IV not worked out yet'
                    : `ATM IV ${formatAmount(atmIv, 1)}%, ${spreadWords(atmIv, vol.value)}`
                }`}
      </p>
      {recorded !== null && (
        <p data-recorded-iv="true" className={LINE}>
          {recorded}
        </p>
      )}
      <p className={NOTE}>
        {nifty
          ? "India VIX is NIFTY's 30-day implied volatility."
          : "India VIX is NIFTY's; here it is context only."}{' '}
        The year is from {yearFrom}
        {asOf}
      </p>
    </section>
  )
}
