/**
 * Stop, Target and Exit part on a position (M5.20, M6.9; N9.3), and the line
 * that says what protects it.
 *
 * Entry points, not an order path: each button opens the app's own order
 * ticket already filled in (`books/positionOrders.ts` says where it starts),
 * and the ticket sends what its boxes hold after its own Place. A stop or a
 * target that is already working is changed with the Orders page's own modify:
 * on the Positions sheet and on a chart line's sheet, Modify stop (or Modify
 * target) opens that order's modify sheet right there when one order covers
 * the position (N14.2, `OrderModifySheet`, the same call and the same hold as
 * Modify in Orders), and links to Orders when several do; each order's line
 * links to its own sheet there, with its Modify and Cancel.
 * Nothing here sends, modifies or cancels anything by itself.
 *
 * What covers a position is the shared rule's answer (`books/cover.ts`), from
 * the positions on the page and the order book read beside them
 * (`useSideBook.ts`). Until the order book has been read, Stop and Target
 * wait: a second stop on top of one already working is what the rule exists
 * to prevent.
 *
 * A stop or a target just placed holds its button as sent (`books/sent.ts`, kind `place`;
 * v0.23.0 review H2): the order book is read again at once, since a Place of the page's own is
 * no order event when the push connection is down, and the button stays "Stop sent" until the
 * book shows that order or the hold's own time ends. One that may have reached the broker
 * without an answer closes the ticket and holds the same way, saying "not confirmed".
 */
import { useQuery } from '@tanstack/react-query'
import { Scissors, Shield, ShieldCheck, ShieldOff, Target, TriangleAlert } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router'
import { PlaceOrderDialog } from '@/components/trading/PlaceOrderDialog'
import { cn } from '@/lib/utils'
import {
  coverOfBooks,
  type InstrumentCover,
  instrumentKey,
  rowCovered,
} from '@/sudarshan/books/coverBooks'
import { type BookOrder, pushedStatuses } from '@/sudarshan/books/orderFold'
import {
  distanceUsed,
  isOption,
  type PositionOrder,
  partTicket,
  stopTicket,
  targetTicket,
  ticketProps,
} from '@/sudarshan/books/positionOrders'
import {
  beginSends,
  isHeld,
  notePlacedOrders,
  placeId,
  placeMark,
  type SentMark,
  settleSends,
  useSentMarks,
} from '@/sudarshan/books/sent'
import { READ_TIMEOUT_MS } from '@/sudarshan/books/useBookSync'
import { type SideBook, useOrdersBook } from '@/sudarshan/books/useSideBook'
import { soldAmong } from '@/sudarshan/ticket/held'
import { contractOf } from '@/sudarshan/watchlist/api'
import type { Order, Position } from '@/types/trading'
import { figure, units } from './format'
import {
  modifyHeldWords,
  modifyMark,
  OrderModifySheet,
  settleModifyMarks,
  useModifyMarks,
} from './ModifySheet'
import { ActionWords, OUTLINED, price, useSandbox } from './parts'

// ---------------------------------------------------------------------------
// The distance last used, per kind of instrument, on this phone.

export const DISTANCE_KEY = 'sudarshan-position-distance'
type Distances = { option?: number; other?: number }
let memory: Distances = {}

function distances(): Distances {
  try {
    const parsed = JSON.parse(localStorage.getItem(DISTANCE_KEY) ?? '{}') as unknown
    return parsed && typeof parsed === 'object' ? (parsed as Distances) : {}
  } catch {
    return memory
  }
}

export function rememberedDistance(option: boolean): number | null {
  const value = distances()[option ? 'option' : 'other']
  return typeof value === 'number' ? value : null
}

export function rememberDistance(option: boolean, distance: number): void {
  memory = { ...distances(), [option ? 'option' : 'other']: distance }
  try {
    localStorage.setItem(DISTANCE_KEY, JSON.stringify(memory))
  } catch {
    // Storage blocked: the distance lasts for the visit.
  }
}

// ---------------------------------------------------------------------------
// What covers each position, for the page.

export interface PositionCover {
  /** The order book read beside the positions. */
  orders: SideBook<Order>
  /** `ready` once both books are read for the mode on screen. */
  state: 'reading' | 'failed' | 'ready'
  byInstrument: Map<string, InstrumentCover>
}

/** When the app heard an order fill, if it did. */
function heardFilled(orderid: string): number | null {
  const pushed = pushedStatuses().get(orderid)
  return pushed && pushed.order_status === 'complete' ? pushed.at : null
}

/** The page's positions against the order book: one read beside the page's own, kept in step. */
export function usePositionCover({
  positions,
  bookAt,
  apiKey,
}: {
  positions: readonly Position[]
  /** When the positions were asked for; null until they are read. */
  bookAt: number | null
  apiKey: string | null
}): PositionCover {
  const orders = useOrdersBook({ apiKey })
  const read = bookAt !== null && orders.at !== null
  const byInstrument = useMemo(
    () => coverOfBooks(read ? positions : null, read ? orders.rows : null, heardFilled),
    [read, positions, orders.rows]
  )
  return {
    orders,
    state: read ? 'ready' : orders.failed ? 'failed' : 'reading',
    byInstrument,
  }
}

/** What a question over the whole book knows of the orders it decides on. */
export interface AskedCover {
  /** The books, once a read asked since the question opened has answered; undefined until then. */
  cover: PositionCover | undefined
  /** That read has not answered yet, or could not be made; null once it has (or nothing asks). */
  orders: 'reading' | 'failed' | null
}

const NOT_ASKED: AskedCover = { cover: undefined, orders: null }

/**
 * v0.25.0 (held review F5), and v0.26.0 on the phone too: the order book read again as Exit all's
 * question opens (`open`), which decides on that read. The book beside the positions has no timer
 * of its own, so a stop cancelled outside the app with no push stays in it, and the question said
 * "This closes nothing" over a position it would close.
 *
 * The read is the page's own (`cover.orders`), so the cards follow it as well, and a pushed order
 * update moves both at once; a read asked before the question opened never decides it. When it
 * fails, or has not answered in `READ_TIMEOUT_MS`, `orders` says `failed` until a later one lands:
 * the question says so and Exit all stays on, since the server reads both books itself before it
 * sends anything. Live only: in Analyze no order holds an exit back, so nothing is read.
 */
export function useAskedCover(cover: PositionCover | undefined, open: boolean): AskedCover {
  const sandbox = useSandbox()
  const asking = open && !sandbox
  const [asked, setAsked] = useState<{ after: number; answered: boolean; late: boolean } | null>(
    null
  )
  const orders = useRef(cover?.orders)
  orders.current = cover?.orders
  useEffect(() => {
    if (!asking) return
    let over = false
    const note = (what: 'answered' | 'late') => {
      if (!over) setAsked((now) => now && { ...now, [what]: true })
    }
    // Asking drops the answer of any read begun before it: what is shown next is this or newer.
    setAsked({ after: orders.current?.reads ?? 0, answered: false, late: false })
    const timer = setTimeout(() => note('late'), READ_TIMEOUT_MS)
    void Promise.resolve(orders.current?.refresh()).finally(() => note('answered'))
    return () => {
      over = true
      clearTimeout(timer)
      setAsked(null)
    }
  }, [asking])
  if (!asking) return NOT_ASKED
  if (asked !== null && cover?.state === 'ready' && (cover.orders.reads ?? 0) > asked.after) {
    return { cover, orders: null }
  }
  // Answered and dropped for a newer read of the page's own: that one is on its way.
  const failed = asked !== null && (asked.late || (asked.answered && cover?.orders.failed === true))
  return { cover: undefined, orders: failed ? 'failed' : 'reading' }
}

/**
 * The same answer for a screen that already holds both books (the phone chart): nothing more
 * is read. `at` is when the books were asked for, null until they are read.
 */
export function coverFromBooks(books: {
  positions: readonly Position[]
  orders: Order[]
  at: number | null
  failed: boolean
  refresh: () => Promise<void>
}): PositionCover {
  const read = books.at !== null
  return {
    orders: { rows: books.orders, at: books.at, failed: books.failed, refresh: books.refresh },
    state: read ? 'ready' : books.failed ? 'failed' : 'reading',
    byInstrument: coverOfBooks(
      read ? books.positions : null,
      read ? books.orders : null,
      heardFilled
    ),
  }
}

export function coverFor(
  cover: PositionCover,
  position: Pick<Position, 'exchange' | 'symbol'>
): InstrumentCover | undefined {
  return cover.byInstrument.get(instrumentKey(position.exchange, position.symbol))
}

/** `soldAmong`, asked of a position's own books. */
export function soldBeside(
  cover: Pick<PositionCover, 'byInstrument'>,
  exchange: string,
  symbol: string
): string | null {
  return soldAmong(cover.byInstrument.values(), exchange, symbol)
}

// ---------------------------------------------------------------------------
// Words.

const rupee = (value: unknown, exchange: string): string => `₹${price(figure(value), exchange)}`

/** "sell 65 if it falls to ₹88.00", "buy 65 at ₹88.00": what a working closing order does. */
export function closingWords(order: BookOrder, remaining: number): string {
  const verb = order.action === 'SELL' ? 'sell' : 'buy'
  if (order.pricetype === 'SL' || order.pricetype === 'SL-M') {
    const way = order.action === 'SELL' ? 'falls' : 'rises'
    return `${verb} ${units(remaining)} if it ${way} to ${rupee(order.trigger_price, order.exchange)}`
  }
  return `${verb} ${units(remaining)} at ${rupee(order.price, order.exchange)}`
}

export interface CoverWords {
  text: string
  /**
   * `none`: no stop at all. `over`: closing orders for more than is held. `reached`: the price
   * is past a stop that still works, so it is not filled.
   */
  state: 'none' | 'ok' | 'over' | 'reached'
}

/** What a stop reached and not filled needs of the trader (E68). */
const REACHED_NEXT = 'Exit, or change the order.'

/** A stop that is going to fill does so within a second or two of its trigger. */
export const REACHED_AFTER_MS = 5000
/** Order id to when the price was first seen past its trigger. */
const pastSince = new Map<string, number>()

/**
 * Whether a stop was reached and jumped over (E68): the price has stood past its trigger for
 * `REACHED_AFTER_MS` and the order still works, so its limit protects nothing until it fills. Not
 * at the first price past it: that stop is about to fill, and the book is a moment behind. Asked
 * only of a price that is live; one that is not says nothing either way.
 */
function reached(order: BookOrder, last: number | null, now: number): boolean {
  const trigger = Number(order.trigger_price)
  if (last === null || !(last > 0) || !(trigger > 0)) return false
  if (!(order.action === 'SELL' ? last < trigger : last > trigger)) {
    pastSince.delete(order.orderid)
    return false
  }
  const since = pastSince.get(order.orderid)
  if (since === undefined) pastSince.set(order.orderid, now)
  return since !== undefined && now - since >= REACHED_AFTER_MS
}

/**
 * The card's line: "Stop ₹88.00 for 65 · Target ₹132.00 for 65", "Stop ₹88.00
 * covers 65 of 130", "No stop", "Stop ₹88.00 reached, not filled: it waits at ₹87.10". Null while
 * the books cannot say. `last`: the last price while it is live, else null.
 */
export function coverWords(
  entry: InstrumentCover | undefined,
  position: Pick<Position, 'product' | 'quantity' | 'exchange'>,
  last: number | null = null,
  now: number = Date.now()
): CoverWords | null {
  const held = Math.abs(Number(position.quantity) || 0)
  if (!entry?.answer.checked || held === 0) return null
  const part = (kind: 'stop' | 'target'): { text: string; over: boolean } | null => {
    const ids = (kind === 'stop' ? entry.answer.stops : entry.answer.targets).filter((id) =>
      entry.working.has(id)
    )
    const covered = rowCovered(entry, position.product, kind)
    if (ids.length === 0 || covered === 0) return null
    const name = kind === 'stop' ? 'Stop' : 'Target'
    const first = entry.working.get(ids[0]) as BookOrder
    const at = kind === 'stop' ? first.trigger_price : first.price
    const lead =
      ids.length === 1 ? `${name} ${rupee(at, position.exchange)}` : `${ids.length} ${kind}s`
    if (covered > held) {
      return {
        text: `${lead} for ${units(covered)}, ${units(covered - held)} more than you hold`,
        over: true,
      }
    }
    const verb = ids.length === 1 ? 'covers' : 'cover'
    return {
      text:
        covered === held
          ? `${lead} for ${units(covered)}`
          : `${lead} ${verb} ${units(covered)} of ${units(held)}`,
      over: false,
    }
  }
  const stop = part('stop')
  const target = part('target')
  const stops = entry.answer.stops.flatMap((id) => entry.working.get(id) ?? [])
  const past = stop ? stops.filter((order) => reached(order, last, now)) : []
  if (past.length > 0) {
    const limit = Number(past[0].price)
    const lead =
      stops.length > 1
        ? `${past.length} of ${stops.length} stops reached, not filled`
        : `Stop ${rupee(past[0].trigger_price, position.exchange)} reached, not filled${
            limit > 0 ? `: it waits at ${rupee(limit, position.exchange)}` : ''
          }`
    return { text: `${lead}. ${REACHED_NEXT}`, state: 'reached' }
  }
  const text = [stop?.text ?? 'No stop', target?.text].filter(Boolean).join(' · ')
  return { text, state: stop?.over || target?.over ? 'over' : stop ? 'ok' : 'none' }
}

/** The card's cover line: plain ink with a sign, never colour alone. */
export function CoverLine({ text, state }: { text: string; state: CoverWords['state'] }) {
  const warns = state === 'over' || state === 'reached'
  const Icon = warns ? TriangleAlert : state === 'ok' ? ShieldCheck : ShieldOff
  return (
    <span
      data-cover={state}
      className={cn(
        'flex items-start gap-1.5 text-xs leading-snug font-medium',
        warns
          ? 'font-semibold text-[color:var(--warning-text)]'
          : state === 'ok'
            ? 'text-[color:var(--text-secondary)]'
            : 'text-[color:var(--text-primary)]'
      )}
    >
      <Icon aria-hidden="true" className="mt-px size-3.5 shrink-0" />
      <span className="min-w-0">{text}</span>
    </span>
  )
}

// ---------------------------------------------------------------------------
// The sheet's row.

/** A working order's own sheet on the Orders page, with its Modify and Cancel. */
export const orderLink = (orderid: string): string =>
  `/orderbook?row=${encodeURIComponent(orderid)}`

/** How long after a Place the order book is read once more, if it has not shown the order yet. */
export const PLACED_REREAD_MS = 2_000

/** How long after its tap a placed stop or target whose hold ran out is still spoken of. */
export const PLACED_SAID_MS = 10 * 60_000

const clock = (at: number): string =>
  new Date(at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false })

/**
 * What a placed stop's or target's hold says under the buttons. Null when the answer named the
 * order and the hold is still open: the button's own "Stop sent" says it.
 */
export function placedWords(
  name: 'Stop' | 'Target',
  mark: SentMark | undefined,
  sandbox: boolean
): string | null {
  if (!mark || mark.state === 'sending') return null
  const lower = name.toLowerCase()
  const where = sandbox ? 'the sandbox' : 'Upstox'
  if (mark.expired) {
    // An old one says nothing: the cover line and Orders are what stand now.
    if (Date.now() - mark.sentAt > PLACED_SAID_MS) return null
    return mark.state === 'sent'
      ? `The ${lower} sent at ${clock(mark.sentAt)} is not in your orders yet. Check Orders before placing another.`
      : `The ${lower} sent at ${clock(mark.sentAt)} was not confirmed: it may have reached ${where}. Check Orders before placing another.`
  }
  if (mark.state === 'sent') return `${name} sent: waiting for your orders to show it.`
  return `${name} not confirmed: it may have reached ${where}. Check Orders before placing another.`
}

// `min-w-fit` (E48): one that has no room for its words goes to the next row, never past its edge.
const BUTTON = cn(OUTLINED, 'min-w-fit flex-1 gap-1.5 px-2 whitespace-nowrap')
// "Modify target" fills a third of a phone's width by itself: its icon is a wide screen's.
const MODIFY_ICON = 'size-4 shrink-0 max-md:hidden'
const NOTE = 'text-xs leading-snug font-medium text-[color:var(--text-secondary)]'
const LINK =
  'inline-flex min-h-12 items-center font-semibold text-[color:var(--brand)] underline underline-offset-2'

export function PositionActions({
  position,
  ltp,
  live = false,
  apiKey,
  sandbox,
  cover,
  exitHeld,
  modifyHere = false,
}: {
  position: Position
  /** The last price the card shows, moving with ticks; null when there is none. */
  ltp: number | null
  /** Whether that price is live: only then may it say that a stop was reached (E68). */
  live?: boolean
  apiKey: string | null
  sandbox: boolean
  cover: PositionCover
  /** An exit for the position is on its way: nothing more is offered for it meanwhile. */
  exitHeld: boolean
  /**
   * N14.2: Modify stop (or target) for the one order covering the position opens its modify
   * sheet here (the Positions sheet and the chart's line sheet both pass it). Left out it links
   * to that order in Orders.
   */
  modifyHere?: boolean
}) {
  const { symbol, exchange } = position
  const contract = useQuery({
    queryKey: ['sudarshan', 'contract', exchange, symbol],
    queryFn: () => contractOf(apiKey ?? '', symbol, exchange),
    enabled: apiKey !== null,
    staleTime: 6 * 60 * 60_000,
    retry: false,
  })
  const entry = coverFor(cover, position)
  const checked = cover.state === 'ready' && entry?.answer.checked === true
  const option = isOption(symbol, exchange)
  // The ticket as it stood at the tap: a tick or a book read under an open ticket changes nothing in it.
  const [ticket, setTicket] = useState<PositionOrder | null>(null)
  const placed = useRef<{ orderid: string; kind: 'stop' | 'target'; average: number } | null>(null)
  // The hold of a stop or a target placed from here (review H2): app-wide, kept across a reload.
  const marks = useSentMarks()
  const holdOf = (kind: 'stop' | 'target') =>
    placeMark(marks, sandbox, placeId(`${exchange}:${symbol}:${position.product}`, kind))
  const stopMark = holdOf('stop')
  const targetMark = holdOf('target')
  const batch = useRef<string | null>(null)
  const reread = useRef<ReturnType<typeof setTimeout> | null>(null)
  const refreshNow = useRef(cover.orders.refresh)
  refreshNow.current = cover.orders.refresh
  useEffect(
    () => () => {
      if (reread.current !== null) clearTimeout(reread.current)
    },
    []
  )
  // Read the order book at once, and once more a little later: Upstox's book can lag its answer.
  const readOrdersAgain = () => {
    void refreshNow.current()
    if (reread.current !== null) clearTimeout(reread.current)
    reread.current = setTimeout(() => {
      reread.current = null
      void refreshNow.current()
    }, PLACED_REREAD_MS)
  }
  // The book shows the order that was placed: its hold ends, and the cover rule speaks for it.
  const orderRows = cover.state === 'ready' ? cover.orders.rows : null
  useEffect(() => {
    if (orderRows && (stopMark?.placed || targetMark?.placed)) notePlacedOrders(sandbox, orderRows)
  }, [orderRows, sandbox, stopMark?.placed, targetMark?.placed])
  // N14.2: the one working stop or target whose modify sheet is open here, and the changes not
  // confirmed (the Orders page's own marks), which a book read here may show landed.
  const [modifying, setModifying] = useState<BookOrder | null>(null)
  const changes = useModifyMarks()
  useEffect(() => {
    if (orderRows) settleModifyMarks(sandbox, orderRows)
  }, [orderRows, sandbox])

  // The distance of the stop or target just placed, once the book shows the order, is where the
  // next one starts (per kind of instrument, on this phone).
  const working = entry?.working
  useEffect(() => {
    const sent = placed.current
    const order = sent ? working?.get(sent.orderid) : undefined
    if (!sent || !order) return
    placed.current = null
    const at = sent.kind === 'stop' ? order.trigger_price : order.price
    const distance = distanceUsed(Number(at) || 0, sent.average)
    if (distance !== null) rememberDistance(option, distance)
  }, [working, option])

  const sizes = contract.data ?? null
  const prefs = { distance: rememberedDistance(option) }
  // Sized from what is held as the books work it out (a fill the row does not show yet included).
  const heldNow = entry?.held?.[position.product.toUpperCase()]
  const row = heldNow === undefined ? position : { ...position, quantity: heldNow }
  const stop =
    sizes && entry && checked
      ? stopTicket(row, sizes, rowCovered(entry, position.product, 'stop'), prefs)
      : null
  const target =
    sizes && entry && checked
      ? targetTicket(row, sizes, rowCovered(entry, position.product, 'target'), prefs)
      : null
  const part = sizes ? partTicket(row, sizes, ltp) : null
  // What the ticket's margin line weighs a new exit against (E45).
  const beside =
    checked && entry
      ? {
          resting:
            rowCovered(entry, position.product, 'stop') +
            rowCovered(entry, position.product, 'target'),
          sold: soldBeside(cover, position.exchange, position.symbol),
        }
      : null
  const stops = checked && entry ? entry.answer.stops.filter((id) => entry.working.has(id)) : []
  const targets = checked && entry ? entry.answer.targets.filter((id) => entry.working.has(id)) : []
  const words = coverWords(entry, position, live ? ltp : null)

  const action = (
    label: string,
    Icon: typeof Shield,
    order: PositionOrder | null,
    covering: string[],
    mark?: SentMark
  ) => {
    // Covered in full already: its order is changed, never doubled here. One order opens its
    // modify sheet right here (N14.2); several are changed in Orders, where they stand together.
    const one = modifyHere && covering.length === 1 ? entry?.working.get(covering[0]) : undefined
    if (order === null && covering.length > 0 && checked && one) {
      return (
        <button
          type="button"
          aria-haspopup="dialog"
          data-action={label}
          disabled={exitHeld}
          onClick={() => setModifying(one)}
          className={BUTTON}
        >
          <Icon aria-hidden="true" className={MODIFY_ICON} />
          <ActionWords sandbox={sandbox}>{`Modify ${label.toLowerCase()}`}</ActionWords>
        </button>
      )
    }
    if (order === null && covering.length > 0 && checked) {
      return (
        <Link to={orderLink(covering[0])} className={BUTTON} data-action={label}>
          <Icon aria-hidden="true" className={MODIFY_ICON} />
          Modify {label.toLowerCase()}
        </Link>
      )
    }
    // Placed a moment ago and not in the book yet: held as sent, never offered a second time.
    if (isHeld(mark)) {
      return (
        <button
          type="button"
          data-action={label}
          data-held={mark.state}
          disabled
          className={BUTTON}
        >
          <Icon aria-hidden="true" className="size-4 shrink-0" />
          {mark.state === 'sending' ? `Sending ${label.toLowerCase()}` : `${label} sent`}
        </button>
      )
    }
    return (
      <button
        type="button"
        aria-haspopup="dialog"
        data-action={label}
        disabled={order === null || exitHeld}
        onClick={() => setTicket(order)}
        className={BUTTON}
      >
        <Icon aria-hidden="true" className="size-4 shrink-0" />
        <ActionWords sandbox={sandbox}>{label}</ActionWords>
      </button>
    )
  }

  return (
    <section aria-label="Protect or reduce this position" className="flex flex-col gap-1.5">
      <div className="flex flex-wrap gap-2">
        {action('Stop', Shield, stop, stops, stopMark)}
        {action('Target', Target, target, targets, targetMark)}
        {action('Exit part', Scissors, part, [])}
      </div>
      {(
        [
          ['Stop', stopMark, stops],
          ['Target', targetMark, targets],
        ] as const
      ).map(([name, mark, covering]) => {
        // Once the book shows a working order of that kind, its own line below says it.
        const text = covering.length > 0 ? null : placedWords(name, mark, sandbox)
        return text ? (
          <p
            key={name}
            data-placed={name}
            className={cn(
              NOTE,
              'flex flex-wrap items-center gap-x-2',
              mark?.state !== 'sent' || mark.expired ? 'text-[color:var(--warning-text)]' : ''
            )}
          >
            {(mark?.state !== 'sent' || mark.expired) && (
              <TriangleAlert aria-hidden="true" className="size-3.5 shrink-0" />
            )}
            <span className="min-w-0 flex-1">{text}</span>
            <Link to="/orderbook" className={LINK}>
              Open Orders
            </Link>
          </p>
        ) : null
      })}
      {/* One lot has no part to leave (v0.23.0 phone review L5): its ticket is for all of it, and says so here first. */}
      {part !== null && part.quantity >= Math.abs(Number(row.quantity) || 0) && (
        <p className={NOTE} data-part-note="true">
          You hold one {(sizes?.lotSize ?? 1) > 1 ? 'lot' : 'share'}: Exit part opens a limit order
          for all of it.
        </p>
      )}
      {cover.state === 'reading' && (
        <p className={NOTE}>Reading your orders: Stop and Target wait for them.</p>
      )}
      {cover.state === 'failed' && (
        <p
          className={cn(
            NOTE,
            'flex flex-wrap items-center gap-x-2 text-[color:var(--warning-text)]'
          )}
        >
          Your orders could not be read, so Stop and Target stay shut: one may already be working.
          <button type="button" onClick={() => void cover.orders.refresh()} className={LINK}>
            Try again
          </button>
        </p>
      )}
      {/* The lines below say each working order in full; the short line is for when there is no stop, or too much. */}
      {words && (stops.length === 0 || words.state === 'over' || words.state === 'reached') && (
        <CoverLine text={words.text} state={words.state} />
      )}
      {checked && entry && (stops.length > 0 || targets.length > 0) && (
        <ul aria-label="Working orders that close this position" className="flex flex-col">
          {[
            ...stops.map((id) => ['Stop', id] as const),
            ...targets.map((id) => ['Target', id] as const),
          ].map(([name, id]) => {
            const order = entry.working.get(id) as BookOrder
            // N14.2: a change of it not confirmed, as its card in Orders says it.
            const unconfirmed = modifyHeldWords(modifyMark(changes, sandbox, id))
            return (
              <li
                key={id}
                className={cn(NOTE, 'flex flex-wrap items-center justify-between gap-x-3')}
              >
                <span>
                  {name}: {closingWords(order, entry.remaining.get(id) ?? Number(order.quantity))}
                </span>
                <Link to={orderLink(id)} className={LINK}>
                  Modify or cancel
                </Link>
                {unconfirmed && (
                  <span
                    data-sent="unconfirmed"
                    className="flex w-full items-start gap-1.5 text-[color:var(--warning-text)]"
                  >
                    <TriangleAlert aria-hidden="true" className="mt-px size-3.5 shrink-0" />
                    {unconfirmed}
                  </span>
                )}
              </li>
            )
          })}
        </ul>
      )}
      {modifying && (
        <OrderModifySheet
          order={modifying}
          orders={cover.orders.rows}
          position={Number(row.quantity) !== 0 ? row : null}
          apiKey={apiKey}
          refresh={() => void cover.orders.refresh()}
          onClose={() => setModifying(null)}
        />
      )}
      {ticket && sizes && (
        <PlaceOrderDialog
          open
          onOpenChange={(next) => {
            if (!next) setTicket(null)
          }}
          {...ticketProps(row, sizes, ticket, beside)}
          warnPassedTrigger={ticket.kind === 'stop'}
          strategy="Positions"
          onSend={() => {
            batch.current =
              ticket.kind === 'part'
                ? null
                : beginSends('place', sandbox, [
                    {
                      id: placeId(`${exchange}:${symbol}:${position.product}`, ticket.kind),
                      exchange,
                      symbol,
                      product: position.product,
                    },
                  ])
          }}
          onSuccess={(orderid) => {
            if (ticket.kind !== 'part') {
              placed.current = { orderid, kind: ticket.kind, average: position.average_price }
            }
            if (batch.current) settleSends(batch.current, 'sent', Date.now(), orderid)
            batch.current = null
            // A Place of the page's own is no order event: read the book for it now.
            readOrdersAgain()
          }}
          onError={(_message, outcome = 'refused') => {
            if (batch.current) settleSends(batch.current, outcome)
            batch.current = null
            if (outcome === 'refused') return
            // It may have reached the broker: the ticket closes, so Place is not pressed again
            // on top of it, and the book is read for what became of it.
            setTicket(null)
            readOrdersAgain()
          }}
        />
      )}
    </section>
  )
}
