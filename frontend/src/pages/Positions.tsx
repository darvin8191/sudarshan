import { ChartCandlestick, Download, RefreshCw, X } from 'lucide-react'
import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { tradingApi } from '@/api/trading'
import { BookBand, StaleNotice, StatCell, StatStrip } from '@/components/books-a/BookParts'
import { GroupHeaderRow, SortableHeader } from '@/components/books-a/BookTableParts'
import {
  BAND_BUTTON,
  BOOK_TABLE,
  MISSING,
  PIN_BODY,
  PIN_END,
  PIN_FOOT,
  PIN_HEAD,
  PIN_START,
} from '@/components/books-a/bookStyles'
import {
  type FilterState,
  type GroupingType,
  PositionSettingsDialog,
} from '@/components/books-a/PositionSettingsDialog'
import { ActiveFiltersBar } from '@/components/books-a/PositionsBandParts'
import { BookError } from '@/components/books-b/BookParts'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import { EmptyState } from '@/components/ui/empty-state'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useLivePrice } from '@/hooks/useLivePrice'
import { useSupportedExchanges } from '@/hooks/useSupportedExchanges'
import { cn, makeFormatCurrency, sanitizeCSV } from '@/lib/utils'
import { useAuthStore } from '@/stores/authStore'
import { onModeChange } from '@/stores/themeStore'
// SUDARSHAN M6.9: on a phone the positions are cards (src/sudarshan/books/cards).
// SUDARSHAN M5.20 (N10.3): a closing order left with no position behind it, above the table.
import { PositionsCoverCard } from '@/sudarshan/books/cards/CoverCard'
// SUDARSHAN N14.4: the order book beside the table, read once for the card and the questions.
import { usePositionCover } from '@/sudarshan/books/cards/PositionActions'
import { PositionCards, usePositionExits } from '@/sudarshan/books/cards/PositionCards'
// SUDARSHAN: the book re-read, status line and tick prices (src/sudarshan/books).
import { soldFromHoldings } from '@/sudarshan/books/cover'
import { useBookFeed } from '@/sudarshan/books/feed'
import { PnlFigure, TickPrice } from '@/sudarshan/books/LiveFigures'
// SUDARSHAN M4.7: the close-position call, shared with the phone chart's line sheet.
import { closePositionSend } from '@/sudarshan/books/orderSends'
// SUDARSHAN M6.9: what became of an exit: sent, refused, or not confirmed (it may have gone).
import {
  answerBody,
  answeredHeld,
  EXIT_ALL_TOAST,
  exitAllEach,
  heldText,
  refusalReason,
  stillPlacing,
  thrownOutcome,
} from '@/sudarshan/books/sendOutcome'
import type { SendOutcome, SentAnswer } from '@/sudarshan/books/sent'
import { useBookSync, useLatestRead } from '@/sudarshan/books/useBookSync'
// SUDARSHAN M4.15: on a phone, a symbol opens the phone chart (src/sudarshan/chart).
import { BookSymbolLink } from '@/sudarshan/chart/BookSymbolLink'
import { usePhoneLayout } from '@/sudarshan/chart/usePhoneLayout'
import { directionOf } from '@/sudarshan/dashboard/format'
import { useMarketOpen } from '@/sudarshan/dashboard/hooks'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import { TREND_TEXT } from '@/sudarshan/dashboard/Trend'
import type { Position } from '@/types/trading'
import { showToast } from '@/utils/toast'

const STORAGE_KEY = 'openalgo_positions_prefs'

type SortColumn = 0 | 3 | 4 | 6 | 7 | null
type SortDirection = 'asc' | 'desc'

interface Preferences {
  grouping: GroupingType
  filters: FilterState
}

function parseSymbol(symbol: string, exchange: string) {
  if (exchange === 'NSE' || exchange === 'BSE') {
    return { underlying: symbol, expiry: null, strike: null, optionType: null }
  }

  const futMatch = symbol.match(/^(.+?)(\d{1,2}[A-Z]{3}\d{2})FUT$/i)
  if (futMatch) {
    return { underlying: futMatch[1], expiry: futMatch[2], strike: null, optionType: 'FUT' }
  }

  const optMatch = symbol.match(/^(.+?)(\d{1,2}[A-Z]{3}\d{2})(\d+\.?\d*)(CE|PE)$/i)
  if (optMatch) {
    return {
      underlying: optMatch[1],
      expiry: optMatch[2],
      strike: optMatch[3],
      optionType: optMatch[4],
    }
  }

  return { underlying: symbol, expiry: null, strike: null, optionType: null }
}

/**
 * A row key per position: exchange, symbol and product, which a position book
 * holds one line for. A count is added only to a repeated line, so a sort or a
 * filter never hands one position's row to another the way an index would.
 */
function positionKeys(positions: Position[]): string[] {
  const seen = new Map<string, number>()
  return positions.map((position) => {
    const line = `${position.exchange}:${position.symbol}:${position.product}`
    const repeat = seen.get(line) ?? 0
    seen.set(line, repeat + 1)
    return repeat === 0 ? line : `${line}#${repeat}`
  })
}

/** A row's return in percent; null where it cannot be known. */
function calculatePnlPercent(position: Position): number | null {
  const avgPrice = Number(position.average_price) || 0
  const qty = Number(position.quantity) || 0
  const pnl = Number(position.pnl) || 0

  // Use API-provided pnlpercent if available. SUDARSHAN: a closed row's zero is not a return.
  if (position.pnlpercent !== undefined && position.pnlpercent !== null) {
    const sent = Number(position.pnlpercent) || 0
    return qty === 0 && sent === 0 ? null : sent
  }

  if (avgPrice === 0) return qty === 0 ? null : 0

  // For open positions with quantity, calculate based on investment
  if (qty !== 0) {
    const investment = Math.abs(avgPrice * qty)
    return investment > 0 ? (pnl / investment) * 100 : 0
  }

  // SUDARSHAN: a closed position's (qty=0) return needs the quantity it was, which no book keeps.
  // Upstream wrote 0% as a broker does, so a row that lost money read +0.00%.
  // The P&L amount is still shown correctly from the API
  return null
}

// Refresh and Export on a phone show only their glyph and keep their names for screen readers.
const BAND_ICON_BUTTON =
  'h-11 w-11 border-transparent px-0 max-md:[&_svg]:size-5 md:h-9 md:w-auto md:border-edge md:px-[15px] xl:h-8 xl:px-[11px]'

export default function Positions() {
  const { apiKey, user } = useAuthStore()
  const { isCrypto } = useSupportedExchanges()
  const formatCurrency = useMemo(() => makeFormatCurrency(user?.broker), [user?.broker])
  const [positions, setPositions] = useState<Position[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [showStaleWarning, setShowStaleWarning] = useState(false)

  // Filter and grouping state
  const [grouping, setGrouping] = useState<GroupingType>('none')
  const [filters, setFilters] = useState<FilterState>({
    product: [],
    direction: [],
    exchange: [],
  })
  const [collapsedGroups, setCollapsedGroups] = useState<Set<string>>(new Set())
  const [sortColumn, setSortColumn] = useState<SortColumn>(null)
  const [sortDirection, setSortDirection] = useState<SortDirection>('asc')
  const [settingsOpen, setSettingsOpen] = useState(false)
  // SUDARSHAN: when the shown book was asked for, so only newer ticks move its P&L.
  const [bookAt, setBookAt] = useState<number | null>(null)
  const beginRead = useLatestRead()
  // SUDARSHAN M6.9: a phone's cards subscribe themselves, drawn once a frame,
  // so this page's own subscription is off there and a tick never redraws it.
  const phone = usePhoneLayout()

  // Centralized real-time price hook with WebSocket + MultiQuotes fallback
  // Automatically pauses when tab is hidden
  const {
    data: enhancedPositions,
    feed,
    calendar,
  } = useLivePrice(positions, {
    enabled: positions.length > 0 && !phone,
    useMultiQuotesFallback: true,
    pauseWhenHidden: true,
    snapshotAt: bookAt,
  })
  // SUDARSHAN: the status line above the table and the rows to grey.
  const { isOpen: marketOpen, anyOpen: anyMarketOpen } = useMarketOpen(calendar)
  const { line, now, stale: rowStale } = useBookFeed(enhancedPositions, feed, marketOpen)
  const tableStale = (line.kind === 'delayed' || line.kind === 'connecting') && line.stale

  // Load preferences from localStorage
  useEffect(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY)
      if (saved) {
        const prefs: Preferences = JSON.parse(saved)
        if (prefs.grouping) setGrouping(prefs.grouping)
        if (prefs.filters)
          setFilters({
            product: prefs.filters.product || [],
            direction: prefs.filters.direction || [],
            exchange: prefs.filters.exchange || [],
          })
      }
    } catch (_e) {}
  }, [])

  // Save preferences to localStorage
  const savePreferences = useCallback(() => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ grouping, filters }))
  }, [grouping, filters])

  useEffect(() => {
    savePreferences()
  }, [savePreferences])

  const fetchPositions = useCallback(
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
        const response = await tradingApi.getPositions(apiKey)
        if (!isLatest()) return
        if (response.status === 'success' && response.data) {
          setPositions(response.data)
          setBookAt(askedAt)
          setError(null)
        } else {
          setError(response.message || 'Failed to fetch positions')
        }
      } catch {
        if (isLatest()) setError('Failed to fetch positions')
      } finally {
        if (isLatest()) {
          setIsLoading(false)
          setIsRefreshing(false)
        }
      }
    },
    [apiKey, beginRead]
  )

  // Initial fetch and visibility-aware polling
  // Pauses polling when tab is hidden to save resources
  // SUDARSHAN: the first read only; coming back to the page is useBookSync's.
  useEffect(() => {
    fetchPositions()
  }, [fetchPositions])

  // SUDARSHAN: re-read after every order event including the broker's fills,
  // rejections and square-offs (order_update), when Upstox says the positions
  // changed (D27), on a Socket.IO reconnect, on
  // coming back after 15 s, and every 45 s while a market is open. The
  // "being refreshed" note shows while a read on coming back runs, and only then.
  const onReturnRead = useCallback((read: Promise<void>) => {
    setShowStaleWarning(true)
    void read.finally(() => setShowStaleWarning(false))
  }, [])
  useBookSync(fetchPositions, {
    marketOpen: anyMarketOpen,
    books: ['positions'],
    onReturnRead,
  })

  // Auto-dismiss stale data warning after 5 seconds
  useEffect(() => {
    if (!showStaleWarning) return
    const timeout = setTimeout(() => setShowStaleWarning(false), 5000)
    return () => clearTimeout(timeout)
  }, [showStaleWarning])

  // Listen for mode changes (live/analyze) and refresh data
  useEffect(() => {
    const unsubscribe = onModeChange(() => {
      fetchPositions()
    })
    return () => unsubscribe()
  }, [fetchPositions])

  // Get group key for a position
  const getGroupKey = useCallback(
    (pos: Position): string => {
      const exchange = pos.exchange
      const product = pos.product

      if (exchange === 'NSE' || exchange === 'BSE') {
        if (product === 'CNC') return 'Equity (Delivery)'
        if (product === 'MIS') return 'Equity (Intraday)'
      }

      const parsed = parseSymbol(pos.symbol, exchange)

      if (grouping === 'underlying') {
        return parsed.underlying
      } else if (grouping === 'underlying_expiry') {
        return parsed.expiry ? `${parsed.underlying} - ${parsed.expiry}` : parsed.underlying
      }

      return parsed.underlying
    },
    [grouping]
  )

  // Filter positions (use enhancedPositions for real-time LTP/PnL)
  const filteredPositions = useMemo(() => {
    return enhancedPositions.filter((pos) => {
      if (filters.product.length > 0 && !filters.product.includes(pos.product)) return false

      const qty = pos.quantity || 0
      if (filters.direction.length > 0) {
        const isLong = qty > 0
        const isShort = qty < 0 && !soldFromHoldings(pos) // SUDARSHAN E61
        if (filters.direction.includes('LONG') && !filters.direction.includes('SHORT') && !isLong)
          return false
        if (filters.direction.includes('SHORT') && !filters.direction.includes('LONG') && !isShort)
          return false
      }

      if (filters.exchange.length > 0 && !filters.exchange.includes(pos.exchange)) return false

      return true
    })
  }, [enhancedPositions, filters])

  // Sort positions
  const sortedPositions = useMemo(() => {
    if (sortColumn === null) return filteredPositions

    return [...filteredPositions].sort((a, b) => {
      let aVal: string | number
      let bVal: string | number

      switch (sortColumn) {
        case 0:
          aVal = a.symbol
          bVal = b.symbol
          break
        case 3:
          aVal = a.quantity || 0
          bVal = b.quantity || 0
          break
        case 4:
          aVal = a.average_price || 0
          bVal = b.average_price || 0
          break
        case 6:
          aVal = a.pnl || 0
          bVal = b.pnl || 0
          break
        case 7:
          aVal = calculatePnlPercent(a) ?? 0
          bVal = calculatePnlPercent(b) ?? 0
          break
        default:
          return 0
      }

      if (typeof aVal === 'string') {
        return sortDirection === 'asc'
          ? aVal.localeCompare(bVal as string)
          : (bVal as string).localeCompare(aVal)
      }
      return sortDirection === 'asc'
        ? (aVal as number) - (bVal as number)
        : (bVal as number) - (aVal as number)
    })
  }, [filteredPositions, sortColumn, sortDirection])

  // Group positions
  const groupedPositions = useMemo(() => {
    if (grouping === 'none') {
      return { _all: sortedPositions }
    }

    // SUDARSHAN: the priced rows' own type, so their tick fields reach the table.
    const groups: Record<string, typeof sortedPositions> = {}
    sortedPositions.forEach((pos) => {
      const groupKey = getGroupKey(pos)
      if (!groups[groupKey]) groups[groupKey] = []
      groups[groupKey].push(pos)
    })

    return groups
  }, [sortedPositions, grouping, getGroupKey])

  // Calculate stats
  const stats = useMemo(() => {
    const long = filteredPositions.filter((p) => (p.quantity || 0) > 0).length
    // SUDARSHAN E58: shares sold out of the holdings are no short position.
    const short = filteredPositions.filter(
      (p) => (p.quantity || 0) < 0 && !soldFromHoldings(p)
    ).length
    // Only count positions with non-zero quantity as "open"
    const total = long + short
    const totalPnl = filteredPositions.reduce((sum, p) => sum + (p.pnl || 0), 0)
    return { total, long, short, totalPnl }
  }, [filteredPositions])

  const handleSort = (column: SortColumn) => {
    if (sortColumn === column) {
      setSortDirection(sortDirection === 'asc' ? 'desc' : 'asc')
    } else {
      setSortColumn(column)
      setSortDirection('asc')
    }
  }

  const toggleFilter = (type: keyof FilterState, value: string) => {
    setFilters((prev) => {
      const arr = prev[type]
      const index = arr.indexOf(value)
      if (index > -1) {
        return { ...prev, [type]: arr.filter((v) => v !== value) }
      }
      return { ...prev, [type]: [...arr, value] }
    })
  }

  const clearFilters = () => {
    setFilters({ product: [], direction: [], exchange: [] })
    setGrouping('none')
    setCollapsedGroups(new Set())
  }

  const changeGrouping = (value: GroupingType) => {
    setGrouping(value)
    setCollapsedGroups(new Set())
  }

  const toggleGroup = (groupKey: string) => {
    setCollapsedGroups((prev) => {
      const next = new Set(prev)
      if (next.has(groupKey)) {
        next.delete(groupKey)
      } else {
        next.add(groupKey)
      }
      return next
    })
  }

  const hasActiveFilters =
    filters.product.length > 0 ||
    filters.direction.length > 0 ||
    filters.exchange.length > 0 ||
    grouping !== 'none'

  // SUDARSHAN M6.9: each returns what became of the exit, so the phone holds its
  // Exit (src/sudarshan/books/sent.ts). An answer that may have reached the broker is
  // "not confirmed", never "failed": a second exit would reverse the position.
  // SUDARSHAN M4.7: the call itself lives in books/orderSends.ts, moved there unchanged, so
  // the phone chart's line sheet makes the same one.
  const handleClosePosition = (position: Position): Promise<SendOutcome | SentAnswer> =>
    closePositionSend(position, () => void fetchPositions(true))

  // Its result shares one toast with the close_position_event the server sends for it.
  // SUDARSHAN M6.9: and each position settles by what became of it (the answer's
  // `positions`): one Exit all sent nothing for lets go and says why on its card.
  const handleCloseAllPositions = async (): Promise<SendOutcome | SentAnswer> => {
    const once = { id: EXIT_ALL_TOAST }
    const withEach = (outcome: SendOutcome, body: unknown): SendOutcome | SentAnswer => {
      const each = exitAllEach(body)
      return each ? { outcome, each } : outcome
    }
    try {
      const response = await tradingApi.closeAllPositions()
      if (response.status === 'success') {
        // Toast handled by close_position_event socket
        fetchPositions(true)
        return withEach('sent', response)
      }
      const held = answeredHeld(response)
      if (held) {
        showToast.warning(heldText('exitAll', held, response), 'positions', once)
        fetchPositions(true)
        return withEach(held, response)
      }
      showToast.error(response.message || 'Failed to close all positions', 'positions', once)
      return withEach('refused', response)
    } catch (err) {
      const outcome = thrownOutcome(err)
      if (outcome !== 'refused') {
        showToast.warning(heldText('exitAll', outcome, answerBody(err)), 'positions', once)
        fetchPositions(true)
        return withEach(outcome, answerBody(err))
      }
      showToast.error(refusalReason(err) ?? 'Failed to close all positions', 'positions', once)
      // Each position said for itself (nothing went, each with its reason); else one still
      // being placed (the app's 409 with no positions) holds every row.
      if (exitAllEach(answerBody(err))) return withEach('refused', answerBody(err))
      if (stillPlacing(err)) return 'placing'
    }
    return 'refused'
  }

  // SUDARSHAN M6.9: the exit hold's side of this page: each book read is told to it, and
  // the table's Close and Close All hold as the phone's Exit does (a phone turned on its
  // side shows this table).
  // SUDARSHAN N14.4: and its questions say what stays, from the order book read beside it (none
  // on a phone, whose cards read their own).
  const tableCover = usePositionCover({ positions, bookAt, apiKey: phone ? null : apiKey })
  const tableExits = usePositionExits({
    onClose: handleClosePosition,
    onCloseAll: handleCloseAllPositions,
    positions,
    bookAt,
    loading: isLoading,
    apiKey,
    cover: tableCover,
  })

  const exportToCSV = () => {
    if (filteredPositions.length === 0) {
      showToast.error('No data to export', 'system')
      return
    }

    try {
      const headers = [
        'Symbol',
        'Exchange',
        ...(isCrypto ? [] : ['Product']),
        'Quantity',
        'Avg Price',
        'LTP',
        'P&L',
        'P&L %',
      ]
      const rows = filteredPositions.map((p) => [
        sanitizeCSV(p.symbol),
        sanitizeCSV(p.exchange),
        ...(isCrypto ? [] : [sanitizeCSV(p.product)]),
        sanitizeCSV(p.quantity),
        sanitizeCSV(p.average_price),
        sanitizeCSV(p.ltp),
        sanitizeCSV(p.pnl),
        sanitizeCSV(calculatePnlPercent(p)),
      ])

      const csv = [headers, ...rows].map((row) => row.join(',')).join('\n')
      const blob = new Blob([csv], { type: 'text/csv' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      const filename = `positions_${new Date().toISOString().split('T')[0]}.csv`
      a.download = filename
      a.click()
      // Revoke the object URL to free memory
      URL.revokeObjectURL(url)
      showToast.success(`Downloaded ${filename}`, 'clipboard')
    } catch {
      showToast.error('Failed to export CSV', 'system')
    }
  }

  // Calculate group stats
  const calculateGroupStats = (positions: Position[]) => {
    let totalPnl = 0
    let totalInvestment = 0

    positions.forEach((pos) => {
      totalPnl += pos.pnl || 0
      const avgPrice = pos.average_price || 0
      const qty = Math.abs(pos.quantity || 0)
      totalInvestment += avgPrice * qty
    })

    const pnlPercent = totalInvestment > 0 ? (totalPnl / totalInvestment) * 100 : null
    return { totalPnl, pnlPercent, count: positions.length }
  }

  // Sort group keys
  const sortedGroupKeys = Object.keys(groupedPositions).sort((a, b) => {
    if (a.startsWith('Equity') && !b.startsWith('Equity')) return -1
    if (!a.startsWith('Equity') && b.startsWith('Equity')) return 1
    return a.localeCompare(b)
  })

  // SUDARSHAN M6.9: on a phone, a card per position instead of the wide table.
  // Every position is shown (the filters here are the wide table's), and Exit
  // and Exit all are this page's own calls.
  if (phone) {
    return (
      <PositionCards
        positions={positions}
        bookAt={bookAt}
        loading={isLoading}
        error={error}
        refreshing={isRefreshing || showStaleWarning}
        apiKey={apiKey}
        marketOpen={marketOpen}
        onRefresh={fetchPositions}
        onExit={handleClosePosition}
        onExitAll={handleCloseAllPositions}
      />
    )
  }

  // The total and the counts read -- until the first answer, and after a
  // failed read that left no positions. A failed refresh keeps
  // the positions already loaded, and their live figures stay on screen.
  const statsMissing = isLoading || (error !== null && positions.length === 0)
  const columnCount = isCrypto ? 8 : 9
  // The cells before P&L, so group and footer totals sit under P&L and P&L %.
  const leadSpan = isCrypto ? 5 : 6
  // SUDARSHAN: a figure whose ticks are stale is greyed; its sign and arrow stay (B8, M6.6).
  const tone = (value: number | null, stale = false) =>
    stale || value === null ? 'text-muted-foreground' : TREND_TEXT[directionOf(value)]
  const totalPnl = <PnlFigure value={stats.totalPnl} format={formatCurrency} stale={tableStale} />
  const percent = (value: number | null) =>
    value === null ? MISSING : `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`

  const emptyState =
    positions.length === 0 ? (
      // SUDARSHAN v0.25.0: an empty book says so, as the phone's cards do; the filter words
      // below only when a filter hid a position (owner, 14 Dec: they showed with none set).
      // Phone review L6: words true with the market shut and for a position carried over.
      <EmptyState
        icon={ChartCandlestick}
        title="No open positions"
        description="Your open positions show here."
      />
    ) : (
      <EmptyState
        icon={ChartCandlestick}
        title="No positions match your filters"
        description="Try adjusting or clearing your filters to see results."
        action={
          hasActiveFilters ? (
            <Button variant="ghost" size="sm" className="max-md:h-11" onClick={clearFilters}>
              Clear Filters
            </Button>
          ) : undefined
        }
      />
    )

  const renderTable = () => {
    if (!isLoading && error) return <BookError message={error} />
    return (
      <>
        <Table className={BOOK_TABLE}>
          <TableHeader>
            <TableRow>
              <SortableHeader
                column={0}
                label="Symbol"
                className={cn('w-32 xl:w-36', PIN_START, PIN_HEAD)}
                onSort={handleSort}
              />
              <TableHead className="w-20 xl:w-24">Exchange</TableHead>
              {!isCrypto && <TableHead className="w-16 xl:w-18">Product</TableHead>}
              <SortableHeader
                column={3}
                label="Qty"
                className="w-20 text-right xl:w-24"
                onSort={handleSort}
              />
              <SortableHeader
                column={4}
                label="Avg Price"
                className="w-28 text-right xl:w-34"
                onSort={handleSort}
              />
              <TableHead className="w-28 text-right xl:w-34">LTP</TableHead>
              <SortableHeader
                column={6}
                label="P&L"
                className="w-30 text-right xl:w-34"
                onSort={handleSort}
              />
              <SortableHeader
                column={7}
                label="P&L %"
                className="w-20 text-right xl:w-24"
                onSort={handleSort}
              />
              <TableHead className={cn('w-14 text-right', PIN_END, PIN_HEAD)}>Action</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading
              ? [0, 1, 2].map((row) => (
                  <TableRow key={row} aria-hidden="true" className="hover:bg-transparent">
                    {Array.from({ length: columnCount }, (_, cell) => (
                      // react-doctor-disable-next-line react-doctor/no-array-index-as-key -- placeholder cells hold nothing and never reorder
                      <TableCell key={cell}>
                        <Skeleton className={cn('h-3', cell === 0 ? 'w-36' : 'ml-auto w-14')} />
                      </TableCell>
                    ))}
                  </TableRow>
                ))
              : sortedGroupKeys.map((groupKey) => {
                  const groupPositions = groupedPositions[groupKey]
                  const isCollapsed = collapsedGroups.has(groupKey)
                  const groupStats = calculateGroupStats(groupPositions)

                  return (
                    <React.Fragment key={groupKey}>
                      {/* Group Header Row */}
                      {grouping !== 'none' && (
                        <GroupHeaderRow
                          name={groupKey}
                          count={groupStats.count}
                          collapsed={isCollapsed}
                          onToggle={() => toggleGroup(groupKey)}
                          leadSpan={leadSpan}
                          amount={<PnlFigure value={groupStats.totalPnl} format={formatCurrency} />}
                          percent={
                            <span className={tone(groupStats.pnlPercent)}>
                              {percent(groupStats.pnlPercent)}
                            </span>
                          }
                        />
                      )}

                      {/* Position Rows */}
                      {!isCollapsed &&
                        positionKeys(groupPositions).map((rowKey, index) => {
                          const position = groupPositions[index]
                          // A broker keeps reporting a position it has
                          // squared off, with quantity 0 and its realised
                          // P&L. Those rows stay - the figure is the point -
                          // but there is nothing left to close on them.
                          //
                          // Coerced, not compared directly: the quantity is
                          // typed as a number but does not always arrive as
                          // one. Zerodha's position mapping defaults it to
                          // the string "0", and a strict `!== 0` reads that
                          // as an open position, which is the exact row this
                          // guard exists to catch. calculatePnlPercent above
                          // coerces for the same reason.
                          const quantity = Number(position.quantity) || 0
                          const isOpen = quantity !== 0
                          const pnlPercent = calculatePnlPercent(position)
                          // SUDARSHAN: a price that should be ticking and is not.
                          const stale = rowStale(position)

                          return (
                            <TableRow key={rowKey} data-stale={stale || undefined}>
                              <TableCell className={cn(PIN_START, PIN_BODY)}>
                                <BookSymbolLink
                                  symbol={position.symbol}
                                  exchange={position.exchange}
                                  className="font-mono font-medium"
                                />
                              </TableCell>
                              <TableCell>
                                <Badge variant="secondary" className="font-mono">
                                  {position.exchange}
                                </Badge>
                              </TableCell>
                              {!isCrypto && (
                                <TableCell>
                                  <Badge variant="secondary" className="font-mono">
                                    {position.product}
                                  </Badge>
                                </TableCell>
                              )}
                              <TableCell
                                className={cn(
                                  'text-right font-mono',
                                  // A squared-off position is neither long nor
                                  // short. Colouring its 0 red read as a short.
                                  // Long and short are sides, so buy and sell.
                                  !isOpen
                                    ? 'text-muted-foreground'
                                    : quantity > 0
                                      ? 'text-buy'
                                      : 'text-sell'
                                )}
                              >
                                {position.quantity}
                              </TableCell>
                              <TableCell className="text-right font-mono">
                                {formatCurrency(position.average_price)}
                              </TableCell>
                              <TableCell className="text-right font-mono">
                                {/* SUDARSHAN: the last tick's direction, greyed when stale. */}
                                {position.ltp !== undefined ? (
                                  <TickPrice
                                    value={position.ltp}
                                    direction={position._tick}
                                    stale={stale}
                                    format={formatCurrency}
                                  />
                                ) : (
                                  <span className="text-text-3">{MISSING}</span>
                                )}
                              </TableCell>
                              <TableCell className="text-right font-mono">
                                <PnlFigure
                                  value={position.pnl}
                                  format={formatCurrency}
                                  stale={stale}
                                />
                              </TableCell>
                              <TableCell
                                className={cn('text-right font-mono', tone(pnlPercent, stale))}
                              >
                                {percent(pnlPercent)}
                              </TableCell>
                              <TableCell className={cn('text-right', PIN_END, PIN_BODY)}>
                                {/* SUDARSHAN E58: shares sold out of the holdings are no position. */}
                                {isOpen && !soldFromHoldings(position) && (
                                  <Button
                                    variant="danger-outline"
                                    size="icon"
                                    // A 36 target on tablet, where a finger
                                    // presses it; on desktop, where a pointer
                                    // does, the glyph alone in a 24 box.
                                    className="size-9 xl:size-6 xl:border-transparent"
                                    onClick={() => tableExits.close(position)}
                                    aria-label={`Close ${position.symbol} position`}
                                  >
                                    <X />
                                  </Button>
                                )}
                              </TableCell>
                            </TableRow>
                          )
                        })}
                    </React.Fragment>
                  )
                })}
          </TableBody>
          {!isLoading && filteredPositions.length > 0 && (
            <TableFooter>
              <TableRow className="hover:bg-transparent">
                <TableCell colSpan={leadSpan} className="text-text-2 text-right font-normal">
                  Total P&L:
                </TableCell>
                <TableCell className="text-right font-mono">{totalPnl}</TableCell>
                <TableCell />
                {/* Pinned with the Action column, so the total passes beneath it. */}
                <TableCell className={cn(PIN_END, PIN_FOOT)} />
              </TableRow>
            </TableFooter>
          )}
        </Table>
        {!isLoading && filteredPositions.length === 0 && emptyState}
      </>
    )
  }

  return (
    <div data-page-flush className="flex min-w-0 flex-col">
      {/* SUDARSHAN M5.20 (N10.3) */}
      <PositionsCoverCard cover={tableCover} />
      <BookBand
        title="Positions"
        description="Monitor and manage your active trading positions"
        // SUDARSHAN: "Real-time" only while ticks arrive, never "Live" for the feed.
        tag={positions.length > 0 ? <LiveLine line={line} now={now} /> : undefined}
        actions={
          <>
            <PositionSettingsDialog
              open={settingsOpen}
              onOpenChange={setSettingsOpen}
              hasActiveFilters={hasActiveFilters}
              isCrypto={isCrypto}
              grouping={grouping}
              onGroupingChange={changeGrouping}
              filters={filters}
              onToggleFilter={toggleFilter}
              onClearAll={clearFilters}
            />

            <Button
              variant="outline"
              className={BAND_ICON_BUTTON}
              onClick={() => fetchPositions(true)}
              disabled={isRefreshing}
            >
              <RefreshCw className={cn(isRefreshing && 'animate-spin')} />
              <span className="max-md:sr-only">Refresh</span>
            </Button>

            <Button variant="outline" className={BAND_ICON_BUTTON} onClick={exportToCSV}>
              <Download />
              <span className="max-md:sr-only">Export</span>
            </Button>

            {/* SUDARSHAN v0.25.0 (held review F5): the question reads the order book as it opens. */}
            <AlertDialog onOpenChange={tableExits.allAsked}>
              <AlertDialogTrigger asChild>
                <Button
                  variant="danger-outline"
                  className={cn(BAND_BUTTON, 'max-md:ml-2 max-md:px-4')}
                  disabled={stats.total === 0}
                >
                  <X />
                  Close All
                </Button>
              </AlertDialogTrigger>
              <AlertDialogContent>
                <AlertDialogHeader>
                  <AlertDialogTitle>Close All Positions?</AlertDialogTitle>
                  <AlertDialogDescription>
                    {/* SUDARSHAN M6.9, N14.4: an earlier exit whose time ran out, what this closes
                        by position, what it leaves open and what it does not cancel. */}
                    {tableExits.allQuestion}
                  </AlertDialogDescription>
                </AlertDialogHeader>
                {/* SUDARSHAN v0.25.0: with nothing it can close (every position has an order working
                    to close it), Close All is not offered and the other answer only closes this. */}
                <CloseAllAnswers
                  nothing={tableExits.allClosesNothing}
                  onCloseAll={tableExits.closeAll}
                />
              </AlertDialogContent>
            </AlertDialog>
          </>
        }
      />

      {/* Stale Data Warning */}
      {showStaleWarning && <StaleNotice />}

      {/* Active Filters Bar */}
      {hasActiveFilters && (
        <ActiveFiltersBar
          grouping={grouping}
          filters={filters}
          isCrypto={isCrypto}
          onClearAll={clearFilters}
        />
      )}

      {/* Summary: Total P&L leads, the counts follow in ink. */}
      <StatStrip className="grid-cols-3 md:grid-cols-[minmax(0,280px)_repeat(3,minmax(0,1fr))] xl:grid-cols-[360px_repeat(3,minmax(0,1fr))]">
        <StatCell
          label="Total P&L"
          value={statsMissing ? MISSING : totalPnl}
          size="hero"
          className="col-span-3 md:col-span-1"
        />
        <StatCell label="Open Positions" value={statsMissing ? MISSING : stats.total} />
        <StatCell label="Long" value={statsMissing ? MISSING : stats.long} />
        <StatCell label="Short" value={statsMissing ? MISSING : stats.short} />
      </StatStrip>

      {/* Positions Table */}
      <div aria-busy={isLoading || undefined} className="bg-surface">
        {renderTable()}
      </div>
      {/* SUDARSHAN M6.9: Close offered again after an earlier exit's time ran out asks first. */}
      {tableExits.dialog}
    </div>
  )
}

/** The Close All question's two answers, worked out only while the question is open. */
function CloseAllAnswers({
  nothing,
  onCloseAll,
}: {
  nothing: () => boolean
  onCloseAll: () => void
}) {
  const closesNothing = nothing()
  return (
    <AlertDialogFooter>
      <AlertDialogCancel>{closesNothing ? 'Close' : 'Cancel'}</AlertDialogCancel>
      <AlertDialogAction
        className={buttonVariants({ variant: 'destructive' })}
        onClick={onCloseAll}
        disabled={closesNothing}
      >
        Close All
      </AlertDialogAction>
    </AlertDialogFooter>
  )
}
