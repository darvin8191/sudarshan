/**
 * Stop, Target and Exit part on a position (M5.20, M6.9; N9.3), and the line
 * that says what protects it.
 *
 * Entry points, not an order path: each button opens the app's own order
 * ticket already filled in (`books/positionOrders.ts` says where it starts),
 * and the ticket sends what its boxes hold after its own Place. A stop or a
 * target that is already working is changed where every order is, in Orders:
 * its line here links to that order's own sheet, with its Modify and Cancel.
 * Nothing here sends, modifies or cancels anything by itself.
 *
 * What covers a position is the shared rule's answer (`books/cover.ts`), from
 * the positions on the page and the order book read beside them
 * (`useSideBook.ts`). Until the order book has been read, Stop and Target
 * wait: a second stop on top of one already working is what the rule exists
 * to prevent.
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
import { type SideBook, useOrdersBook } from '@/sudarshan/books/useSideBook'
import { contractOf } from '@/sudarshan/watchlist/api'
import type { Order, Position } from '@/types/trading'
import { figure, units } from './format'
import { ActionWords, OUTLINED, price } from './parts'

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
  /** `none`: no stop at all. `over`: closing orders for more than is held. */
  state: 'none' | 'ok' | 'over'
}

/**
 * The card's line: "Stop ₹88.00 for 65 · Target ₹132.00 for 65", "Stop ₹88.00
 * covers 65 of 130", "No stop". Null while the books cannot say.
 */
export function coverWords(
  entry: InstrumentCover | undefined,
  position: Pick<Position, 'product' | 'quantity' | 'exchange'>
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
  const text = [stop?.text ?? 'No stop', target?.text].filter(Boolean).join(' · ')
  return { text, state: stop?.over || target?.over ? 'over' : stop ? 'ok' : 'none' }
}

/** The card's cover line: plain ink with a sign, never colour alone. */
export function CoverLine({ text, state }: { text: string; state: CoverWords['state'] }) {
  const Icon = state === 'over' ? TriangleAlert : state === 'ok' ? ShieldCheck : ShieldOff
  return (
    <span
      data-cover={state}
      className={cn(
        'flex items-start gap-1.5 text-xs leading-snug font-medium',
        state === 'over'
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

const BUTTON = cn(OUTLINED, 'min-w-[5.5rem] flex-1 gap-1.5 px-2 whitespace-nowrap')
const NOTE = 'text-xs leading-snug font-medium text-[color:var(--text-secondary)]'
const LINK =
  'inline-flex min-h-12 items-center font-semibold text-[color:var(--brand)] underline underline-offset-2'

export function PositionActions({
  position,
  ltp,
  apiKey,
  sandbox,
  cover,
  exitHeld,
}: {
  position: Position
  /** The last price the card shows, moving with ticks; null when there is none. */
  ltp: number | null
  apiKey: string | null
  sandbox: boolean
  cover: PositionCover
  /** An exit for the position is on its way: nothing more is offered for it meanwhile. */
  exitHeld: boolean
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
  const stops = checked && entry ? entry.answer.stops.filter((id) => entry.working.has(id)) : []
  const targets = checked && entry ? entry.answer.targets.filter((id) => entry.working.has(id)) : []
  const words = coverWords(entry, position)

  const action = (
    label: string,
    Icon: typeof Shield,
    order: PositionOrder | null,
    covering: string[]
  ) => {
    // Covered in full already: its order is changed in Orders, never doubled here.
    if (order === null && covering.length > 0 && checked) {
      return (
        <Link to={orderLink(covering[0])} className={BUTTON} data-action={label}>
          <Icon aria-hidden="true" className="size-4 shrink-0" />
          Modify {label.toLowerCase()}
        </Link>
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
        {action('Stop', Shield, stop, stops)}
        {action('Target', Target, target, targets)}
        {action('Exit part', Scissors, part, [])}
      </div>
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
      {words && (stops.length === 0 || words.state === 'over') && (
        <CoverLine text={words.text} state={words.state} />
      )}
      {checked && entry && (stops.length > 0 || targets.length > 0) && (
        <ul aria-label="Working orders that close this position" className="flex flex-col">
          {[
            ...stops.map((id) => ['Stop', id] as const),
            ...targets.map((id) => ['Target', id] as const),
          ].map(([name, id]) => {
            const order = entry.working.get(id) as BookOrder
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
              </li>
            )
          })}
        </ul>
      )}
      {ticket && sizes && (
        <PlaceOrderDialog
          open
          onOpenChange={(next) => {
            if (!next) setTicket(null)
          }}
          {...ticketProps(row, sizes, ticket)}
          warnPassedTrigger={ticket.kind === 'stop'}
          strategy="Positions"
          onSuccess={(orderid) => {
            if (ticket.kind !== 'part') {
              placed.current = { orderid, kind: ticket.kind, average: position.average_price }
            }
          }}
        />
      )}
    </section>
  )
}
