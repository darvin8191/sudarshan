/**
 * The dashboard's live arithmetic, kept free of React so every rule is a plain
 * function a test can call.
 *
 * Where the numbers come from:
 * - **Ticks** reach the page through `useMarketData` and the one shared
 *   `MarketDataManager` socket per tab. A cache line records whether the
 *   WebSocket wrote it or the manager's REST fallback did; only the WebSocket
 *   counts as live.
 * - **The broker's own figures** (funds, realised and unrealised P&L, the
 *   position book) are read over REST when the page opens, after every order
 *   event and every 45 seconds while a market is open. They are the source of
 *   truth: each re-read replaces whatever the ticks had moved.
 * - **Between re-reads**, unrealised P&L moves with every tick by the change in
 *   each open position's P&L from the price the position book reported to the
 *   price just ticked, priced by `positionPnlAt`, the evaluator the Positions
 *   page uses (long, short, the contract multiplier). Today's realised P&L is
 *   not touched by ticks: only a trade changes it, and a trade raises an order
 *   event that re-reads the broker.
 */
import { positionPnlAt } from '@/hooks/useLivePrice'
import type { SymbolData } from '@/lib/MarketDataManager'
import type { Position } from '@/types/trading'

/** A symbol with no tick for this long, while its market is open, is shown as stale. */
export const STALE_MS = 10_000

/** How often funds and positions are re-read from the broker while a market is open. */
export const RESYNC_MS = 45_000

/** The cache key `MarketDataManager` and `useMarketData` use. */
export const keyOf = (symbol: string, exchange: string) =>
  `${exchange.toUpperCase()}:${symbol.toUpperCase()}`

/** The newest price a cache line holds, when it arrived, and whether a tick brought it. */
export interface Price {
  ltp: number
  at: number
  /** True for a WebSocket tick, false for the manager's REST fallback poll. */
  live: boolean
}

/** The price in a cache line, or null when it holds none worth showing. */
export function priceOf(data: SymbolData | undefined): Price | null {
  if (!data || data.lastUpdate === undefined) return null
  const ltp = data.data.ltp
  if (typeof ltp !== 'number' || !Number.isFinite(ltp) || ltp <= 0) return null
  return { ltp, at: data.lastUpdate, live: data.updateSource === 'websocket' }
}

/** The position book as read at `at`, when the request went out. */
export interface PositionsSnapshot {
  positions: Position[]
  at: number
}

/** Positions still held: a quantity that is present and not zero. */
export function openPositions(positions: Position[]): Position[] {
  return positions.filter((position) => Number(position.quantity) !== 0)
}

export interface LiveMove {
  /** Unrealised P&L made or lost since the snapshot, at prices that arrived after it. */
  delta: number
  /** How many positions are open in the snapshot. */
  open: number
  /** The newest WebSocket tick for any open position, or null when none has come. */
  lastTickAt: number | null
}

/**
 * How far the open positions have moved since the broker last reported them.
 *
 * For each open position, a price newer than the snapshot is compared with the
 * price the position book carried: the difference in `positionPnlAt` between
 * the two is what the position has made or lost since. Summed over positions
 * this is exact for longs and shorts alike, and it leaves the broker's own
 * unrealised figure as the starting point, however the broker computes it
 * (from the average price, or from yesterday's close for a carried position).
 *
 * A position the evaluator cannot price (no average price, as upstream) or one
 * whose snapshot price is missing does not move until the next re-read.
 */
export function liveMove(
  snapshot: PositionsSnapshot | null,
  prices: Map<string, SymbolData>
): LiveMove {
  if (!snapshot) return { delta: 0, open: 0, lastTickAt: null }
  let delta = 0
  let lastTickAt: number | null = null
  const held = openPositions(snapshot.positions)
  for (const position of held) {
    const price = priceOf(prices.get(keyOf(position.symbol, position.exchange)))
    if (!price) continue
    if (price.live && (lastTickAt === null || price.at > lastTickAt)) lastTickAt = price.at
    if (price.at <= snapshot.at) continue
    const reported = Number(position.ltp)
    if (!(reported > 0)) continue
    const now = positionPnlAt(position, price.ltp)
    const then = positionPnlAt(position, reported)
    if (now && then) delta += now.pnl - then.pnl
  }
  return { delta, open: held.length, lastTickAt }
}

/** One open position as the P&L card lists it (SUDARSHAN M3.3, D4). */
export interface PositionRow {
  key: string
  symbol: string
  exchange: string
  product: string
  /** Signed: above zero long, below zero short. */
  quantity: number
  /** The broker's figure, moved by every tick newer than the read; null when it sent none. */
  pnl: number | null
  /** A WebSocket tick newer than the read moved it; otherwise it is the broker's as read. */
  ticking: boolean
}

/**
 * The open positions as rows: each one's P&L is the broker's, moved by the change in its
 * `positionPnlAt` from the price the book carried to a price that arrived after it (the same move
 * `liveMove` adds to the total). Largest P&L either way first, then by symbol; a position with no
 * figure last. No read and no subscription of its own: the card's ticks are the prices.
 */
export function positionRows(
  snapshot: PositionsSnapshot | null,
  prices: Map<string, SymbolData>
): PositionRow[] {
  if (!snapshot) return []
  const rows = openPositions(snapshot.positions).map((position): PositionRow => {
    const base =
      typeof position.pnl === 'number' || typeof position.pnl === 'string'
        ? Number(position.pnl)
        : Number.NaN
    let pnl = Number.isFinite(base) ? base : null
    let ticking = false
    const price = priceOf(prices.get(keyOf(position.symbol, position.exchange)))
    const reported = Number(position.ltp)
    if (pnl !== null && price && price.at > snapshot.at && reported > 0) {
      const now = positionPnlAt(position, price.ltp)
      const then = positionPnlAt(position, reported)
      if (now && then) {
        pnl += now.pnl - then.pnl
        ticking = price.live
      }
    }
    return {
      key: `${keyOf(position.symbol, position.exchange)}:${position.product}`,
      symbol: position.symbol,
      exchange: position.exchange,
      product: position.product,
      quantity: Number(position.quantity),
      pnl,
      ticking,
    }
  })
  return rows.sort(
    (a, b) =>
      (b.pnl === null ? -1 : Math.abs(b.pnl)) - (a.pnl === null ? -1 : Math.abs(a.pnl)) ||
      a.symbol.localeCompare(b.symbol)
  )
}

/** One index as the strip shows it. */
export interface IndexView {
  /** The level shown: the newest of the snapshot and the ticks. */
  ltp: number | null
  /**
   * The previous session's close: a tick's `prev_close` whenever the cache line
   * holds one (Upstox ticks carry it in every mode, M11.3), the snapshot's
   * otherwise.
   */
  prevClose: number | null
  /** When the level shown was last confirmed. */
  at: number | null
  /** Whether a WebSocket tick brought the level shown. */
  live: boolean
}

/** A previous close worth measuring a change from: a finite number above zero. */
function closeOf(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : null
}

/**
 * v0.25.0: a previous close a tile can measure the day's change from: a finite figure above zero
 * that is not the level shown. A read after the close can carry 0 there, and a feed the session's
 * own close before the open and after the close: neither measures a change, and taken as one it
 * wiped INDIA VIX's change line after the close (14 Dec).
 */
export function usableClose(value: unknown, ltp: number | null): number | null {
  const close = closeOf(value)
  return close !== null && close !== ltp ? close : null
}

/**
 * v0.25.0: the close the last session's change is measured from, from daily candles that end
 * yesterday (`loadDailyBars`): once today's session has opened, the last close before today;
 * before it, and on a day that does not trade, the session shown is the last one before today,
 * so the close before that one. Null when the candles do not reach back so far.
 */
export function lastSessionBase(
  bars: ReadonlyArray<{ day: string; close: number | null }>,
  today: string,
  todayOpened: boolean
): number | null {
  const closes = bars
    .filter((bar) => bar.day < today && closeOf(bar.close) !== null)
    .sort((a, b) => (a.day < b.day ? -1 : a.day > b.day ? 1 : 0))
  return (todayOpened ? closes.at(-1) : closes.at(-2))?.close ?? null
}

/**
 * Merge an index's REST snapshot with its ticks: whichever is newer gives the
 * level. The previous close is a tick's `prev_close` whenever the cache line
 * holds one, however old, since it is the same figure all session and Upstox
 * ticks carry it in every mode (M11.3); the snapshot's otherwise. A missing,
 * zero or non-numeric one never counts, so a change is never measured from zero.
 */
export function indexView(
  snapshot: { ltp: number; prev_close: number } | undefined,
  snapshotAt: number | null,
  data: SymbolData | undefined
): IndexView {
  const prevClose = closeOf(data?.data.prev_close) ?? closeOf(snapshot?.prev_close)
  const price = priceOf(data)
  if (price && (snapshotAt === null || price.at >= snapshotAt)) {
    return { ltp: price.ltp, prevClose, at: price.at, live: price.live }
  }
  if (snapshot && snapshot.ltp > 0) {
    return { ltp: snapshot.ltp, prevClose, at: snapshotAt, live: false }
  }
  return { ltp: null, prevClose, at: null, live: false }
}

/**
 * Stale: the market is known to be open and the level shown is more than
 * `STALE_MS` old, unless a tick brought it and the feed is still delivering
 * the strip's other ticks (`feedTickAt`, the newest of them): an index that has
 * not moved can go quiet for a while on a feed that is fine. A level only the
 * REST read gave, or any level once the whole feed has gone quiet, is stale. A
 * closed or unknown market makes nothing stale, because then no tick is due.
 */
export function isStale(
  view: IndexView,
  now: number,
  marketOpen: boolean | null,
  feedTickAt: number | null
): boolean {
  if (marketOpen !== true || view.ltp === null) return false
  if (view.at !== null && now - view.at <= STALE_MS) return false
  const feedAlive = feedTickAt !== null && now - feedTickAt <= STALE_MS
  return !(view.live && feedAlive)
}

/** Open, closed, or not known (the timings are loading, failed, or were read on an earlier day). */
export type MarketOpen = (exchange: string) => boolean | null

/** Open if any is open, closed if all are known closed, otherwise not known. */
export function anyOpen(states: Array<boolean | null>): boolean | null {
  if (states.some((state) => state === true)) return true
  if (states.length > 0 && states.every((state) => state === false)) return false
  return null
}

/** The calendar date in India, as YYYY-MM-DD. */
export function istDay(at: number): string {
  return new Date(at + 5.5 * 3_600_000).toISOString().slice(0, 10)
}

/**
 * N16.1 (decision O3): how long a first connect to prices may take while the line says
 * "Connecting". Past it, with no tick come to the screen, the line says it is not connected to
 * prices, with the time its figures were read, and the figures are greyed.
 */
export const FIRST_CONNECT_MS = 10_000

/** When this tab's screens began waiting for their price socket; null while it is up. */
let socketDownSince: number | null = null

/**
 * N16.1: one wait for the whole tab, kept from what its screens say of their socket (every screen
 * of a tab shares one), so the books, the dashboard card and the watchlist change their words in
 * the same second. A line made while the socket is up ends the wait, and so does a hidden page
 * (its socket is paused, so nothing is due, and the wait starts again when it wakes); the first
 * line made while it is down starts it. A clock that goes back starts it again.
 */
export function socketWait(connected: boolean, at: number = Date.now()): number | null {
  const hidden = typeof document !== 'undefined' && document.visibilityState === 'hidden'
  if (connected || hidden) socketDownSince = null
  else if (socketDownSince === null || at < socketDownSince) socketDownSince = at
  return socketDownSince
}

/**
 * When the tab's wait stops being a first connect's 10 s and "Connecting" turns into "not
 * connected", or null while nothing is waited for: a screen that re-reads its line only on events
 * (a chart's marker) sets a timer for it. Reads the wait and never starts or ends it.
 */
export function firstConnectDue(): number | null {
  return socketDownSince === null ? null : socketDownSince + FIRST_CONNECT_MS
}

/** What the live line beside a figure says. Each kind is a word as well as a mark. */
export type FeedLine =
  | { kind: 'live' }
  | { kind: 'delayed'; at: number; stale: boolean }
  /**
   * The socket is down and a quote request every few seconds is filling in:
   * "Delayed", with the age of the last answer. Only a screen that runs such a
   * fallback (the chart) says so; the others never pass `polling`.
   */
  | { kind: 'polling'; at: number; stale: boolean }
  /**
   * The socket is not up: on first load, after the phone wakes, or while the feed is down.
   * `unreached` (N16.1): no tick has come to the screen and no connection in `FIRST_CONNECT_MS`
   * of waiting, so it is not "Connecting" any more but not connected to prices, its figures
   * greyed (`stale`) and `at` the time they were read.
   */
  | { kind: 'connecting'; at: number | null; stale: boolean; again: boolean; unreached?: true }
  /** Prices are due and none has come yet: the first moments of a visit. */
  | { kind: 'waiting' }
  /**
   * Nothing on the screen is held, so no price is coming and nothing can be
   * late: no line at all. "Waiting for prices" there would never end.
   */
  | { kind: 'idle' }
  /**
   * The market is shut. `stoppedAt` (epoch ms): this contract itself has
   * stopped trading (an expiring index contract at 15:30 on its expiry day
   * from 7 Dec 2026, review M3), whatever the exchange's hours say.
   * `closingAt` (epoch ms, v0.25.0): the price shown is an index's closing
   * value, which NSE sends after the cash close, and this is when it came.
   * `preOpenUntil` (epoch ms, v0.25.0): the cash market's pre-open is under
   * way, and the market opens then.
   */
  | { kind: 'closed'; stoppedAt?: number; closingAt?: number; preOpenUntil?: number }

/**
 * The live line for a set of instruments: "Live" only while WebSocket ticks
 * are arriving, never on the strength of a REST answer. While the socket is
 * down and ticks are due it says it is (re)connecting, or delayed when a quote
 * request is filling in, and how old the figures are; otherwise it gives their
 * age. Any of those is called stale when the market is known to be open, ticks
 * are due, and nothing has come for `STALE_MS` (or the screen's `staleMs`).
 * A first connect that has not come in `FIRST_CONNECT_MS` (N16.1) is not
 * "Connecting" for good: the line says the screen is not connected to prices,
 * with the time its figures were read, and calls them stale whether or not the
 * market's hours are known.
 */
export function feedLine({
  now,
  marketOpen,
  lastTickAt,
  lastUpdateAt,
  ticksDue = true,
  held = true,
  connected,
  waitingSince,
  polling = false,
  staleMs = STALE_MS,
  preOpenUntil = null,
}: {
  now: number
  marketOpen: boolean | null
  lastTickAt: number | null
  lastUpdateAt: number | null
  /** False when nothing is held, so nothing should tick and nothing can go stale. */
  ticksDue?: boolean
  /**
   * False when nothing on the screen is held (no open position, no holding):
   * with no figure known the line is `idle`, never a wait for prices that are
   * not coming. A screen that holds things but lets them go quiet (the
   * watchlist, through `ticksDue`) still waits for its first price.
   */
  held?: boolean
  /**
   * Whether the market-data socket is up and signed in. Left out: taken as up, and the tab's
   * wait for its socket (`socketWait`) is left alone.
   */
  connected?: boolean
  /**
   * N16.1: since when the screen has waited for its socket, or null when that is not known (so
   * the line says "Connecting" however long). Left out: the tab's own wait, kept by `socketWait`
   * from every line that says whether the socket is up.
   */
  waitingSince?: number | null
  /**
   * Whether a quote request every few seconds is standing in for the socket
   * while it is down. With an answer in hand the line says "Delayed" and its
   * age rather than "Reconnecting".
   */
  polling?: boolean
  /**
   * How long without a tick, in market hours, before the figures are stale.
   * The dashboard's own `STALE_MS` unless a screen knows its instrument better
   * (a chart of a thinly traded stock goes quiet for longer than an index).
   */
  staleMs?: number
  /**
   * v0.25.0: NSE's open (epoch ms) while its pre-open is under way, from the day's facts
   * (`marketPhase.preOpenUntil`): a shut market is then said as the pre-open.
   */
  preOpenUntil?: number | null
}): FeedLine {
  const since =
    waitingSince !== undefined
      ? waitingSince
      : connected === undefined
        ? null
        : socketWait(connected)
  if (marketOpen === false)
    return preOpenUntil ? { kind: 'closed', preOpenUntil } : { kind: 'closed' }
  const old = (at: number | null) =>
    ticksDue && marketOpen === true && (at === null || now - at > staleMs)
  if (ticksDue && connected === false) {
    if (polling && lastUpdateAt !== null)
      return { kind: 'polling', at: lastUpdateAt, stale: old(lastUpdateAt) }
    if (lastTickAt === null && since !== null && now - since > FIRST_CONNECT_MS)
      return { kind: 'connecting', at: lastUpdateAt, stale: true, again: false, unreached: true }
    return {
      kind: 'connecting',
      at: lastUpdateAt,
      stale: old(lastUpdateAt),
      again: lastTickAt !== null,
    }
  }
  if (lastTickAt !== null && now - lastTickAt <= staleMs) return { kind: 'live' }
  if (lastUpdateAt !== null) return { kind: 'delayed', at: lastUpdateAt, stale: old(lastUpdateAt) }
  return held ? { kind: 'waiting' } : { kind: 'idle' }
}

/**
 * Whether two lines say the same thing apart from the age they show, which
 * moves every second: what a screen re-renders on, or a marker announces.
 */
export function sameFeedState(a: FeedLine, b: FeedLine): boolean {
  if (a.kind !== b.kind) return false
  const stale = (line: FeedLine) => ('stale' in line ? line.stale : false)
  const again = (line: FeedLine) => (line.kind === 'connecting' ? line.again : false)
  const unreached = (line: FeedLine) => line.kind === 'connecting' && line.unreached === true
  // A closed line says why, and a closing value says when it came: either changing is news.
  const note = (line: FeedLine) =>
    line.kind === 'closed'
      ? `${line.stoppedAt ?? ''}:${line.closingAt ?? ''}:${line.preOpenUntil ?? ''}`
      : ''
  return (
    stale(a) === stale(b) &&
    again(a) === again(b) &&
    unreached(a) === unreached(b) &&
    note(a) === note(b)
  )
}

/** The latest of some moments, or null when none of them is known. */
export function latest(...moments: Array<number | null | undefined>): number | null {
  let newest: number | null = null
  for (const moment of moments) {
    if (typeof moment === 'number' && (newest === null || moment > newest)) newest = moment
  }
  return newest
}

/** "4s ago", "3m ago", "2h ago". */
export function ago(ms: number): string {
  const seconds = Math.max(0, Math.round(ms / 1000))
  if (seconds < 60) return `${seconds}s ago`
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  return `${Math.round(minutes / 60)}h ago`
}
