/** The figures and sentences of Market today (D24), as plain functions. */
import { formatAmount, formatNumber, formatRupees } from '@/sudarshan/dashboard/format'
import { istDay } from '@/sudarshan/dashboard/live'
import { dayWords } from '@/sudarshan/dashboard/marketPhase'
import type { FoKind, IndexShares } from './api'

/** "−₹1,235 Cr": a net in crore, signed unless it rounds to zero. */
export const crore = (net: number): string =>
  `${formatRupees(net, { decimals: 0, signed: true })} Cr`
/** "12,345": an amount in crore whose unit the line names. */
export const amount = (value: number): string => formatAmount(value, 0)
export const contracts = (count: number): string =>
  formatNumber(count, { maximumFractionDigits: 0 })
/** "14.2%": a share of a whole, never signed. */
export const share = (percent: number): string => `${formatAmount(percent, 1)}%`
/** How far one share is from another in points, between the two figures as `share` writes them
 *  (E32, v0.29.2): 23.7% under 23.4% is 0.3, where the figures behind them were 0.2 apart. */
export const shareMoved = (now: number, before: number): number => {
  const tenths = (percent: number) => Math.round(Number(formatAmount(percent, 1)) * 10)
  return (tenths(now) - tenths(before)) / 10
}

export const netWords = (net: number): string =>
  Math.round(net) > 0 ? 'Net bought' : Math.round(net) < 0 ? 'Net sold' : 'Bought as much as sold'

const MONTH = new Intl.DateTimeFormat('en-IN', { timeZone: 'UTC', month: 'long', year: 'numeric' })
/** "November 2026" for "2026-11". */
export const monthWords = (month: string): string => MONTH.format(Date.parse(`${month}-15T00:00Z`))

export const KIND_WORDS: Record<FoKind, string> = {
  index_futures: 'Index futures',
  index_options: 'Index options',
  stock_futures: 'Stock futures',
  stock_options: 'Stock options',
}

/** "stock options", "index futures and stock options". */
const listed = (names: readonly string[]) =>
  names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`

/**
 * Why the newest session is not on the page yet: in its own evening it is not out yet, with when it
 * usually comes; later, that it has not come. `missing` names what lacks it where the rest is there.
 */
export function awaitedWords(
  day: string,
  now: number,
  missing: readonly string[] = [],
  when = 'The figures usually come in the evening.'
): string {
  const whose = missing.length > 0 ? ` for ${listed(missing)}` : ''
  return istDay(now) === day
    ? `${dayWords(day)} is not out yet${whose}. ${when}`
    : `The figures of ${dayWords(day)} have not come yet${whose}.`
}

/** The names of those that lack a session, where some have it; none where all lack it. */
export function lacking(day: string, held: ReadonlyArray<{ name: string; day: string | null }>) {
  const late = held.filter((each) => each.day === null || each.day < day)
  return late.length < held.length ? late.map((each) => each.name) : []
}

/** "so far, 10 sessions", or each side's own count where one has a session the other lacks. */
export function sessionsWords(fii: number, dii: number): string {
  if (fii === dii) return `so far, ${fii} ${fii === 1 ? 'session' : 'sessions'}`
  return `so far, FII ${fii} and DII ${dii} sessions`
}

export const monthAwaitedWords = (month: string): string =>
  `The figures of ${monthWords(month)} have not come yet.`

const DATE = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'UTC',
  day: 'numeric',
  month: 'short',
  year: 'numeric',
})

/** Which weights the points rest on, and what that makes them. */
export function weightsWords(index: IndexShares): string {
  if (index.weights.length === 0 || index.weights_as_of === null)
    return `How much each share weighs in ${index.label} is not known, so its points are not shown.`
  const day = DATE.format(Date.parse(`${index.weights_as_of}T00:00Z`))
  const from = index.weights_from ? ` (${index.weights_from})` : ''
  return `Weights of ${day}${from}, so the points are close, not exact.`
}
