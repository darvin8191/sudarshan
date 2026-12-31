import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { WatchlistItem } from '@/api/watchlist'
import type { SymbolData } from '@/lib/MarketDataManager'
import { useNow } from '@/sudarshan/dashboard/hooks'
import {
  anyOpen,
  type FeedLine,
  istDay,
  keyOf,
  latest,
  type MarketOpen,
  priceOf,
} from '@/sudarshan/dashboard/live'
import { type DayFacts, openedToday, preOpenUntil } from '@/sudarshan/dashboard/marketPhase'
import { listChangeWords } from '@/sudarshan/live/changeWords'
import { baseShown, type ShownBase, sessionBases } from '@/sudarshan/live/sessionBase'
import { useBaseReads } from '@/sudarshan/live/useBaseReads'
import { type FeedState, useFrameLines } from '@/sudarshan/live/useFrameLines'
import { figureNumber } from './figures'
import { type FollowRow, followPlan, instrumentOf, rowFollowed } from './follow'
import {
  expiredOn,
  isIndex,
  QUIET_RESYNC_MS,
  REASK_MS,
  type RowView,
  reaskable,
  rowStale,
  rowView,
  type Snapshot,
  statusLine,
  type TickDirection,
} from './rows'
import type { RowDaily } from './useDailyFigures'
import { useFollowWindow } from './useFollowWindow'
import { type SnapshotStatus, useQuoteSnapshot } from './useQuoteSnapshot'
import type { Basis } from './v2/types'

/** A quiet row whose quote was read this recently is left out of its re-sync. */
const QUIET_FRESH_MS = 5_000

/** The exchanges whose opening and closing read the snapshot again, the same for every list. */
const MAIN_EXCHANGES = ['NSE', 'BSE', 'NFO', 'BFO', 'MCX', 'CDS']

/** One instrument of the open list, as it stands this frame. */
export interface LiveRow {
  item: WatchlistItem
  /** EXCHANGE:SYMBOL, the market-data cache key. */
  key: string
  view: RowView
  /** The direction of its last tick, once it has moved. */
  direction: TickDirection | null
  /** Its market is open, the socket is down and its level has stopped arriving. */
  stale: boolean
  /** When its last WebSocket tick came, or null when none has. */
  tickAt: number | null
  /**
   * F9: why this row is not followed, when it is not: past the cap, or outside the window of a long list.
   * It then shows the last figure it had, with the time of it, and is never re-read on a timer.
   */
  outside?: 'cap' | 'window'
  /** M8.3 GA6.2: the cache line its figures beside the price are read from (the last tick kept, when not followed). */
  line?: SymbolData
  /** M8.3 GA6.2: its REST snapshot, for the figures a tick does not carry yet. */
  snap?: Snapshot
  /** M8.2 TD1: the day its contract expired. It is never read or followed, and says so instead of a price. */
  expired?: string
  /** N4.3: the day's read behind its OI change or 52-week figures, while its list draws one. */
  daily?: RowDaily
  /** v0.26.0: what its change is measured from, and the session it is the change of. */
  base?: ShownBase
}

/** F9 (v2): what the page follows besides its rows. Absent with the switch off: every row is followed, as it always was. */
export interface FollowOptions {
  /** The open sheet's instruments (EXCHANGE:SYMBOL). */
  sheet?: readonly string[]
  /** The underlying of each follow row on screen, once each (F11). */
  underlyings?: readonly string[]
  /** A strike row follows its CE and PE: its key, and the two (F12). */
  strikes?: ReadonlyMap<string, readonly string[]>
  /** F12: the keys followed in Quote mode (open interest): a strike row's two legs and the strike sheet's. */
  quote?: readonly string[]
  /** The rows in the order they are shown, as keys, when that is not the list's own (a sort). */
  order?: readonly string[]
  /** Changes when another list opens: the window starts at its top. */
  listKey?: string
  /** M8.3 GA6.2: today's open is shown beside the price, so a row without it is read again at its first tick. */
  open?: boolean
}

/**
 * The open list, tick by tick (M8.2): every instrument streams over the tab's
 * one shared market-data socket in LTP mode (`useFrameLines`, drawn once per
 * frame), starting from one REST snapshot that also gives the previous close.
 * Only the open list is subscribed: an instrument that leaves it is released,
 * and leaving the page releases them all.
 *
 * The line above the list follows the socket: "Real-time" while ticks come,
 * "Reconnecting" with the figures' age while the socket is down ("Delayed"
 * while upstream's REST fallback fills in), and the age alone when the socket
 * is up but nothing in the list has traded for a while, which is not
 * staleness. Rows that have not ticked for a minute, their market
 * open and the socket up, are read again over REST, once a minute at most.
 */
export function useLiveRows({
  items,
  apiKey,
  marketOpen,
  dayFacts = null, // E42
  basis = 'close', // F6
  follow, // F9
}: {
  items: WatchlistItem[]
  apiKey: string | null
  marketOpen: MarketOpen
  /** E42: the day's hours. With them a price that does not say its day has its change, too: an index
   *  before 09:00, which Upstox sends in a quote only. */
  dayFacts?: DayFacts | null
  /** F6: what the change is measured from. */
  basis?: Basis
  /** F9: the cap and the window apply; absent, every row is followed. */
  follow?: FollowOptions
}): {
  rows: LiveRow[]
  /** What the line above the list says; null for an empty list. */
  line: FeedLine | null
  /** v0.26.0: whose change the rows show while the market is shut ("change on Thu 17 Dec"), or null. */
  whose: string | null
  now: number
  feed: FeedState
  snapshot: SnapshotStatus
  /** F6: a REST read has landed, or failed: the prices a sort ranks on are there to be had. */
  read: boolean
  retry: () => void
  /** F9: read every quote again at once and give them; null when a call failed. */
  readAll: () => Promise<ReadonlyMap<string, Snapshot> | null>
  /** F11: the newest cache line of every followed instrument, for the follow rows' underlyings. */
  lines: ReadonlyMap<string, SymbolData>
  /** F12: the direction of each followed instrument's last tick (the strike sheet's other expiries). */
  directions: ReadonlyMap<string, TickDirection>
} {
  const itemsKey = useMemo(
    () => items.map((item) => keyOf(item.symbol, item.exchange)).join(','),
    [items]
  )
  // biome-ignore lint/correctness/useExhaustiveDependencies: itemsKey is the identity of the instruments; the array is new on every read of the lists
  const instruments = useMemo(
    () => items.map(({ symbol, exchange }) => ({ symbol, exchange })),
    [itemsKey]
  )
  const now = useNow()

  // M8.2 TD1: each expired contract of the list and the day it expired, by its symbol or by the
  // server refusing it as no longer listed on that day. It is never read or followed.
  const [refused, setRefused] = useState<ReadonlySet<string>>(() => new Set())
  const onRefused = useCallback(
    (keys: readonly string[]) =>
      setRefused((was) => (keys.every((key) => was.has(key)) ? was : new Set([...was, ...keys]))),
    []
  )
  // Review M2: one asked again and found quoted after all was missing only while the contract list
  // was being replaced: it is read and followed again.
  const onListed = useCallback(
    (keys: readonly string[]) =>
      setRefused((was) =>
        keys.some((key) => was.has(key))
          ? new Set([...was].filter((key) => !keys.includes(key)))
          : was
      ),
    []
  )
  useEffect(() => {
    const inList = new Set(itemsKey.split(','))
    setRefused((was) =>
      [...was].every((key) => inList.has(key))
        ? was
        : new Set([...was].filter((key) => inList.has(key)))
    )
  }, [itemsKey])
  const today = istDay(now)
  const expired = useMemo(() => {
    const out = new Map<string, string>()
    for (const { symbol, exchange } of instruments) {
      const key = keyOf(symbol, exchange)
      const day = expiredOn(symbol, exchange, today, refused.has(key))
      if (day !== null) out.set(key, day)
    }
    return out
  }, [instruments, today, refused])
  const expiredKey = [...expired.keys()].join(',')

  // F9: what the socket follows. Without `follow` it is the whole list, as it was. The list's own
  // rows (an OpenAlgo item: a positive id) decide whether it is long; the follow rows' contracts,
  // the open sheet's and the picker's (negative ids) are counted in the cap before them, never in
  // a window (readiness L2: an own list of 249 and a strike row was followed as a window of 120).
  const itemKeys = itemsKey === '' ? [] : itemsKey.split(',')
  const listed = (index: number) => (items[index]?.id ?? 0) > 0
  const listKeys = itemKeys.filter((_, index) => listed(index))
  const displayKeys = follow?.order && follow.order.length === listKeys.length ? follow.order : null
  const shownKeys = (displayKeys ?? listKeys).filter((key) => !expired.has(key)) // TD1
  const leadKeys = itemKeys.filter((key, index) => !listed(index) && !expired.has(key))
  const start = useFollowWindow(shownKeys.length, follow?.listKey ?? '')
  const sheetKey = follow?.sheet?.filter((key) => !expired.has(key)).join(',') ?? '' // TD1
  const underlyingKey = follow?.underlyings?.join(',') ?? ''
  const strikes = follow?.strikes
  const shownJoined = shownKeys.join(',')
  const leadJoined = leadKeys.join(',')
  // biome-ignore lint/correctness/useExhaustiveDependencies: the joined keys are the identity of the inputs; the arrays are new on every render
  const plan = useMemo(() => {
    if (!follow) return null
    const rowOf = (key: string): FollowRow => ({ key, keys: strikes?.get(key) })
    return followPlan({
      sheet: sheetKey === '' ? [] : sheetKey.split(','),
      underlyings: underlyingKey === '' ? [] : underlyingKey.split(','),
      lead: leadKeys.map(rowOf),
      rows: shownKeys.map(rowOf),
      start,
    })
  }, [follow !== undefined, shownJoined, leadJoined, sheetKey, underlyingKey, strikes, start])
  const followedKey = plan ? [...plan.keys].sort().join(',') : ''
  // biome-ignore lint/correctness/useExhaustiveDependencies: followedKey and expiredKey are the identity of the followed set
  const followed = useMemo(
    () =>
      plan
        ? [...plan.keys].map(instrumentOf)
        : instruments.filter((each) => !expired.has(keyOf(each.symbol, each.exchange))), // TD1
    [plan ? followedKey : instruments, expiredKey]
  )
  const reason: 'cap' | 'window' = plan?.window ? 'window' : 'cap'

  // F12: a strike row's legs and the strike sheet follow in Quote mode (they carry open interest), the
  // rest in LTP mode; an instrument is in exactly one of the two.
  const quoteJoined = follow?.quote?.join(',') ?? ''
  const split = useMemo(() => {
    const quoted = new Set(quoteJoined === '' ? [] : quoteJoined.split(','))
    if (quoted.size === 0) return { ltp: followed, quote: [] as typeof followed }
    const isQuoted = (each: { symbol: string; exchange: string }) =>
      quoted.has(keyOf(each.symbol, each.exchange))
    return { ltp: followed.filter((each) => !isQuoted(each)), quote: followed.filter(isQuoted) }
  }, [followed, quoteJoined])
  const main = useFrameLines({
    instruments: split.ltp,
    mode: 'LTP',
    enabled: apiKey !== null,
  })
  const quoted = useFrameLines({
    instruments: split.quote,
    mode: 'Quote',
    enabled: apiKey !== null,
  })
  const { feed } = main
  const lines = useMemo(
    () => (split.quote.length === 0 ? main.lines : new Map([...main.lines, ...quoted.lines])),
    [split.quote.length, main.lines, quoted.lines]
  )
  const directions = useMemo(
    () =>
      split.quote.length === 0
        ? main.directions
        : new Map([...main.directions, ...quoted.directions]),
    [split.quote.length, main.directions, quoted.directions]
  )
  const snapshot = useQuoteSnapshot({
    apiKey,
    instruments,
    connectionEpoch: feed.epoch,
    marketOpen: anyOpen(MAIN_EXCHANGES.map((exchange) => marketOpen(exchange))),
    onRefused, // TD1
    onListed, // M2
  })

  // Whether each exchange is open, asked once a render rather than once a row.
  const opens = new Map<string, boolean | null>()
  const openOf = (exchange: string): boolean | null => {
    if (!opens.has(exchange)) opens.set(exchange, marketOpen(exchange))
    return opens.get(exchange) ?? null
  }

  // F9: the last WebSocket tick of each row of the list, kept when a row leaves the followed set: the page
  // keeps the figure after `useFrameLines` releases the line. At most one entry per row of the open list.
  const lastTicks = useRef(new Map<string, SymbolData>())
  if (follow) {
    const ticks = lastTicks.current
    const inList = new Set(itemKeys)
    for (const [key, line] of lines)
      if (inList.has(key) && priceOf(line)?.live) ticks.set(key, line)
    for (const key of ticks.keys()) if (!inList.has(key)) ticks.delete(key)
  }

  // v0.26.0: every new frame is noted before any row is measured, so a row that did not trade in the
  // exchange's last session is not taken for one of an earlier session's.
  for (const { symbol, exchange } of items) {
    const key = keyOf(symbol, exchange)
    sessionBases.noteLine(key, lines.get(key), openOf(exchange), now)
  }
  /** v0.26.0: a row measured from the close before the session of its price (`sessionBase.ts`). */
  const measured = (item: WatchlistItem, line?: SymbolData, snap?: Snapshot) => {
    const { symbol, exchange } = item
    const base = baseShown({
      symbol,
      exchange,
      line,
      snapshot: snap,
      open: openOf(exchange),
      now,
      // E42: a share's own frame says its day within moments of the list opening.
      openedToday: isIndex(exchange) ? openedToday(dayFacts, exchange, now) : null,
    })
    return { base, view: rowView(snap, line, basis, base.close) } // F6
  }

  const rows: LiveRow[] = items.map((item) => {
    const key = keyOf(item.symbol, item.exchange)
    const day = expired.get(key)
    if (day !== undefined) {
      // TD1: no price is read or followed for it, and it is not stale: it says when it expired.
      const view = rowView(undefined, undefined, basis)
      return { item, key, view, direction: null, stale: false, tickAt: null, expired: day }
    }
    if (plan && !rowFollowed({ key, keys: strikes?.get(key) }, plan)) {
      // Not followed: the newer of the last tick it had and the last read, with the time of it, grey.
      const snap = snapshot.quotes.get(key)
      const kept = lastTicks.current.get(key)
      return {
        item,
        key,
        ...measured(item, kept, snap),
        direction: null,
        stale: false,
        tickAt: null,
        outside: reason,
        line: kept,
        snap,
      }
    }
    const line = lines.get(key)
    const snap = snapshot.quotes.get(key)
    const { base, view } = measured(item, line, snap)
    const tick = priceOf(line)
    return {
      item,
      key,
      view,
      base,
      direction: directions.get(key) ?? null,
      stale: rowStale(view, now, openOf(item.exchange), feed.connected),
      tickAt: tick?.live ? tick.at : null,
      line, // M8.3 GA6.2
      snap,
    }
  })

  // v0.26.0: a change whose previous close this phone did not see in its session is settled by the
  // daily candles, the followed rows only. A change from today's open needs none.
  useBaseReads(
    basis === 'close' ? apiKey : null,
    rows.flatMap(({ item: { symbol, exchange }, base, view, outside }) =>
      base?.ask && base.session !== null && view.ltp !== null && !outside
        ? [{ symbol, exchange, session: base.session, missing: base.close === null }]
        : []
    ),
    `${today}|${follow?.listKey ?? ''}|${itemsKey}`
  )

  // Quiet rows: no tick for a minute while their market is open and the socket
  // is up. One REST read for them, at most once a minute, the first a minute
  // after the list opens; a quote read in the last few seconds (the phone
  // waking, a reconnect) is not read again.
  const quietKeys = feed.connected
    ? rows
        .filter(
          (row) =>
            !row.outside && // F9: a row outside the followed set is never re-read on a timer
            openOf(row.item.exchange) === true &&
            (row.tickAt === null || now - row.tickAt > QUIET_RESYNC_MS)
        )
        .map((row) => row.key)
        .join(',')
    : ''
  const lastResync = useRef<number | null>(null)
  const resync = snapshot.resync
  useEffect(() => {
    if (lastResync.current === null) lastResync.current = now
    if (quietKeys === '' || apiKey === null || now - lastResync.current < QUIET_RESYNC_MS) return
    lastResync.current = now
    resync(new Set(quietKeys.split(',')), QUIET_FRESH_MS)
  }, [quietKeys, now, apiKey, resync])

  // Review M2: a contract refused on its own expiry day looks the same as one refused while the
  // morning login replaces the contract list, so it is asked again every two minutes until its
  // exchange's session for the day is over (`reaskable`); the first ask comes two minutes after.
  const reaskKeys = [...refused]
    .filter((key) => {
      const { symbol, exchange } = instrumentOf(key)
      return reaskable(symbol, exchange, today, openOf(exchange), now)
    })
    .sort()
    .join(',')
  const lastReask = useRef<number | null>(null)
  const reask = snapshot.reask
  useEffect(() => {
    if (reaskKeys === '' || apiKey === null) {
      lastReask.current = null
      return
    }
    if (lastReask.current === null) lastReask.current = now
    if (now - lastReask.current < REASK_MS) return
    lastReask.current = now
    reask(new Set(reaskKeys.split(',')))
  }, [reaskKeys, now, apiKey, reask])

  // F6: from today's open, a row whose open is not known gets one more read at its first tick
  // after the opening, once; the market opening resets it (the snapshot reads on that event itself).
  // M8.3 GA6.2: the same for a row showing today's open beside its price.
  const openFigure = follow?.open === true
  const noOpen =
    basis === 'open' || openFigure
      ? rows
          .filter(
            (row) =>
              (row.view.openMissing ||
                (openFigure && figureNumber('open', row.snap, row.line) === null)) &&
              row.tickAt !== null &&
              openOf(row.item.exchange) === true
          )
          .map((row) => row.key)
          .join(',')
      : ''
  const asked = useRef({ open: false, keys: new Set<string>() })
  const isOpenNow = anyOpen(MAIN_EXCHANGES.map(openOf)) === true
  useEffect(() => {
    if (asked.current.open !== isOpenNow) asked.current = { open: isOpenNow, keys: new Set() }
    const keys = noOpen.split(',').filter((key) => key !== '' && !asked.current.keys.has(key))
    if (keys.length === 0 || apiKey === null) return
    for (const key of keys) asked.current.keys.add(key)
    resync(new Set(keys), 0)
  }, [noOpen, isOpenNow, apiKey, resync])

  let line: FeedLine | null = null
  if (items.length > 0) {
    const exchanges = [...new Set(items.map((item) => item.exchange))]
    const followedRows = rows.filter((row) => !row.outside) // F9
    line = statusLine({
      now,
      marketOpen: anyOpen(exchanges.map(openOf)),
      lastTickAt: latest(...rows.map((row) => row.tickAt)),
      lastUpdateAt: latest(...followedRows.map((row) => row.view.at)),
      connected: feed.connected,
      fallback: feed.fallback,
      preOpenUntil: preOpenUntil(dayFacts, now), // E76
    })
  }

  const whose =
    line?.kind === 'closed' && basis === 'close'
      ? listChangeWords(
          rows.flatMap(({ base, view }) => (view.change !== null && base ? [base.session] : []))
        )
      : null

  return {
    rows,
    line,
    whose,
    now,
    feed,
    snapshot: snapshot.status,
    read: snapshot.quotes.size > 0 || snapshot.status === 'error', // F6
    retry: snapshot.retry,
    readAll: snapshot.readAll, // F9
    lines, // F11
    directions, // F12
  }
}
