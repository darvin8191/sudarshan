/**
 * The build-up board's rule (M11.11, N6.2), free of React: what a price move and an open-interest
 * move say together. It is the screener's own rule (`sudarshan/screener/options.py`, `buildup`)
 * with the board's minimums, and both sides run one vector file
 * (`sudarshan/screener/tests/vectors/buildup.json`), so the board and a build-up screen never name
 * a move differently.
 *
 * The state describes today so far: the price against the previous close, the open interest
 * against yesterday's record. With no figure from yesterday the state is `unknown`, never `none`:
 * "no clear build-up" is something the board has measured, and it has not.
 *
 * The comparison is made in whole numbers (paise, and thousandths of a percent), as the screener
 * makes it, so a move that sits exactly on a minimum counts on both sides whatever a float would
 * have said of it. The Chain tab's own tags (`model.ts`, `buildUpOf`, no minimum) are left as they are.
 */
import type { BuildUp } from './model'

export type BuildupState = BuildUp | 'none' | 'unknown'

/** The price must have moved this far from the previous close, in percent. */
export const MIN_PRICE_PCT = 0.1
/** The open interest must have moved this far from yesterday's record, in percent. */
export const MIN_OI_PCT = 1

/** The words of each state, as a trader says them. Never an instruction and never a forecast. */
export const STATE_WORDS: Record<BuildupState, string> = {
  long_buildup: 'Long build-up',
  short_buildup: 'Short build-up',
  short_covering: 'Short covering',
  long_unwinding: 'Long unwinding',
  none: 'No clear build-up',
  unknown: 'No figure from yesterday',
}

/** What each of the four states is made of, for the board's help. */
export const STATE_HELP: Record<BuildUp, string> = {
  long_buildup: 'Long build-up: price up and open interest up.',
  short_buildup: 'Short build-up: price down and open interest up.',
  short_covering: 'Short covering: price up and open interest down.',
  long_unwinding: 'Long unwinding: price down and open interest down.',
}

const whole = (value: number | null | undefined): number | null =>
  typeof value === 'number' && Number.isFinite(value) ? value : null

/**
 * +1 up, -1 down, 0 when unchanged or by less than `minimum` percent of `ref`. Whole numbers in;
 * the minimum is taken to a thousandth of a percent.
 */
export function moved(now: number, ref: number, minimum: number): -1 | 0 | 1 {
  if (now === ref) return 0
  const least = Math.round(minimum * 1000)
  if (least > 0 && Math.abs(now - ref) * 100_000 < least * Math.abs(ref)) return 0
  return now > ref ? 1 : -1
}

/**
 * The state of one contract. `price` and `prevClose` in rupees (a price of 0 is no price), `oi` and
 * `prevOi` as the feed and the record give them. Anything missing is `unknown`.
 */
export function buildupState(
  price: number | null | undefined,
  prevClose: number | null | undefined,
  oi: number | null | undefined,
  prevOi: number | null | undefined,
  minPrice: number = MIN_PRICE_PCT,
  minOi: number = MIN_OI_PCT
): BuildupState {
  const [last, close, open, before] = [whole(price), whole(prevClose), whole(oi), whole(prevOi)]
  if (last === null || close === null || open === null || before === null) return 'unknown'
  if (last <= 0 || close <= 0 || open < 0 || before < 0) return 'unknown'
  const priceMove = moved(Math.round(last * 100), Math.round(close * 100), minPrice)
  const oiMove = moved(Math.round(open), Math.round(before), minOi)
  if (priceMove === 0 || oiMove === 0) return 'none'
  if (priceMove > 0) return oiMove > 0 ? 'long_buildup' : 'short_covering'
  return oiMove > 0 ? 'short_buildup' : 'long_unwinding'
}

/** A figure against its reference, in percent of the reference; null when either is missing or the reference is 0. */
export function changePct(
  now: number | null | undefined,
  ref: number | null | undefined
): number | null {
  const [value, from] = [whole(now), whole(ref)]
  if (value === null || from === null || from <= 0) return null
  return ((value - from) / from) * 100
}

/** The four states that name a build-up, in the order the board's chips show them. */
export const NAMED: readonly BuildUp[] = [
  'long_buildup',
  'short_buildup',
  'short_covering',
  'long_unwinding',
]

/** What the board sorts, counts and filters: a state and how far open interest has moved. */
export interface Ranked {
  state: BuildupState
  oiChangePct: number | null
  /** The tie-break, so rows with the same move never swap places from frame to frame. */
  name: string
}

export type Filter = 'all' | BuildUp

/** How many rows are in each of the four states. A row with no state is in none of them. */
export function countStates(rows: readonly Ranked[]): Record<BuildUp, number> {
  const counts: Record<BuildUp, number> = {
    long_buildup: 0,
    short_buildup: 0,
    short_covering: 0,
    long_unwinding: 0,
  }
  for (const row of rows)
    if (row.state !== 'none' && row.state !== 'unknown') counts[row.state] += 1
  return counts
}

/**
 * The rows of a chip, sorted. A state's rows: the largest open-interest change first (the largest
 * rise for a build-up, the largest fall for a covering or an unwinding). "All": every row by the
 * size of its open-interest change, those with no figure from yesterday last, by name.
 */
export function rankRows<Row extends Ranked>(rows: readonly Row[], filter: Filter): Row[] {
  const kept = filter === 'all' ? [...rows] : rows.filter((row) => row.state === filter)
  const size = (row: Row) => (row.oiChangePct === null ? -1 : Math.abs(row.oiChangePct))
  return kept.sort((a, b) => size(b) - size(a) || a.name.localeCompare(b.name))
}
