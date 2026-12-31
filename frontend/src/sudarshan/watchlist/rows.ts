/**
 * The watchlist's live arithmetic (M8.2), kept free of React like the
 * dashboard's `live.ts`, whose rules it reuses: a watchlist row is an index
 * tile with a change in rupees beside the change in percent.
 *
 * Where a row's figures come from:
 * - **The level** is the newer of the REST snapshot and the newest tick
 *   (`indexView`), so a tick older than the read never undoes it.
 * - **The previous close** is the close before the session of the price shown
 *   (`live/sessionBase.ts`, v0.26.0), which the list works out and hands to
 *   `rowView`: Upstox's field moves on to the session's own close after it, and
 *   a row then read 0.00%. A caller that hands none (one contract's sheet in
 *   market hours) has `indexView`'s: a tick's `prev_close` whenever the tick
 *   carries one, the snapshot's (Upstox `prev_close_price`) otherwise. A frame
 *   that leaves a field out never clears it: the market-data manager keeps the
 *   last value of every field, so nothing here falls back to zero.
 * - **The direction of the last tick** is worked out tick by tick where the
 *   ticks arrive (`useFrameLines`, with `tickDirection`).
 */
import type { QuotesData } from '@/api/trading'
import type { SymbolData } from '@/lib/MarketDataManager'
import { directionOf, formatAmount } from '@/sudarshan/dashboard/format'
import {
  type FeedLine,
  feedLine,
  type IndexView,
  indexView,
  keyOf,
  STALE_MS,
} from '@/sudarshan/dashboard/live'
import type { Basis } from './v2/types'

/**
 * M8.3 N4.2: the list with one instrument put at `toIndex`, its index among the others once it
 * has landed (0 is the top, the last index the end); the same list when it would not move or is
 * not in it.
 */
export function placed<T extends { id: number }>(items: T[], itemId: number, toIndex: number): T[] {
  const from = items.findIndex((item) => item.id === itemId)
  const to = Math.min(Math.max(Math.trunc(toIndex), 0), items.length - 1)
  if (from < 0 || to === from) return items
  const next = [...items]
  const [item] = next.splice(from, 1)
  next.splice(to, 0, item)
  return next
}

/** One instrument's REST quote, and when the read that brought it was sent. */
export interface Snapshot {
  quote: QuotesData
  at: number
}

/** What a row says while the day's open is not known yet (F6). */
export const OPEN_UNKNOWN = 'Open not known yet'

/** One row as the list shows it. */
export interface RowView extends IndexView {
  /** The level less the previous close (F6: or today's open), in rupees. Null without both. */
  change: number | null
  /** The same as a percentage of what it is measured from. */
  changePercent: number | null
  /** F6: the change is from today's open and the open is not known yet. */
  openMissing: boolean
  /** F6: the words for it, or null. */
  note: string | null
}

/**
 * A row from its snapshot and its cache line in the market-data manager. The
 * change is measured from `prevClose` when the caller has worked it out (null:
 * not known, so no change), else from `indexView`'s previous close: a tick's
 * when the line holds one (a missing, zero or non-numeric one does not count),
 * and the snapshot's otherwise.
 */
export function rowView(
  snapshot: Snapshot | undefined,
  data: SymbolData | undefined,
  basis: Basis = 'close', // F6
  prevClose?: number | null
): RowView {
  const read = indexView(snapshot?.quote, snapshot?.at ?? null, data)
  const view = prevClose === undefined ? read : { ...read, prevClose }
  const { ltp } = view
  // F6: from today's open, which is the snapshot's `open` and nothing else: a missing, zero or
  // non-numeric one is not known, and the first trade the page saw is never taken for it.
  const open = snapshot?.quote.open
  const from =
    basis === 'open'
      ? typeof open === 'number' && Number.isFinite(open) && open > 0
        ? open
        : null
      : view.prevClose
  const change = ltp !== null && from !== null ? ltp - from : null
  const openMissing = basis === 'open' && from === null
  return {
    ...view,
    change,
    changePercent: change !== null && from !== null ? (change / from) * 100 : null,
    openMissing,
    note: openMissing ? OPEN_UNKNOWN : null,
  }
}

/** +12.40 or −3.05: a change in the instrument's own price, signed, no currency mark. */
export function formatChange(value: number, decimals = 2): string {
  const direction = directionOf(value, decimals)
  return `${direction === 'up' ? '+' : direction === 'down' ? '−' : ''}${formatAmount(value, decimals)}`
}

/**
 * How many decimals an exchange's prices are shown with: four on the currency
 * segments, whose tick is 0.0025, two everywhere else.
 */
export function priceDecimals(exchange: string): number {
  const venue = exchange.toUpperCase()
  return venue === 'CDS' || venue === 'BCD' ? 4 : 2
}

/**
 * Whether a row is stale: its market is open, the market-data socket is down,
 * and its level is more than `STALE_MS` old. While the socket is up a quiet
 * row is not stale: it has not traded, and the list re-reads such rows over
 * REST after a minute (`QUIET_RESYNC_MS`), so a row that never ticked is not
 * greyed under a "Real-time" line.
 */
export function rowStale(
  view: { ltp: number | null; at: number | null },
  now: number,
  marketOpen: boolean | null,
  connected: boolean
): boolean {
  if (marketOpen !== true || connected || view.ltp === null) return false
  return view.at === null || now - view.at > STALE_MS
}

/** A row with no tick for this long, its market open and the socket up, is read again over REST. */
export const QUIET_RESYNC_MS = 60_000

/**
 * The line over a set of instruments, or over one in its sheet, by the
 * socket: "Real-time" while their ticks come; "Connecting" or "Reconnecting"
 * with the figures' age while the socket is down, stale once ticks are due and
 * old; and only the age while the socket is up but nothing has traded, which
 * is not staleness (the dashboard's "no ticks due"). "Connecting" lasts the
 * first 10 seconds of the tab's wait (N16.1): a first connect that has not come
 * by then reads "Not connected to prices · figures read 10:30:05", as on the
 * books and the dashboard. Upstream's REST fallback moves figures while the
 * socket is down; those are not ticks, so the line says "Delayed" with their
 * age (the chart's `polling` line), even before the first tick of the visit,
 * and "Stale" once they stop coming too.
 */
export function statusLine({
  now,
  marketOpen,
  lastTickAt,
  lastUpdateAt,
  connected,
  fallback,
  preOpenUntil = null,
}: {
  now: number
  marketOpen: boolean | null
  lastTickAt: number | null
  lastUpdateAt: number | null
  connected: boolean
  fallback: boolean
  /** E76: NSE's open while its pre-open is under way: the line says so, as the Dashboard's does. */
  preOpenUntil?: number | null
}): FeedLine {
  return feedLine({
    now,
    marketOpen,
    lastTickAt,
    lastUpdateAt,
    ticksDue: !connected,
    connected,
    polling: fallback,
    preOpenUntil,
  })
}

export type TickDirection = 'up' | 'down'

/**
 * Which way the level moved last: up or down from the level before it. A tick
 * at the same level keeps the direction it had, as a broker's watchlist does,
 * and nothing is known until the level has moved once.
 */
export function tickDirection(
  before: number | null,
  after: number | null,
  previous: TickDirection | null
): TickDirection | null {
  if (before === null || after === null || before === after) return previous
  return after > before ? 'up' : 'down'
}

/** The segments whose symbols carry an expiry, and so a FUT or a strike and CE/PE. */
const DERIVATIVE_EXCHANGES = new Set(['NFO', 'BFO', 'MCX', 'CDS', 'BCD', 'NCDEX', 'NCO'])

const MONTHS = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']

/** OpenAlgo's derivative symbol: base, expiry DDMMMYY, then FUT or a strike and CE/PE. */
const CONTRACT = new RegExp(
  `^(.+?)(\\d{2})(${MONTHS.join('|')})(\\d{2})(?:(FUT)|(\\d+(?:\\.\\d+)?)(CE|PE))$`
)

/** A contract as a trader says it, expiry included: "NIFTY 17 NOV 25000 CE"; else the symbol. */
export function spokenContract(symbol: string, exchange: string): string {
  const parsed = DERIVATIVE_EXCHANGES.has(exchange.toUpperCase()) ? CONTRACT.exec(symbol) : null
  if (!parsed) return symbol
  const [, base, day, month, , future, strike, right] = parsed
  return `${base} ${Number(day)} ${month} ${future ? 'FUT' : `${strike} ${right}`}`
}

export function isIndex(exchange: string): boolean {
  return exchange.toUpperCase().endsWith('_INDEX')
}

/** How a row names an instrument: a title, and the line under it. */
export interface Described {
  /** NIFTY 25000 CE, BANKNIFTY FUT, RELIANCE. */
  title: string
  /** NFO · 28 Oct 2026, NSE, NSE INDEX. */
  detail: string
  /** The underlying for a contract, the symbol itself otherwise. */
  underlying: string
}

/**
 * A contract read the way a trader says it: "NIFTY 25000 CE" over
 * "NFO · 28 Oct 2026" instead of NIFTY28OCT2625000CE, which does not fit a
 * phone row and is hard to read at a glance. Anything that is not a contract
 * keeps its symbol.
 */
export function describe(symbol: string, exchange: string): Described {
  const venue = exchange.toUpperCase().replace('_', ' ')
  const parsed = DERIVATIVE_EXCHANGES.has(exchange.toUpperCase()) ? CONTRACT.exec(symbol) : null
  if (!parsed) return { title: symbol, detail: venue, underlying: symbol }
  const [, base, day, month, year, future, strike, right] = parsed
  const expiry = `${Number(day)} ${month.charAt(0)}${month.slice(1).toLowerCase()} 20${year}`
  return {
    title: future ? `${base} FUT` : `${base} ${strike} ${right}`,
    detail: `${venue} · ${expiry}`,
    underlying: base,
  }
}

/** The expiry day a contract's symbol names, as 2026-11-03; null for anything that is not a dated contract. */
export function contractDay(symbol: string, exchange: string): string | null {
  const parsed = DERIVATIVE_EXCHANGES.has(exchange.toUpperCase()) ? CONTRACT.exec(symbol) : null
  if (!parsed) return null
  const [, , day, month, year] = parsed
  const iso = `20${year}-${String(MONTHS.indexOf(month) + 1).padStart(2, '0')}-${day}`
  const date = new Date(`${iso}T00:00:00Z`)
  return Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== iso ? null : iso
}

/**
 * M8.2 TD1: the day a row's contract expired, or null while it has not (or it is not a dated
 * contract). It has once its expiry day is behind `today` (India's date, 2026-11-23), or on that day
 * itself once the master no longer lists it (`gone`: the server refused to quote it for that reason).
 * Such a row is never read or followed again: the server no longer quotes it.
 */
export function expiredOn(
  symbol: string,
  exchange: string,
  today: string,
  gone = false
): string | null {
  const day = contractDay(symbol, exchange)
  return day !== null && (day < today || (gone && day <= today)) ? day : null
}

/**
 * M8.2 (v0.17.0 review M2): what a quote read the server refused as "not listed" says. The server
 * refuses a call only when its contract list has none of the call's instruments: true of a call of
 * contracts that have expired, and of every call while the list is being replaced (the morning
 * login deletes it, then loads it again). So, as the server's own view does (`view.py`: with the
 * list absent no row is called expired), a refusal that also names an instrument that cannot have
 * expired today (a share, an index, a later contract) says the list was not there: the read
 * failed and nothing is gone. One that names only contracts on or past their day takes them as
 * gone (EXCHANGE:SYMBOL).
 */
export function refusalVerdict(
  refused: ReadonlyArray<{ symbol: string; exchange: string }>,
  today: string
): { failed: boolean; gone: string[] } {
  const listless = refused.some(
    ({ symbol, exchange }) => expiredOn(symbol, exchange, today, true) === null
  )
  if (listless) return { failed: true, gone: [] }
  return { failed: false, gone: refused.map(({ symbol, exchange }) => keyOf(symbol, exchange)) }
}

/**
 * M2: a contract refused on its own expiry day may only be missing while the contract list is
 * being replaced, so it is asked again this long after, and no more often than this.
 */
export const REASK_MS = 120_000

/** Noon in India, as milliseconds into the day there (UTC+5:30). */
const IST_OFFSET_MS = 19_800_000
const DAY_MS = 86_400_000
const NOON_MS = 43_200_000

/**
 * M2: whether a contract taken as gone is asked again: only on its own expiry day (one whose day
 * has passed has expired whatever the server says), and only until its exchange's session for the
 * day is over, after which it has expired anyway. Every exchange opens in the morning, so a market
 * known to be closed after noon in India has closed for the day; one not known yet is asked.
 */
export function reaskable(
  symbol: string,
  exchange: string,
  today: string,
  open: boolean | null,
  now: number
): boolean {
  const afternoon = (now + IST_OFFSET_MS) % DAY_MS >= NOON_MS
  return contractDay(symbol, exchange) === today && !(open === false && afternoon)
}

/** "Expired on 3 Nov 2026": what an expired row says where its price would be. */
export function expiredWords(day: string): string {
  return `Expired on ${expiredDay(day)}`
}

/** "3 Nov 2026": the day in those words, kept whole on a line of its own (review L2). */
export function expiredDay(day: string): string {
  const [year, month, date] = day.split('-').map(Number)
  const name = MONTHS[month - 1]
  return `${date} ${name.charAt(0)}${name.slice(1).toLowerCase()} ${year}`
}

/** Whether an exchange's symbols carry an expiry (M4.15 TD2: the phone chart asks too). */
export function isDerivative(exchange: string): boolean {
  return DERIVATIVE_EXCHANGES.has(exchange.toUpperCase())
}

/** M4.15 TD2: a dated contract's base, and an option's strike and side; null for anything else. */
export function contractParts(
  symbol: string,
  exchange: string
): { base: string; strike?: string; right?: 'CE' | 'PE' } | null {
  const parsed = isDerivative(exchange) ? CONTRACT.exec(symbol) : null
  if (!parsed) return null
  const [, base, , , , future, strike, right] = parsed
  return future ? { base } : { base, strike, right: right as 'CE' | 'PE' }
}

/**
 * M20.2 (v0.17.0 review L5): a contract's symbol in the parts a line may break between, base,
 * expiry, then strike and side together (or FUT): BANKNIFTY | 30DEC26 | 58500PE, so "PE" is never
 * left alone on a line. Anything else is one part.
 */
export function symbolBreaks(symbol: string, exchange: string): string[] {
  const parts = contractParts(symbol, exchange)
  if (!parts) return [symbol]
  const tail = parts.strike ? `${parts.strike}${parts.right}` : 'FUT'
  return [parts.base, symbol.slice(parts.base.length, symbol.length - tail.length), tail]
}

/** Where an instrument's options trade, for the option chain. */
const CHAIN_EXCHANGE: Record<string, string> = {
  NSE: 'NFO',
  NSE_INDEX: 'NFO',
  NFO: 'NFO',
  BSE: 'BFO',
  BSE_INDEX: 'BFO',
  BFO: 'BFO',
  MCX: 'MCX',
}

/**
 * The option chain an instrument belongs to: its underlying on the exchange
 * its options trade on. Whether that underlying has options at all is for the
 * exchange's list of underlyings to say; this only names the candidate.
 */
export function chainOf(
  symbol: string,
  exchange: string
): { exchange: string; underlying: string } | null {
  const venue = CHAIN_EXCHANGE[exchange.toUpperCase()]
  if (!venue) return null
  return { exchange: venue, underlying: describe(symbol, exchange).underlying }
}
