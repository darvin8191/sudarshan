import { useSyncExternalStore } from 'react'
import type { OrderUpdateFrame } from './orderAlerts'
import {
  bookStatus,
  type ClosingMatch,
  closingOrder,
  frameFitsMode,
  isFinalStatus,
  onOrderMemory,
  orderStatusOf,
} from './orderFold'

/**
 * The exits and cancels sent from the books (M6.9), kept app-wide so turning
 * the phone, going to Orders and back, or a reload inside the hold keeps them.
 *
 * Upstox's REST position book can say the old quantity for a second or more
 * after an exit, and /close_position sizes its order from that book, so a
 * second Exit in that moment reverses the position instead of closing it. So
 * a position's Exit (and Exit all) is held from the tap:
 *
 * - while the send is in flight, however long that takes;
 * - after it went, or when the app could not confirm it (the order may have
 *   gone: "not confirmed"), until the book shows the position flat, gone or
 *   turned the other way. A part of it closing (130 becomes 65) is the exit
 *   working: the hold stays, and its clock starts again;
 * - and at most `SENT_HOLD_MS` after the answer or the last change the book
 *   showed (`NO_ANSWER_HOLD_MS` after the tap when no answer came at all: the
 *   server may still be placing it, and Orders does not show an order still
 *   being placed), unless one of its own orders is still working: the order
 *   the answer named, or else an order the broker
 *   pushed on the closing side since it was sent. Those are kept on the mark,
 *   so a reload keeps them too, and until a read of the order book says how
 *   they stand one counts as working. While only they hold it, the page reads
 *   the order book (exitOrders.ts), so a final status whose push was lost
 *   still settles it.
 *
 * A refusal from the server lets go at once. When the time runs out with the
 * book still unchanged, Exit is offered again and its confirmation says what
 * became of the earlier exit, as far as it is known. A cancel is held the same
 * way, until its order shows a final status (pushed or read).
 *
 * Exit all says what became of each position. One it sent nothing for (an
 * order of the trader's still working to close it, an exit already on its way,
 * no time left) lets go at once, and its row says why for a while
 * (`TOLD_MS`); one sent, or not confirmed, is held as above.
 *
 * Marks are keyed by book (Live or the sandbox), kind, and the position
 * (exchange, symbol, product) or the order id.
 *
 * A GTT's cancel (B1) is a kind of its own, `gtt`, keyed by its trigger id: the
 * GTT book settles it (`noteGttBook`), and an order book never does, since a
 * trigger is not an order and is never in one.
 *
 * A stop or a target placed from a position (v0.23.0 review H2) is a kind of
 * its own too, `place`, keyed by the position and which of the two it is. It
 * holds its button from the tap on Place: until an order book shows the order
 * the answer named (then the cover rule speaks for it), and otherwise by the
 * same clocks as the rest (15 s after an answer, 150 s from the tap when none
 * came). A refusal lets go at once. Nothing is ever sent again by itself.
 *
 * A modify (v0.24.0 phone review M1, L2) is a kind of its own, `modify`, keyed
 * by the order id, with the order's figures when it was sent. It holds the
 * order's Modify from the tap: while in flight, so a sheet closed and opened
 * again sends nothing while the first change has no answer, and after it
 * until an order book shows the order changed, ended or gone, by the same
 * clocks as the rest. A refusal lets go at once.
 *
 * The marks are this tab's own. A change made in another tab or on another
 * device (v0.26.0, F4 of the v0.25.0 review) is heard of from the server's own
 * push, sent to every tab once the change went (`noteModifyPushed`): it holds
 * the order's Modify here too, until this tab's book shows it, by the same
 * clock. Nothing is asked of the server for it.
 */

/** How long a sent exit or cancel holds its button after the answer or the book's last change. */
export const SENT_HOLD_MS = 15_000

/**
 * How long, from the tap, one that got no answer at all holds: the phone gave
 * up at 45 s, but one Upstox call may take 120 s on the server (130 s with the
 * order window's queue). An Exit all can run longer: its reads, then 15 s for
 * sending, up to 277 s, inside the 300 s nginx gives a request
 * (sudarshan/books/exit_guard.py; sudarshan/books/tests/test_books_exit_guard.py
 * checks the sum). This hold is not what keeps two exits apart: the server's
 * claims are. A tap after it, while the server is still placing, gets the
 * server's 409 and its sentence, and the row is held as still being placed.
 */
export const NO_ANSWER_HOLD_MS = 150_000

/** How long a mark whose time ran out is kept, for the warning in the next confirmation. */
const KEEP_MS = 8 * 60 * 60_000

/** How long a row says why a send of several sent nothing for it. */
export const TOLD_MS = 60_000

/** How far a read of the order book may lag an order the broker has pushed. */
const BOOK_LAG_MS = 5_000

/** The most orders kept on one exit (a sliced order is several). */
const ORDERS_KEPT = 20

const STORAGE_KEY = 'sudarshan-sent-v1'

export type SentKind = 'exit' | 'cancel' | 'gtt' | 'place' | 'modify'

/** A working order's three figures a modify changes (M1): what tells the book showed it. */
export interface OrderFigures {
  quantity: number
  price: number
  trigger_price: number
}
export type SentState = 'sending' | 'sent' | 'unconfirmed'
/**
 * What became of a send: it went, the app could not confirm it, no answer came
 * at all, or the server said no. `placing` is a no that says why: the app is
 * still placing an earlier exit for the same row (its 409), which holds it.
 */
export type SendOutcome = 'sent' | 'unconfirmed' | 'unanswered' | 'refused' | 'placing'

/** One row's own answer in a send of several: Exit all says what became of each position. */
export interface EachAnswer {
  outcome: SendOutcome
  /** The orders placed for this row, when the server named them. */
  orderids?: readonly string[]
  /** Why nothing was sent for it, in the server's words. */
  reason?: string
}

/** A page's send handler's answer, with the orders it placed when the server named them. */
export interface SentAnswer {
  outcome: SendOutcome
  orderid?: string | null
  /** Every order it placed: one per slice of a sliced order. */
  orderids?: readonly string[]
  /** Each row's own answer, by the row's id; a row not named takes `outcome`. */
  each?: Readonly<Record<string, EachAnswer>>
}

/** Why a send of several sent nothing for a row, and when that was said. */
export interface Told {
  text: string
  at: number
}

/** An order the broker pushed on an exit's closing side since it was sent, and when first heard of. */
export interface ExitOrder {
  id: string
  at: number
}

export interface SentMark {
  kind: SentKind
  /** Sent in Analyze mode, from the sandbox's book. */
  sandbox: boolean
  /** The position's `exchange:symbol:product`, the order id, or a GTT's trigger id. */
  id: string
  state: SentState
  /** When the tap sent it. */
  sentAt: number
  /** When its clock last started: the answer, then each change the book showed. */
  since: number | null
  /** Its time ran out with the book unchanged: offered again, with a warning. */
  expired: boolean
  /** An exit's signed quantity when sent, and the last the book has shown since. */
  was: number | null
  seen: number | null
  /** An exit's instrument and product, for the working-order check. */
  exchange: string
  symbol: string
  product: string
  /** The send it came from, so an answer settles only its own marks. */
  batch: string
  /** An exit's own orders: pushed on its closing side since it was sent. */
  orders?: ExitOrder[]
  /** Its time is up and one of its own orders still works (or has not been read since a reload). */
  byOrder?: boolean
  /** No answer came at all (a timeout, a dropped connection, a reload in flight). */
  noAnswer?: boolean
  /** Its own order is the one the answer named; nothing else pushed on its side is. */
  pinned?: boolean
  /** While in flight, the mark it replaced: a send that sent nothing puts that one back. */
  previous?: SentMark
  /** When the app last said an exit for this row was still being placed (its 409). */
  placingAt?: number
  /** A placed stop's or target's own order, when the answer named it. */
  placed?: string
  /** A modify's order as it stood when the change was sent (M1). */
  figures?: OrderFigures
  /** A change made in another tab or on another device, as the server pushed it (F4). */
  elsewhere?: boolean
}

export interface SendTarget {
  id: string
  was?: number
  exchange?: string
  symbol?: string
  product?: string
  figures?: OrderFigures
}

const LOAD = Math.random().toString(36).slice(2, 8)
let sends = 0
let marks: ReadonlyMap<string, SentMark> = new Map()
let told: ReadonlyMap<string, Told> = new Map()
const listeners = new Set<() => void>()
let timer: ReturnType<typeof setTimeout> | null = null

function keyOf(kind: SentKind, sandbox: boolean, id: string): string {
  return `${sandbox ? 'sandbox' : 'live'}:${kind}:${id}`
}

/** A mark that holds its button now. */
export function isHeld(mark: SentMark | undefined): mark is SentMark {
  return mark !== undefined && !mark.expired
}

export function exitMark(
  all: ReadonlyMap<string, SentMark>,
  sandbox: boolean,
  id: string
): SentMark | undefined {
  return all.get(keyOf('exit', sandbox, id))
}

/** Why the last Exit all sent nothing for this position, while that is recent. */
export function toldOf(
  all: ReadonlyMap<string, Told>,
  sandbox: boolean,
  id: string,
  now = Date.now()
): string | null {
  const said = all.get(keyOf('exit', sandbox, id))
  return said && now - said.at < TOLD_MS ? said.text : null
}

export function cancelMark(
  all: ReadonlyMap<string, SentMark>,
  sandbox: boolean,
  orderid: string
): SentMark | undefined {
  return all.get(keyOf('cancel', sandbox, orderid))
}

/** A GTT's cancel, by its trigger id. */
export function gttMark(
  all: ReadonlyMap<string, SentMark>,
  sandbox: boolean,
  triggerId: string
): SentMark | undefined {
  return all.get(keyOf('gtt', sandbox, triggerId))
}

/** A stop or a target placed from a position: `kind` says which of the two. */
export function placeId(positionId: string, kind: 'stop' | 'target'): string {
  return `${positionId}:${kind}`
}

/** The hold of a stop or a target placed from a position, by `placeId`. */
export function placeMark(
  all: ReadonlyMap<string, SentMark>,
  sandbox: boolean,
  id: string
): SentMark | undefined {
  return all.get(keyOf('place', sandbox, id))
}

/** The hold of a change sent for a working order (M1), by its order id. */
export function modifyMark(
  all: ReadonlyMap<string, SentMark>,
  sandbox: boolean,
  orderid: string
): SentMark | undefined {
  return all.get(keyOf('modify', sandbox, orderid))
}

/** An order's three figures as a book row has them. */
export function orderFigures(row: {
  quantity: unknown
  price: unknown
  trigger_price: unknown
}): OrderFigures {
  return {
    quantity: Number(row.quantity) || 0,
    price: Number(row.price) || 0,
    trigger_price: Number(row.trigger_price) || 0,
  }
}

/** A stored modify's figures, each a number, or none. */
function figuresOf(value: unknown): OrderFigures | undefined {
  if (typeof value !== 'object' || value === null) return undefined
  const { quantity, price, trigger_price } = value as Partial<OrderFigures>
  return [quantity, price, trigger_price].every((each) => typeof each === 'number')
    ? (value as OrderFigures)
    : undefined
}

/** Every mark of one kind in one book. */
export function marksOf(
  all: ReadonlyMap<string, SentMark>,
  kind: SentKind,
  sandbox: boolean
): SentMark[] {
  return [...all.values()].filter((mark) => mark.kind === kind && mark.sandbox === sandbox)
}

function save(): void {
  try {
    if (marks.size === 0) sessionStorage.removeItem(STORAGE_KEY)
    else sessionStorage.setItem(STORAGE_KEY, JSON.stringify([...marks.values()]))
  } catch {
    // Storage refused (private mode, quota): the marks still hold in memory.
  }
}

function valid(mark: unknown): mark is SentMark {
  if (typeof mark !== 'object' || mark === null) return false
  const m = mark as Partial<SentMark>
  return (
    (m.kind === 'exit' ||
      m.kind === 'cancel' ||
      m.kind === 'gtt' ||
      m.kind === 'place' ||
      m.kind === 'modify') &&
    typeof m.sandbox === 'boolean' &&
    typeof m.id === 'string' &&
    (m.state === 'sending' || m.state === 'sent' || m.state === 'unconfirmed') &&
    typeof m.sentAt === 'number' &&
    typeof m.expired === 'boolean'
  )
}

/** The orders a stored mark names, each one well formed. */
function ordersOf(value: unknown): ExitOrder[] {
  if (!Array.isArray(value)) return []
  return value.filter(
    (order): order is ExitOrder =>
      typeof order === 'object' &&
      order !== null &&
      typeof order.id === 'string' &&
      typeof order.at === 'number'
  )
}

/** What a reload brings back: a send in flight when the page went lost its answer. */
function load(now: number): Map<string, SentMark> {
  const out = new Map<string, SentMark>()
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY)
    const list: unknown = raw ? JSON.parse(raw) : []
    if (!Array.isArray(list)) return out
    for (const item of list) {
      if (!valid(item) || now - item.sentAt > KEEP_MS) continue
      const kept: SentMark = {
        ...item,
        orders: ordersOf(item.orders),
        byOrder: false,
        noAnswer: item.noAnswer === true,
        pinned: item.pinned === true,
        previous: undefined,
        placingAt: typeof item.placingAt === 'number' ? item.placingAt : undefined,
        placed: typeof item.placed === 'string' ? item.placed : undefined,
        figures: figuresOf(item.figures),
        elsewhere: item.elsewhere === true ? true : undefined,
      }
      const mark: SentMark =
        kept.state === 'sending'
          ? { ...kept, state: 'unconfirmed', since: now, noAnswer: true }
          : kept
      out.set(keyOf(mark.kind, mark.sandbox, mark.id), mark)
    }
  } catch {
    // Nothing kept, or unreadable: start empty.
  }
  return out
}

function commit(next: Map<string, SentMark>, nextTold: ReadonlyMap<string, Told> = told): void {
  marks = next
  told = nextTold
  save()
  schedule()
  for (const listener of [...listeners]) listener()
}

/** Whether a mark's own time is up: never while in flight. */
function due(mark: SentMark, now: number): boolean {
  if (mark.expired || mark.state === 'sending' || mark.since === null) return false
  if (now - mark.since < SENT_HOLD_MS) return false
  // No answer came: the server may still be placing it.
  if (mark.noAnswer && now - mark.sentAt < NO_ANSWER_HOLD_MS) return false
  return true
}

/** When a settled mark's own time is up. */
function dueAt(mark: SentMark & { since: number }): number {
  const at = mark.since + SENT_HOLD_MS
  return mark.noAnswer ? Math.max(at, mark.sentAt + NO_ANSWER_HOLD_MS) : at
}

/** An exit's position and closing side, to tell its own orders by. */
function matchOf(mark: SentMark): ClosingMatch | null {
  if (mark.kind !== 'exit' || mark.was === null || mark.was === 0 || !mark.exchange) return null
  return {
    sandbox: mark.sandbox,
    exchange: mark.exchange,
    symbol: mark.symbol,
    product: mark.product,
    action: mark.was > 0 ? 'SELL' : 'BUY',
    since: mark.sentAt,
  }
}

/** Whether one of an exit's own orders still works, or has not been heard of since a reload. */
function heldByOrder(mark: SentMark): boolean {
  return (mark.orders ?? []).some(({ id }) => {
    const status = orderStatusOf(id)
    return status === null || !isFinalStatus(status)
  })
}

function expireDue(now = Date.now()): void {
  let next: Map<string, SentMark> | null = null
  const kept = new Map([...told].filter(([, said]) => now - said.at < TOLD_MS))
  if (kept.size !== told.size) next = new Map(marks)
  for (const [key, mark] of marks) {
    if (mark.expired && now - mark.sentAt > KEEP_MS) {
      next ??= new Map(marks)
      next.delete(key)
    } else if (due(mark, now)) {
      if (heldByOrder(mark)) {
        if (mark.byOrder) continue
        next ??= new Map(marks)
        next.set(key, { ...mark, byOrder: true })
      } else {
        next ??= new Map(marks)
        next.set(key, { ...mark, expired: true, byOrder: false })
      }
    }
  }
  if (next) commit(next, kept)
  else schedule()
}

/**
 * One timer, for the next mark due; one already past its time (a tab restored
 * after a while) at once. A mark held by its own working order has no timer:
 * it is looked at again whenever the app hears about orders.
 */
function schedule(): void {
  if (timer !== null) clearTimeout(timer)
  timer = null
  const now = Date.now()
  let first = Number.POSITIVE_INFINITY
  for (const said of told.values()) first = Math.min(first, said.at + TOLD_MS)
  for (const mark of marks.values()) {
    if (mark.expired) first = Math.min(first, mark.sentAt + KEEP_MS)
    else if (!mark.byOrder && mark.state !== 'sending' && mark.since !== null) {
      first = Math.min(first, dueAt({ ...mark, since: mark.since }))
    }
  }
  if (first === Number.POSITIVE_INFINITY) return
  timer = setTimeout(
    () => {
      timer = null
      expireDue()
    },
    Math.max(0, first - now)
  )
}

/** Hold these rows from now: the tap. Returns the send's id, for `settleSends`. */
export function beginSends(
  kind: SentKind,
  sandbox: boolean,
  targets: SendTarget[],
  now = Date.now()
): string {
  sends += 1
  const batch = `${LOAD}.${sends}`
  const next = new Map(marks)
  const nextTold = new Map(told)
  for (const target of targets) {
    const key = keyOf(kind, sandbox, target.id)
    nextTold.delete(key) // a new tap: what an earlier one said is old news
    const before = marks.get(key)
    next.set(key, {
      // A send that sends nothing (refused) leaves the row as it was before the tap.
      previous: before ? { ...before, previous: undefined } : undefined,
      kind,
      sandbox,
      id: target.id,
      state: 'sending',
      sentAt: now,
      since: null,
      expired: false,
      was: target.was ?? null,
      seen: target.was ?? null,
      exchange: target.exchange ?? '',
      symbol: target.symbol ?? '',
      product: target.product ?? '',
      batch,
      ...(target.figures ? { figures: { ...target.figures } } : {}),
    })
  }
  commit(next, nextTold)
  return batch
}

/**
 * The answer came: a refusal lets go at once, back to what the row was before
 * the tap; otherwise the clock starts. An exit's answer that named its order
 * pins the exit to that order. `placing` (the app's 409: an earlier exit for
 * the row is still being placed) holds the row again from now, as that earlier
 * exit when this phone sent it, in the app's words. With `each`, a row named
 * there settles by its own answer, and one that sent nothing says why.
 */
export function settleSends(
  batch: string,
  outcome: SendOutcome,
  now = Date.now(),
  placed: string | readonly string[] | null = null,
  each: Readonly<Record<string, EachAnswer>> | null = null
): void {
  const named = (typeof placed === 'string' ? [placed] : (placed ?? [])).filter(Boolean)
  let next: Map<string, SentMark> | null = null
  const nextTold = new Map(told)
  for (const [key, mark] of marks) {
    if (mark.batch !== batch || mark.state !== 'sending') continue
    next ??= new Map(marks)
    const own = each?.[mark.id]
    const rowOutcome = own?.outcome ?? outcome
    const rowPlaced = own ? (own.orderids ?? []).filter(Boolean) : named
    if (rowOutcome === 'refused') {
      if (mark.previous) next.set(key, mark.previous)
      else next.delete(key)
      if (own?.reason) nextTold.set(key, { text: own.reason, at: now })
      continue
    }
    if (rowOutcome === 'placing') {
      const earlier = mark.previous ?? mark
      next.set(key, {
        ...earlier,
        previous: undefined,
        batch: mark.batch,
        state: earlier.state === 'sending' ? 'unconfirmed' : earlier.state,
        since: now,
        expired: false,
        byOrder: false,
        placingAt: now,
      })
      continue
    }
    const settled: SentMark = {
      ...mark,
      previous: undefined,
      state: rowOutcome === 'sent' ? 'sent' : 'unconfirmed',
      since: now,
      noAnswer: rowOutcome === 'unanswered',
    }
    if (rowPlaced.length > 0 && mark.kind === 'exit') {
      // Not whatever else was pushed on its side meanwhile (a stop-loss moved, say); every
      // slice of a sliced order, so the hold lasts until the last of them has ended.
      settled.orders = rowPlaced.slice(0, ORDERS_KEPT).map((id) => ({ id, at: now }))
      settled.pinned = true
    }
    if (rowPlaced.length > 0 && mark.kind === 'place') settled.placed = rowPlaced[0]
    next.set(key, settled)
  }
  if (next) commit(next, nextTold)
}

/** What a page's send handler returned, as an outcome: true and nothing said count as sent. */
export function outcomeOf(result: unknown): SendOutcome {
  const said =
    typeof result === 'object' && result !== null && 'outcome' in result
      ? (result as SentAnswer).outcome
      : result
  if (said === 'refused' || said === false) return 'refused'
  if (said === 'placing') return 'placing'
  if (said === 'unconfirmed') return 'unconfirmed'
  if (said === 'unanswered') return 'unanswered'
  return 'sent'
}

/** The orders a handler's answer says the send placed, when it names them. */
function orderIdsOf(result: unknown): string[] {
  if (typeof result !== 'object' || result === null) return []
  const { orderid, orderids } = result as SentAnswer
  const named = Array.isArray(orderids) ? orderids : [orderid]
  return named.filter((id): id is string => typeof id === 'string' && id.trim() !== '')
}

/** Each row's own answer, when a handler's answer gives them. */
function eachOf(result: unknown): Readonly<Record<string, EachAnswer>> | null {
  if (typeof result !== 'object' || result === null) return null
  const { each } = result as SentAnswer
  return typeof each === 'object' && each !== null ? each : null
}

/** Hold `targets` while `send` runs and for as long as its outcome says. */
export async function sendHeld(
  kind: SentKind,
  sandbox: boolean,
  targets: SendTarget[],
  send: () => unknown
): Promise<SendOutcome> {
  const batch = beginSends(kind, sandbox, targets)
  let outcome: SendOutcome
  let placed: string[] = []
  let each: Readonly<Record<string, EachAnswer>> | null = null
  try {
    const result = await send()
    outcome = outcomeOf(result)
    if (outcome === 'sent') placed = orderIdsOf(result)
    each = eachOf(result)
  } catch {
    // The handler itself broke: whether the order went, or is still going, is not known.
    outcome = 'unanswered'
  }
  settleSends(batch, outcome, Date.now(), placed, each)
  return outcome
}

/**
 * A position book read at `bookAt`, in the sandbox's book or the broker's. A
 * book asked for before an exit was sent says nothing about it. Flat, gone or
 * turned the other way lets the exit go; any other change in its quantity is
 * the exit working: held, with its clock started again.
 */
export function noteExitBook(
  sandbox: boolean,
  rows: Array<{ id: string; quantity: number }>,
  bookAt: number,
  now = Date.now()
): void {
  const quantities = new Map(rows.map((row) => [row.id, row.quantity]))
  let next: Map<string, SentMark> | null = null
  for (const [key, mark] of marks) {
    if (mark.kind !== 'exit' || mark.sandbox !== sandbox || bookAt < mark.sentAt) continue
    const quantity = quantities.get(mark.id)
    const was = mark.was ?? quantity ?? 0
    if (quantity === undefined || quantity === 0 || Math.sign(quantity) !== Math.sign(was)) {
      next ??= new Map(marks)
      next.delete(key)
    } else if (quantity !== mark.seen) {
      next ??= new Map(marks)
      // Nearer flat is the exit working, even one whose time had run out;
      // further from it is another order (an Add), which starts nothing.
      const nearer = Math.abs(quantity) < Math.abs(mark.seen ?? was)
      next.set(
        key,
        nearer
          ? {
              ...mark,
              seen: quantity,
              since: mark.state === 'sending' ? null : now,
              expired: false,
              byOrder: false,
            }
          : { ...mark, seen: quantity }
      )
    }
  }
  if (next) commit(next)
}

/** An order book as shown: a cancel whose order is final, or gone, lets go. */
export function noteCancelBook(
  sandbox: boolean,
  orders: ReadonlyArray<{ orderid: string; order_status: string }>
): void {
  const status = new Map(orders.map((order) => [String(order.orderid), order.order_status]))
  let next: Map<string, SentMark> | null = null
  for (const [key, mark] of marks) {
    if (mark.kind !== 'cancel' || mark.sandbox !== sandbox) continue
    const now = status.get(mark.id)
    if (now === undefined || isFinalStatus(now)) {
      next ??= new Map(marks)
      next.delete(key)
    }
  }
  if (next) commit(next)
}

/** A working order as this tab's last book showed it, and when its figures last moved there (F4). */
interface ShownOrder {
  figures: OrderFigures
  movedAt: number | null
}
/** Live's book, then the sandbox's. Each read replaces its own, so it never outgrows the book. */
const shownOrders: [Map<string, ShownOrder>, Map<string, ShownOrder>] = [new Map(), new Map()]

function sameFigures(a: OrderFigures, b: OrderFigures): boolean {
  return a.quantity === b.quantity && a.price === b.price && a.trigger_price === b.trigger_price
}

/**
 * An order book as shown (M1): a modify whose order it shows changed from the
 * figures sent from, ended or gone lets go, in flight or not. The same figures
 * hold it: the book has not caught up, or the change has not landed yet.
 */
export function noteModifyBook(
  sandbox: boolean,
  orders: ReadonlyArray<{
    orderid: unknown
    order_status: string
    quantity: unknown
    price: unknown
    trigger_price: unknown
  }>,
  at = Date.now()
): void {
  // F4: what a change pushed from elsewhere is told from.
  const before = shownOrders[sandbox ? 1 : 0]
  const showing = new Map<string, ShownOrder>()
  for (const order of orders) {
    const id = String(order.orderid ?? '').trim()
    if (!id || isFinalStatus(order.order_status)) continue
    const figures = orderFigures(order)
    const had = before.get(id)
    const moved = had !== undefined && !sameFigures(had.figures, figures)
    showing.set(id, { figures, movedAt: moved ? at : (had?.movedAt ?? null) })
  }
  shownOrders[sandbox ? 1 : 0] = showing
  let next: Map<string, SentMark> | null = null
  for (const [key, mark] of marks) {
    if (mark.kind !== 'modify' || mark.sandbox !== sandbox) continue
    const row = orders.find((order) => String(order.orderid ?? '').trim() === mark.id)
    const now = row && !isFinalStatus(row.order_status) ? orderFigures(row) : null
    const was = mark.figures
    if (now !== null && (was === undefined || sameFigures(now, was))) continue
    next ??= new Map(marks)
    next.delete(key)
  }
  if (next) commit(next)
}

/**
 * The server has just said that an order was changed (F4): its push goes to every tab and device,
 * the one that sent the change too.
 *
 * - A change this tab has on its way is left to its own answer; one whose answer was lost is now
 *   known to have gone.
 * - Otherwise the order's Modify is held here until this tab's book shows the change, from the
 *   figures it shows now. Not when they moved a moment ago: the broker's own push came first and
 *   the change is on the screen. Nor for an order no book of this tab has shown working: the
 *   screen that opens next reads it afresh.
 */
export function noteModifyPushed(sandbox: boolean, orderid: unknown, now = Date.now()): void {
  const id = String(orderid ?? '').trim()
  if (!id) return
  const key = keyOf('modify', sandbox, id)
  const own = marks.get(key)
  if (isHeld(own)) {
    if (own.state !== 'unconfirmed') return
    commit(new Map(marks).set(key, { ...own, state: 'sent', since: now, noAnswer: false }))
    return
  }
  const known = shownOrders[sandbox ? 1 : 0].get(id)
  if (!known || (known.movedAt !== null && now - known.movedAt < BOOK_LAG_MS)) return
  commit(
    new Map(marks).set(key, {
      kind: 'modify',
      sandbox,
      id,
      state: 'sent',
      sentAt: now,
      since: now,
      expired: false,
      was: null,
      seen: null,
      exchange: '',
      symbol: '',
      product: '',
      batch: '',
      figures: { ...known.figures },
      elsewhere: true,
    })
  )
}

/**
 * A GTT book as shown (B1): a GTT's cancel whose trigger is gone from it, or
 * can no longer be changed (it fired, expired or was cancelled), lets go.
 */
export function noteGttBook(
  sandbox: boolean,
  gtts: ReadonlyArray<{ id: string; working: boolean }>
): void {
  const working = new Map(gtts.map((gtt) => [gtt.id, gtt.working]))
  let next: Map<string, SentMark> | null = null
  for (const [key, mark] of marks) {
    if (mark.kind !== 'gtt' || mark.sandbox !== sandbox) continue
    if (working.get(mark.id) !== true) {
      next ??= new Map(marks)
      next.delete(key)
    }
  }
  if (next) commit(next)
}

/**
 * An order book as shown (read, or with a pushed order folded in): a placed
 * stop or target whose own order it lists lets go, whatever the order's
 * status. From there the book speaks for it: working, it is offered as Modify;
 * rejected, the button opens again.
 */
export function notePlacedOrders(
  sandbox: boolean,
  orders: ReadonlyArray<{ orderid: unknown }>
): void {
  let listed: Set<string> | null = null
  let next: Map<string, SentMark> | null = null
  for (const [key, mark] of marks) {
    if (mark.kind !== 'place' || mark.sandbox !== sandbox || !mark.placed) continue
    listed ??= new Set(orders.map((order) => String(order.orderid ?? '').trim()))
    if (!listed.has(mark.placed)) continue
    next ??= new Map(marks)
    next.delete(key)
  }
  if (next) commit(next)
}

/**
 * A pushed order on an exit's closing side, since it was sent, is that exit's
 * own; a pushed final status ends its order's cancel; and any news of orders
 * may end an exit's wait.
 */
function onOrders(frame: OrderUpdateFrame | null): void {
  const orderid = frame ? String(frame.orderid ?? '').trim() : ''
  const status = frame ? bookStatus(frame.order_status) : null
  let next: Map<string, SentMark> | null = null
  if (frame && orderid) {
    const now = Date.now()
    for (const [key, mark] of marks) {
      const match = mark.expired || mark.pinned ? null : matchOf(mark)
      if (!match || mark.orders?.some((order) => order.id === orderid)) continue
      if (!closingOrder(orderid, match)) continue
      next ??= new Map(marks)
      const orders = [...(mark.orders ?? []), { id: orderid, at: now }].slice(-ORDERS_KEPT)
      next.set(key, { ...mark, orders })
    }
  }
  if (frame && orderid && status && isFinalStatus(status)) {
    // A cancel ends with its order; so does a modify (M1): nothing of it can change any more.
    for (const sandbox of [false, true])
      for (const kind of ['cancel', 'modify'] as const) {
        const key = keyOf(kind, sandbox, orderid)
        if (marks.has(key) && frameFitsMode(frame, sandbox ? 'analyzer' : 'live')) {
          next ??= new Map(marks)
          next.delete(key)
        }
      }
  }
  if (next) commit(next)
  expireDue()
}

/**
 * An order book read at `askedAt` for one book, the sandbox's or the
 * broker's: an exit's own order it does not list, though pushed well before
 * the read, is not working there, and stops holding the exit.
 */
export function noteExitOrders(
  sandbox: boolean,
  orders: ReadonlyArray<{ orderid: unknown }>,
  askedAt: number
): void {
  const listed = new Set(orders.map((order) => String(order.orderid ?? '').trim()))
  let next: Map<string, SentMark> | null = null
  for (const [key, mark] of marks) {
    if (mark.kind !== 'exit' || mark.sandbox !== sandbox || mark.expired || !mark.orders) continue
    const kept = mark.orders.filter(
      (order) => listed.has(order.id) || order.at > askedAt - BOOK_LAG_MS
    )
    if (kept.length === mark.orders.length) continue
    next ??= new Map(marks)
    next.set(key, { ...mark, orders: kept })
  }
  if (next) commit(next)
  expireDue()
}

/** What is known of an exit's own orders: each one's last status, pushed or read. */
export function exitOrderStatuses(mark: SentMark): string[] {
  const statuses: string[] = []
  for (const { id } of mark.orders ?? []) {
    const status = orderStatusOf(id)
    if (status !== null) statuses.push(status)
  }
  return statuses
}

onOrderMemory(onOrders)
marks = load(Date.now())
// A tab restored after a while: what is past its time is settled now, not at the next order news.
expireDue()

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

function snapshot(): ReadonlyMap<string, SentMark> {
  return marks
}

/** The marks as they stand, for a tap that must not wait for a redraw. */
export function sentMarksNow(): ReadonlyMap<string, SentMark> {
  return marks
}

/** Every exit and cancel held or remembered, app-wide; redraws when they change. */
export function useSentMarks(): ReadonlyMap<string, SentMark> {
  return useSyncExternalStore(subscribe, snapshot, snapshot)
}

function toldSnapshot(): ReadonlyMap<string, Told> {
  return told
}

/** Why the last send of several sent nothing for each row it said so of; redraws when it changes. */
export function useSentTold(): ReadonlyMap<string, Told> {
  return useSyncExternalStore(subscribe, toldSnapshot, toldSnapshot)
}

/** Tests only: forget every mark, here and in the tab's storage. */
export function resetSentForTests(): void {
  if (timer !== null) clearTimeout(timer)
  timer = null
  marks = new Map()
  told = new Map()
  for (const showing of shownOrders) showing.clear()
  try {
    sessionStorage.removeItem(STORAGE_KEY)
  } catch {
    // Nothing to forget.
  }
  for (const listener of [...listeners]) listener()
}
