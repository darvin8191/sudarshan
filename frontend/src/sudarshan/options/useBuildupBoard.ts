/**
 * The build-up board's data (M11.11, N6.3): the futures it follows, their ticks, yesterday's open
 * interest, and how fresh it all is.
 *
 * Ticks. Every future on the list streams in Quote mode over the tab's one shared socket
 * (`useFrameLines`: drawn once a frame, subscribed by difference, let go on leaving). The price
 * change is measured from the tick's previous close and the open interest is the tick's. The list
 * comes capped from the server (`sudarshan/options/futures.py`) and is cut again here, so the
 * board never follows more than `BOARD_CAP` contracts on the pooled connection.
 *
 * Reads, each once per event and never on a timer: the list when the board opens and on a new day
 * in India (the master and the calendar, not market data); yesterday's record when the board
 * opens and after the socket signs in again. Prices are never read over REST here.
 *
 * Yesterday's open interest is SUDARSHAN's own daily record and nothing else: the screener's
 * `oi_record` (N6.1), the futures' closing open interest of the session before today. It is used
 * only when it is the record of the trading session before today; an older one would measure a
 * change over several days and call it today's. With the record not kept on the server (the
 * record and the screener both off) the board shows prices and open interest with no state.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import type { SymbolData } from '@/lib/MarketDataManager'
import { type FeedLine, istDay, keyOf, priceOf } from '@/sudarshan/dashboard/live'
import { type FeedState, useFrameLines } from '@/sudarshan/live/useFrameLines'
import { statusLine, type TickDirection } from '@/sudarshan/watchlist/rows'
import {
  type BoardFuture,
  type FuturesAnswer,
  type OiRecordRead,
  type ReadState,
  readFutures,
  readOiRecord,
} from './api'
import { type BuildupState, buildupState, changePct } from './buildup'

/** The most contracts the board follows at once: what the watchlist already follows on one phone. */
export const BOARD_CAP = 250

export type RecordReader = (signal: AbortSignal) => Promise<OiRecordRead>

/**
 * What is known of the last session's open interest. `yesterday` says whether the session named
 * (the record's, or the one missing) is the calendar day before today in India: only then may the
 * words say "yesterday". On a Monday the session before is Friday's, and they name it.
 */
export type RecordState =
  | { kind: 'reading' }
  /** In use: the session it is of (YYYYMMDD) and when its newest figure came in. */
  | { kind: 'ok'; session: number; at: number | null; yesterday: boolean }
  /** Not kept on this server, or nothing recorded yet; `expected` when the server named it. */
  | { kind: 'off'; expected: number | null; yesterday: boolean }
  /** The session before today was not recorded; `expected` is that session. */
  | { kind: 'missed'; expected: number | null; yesterday: boolean }
  | { kind: 'failed' }

export interface BoardRow {
  /** EXCHANGE:SYMBOL, the market-data cache key. */
  key: string
  symbol: string
  exchange: string
  underlying: string
  /** ISO day. */
  expiry: string
  index: boolean
  /** The tie-break of the sort. */
  name: string
  ltp: number | null
  changePct: number | null
  oi: number | null
  /** Yesterday's closing open interest; null when the record has none for this contract. */
  prevOi: number | null
  oiChangePct: number | null
  state: BuildupState
  /**
   * The record is in use and has no figure for this contract, so no state is named. Why is not
   * known here (listed since, a contract not followed at that close, the feed's quota), so the
   * board never guesses one.
   */
  noFigure: boolean
}

export interface Board {
  list: {
    state: ReadState | 'reading'
    words: string | null
    leftOut: number
    /** Futures whose earlier contract stopped today (the next contract has no record yet). */
    rolled: number
  }
  rows: BoardRow[]
  record: RecordState
  line: FeedLine
  feed: FeedState
  lines: ReadonlyMap<string, SymbolData>
  directions: ReadonlyMap<string, TickDirection>
  /** Read the list and the record again (the page's Try again). */
  refresh: () => void
}

const positive = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : null
const count = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null

/** 20261204 as "2026-12-04". */
const isoOf = (session: number) =>
  `${Math.floor(session / 10_000)}-${String(Math.floor(session / 100) % 100).padStart(2, '0')}-${String(session % 100).padStart(2, '0')}`

/** The ISO day before `today` (India keeps no summer time, so a day is always 24 hours). */
const dayBefore = (today: string) =>
  new Date(Date.parse(`${today}T00:00:00Z`) - 86_400_000).toISOString().slice(0, 10)

/**
 * What a read of the record lets the board use: its state, and the last session's figure by
 * contract. `today` is the ISO day in India.
 */
export function recordOf(
  read: OiRecordRead | null,
  today: string
): {
  state: RecordState
  prevOi: ReadonlyMap<string, number>
} {
  const none: ReadonlyMap<string, number> = new Map()
  const isYesterday = (session: number | null) =>
    session !== null && isoOf(session) === dayBefore(today)
  if (read === null) return { state: { kind: 'reading' }, prevOi: none }
  if (read.state === 'off')
    return { state: { kind: 'off', expected: null, yesterday: false }, prevOi: none }
  if (read.state === 'failed') return { state: { kind: 'failed' }, prevOi: none }
  const { session, expected, rows } = read.record
  const named = { expected, yesterday: isYesterday(expected) }
  if (session === null) return { state: { kind: 'off', ...named }, prevOi: none }
  // B2: only the session before today counts. An older record is never measured from.
  if (expected === null || session !== expected)
    return { state: { kind: 'missed', ...named }, prevOi: none }
  const prevOi = new Map<string, number>()
  let at: number | null = null
  for (const row of rows) {
    const oi = count(row.oi)
    if (oi === null) continue
    prevOi.set(keyOf(row.symbol, row.exchange), oi)
    if (typeof row.at === 'number' && (at === null || row.at > at)) at = row.at
  }
  return { state: { kind: 'ok', session, at, yesterday: isYesterday(session) }, prevOi }
}

/** One row a future: the tick's figures against the previous close and yesterday's record. */
export function boardRows(
  futures: readonly BoardFuture[],
  lines: ReadonlyMap<string, SymbolData>,
  prevOi: ReadonlyMap<string, number>,
  recordInUse: boolean
): BoardRow[] {
  return futures.map((future) => {
    const key = keyOf(future.symbol, future.exchange)
    const line = lines.get(key)
    const ltp = priceOf(line)?.ltp ?? null
    const close = positive(line?.data.prev_close) ?? positive(line?.data.close)
    const oi = count(line?.data.oi)
    const before = prevOi.get(key) ?? null
    return {
      key,
      symbol: future.symbol,
      exchange: future.exchange,
      underlying: future.underlying,
      expiry: future.expiry,
      index: future.index,
      name: `${future.underlying} ${future.exchange}`,
      ltp,
      changePct: changePct(ltp, close),
      oi,
      prevOi: before,
      oiChangePct: changePct(oi, before),
      state: buildupState(ltp, close, oi, before),
      noFigure: recordInUse && before === null,
    }
  })
}

export function useBuildupBoard({
  marketOpen,
  now,
  enabled = true,
  record = readOiRecord,
}: {
  /** Whether the futures' market is open, or null while that is not known. */
  marketOpen: boolean | null
  now: number
  enabled?: boolean
  /** Reads the last session's open interest: the screener's `oi_record` unless a test says. */
  record?: RecordReader
}): Board {
  const day = istDay(now)
  const [again, setAgain] = useState(0)

  // -- the list: on opening, on a new day in India, on Try again ---------------------------
  const [listed, setListed] = useState<{ key: string; answer: FuturesAnswer } | null>(null)
  const listKey = `${day}:${again}`
  useEffect(() => {
    if (!enabled) return
    const stop = new AbortController()
    readFutures(stop.signal)
      .then((answer) => setListed({ key: listKey, answer }))
      .catch(() => {
        /* cancelled: the board has gone, or another read took its place */
      })
    return () => stop.abort()
  }, [enabled, listKey])
  const answer = listed?.answer ?? null
  const futures = useMemo(() => (answer?.futures ?? []).slice(0, BOARD_CAP), [answer])
  const leftOut = (answer?.left_out ?? 0) + Math.max(0, (answer?.futures.length ?? 0) - BOARD_CAP)

  // -- the ticks -----------------------------------------------------------------------------
  const { lines, directions, feed } = useFrameLines({
    instruments: futures,
    mode: 'Quote',
    enabled,
  })

  // -- yesterday's record: on opening, on Try again, after a reconnect; never on a timer -----
  // The socket's first sign-in (0 to 1) is no reconnect: only a later one reads again.
  const reconnects = Math.max(feed.epoch, 1)
  const [read, setRead] = useState<OiRecordRead | null>(null)
  // biome-ignore lint/correctness/useExhaustiveDependencies: `reconnects`, `day` and `again` are the triggers
  useEffect(() => {
    if (!enabled) return
    const stop = new AbortController()
    record(stop.signal)
      .then((got) => {
        if (!stop.signal.aborted) setRead(got)
      })
      .catch(() => {
        if (!stop.signal.aborted) setRead({ state: 'failed' })
      })
    return () => stop.abort()
  }, [enabled, record, reconnects, day, again])
  const held = useMemo(() => recordOf(read, day), [read, day])

  const rows = useMemo(
    () => boardRows(futures, lines, held.prevOi, held.state.kind === 'ok'),
    [futures, lines, held]
  )

  let lastTickAt: number | null = null
  let lastUpdateAt: number | null = null
  for (const each of lines.values()) {
    if (each.lastUpdate === undefined) continue
    if (lastUpdateAt === null || each.lastUpdate > lastUpdateAt) lastUpdateAt = each.lastUpdate
    if (each.updateSource === 'websocket' && (lastTickAt === null || each.lastUpdate > lastTickAt))
      lastTickAt = each.lastUpdate
  }
  const line = statusLine({
    now,
    marketOpen,
    lastTickAt,
    lastUpdateAt,
    connected: feed.connected,
    fallback: feed.fallback,
  })

  return {
    list: {
      state: answer?.state ?? 'reading',
      words: answer?.words ?? null,
      leftOut,
      rolled: futures.filter((each) => each.rolled === true).length,
    },
    rows,
    record: held.state,
    line,
    feed,
    lines,
    directions,
    refresh: useCallback(() => setAgain((before) => before + 1), []),
  }
}
