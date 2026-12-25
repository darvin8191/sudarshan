/** The figures and sentences of Market today (D24), as plain functions. */
import { formatAmount, formatNumber, formatRupees } from '@/sudarshan/dashboard/format'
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

const HOUR = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Kolkata',
  day: '2-digit',
  hour: '2-digit',
  hourCycle: 'h23',
})

/**
 * Why the newest session is not on the page yet: its figures come in the evening, and until its
 * midnight that is all there is to say; later, that they have not come.
 */
export function awaitedWords(day: string, now: number): string {
  const evening =
    HOUR.formatToParts(now).find((part) => part.type === 'day')?.value === day.slice(8)
  return evening
    ? `${dayWords(day)} is not out yet. The figures usually come in the evening.`
    : `The figures of ${dayWords(day)} have not come yet.`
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
