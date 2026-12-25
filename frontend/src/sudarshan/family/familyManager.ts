// SUDARSHAN P6 D2: the family market manager. A MarketDataManager of its own whose ticks come
// from the family viewer socket (`/family/ws`), so `useFrameLines`, `useFramePrices` and
// `LiveLine` run unchanged on the viewer's screens (design 2.5).
//
// What it never does: ask the owner's `/api/websocket/apikey`, `/api/websocket/config` or
// `/api/config/host`, or fall back to the owner's REST quotes. The session is the family
// cookie, which the browser sends with the handshake.
//
// Besides ticks the socket carries three things the manager does not read itself, all kept here:
// `feed_state` (is the server's own price feed up, reconnecting, or is the market closed),
// `book` (the service has read a part of the books again: refetch it at once, cross-design Y11)
// and `quotes` (v0.27.0: the last price of each symbol just followed, so a screen opened after
// the close shows prices with their time, and the symbols past the feed's own limit).
import { useSyncExternalStore } from 'react'
import { MarketDataManager, type SubscriptionMode } from '@/lib/MarketDataManager'
import { announceSignedOut } from './api'
import { type BookPart, type FeedState, type Screen, WS_CLOSE_SIGNED_OUT, WS_PATH } from './types'

export interface FamilyFeed {
  /** What the server's feed says; null before it has said anything on this socket. */
  state: FeedState | null
  since: number | null
}

const NOT_YET: FamilyFeed = { state: null, since: null }

/** The last price of a symbol as the service sent it when it was followed: never a tick. */
export interface SentPrice {
  ltp: number
  close: number | null
  at: number
}

export interface FamilyQuotes {
  /** By `EXCHANGE:SYMBOL`. */
  prices: ReadonlyMap<string, SentPrice>
  /** The symbols this socket follows that are past the feed's limit: no price is coming. */
  capped: ReadonlySet<string>
}

const NO_QUOTES: FamilyQuotes = { prices: new Map(), capped: new Set() }

let manager: MarketDataManager | null = null
let socket: WebSocket | null = null
let screen: Screen | null = null
let feed: FamilyFeed = NOT_YET
let quotes: FamilyQuotes = NO_QUOTES
const quoteListeners = new Set<() => void>()
const feedListeners = new Set<() => void>()
const bookListeners = new Set<(part: BookPart, readAt: number) => void>()

function setFeed(next: FamilyFeed): void {
  if (next.state === feed.state && next.since === feed.since) return
  feed = next
  for (const listener of [...feedListeners]) listener()
}

function setQuotes(next: FamilyQuotes): void {
  if (next === quotes) return
  quotes = next
  for (const listener of [...quoteListeners]) listener()
}

const positive = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : null

/** `EXCHANGE:SYMBOL` of a row the service sent, or null when it names none. */
function nameOf(row: unknown): string | null {
  const { symbol, exchange } = (row ?? {}) as Record<string, unknown>
  if (typeof symbol !== 'string' || typeof exchange !== 'string') return null
  return `${exchange.toUpperCase()}:${symbol.toUpperCase()}`
}

/** The service's answer to a subscribe: the prices of what was just followed, and every symbol of
 *  this socket past the feed's limit (the whole set each time, so one let back in leaves it). */
function onQuotes(message: Record<string, unknown>): void {
  const prices = new Map(quotes.prices)
  for (const row of Array.isArray(message.quotes) ? message.quotes : []) {
    const name = nameOf(row)
    const { ltp, close, at } = row as Record<string, unknown>
    const price = positive(ltp)
    const when = positive(at)
    if (name && price !== null && when !== null) {
      prices.set(name, { ltp: price, close: positive(close), at: when })
    }
  }
  const past = Array.isArray(message.capped) ? message.capped : []
  const capped = new Set(past.map(nameOf).filter((name): name is string => name !== null))
  setQuotes({ prices, capped })
}

function url(): string {
  const { protocol, host } = window.location
  return `${protocol === 'https:' ? 'wss:' : 'ws:'}//${host}${WS_PATH}`
}

function sendScreen(): void {
  if (!socket || socket.readyState !== WebSocket.OPEN || screen === null) return
  socket.send(JSON.stringify({ action: 'screen', name: screen }))
}

interface Named {
  symbol: string
  exchange: string
}

/**
 * What a screen follows, in one message (v0.27.0). The shared manager sends a message for each
 * symbol, and the service lets a phone send 40 in ten seconds: a list of 50 rows, or an option
 * chain opened on another expiry, went past that and lost its socket until the next try. The
 * subscribes and unsubscribes of one moment are gathered here and sent together, in their order.
 */
function gathering(opened: WebSocket): void {
  const send = opened.send.bind(opened)
  let waiting: Array<{ action: string; symbols: Named[]; mode?: number }> = []
  const flush = () => {
    const gathered = waiting
    waiting = []
    if (opened.readyState !== WebSocket.OPEN) return // the next socket follows everything again
    for (const message of gathered) send(JSON.stringify(message))
  }
  opened.send = (data) => {
    const message = typeof data === 'string' ? JSON.parse(data) : null
    if (message?.action !== 'subscribe' && message?.action !== 'unsubscribe') {
      flush() // anything else keeps its place after what was asked before it
      send(data)
      return
    }
    const last = waiting[waiting.length - 1]
    if (last?.action === message.action) last.symbols.push(...message.symbols)
    else {
      if (waiting.length === 0) queueMicrotask(flush)
      waiting.push(message)
    }
  }
}

const PARTS: readonly BookPart[] = ['positions', 'holdings', 'orders', 'trades', 'funds']
const STATES: readonly FeedState[] = ['realtime', 'reconnecting', 'closed']

function onMessage(message: Record<string, unknown>): void {
  if (message.type === 'feed_state') {
    const state = STATES.find((known) => known === message.state)
    if (state) {
      setFeed({ state, since: typeof message.since === 'number' ? message.since : null })
    }
  } else if (message.type === 'book') {
    const part = PARTS.find((known) => known === message.part)
    if (part) {
      const readAt = typeof message.read_at === 'number' ? message.read_at : Date.now()
      for (const listener of [...bookListeners]) listener(part, readAt)
    }
  } else if (message.type === 'quotes') {
    onQuotes(message)
  }
}

/** The one family manager of this page. `getInstance()` stays the owner's and is never touched. */
export function getFamilyManager(): MarketDataManager {
  if (!manager) {
    manager = MarketDataManager.create({
      url,
      authenticate: (opened) => {
        socket = opened
        gathering(opened)
        opened.send(JSON.stringify({ action: 'authenticate', family: true }))
        // The screen follows the sign-in on the same socket, in order.
        sendScreen()
      },
      // The viewer socket carries last price only, whatever a screen asks for.
      mode: (_mode: SubscriptionMode) => 1,
      onMessage,
      stopAfter: [WS_CLOSE_SIGNED_OUT],
      onClose: (code) => {
        socket = null
        // What the server's feed said is not known any more once our own link to it is gone.
        setFeed(NOT_YET)
        // The next socket follows its symbols again and is sent their prices again.
        setQuotes(NO_QUOTES)
        if (code === WS_CLOSE_SIGNED_OUT) announceSignedOut()
      },
    })
  }
  return manager
}

/** Tell the service which screen is open: its feed claims follow the screens (design 2.5). */
export function setFamilyScreen(name: Screen | null): void {
  screen = name
  sendScreen()
}

/** The server's feed state, as a hook. */
export function useFamilyFeed(): FamilyFeed {
  return useSyncExternalStore(
    (listener) => {
      feedListeners.add(listener)
      return () => feedListeners.delete(listener)
    },
    () => feed
  )
}

/** v0.28.0 (D33): what the server's feed says, told by the owner's look (it has no socket to hear it
 *  on); null once the look is over. */
export function showFeed(next: FamilyFeed | null): void {
  setFeed(next ?? NOT_YET)
}

/** What the service sent for the symbols this page follows, as a hook. */
export function useFamilyQuotes(): FamilyQuotes {
  return useSyncExternalStore(
    (listener) => {
      quoteListeners.add(listener)
      return () => quoteListeners.delete(listener)
    },
    () => quotes
  )
}

/** A part of the books was read again by the service: refetch it now. */
export function onFamilyBook(listener: (part: BookPart, readAt: number) => void): () => void {
  bookListeners.add(listener)
  return () => bookListeners.delete(listener)
}

/** For tests only: drop the manager and everything it kept. */
export function resetFamilyManagerForTests(): void {
  manager?.disconnect()
  manager = null
  socket = null
  screen = null
  feed = NOT_YET
  quotes = NO_QUOTES
  quoteListeners.clear()
  feedListeners.clear()
  bookListeners.clear()
}
