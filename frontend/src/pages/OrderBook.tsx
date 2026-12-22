import {
  ClipboardList,
  Download,
  Funnel,
  Pencil,
  RefreshCw,
  SlidersHorizontal,
  X,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
<<<<<<< ours
import { tradingApi } from '@/api/trading'
||||||| base
import { type QuotesData, tradingApi } from '@/api/trading'
import { ChartSymbolLink } from '@/components/trading/ChartSymbolLink'
=======
import { type QuotesData, tradingApi } from '@/api/trading'
import {
  ActiveFiltersRow,
  BookError,
  FilterChip,
  FilterDot,
  MarketData,
  PhoneLabel,
  SortHead,
  StateRow,
  SummaryStrip,
} from '@/components/books-b/BookParts'
import {
  FILTER_GROUP_LABEL,
  MICRO,
  MISSING,
  ORDER_STATUS_TONE,
  PHONE_TOOL,
  PIN,
  PIN_SYMBOL,
  PINNED_CELL,
  PINNED_HEAD,
  REFLOW_ROW,
  RULE,
  SKELETON_REFLOW_ROW,
  SORT_BAR_HIDE,
  SORT_BAR_ROW,
  sideVariant,
  TABLET_TOOL,
} from '@/components/books-b/bookStyles'
import { ChartSymbolLink } from '@/components/trading/ChartSymbolLink'
>>>>>>> theirs
import GttTab from '@/components/trading/GttTab'
import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import { SkeletonRows } from '@/components/ui/data-parts'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { EmptyState } from '@/components/ui/empty-state'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
<<<<<<< ours
import { type PriceableItem, useLivePrice } from '@/hooks/useLivePrice'
import { useLiveQuote } from '@/hooks/useLiveQuote'
||||||| base
import { type OrderEventType, useOrderEventRefresh } from '@/hooks/useOrderEventRefresh'
// Note: AlertDialog still used for Cancel All Orders
=======
import { useMediaQuery } from '@/hooks/useMediaQuery'
import { type OrderEventType, useOrderEventRefresh } from '@/hooks/useOrderEventRefresh'
// Note: AlertDialog still used for Cancel All Orders
>>>>>>> theirs
import { useSupportedExchanges } from '@/hooks/useSupportedExchanges'
import { PHONE_QUERY } from '@/lib/breakpoints'
import { keyedRows } from '@/lib/rowKeys'
import { cn, makeFormatCurrency, sanitizeCSV } from '@/lib/utils'
import { useAuthStore } from '@/stores/authStore'
import { onModeChange, useThemeStore } from '@/stores/themeStore'
// SUDARSHAN M6.9: on a phone the orders are cards (src/sudarshan/books/cards).
// SUDARSHAN M5.20 (N10.3): a closing order left with no position behind it, above the orders.
import { OrdersCoverCard, useOrdersCover } from '@/sudarshan/books/cards/CoverCard'
// SUDARSHAN v0.25.0 (phone review 2, M3, L3): the cards' status words and reasons, on the table.
import { orderState } from '@/sudarshan/books/cards/format'
// SUDARSHAN N14.1 (M5.7): on a phone Modify is a sheet over this page's own form and handler.
import { ModifySheet } from '@/sudarshan/books/cards/ModifySheet'
import { OrderCards } from '@/sudarshan/books/cards/OrderCards'
import { rejectionWords } from '@/sudarshan/books/cards/OrderSheet'
// SUDARSHAN TD4: the table's Cancel and Cancel All ask first and send once, as the cards do.
import { useOrderCancels } from '@/sudarshan/books/cards/useOrderCancels'
// SUDARSHAN: live status, the LTP of working orders, the book re-read (src/sudarshan/books).
import { useBookFeed } from '@/sudarshan/books/feed'
import { TickPrice } from '@/sudarshan/books/LiveFigures'
// SUDARSHAN M4.7: the cancel and modify calls, shared with the phone chart's line sheet.
import { modifyHeldNow, sendModifyHeld } from '@/sudarshan/books/modifyHold'
import { noteCancelAllFromApp } from '@/sudarshan/books/orderAlerts'
import {
  type BookOrder,
  foldOrderUpdate,
  frameFitsMode,
  holdPushed,
  isFinalStatus,
  noteOrderBook,
  pushedStatuses,
  useOrderUpdates,
} from '@/sudarshan/books/orderFold'
import { cancelOrderSend, modifyOrderSend } from '@/sudarshan/books/orderSends'
import { QuoteStatus } from '@/sudarshan/books/QuoteStatus'
// SUDARSHAN v0.25.0: Cancel all's one toast, shared with the sandbox's own in Analyze mode.
import {
  cancelAllToast,
  cancelAllToastOptions,
  cancelReasons,
} from '@/sudarshan/books/sandboxToast'
// SUDARSHAN M6.9: what became of a cancel: sent, refused, or not confirmed (it may have gone).
import {
  answerBody,
  answeredHeld,
  cancelAllSettled,
  heldText,
  refusalReason,
  thrownOutcome,
} from '@/sudarshan/books/sendOutcome'
import type { SendOutcome, SentAnswer } from '@/sudarshan/books/sent'
import { useBookSync, useLatestRead } from '@/sudarshan/books/useBookSync'
// SUDARSHAN M4.15: on a phone, a symbol opens the phone chart (src/sudarshan/chart).
import { BookSymbolLink } from '@/sudarshan/chart/BookSymbolLink'
import { usePhoneLayout } from '@/sudarshan/chart/usePhoneLayout'
import { useMarketOpen } from '@/sudarshan/dashboard/hooks'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import type { Order, OrderStats } from '@/types/trading'
import { showToast } from '@/utils/toast'

// Sort configuration types
type SortKey = 'timestamp' | 'symbol' | 'action' | 'order_status' | 'price'
interface SortConfig {
  key: SortKey
  direction: 'asc' | 'desc'
}

// SUDARSHAN: the events that re-read this book are useBookSync's BOOK_EVENTS,
// which add the broker's own order updates (fills, rejections, square-offs).

/**
 * Helper to convert various broker timestamp formats into a sortable number.
 * Ensures chronological accuracy for non-ISO formats.
 */
function parseTimestamp(timestamp: string): number {
  if (!timestamp) return 0

  let date = new Date(timestamp)

  // If invalid, try "HH:MM:SS DD-MM-YYYY" (Flattrade/Shoonya/Zebu/Firstock norentm format)
  if (Number.isNaN(date.getTime())) {
    const norentm = timestamp.match(/^(\d{2}:\d{2}:\d{2})\s+(\d{2})-(\d{2})-(\d{4})$/)
    if (norentm) {
      date = new Date(`${norentm[4]}-${norentm[3]}-${norentm[2]}T${norentm[1]}`)
    }
  }

  // If invalid, try "DD-MM-YYYY HH:MM:SS"
  if (Number.isNaN(date.getTime())) {
    const ddmmyyyy = timestamp.match(/^(\d{2})-(\d{2})-(\d{4})\s+(\d{2}:\d{2}:\d{2})$/)
    if (ddmmyyyy) {
      date = new Date(`${ddmmyyyy[3]}-${ddmmyyyy[2]}-${ddmmyyyy[1]}T${ddmmyyyy[4]}`)
    }
  }

  return date.getTime() || 0
}

function formatTime(timestamp: string): string {
  if (!timestamp) return MISSING

  const timeValue = parseTimestamp(timestamp)
  if (timeValue === 0) {
    // Last resort: extract HH:MM:SS if embedded in the string
    const timeMatch = timestamp.match(/(\d{2}:\d{2}:\d{2})/)
    return timeMatch ? timeMatch[1] : timestamp
  }

  const date = new Date(timeValue)
  return date.toLocaleTimeString('en-IN', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

<<<<<<< ours
/**
 * SUDARSHAN v0.25.0: the Price column. A market order (an SL-M too, once triggered) has no price
 * of its own: it says "Market", never the price the sandbox kept for its margin, which read as
 * the fill (owner, 14 Dec: ₹102.95 for a buy filled at 103.15), nor upstream's ₹0.00. Once
 * something filled, the average follows under it, labelled, as the phone's cards say it.
 */
function OrderPrice({ order, format }: { order: BookOrder; format: (value: number) => string }) {
  const type = String(order.pricetype ?? '').toUpperCase()
  const average = Number(order.average_price)
  return (
    <>
      {type === 'MARKET' || type === 'SL-M' ? 'Market' : format(order.price)}
      {Number.isFinite(average) && average > 0 && (
        <span className="block text-xs text-muted-foreground">Avg {format(average)}</span>
      )}
    </>
  )
}

const statusConfig: Record<string, { icon: typeof CheckCircle2; color: string; label: string }> = {
  complete: { icon: CheckCircle2, color: 'text-[color:var(--up)]', label: 'complete' },
  rejected: { icon: XCircle, color: 'text-[color:var(--down)]', label: 'rejected' },
  cancelled: { icon: XCircle, color: 'text-[color:var(--neutral)]', label: 'cancelled' },
  open: { icon: Clock, color: 'text-[color:var(--warning-text)]', label: 'open' },
  // SUDARSHAN v0.25.0 (phone review 2, M3): a stop waiting for its trigger is working, and says
  // so in words; it read "open" (the fallback) with no Cancel and no Modify.
  'trigger pending': {
    icon: Clock,
    color: 'text-[color:var(--warning-text)]',
    label: 'waiting for trigger',
  },
}

/**
 * SUDARSHAN v0.25.0 (phone review 2, M3): the status filter a row answers to, as the cards' chips
 * file it (`cards/format.ts`): a stop waiting for its trigger is one of the Open orders.
 */
function filterStatus(status: string): string {
  return orderState(status).filter === 'open' ? 'open' : status
}

/**
 * SUDARSHAN v0.25.0 (phone review 2, L3): why a cancelled or refused order ended, as its sheet on
 * the phone says it (the broker's or the sandbox's words, without an error code), or ''. The
 * sandbox ends a day order at its session's close and says so; it showed only on the phone.
 */
function endedReason(order: Order): string {
  const filter = orderState(order.order_status).filter
  if (filter !== 'cancelled' && filter !== 'rejected') return ''
  return rejectionWords((order as BookOrder).rejection_reason)
}

// SUDARSHAN (M1.18): the theme's colours instead of Tailwind's fixed palette,
// so BUY and SELL read at 5:1 or better and the stats fit three to a row on a
// phone. White on green-500, as before, was 2.3:1.
const SIDE_BADGE: Record<string, string> = {
  BUY: 'border-transparent bg-[color:var(--buy-solid)] text-white',
  SELL: 'border-transparent bg-[color:var(--sell-solid)] text-white',
||||||| base
const statusConfig: Record<string, { icon: typeof CheckCircle2; color: string; label: string }> = {
  complete: { icon: CheckCircle2, color: 'text-green-500', label: 'complete' },
  rejected: { icon: XCircle, color: 'text-red-500', label: 'rejected' },
  cancelled: { icon: XCircle, color: 'text-gray-500', label: 'cancelled' },
  open: { icon: Clock, color: 'text-blue-500', label: 'open' },
=======
/** One spelling per status: some brokers write "trigger_pending". */
function normaliseOrderStatus(status: unknown): string {
  return String(status ?? '')
    .trim()
    .toLowerCase()
    .replace(/_/g, ' ')
}

/**
 * Orders still working at the exchange, which can be modified or cancelled.
 * An SL or SL-M order waits in "trigger pending" until its trigger price is
 * touched; it is as much a working order as an "open" one.
 */
function isWorkingOrder(status: unknown): boolean {
  const s = normaliseOrderStatus(status)
  return s === 'open' || s === 'trigger pending'
>>>>>>> theirs
}
const STAT_CARD = 'gap-0 py-3 sm:py-6'
const STAT_HEADER = 'gap-1 px-3 pb-0 sm:px-6 sm:pb-2'
const STAT_LABEL = 'text-xs sm:text-sm'
const STAT_VALUE = 'sd-display text-[1.75rem] leading-none font-semibold'

/*
 * Below 768 a row reads in lines: symbol and side, then price; the tags, the
 * quantity, then the trigger; the status and time, then the order id; and on a
 * working order its Cancel and Modify. The numbers are the cells' places.
 */
const ROW = cn(
  REFLOW_ROW,
  'max-md:before:order-[4] max-md:after:order-[10] md:max-xl:[&>td]:px-1.5'
)

/*
 * Cancel and Modify on a phone: two 100 wide buttons at the right of their
 * own line. Cancel's left margin is the line less both buttons and their gap,
 * so it never fits beside the status and order id and always starts a line.
 * The gap is the row's gap-x-2 in rem, so the pair stays on one line at any
 * default font size.
 */
const PHONE_ACTION = 'max-md:h-11 max-md:w-[100px] max-md:px-4 max-md:text-sm'

/*
 * Cancel and Modify pin at the right beside Symbol, so nothing
 * a trader acts on scrolls away. Modify is 72 wide, so Cancel pins 72 in.
 * The scrolling columns fade out under Cancel's left edge in the cell's own
 * ground, the cue that the table scrolls on.
 */
const PIN_CANCEL = cn(
  PIN,
  'md:max-xl:right-[72px] md:max-xl:shadow-[inset_1px_0_0_var(--color-line)]',
  'md:max-xl:before:pointer-events-none md:max-xl:before:absolute md:max-xl:before:inset-y-0 md:max-xl:before:right-full md:max-xl:before:w-4 md:max-xl:before:bg-linear-to-l md:max-xl:before:to-transparent'
)
const PIN_MODIFY = cn(PIN, 'md:max-xl:right-0')

// The fade's ground: the header's, and a row's at rest and under the pointer.
const FADE_HEAD = 'md:max-xl:before:from-raised'
const FADE_CELL = 'md:max-xl:before:from-surface md:max-xl:group-hover/row:before:from-raised'

// The last scrolling column keeps clear of the fade once scrolled to the end.
const CLEAR_FADE = 'md:max-xl:pr-4!'

/*
 * The table's own 8px scrollbar from 768 to 1279, a second cue that it
 * scrolls. The app draws every bar thin, and a Mac shows a thin bar only while
 * it moves. Where the engine styles ::-webkit-scrollbar, this container takes
 * those styles instead, which are always drawn, with the app's own thumb.
 * Other engines keep the app's thin bar. The app's scrollbar rules sit outside
 * any layer, so these need ! to win; each is written out whole so Tailwind
 * finds it.
 */
const TABLE_SCROLLBAR = cn(
  'md:max-xl:supports-[selector(::-webkit-scrollbar)]:[&>[data-slot=table-container]]:[scrollbar-width:auto]!',
  'md:max-xl:supports-[selector(::-webkit-scrollbar)]:[&>[data-slot=table-container]]:[scrollbar-color:auto]!',
  'md:max-xl:[&>[data-slot=table-container]::-webkit-scrollbar]:h-2!'
)

export default function OrderBook() {
  const { apiKey, user } = useAuthStore()
  const { isCrypto } = useSupportedExchanges()
  // The phone width the band lays out for: it mounts the Orders tools in one
  // place per width, so keyboard and screen-reader order follow what is drawn.
  const phone = useMediaQuery(PHONE_QUERY)
  const formatCurrency = useMemo(() => makeFormatCurrency(user?.broker), [user?.broker])
  const [orders, setOrders] = useState<Order[]>([])
  const [stats, setStats] = useState<OrderStats | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Filter state
  const [statusFilter, setStatusFilter] = useState<string[]>([])
  const [settingsOpen, setSettingsOpen] = useState(false)
  // The page band carries the Orders tab's tools, so the page holds which tab
  // shows rather than leaving it inside Tabs.
  const [tab, setTab] = useState('orders')

  // Sort state - Default: most recent first
  const [sortConfig, setSortConfig] = useState<SortConfig>({
    key: 'timestamp',
    direction: 'desc',
  })

  // Modify order state
  const [modifyDialogOpen, setModifyDialogOpen] = useState(false)
  const [modifyingOrder, setModifyingOrder] = useState<Order | null>(null)
  // SUDARSHAN: the modify dialog's quote ticks while it is open, instead of
  // being read once (useLiveQuote: one REST snapshot, then the socket).
  const {
    data: liveQuote,
    isLoading: isLoadingQuotes,
    feed: quoteFeed,
    calendar: quoteCalendar,
  } = useLiveQuote(modifyingOrder?.symbol ?? '', modifyingOrder?.exchange ?? '', {
    enabled: modifyDialogOpen && !!modifyingOrder,
    mode: 'Depth',
  })
  const quotes = liveQuote.ltp !== undefined ? liveQuote : null
  // SUDARSHAN: a figure the quote does not carry yet reads "-", never 0.
  const quoteFigure = (value: number | undefined) =>
    typeof value === 'number' && value > 0 ? formatCurrency(value) : '-'
  const [modifyForm, setModifyForm] = useState({
    quantity: 0,
    price: 0,
    trigger_price: 0,
    pricetype: 'MARKET' as string,
    product: 'MIS' as string,
  })

  // Filter and Sort orders
  const sortedAndFilteredOrders = useMemo(() => {
    // 1. Filter Logic
    const filtered =
      statusFilter.length === 0
        ? orders
<<<<<<< ours
        : orders.filter((order) => statusFilter.includes(filterStatus(order.order_status)))
||||||| base
        : orders.filter((order) => statusFilter.includes(order.order_status))
=======
        : orders.filter((order) => statusFilter.includes(normaliseOrderStatus(order.order_status)))
>>>>>>> theirs

    // 2. Sort Logic
    return [...filtered].sort((a, b) => {
      const aValue = a[sortConfig.key]
      const bValue = b[sortConfig.key]

      if (sortConfig.key === 'timestamp') {
        const aTime = parseTimestamp(aValue as string)
        const bTime = parseTimestamp(bValue as string)
        return sortConfig.direction === 'asc' ? aTime - bTime : bTime - aTime
      }

      // Numeric comparison for Price (broker payloads may carry it as string)
      if (sortConfig.key === 'price') {
        const aPrice = Number(aValue) || 0
        const bPrice = Number(bValue) || 0
        return sortConfig.direction === 'asc' ? aPrice - bPrice : bPrice - aPrice
      }

      // Standard string comparison for Symbol, Action, and Status
      if (aValue < bValue) return sortConfig.direction === 'asc' ? -1 : 1
      if (aValue > bValue) return sortConfig.direction === 'asc' ? 1 : -1

      // Symbol sort groups orders by instrument; order each group by price
      // so the book reads as a ladder per instrument (issue #1339 part 2).
      if (sortConfig.key === 'symbol') {
        return (Number(a.price) || 0) - (Number(b.price) || 0)
      }
      return 0
    })
  }, [orders, statusFilter, sortConfig])

  const requestSort = (key: SortKey) => {
    setSortConfig((prev) => ({
      key,
      direction: prev.key === key && prev.direction === 'asc' ? 'desc' : 'asc',
    }))
  }

  const hasActiveFilters = statusFilter.length > 0

  const toggleStatusFilter = (status: string) => {
    setStatusFilter((prev) => {
      if (prev.includes(status)) {
        return prev.filter((s) => s !== status)
      }
      return [...prev, status]
    })
  }

  const clearFilters = () => {
    setStatusFilter([])
  }

  // SUDARSHAN: what the broker last pushed for each order (kept app-wide, so a
  // page opened just after a fill holds it too), held over a lagging re-read.
  const beginRead = useLatestRead()
  const appMode = useThemeStore((s) => s.appMode)

  const fetchOrders = useCallback(
    async (showRefresh = false) => {
      if (!apiKey) {
        setIsLoading(false)
        return
      }

      if (showRefresh) setIsRefreshing(true)

      // SUDARSHAN: an answer a newer read has overtaken is dropped.
      const isLatest = beginRead()
      const askedAt = Date.now()
      try {
        const response = await tradingApi.getOrders(apiKey)
        if (!isLatest()) return
        if (response.status === 'success' && response.data) {
          noteOrderBook(response.data.orders || [], askedAt)
          setOrders(holdPushed(response.data.orders || [], pushedStatuses(), Date.now()))
          setStats(response.data.statistics)
          setError(null)
        } else {
          setError(response.message || 'Failed to fetch orders')
        }
      } catch {
        if (isLatest()) setError('Failed to fetch orders')
      } finally {
        if (isLatest()) {
          setIsLoading(false)
          setIsRefreshing(false)
        }
      }
    },
    [apiKey, beginRead]
  )

  useEffect(() => {
    fetchOrders()
  }, [fetchOrders])

  // Refresh on order events instead of polling
  // SUDARSHAN: the broker's own updates change their row at once and are
  // confirmed by a re-read; every order event, a Socket.IO reconnect, coming
  // back after 15 s and a 45 s re-sync while a market is open re-read the book.
  useOrderUpdates((frame) => {
    if (!frameFitsMode(frame, appMode)) return
    setOrders((current) => foldOrderUpdate(current, frame))
  })

  // SUDARSHAN: the last price of every instrument with a working order.
  const working = useMemo(() => {
    const seen = new Map<string, PriceableItem>()
    for (const order of orders) {
      if (isFinalStatus(order.order_status)) continue
      seen.set(`${order.exchange}:${order.symbol}`, {
        symbol: order.symbol,
        exchange: order.exchange,
      })
    }
    return Array.from(seen.values())
  }, [orders])
  // SUDARSHAN M6.9: a phone's cards subscribe themselves, drawn once a frame,
  // so this page's own subscription is off there and a tick never redraws it.
  const phone = usePhoneLayout()
  const {
    data: workingPrices,
    feed: workingFeed,
    calendar,
  } = useLivePrice(working, { enabled: working.length > 0 && !phone })
  const { isOpen: marketOpen, anyOpen: anyMarketOpen } = useMarketOpen(calendar)
  const {
    line: ltpLine,
    now: ltpNow,
    stale: ltpStale,
  } = useBookFeed(workingPrices, workingFeed, marketOpen)
  const priceOf = useMemo(
    () => new Map(workingPrices.map((row) => [`${row.exchange}:${row.symbol}`, row])),
    [workingPrices]
  )

  useBookSync(fetchOrders, { marketOpen: anyMarketOpen })

  // Listen for mode changes (live/analyze) and refresh data
  useEffect(() => {
    const unsubscribe = onModeChange(() => {
      fetchOrders()
    })
    return () => unsubscribe()
  }, [fetchOrders])

  // SUDARSHAN M6.9: each returns what became of the cancel, so the phone holds its
  // Cancel (src/sudarshan/books/sent.ts). One that may have reached the broker is
  // "not confirmed", never "failed".
  // SUDARSHAN M4.7: the call itself lives in books/orderSends.ts, moved there unchanged, so
  // the phone chart's line sheet makes the same one.
  const handleCancelOrder = (orderid: string): Promise<SendOutcome> =>
    cancelOrderSend(orderid, () => void fetchOrders(true))

  const handleCancelAllOrders = async (): Promise<SendOutcome | SentAnswer> => {
    // SUDARSHAN: the orders working now are the ones this cancels; their cancels are not alerts.
    noteCancelAllFromApp()
    // SUDARSHAN v0.25.0: one toast for one Cancel all. In Analyze mode the sandbox says the result
    // too (`analyzer_update`, hooks/useSocket.ts), and it showed twice ("Successfully canceled 2
    // orders" and "2 orders cancelled."), as a success even when nothing was working. Both now
    // count it in the same words (`cancelAllToast`) under one id; none working is neutral.
    // SUDARSHAN v0.25.0 (livecancel): only the orders the answer says a cancel was sent for show
    // "Cancel sent" (`cancelAllSettled`); one it does not name keeps its state, and the toast says
    // how many working orders it left (Upstox's own Cancel all leaves an after-market order).
    // SUDARSHAN v0.25.0 (phone review 2, M1): a warning or a refusal stays long enough to read, and
    // on a phone rises from the foot, clear of the Cancel all button (`cancelAllToastOptions`).
    const once = cancelAllToastOptions
    try {
      const response = await tradingApi.cancelAllOrders()
      if (response.status === 'success' || response.status === 'info') {
        const said = cancelAllToast(response)
        const style = said?.style ?? (response.status === 'info' ? 'info' : 'success')
        showToast[style](
          said?.text ?? response.message ?? 'All orders cancelled',
          'orders',
          once(style)
        )
        if (response.status === 'info') return 'refused'
        // Delay refresh to allow broker to process cancellations
        setTimeout(() => fetchOrders(true), 2000)
        return cancelAllSettled('sent', response)
      }
      const held = answeredHeld(response)
      if (held) {
        showToast.warning(heldText('cancelAll', held, response), 'orders', once('warning'))
        setTimeout(() => fetchOrders(true), 2000)
        return cancelAllSettled(held, response)
      }
      showToast.error(response.message || 'Failed to cancel all orders', 'orders', once('error'))
    } catch (error) {
      const outcome = thrownOutcome(error)
      const body = answerBody(error)
      if (outcome !== 'refused') {
        const reasons = cancelReasons(body)
        const words = `${heldText('cancelAll', outcome, body)}${reasons ? ` ${reasons}` : ''}`
        // With no answer at all the sandbox's toast may be the answer that never came: its own.
        showToast.warning(words, 'orders', once('warning', outcome !== 'unanswered'))
        setTimeout(() => fetchOrders(true), 2000)
        return cancelAllSettled(outcome, body)
      }
      // A cancel refused among them (the page's 400 carries the lists): counted as the sandbox
      // counts it; any other refusal in its own sentence.
      const said = cancelAllToast(body)
      showToast.error(
        said?.text ?? refusalReason(error) ?? 'Failed to cancel all orders',
        'orders',
        once('error')
      )
      // SUDARSHAN v0.25.0 (livecancel): the ones it did cancel are held until Orders shows them.
      const settled = cancelAllSettled('refused', body)
      if (settled !== 'refused') setTimeout(() => fetchOrders(true), 2000)
      return settled
    }
    return 'refused'
  }

  // SUDARSHAN N14.4: the positions beside the orders, read once for the leftover card and the
  // Cancel question, which says when an order is a position's only stop.
  const ordersCover = useOrdersCover({ orders, loading: isLoading, apiKey })
  // SUDARSHAN TD4 (M6.9): the question and the hold only; the two calls above are unchanged.
  const cancels = useOrderCancels({
    orders,
    loading: isLoading,
    onCancel: handleCancelOrder,
    onCancelAll: handleCancelAllOrders,
    cover: ordersCover,
  })

  const openModifyDialog = async (order: Order) => {
    setModifyingOrder(order)
    setModifyForm({
      quantity: order.quantity,
      price: order.price,
      trigger_price: order.trigger_price,
      pricetype: order.pricetype,
      product: order.product,
    })
    // SUDARSHAN: the quote below is useLiveQuote's, live while the dialog is open.
    setModifyDialogOpen(true)
  }

  // SUDARSHAN M4.7: the call itself lives in books/orderSends.ts, as the cancel above.
  const handleModifyOrder = async () => {
    if (!modifyingOrder) return
    // SUDARSHAN: a modify that may have gone (not confirmed) closes the form too, onto the book.
    const outcome = await modifyOrderSend(modifyingOrder, modifyForm, () => void fetchOrders(true))
    if (outcome !== 'refused') setModifyDialogOpen(false)
    // SUDARSHAN N14.1: the phone sheet marks the order while its change is not confirmed.
    return outcome
  }

  // SUDARSHAN v0.25.0: the wide dialog's button keeps the hold the phone sheet keeps
  // (books/modifyHold.ts): one change however it is pressed, none while an earlier change of
  // the order is held, and the reason said. The call above is unchanged.
  const wideChangeHeld = modifyingOrder ? cancels.changeHeld(modifyingOrder.orderid) : null
  const handleWideModify = () => {
    if (!modifyingOrder) return
    const sandbox = appMode === 'analyzer'
    const going = sendModifyHeld(sandbox, modifyingOrder, handleModifyOrder)
    if (going) return void going.catch(() => {})
    const why = modifyHeldNow(sandbox, modifyingOrder.orderid)
    if (why) showToast.warning(why, 'orders')
  }

  const exportToCSV = () => {
    if (sortedAndFilteredOrders.length === 0) {
      showToast.error('No data to export', 'system')
      return
    }

    try {
      const headers = [
        'Symbol',
        'Exchange',
        'Action',
        'Qty',
        'Price',
        'Trigger',
        'Type',
        ...(isCrypto ? [] : ['Product']),
        'Order ID',
        'Status',
        'Time',
      ]
      const rows = sortedAndFilteredOrders.map((o) => [
        sanitizeCSV(o.symbol),
        sanitizeCSV(o.exchange),
        sanitizeCSV(o.action),
        sanitizeCSV(o.quantity),
        sanitizeCSV(o.price),
        sanitizeCSV(o.trigger_price),
        sanitizeCSV(o.pricetype),
        ...(isCrypto ? [] : [sanitizeCSV(o.product)]),
        sanitizeCSV(o.orderid),
        sanitizeCSV(o.order_status),
        sanitizeCSV(o.timestamp),
      ])

      const csv = [headers, ...rows].map((row) => row.join(',')).join('\n')
      const blob = new Blob([csv], { type: 'text/csv' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      const filename = `orderbook_${new Date().toISOString().split('T')[0]}.csv`
      a.download = filename
      a.click()
      URL.revokeObjectURL(url)
      showToast.success(`Downloaded ${filename}`, 'clipboard')
    } catch {
      showToast.error('Failed to export CSV', 'system')
    }
  }

<<<<<<< ours
  // SUDARSHAN v0.25.0 (phone review 2, M3): every working order, a stop waiting for its trigger
  // included, as the cards count them: Cancel All was off with only such a stop working.
  const openOrders = orders.filter((o) => orderState(o.order_status).working)

  const FilterChip = ({ status, label }: { status: string; label: string }) => (
    <Button
      variant={statusFilter.includes(status) ? 'default' : 'outline'}
      size="sm"
      className="rounded-full"
      onClick={() => toggleStatusFilter(status)}
    >
      {label}
    </Button>
||||||| base
  const openOrders = orders.filter((o) => o.order_status === 'open')

  const FilterChip = ({ status, label }: { status: string; label: string }) => (
    <Button
      variant={statusFilter.includes(status) ? 'default' : 'outline'}
      size="sm"
      className={cn(
        'rounded-full',
        statusFilter.includes(status) && 'bg-pink-500 hover:bg-pink-600'
      )}
      onClick={() => toggleStatusFilter(status)}
    >
      {label}
    </Button>
=======
  const openOrders = orders.filter((o) => isWorkingOrder(o.order_status))

  const statusChip = (status: string, label: string) => (
    <FilterChip
      label={label}
      active={statusFilter.includes(status)}
      onToggle={() => toggleStatusFilter(status)}
    />
>>>>>>> theirs
  )

<<<<<<< ours
  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Order Book</h1>
        {/* SUDARSHAN N14.3: a phone's first screen keeps this line for the orders. */}
        {!phone && <p className="text-muted-foreground">View and manage your orders</p>}
      </div>

      <Tabs defaultValue="orders" className="space-y-6">
        {/* SUDARSHAN M6.9: 48dp tabs on a phone; the list grows to hold them. */}
        <TabsList className={phone ? 'h-auto' : 'h-10'}>
          <TabsTrigger value="orders" className={cn('min-w-[110px] text-sm', phone && 'h-12')}>
            Orders
          </TabsTrigger>
          <TabsTrigger value="gtt" className={cn('min-w-[110px] text-sm', phone && 'h-12')}>
            GTT
          </TabsTrigger>
        </TabsList>

        {/* SUDARSHAN M6.9: on a phone the Orders tab holds a card per order. The wide
            toolbar, stats and table below then take a tab value that never opens, so
            they are not mounted; the GTT tab and the modify dialog are the same on both. */}
        {phone && (
          <TabsContent value="orders" className="flex flex-col gap-3">
            {/* SUDARSHAN M5.20 (N10.3) */}
            <OrdersCoverCard
              orders={orders}
              loading={isLoading}
              byInstrument={ordersCover}
              onCancel={handleCancelOrder}
            />
            <OrderCards
              orders={orders}
              loading={isLoading}
              error={error}
              refreshing={isRefreshing}
              apiKey={apiKey}
              marketOpen={marketOpen}
              onRefresh={fetchOrders}
              onCancel={handleCancelOrder}
              onCancelAll={handleCancelAllOrders}
              onModify={openModifyDialog}
              modifyOpen={modifyDialogOpen}
              onModifyOpenChange={setModifyDialogOpen}
              cover={ordersCover}
            />
          </TabsContent>
        )}
        <TabsContent value={phone ? 'orders-wide' : 'orders'} className="space-y-6">
          {/* SUDARSHAN M5.20 (N10.3) */}
          {!phone && (
            <OrdersCoverCard
              orders={orders}
              loading={isLoading}
              byInstrument={ordersCover}
              onCancel={handleCancelOrder}
            />
          )}
          {/* Orders tab toolbar */}
          <div className="flex items-center justify-start sm:justify-end gap-2 flex-wrap">
            {/* SUDARSHAN: where the LTP of the working orders stands. */}
            {working.length > 0 && (
              <span className="flex min-h-9 items-center gap-1.5 sm:mr-auto">
                <span className="text-xs font-semibold text-muted-foreground">LTP</span>
                <LiveLine line={ltpLine} now={ltpNow} />
              </span>
            )}
            {/* Settings Button */}
            <Dialog open={settingsOpen} onOpenChange={setSettingsOpen}>
              <DialogTrigger asChild>
                <Button
                  variant={hasActiveFilters ? 'default' : 'outline'}
                  size="sm"
                  className="relative"
                >
                  <Settings2 className="h-4 w-4 mr-2" />
                  Filters
                  {hasActiveFilters && (
                    <span className="absolute -top-1 -right-1 w-2.5 h-2.5 bg-[color:var(--gold)] rounded-full" />
                  )}
                </Button>
              </DialogTrigger>
              <DialogContent className="max-w-md">
                <DialogHeader>
                  <DialogTitle>Order Filters</DialogTitle>
                  <DialogDescription>Filter orders by status</DialogDescription>
                </DialogHeader>

                <div className="space-y-6 py-4">
                  {/* Order Status */}
                  <div className="space-y-3">
                    <Label className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                      Order Status
                    </Label>
                    <div className="flex flex-wrap gap-2">
                      <FilterChip status="complete" label="Complete" />
                      <FilterChip status="open" label="Open" />
                      <FilterChip status="rejected" label="Rejected" />
                      <FilterChip status="cancelled" label="Cancelled" />
                    </div>
                  </div>
                </div>
||||||| base
  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Order Book</h1>
        <p className="text-muted-foreground">View and manage your orders</p>
      </div>

      <Tabs defaultValue="orders" className="space-y-6">
        <TabsList className="h-10">
          <TabsTrigger value="orders" className="min-w-[110px] text-sm">
            Orders
          </TabsTrigger>
          <TabsTrigger value="gtt" className="min-w-[110px] text-sm">
            GTT
          </TabsTrigger>
        </TabsList>

        <TabsContent value="orders" className="space-y-6">
          {/* Orders tab toolbar */}
          <div className="flex items-center justify-end gap-2 flex-wrap">
            {/* Settings Button */}
            <Dialog open={settingsOpen} onOpenChange={setSettingsOpen}>
              <DialogTrigger asChild>
                <Button
                  variant={hasActiveFilters ? 'default' : 'outline'}
                  size="sm"
                  className="relative"
                >
                  <Settings2 className="h-4 w-4 mr-2" />
                  Filters
                  {hasActiveFilters && (
                    <span className="absolute -top-1 -right-1 w-2.5 h-2.5 bg-red-500 rounded-full" />
                  )}
                </Button>
              </DialogTrigger>
              <DialogContent className="max-w-md">
                <DialogHeader>
                  <DialogTitle>Order Filters</DialogTitle>
                  <DialogDescription>Filter orders by status</DialogDescription>
                </DialogHeader>

                <div className="space-y-6 py-4">
                  {/* Order Status */}
                  <div className="space-y-3">
                    <Label className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                      Order Status
                    </Label>
                    <div className="flex flex-wrap gap-2">
                      <FilterChip status="complete" label="Complete" />
                      <FilterChip status="open" label="Open" />
                      <FilterChip status="rejected" label="Rejected" />
                      <FilterChip status="cancelled" label="Cancelled" />
                    </div>
                  </div>
                </div>
=======
  // A price of 0 is one the order does not carry: a MARKET order's price, or
  // no trigger, so it reads as --.
  const priceOrMissing = (value: number) => (Number(value) ? formatCurrency(value) : MISSING)
  const hasRows = !isLoading && !error && sortedAndFilteredOrders.length > 0
  const columnCount = isCrypto ? 12 : 13
  const sortProps = (key: SortKey) => ({
    active: sortConfig.key === key,
    direction: sortConfig.direction,
    onSort: hasRows ? () => requestSort(key) : undefined,
  })
>>>>>>> theirs

  /*
   * The Orders tab's tools. From 768 they sit before Cancel All on the band's
   * first line; on a phone they follow the tabs on the second. They mount in
   * one place only, so keyboard and screen-reader order follow the screen.
   */
  const orderTools = (
    <div className="col-start-2 row-start-2 flex items-center gap-1 pr-1.5 md:row-start-1 md:gap-2 md:pr-0 md:pl-4">
      {/* Settings Button */}
      <Dialog open={settingsOpen} onOpenChange={setSettingsOpen}>
        <DialogTrigger asChild>
          <Button variant="secondary" className={cn('relative', PHONE_TOOL, TABLET_TOOL)}>
            <SlidersHorizontal />
            <span className="max-md:sr-only">Filters</span>
            {hasActiveFilters && <FilterDot />}
          </Button>
        </DialogTrigger>
        <DialogContent className="sm:max-w-[448px]">
          <DialogHeader>
            <DialogTitle>Order Filters</DialogTitle>
            <DialogDescription>Filter orders by status</DialogDescription>
          </DialogHeader>

          <div className="space-y-2">
            {/* Order Status */}
            <Label className={FILTER_GROUP_LABEL}>Order Status</Label>
            <div className="flex flex-wrap gap-2">
              {statusChip('complete', 'Complete')}
              {statusChip('open', 'Open')}
              {statusChip('trigger pending', 'Trigger Pending')}
              {statusChip('rejected', 'Rejected')}
              {statusChip('cancelled', 'Cancelled')}
            </div>
          </div>

          <DialogFooter>
            <Button variant="ghost" className="max-md:h-11" onClick={clearFilters}>
              Clear All
            </Button>
            <Button className="max-md:h-11" onClick={() => setSettingsOpen(false)}>
              Done
            </Button>
<<<<<<< ours
            <Button
              variant="destructive"
              size="sm"
              disabled={openOrders.length === 0}
              aria-haspopup="dialog"
              onClick={cancels.askAll}
            >
              <X className="h-4 w-4 mr-2" />
              Cancel All
            </Button>
||||||| base
            <AlertDialog>
              <AlertDialogTrigger asChild>
                <Button variant="destructive" size="sm" disabled={openOrders.length === 0}>
                  <X className="h-4 w-4 mr-2" />
                  Cancel All
                </Button>
              </AlertDialogTrigger>
              <AlertDialogContent>
                <AlertDialogHeader>
                  <AlertDialogTitle>Cancel All Orders?</AlertDialogTitle>
                  <AlertDialogDescription>
                    This will cancel all {openOrders.length} open orders. This action cannot be
                    undone.
                  </AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                  <AlertDialogCancel>Keep Orders</AlertDialogCancel>
                  <AlertDialogAction onClick={handleCancelAllOrders}>Cancel All</AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>
=======
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Button
        variant="outline"
        className={cn(PHONE_TOOL, TABLET_TOOL)}
        onClick={() => fetchOrders(true)}
        disabled={isRefreshing}
      >
        <RefreshCw className={cn(isRefreshing && 'animate-spin')} />
        <span className="max-md:sr-only">Refresh</span>
      </Button>
      <Button variant="outline" className={cn(PHONE_TOOL, TABLET_TOOL)} onClick={exportToCSV}>
        <Download />
        <span className="max-md:sr-only">Export</span>
      </Button>
    </div>
  )

  return (
    <div data-page-flush className="flex min-w-0 flex-col">
      {/* The top bar carries the title; the h1 stays for assistive technology. */}
      <h1 className="sr-only">Order Book</h1>

      <Tabs value={tab} onValueChange={setTab} className="gap-0">
        {/*
         * The band and the tab strip. From 768 the description, the Orders
         * tools and Cancel All share the first line and the tabs the second;
         * on a phone Cancel All stays beside the description and the tools
         * sit at the right of the tabs. The DOM follows that order at each
         * width.
         */}
        <div className="bg-surface grid grid-cols-[minmax(0,1fr)_auto] md:grid-cols-[minmax(0,1fr)_auto_auto]">
          <div
            aria-hidden="true"
            className={cn('col-span-full row-start-1 border-b border-line', RULE)}
          />
          <div
            aria-hidden="true"
            className={cn('col-span-full row-start-2 border-b border-line', RULE)}
          />
          <div className="col-start-1 row-start-1 flex min-h-14 min-w-0 items-center pl-3 xl:pl-4">
            <p className="text-text-2 truncate text-sm leading-5">View and manage your orders</p>
>>>>>>> theirs
          </div>

<<<<<<< ours
          {/* Active Filters Bar */}
          {hasActiveFilters && (
            <div className="flex flex-wrap items-center gap-3">
              <span className="text-sm text-muted-foreground">Active Filters:</span>
              {statusFilter.map((status) => (
                <Badge
                  key={status}
                  variant="secondary"
                  className="border-transparent bg-[color:var(--primary-tint)] text-primary"
                >
                  {status}
                </Badge>
              ))}
              <Button
                variant="outline"
                size="sm"
                className="text-destructive border-destructive/50 hover:bg-destructive/10"
                onClick={clearFilters}
              >
                Clear All
              </Button>
||||||| base
          {/* Active Filters Bar */}
          {hasActiveFilters && (
            <div className="flex flex-wrap items-center gap-3">
              <span className="text-sm text-muted-foreground">Active Filters:</span>
              {statusFilter.map((status) => (
                <Badge
                  key={status}
                  variant="secondary"
                  className="bg-pink-500/10 text-pink-600 border-pink-500/30"
                >
                  {status}
                </Badge>
              ))}
              <Button
                variant="outline"
                size="sm"
                className="text-red-500 border-red-500/50 hover:bg-red-500/10"
                onClick={clearFilters}
              >
                Clear All
              </Button>
=======
          {tab === 'orders' && !phone && orderTools}

          {tab === 'orders' && (
            <div className="col-start-2 row-start-1 flex items-center pr-3 pl-3 md:col-start-3 md:pl-4 xl:pr-4">
              <AlertDialog>
                <AlertDialogTrigger asChild>
                  <Button
                    variant="danger-outline"
                    className={cn('max-md:h-11 max-md:px-4', TABLET_TOOL)}
                    disabled={openOrders.length === 0}
                  >
                    <X />
                    Cancel All
                  </Button>
                </AlertDialogTrigger>
                <AlertDialogContent>
                  <AlertDialogHeader>
                    <AlertDialogTitle>Cancel All Orders?</AlertDialogTitle>
                    <AlertDialogDescription>
                      This will cancel all {openOrders.length} open orders. This action cannot be
                      undone.
                    </AlertDialogDescription>
                  </AlertDialogHeader>
                  <AlertDialogFooter>
                    <AlertDialogCancel className="max-md:h-11">Keep Orders</AlertDialogCancel>
                    {/* The final confirm is the one solid danger. */}
                    <AlertDialogAction
                      className={cn(buttonVariants({ variant: 'destructive' }), 'max-md:h-11')}
                      onClick={handleCancelAllOrders}
                    >
                      Cancel All
                    </AlertDialogAction>
                  </AlertDialogFooter>
                </AlertDialogContent>
              </AlertDialog>
>>>>>>> theirs
            </div>
          )}

<<<<<<< ours
          {/* Stats Cards */}
          <div className="grid grid-cols-3 gap-2 sm:gap-4 md:grid-cols-5">
            <Card className={STAT_CARD}>
              <CardHeader className={STAT_HEADER}>
                <CardDescription className={STAT_LABEL}>Buy Orders</CardDescription>
                <CardTitle className={cn(STAT_VALUE, 'text-[color:var(--buy-solid)]')}>
                  {stats?.total_buy_orders ?? 0}
                </CardTitle>
              </CardHeader>
            </Card>
            <Card className={STAT_CARD}>
              <CardHeader className={STAT_HEADER}>
                <CardDescription className={STAT_LABEL}>Sell Orders</CardDescription>
                <CardTitle className={cn(STAT_VALUE, 'text-[color:var(--sell-solid)]')}>
                  {stats?.total_sell_orders ?? 0}
                </CardTitle>
              </CardHeader>
            </Card>
            <Card className={STAT_CARD}>
              <CardHeader className={STAT_HEADER}>
                <CardDescription className={STAT_LABEL}>Completed</CardDescription>
                <CardTitle className={STAT_VALUE}>{stats?.total_completed_orders ?? 0}</CardTitle>
              </CardHeader>
            </Card>
            <Card className={STAT_CARD}>
              <CardHeader className={STAT_HEADER}>
                <CardDescription className={STAT_LABEL}>Open</CardDescription>
                <CardTitle className={cn(STAT_VALUE, 'text-[color:var(--warning-text)]')}>
                  {stats?.total_open_orders ?? 0}
                </CardTitle>
              </CardHeader>
            </Card>
            <Card className={STAT_CARD}>
              <CardHeader className={STAT_HEADER}>
                <CardDescription className={STAT_LABEL}>Rejected</CardDescription>
                <CardTitle className={cn(STAT_VALUE, 'text-[color:var(--down)]')}>
                  {stats?.total_rejected_orders ?? 0}
                </CardTitle>
              </CardHeader>
            </Card>
          </div>
||||||| base
          {/* Stats Cards */}
          <div className="grid gap-4 md:grid-cols-5">
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Buy Orders</CardDescription>
                <CardTitle className="text-2xl text-green-600">
                  {stats?.total_buy_orders ?? 0}
                </CardTitle>
              </CardHeader>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Sell Orders</CardDescription>
                <CardTitle className="text-2xl text-red-600">
                  {stats?.total_sell_orders ?? 0}
                </CardTitle>
              </CardHeader>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Completed</CardDescription>
                <CardTitle className="text-2xl">{stats?.total_completed_orders ?? 0}</CardTitle>
              </CardHeader>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Open</CardDescription>
                <CardTitle className="text-2xl text-blue-600">
                  {stats?.total_open_orders ?? 0}
                </CardTitle>
              </CardHeader>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Rejected</CardDescription>
                <CardTitle className="text-2xl text-red-600">
                  {stats?.total_rejected_orders ?? 0}
                </CardTitle>
              </CardHeader>
            </Card>
          </div>
=======
          <TabsList className="col-start-1 row-start-2 h-13 border-transparent md:col-span-full md:h-10 xl:pl-1">
            <TabsTrigger value="orders" className="flex-none">
              Orders
            </TabsTrigger>
            <TabsTrigger value="gtt" className="flex-none">
              GTT
            </TabsTrigger>
          </TabsList>

          {tab === 'orders' && phone && orderTools}
        </div>

        <TabsContent value="orders" className={TABLE_SCROLLBAR}>
          {/* Active Filters Bar */}
          {hasActiveFilters && <ActiveFiltersRow values={statusFilter} onClear={clearFilters} />}

          {/* The day's counts from the server, whatever the filter. */}
          <SummaryStrip
            columns="grid-cols-5"
            items={[
              { label: 'Buy Orders', value: stats?.total_buy_orders ?? MISSING },
              { label: 'Sell Orders', value: stats?.total_sell_orders ?? MISSING },
              { label: 'Completed', value: stats?.total_completed_orders ?? MISSING },
              { label: 'Open', value: stats?.total_open_orders ?? MISSING },
              { label: 'Rejected', value: stats?.total_rejected_orders ?? MISSING },
            ]}
          />
>>>>>>> theirs

          {/* Orders Table */}
<<<<<<< ours
          <Card>
            <CardContent className="relative px-3 py-0 sm:px-6">
||||||| base
          <Card>
            <CardContent className="py-0">
=======
          <Table className="max-md:block md:max-xl:text-xs">
            <TableHeader className="max-md:block">
              <TableRow className={cn(SORT_BAR_ROW, 'md:max-xl:[&>th]:px-1.5')}>
                <SortHead
                  label="Symbol"
                  {...sortProps('symbol')}
                  className={cn('2xl:w-32', PIN_SYMBOL, PINNED_HEAD)}
                />
                <TableHead className={cn('w-[72px]', SORT_BAR_HIDE)}>Exchange</TableHead>
                <SortHead label="Action" {...sortProps('action')} className="w-16" />
                <TableHead className={cn('w-16 text-right', SORT_BAR_HIDE)}>Qty</TableHead>
                <SortHead
                  label="Price"
                  align="right"
                  {...sortProps('price')}
                  className="w-[104px]"
                />
                <TableHead className={cn('w-24 text-right', SORT_BAR_HIDE)}>Trigger</TableHead>
                <TableHead className={cn('w-[72px]', SORT_BAR_HIDE)}>Type</TableHead>
                {!isCrypto && <TableHead className={cn('w-16', SORT_BAR_HIDE)}>Product</TableHead>}
                <TableHead className={cn('w-[124px]', SORT_BAR_HIDE)}>Order ID</TableHead>
                <SortHead label="Status" {...sortProps('order_status')} className="w-[124px]" />
                <SortHead
                  label="Time"
                  {...sortProps('timestamp')}
                  className={cn('w-[100px]', CLEAR_FADE)}
                />
                <TableHead
                  className={cn(
                    'w-16 text-center',
                    PIN_CANCEL,
                    PINNED_HEAD,
                    FADE_HEAD,
                    SORT_BAR_HIDE
                  )}
                >
                  Cancel
                </TableHead>
                <TableHead
                  className={cn(
                    'w-[72px] min-w-[72px] text-center',
                    PIN_MODIFY,
                    PINNED_HEAD,
                    SORT_BAR_HIDE
                  )}
                >
                  Modify
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody className="max-md:block">
>>>>>>> theirs
              {isLoading ? (
                <SkeletonRows
                  rows={8}
                  rowClassName={SKELETON_REFLOW_ROW}
                  blockClassName="h-3"
                  widths={[
                    'w-28',
                    'w-9',
                    'w-9',
                    'w-8',
                    'w-16',
                    'w-14',
                    'w-12',
                    ...(isCrypto ? [] : ['w-9']),
                    'w-24',
                    'w-16',
                    'w-16',
                    'w-5',
                    'w-5',
                  ]}
                />
              ) : error ? (
                <StateRow colSpan={columnCount}>
                  <BookError message={error} />
                </StateRow>
              ) : sortedAndFilteredOrders.length === 0 ? (
                <StateRow colSpan={columnCount}>
                  {hasActiveFilters ? (
                    <EmptyState
                      icon={Funnel}
                      title="No orders match your filters"
                      description="Try adjusting or clearing your filters to see results."
                      action={
                        <Button variant="ghost" size="sm" onClick={clearFilters}>
                          Clear Filters
                        </Button>
                      }
                    />
                  ) : (
                    <EmptyState
                      icon={ClipboardList}
                      title="No orders today"
                      description="Orders you place will display here."
                    />
                  )}
                </StateRow>
              ) : (
<<<<<<< ours
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead
                          className="w-[120px] cursor-pointer hover:bg-muted/50 transition-colors"
                          onClick={() => requestSort('symbol')}
                        >
                          <div className="flex items-center gap-1">
                            Symbol
                            {sortConfig.key === 'symbol' &&
                              (sortConfig.direction === 'asc' ? (
                                <ArrowUp className="h-3 w-3" />
                              ) : (
                                <ArrowDown className="h-3 w-3" />
                              ))}
                          </div>
                        </TableHead>
                        <TableHead className="w-[80px]">Exchange</TableHead>
                        <TableHead
                          className="w-[70px] cursor-pointer hover:bg-muted/50 transition-colors"
                          onClick={() => requestSort('action')}
                        >
                          <div className="flex items-center gap-1">
                            Action
                            {sortConfig.key === 'action' &&
                              (sortConfig.direction === 'asc' ? (
                                <ArrowUp className="h-3 w-3" />
                              ) : (
                                <ArrowDown className="h-3 w-3" />
                              ))}
                          </div>
                        </TableHead>
                        <TableHead className="w-[70px] text-right">Qty</TableHead>
                        <TableHead
                          className="w-[100px] text-right cursor-pointer hover:bg-muted/50 transition-colors"
                          onClick={() => requestSort('price')}
                        >
                          <div className="flex items-center justify-end gap-1">
                            Price
                            {sortConfig.key === 'price' &&
                              (sortConfig.direction === 'asc' ? (
                                <ArrowUp className="h-3 w-3" />
                              ) : (
                                <ArrowDown className="h-3 w-3" />
                              ))}
                          </div>
                        </TableHead>
                        <TableHead className="w-[100px] text-right">Trigger</TableHead>
                        {/* SUDARSHAN: the live price beside a working order. */}
                        <TableHead className="w-[100px] text-right">LTP</TableHead>
                        <TableHead className="w-[80px]">Type</TableHead>
                        {!isCrypto && <TableHead className="w-[70px]">Product</TableHead>}
                        <TableHead className="w-[140px]">Order ID</TableHead>
                        <TableHead
                          className="w-[100px] cursor-pointer hover:bg-muted/50 transition-colors"
                          onClick={() => requestSort('order_status')}
                        >
                          <div className="flex items-center gap-1">
                            Status
                            {sortConfig.key === 'order_status' &&
                              (sortConfig.direction === 'asc' ? (
                                <ArrowUp className="h-3 w-3" />
                              ) : (
                                <ArrowDown className="h-3 w-3" />
                              ))}
                          </div>
                        </TableHead>
                        <TableHead
                          className="w-[100px] cursor-pointer hover:bg-muted/50 transition-colors"
                          onClick={() => requestSort('timestamp')}
                        >
                          <div className="flex items-center gap-1">
                            Time
                            {sortConfig.key === 'timestamp' &&
                              (sortConfig.direction === 'asc' ? (
                                <ArrowUp className="h-3 w-3" />
                              ) : (
                                <ArrowDown className="h-3 w-3" />
                              ))}
                          </div>
                        </TableHead>
                        <TableHead className="w-[60px]">Cancel</TableHead>
                        <TableHead className="w-[60px]">Modify</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {sortedAndFilteredOrders.map((order, index) => {
                        const status = statusConfig[order.order_status] || statusConfig.open
                        const StatusIcon = status.icon
                        // SUDARSHAN v0.25.0 (phone review 2, M3): the cards' working test (open,
                        // or a stop waiting for its trigger); Cancel and Modify are unchanged.
                        const canCancel = orderState(order.order_status).working
                        // SUDARSHAN v0.25.0 (phone review 2, L3): why it ended, in the row.
                        const reason = endedReason(order)

                        return (
                          <TableRow key={`${order.orderid}-${index}`}>
                            <TableCell className="font-medium">
                              <BookSymbolLink symbol={order.symbol} exchange={order.exchange} />
                            </TableCell>
                            <TableCell>
                              <Badge variant="outline">{order.exchange}</Badge>
                            </TableCell>
                            <TableCell>
                              <Badge className={SIDE_BADGE[order.action]}>{order.action}</Badge>
                            </TableCell>
                            <TableCell className="text-right font-mono">{order.quantity}</TableCell>
                            <TableCell className="text-right font-mono">
                              {/* SUDARSHAN v0.25.0: "Market" and the average, never a guess. */}
                              <OrderPrice order={order} format={formatCurrency} />
                            </TableCell>
                            <TableCell className="text-right font-mono">
                              {formatCurrency(order.trigger_price)}
                            </TableCell>
                            <TableCell className="text-right font-mono">
                              {/* SUDARSHAN: working orders only; a final one has no price to watch. */}
                              {(() => {
                                const live = isFinalStatus(order.order_status)
                                  ? undefined
                                  : priceOf.get(`${order.exchange}:${order.symbol}`)
                                return live ? (
                                  <TickPrice
                                    value={live.ltp}
                                    direction={live._tick}
                                    stale={ltpStale(live)}
                                    format={formatCurrency}
                                  />
                                ) : (
                                  <span className="text-muted-foreground">-</span>
                                )
                              })()}
                            </TableCell>
                            <TableCell>
                              <Badge variant="secondary">{order.pricetype}</Badge>
                            </TableCell>
                            {!isCrypto && (
                              <TableCell>
                                <Badge variant="outline">{order.product}</Badge>
                              </TableCell>
||||||| base
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead
                          className="w-[120px] cursor-pointer hover:bg-muted/50 transition-colors"
                          onClick={() => requestSort('symbol')}
                        >
                          <div className="flex items-center gap-1">
                            Symbol
                            {sortConfig.key === 'symbol' &&
                              (sortConfig.direction === 'asc' ? (
                                <ArrowUp className="h-3 w-3" />
                              ) : (
                                <ArrowDown className="h-3 w-3" />
                              ))}
                          </div>
                        </TableHead>
                        <TableHead className="w-[80px]">Exchange</TableHead>
                        <TableHead
                          className="w-[70px] cursor-pointer hover:bg-muted/50 transition-colors"
                          onClick={() => requestSort('action')}
                        >
                          <div className="flex items-center gap-1">
                            Action
                            {sortConfig.key === 'action' &&
                              (sortConfig.direction === 'asc' ? (
                                <ArrowUp className="h-3 w-3" />
                              ) : (
                                <ArrowDown className="h-3 w-3" />
                              ))}
                          </div>
                        </TableHead>
                        <TableHead className="w-[70px] text-right">Qty</TableHead>
                        <TableHead
                          className="w-[100px] text-right cursor-pointer hover:bg-muted/50 transition-colors"
                          onClick={() => requestSort('price')}
                        >
                          <div className="flex items-center justify-end gap-1">
                            Price
                            {sortConfig.key === 'price' &&
                              (sortConfig.direction === 'asc' ? (
                                <ArrowUp className="h-3 w-3" />
                              ) : (
                                <ArrowDown className="h-3 w-3" />
                              ))}
                          </div>
                        </TableHead>
                        <TableHead className="w-[100px] text-right">Trigger</TableHead>
                        <TableHead className="w-[80px]">Type</TableHead>
                        {!isCrypto && <TableHead className="w-[70px]">Product</TableHead>}
                        <TableHead className="w-[140px]">Order ID</TableHead>
                        <TableHead
                          className="w-[100px] cursor-pointer hover:bg-muted/50 transition-colors"
                          onClick={() => requestSort('order_status')}
                        >
                          <div className="flex items-center gap-1">
                            Status
                            {sortConfig.key === 'order_status' &&
                              (sortConfig.direction === 'asc' ? (
                                <ArrowUp className="h-3 w-3" />
                              ) : (
                                <ArrowDown className="h-3 w-3" />
                              ))}
                          </div>
                        </TableHead>
                        <TableHead
                          className="w-[100px] cursor-pointer hover:bg-muted/50 transition-colors"
                          onClick={() => requestSort('timestamp')}
                        >
                          <div className="flex items-center gap-1">
                            Time
                            {sortConfig.key === 'timestamp' &&
                              (sortConfig.direction === 'asc' ? (
                                <ArrowUp className="h-3 w-3" />
                              ) : (
                                <ArrowDown className="h-3 w-3" />
                              ))}
                          </div>
                        </TableHead>
                        <TableHead className="w-[60px]">Cancel</TableHead>
                        <TableHead className="w-[60px]">Modify</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {sortedAndFilteredOrders.map((order, index) => {
                        const status = statusConfig[order.order_status] || statusConfig.open
                        const StatusIcon = status.icon
                        const canCancel = order.order_status === 'open'

                        return (
                          <TableRow key={`${order.orderid}-${index}`}>
                            <TableCell className="font-medium">
                              <ChartSymbolLink symbol={order.symbol} exchange={order.exchange} />
                            </TableCell>
                            <TableCell>
                              <Badge variant="outline">{order.exchange}</Badge>
                            </TableCell>
                            <TableCell>
                              <Badge
                                variant={order.action === 'BUY' ? 'default' : 'destructive'}
                                className={order.action === 'BUY' ? 'bg-green-500' : ''}
                              >
                                {order.action}
                              </Badge>
                            </TableCell>
                            <TableCell className="text-right font-mono">{order.quantity}</TableCell>
                            <TableCell className="text-right font-mono">
                              {formatCurrency(order.price)}
                            </TableCell>
                            <TableCell className="text-right font-mono">
                              {formatCurrency(order.trigger_price)}
                            </TableCell>
                            <TableCell>
                              <Badge variant="secondary">{order.pricetype}</Badge>
                            </TableCell>
                            {!isCrypto && (
                              <TableCell>
                                <Badge variant="outline">{order.product}</Badge>
                              </TableCell>
=======
                keyedRows(sortedAndFilteredOrders, (o) => o.orderid).map(({ key, row: order }) => {
                  // A status this page has no style for keeps its own words and
                  // an empty ring; it is never shown as "open" when it is not.
                  const normalised = normaliseOrderStatus(order.order_status)
                  const tone = ORDER_STATUS_TONE[normalised]
                  const statusLabel = tone ? normalised : String(order.order_status ?? '')
                  const canCancel = isWorkingOrder(order.order_status)

                  return (
                    <TableRow key={key} className={cn('group/row', ROW)}>
                      <TableCell
                        className={cn('font-medium', PIN_SYMBOL, PINNED_CELL, 'max-md:order-[1]')}
                      >
                        <ChartSymbolLink
                          symbol={order.symbol}
                          exchange={order.exchange}
                          className="font-mono"
                        />
                      </TableCell>
                      <TableCell className="max-md:order-[5]">
                        <Badge variant="secondary" className="font-mono">
                          {order.exchange}
                        </Badge>
                      </TableCell>
                      <TableCell className="max-md:order-[2]">
                        <Badge variant={sideVariant(order.action)} className="font-mono">
                          {order.action}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-right font-mono tabular-nums max-md:order-[8]">
                        <PhoneLabel>Qty</PhoneLabel>
                        {order.quantity}
                      </TableCell>
                      <TableCell className="text-right font-mono tabular-nums max-md:order-[3] max-md:ml-auto max-md:font-medium">
                        {priceOrMissing(order.price)}
                      </TableCell>
                      <TableCell className="text-right font-mono tabular-nums max-md:order-[9] max-md:ml-auto max-md:text-xs">
                        <PhoneLabel>Trigger</PhoneLabel>
                        {priceOrMissing(order.trigger_price)}
                      </TableCell>
                      <TableCell className="max-md:order-[6]">
                        <Badge variant="secondary" className="font-mono">
                          {order.pricetype}
                        </Badge>
                      </TableCell>
                      {!isCrypto && (
                        <TableCell className="max-md:order-[7]">
                          <Badge variant="secondary" className="font-mono">
                            {order.product}
                          </Badge>
                        </TableCell>
                      )}
                      <TableCell className="text-text-2 font-mono text-xs max-md:order-[13] max-md:ml-auto">
                        {order.orderid}
                      </TableCell>
                      <TableCell className="max-md:order-[11]">
                        <Badge variant={tone ?? 'status-unknown'}>{statusLabel}</Badge>
                      </TableCell>
                      <TableCell
                        className={cn(
                          'text-text-2 font-mono text-xs max-md:order-[12]',
                          CLEAR_FADE
                        )}
                      >
                        {formatTime(order.timestamp)}
                      </TableCell>
                      <TableCell
                        className={cn(
                          'text-center',
                          PIN_CANCEL,
                          PINNED_CELL,
                          FADE_CELL,
                          'py-1 max-md:order-[14] max-md:mt-1.5 max-md:ml-[calc(100%_-_200px_-_var(--spacing)_*_2)] max-md:empty:hidden'
                        )}
                      >
                        {canCancel && (
                          <Button
                            variant="ghost"
                            size="icon-sm"
                            className={cn(
                              'text-loss hover:bg-loss-soft/56 hover:text-loss active:bg-loss-soft active:text-loss max-md:border-loss',
                              PHONE_ACTION
>>>>>>> theirs
                            )}
<<<<<<< ours
                            <TableCell className="font-mono text-xs">{order.orderid}</TableCell>
                            {/* SUDARSHAN v0.25.0 (phone review 2, L4): the lines under the status
                                wrap in a column of their own width; "Not confirmed: ..." on one
                                line pushed Cancel and Modify out of the table's box at 1366. */}
                            <TableCell className="whitespace-normal">
                              {/* SUDARSHAN L4 (v0.17.0 review): a cancel on its way, as the cards say it. */}
                              <div className="flex max-w-[12rem] flex-col items-start gap-1">
                                {/* The icon beside the first line when a narrow column wraps the words. */}
                                <div className={cn('flex items-start gap-1', status.color)}>
                                  <StatusIcon className="mt-0.5 h-4 w-4 shrink-0" />
                                  <span className="text-sm">{status.label}</span>
                                </div>
                                {reason && (
                                  <span
                                    data-testid="order-reason"
                                    className="text-xs leading-snug [overflow-wrap:anywhere] text-[color:var(--text-secondary)]"
                                  >
                                    <span className="font-semibold">
                                      {appMode === 'analyzer' ? 'Sandbox' : 'Broker'} says:
                                    </span>{' '}
                                    {reason}
                                  </span>
                                )}
                                {cancels.mark(order.orderid)}
                              </div>
                            </TableCell>
                            <TableCell className="text-sm text-muted-foreground">
                              {formatTime(order.timestamp)}
                            </TableCell>
                            <TableCell>
                              {canCancel && (
                                <Button
                                  variant="ghost"
                                  size="icon"
                                  className="h-8 w-8 text-destructive hover:text-destructive hover:bg-destructive/10"
                                  onClick={() => cancels.ask(order)}
                                  aria-haspopup="dialog"
                                  aria-label={`Cancel order ${order.orderid}`}
                                >
                                  <X className="h-4 w-4" />
                                </Button>
                              )}
                            </TableCell>
                            <TableCell>
                              {canCancel && (
                                <Button
                                  variant="ghost"
                                  size="icon"
                                  className="h-8 w-8 text-primary hover:text-primary/80"
                                  onClick={() => openModifyDialog(order)}
                                  // SUDARSHAN L4: greyed while its cancel is on its way, as on the cards.
                                  disabled={cancels.held(order.orderid)}
                                  aria-label={`Modify order for ${order.symbol}`}
                                >
                                  <Pencil className="h-4 w-4" />
                                </Button>
                              )}
                            </TableCell>
                          </TableRow>
                        )
                      })}
                    </TableBody>
                  </Table>
                </div>
||||||| base
                            <TableCell className="font-mono text-xs">{order.orderid}</TableCell>
                            <TableCell>
                              <div className={cn('flex items-center gap-1', status.color)}>
                                <StatusIcon className="h-4 w-4" />
                                <span className="text-sm">{status.label}</span>
                              </div>
                            </TableCell>
                            <TableCell className="text-sm text-muted-foreground">
                              {formatTime(order.timestamp)}
                            </TableCell>
                            <TableCell>
                              {canCancel && (
                                <Button
                                  variant="ghost"
                                  size="icon"
                                  className="h-8 w-8 text-destructive hover:text-destructive hover:bg-destructive/10"
                                  onClick={() => handleCancelOrder(order.orderid)}
                                  aria-label={`Cancel order ${order.orderid}`}
                                >
                                  <X className="h-4 w-4" />
                                </Button>
                              )}
                            </TableCell>
                            <TableCell>
                              {canCancel && (
                                <Button
                                  variant="ghost"
                                  size="icon"
                                  className="h-8 w-8 text-blue-500 hover:text-blue-600"
                                  onClick={() => openModifyDialog(order)}
                                  aria-label={`Modify order for ${order.symbol}`}
                                >
                                  <Pencil className="h-4 w-4" />
                                </Button>
                              )}
                            </TableCell>
                          </TableRow>
                        )
                      })}
                    </TableBody>
                  </Table>
                </div>
=======
                            onClick={() => handleCancelOrder(order.orderid)}
                            aria-label={`Cancel order ${order.orderid}`}
                          >
                            <X />
                            <span className="md:hidden">Cancel</span>
                          </Button>
                        )}
                      </TableCell>
                      <TableCell
                        className={cn(
                          'text-center',
                          PIN_MODIFY,
                          PINNED_CELL,
                          'py-1 max-md:order-[15] max-md:mt-1.5 max-md:empty:hidden'
                        )}
                      >
                        {canCancel && (
                          <Button
                            variant="ghost"
                            size="icon-sm"
                            className={cn('text-foreground max-md:border-edge', PHONE_ACTION)}
                            onClick={() => openModifyDialog(order)}
                            aria-label={`Modify order for ${order.symbol}`}
                          >
                            <Pencil />
                            <span className="md:hidden">Modify</span>
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  )
                })
>>>>>>> theirs
              )}
<<<<<<< ours
              {/* SUDARSHAN: on a phone the table scrolls sideways; the fade says so. */}
              {!isLoading && !error && sortedAndFilteredOrders.length > 0 && (
                <div
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-y-0 right-3 w-10 bg-gradient-to-l from-card to-transparent sm:right-6 md:hidden"
                />
              )}
            </CardContent>
          </Card>
||||||| base
            </CardContent>
          </Card>
=======
            </TableBody>
          </Table>
>>>>>>> theirs
        </TabsContent>

<<<<<<< ours
        <TabsContent value="gtt" className="space-y-6">
          {/* SUDARSHAN B1 (M5.6, M6.1): on a phone a card per GTT, with the tab's own handlers. */}
          <GttTab cards={phone} />
||||||| base
        <TabsContent value="gtt" className="space-y-6">
          <GttTab />
=======
        <TabsContent value="gtt">
          <div className="p-3 xl:p-4">
            <GttTab />
          </div>
>>>>>>> theirs
        </TabsContent>
      </Tabs>
      {cancels.dialog}

      {/* SUDARSHAN N14.1: below 48rem Modify is a sheet; the dialog below is the wide screen's. */}
      {phone && (
        <ModifySheet
          open={modifyDialogOpen}
          onOpenChange={setModifyDialogOpen}
          order={modifyingOrder}
          orders={orders}
          apiKey={apiKey}
          quote={{
            ltp: quotes?.ltp,
            loading: isLoadingQuotes,
            feed: quoteFeed,
            calendar: quoteCalendar,
          }}
          form={modifyForm}
          onForm={(figures) => setModifyForm((form) => ({ ...form, ...figures }))}
          onSend={handleModifyOrder}
        />
      )}

      {/* Modify Order Dialog */}
<<<<<<< ours
      <Dialog open={modifyDialogOpen && !phone} onOpenChange={setModifyDialogOpen}>
        <DialogContent className="sm:max-w-[550px]">
||||||| base
      <Dialog open={modifyDialogOpen} onOpenChange={setModifyDialogOpen}>
        <DialogContent className="sm:max-w-[550px]">
=======
      <Dialog open={modifyDialogOpen} onOpenChange={setModifyDialogOpen}>
        <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-[560px]">
>>>>>>> theirs
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <span>Modify Order</span>
<<<<<<< ours
              <Badge className={SIDE_BADGE[modifyingOrder?.action ?? '']}>
||||||| base
              <Badge
                variant={modifyingOrder?.action === 'BUY' ? 'default' : 'destructive'}
                className={modifyingOrder?.action === 'BUY' ? 'bg-green-500' : ''}
              >
=======
              <Badge variant={sideVariant(modifyingOrder?.action)} className="font-mono">
>>>>>>> theirs
                {modifyingOrder?.action}
              </Badge>
            </DialogTitle>
            <DialogDescription className="sr-only">Modify order details</DialogDescription>
          </DialogHeader>

          {/* Symbol and Order Info */}
          <div className="bg-raised space-y-3 rounded-md p-4">
            <div className="flex items-start justify-between gap-4">
              <div className="min-w-0 space-y-1">
                <div className="font-mono text-lg leading-7 font-semibold break-all">
                  {modifyingOrder?.symbol}
                </div>
                <Badge variant="outline" className="font-mono">
                  {modifyingOrder?.exchange}
                </Badge>
              </div>
              <div className="shrink-0 text-right">
                <div className={MICRO}>Order ID</div>
                <div className="font-mono text-sm leading-5">{modifyingOrder?.orderid}</div>
              </div>
            </div>
            <div
              className={cn(
                'flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line pt-3',
                RULE
              )}
            >
              <div className="flex items-center gap-2">
                <span className="text-text-2 text-xs">Type:</span>
                <Badge variant="outline" className="font-mono">
                  {modifyForm.pricetype}
                </Badge>
              </div>
              {!isCrypto && (
                <div className="flex items-center gap-2">
                  <span className="text-text-2 text-xs">Product:</span>
                  <Badge variant="outline" className="font-mono">
                    {modifyForm.product}
                  </Badge>
                </div>
              )}
              <div className="flex items-center gap-2">
                <span className="text-text-2 text-xs">Qty:</span>
                <span className="font-mono text-sm font-semibold">{modifyForm.quantity}</span>
              </div>
            </div>
          </div>

          {/* Market Quotes Section */}
<<<<<<< ours
          <div className="rounded-lg border bg-muted/50 p-4">
            <div className="flex items-center justify-between mb-3">
              <span className="text-sm font-medium">Market Data</span>
              {/* SUDARSHAN: live while the dialog is open, with its status. */}
              {isLoadingQuotes ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                quotes &&
                modifyingOrder && (
                  <QuoteStatus
                    exchange={modifyingOrder.exchange}
                    symbol={modifyingOrder.symbol}
                    feed={quoteFeed}
                    calendar={quoteCalendar}
                  />
                )
              )}
            </div>
            {quotes ? (
              <div className="grid grid-cols-4 gap-4 text-sm">
                <div>
                  <div className="text-muted-foreground text-xs">LTP</div>
                  <div className="font-mono font-semibold">{quoteFigure(quotes.ltp)}</div>
                </div>
                <div>
                  <div className="text-muted-foreground text-xs">Bid</div>
                  <div className="font-mono text-[color:var(--up)]">
                    {quoteFigure(quotes.bidPrice)}
                  </div>
                </div>
                <div>
                  <div className="text-muted-foreground text-xs">Ask</div>
                  <div className="font-mono text-[color:var(--down)]">
                    {quoteFigure(quotes.askPrice)}
                  </div>
                </div>
                <div>
                  <div className="text-muted-foreground text-xs">Prev Close</div>
                  <div className="font-mono">{quoteFigure(quotes.close)}</div>
                </div>
                <div>
                  <div className="text-muted-foreground text-xs">Open</div>
                  <div className="font-mono">{quoteFigure(quotes.open)}</div>
                </div>
                <div>
                  <div className="text-muted-foreground text-xs">High</div>
                  <div className="font-mono text-[color:var(--up)]">{quoteFigure(quotes.high)}</div>
                </div>
                <div>
                  <div className="text-muted-foreground text-xs">Low</div>
                  <div className="font-mono text-[color:var(--down)]">
                    {quoteFigure(quotes.low)}
                  </div>
                </div>
                <div>
                  <div className="text-muted-foreground text-xs">Volume</div>
                  <div className="font-mono">
                    {quotes.volume === undefined ? '-' : quotes.volume.toLocaleString('en-IN')}
                  </div>
                </div>
              </div>
            ) : (
              <div className="text-sm text-muted-foreground">
                {isLoadingQuotes ? 'Loading quotes...' : 'Quotes not available'}
              </div>
            )}
          </div>
||||||| base
          <div className="rounded-lg border bg-muted/50 p-4">
            <div className="flex items-center justify-between mb-3">
              <span className="text-sm font-medium">Market Data</span>
              {isLoadingQuotes && <Loader2 className="h-4 w-4 animate-spin" />}
            </div>
            {quotes ? (
              <div className="grid grid-cols-4 gap-4 text-sm">
                <div>
                  <div className="text-muted-foreground text-xs">LTP</div>
                  <div className="font-mono font-semibold">{formatCurrency(quotes.ltp)}</div>
                </div>
                <div>
                  <div className="text-muted-foreground text-xs">Bid</div>
                  <div className="font-mono text-green-600">{formatCurrency(quotes.bid)}</div>
                </div>
                <div>
                  <div className="text-muted-foreground text-xs">Ask</div>
                  <div className="font-mono text-red-600">{formatCurrency(quotes.ask)}</div>
                </div>
                <div>
                  <div className="text-muted-foreground text-xs">Prev Close</div>
                  <div className="font-mono">{formatCurrency(quotes.prev_close)}</div>
                </div>
                <div>
                  <div className="text-muted-foreground text-xs">Open</div>
                  <div className="font-mono">{formatCurrency(quotes.open)}</div>
                </div>
                <div>
                  <div className="text-muted-foreground text-xs">High</div>
                  <div className="font-mono text-green-600">{formatCurrency(quotes.high)}</div>
                </div>
                <div>
                  <div className="text-muted-foreground text-xs">Low</div>
                  <div className="font-mono text-red-600">{formatCurrency(quotes.low)}</div>
                </div>
                <div>
                  <div className="text-muted-foreground text-xs">Volume</div>
                  <div className="font-mono">{quotes.volume.toLocaleString('en-IN')}</div>
                </div>
              </div>
            ) : (
              <div className="text-sm text-muted-foreground">
                {isLoadingQuotes ? 'Loading quotes...' : 'Quotes not available'}
              </div>
            )}
          </div>
=======
          <MarketData quotes={quotes} isLoading={isLoadingQuotes} formatCurrency={formatCurrency} />
>>>>>>> theirs

          {/* Editable Fields - Based on Order Type */}
          <div className="grid gap-3">
            {/* Quantity field - shown for all modifiable order types (LIMIT, SL, SL-M) */}
            {modifyForm.pricetype !== 'MARKET' && (
              <div className="grid grid-cols-[112px_minmax(0,1fr)] items-center gap-4 sm:grid-cols-[120px_minmax(0,1fr)]">
                <Label htmlFor="quantity" className="sm:justify-end">
                  Quantity
                </Label>
                <Input
                  id="quantity"
                  type="number"
                  step={isCrypto ? 'any' : '1'}
                  min="0"
                  value={modifyForm.quantity}
                  onChange={(e) => {
                    const raw = e.target.value
                    const parsed = isCrypto ? parseFloat(raw) : parseInt(raw, 10)
                    setModifyForm({ ...modifyForm, quantity: Number.isFinite(parsed) ? parsed : 0 })
                  }}
                  className="text-right font-mono tabular-nums max-md:h-11"
                />
              </div>
            )}
            {/* Price field - shown for LIMIT and SL orders */}
            {(modifyForm.pricetype === 'LIMIT' || modifyForm.pricetype === 'SL') && (
              <div className="grid grid-cols-[112px_minmax(0,1fr)] items-center gap-4 sm:grid-cols-[120px_minmax(0,1fr)]">
                <Label htmlFor="price" className="sm:justify-end">
                  Price
                </Label>
                <Input
                  id="price"
                  type="number"
                  step="0.05"
                  value={modifyForm.price}
                  onChange={(e) =>
                    setModifyForm({ ...modifyForm, price: parseFloat(e.target.value) || 0 })
                  }
                  className="text-right font-mono tabular-nums max-md:h-11"
                />
              </div>
            )}
            {/* Trigger Price field - shown for SL and SL-M orders */}
            {(modifyForm.pricetype === 'SL' || modifyForm.pricetype === 'SL-M') && (
              <div className="grid grid-cols-[112px_minmax(0,1fr)] items-center gap-4 sm:grid-cols-[120px_minmax(0,1fr)]">
                <Label htmlFor="trigger_price" className="sm:justify-end">
                  Trigger Price
                </Label>
                <Input
                  id="trigger_price"
                  type="number"
                  step="0.05"
                  value={modifyForm.trigger_price}
                  onChange={(e) =>
                    setModifyForm({ ...modifyForm, trigger_price: parseFloat(e.target.value) || 0 })
                  }
                  className="text-right font-mono tabular-nums max-md:h-11"
                />
              </div>
            )}
            {/* Info for MARKET orders */}
            {modifyForm.pricetype === 'MARKET' && (
              <div className="text-text-2 py-2 text-center text-sm">
                Market orders cannot be modified. Cancel and place a new order.
              </div>
            )}
          </div>
          {/* SUDARSHAN v0.25.0: a change of this order held: said here, and the button waits. */}
          {wideChangeHeld && (
            <output className="block text-sm font-semibold text-[color:var(--warning-text)]">
              {wideChangeHeld}
            </output>
          )}
          <DialogFooter>
            <Button
              variant="outline"
              className="max-md:h-11"
              onClick={() => setModifyDialogOpen(false)}
            >
              Cancel
            </Button>
<<<<<<< ours
            <Button onClick={handleWideModify} disabled={wideChangeHeld !== null}>
              Modify Order
            </Button>
||||||| base
            <Button onClick={handleModifyOrder}>Modify Order</Button>
=======
            <Button className="max-md:h-11" onClick={handleModifyOrder}>
              Modify Order
            </Button>
>>>>>>> theirs
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
