/**
 * Volatility in context on the IV tab (M11.10, N2.1), free of React: where India VIX stands in its
 * last year, the underlying's realised volatility, and the tab's ATM IV against it. The cases in
 * `volContext.vectors.json` pin every rule here.
 *
 * - The year (V1): the last 252 sessions' closes before the session the value belongs to (today's
 *   while it trades), closes of 0 or less dropped. Percentile: the share of those closes strictly
 *   below the value, shown whole. Rank: where the value sits between the year's low and high, held
 *   to 0 to 100. Under 60 closes nothing is placed; from 60 to 199 the figures say how many
 *   sessions they stand on; a year whose high equals its low has no rank.
 * - Realised (V2): the sample standard deviation of the last 20 daily log returns (21 closes),
 *   times the square root of 252, in percent; fewer closes give none.
 * - The spread: ATM IV less realised, in points.
 */

/** India VIX as the feed and history name it (`dashboard/indexChoice.ts`). */
export const VIX = { symbol: 'INDIAVIX', exchange: 'NSE_INDEX' } as const
export const VIX_KEY = `${VIX.exchange}:${VIX.symbol}`

/** A close and the date in India of the session it ended. */
export interface DayClose {
  day: string
  close: number
}

/** Sessions in a year (V1, V2). */
export const YEAR_SESSIONS = 252
/** Fewer closes than this place nothing in the year. */
export const MIN_SESSIONS = 60
/** Below this the figures say how many sessions they stand on. */
export const FULL_SESSIONS = 200
/** Realised volatility's window: 20 daily returns, so 21 closes (V2). */
export const REALISED_CLOSES = 21

export type YearPlace =
  | { kind: 'few'; sessions: number }
  | {
      kind: 'placed'
      sessions: number
      /** Whole percent of the year's closes strictly below the value. */
      percentile: number
      /** Whole, 0 to 100; null when the year's high equals its low. */
      rank: number | null
      low: number
      high: number
      /** The newest session in the year. */
      lastDay: string
    }

/** The closes worth counting, oldest first: positive, and from sessions before `before`. */
function usable(closes: readonly DayClose[], before: string | null): DayClose[] {
  return closes
    .filter(
      (each) =>
        Number.isFinite(each.close) && each.close > 0 && (before === null || each.day < before)
    )
    .sort((a, b) => (a.day < b.day ? -1 : a.day > b.day ? 1 : 0))
}

/** Where `value` stands in the last year of `closes` before the session `before` (V1). */
export function yearOf(closes: readonly DayClose[], value: number, before: string): YearPlace {
  const year = usable(closes, before).slice(-YEAR_SESSIONS)
  if (year.length < MIN_SESSIONS || !(value > 0)) return { kind: 'few', sessions: year.length }
  let low = Number.POSITIVE_INFINITY
  let high = Number.NEGATIVE_INFINITY
  let below = 0
  for (const { close } of year) {
    low = Math.min(low, close)
    high = Math.max(high, close)
    if (close < value) below += 1
  }
  const rank =
    high > low ? Math.round(Math.min(100, Math.max(0, ((value - low) / (high - low)) * 100))) : null
  return {
    kind: 'placed',
    sessions: year.length,
    percentile: Math.round((below / year.length) * 100),
    rank,
    low,
    high,
    lastDay: year[year.length - 1].day,
  }
}

export type Realised = { kind: 'few'; closes: number } | { kind: 'value'; value: number }

/** Realised volatility over the last 20 sessions, close to close, in percent a year (V2). */
export function realised(closes: readonly DayClose[]): Realised {
  const last = usable(closes, null).slice(-REALISED_CLOSES)
  if (last.length < REALISED_CLOSES) return { kind: 'few', closes: last.length }
  const returns = last.slice(1).map((each, i) => Math.log(each.close / last[i].close))
  const mean = returns.reduce((sum, r) => sum + r, 0) / returns.length
  const variance = returns.reduce((sum, r) => sum + (r - mean) ** 2, 0) / (returns.length - 1)
  return { kind: 'value', value: Math.sqrt(variance) * Math.sqrt(YEAR_SESSIONS) * 100 }
}

/** "1st", "2nd", "3rd", "11th", "61st", "100th". */
export function ordinal(n: number): string {
  const tens = n % 100
  if (tens >= 11 && tens <= 13) return `${n}th`
  return `${n}${['th', 'st', 'nd', 'rd'][n % 10] ?? 'th'}`
}

/** "1.3 points above", "0.8 points below", or "level with it" when it rounds to nothing. */
export function spreadWords(atmIv: number, realisedValue: number): string {
  const points = Number((atmIv - realisedValue).toFixed(1))
  if (points === 0) return 'level with it'
  return `${Math.abs(points).toFixed(1)} points ${points > 0 ? 'above' : 'below'}`
}
