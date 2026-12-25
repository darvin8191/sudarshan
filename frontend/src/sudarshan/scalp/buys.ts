/**
 * The buys sent from the quick-order screen (D22): one press, one order. Kept app-wide and in the
 * tab's storage, so leaving the screen or a reload loses nothing. Nothing here sends anything, and
 * nothing here is ever sent again by itself.
 *
 * - A buy is claimed, in the book it goes to (Live or the sandbox), before anything awaits. While
 *   one is on its way no other is claimed there, whichever button is pressed; and for `QUIET_MS`
 *   after a press nothing is claimed at all, since an answer can come back inside a double tap.
 * - One with no answer yet after `ANSWER_MS`, one whose answer was lost and one the app could not
 *   confirm may all be at the broker: "Not sure if it was placed". It holds every buy in its book,
 *   by the clocks of the app's own holds (`books/sent.ts`): 150 s from the press with no answer,
 *   15 s after an answer that was not confirmed. A late answer settles it, and so does the order
 *   book, the moment it lists the order.
 * - After that a buy may be claimed again, and the screen asks first, saying what is known of the
 *   earlier one (`unproven`).
 *
 * The order book names an order by its id when the answer gave one. With no id, an order may stand
 * for ours when the book did not list it before the press, it is on the same contract, side,
 * product and quantity, of the same kind and at the same limit, its own time is not earlier than
 * the press, and it is not an earlier buy of this screen's own: two like buys a few seconds apart
 * are two orders, and the first never stands for the second. Such an order is only like ours
 * (`alike`): one placed from another tab or device in the same minute looks the same, so the
 * screen says "An order like it is in Orders", never that this buy was placed.
 */
import { useSyncExternalStore } from 'react'
import { type BookOrder, bookStatus, reasonOf } from '@/sudarshan/books/orderFold'
import { NO_ANSWER_HOLD_MS, SENT_HOLD_MS } from '@/sudarshan/books/sent'
import type { Product } from '@/sudarshan/ticket/productPref'
import type { OrderKind } from './rules'

/** After a press, how long another press sends nothing, whatever has been answered. */
export const QUIET_MS = 1_000
/** A send with no answer for this long says so, and holds; its answer can still come. */
export const ANSWER_MS = 8_000
/** How far the phone's clock and the broker's may differ when an order is told by its time. */
const CLOCK_SLACK_MS = 60_000
/** A buy older than this is not brought back with the page. */
const KEEP_MS = 8 * 60 * 60_000
/** How many of this screen's own order ids are kept. */
const IDS_KEPT = 100
const STORAGE_KEY = 'sudarshan-quick-buys-v1'

/** The order as it was pressed: the contract on the button, and what the button said it would pay. */
export interface BuyOrder {
  symbol: string
  exchange: string
  quantity: number
  lots: number
  product: Product
  kind: OrderKind
  /** The limit; null for a market order. */
  price: number | null
}

/** What the order book says of a buy. */
export interface Seen {
  status: string
  average: number | null
  /** How much of it filled; null when the book does not say (the Live order book has no such figure). */
  filled: number | null
  reason: string
}

export type BuyPhase =
  /** On its way: no answer yet. */
  | 'sending'
  /** The broker, or the sandbox, took it. */
  | 'sent'
  /** The app keeps it for the owner's approval in the Action Center. */
  | 'queued'
  /** Nothing was sent. */
  | 'refused'
  /** It may have been placed. */
  | 'unsure'

export interface Buy {
  id: string
  sandbox: boolean
  order: BuyOrder
  pressedAt: number
  phase: BuyPhase
  /** When its phase last came from an answer, or from none in time. */
  answeredAt: number | null
  /** `unsure` because no answer came, rather than on one the app could not confirm. */
  noAnswer: boolean
  /** The app's own sentence: why it was refused, or what is not confirmed. */
  said: string | null
  orderid: string | null
  /** The order was told by its likeness, not by an id the answer gave: it may be another's. */
  alike?: boolean
  /** The orders the book listed before the press; null when none had been read. */
  known: string[] | null
  seen: Seen | null
  /** When the order book was last asked for and did not list it. */
  missingAt: number | null
}

export type BuyAnswer =
  | { phase: 'sent'; orderid: string }
  | { phase: 'queued' | 'refused'; said: string }
  | { phase: 'unsure'; noAnswer: boolean; said: string | null }

export interface Buys {
  live: Buy | null
  sandbox: Buy | null
  /** The last press that claimed a buy, in either book. */
  pressedAt: number | null
  /** The orders already known to be this screen's own, in either book. */
  ids: readonly string[]
}

const NONE: Buys = { live: null, sandbox: null, pressedAt: null, ids: [] }
const bookOf = (sandbox: boolean): 'live' | 'sandbox' => (sandbox ? 'sandbox' : 'live')

/** When an `unsure` buy stops holding the screen. */
export function heldUntil(buy: Buy): number {
  const answered = (buy.answeredAt ?? buy.pressedAt) + SENT_HOLD_MS
  return buy.noAnswer ? Math.max(answered, buy.pressedAt + NO_ANSWER_HOLD_MS) : answered
}

export type Hold = 'sending' | 'unsure' | 'quick'

/** Why no buy can be claimed in this book now, or null when one can. */
export function holdOf(buys: Buys, sandbox: boolean, now: number): Hold | null {
  const buy = buys[bookOf(sandbox)]
  if (buy?.phase === 'sending') return 'sending'
  if (buy?.phase === 'unsure' && now < heldUntil(buy)) return 'unsure'
  const since = buys.pressedAt === null ? null : now - buys.pressedAt
  return since !== null && since >= 0 && since < QUIET_MS ? 'quick' : null
}

/** A buy whose hold ran out without the order book or an answer saying what became of it. */
export function unproven(buys: Buys, sandbox: boolean, now: number): Buy | null {
  const buy = buys[bookOf(sandbox)]
  return buy?.phase === 'unsure' && now >= heldUntil(buy) ? buy : null
}

// ---------------------------------------------------------------------------
// What an order book says.

const text = (value: unknown): string => String(value ?? '').trim()
const upper = (value: unknown): string => text(value).toUpperCase()
const above = (value: unknown): number | null => {
  const n = Number(value)
  return text(value) !== '' && Number.isFinite(n) && n > 0 ? n : null
}
/** A count the book states, nought included; null when it states none. */
const stated = (value: unknown): number | null => {
  const n = Number(value)
  return value !== null && text(value) !== '' && Number.isFinite(n) && n >= 0 ? n : null
}
/** Prices are compared in ten-thousandths of a rupee. */
const samePrice = (a: unknown, b: number): boolean =>
  text(a) !== '' && Math.round(Number(a) * 10_000) === Math.round(b * 10_000)

/** An order's own time: the broker's and the sandbox's books write "2026-11-16 10:42:06", in India. */
export function orderMoment(timestamp: unknown): number | null {
  const found = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})/.exec(text(timestamp))
  if (!found) return null
  const [year, month, day, hour, minute, second] = found.slice(1).map(Number)
  return Date.UTC(year, month - 1, day, hour, minute, second) - 5.5 * 3_600_000
}

function isOurs(row: BookOrder, buy: Buy, others: readonly string[]): boolean {
  const { order } = buy
  const id = text(row.orderid)
  if (!id || buy.known?.includes(id) || others.includes(id)) return false
  if (upper(row.symbol) !== order.symbol || upper(row.exchange) !== order.exchange) return false
  if (upper(row.action) !== 'BUY' || upper(row.product) !== order.product) return false
  if (Number(row.quantity) !== order.quantity) return false
  // A market order beside our limit, or a limit at another price, is somebody else's.
  if (upper(row.pricetype) !== order.kind) return false
  if (order.kind === 'LIMIT' && (order.price === null || !samePrice(row.price, order.price)))
    return false
  const at = orderMoment(row.timestamp)
  // Not in the book before, and no time to go by: ours, if a book was read before the press.
  return at === null ? buy.known !== null : at >= buy.pressedAt - CLOCK_SLACK_MS
}

function seenIn(row: BookOrder): Seen {
  return {
    status: bookStatus(row.order_status) ?? text(row.order_status).toLowerCase(),
    average: above(row.average_price),
    filled: stated(row.filled_quantity),
    reason: reasonOf(row.rejection_reason),
  }
}

const sameSeen = (a: Seen | null, b: Seen): boolean =>
  a !== null &&
  a.status === b.status &&
  a.average === b.average &&
  a.filled === b.filled &&
  a.reason === b.reason

/**
 * What a book asked for at `askedAt` makes of a buy. It names the buy by its id, or, while it is
 * `unsure`, by the order that can only be ours (`others`: this screen's earlier orders, which it
 * is not). A book asked for before the press says nothing. The same buy, unchanged, when it says
 * nothing new.
 */
export function readInto(
  buy: Buy,
  rows: readonly BookOrder[],
  askedAt: number,
  others: readonly string[] = []
): Buy {
  if (askedAt < buy.pressedAt || buy.phase === 'refused' || buy.phase === 'queued') return buy
  const row = buy.orderid
    ? rows.find((each) => text(each.orderid) === buy.orderid)
    : buy.phase === 'unsure'
      ? rows.find((each) => isOurs(each, buy, others))
      : undefined
  if (!row)
    return buy.phase === 'unsure' && buy.missingAt !== askedAt
      ? { ...buy, missingAt: askedAt }
      : buy
  const seen = seenIn(row)
  if (buy.phase === 'sent' && sameSeen(buy.seen, seen)) return buy
  const alike = buy.alike === true || buy.orderid === null
  return {
    ...buy,
    phase: 'sent',
    orderid: text(row.orderid),
    seen,
    said: null,
    missingAt: null,
    ...(alike ? { alike } : {}),
  }
}

// ---------------------------------------------------------------------------
// The store.

function valid(value: unknown): value is Buy {
  if (typeof value !== 'object' || value === null) return false
  const buy = value as Partial<Buy>
  return (
    typeof buy.id === 'string' &&
    typeof buy.sandbox === 'boolean' &&
    typeof buy.pressedAt === 'number' &&
    typeof buy.order === 'object' &&
    buy.order !== null &&
    typeof buy.order.symbol === 'string' &&
    typeof buy.order.quantity === 'number' &&
    ['sending', 'sent', 'queued', 'refused', 'unsure'].includes(String(buy.phase))
  )
}

/** What a reload brings back: a buy on its way when the page went has lost its answer. */
function load(now: number): Buys {
  try {
    const kept = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? 'null') as Partial<Buys> | null
    const one = (value: unknown): Buy | null => {
      if (!valid(value) || now - value.pressedAt > KEEP_MS) return null
      return value.phase === 'sending'
        ? { ...value, phase: 'unsure', noAnswer: true, answeredAt: now }
        : value
    }
    if (typeof kept !== 'object' || kept === null) return NONE
    return {
      live: one(kept.live),
      sandbox: one(kept.sandbox),
      pressedAt: typeof kept.pressedAt === 'number' ? kept.pressedAt : null,
      ids: Array.isArray(kept.ids) ? kept.ids.filter((id) => typeof id === 'string') : [],
    }
  } catch {
    return NONE
  }
}

/** The ids with one more of our own, when it is a new one. */
function withId(ids: readonly string[], id: string | null): readonly string[] {
  return id === null || ids.includes(id) ? ids : [...ids, id].slice(-IDS_KEPT)
}

const LOAD = Math.random().toString(36).slice(2, 8)
let presses = 0
let state: Buys = load(Date.now())
const listeners = new Set<() => void>()

function commit(next: Buys): void {
  state = next
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state))
  } catch {
    // Storage refused: the hold stands in memory.
  }
  for (const listener of [...listeners]) listener()
}

/**
 * Claim one buy, or null when none can be claimed now (`holdOf`). It is claimed in the same turn
 * it is asked for, so two presses however close make one.
 */
export function claimBuy(
  order: BuyOrder,
  {
    sandbox,
    known = null,
    now = Date.now(),
  }: { sandbox: boolean; known?: readonly string[] | null; now?: number }
): Buy | null {
  if (holdOf(state, sandbox, now) !== null) return null
  presses += 1
  const buy: Buy = {
    id: `${LOAD}.${presses}`,
    sandbox,
    order: { ...order },
    pressedAt: now,
    phase: 'sending',
    answeredAt: null,
    noAnswer: false,
    said: null,
    orderid: null,
    known: known === null ? null : [...known],
    seen: null,
    missingAt: null,
  }
  commit({ ...state, [bookOf(sandbox)]: buy, pressedAt: now })
  return buy
}

/**
 * An answer to one buy. It settles only that buy, and only while it is on its way or not sure: an
 * answer after the order book has shown the order by its id changes nothing. One that names its
 * order after the book showed an order only like it puts that order in its place.
 */
export function settleBuy(id: string, answer: BuyAnswer, now = Date.now()): void {
  const orderid = answer.phase === 'sent' ? answer.orderid : null
  const book = state.live?.id === id ? 'live' : state.sandbox?.id === id ? 'sandbox' : null
  const buy = book === null ? null : state[book]
  if (book === null || buy === null) {
    // An earlier buy's, after a later one took its place: its order is ours, and not the later's.
    const ids = withId(state.ids, orderid)
    if (ids !== state.ids) commit({ ...state, ids })
    return
  }
  // The answer's own order is proof, and an order that was only like it gives way to it.
  const proves = buy.alike === true && orderid !== null
  if (buy.phase !== 'sending' && buy.phase !== 'unsure' && !proves) return
  commit({
    ...state,
    ids: withId(state.ids, orderid),
    [book]: {
      ...buy,
      phase: answer.phase,
      answeredAt: now,
      noAnswer: answer.phase === 'unsure' && answer.noAnswer,
      said: answer.phase === 'sent' ? null : answer.said,
      orderid,
      alike: false,
      seen: proves && orderid === buy.orderid ? buy.seen : null,
    },
  })
}

/**
 * The buy was taken in the other book: the app was switched between the look at its mode and the
 * order, and a server that does not check the mode an order names took it there. It is filed
 * where it is, so the screen, which follows the server, still shows it. A buy held in that book
 * is never pushed out: then this one stays where it was.
 */
export function moveBuy(id: string, toSandbox: boolean, now = Date.now()): void {
  const from = bookOf(!toSandbox)
  const buy = state[from]
  if (buy?.id !== id) return
  const hold = holdOf({ ...state, pressedAt: null }, toSandbox, now)
  if (hold !== null) return
  commit({ ...state, [from]: null, [bookOf(toSandbox)]: { ...buy, sandbox: toSandbox } })
}

/** An order book asked for at `askedAt`, told to the buy of its own book. */
export function noteBuyBook(sandbox: boolean, rows: readonly BookOrder[], askedAt: number): void {
  const book = bookOf(sandbox)
  const buy = state[book]
  if (!buy) return
  const next = readInto(buy, rows, askedAt, state.ids)
  if (next !== buy) commit({ ...state, ids: withId(state.ids, next.orderid), [book]: next })
}

/** The trader has read what became of the last buy: the line goes. A held one stays. */
export function dismissBuy(sandbox: boolean, now = Date.now()): void {
  const hold = holdOf(state, sandbox, now)
  if (hold === 'sending' || hold === 'unsure') return
  commit({ ...state, [bookOf(sandbox)]: null })
}

export function buysNow(): Buys {
  return state
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function useBuys(): Buys {
  return useSyncExternalStore(subscribe, buysNow, buysNow)
}

/** Tests only: forget every buy, here and in the tab's storage. */
export function resetBuysForTests(): void {
  commit(NONE)
  sessionStorage.removeItem(STORAGE_KEY)
}

/** Tests only: what a page load makes of the tab's storage. */
export function reloadBuysForTests(now = Date.now()): void {
  state = load(now)
  for (const listener of [...listeners]) listener()
}
