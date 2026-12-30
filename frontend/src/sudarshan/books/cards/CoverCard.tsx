/**
 * A closing order left with no position behind it (M5.20, M6.9; N10.3): the card at the top of
 * Positions and Orders. When a target fills and the stop still works (or the other way round),
 * or closing orders add up to more than is held, each such order is named here with what it
 * would do if it filled, and a Cancel beside it.
 *
 * Nothing is cancelled by itself. Cancel is the Orders page's own cancel, behind the same
 * question and the same hold as there (`useOrderCancels`): asked first, sent once however it is
 * tapped, and "Cancel sent" until the book shows the order final. Which orders are named is the
 * shared rule's answer (`books/cover.ts`), the one the server's message uses; when the books
 * cannot say, there is no card and no words. It follows the mode on screen: in Analyze the books
 * are the sandbox's, and so are its leftovers.
 */
import { TriangleAlert } from 'lucide-react'
import { useMemo } from 'react'
import { Link } from 'react-router'
import { cn } from '@/lib/utils'
import { soldFromHoldings } from '@/sudarshan/books/cover'
import { coverOfBooks, type InstrumentCover } from '@/sudarshan/books/coverBooks'
import { type BookOrder, pushedStatuses } from '@/sudarshan/books/orderFold'
import { cancelOrderSend } from '@/sudarshan/books/orderSends'
import { usePositionsBook } from '@/sudarshan/books/useSideBook'
import type { Order } from '@/types/trading'
import { describe, figure, units } from './format'
import { orderLink, type PositionCover } from './PositionActions'
import { ActionWords, OUTLINED, price, useSandbox } from './parts'
import { useOrderCancels } from './useOrderCancels'

export interface CoverRow {
  orderid: string
  order: BookOrder
  /** `leftover`: nothing it closes is held. `excess`: it and its like are for more than is held. */
  kind: 'leftover' | 'excess'
  text: string
}

const rupee = (value: unknown, exchange: string): string => `₹${price(figure(value), exchange)}`

/** "SELL stop for 65 (trigger ₹88.00)", "BUY limit order for 65 (at ₹132.00)". */
function orderWords(order: BookOrder, remaining: number): string {
  const stop = order.pricetype === 'SL' || order.pricetype === 'SL-M'
  return stop
    ? `${order.action} stop for ${units(remaining)} (trigger ${rupee(order.trigger_price, order.exchange)})`
    : `${order.action} limit order for ${units(remaining)} (at ${rupee(order.price, order.exchange)})`
}

/**
 * One order among several under a sentence, told apart by what it is and where it stands
 * (v0.23.0 phone review L1): "SELL 65 · stop, trigger ₹88.00", "BUY 65 · limit at ₹132.00".
 * Never the bare price-type code.
 */
export function rowWords(order: BookOrder): string {
  const lead = `${order.action} ${units(Number(order.quantity) || 0)}`
  const stop = order.pricetype === 'SL' || order.pricetype === 'SL-M'
  return stop
    ? `${lead} · stop, trigger ${rupee(order.trigger_price, order.exchange)}`
    : `${lead} · limit at ${rupee(order.price, order.exchange)}`
}

/** Whether an order sells shares for delivery, which opens no short position (E61). */
function sellsShares({ exchange, product, action }: BookOrder): boolean {
  return action === 'SELL' && soldFromHoldings({ exchange, product, quantity: -1 })
}

/** What each named order would do, in a trader's words, for every instrument the rule checked. */
export function coverRows(byInstrument: Map<string, InstrumentCover>): CoverRow[] {
  const rows: CoverRow[] = []
  for (const entry of byInstrument.values()) {
    const { answer } = entry
    if (!answer.checked || answer.held === null) continue
    if (answer.leftover.length === 0 && answer.excess_stop <= 0 && answer.excess_target <= 0) {
      continue
    }
    const name = describe(entry.symbol, entry.exchange).title
    for (const id of answer.leftover) {
      const order = entry.working.get(id)
      if (!order) continue
      const stop = order.pricetype === 'SL' || order.pricetype === 'SL-M'
      const words = orderWords(order, entry.remaining.get(id) ?? Number(order.quantity))
      const way = answer.effect === 'opens_long' || answer.effect === 'adds_long' ? 'long' : 'short'
      const when = stop ? 'If it triggers' : 'If it fills'
      const text =
        answer.held === 0
          ? `${name} is closed, but your ${words} is still working. ${when} it opens a new ${way} position.`
          : `You are now ${way} ${units(Math.abs(answer.held))} ${name}, and your older ${words} is still working. ${when} it would add to the ${way} you now hold.`
      rows.push({ orderid: id, order, kind: 'leftover', text })
    }
    for (const kind of ['stop', 'target'] as const) {
      const excess = kind === 'stop' ? answer.excess_stop : answer.excess_target
      if (excess <= 0) continue
      const ids = kind === 'stop' ? answer.stops : answer.targets
      const covered = kind === 'stop' ? answer.covered_stop : answer.covered_target
      const side = answer.held > 0 ? 'SELL' : 'BUY'
      const way = answer.held > 0 ? 'short' : 'long'
      const shares = ids.every((id) => {
        const order = entry.working.get(id)
        return !order || sellsShares(order)
      })
      const does = shares
        ? `The extra ${units(excess)} can only come from your holdings.`
        : `The extra ${units(excess)} would open a ${way} position.`
      const text = `${name}: you hold ${units(Math.abs(answer.held))}, but ${side} ${kind === 'stop' ? 'stops' : 'limit orders'} for ${units(covered)} are working. ${does}`
      for (const id of ids) {
        const order = entry.working.get(id)
        if (order) rows.push({ orderid: id, order, kind: 'excess', text })
      }
    }
  }
  return rows
}

/** "1 order has no position behind it", or what the card is about when none is a leftover. */
export function coverHeading(rows: CoverRow[]): string {
  const left = new Set(rows.filter((row) => row.kind === 'leftover').map((row) => row.orderid)).size
  if (left === 0) return 'Closing orders for more than you hold'
  return left === 1
    ? '1 order has no position behind it'
    : `${left} orders have no position behind them`
}

export function CoverCard({
  byInstrument,
  orders,
  loading,
  onCancel,
  ordersLink = false,
}: {
  byInstrument: Map<string, InstrumentCover>
  /** The order book the answer was worked from. */
  orders: Order[]
  loading: boolean
  /** The Orders page's cancel call. */
  onCancel: (orderid: string) => unknown
  /** On a page that is not Orders: a link to each order's own sheet there. */
  ordersLink?: boolean
}) {
  const sandbox = useSandbox()
  const rows = useMemo(() => coverRows(byInstrument), [byInstrument])
  const cancels = useOrderCancels({
    orders,
    loading,
    onCancel,
    onCancelAll: () => 'refused',
    cover: byInstrument,
  })
  if (rows.length === 0) return cancels.dialog
  // One paragraph per sentence: orders that share a sentence (an excess) are listed under it.
  const groups = new Map<string, CoverRow[]>()
  for (const row of rows) groups.set(row.text, [...(groups.get(row.text) ?? []), row])
  return (
    <section
      aria-label={coverHeading(rows)}
      data-testid="cover-card"
      className="flex flex-col gap-2 rounded-[1rem] border border-[color:var(--warning-text)] bg-[color:var(--gold-tint)] px-4 py-3 text-[color:var(--text-primary)]"
    >
      <h2 className="flex items-start gap-1.5 text-sm leading-snug font-bold text-[color:var(--warning-text)]">
        <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
        {coverHeading(rows)}
      </h2>
      <ul className="flex flex-col gap-2">
        {[...groups].map(([text, group]) => (
          <li key={text} className="flex flex-col gap-1.5 text-sm leading-snug font-medium">
            <p>{text}</p>
            {group.map(({ orderid, order }) => {
              const held = cancels.held(orderid)
              return (
                <div
                  key={orderid}
                  className="flex flex-wrap items-center gap-2"
                  data-order={orderid}
                >
                  {group.length > 1 && (
                    <span className="min-w-0 flex-1 text-xs font-semibold">{rowWords(order)}</span>
                  )}
                  {cancels.mark(orderid)}
                  {!held && (
                    <button
                      type="button"
                      aria-haspopup="dialog"
                      aria-label={`Cancel order: ${rowWords(order)}`}
                      onClick={() => cancels.ask(order)}
                      className={cn(OUTLINED, 'border-destructive text-destructive')}
                    >
                      <ActionWords sandbox={sandbox}>Cancel order</ActionWords>
                    </button>
                  )}
                  {ordersLink && (
                    <Link to={orderLink(orderid)} className={OUTLINED}>
                      Open in Orders
                    </Link>
                  )}
                </div>
              )
            })}
          </li>
        ))}
      </ul>
      {cancels.dialog}
    </section>
  )
}

/** When the app heard an order fill, if it did. */
function heardFilled(orderid: string): number | null {
  const pushed = pushedStatuses().get(orderid)
  return pushed && pushed.order_status === 'complete' ? pushed.at : null
}

/** The card on the wide Positions page, over the order book the page reads beside it (N14.4). */
export function PositionsCoverCard({ cover }: { cover: PositionCover }) {
  return (
    <CoverCard
      byInstrument={cover.byInstrument}
      orders={cover.orders.rows}
      loading={cover.state !== 'ready'}
      onCancel={(orderid) => cancelOrderSend(orderid, () => void cover.orders.refresh())}
      ordersLink
    />
  )
}

/**
 * The positions beside the Orders page's book, read once for its leftover card and its Cancel
 * question (N14.4: which says when an order is a position's only stop). Empty until both are read.
 */
export function useOrdersCover({
  orders,
  loading,
  apiKey,
}: {
  orders: Order[]
  loading: boolean
  apiKey: string | null
}): Map<string, InstrumentCover> {
  const positions = usePositionsBook({ apiKey })
  const read = positions.at !== null && !loading
  return useMemo(
    () => coverOfBooks(read ? positions.rows : null, read ? orders : null, heardFilled),
    [read, positions.rows, orders]
  )
}

/** The card on the Orders page, over the positions the page reads beside its book. */
export function OrdersCoverCard({
  orders,
  loading,
  byInstrument,
  onCancel,
}: {
  orders: Order[]
  loading: boolean
  byInstrument: Map<string, InstrumentCover>
  /** The page's own cancel call. */
  onCancel: (orderid: string) => unknown
}) {
  return (
    <CoverCard byInstrument={byInstrument} orders={orders} loading={loading} onCancel={onCancel} />
  )
}
