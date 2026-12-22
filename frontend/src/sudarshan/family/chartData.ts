// SUDARSHAN v0.26.0 (M4.17): the numbers behind the family phone's view-only chart, free of React
// so each rule is a function a test calls. A candle here is a row; the service sends columns.
import type { ChartCandles } from './types'

export interface Candle {
  /** The candle's start, in epoch seconds. */
  t: number
  o: number
  h: number
  l: number
  c: number
}

export const MINUTE_S = 60
const IST_S = 5.5 * 3600
const DAY_S = 86_400

/** The day in India a moment falls on, as a whole number of days. */
export const istDayOf = (seconds: number): number => Math.floor((seconds + IST_S) / DAY_S)

/** The service's columns as rows, dropping any row that is not whole. */
export function rowsOf(columns: ChartCandles): Candle[] {
  const rows: Candle[] = []
  for (let i = 0; i < columns.t.length; i += 1) {
    const row = {
      t: columns.t[i],
      o: columns.o[i],
      h: columns.h[i],
      l: columns.l[i],
      c: columns.c[i],
    }
    if (Object.values(row).every((value) => typeof value === 'number' && value > 0)) rows.push(row)
  }
  return rows
}

/**
 * The one-minute candles with a live price in them: the last candle moved, or a new one begun.
 * A price older than the last candle's minute, or of another day, changes nothing.
 */
export function withPrice(rows: Candle[], price: number, atMs: number): Candle[] {
  const minute = Math.floor(atMs / 1000 / MINUTE_S) * MINUTE_S
  const last = rows[rows.length - 1]
  if (!(price > 0) || (last && (minute < last.t || istDayOf(minute) !== istDayOf(last.t))))
    return rows
  if (!last || minute > last.t)
    return [...rows, { t: minute, o: price, h: price, l: price, c: price }]
  if (price === last.c) return rows
  const moved = { ...last, h: Math.max(last.h, price), l: Math.min(last.l, price), c: price }
  return [...rows.slice(0, -1), moved]
}

/** Six months of daily candles with today's price as their last point. */
export function withToday(rows: Candle[], price: number, atMs: number): Candle[] {
  const seconds = Math.floor(atMs / 1000)
  const last = rows[rows.length - 1]
  if (!(price > 0) || !last || istDayOf(seconds) < istDayOf(last.t)) return rows
  if (istDayOf(seconds) === istDayOf(last.t)) {
    const moved = { ...last, h: Math.max(last.h, price), l: Math.min(last.l, price), c: price }
    return [...rows.slice(0, -1), moved]
  }
  return [...rows, { t: seconds, o: price, h: price, l: price, c: price }]
}

const joined = (a: Candle, b: Candle): Candle => ({
  t: a.t,
  o: a.o,
  h: Math.max(a.h, b.h),
  l: Math.min(a.l, b.l),
  c: b.c,
})

/** Candles gathered by a key: neighbours with the same key become one. */
function gather(rows: readonly Candle[], keyOf: (t: number) => number): Candle[] {
  const out: Candle[] = []
  let key: number | null = null
  for (const row of rows) {
    const here = keyOf(row.t)
    if (here === key) out[out.length - 1] = joined(out[out.length - 1], row)
    else out.push({ ...row })
    key = here
  }
  return out
}

/** One-minute candles as candles of `minutes`, on the clock's own grid from India's midnight. */
export const inMinutes = (rows: readonly Candle[], minutes: number): Candle[] =>
  minutes <= 1 ? [...rows] : gather(rows, (t) => Math.floor((t + IST_S) / (minutes * MINUTE_S)))

/** Daily candles as weekly ones (Monday to Sunday). */
export const inWeeks = (rows: readonly Candle[]): Candle[] =>
  gather(rows, (t) => Math.floor((istDayOf(t) + 3) / 7))

/** The candle sizes a day is drawn in; the phone picks the smallest that leaves room to see one. */
export const SIZES = [1, 5, 15, 30, 60] as const
export const MOST_CANDLES = 45

/** The size for a day's candles, by the time they span. */
export function sizeFor(rows: readonly Candle[], most = MOST_CANDLES): number {
  if (rows.length < 2) return 1
  const minutes = (rows[rows.length - 1].t - rows[0].t) / MINUTE_S + 1
  return SIZES.find((size) => minutes / size <= most) ?? SIZES[SIZES.length - 1]
}

/** Round steps for a price axis: 1, 2, 2.5 or 5 times a power of ten. */
export function priceTicks(low: number, high: number, about = 4): number[] {
  const span = high - low
  if (!(span > 0)) return [low]
  const least = span / (about + 1) // never more than about + 1 steps across the range
  const power = 10 ** Math.floor(Math.log10(least))
  const step = ([1, 2, 2.5, 5, 10].find((times) => times * power >= least) ?? 10) * power
  const ticks: number[] = []
  for (let n = Math.ceil(low / step); n * step <= high + step * 1e-9; n += 1) {
    ticks.push(Number((n * step).toFixed(6)))
  }
  return ticks
}

/** How many decimals the axis needs: none once its steps are whole. */
export function axisDecimals(ticks: readonly number[], most: number): number {
  const whole = ticks.every((tick) => Number.isInteger(tick))
  return whole ? 0 : most
}

/** The price range drawn: every high and low with a little air, never a line at the very edge. */
export function rangeOf(rows: readonly Candle[], line: boolean): { low: number; high: number } {
  let low = Number.POSITIVE_INFINITY
  let high = Number.NEGATIVE_INFINITY
  for (const row of rows) {
    low = Math.min(low, line ? row.c : row.l)
    high = Math.max(high, line ? row.c : row.h)
  }
  const air = (high - low) * 0.08 || high * 0.001
  return { low: low - air, high: high + air }
}

/**
 * Which rows the time axis names. A day: whole hours, as many as fit; months: the first row of
 * each month. Never two closer than `gap` rows apart by position.
 */
export function timeMarks(rows: readonly Candle[], months: boolean, most = 4): number[] {
  const marks: number[] = []
  const part = months
    ? (t: number) => new Date((t + IST_S) * 1000).getUTCMonth()
    : (t: number) => Math.floor((t + IST_S) / 3600)
  for (let i = 1; i < rows.length; i += 1) {
    if (part(rows[i].t) !== part(rows[i - 1].t)) marks.push(i)
  }
  const every = Math.max(1, Math.ceil(marks.length / most))
  return marks.filter((_, n) => n % every === 0)
}
