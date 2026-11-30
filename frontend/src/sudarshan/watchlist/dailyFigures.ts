/**
 * The figures a watchlist row reads once a day (M8.3, N4.3; owner decisions L1, L2), free of React:
 * open interest's change since the previous session, and the 52-week high and low. The phone
 * chart's header takes its open interest change from the same rule. `dailyFigures.vectors.json`
 * pins it.
 *
 * - The session the open interest belongs to: today once today's session has opened, else the
 *   last session before today, from the exchange's calendar. So on a Saturday or a holiday the
 *   change is the last session's, never 0 against that session's own close.
 * - The previous session's open interest: the newest daily bar before that session. A contract
 *   listed in that session has none, and says so.
 * - The 52-week range: the highest high and lowest low of the 252 sessions before today, joined
 *   with today's live high and low; a share listed less than a year ago says since when.
 */
import type { DailyBar } from '@/sudarshan/chart/api'

/** Sessions in a year. */
export const YEAR_SESSIONS = 252
/** How far back a contract's open interest is read: the previous session and room for holidays. */
export const OI_DAYS = 10
/** How far back a share's or an index's year is read: 252 sessions and room for holidays. */
export const YEAR_DAYS = 400

/** What a trading calendar answers (openalgo-charts' `SessionCalendar`): a session from an instant. */
export interface SessionSource {
  sessionFrom(utcSeconds: number): { date: string; open: number; close: number } | null
}

const IST_MS = 19_800_000
const istDay = (ms: number) => new Date(ms + IST_MS).toISOString().slice(0, 10)
export const shiftDay = (day: string, days: number) =>
  new Date(Date.parse(`${day}T12:00:00Z`) + days * 86_400_000).toISOString().slice(0, 10)
const midnightSec = (day: string) => (Date.parse(`${day}T00:00:00Z`) - IST_MS) / 1000

/**
 * The session (its date in India) a contract's open interest belongs to at `now`: today once
 * today's session has opened, else the last session before today. Null without a calendar.
 */
export function oiSession(now: number, calendar: SessionSource | null): string | null {
  if (!calendar) return null
  const today = istDay(now)
  const todays = calendar.sessionFrom(midnightSec(today))
  if (todays?.date === today && todays.open * 1000 <= now) return today
  for (let back = 1; back <= 14; back += 1) {
    const day = shiftDay(today, -back)
    if (calendar.sessionFrom(midnightSec(day))?.date === day) return day
  }
  return null
}

/** The open interest of the newest daily bar before `session`; null when there is none. */
export function previousOi(bars: readonly DailyBar[], session: string): number | null {
  let found: DailyBar | null = null
  for (const bar of bars)
    if (bar.day < session && (found === null || bar.day > found.day)) found = bar
  return found?.oi ?? null
}

/** Whether any daily bar comes before `session`: a contract listed in that session has none. */
export function listedBefore(bars: readonly DailyBar[], session: string): boolean {
  return bars.some((bar) => bar.day < session)
}

/** The change since the previous session, and its percent; null when either is unknown or 0 before. */
export function oiChange(
  now: number | null,
  previous: number | null
): { change: number; percent: number } | null {
  if (now === null || previous === null || !Number.isFinite(now) || !(previous > 0)) return null
  const change = now - previous
  return { change, percent: (change / previous) * 100 }
}

export interface YearRange {
  high: number
  low: number
  /** The first session read, when the instrument has traded less than a year; else null. */
  since: string | null
}

/** The year before today from its daily bars, as kept for the day: a year joins today's at sight. */
export function yearBefore(bars: readonly DailyBar[], today: string): YearRange | null {
  const year = bars
    .filter((bar) => bar.day < today)
    .sort((a, b) => (a.day < b.day ? -1 : 1))
    .slice(-YEAR_SESSIONS)
  let high = Number.NEGATIVE_INFINITY
  let low = Number.POSITIVE_INFINITY
  for (const bar of year) {
    if (bar.high !== null && bar.high > 0) high = Math.max(high, bar.high)
    if (bar.low !== null && bar.low > 0) low = Math.min(low, bar.low)
  }
  if (!Number.isFinite(high) || !Number.isFinite(low)) return null
  // Listed less than a year ago: history starts after the year it was asked for began.
  const since =
    year.length < YEAR_SESSIONS && year[0].day > shiftDay(today, -365) ? year[0].day : null
  return { high, low, since }
}

/** The 52-week range now: the year before today joined with today's live high and low. */
export function yearRange(
  year: YearRange | null,
  liveHigh: number | null,
  liveLow: number | null
): YearRange | null {
  if (year === null) return null
  return {
    high: liveHigh !== null && liveHigh > year.high ? liveHigh : year.high,
    low: liveLow !== null && liveLow > 0 && liveLow < year.low ? liveLow : year.low,
    since: year.since,
  }
}
