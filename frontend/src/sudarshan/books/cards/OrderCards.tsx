import { CandlestickChart, Info, Pencil, X, XCircle } from 'lucide-react'
import { memo, type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { cn } from '@/lib/utils'
import { useThemeStore } from '@/stores/themeStore'
import { AccessNotice } from '@/sudarshan/AccessNotice'
import { usePriceAccess, useReadWhenReady } from '@/sudarshan/access'
import type { InstrumentCover } from '@/sudarshan/books/coverBooks'
import { type FeedRow, useBookFeed } from '@/sudarshan/books/feed'
import { type BookOrder, isFinalStatus } from '@/sudarshan/books/orderFold'
import type { TickDirection } from '@/sudarshan/books/prices'
import {
  cancelMark,
  isHeld,
  marksOf,
  noteCancelBook,
  type SentMark,
  sendHeld,
  sentMarksNow,
  useSentMarks,
} from '@/sudarshan/books/sent'
import { istTime } from '@/sudarshan/books/time'
import { SymbolChartLink } from '@/sudarshan/chart/SymbolChartLink'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import type { FeedLine, MarketOpen } from '@/sudarshan/dashboard/live'
import { PRODUCT_MEANING, type Product } from '@/sudarshan/ticket/productPref'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { priceDecimals } from '@/sudarshan/watchlist/rows'
import type { Order } from '@/types/trading'
import { showToast } from '@/utils/toast'
import {
  clockOf,
  describe,
  distanceText,
  figure,
  momentOf,
  type OrderState,
  orderState,
  units,
} from './format'
import { modifyHeldWords, modifyMark, settleModifyMarks, useModifyMarks } from './ModifySheet'
import { RepeatButton, RepeatTicket, rejectionWords, typeText } from './OrderSheet'
import {
  ActionWords,
  CARD,
  Confirm,
  Details,
  EmptyCard,
  ExportIcon,
  exportBook,
  Last,
  LoadingCards,
  OUTLINED,
  ProblemCard,
  price,
  RefreshIcon,
  SANDBOX_SENTENCE,
  SentChip,
  SentNote,
  SideChip,
  STALE,
  StaleBookNote,
  StatusChip,
  StaysLine,
  UNAVAILABLE,
  useWhyNot,
  WarningLine,
  WhyNot,
} from './parts'
import { ReadOnlyOrders, type ReadOnlyOrdersProps } from './ReadOnlyOrders'
// SUDARSHAN M6.9 (N14.4): a cancel of a position's only stop says the position is left with none.
import { cancelLeaves } from './stays'
import { useBookOverlay, usePageDialog } from './useBookOverlay'
import { type PricedRow, useFramePrices } from './useFramePrices'
import { useHeld, useLatest } from './useLatest'

/**
 * The order book on a phone (M6.9): filter chips, one card per order with its
 * status in words, the last price of the working ones tick by tick, and a sheet
 * per order. The working orders come first, in a group of their own with their
 * count, each stop or limit with how far the last price stands from it; the
 * rest follow, newest first (N14.3). Modify opens the page's own modify (a
 * sheet on a phone, N14.1) and Cancel makes its own cancel call; Cancel all is
 * its cancel-all, after the same confirmation. The
 * rows themselves are the page's: the broker's pushes already change them the
 * moment they arrive (`orderFold`), and its re-reads confirm them.
 */

export type OrderFilter = 'all' | 'open' | 'executed' | 'rejected' | 'cancelled'

/** The step the page's own modify dialog shows. */
const MODIFY_ACTS = ['modify'] as const

const FILTERS: Array<{ value: OrderFilter; label: string; empty: string }> = [
  { value: 'all', label: 'All', empty: 'No orders today' },
  { value: 'open', label: 'Open', empty: 'No open orders' },
  { value: 'executed', label: 'Executed', empty: 'No executed orders' },
  { value: 'rejected', label: 'Rejected', empty: 'No rejected orders' },
  { value: 'cancelled', label: 'Cancelled', empty: 'No cancelled orders' },
]

export interface OrderCardsProps {
  // SUDARSHAN P6 D5: the owner's board is never the read-only one (see OrderCards below).
  readOnly?: never
  orders: Order[]
  loading: boolean
  error: string | null
  refreshing: boolean
  apiKey: string | null
  marketOpen: MarketOpen
  onRefresh: (showRefresh?: boolean) => unknown
  /** The page's cancel call, the one its table's button makes. */
  onCancel: (orderid: string) => unknown
  /** The page's cancel-all call. */
  onCancelAll: () => unknown
  /** Opens the page's own modify dialog on this order. */
  onModify: (order: Order) => unknown
  /** Whether the page's modify dialog is open. */
  modifyOpen: boolean
  onModifyOpenChange: (open: boolean) => void
  /** N14.4: the cover rule's answer over the page's two books, for what a cancel leaves. */
  cover?: ReadonlyMap<string, InstrumentCover>
}

/**
 * "30/65": filled of ordered, once something is known to have filled (a
 * pushed frame, or the sandbox's book), and a complete order in full. The
 * quantity alone otherwise: Upstox's REST book says nothing of fills (M6.9),
 * and "0/65" would claim to know that nothing has.
 */
export function filledText(order: BookOrder): { text: string; filled: boolean } {
  const total = figure(order.quantity) ?? 0
  if (orderState(order.order_status).filter === 'executed') {
    return { text: `${units(total)}/${units(total)}`, filled: true }
  }
  const filled = figure(order.filled_quantity)
  if (filled !== null && filled > 0) {
    return { text: `${units(filled)}/${units(total)}`, filled: true }
  }
  return { text: units(total), filled: false }
}

/** What a cancel stops: "the remaining 60 of 100" of a part-filled order, else the quantity. */
export function remainingText(order: BookOrder): string {
  const total = figure(order.quantity) ?? 0
  const filled = figure(order.filled_quantity)
  if (filled === null || filled <= 0 || filled >= total) return units(total)
  const pending = figure(order.pending_quantity)
  const rest =
    pending !== null && pending > 0 && pending <= total - filled ? pending : total - filled
  return `the remaining ${units(rest)} of ${units(total)}`
}

/** "Limit 168.00", "Trigger 305.00 · Limit 310.00", with the average once something filled. */
export function priceText(order: BookOrder): string {
  const type = String(order.pricetype ?? '').toUpperCase()
  const at = (value: unknown) => price(figure(value), order.exchange)
  let text: string
  switch (type) {
    case 'MARKET':
      text = 'Market'
      break
    case 'LIMIT':
      text = `Limit ${at(order.price)}`
      break
    case 'SL':
      text = `Trigger ${at(order.trigger_price)} · Limit ${at(order.price)}`
      break
    case 'SL-M':
      text = `SL-M · Trigger ${at(order.trigger_price)}`
      break
    default:
      text = type || 'Order'
  }
  const average = figure(order.average_price)
  if (average !== null && average > 0) text += ` · Avg ${at(average)}`
  return text
}

function feedRowOf(row: PricedRow<{ symbol: string; exchange: string }>): FeedRow {
  return { exchange: row.item.exchange, ltp: row.ltp ?? undefined, _at: row.at, _live: row.live }
}

/** How a cancel still held reads: on its card, in its note, and on its sheet's Cancel. */
export function cancelWords(
  mark: SentMark | undefined
): { chip: string | null; note: string | null; button: string } | null {
  if (!isHeld(mark)) return null
  if (mark.state === 'sending') {
    return { chip: 'Sending cancel', note: null, button: 'Sending cancel' }
  }
  if (mark.state === 'unconfirmed' && mark.noAnswer) {
    return {
      chip: null,
      note: 'No answer yet: it may still be going through',
      button: 'No answer yet',
    }
  }
  if (mark.state === 'unconfirmed') {
    return {
      chip: null,
      note: 'Not confirmed: check its status before cancelling again',
      button: 'Not confirmed',
    }
  }
  return { chip: 'Cancel sent', note: null, button: 'Cancel sent' }
}

/** What Cancel's question says, on the phone's cards and the wide book alike (TD4). */
export function cancelSentence(order: BookOrder, sandbox: boolean): string {
  const where = sandbox
    ? `The order stops working in the sandbox. ${SANDBOX_SENTENCE}`
    : 'The order stops working at the exchange.'
  return `${order.action} ${remainingText(order)} ${describe(order.symbol, order.exchange).title} · ${priceText(order)}. ${where}`
}

/** What Cancel all's question says, for this many open orders. */
export function cancelAllSentence(count: number, sandbox: boolean): string {
  const orders = `${count} open ${count === 1 ? 'order' : 'orders'}`
  return `This will cancel all ${orders}${sandbox ? ` in the sandbox. ${SANDBOX_SENTENCE}` : '. This cannot be undone.'}`
}

/** What a confirmation says first when an earlier cancel's time ran out with the order working. */
export function cancelWarning(mark: SentMark | undefined): string | null {
  if (!mark?.expired) return null
  return `A cancel was sent at ${istTime(mark.sentAt)} and the order still shows working.`
}

/** The day's order book as a CSV, from the app's own export route (B3). */
const exportOrders = () => exportBook('/orderbook/export', 'orderbook')

/** Why Cancel all sends nothing with no order open. */
export const NOTHING_TO_CANCEL = 'Nothing is open to cancel.'

/** Why Cancel all waits, before the order book has been read once. */
export const READING_ORDERS = 'Reading the order book.'

/** Why Cancel all sends nothing when the order book could not be read. */
export const ORDERS_NOT_READ = 'The order book could not be read just now.'

/** Why Cancel all sends nothing while every open order's cancel is still held. */
export const EVERY_CANCEL_SENT =
  'A cancel is already on its way for every open order. Wait for their status to change before cancelling again.'

/** Why a tap on Cancel sends nothing: the order's cancel is still held. */
export function cancelHeldWhy(mark: SentMark): string {
  if (mark.state === 'sending') {
    return 'A cancel for this order is still being sent. Wait for its answer before cancelling again.'
  }
  if (mark.noAnswer) {
    return `A cancel for this order was sent at ${istTime(mark.sentAt)} and no answer has come yet: it may still be going through. Wait for its status to change before cancelling again.`
  }
  const where = mark.state === 'unconfirmed' ? 'is not confirmed' : 'has not shown in the book yet'
  return `A cancel for this order was sent at ${istTime(mark.sentAt)} and ${where}. Check its status before cancelling again.`
}

function OwnerOrderCards(props: OrderCardsProps) {
  const onRefresh = useLatest(props.onRefresh)
  const onCancel = useLatest(props.onCancel)
  const onCancelAll = useLatest(props.onCancelAll)
  const onModify = useLatest(props.onModify)
  const onModifyOpenChange = useLatest(props.onModifyOpenChange)
  return (
    <OrderBoard
      {...props}
      onRefresh={onRefresh}
      onCancel={onCancel}
      onCancelAll={onCancelAll}
      onModify={onModify}
      onModifyOpenChange={onModifyOpenChange}
    />
  )
}

// SUDARSHAN P6 D5 (M6.7): `readOnly` is the viewer's path, a board of its own with no Modify, no
// Cancel, no Cancel all and no order ticket. The owner's board above it is unchanged.
export function OrderCards(props: OrderCardsProps | ReadOnlyOrdersProps) {
  if (props.readOnly) return <ReadOnlyOrders {...props} />
  return <OwnerOrderCards {...props} />
}

const OrderBoard = memo(function OrderBoard({
  orders,
  loading,
  error,
  refreshing,
  apiKey,
  marketOpen,
  onRefresh,
  onCancel,
  onCancelAll,
  onModify,
  modifyOpen,
  onModifyOpenChange,
  cover,
}: OrderCardsProps) {
  const appMode = useThemeStore((state) => state.appMode)
  const [filter, setFilter] = useState<OrderFilter>('all')
  const refresh = useCallback(() => void onRefresh(true), [onRefresh])
  // No key or no Upstox login: the notice says which, never "No orders today".
  const access = usePriceAccess()
  useReadWhenReady(access.state, error !== null, refresh)

  // Newest first, as the wide book opens.
  const sorted = useMemo(
    () =>
      [...(orders as BookOrder[])].sort((a, b) => momentOf(b.timestamp) - momentOf(a.timestamp)),
    [orders]
  )
  // The last price of every instrument with a working order, as the wide book shows it.
  const working = useMemo(() => {
    const seen = new Map<string, { symbol: string; exchange: string }>()
    for (const order of orders) {
      if (isFinalStatus(order.order_status)) continue
      seen.set(`${order.exchange}:${order.symbol}`, {
        symbol: order.symbol,
        exchange: order.exchange,
      })
    }
    return [...seen.values()]
  }, [orders])
  const { rows: prices, feed } = useFramePrices({
    items: working,
    bookAt: null,
    marketOpen,
    apiKey,
    quotes: true,
  })
  const { line, now, stale } = useBookFeed(prices.map(feedRowOf), feed, marketOpen)
  const priceOf = new Map(prices.map((row) => [`${row.item.exchange}:${row.item.symbol}`, row]))

  const { overlay, open, swap, close } = useBookOverlay({
    dialog: { open: modifyOpen, acts: MODIFY_ACTS },
  })
  const openSheet = useCallback((orderid: string) => open({ act: 'sheet', row: orderid }), [open])

  // Analyze mode: the book is the sandbox's, and so is every cancel and modify from it.
  const sandbox = appMode === 'analyzer'
  // A cancel sent holds the order's Cancel and Modify app-wide until it shows
  // a final status, pushed or read (books/sent.ts).
  const marks = useSentMarks()
  const cancelOf = (orderid: string) => cancelMark(marks, sandbox, orderid)
  // Each book tells the cancels sent in the book it is (a mode switch alone
  // changes nothing until the other book is here).
  const bookMode = useRef({ orders, sandbox })
  useEffect(() => {
    if (bookMode.current.orders !== orders) bookMode.current = { orders, sandbox }
    if (loading) return
    noteCancelBook(bookMode.current.sandbox, orders)
    // N14.1: and a change not confirmed, which this book may show landed.
    settleModifyMarks(bookMode.current.sandbox, orders)
  }, [orders, loading, sandbox])
  const changes = useModifyMarks()
  const changeOf = (orderid: string) => modifyHeldWords(modifyMark(changes, sandbox, orderid))

  const states = new Map(sorted.map((order) => [order.orderid, orderState(order.order_status)]))
  const counts: Record<OrderFilter, number> = {
    all: sorted.length,
    open: 0,
    executed: 0,
    rejected: 0,
    cancelled: 0,
  }
  // What Cancel all would cancel: the working orders whose cancel has not been sent.
  const cancellableIds: string[] = []
  for (const [orderid, state] of states) {
    if (state.filter) counts[state.filter] += 1
    if (state.working && !isHeld(cancelOf(orderid))) cancellableIds.push(orderid)
  }
  const cancellable = cancellableIds.length
  // Why Cancel all cannot be sent now, if it cannot: the book is not read yet (or
  // could not be), no order is open, or every open order's cancel is still held.
  const anyWorking = [...states.values()].some((state) => state.working)
  let cancelAllWhy: string | null = null
  if (cancellable === 0) {
    if (orders.length === 0 && loading) cancelAllWhy = READING_ORDERS
    else if (orders.length === 0 && error) cancelAllWhy = ORDERS_NOT_READ
    else cancelAllWhy = anyWorking ? EVERY_CANCEL_SENT : NOTHING_TO_CANCEL
  }
  const cancelAll = useWhyNot(cancelAllWhy)
  const shown =
    filter === 'all'
      ? sorted
      : sorted.filter((order) => states.get(order.orderid)?.filter === filter)
  // N14.3: what still works (or waits to be taken) first, then the rest; each newest first.
  const waits = (order: BookOrder) => states.get(order.orderid)?.filter === 'open'
  const groups = [
    { id: 'working', title: 'Working', label: 'Working orders', rows: shown.filter(waits) },
    {
      id: 'done',
      title: 'Done today',
      label: 'Orders done today',
      rows: shown.filter((order) => !waits(order)),
    },
  ].filter((group) => group.rows.length > 0)
  // Before a read has answered (still reading, it failed, or no login) a count is not known.
  const unread = orders.length === 0 && (loading || error !== null || access.state !== 'ready')

  const target =
    overlay?.row != null ? (sorted.find((order) => order.orderid === overlay.row) ?? null) : null
  const targetState = target ? orderState(target.order_status) : null

  // Something open over an order the book no longer has, or a cancel for one
  // that is no longer working, is closed once the book is known. A modify
  // stays: the page's own dialog is open and says what the broker answers.
  const orphan =
    overlay !== null &&
    !loading &&
    (overlay.act === 'cancelall'
      ? false
      : overlay.act === 'modify'
        ? false
        : target === null || (overlay.act === 'cancel' && !targetState?.working))
  useEffect(() => {
    if (orphan) close()
  }, [orphan, close])

  // The page's modify dialog and the address move together: Back closes the
  // dialog, and the dialog closing (sent, cancelled) takes its entry away.
  const modifyOpening = usePageDialog({
    entered: overlay?.act === 'modify',
    open: modifyOpen,
    setOpen: onModifyOpenChange,
    close,
  })

  const who = sandbox ? 'Sandbox' : 'Broker'
  const cancelling = overlay?.act === 'cancel' && targetState?.working ? target : null
  const cancelShown = useHeld(cancelling)
  const cancelEarlier = cancelWarning(cancelShown ? cancelOf(cancelShown.orderid) : undefined)
  const cancelLeft = cancelShown ? cancelLeaves(cancelShown, cover) : null
  const allEarlier = cancelWarning(
    marksOf(marks, 'cancel', sandbox)
      .filter((mark) => mark.expired && cancellableIds.includes(mark.id))
      .sort((a, b) => b.sentAt - a.sentAt)[0]
  )

  let content: ReactNode
  if (access.state !== 'ready') {
    content = <AccessNotice access={access} />
  } else if (orders.length === 0 && loading) {
    content = <LoadingCards />
  } else if (orders.length === 0 && error) {
    content = <ProblemCard message="The order book could not be read just now." onRetry={refresh} />
  } else {
    content = (
      <>
        {error && <StaleBookNote text="Could not refresh just now. Showing the last orders." />}
        {shown.length === 0 ? (
          <EmptyCard
            title={FILTERS.find((each) => each.value === filter)?.empty ?? 'No orders'}
            hint={filter === 'all' ? 'Orders you place today show here.' : undefined}
          />
        ) : (
          groups.map((group) => (
            <section
              key={group.id}
              data-order-group={group.id}
              aria-labelledby={`sd-orders-${group.id}`}
              className="flex flex-col gap-2"
            >
              <h2
                id={`sd-orders-${group.id}`}
                className="px-1 text-sm font-bold text-[color:var(--text-secondary)]"
              >
                {group.title} ({group.rows.length})
              </h2>
              <ul aria-label={group.label} className="flex flex-col gap-2">
                {group.rows.map((order) => {
                  const state = states.get(order.orderid) ?? orderState(order.order_status)
                  const live = state.working
                    ? priceOf.get(`${order.exchange}:${order.symbol}`)
                    : undefined
                  const words = state.working ? cancelWords(cancelOf(order.orderid)) : null
                  const away =
                    live && state.working
                      ? distanceText(order, live.ltp, priceDecimals(order.exchange))
                      : null
                  return (
                    <OrderCard
                      key={order.orderid}
                      orderid={order.orderid}
                      symbol={order.symbol}
                      exchange={order.exchange}
                      action={order.action}
                      product={order.product}
                      quantity={filledText(order).text}
                      filled={filledText(order).filled}
                      prices={priceText(order)}
                      state={state}
                      time={clockOf(order.timestamp)}
                      ltp={live ? live.ltp : null}
                      tick={live ? live.tick : null}
                      stale={live ? stale(feedRowOf(live)) : false}
                      showLtp={live !== undefined}
                      distance={away}
                      sentChip={words?.chip ?? null}
                      sentNote={words?.note ?? (state.working ? changeOf(order.orderid) : null)}
                      onOpen={openSheet}
                    />
                  )
                })}
              </ul>
            </section>
          ))
        )}
      </>
    )
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-end gap-2" data-testid="order-actions">
        <ExportIcon what="order book" run={exportOrders} />
        <RefreshIcon refreshing={refreshing} onRefresh={refresh} />
        <button
          type="button"
          {...cancelAll.button(() => open({ act: 'cancelall', row: null }))}
          aria-haspopup={cancelAllWhy === null ? 'dialog' : undefined}
          className={cn(
            cancelAllWhy === null
              ? cn(OUTLINED, 'border-destructive text-destructive')
              : UNAVAILABLE,
            'shrink-0 whitespace-nowrap'
          )}
        >
          <X aria-hidden="true" className="size-4" />
          Cancel all{cancellable > 0 ? ` (${cancellable})` : ''}
        </button>
      </div>
      <WhyNot why={cancelAll.why} id={cancelAll.id} told={cancelAll.told} />
      {/* The feed's line on a row of its own: "Reconnecting · updated 12s ago" needs the width. */}
      {working.length > 0 && (
        <p className="-mt-1 flex min-h-5 min-w-0 flex-wrap items-center gap-x-1.5 px-1">
          <span className="text-xs font-semibold text-muted-foreground">LTP</span>
          <LiveLine line={line} now={now} />
        </p>
      )}

      <fieldset className="-mx-4 min-w-0">
        <legend className="sr-only">Show orders</legend>
        <div className="flex gap-1.5 overflow-x-auto px-4 [scrollbar-width:none]">
          {FILTERS.map((each) => {
            const on = filter === each.value
            return (
              <button
                key={each.value}
                type="button"
                aria-pressed={on}
                // A dash is read out as nothing: the name says what it stands for.
                aria-label={unread ? `${each.label}, count not read yet` : undefined}
                onClick={() => setFilter(each.value)}
                className="group flex min-h-12 shrink-0 items-center outline-none"
              >
                <span
                  className={cn(
                    'flex h-9 items-center gap-1.5 rounded-full border px-3.5 text-sm group-focus-visible:ring-2 group-focus-visible:ring-ring',
                    on
                      ? 'border-primary bg-[color:var(--primary-tint)] font-bold text-primary'
                      : 'border-input bg-card font-semibold text-[color:var(--text-secondary)]'
                  )}
                >
                  {each.label}
                  {unread ? (
                    <span data-count="unread">—</span>
                  ) : (
                    <span className="tabular-nums">{counts[each.value]}</span>
                  )}
                </span>
              </button>
            )
          })}
        </div>
      </fieldset>

      {content}

      {overlay?.act === 'sheet' && target && targetState && (
        <OrderSheet
          order={target}
          state={targetState}
          live={
            targetState.working ? priceOf.get(`${target.exchange}:${target.symbol}`) : undefined
          }
          stale={stale}
          line={line}
          now={now}
          who={who}
          sandbox={sandbox}
          held={cancelWords(cancelOf(target.orderid))?.button ?? null}
          again={cancelOf(target.orderid)?.expired === true}
          onClose={close}
          onModify={() => {
            modifyOpening()
            void onModify(target)
            swap({ act: 'modify', row: target.orderid })
          }}
          onCancel={() => swap({ act: 'cancel', row: target.orderid })}
          apiKey={apiKey}
          onRepeat={() =>
            swap({
              act: String(target.action).toUpperCase() === 'SELL' ? 'sell' : 'buy',
              row: target.orderid,
            })
          }
        />
      )}

      {/* B2: Repeat's ticket, the app's own, on the order's instrument, side and quantity. */}
      {(overlay?.act === 'buy' || overlay?.act === 'sell') && target && (
        <RepeatTicket order={target} apiKey={apiKey} onClose={close} />
      )}

      <Confirm
        open={cancelling !== null}
        title="Cancel this order?"
        description={
          cancelShown ? (
            <>
              {cancelEarlier && <WarningLine text={cancelEarlier} />}
              {cancelSentence(cancelShown, sandbox)}
              {cancelLeft && <StaysLine text={cancelLeft} />}
            </>
          ) : (
            ''
          )
        }
        cancelLabel="Keep order"
        confirmLabel="Cancel order"
        onConfirm={() => {
          if (!cancelling) return
          const { orderid } = cancelling
          const mark = cancelMark(sentMarksNow(), sandbox, orderid)
          // Held since this opened: nothing is sent, and the toast says why.
          if (isHeld(mark)) return void showToast.warning(cancelHeldWhy(mark), 'orders')
          void sendHeld('cancel', sandbox, [{ id: orderid }], () => onCancel(orderid))
        }}
        onClose={close}
      />

      <Confirm
        open={overlay?.act === 'cancelall'}
        title="Cancel all open orders?"
        description={
          <>
            {allEarlier && <WarningLine text={allEarlier} />}
            {cancelAllSentence(cancellable, sandbox)}
          </>
        }
        cancelLabel="Keep orders"
        confirmLabel="Cancel all"
        onConfirm={() =>
          void sendHeld(
            'cancel',
            sandbox,
            cancellableIds.map((orderid) => ({ id: orderid })),
            () => onCancelAll()
          )
        }
        onClose={close}
      />
    </div>
  )
})

/** One order: redrawn only when its own figures change. */
const OrderCard = memo(function OrderCard({
  orderid,
  symbol,
  exchange,
  action,
  product,
  quantity,
  filled,
  prices,
  state,
  time,
  ltp,
  tick,
  stale,
  showLtp,
  distance,
  sentChip,
  sentNote,
  onOpen,
}: {
  orderid: string
  symbol: string
  exchange: string
  action: string
  product: string
  quantity: string
  filled: boolean
  prices: string
  state: OrderState
  time: string
  ltp: number | null
  tick: TickDirection | null
  stale: boolean
  showLtp: boolean
  /** A working stop or limit: how far the last price stands from it, in words. */
  distance: string | null
  /** Its cancel is held: "Cancel sent". */
  sentChip: string | null
  /** Its cancel got no answer: what to do before cancelling again. */
  sentNote: string | null
  onOpen: (orderid: string) => void
}) {
  const named = describe(symbol, exchange)
  return (
    <li data-order={orderid} data-status={state.label}>
      <button type="button" aria-haspopup="dialog" onClick={() => onOpen(orderid)} className={CARD}>
        {/* The whole name, always: a long one moves the status to a line of its own. */}
        <span className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
          <span className="flex min-w-0 max-w-full items-center gap-2">
            <SideChip side={action} />
            <span
              className="min-w-0 truncate text-[0.9375rem] leading-tight font-semibold"
              title={symbol}
            >
              {named.title}
            </span>
          </span>
          <span className="ml-auto flex items-center gap-1.5">
            {sentChip && <SentChip label={sentChip} />}
            <StatusChip state={state} />
          </span>
        </span>
        <span className="flex items-baseline justify-between gap-3 text-xs leading-tight font-medium text-[color:var(--text-tertiary)]">
          <span className="min-w-0 truncate">
            {named.detail} · {product}
          </span>
          <span className="shrink-0">{time}</span>
        </span>
        <span className="flex items-start justify-between gap-3 text-[0.8125rem] leading-tight">
          <span className="min-w-0">
            <span className="font-bold">
              <span className="sr-only">{filled ? 'Filled ' : 'Quantity '}</span>
              {quantity}
            </span>
            <span className="text-[color:var(--text-secondary)]"> · {prices}</span>
          </span>
          {showLtp && (
            <Last value={ltp} tick={tick} stale={stale} exchange={exchange} className="shrink-0" />
          )}
        </span>
        {distance && (
          <span
            data-distance="true"
            className={cn(
              'text-xs leading-tight font-semibold',
              stale ? STALE : 'text-[color:var(--text-secondary)]'
            )}
          >
            {distance}
          </span>
        )}
        {sentNote && <SentNote text={sentNote} />}
      </button>
    </li>
  )
})

/**
 * One order's sheet: Modify and Cancel while it works, the broker's reason when refused, Repeat
 * (B2, OrderSheet.tsx), its chart and its details.
 */
function OrderSheet({
  order,
  state,
  live,
  stale,
  line,
  now,
  who,
  sandbox,
  held,
  again,
  onClose,
  onModify,
  onCancel,
  apiKey,
  onRepeat,
}: {
  order: BookOrder
  state: OrderState
  live: PricedRow<{ symbol: string; exchange: string }> | undefined
  stale: (row: FeedRow) => boolean
  line: FeedLine
  now: number
  who: 'Broker' | 'Sandbox'
  /** Analyze mode: Modify and Cancel go to the sandbox, and say so. */
  sandbox: boolean
  /** Its cancel is held: Modify and Cancel wait, and Cancel says why. */
  held: string | null
  /** An earlier cancel's time ran out with the order still working. */
  again: boolean
  onClose: () => void
  onModify: () => void
  onCancel: () => void
  apiKey: string | null
  /** Opens the app's order ticket on the same instrument, side and quantity. */
  onRepeat: () => void
}) {
  const { symbol, exchange, product } = order
  const named = describe(symbol, exchange)
  // B2: Upstox's words for a rejection, without the error code a trader cannot act on.
  const reason = rejectionWords(order.rejection_reason)
  const pending = figure(order.pending_quantity)
  const average = figure(order.average_price)
  const meaning = PRODUCT_MEANING[product as Product]

  return (
    <BottomSheet
      open
      onOpenChange={(next) => {
        if (!next) onClose()
      }}
      title={named.title}
      description={named.detail}
      // v0.25.0 (phone review 2, L7): two lines where one would cut the contract beside the
      // chip ("NIFTY 259..." at 320 x 640 with Larger text, the strike lost).
      wrap
      aside={
        <div className="pt-2.5">
          <StatusChip state={state} />
        </div>
      }
    >
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="flex items-center gap-2 text-sm">
            <SideChip side={order.action} />
            <span className="font-bold">{filledText(order).text}</span>
            <span className="text-[color:var(--text-secondary)]">{order.pricetype}</span>
          </span>
          {live && (
            <Last
              value={live.ltp}
              tick={live.tick}
              stale={stale(feedRowOf(live))}
              exchange={exchange}
              className="text-sm"
            />
          )}
        </div>
        {live && <LiveLine line={line} now={now} className="flex" />}

        {state.working && (
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              aria-haspopup="dialog"
              disabled={held !== null}
              onClick={onModify}
              className={cn(OUTLINED, 'border-primary text-primary')}
            >
              <Pencil aria-hidden="true" className="size-4" />
              <ActionWords sandbox={sandbox && held === null}>Modify</ActionWords>
            </button>
            <button
              type="button"
              aria-haspopup="dialog"
              disabled={held !== null}
              onClick={onCancel}
              className={cn(OUTLINED, 'border-destructive text-destructive')}
            >
              <X aria-hidden="true" className="size-4" />
              {held ?? (
                <ActionWords sandbox={sandbox}>
                  {again ? 'Cancel again' : 'Cancel order'}
                </ActionWords>
              )}
            </button>
          </div>
        )}

        {state.tone === 'down' && (
          <p
            data-testid="rejection-reason"
            className="flex items-start gap-2 rounded-[0.875rem] bg-[color:var(--down-tint)] px-3 py-2.5 text-sm font-medium text-foreground"
          >
            <XCircle
              aria-hidden="true"
              className="mt-0.5 size-4 shrink-0 text-[color:var(--down)]"
            />
            <span>
              {reason ? (
                <>
                  <span className="font-bold">{who} says:</span> {reason}
                </>
              ) : (
                `The ${who.toLowerCase()} gave no reason.`
              )}
            </span>
          </p>
        )}

        {/* SUDARSHAN v0.25.0: why a cancelled order ended when it carries a reason: the sandbox
            ends a day order at its session's close and says so. Upstox's cancels carry none. */}
        {state.filter === 'cancelled' && reason && (
          <p
            data-testid="cancel-reason"
            className="flex items-start gap-2 rounded-[0.875rem] bg-[color:var(--primary-tint)] px-3 py-2.5 text-sm font-medium text-foreground"
          >
            <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-[color:var(--info)]" />
            <span>
              <span className="font-bold">{who} says:</span> {reason}
            </span>
          </p>
        )}

        <div className="grid grid-cols-2 items-start gap-2">
          <RepeatButton order={order} apiKey={apiKey} sandbox={sandbox} onRepeat={onRepeat} />
          <SymbolChartLink symbol={symbol} exchange={exchange} className={cn(OUTLINED, 'w-full')}>
            <CandlestickChart aria-hidden="true" className="size-5" />
            Chart
          </SymbolChartLink>
        </div>

        <Details
          rows={[
            { label: 'Order ID', value: order.orderid },
            { label: 'Placed at', value: clockOf(order.timestamp) || '-' },
            { label: 'Order type', value: typeText(order.pricetype) },
            { label: 'Quantity', value: filledText(order).text },
            pending !== null && state.working && { label: 'Pending', value: units(pending) },
            { label: 'Price', value: priceText(order) },
            average !== null &&
              average > 0 && { label: 'Average price', value: price(average, exchange) },
            { label: 'Product', value: meaning ? `${product} · ${meaning}` : product },
          ]}
        />
      </div>
    </BottomSheet>
  )
}
