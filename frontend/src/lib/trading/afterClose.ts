/**
 * SUDARSHAN M4.1 M4.15 (v0.29.3): the candles a broker's history holds after the cash close.
 *
 * From 7 Dec 2026 the broker's intraday history of an index, and of a share that closes by
 * auction, goes on after 15:30: candles of no trade to about 15:38, the last one at the closing
 * value or at the auction's price with its quantity. Drawn as they come they are one candle more a
 * day of 15 minutes, two of 5, nine of 1: the closing value stands on the chart twice, and every
 * average and RSI is counted over candles in which nothing traded.
 *
 * What starts at the session's close, or within `AFTER_CLOSE_SEC` after it, belongs to that
 * session's last candle: its prices widen it, its last price closes it, its quantity is added. It
 * is where the live bar puts the same values as they come (`liveBars.ts`, `closingAt`), and how the
 * screener and the alerts read earlier days (`sudarshan/screener/history/m15.py`,
 * `sudarshan/alerts/market/past.py`). What starts later is the post-close session: no candle.
 *
 * `cashHistory` puts the rule round the history feed itself, under its cache, so the first load,
 * older pages, re-reads, the timeframes made from it, comparisons, studies on another instrument
 * and computed charts all read the same bars. A session always comes whole: the history route takes
 * dates, not times. An F&O, commodity or currency contract, and a day, week or month candle, are
 * left as they come.
 */
import type { Bar, BarsRequest, DataFeed } from 'openalgo-charts'
import { CASH_VENUES } from './closingValue'
import { liveBucketing, type SessionHours, type SessionWindow } from './liveBars'
import { sessionCalendar } from './sessionHours'

/** How long after the close a candle is still the closing value's: the server's own window. */
export const AFTER_CLOSE_SEC = 15 * 60

const IST_SEC = 19_800
const DAY_SEC = 86_400
/** The cash market's hours on a plain day, for a page whose calendar has not come. */
const PLAIN_OPEN = 9 * 3600 + 15 * 60
const PLAIN_CLOSE = 15 * 3600 + 30 * 60

const istDay = (time: number) => Math.floor((time + IST_SEC) / DAY_SEC)

/** The sessions of one day in India: the calendar's (Muhurat's evening among them), or the plain. */
function sessionsOf(day: number, hours: SessionHours | null): SessionWindow[] {
  const midnight = day * DAY_SEC - IST_SEC
  if (!hours?.sessionFrom) return [{ open: midnight + PLAIN_OPEN, close: midnight + PLAIN_CLOSE }]
  const found: SessionWindow[] = []
  let next = hours.sessionFrom(midnight)
  while (next && next.open < midnight + DAY_SEC) {
    found.push(next)
    next = hours.sessionFrom(next.close)
  }
  return found
}

/** A session's last candle with what came after the close folded in. */
function closedWith(last: Bar, after: Bar): Bar {
  const bar: Bar = {
    ...last,
    high: Math.max(last.high, after.high),
    low: Math.min(last.low, after.low),
    close: after.close,
  }
  if (last.volume !== undefined || after.volume !== undefined)
    bar.volume = (last.volume ?? 0) + (after.volume ?? 0)
  return bar
}

/**
 * `bars` (oldest first) without a candle after the cash close. The same list comes back where the
 * rule has nothing to say: another market, or a day, week or month candle. What follows a session
 * no candle was read of (one the calendar does not list, say) is left as it is.
 */
export function foldAfterClose(
  bars: Bar[],
  request: Pick<BarsRequest, 'exchange' | 'interval'>,
  hours: SessionHours | null
): Bar[] {
  const size = liveBucketing(request.interval)
  if (size?.kind !== 'intraday' || !CASH_VENUES.has(request.exchange ?? '')) return bars
  const out: Bar[] = []
  let day = Number.NaN
  let sessions: SessionWindow[] = []
  for (const bar of bars) {
    const { time } = bar
    if (istDay(time) !== day) {
      day = istDay(time)
      sessions = sessionsOf(day, hours)
    }
    const last = out.at(-1)
    const ended = sessions.some((s) => time >= s.open && time < s.close)
      ? undefined
      : sessions.filter((s) => s.close <= time).at(-1)
    if (!ended || !last || last.time < ended.open || last.time >= ended.close) {
      out.push(bar)
      continue
    }
    if (time >= ended.close + AFTER_CLOSE_SEC) continue
    // The candle of the session's last minute, on the grid this one stands on.
    const start = time - size.seconds * (Math.floor((time - ended.close) / size.seconds) + 1)
    if (last.time >= start) out[out.length - 1] = closedWith(last, bar)
    else out.push({ ...bar, time: start })
  }
  return out
}

/** A history feed whose cash sessions end with their own last candle (the rule above). */
export function cashHistory(inner: DataFeed): DataFeed {
  return {
    getBars: async (request) =>
      foldAfterClose(await inner.getBars(request), request, sessionCalendar(request)),
  }
}
