/**
 * NIFTY's and BANKNIFTY's own IV rank and percentile on the form (M10.2, D9): India VIX's choices
 * (vixRank.ts) on the index's own IV, and where it stands by the daily record. The rules are the alert
 * service's (sudarshan/alerts/market/kinds/iv_rank.py); the year is the Options page's (ivYear.ts), on one
 * vector file.
 */
import type { IvRankParams } from '@/api/marketAlerts'
import { formatAmount } from '@/sudarshan/dashboard/format'
import {
  type OwnDay,
  type OwnYear,
  ownDays,
  ownYear,
  RECORDED,
  workedOutWords,
} from '@/sudarshan/options/ivYear'
import type { RecordedIv } from '@/sudarshan/options/useRecordedIv'
import { MIN_SESSIONS } from '@/sudarshan/options/volContext'
import { expiryDay } from '@/sudarshan/options/words'
import type { KindPart } from './kinds'
import { placeOf, VIX_RANK, type VixRankForm } from './vixRank'

export type IvRankForm = VixRankForm

export const NOT_KEPT =
  'IV rank is kept for NIFTY and BANKNIFTY, and for India VIX (INDIAVIX). Pick one of them.'

export const isKept = (symbol: string, exchange: string): boolean =>
  RECORDED.has(symbol.toUpperCase()) && exchange.toUpperCase() === 'NSE_INDEX'

const MEANS = {
  rank: 'Rank: where its IV sits between the lowest and the highest of its last 252 sessions, 0 to 100.',
  percentile: 'Percentile: the share of its last 252 sessions with a lower IV, in percent.',
} as const

export const IV_RANK: KindPart<IvRankForm> = {
  ...VIX_RANK,
  label: 'IV rank',
  off: (symbol, exchange) => (isKept(symbol, exchange) ? undefined : NOT_KEPT),
  note: ({ what }) =>
    `${MEANS[what]} The IV is the at-the-money call's and put's, of the month-end expiry at least two sessions away, checked once a second. If it is past the level at the day's first check or as you set this, that is not told; it alerts when it comes back and crosses again.`,
}

const placed = (year: OwnYear, what: IvRankParams['what']): number | null =>
  year.place.kind === 'placed' ? (what === 'rank' ? year.place.rank : year.place.percentile) : null

/**
 * The IV (per cent) that stands at `level` today: the lowest placed at it or more, or, for a way down,
 * the highest placed at it or less. A place never falls as the IV rises, so it is found by halving.
 */
export function ivAt(
  days: readonly OwnDay[],
  before: string,
  { what, direction, level }: IvRankParams
): number | null {
  const at = (hundredths: number) => placed(ownYear(days, hundredths / 100, before), what)
  const { place } = ownYear(days, 1, before)
  if (place.kind !== 'placed' || place.rank === null) return null
  const top = Math.round(place.high * 100) + 1
  const first = (reached: (value: number) => boolean) => {
    let low = 0
    let high = top
    while (high - low > 1) {
      const middle = Math.floor((low + high) / 2)
      if (reached(at(middle) as number)) high = middle
      else low = middle
    }
    return high
  }
  return direction === 'below'
    ? (first((value) => value > level) - 1) / 100
    : first((value) => value >= level) / 100
}

/** Where the index's own IV stood at the last record, and what the level typed is today. */
export function standsWords(
  name: string,
  read: RecordedIv,
  today: string,
  own: IvRankForm
): string | null {
  if (read.state === 'reading') return null
  if (read.state === 'off')
    return `SUDARSHAN's daily record is switched off on the server, so ${name}'s own IV of the last year is not kept, and this alert cannot be set.`
  if (read.state === 'failed')
    return `${name}'s own IV of the last year could not be read just now. Save tries again.`
  const days = ownDays(read.record)
  const year = ownYear(days, days.at(-1)?.close ?? 1, today)
  const { place } = year
  if (place.kind === 'few') {
    const held = place.sessions === 1 ? '1 session' : `${place.sessions || 'no'} sessions`
    return `${name}'s own IV is kept for ${held} so far, and its place in the year needs ${MIN_SESSIONS}. Save says from when this alert can be set.`
  }
  const last = days[days.length - 1]
  // against the year before that session, or before today when that is the first of enough days
  const stood = placed(ownYear(days, last.close, last.day), own.what) ?? placed(year, own.what)
  const lead =
    `At the ${expiryDay(last.day)} ${last.workedOut ? 'close' : 'record'} its IV was ` +
    `${formatAmount(last.close)}%: ${stood === null ? 'no rank' : `${own.what} ${stood}`}, of its last ` +
    `${place.sessions} sessions (${formatAmount(place.low)}% to ${formatAmount(place.high)}%)` +
    `${workedOutWords(year)}.`
  const level = placeOf(own.level)
  const iv = level === null ? null : ivAt(days, today, { ...own, level })
  if (iv === null) return lead
  const which = own.direction === 'below' ? 'or less' : 'or more'
  return `${lead} ${own.what === 'rank' ? 'Rank' : 'Percentile'} ${level} today is ${formatAmount(iv)}% ${which}.`
}
