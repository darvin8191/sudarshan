// SUDARSHAN M4.19 (D17): order flow's figures and states in the owner's words. Pure. Volumes are the
// exchange's own units (shares), grouped as the rest of the app; every time is India's.
import { describe } from '@/sudarshan/books/cards/format'
import { formatNumber } from '@/sudarshan/dashboard/format'
import { type FeedLine, STALE_MS } from '@/sudarshan/dashboard/live'
import type { Day } from './day'
import type { Room } from './live'
import type { FlowState, Gap, Instrument, ListItem } from './types'

/** Said on the page in one line: what these figures are worked out from. */
export const SOURCE_LINE = "From Upstox's prices, several a second, not from every trade."

const IST = { timeZone: 'Asia/Kolkata', hourCycle: 'h23' } as const
const MINUTE = new Intl.DateTimeFormat('en-IN', { ...IST, hour: '2-digit', minute: '2-digit' })
const SECOND = new Intl.DateTimeFormat('en-IN', {
  ...IST,
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
})
const WEEKDAY = new Intl.DateTimeFormat('en-IN', { ...IST, weekday: 'short' })
const DATE = new Intl.DateTimeFormat('en-IN', {
  ...IST,
  weekday: 'short',
  day: 'numeric',
  month: 'short',
})
const SHORT_DATE = new Intl.DateTimeFormat('en-IN', { ...IST, day: 'numeric', month: 'short' })
const YMD = new Intl.DateTimeFormat('en-CA', { ...IST })

export const minuteWords = (ms: number) => MINUTE.format(ms)
export const secondWords = (ms: number) => SECOND.format(ms)
const noon = (day: string) => Date.parse(`${day}T12:00:00+05:30`)
/** "Tue, 22 Dec" from "2026-12-22", and "22 Dec" where there is little room. */
export const dateWords = (day: string) => DATE.format(noon(day))
export const shortDate = (day: string) => SHORT_DATE.format(noon(day))

export const units = (value: number) =>
  formatNumber(Math.round(Math.abs(value)), { maximumFractionDigits: 0 })

/** "+3,240", "−310", "0". */
export function signedWords(value: number): string {
  const whole = Math.round(value)
  return whole === 0 ? '0' : `${whole > 0 ? '+' : '−'}${units(whole)}`
}

export type Side = 'buyers' | 'sellers' | 'even'
export const sideOf = (delta: number): Side =>
  Math.round(delta) > 0 ? 'buyers' : Math.round(delta) < 0 ? 'sellers' : 'even'

/** "Buyers ahead by 12,400". */
export function aheadWords(delta: number): string {
  const side = sideOf(delta)
  if (side === 'even') return 'Buyers and sellers even'
  return `${side === 'buyers' ? 'Buyers' : 'Sellers'} ahead by ${units(delta)}`
}

/** A price with the decimals of its tick: 25,198.6, and 512.35. */
export function priceWords(value: number, tick: number | null): string {
  const decimals = tick === null || tick <= 0 ? 2 : (String(tick).split('.')[1]?.length ?? 0)
  return formatNumber(value, {
    minimumFractionDigits: Math.min(2, decimals),
    maximumFractionDigits: 2,
  })
}

/** An instrument by the books' own words: "NIFTY FUT", "Expires 29 Dec"; "SBIN", "NSE". */
export function nameOf(instrument: Instrument): { title: string; detail: string } {
  if (instrument.symbol === null) return { title: `${instrument.id} FUT`, detail: 'nearest expiry' }
  const { title } = describe(instrument.symbol, instrument.exchange)
  if (instrument.expiry === null) return { title, detail: instrument.exchange }
  return { title, detail: `Expires ${shortDate(instrument.expiry)}` }
}

/** "09:46 to 09:50". */
export const gapTimes = (gap: Gap) => `${minuteWords(gap.from_ms)} to ${minuteWords(gap.to_ms)}`

const GAP_WHY: Record<Gap['why'], string> = {
  restart: 'the order flow service was restarted',
  feed: 'the price feed was not connected to Upstox',
  let_go: 'it was not in the list',
}
/** "Not seen 09:46 to 09:50: 63,115 traded while the price feed was not connected to Upstox." */
export function gapWords(gap: Gap): string {
  return `Not seen ${gapTimes(gap)}: ${units(gap.volume)} traded while ${GAP_WHY[gap.why]}.`
}

/** When its session begins: "Opens 09:15", or "Opens Thu 09:15" on another day. */
export function opensWords(at: number, now: number): string {
  const sameDay = YMD.format(at) === YMD.format(now)
  return `Opens ${sameDay ? '' : `${WEEKDAY.format(at)} `}${minuteWords(at)}`
}

/** How fresh the figures are: "Real-time" only while prices come (the app's own rule and words). */
export function feedLine(day: Day, room: Room, now: number): FeedLine {
  const at = day.at_ms === null ? null : day.at_ms - day.offset
  switch (day.state) {
    case 'before':
    case 'closed':
      return { kind: 'closed' }
    case 'expired':
    case 'unknown':
    case 'refused':
      return { kind: 'idle' }
  }
  if (room !== 'joined' || day.state === 'no_feed') {
    const again = room === 'out' || day.state === 'no_feed'
    return { kind: 'connecting', at, stale: at === null || now - at > STALE_MS, again }
  }
  if (day.state === 'waiting' || at === null) return { kind: 'waiting' }
  return now - at > STALE_MS ? { kind: 'delayed', at, stale: true } : { kind: 'live' }
}

/** What stands in the way, in one or two sentences; null while the figures speak for themselves. */
export function stateWords(state: FlowState): string | null {
  switch (state) {
    case 'no_feed':
      return 'The price feed has no connection to Upstox. What trades until it is back is counted as not seen.'
    case 'refused':
      return 'The price feed would not take this instrument, so nothing is counted. The System page shows whether the feed is well.'
    case 'expired':
      return 'This contract has expired. Its days stay here; take it out of the list when you do not need them.'
    case 'unknown':
      return "This instrument is not in today's list of instruments, so nothing is counted. The list is read again each morning."
    default:
      return null
  }
}

/** What an empty chart says. */
export function emptyWords(day: Day): string {
  if (day.day !== day.today) return 'Nothing was counted on this day.'
  switch (day.state) {
    case 'before':
      return day.session
        ? `Counting begins at ${minuteWords(day.session.start_ms)}.`
        : 'Counting begins with the session.'
    case 'closed':
      return 'Nothing was counted today.'
    case 'waiting':
      return 'Waiting for the first price of the day.'
    case 'counting':
      return 'Counting has begun. The first bar comes with the next trade.'
    default:
      return 'Nothing is counted now.'
  }
}

/** The short mark on a chip of an instrument that is not counted. */
export const CHIP_STATE: Partial<Record<FlowState, string>> = {
  expired: 'Expired',
  unknown: 'Not found',
  refused: 'Not followed',
}

/** The listed instrument a link names, by its own name (a near future also by its contract's). */
export function listedAs(
  items: readonly ListItem[],
  symbol: string,
  exchange: string
): ListItem | undefined {
  return items.find((item) => item.symbol === symbol && item.exchange === exchange)
}
