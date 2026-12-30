/**
 * NIFTY's and BANKNIFTY's own IV in its last year, free of React (M9.25 and M10.2, D9), from the
 * screener's daily record: for the IV tab and for the alert's form. The placing is India VIX's own
 * (`volContext.ts`), and the alert service's for the same days (sudarshan/alerts/market/kinds/
 * iv_rank.py): `sudarshan/alerts/tests/vectors/iv_rank.json` holds the two together.
 *
 * A day the record measured (15:25, from the feed) and one worked out later from closing prices are
 * told apart everywhere: each year says how many of its days are the second kind.
 */
import type { DayRecordAnswer } from '@/sudarshan/screener/types'
import { type DayClose, YEAR_SESSIONS, type YearPlace, yearOf } from './volContext'

/** The underlyings the record keeps (owner decision R2), as the feed names their index. */
export const RECORDED: ReadonlySet<string> = new Set(['NIFTY', 'BANKNIFTY'])

/** One day's ATM IV of the monthly expiry, `close` in per cent. */
export interface OwnDay extends DayClose {
  workedOut: boolean
}

export interface OwnYear {
  place: YearPlace
  /** How many of the year's days were worked out from closing prices. */
  workedOut: number
  /** The first day of the year held, or null when none is. */
  since: string | null
}

/**
 * An IV as the record holds it, in per cent: the feed's unit is its own and not yet checked against a
 * live session (M11.3), and a worked-out day is a fraction. An index's IV is never under 3% nor over
 * 300%, so a figure up to 3 is a fraction and anything above it is already per cent.
 */
export const ivPercent = (iv: number) => (iv <= 3 ? iv * 100 : iv)

/** YYYYMMDD as the record keeps a session, as a date: "2026-11-28". */
export function dayOf(session: number): string {
  const text = String(session)
  return `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`
}

/** The days of the record that hold an IV, oldest first, to a hundredth of a per cent. */
export function ownDays(record: DayRecordAnswer): OwnDay[] {
  return record.rows
    .filter((row) => row.atm_iv !== null && row.atm_iv > 0)
    .map((row) => ({
      day: dayOf(row.session),
      close: Math.round(ivPercent(row.atm_iv as number) * 100) / 100,
      workedOut: row.worked_out,
    }))
}

/** Where `value` (per cent) stands in the last year of `days` before the session `before`. */
export function ownYear(days: readonly OwnDay[], value: number, before: string): OwnYear {
  const year = days.filter((each) => each.day < before).slice(-YEAR_SESSIONS)
  return {
    place: yearOf(year, value, before),
    workedOut: year.filter((each) => each.workedOut).length,
    since: year[0]?.day ?? null,
  }
}

/** ", 120 of them worked out from closing prices"; nothing when every day was measured. */
export function workedOutWords(year: OwnYear): string {
  const { sessions } = year.place
  if (year.workedOut === 0) return ''
  const which = year.workedOut === sessions ? (sessions === 1 ? 'it was' : 'all of them') : null
  return `, ${which ?? `${year.workedOut} of them`} worked out from closing prices`
}
