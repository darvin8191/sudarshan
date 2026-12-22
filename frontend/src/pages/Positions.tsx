<<<<<<< ours
import {
  AlertTriangle,
  ArrowUpDown,
  ChartCandlestick,
  ChevronDown,
  ChevronRight,
  Download,
  Loader2,
  RefreshCw,
  Settings2,
  TrendingDown,
  TrendingUp,
  X,
} from 'lucide-react'
import React, { useCallback, useEffect, useMemo, useState } from 'react'
||||||| base
import {
  AlertTriangle,
  ArrowUpDown,
  ChartCandlestick,
  ChevronDown,
  ChevronRight,
  Download,
  Loader2,
  Pause,
  Radio,
  RefreshCw,
  Settings2,
  TrendingDown,
  TrendingUp,
  X,
} from 'lucide-react'
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
=======
import { ChartCandlestick, Download, RefreshCw, X } from 'lucide-react'
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
>>>>>>> theirs
import { tradingApi } from '@/api/trading'
<<<<<<< ours
import { Alert, AlertDescription } from '@/components/ui/alert'
||||||| base
import { ChartSymbolLink } from '@/components/trading/ChartSymbolLink'
import { Alert, AlertDescription } from '@/components/ui/alert'
=======
import { BookBand, FeedTag, StaleNotice, StatCell, StatStrip } from '@/components/books-a/BookParts'
import {
  BookPhoneFooter,
  BookPhoneGroup,
  BookPhoneRow,
  BookPhoneSkeleton,
  BookPhoneSortHeader,
  RowFigure,
} from '@/components/books-a/BookPhoneRows'
import { GroupHeaderRow, SortableHeader } from '@/components/books-a/BookTableParts'
>>>>>>> theirs
import {
  BAND_BUTTON,
  BOOK_TABLE,
  MISSING,
  PIN_BODY,
  PIN_END,
  PIN_FOOT,
  PIN_HEAD,
  PIN_START,
  signTone,
} from '@/components/books-a/bookStyles'
import {
  type FilterState,
  type GroupingType,
  PositionSettingsDialog,
} from '@/components/books-a/PositionSettingsDialog'
import { ActiveFiltersBar, CloseAllPositionsButton } from '@/components/books-a/PositionsBandParts'
import { BookError } from '@/components/books-b/BookParts'
import { ChartSymbolLink } from '@/components/trading/ChartSymbolLink'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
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
<<<<<<< ours
||||||| base
import { useOrderEventRefresh } from '@/hooks/useOrderEventRefresh'
import { usePageVisibility } from '@/hooks/usePageVisibility'
=======
import { useMediaQuery } from '@/hooks/useMediaQuery'
import { useOrderEventRefresh } from '@/hooks/useOrderEventRefresh'
import { usePageVisibility } from '@/hooks/usePageVisibility'
>>>>>>> theirs
import { useSupportedExchanges } from '@/hooks/useSupportedExchanges'
import { PHONE_QUERY } from '@/lib/breakpoints'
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
import { useBookFeed } from '@/sudarshan/books/feed'
import { TickPrice } from '@/sudarshan/books/LiveFigures'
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
import {
  BUY_INK,
  DANGER_OUTLINE,
  FILTER_DOT,
  pnlTone,
  QUIET_CHIP,
  SELL_INK,
  signedMoney,
  WARNING_BOX,
  WARNING_INK,
} from '@/sudarshan/books/tableColours' // SUDARSHAN B8 (M6.6)
import { useBookSync, useLatestRead } from '@/sudarshan/books/useBookSync'
// SUDARSHAN M4.15: on a phone, a symbol opens the phone chart (src/sudarshan/chart).
import { BookSymbolLink } from '@/sudarshan/chart/BookSymbolLink'
import { usePhoneLayout } from '@/sudarshan/chart/usePhoneLayout'
import { useMarketOpen } from '@/sudarshan/dashboard/hooks'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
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

function calculatePnlPercent(position: Position): number {
  const avgPrice = Number(position.average_price) || 0
  const qty = Number(position.quantity) || 0
  const pnl = Number(position.pnl) || 0

  // Use API-provided pnlpercent if available
  if (position.pnlpercent !== undefined && position.pnlpercent !== null) {
    return Number(position.pnlpercent) || 0
  }

  if (avgPrice === 0) return 0

  // For open positions with quantity, calculate based on investment
  if (qty !== 0) {
    const investment = Math.abs(avgPrice * qty)
    return investment > 0 ? (pnl / investment) * 100 : 0
  }

  // For closed positions (qty=0), return 0% like Zerodha
  // We cannot reliably calculate P&L% without knowing the original quantity
  // The P&L amount is still shown correctly from the API
  return 0
}

<<<<<<< ours
||||||| base
const EXCHANGE_COLORS: Record<string, string> = {
  NSE: 'bg-cyan-500/20 text-cyan-600 border-cyan-500/30',
  BSE: 'bg-slate-500/20 text-slate-600 border-slate-500/30',
  NFO: 'bg-purple-500/20 text-purple-600 border-purple-500/30',
  BFO: 'bg-amber-500/20 text-amber-600 border-amber-500/30',
  MCX: 'bg-blue-500/20 text-blue-600 border-blue-500/30',
  NCO: 'bg-emerald-500/20 text-emerald-600 border-emerald-500/30',
  CDS: 'bg-teal-500/20 text-teal-600 border-teal-500/30',
  NSE_INDEX: 'bg-cyan-500/20 text-cyan-600 border-cyan-500/30',
  BSE_INDEX: 'bg-slate-500/20 text-slate-600 border-slate-500/30',
  GLOBAL_INDEX: 'bg-indigo-500/20 text-indigo-600 border-indigo-500/30',
}

const PRODUCT_COLORS: Record<string, string> = {
  CNC: 'bg-purple-500/20 text-purple-600 border-purple-500/30',
  MIS: 'bg-cyan-500/20 text-cyan-600 border-cyan-500/30',
  NRML: 'bg-slate-500/20 text-slate-600 border-slate-500/30',
}

=======
// The columns the table sorts by, offered by the phone list's Sort menu.
const SORT_OPTIONS: Array<{ column: SortColumn; label: string }> = [
  { column: 0, label: 'Symbol' },
  { column: 3, label: 'Qty' },
  { column: 4, label: 'Avg Price' },
  { column: 6, label: 'P&L' },
  { column: 7, label: 'P&L %' },
]

// Refresh and Export on a phone show only their glyph and keep their names for screen readers.
const BAND_ICON_BUTTON =
  'h-11 w-11 border-transparent px-0 max-md:[&_svg]:size-5 md:h-9 md:w-auto md:border-edge md:px-[15px] xl:h-8 xl:px-[11px]'

>>>>>>> theirs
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
<<<<<<< ours
  // SUDARSHAN: when the shown book was asked for, so only newer ticks move its P&L.
  const [bookAt, setBookAt] = useState<number | null>(null)
  const beginRead = useLatestRead()
  // SUDARSHAN M6.9: a phone's cards subscribe themselves, drawn once a frame,
  // so this page's own subscription is off there and a tick never redraws it.
  const phone = usePhoneLayout()
||||||| base
=======
  // Below 768 the table becomes the phone list. The test setup's matchMedia
  // answers false, so a test sees the table unless it matches the phone query.
  const phone = useMediaQuery(PHONE_QUERY)
>>>>>>> theirs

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
  // rejections and square-offs (order_update), on a Socket.IO reconnect, on
  // coming back after 15 s, and every 45 s while a market is open. The
  // "being refreshed" note shows while a read on coming back runs, and only then.
  const onReturnRead = useCallback((read: Promise<void>) => {
    setShowStaleWarning(true)
    void read.finally(() => setShowStaleWarning(false))
  }, [])
  useBookSync(fetchPositions, { marketOpen: anyMarketOpen, onReturnRead })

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
        const isShort = qty < 0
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
          aVal = calculatePnlPercent(a)
          bVal = calculatePnlPercent(b)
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
    const short = filteredPositions.filter((p) => (p.quantity || 0) < 0).length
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

<<<<<<< ours
  const isProfit = (value: number) => value >= 0

  const FilterChip = ({
    type,
    value,
    label,
  }: {
    type: keyof FilterState
    value: string
    label: string
  }) => (
    <Button
      variant={filters[type].includes(value) ? 'default' : 'outline'}
      size="sm"
      className={cn(
        'rounded-full',
        filters[type].includes(value) && 'bg-primary text-primary-foreground hover:bg-primary/90'
      )}
      onClick={() => toggleFilter(type, value)}
    >
      {label}
    </Button>
  )

  const SortableHeader = ({
    column,
    label,
    className,
  }: {
    column: SortColumn
    label: string
    className?: string
  }) => (
    <TableHead
      className={cn('cursor-pointer hover:bg-muted/50 select-none', className)}
      onClick={() => handleSort(column)}
    >
      <div
        className={cn(
          'flex items-center gap-1 w-full',
          className?.includes('text-right') && 'justify-end'
        )}
      >
        {label}
        <ArrowUpDown className="h-3 w-3 opacity-50" />
      </div>
    </TableHead>
  )

||||||| base
  const isProfit = (value: number) => value >= 0

  const FilterChip = ({
    type,
    value,
    label,
  }: {
    type: keyof FilterState
    value: string
    label: string
  }) => (
    <Button
      variant={filters[type].includes(value) ? 'default' : 'outline'}
      size="sm"
      className={cn(
        'rounded-full',
        filters[type].includes(value) && 'bg-pink-500 hover:bg-pink-600'
      )}
      onClick={() => toggleFilter(type, value)}
    >
      {label}
    </Button>
  )

  const SortableHeader = ({
    column,
    label,
    className,
  }: {
    column: SortColumn
    label: string
    className?: string
  }) => (
    <TableHead
      className={cn('cursor-pointer hover:bg-muted/50 select-none', className)}
      onClick={() => handleSort(column)}
    >
      <div
        className={cn(
          'flex items-center gap-1 w-full',
          className?.includes('text-right') && 'justify-end'
        )}
      >
        {label}
        <ArrowUpDown className="h-3 w-3 opacity-50" />
      </div>
    </TableHead>
  )

=======
>>>>>>> theirs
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

    const pnlPercent = totalInvestment > 0 ? (totalPnl / totalInvestment) * 100 : 0
    return { totalPnl, pnlPercent, count: positions.length }
  }

  // Sort group keys
  const sortedGroupKeys = Object.keys(groupedPositions).sort((a, b) => {
    if (a.startsWith('Equity') && !b.startsWith('Equity')) return -1
    if (!a.startsWith('Equity') && b.startsWith('Equity')) return 1
    return a.localeCompare(b)
  })

<<<<<<< ours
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

  return (
    <div className="space-y-6">
      {/* SUDARSHAN M5.20 (N10.3) */}
      <PositionsCoverCard cover={tableCover} />
      {/* Stale Data Warning */}
      {showStaleWarning && (
        <Alert variant="default" className={WARNING_BOX}>
          <AlertTriangle className={cn('h-4 w-4', WARNING_INK)} />
          <AlertDescription className={WARNING_INK}>
            Data is being refreshed after tab was inactive...
          </AlertDescription>
        </Alert>
      )}
||||||| base
  return (
    <div className="space-y-6">
      {/* Stale Data Warning */}
      {showStaleWarning && (
        <Alert variant="default" className="bg-amber-500/10 border-amber-500/30">
          <AlertTriangle className="h-4 w-4 text-amber-600" />
          <AlertDescription className="text-amber-700 dark:text-amber-400">
            Data is being refreshed after tab was inactive...
          </AlertDescription>
        </Alert>
      )}
=======
  // The total and the counts read -- until the first answer, and after a
  // failed read that left no positions. A failed refresh keeps
  // the positions already loaded, and their live figures stay on screen.
  const statsMissing = isLoading || (error !== null && positions.length === 0)
  const columnCount = isCrypto ? 8 : 9
  // The cells before P&L, so group and footer totals sit under P&L and P&L %.
  const leadSpan = isCrypto ? 5 : 6
  const signed = (value: number) => `${value >= 0 ? '+' : ''}${formatCurrency(value)}`
  const percent = (value: number) => `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`

  const emptyState = (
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
                          amount={
                            <span className={signTone(groupStats.totalPnl)}>
                              {signed(groupStats.totalPnl)}
                            </span>
                          }
                          percent={
                            <span className={signTone(groupStats.pnlPercent)}>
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

                          return (
                            <TableRow key={rowKey}>
                              <TableCell className={cn(PIN_START, PIN_BODY)}>
                                <ChartSymbolLink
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
                                {position.ltp !== undefined ? (
                                  formatCurrency(position.ltp)
                                ) : (
                                  <span className="text-text-3">{MISSING}</span>
                                )}
                              </TableCell>
                              <TableCell
                                className={cn('text-right font-mono', signTone(position.pnl))}
                              >
                                {formatCurrency(position.pnl)}
                              </TableCell>
                              <TableCell
                                className={cn('text-right font-mono', signTone(pnlPercent))}
                              >
                                {percent(pnlPercent)}
                              </TableCell>
                              <TableCell className={cn('text-right', PIN_END, PIN_BODY)}>
                                {isOpen && (
                                  <Button
                                    variant="danger-outline"
                                    size="icon"
                                    // A 36 target on tablet, where a finger
                                    // presses it; on desktop, where a pointer
                                    // does, the glyph alone in a 24 box.
                                    className="size-9 xl:size-6 xl:border-transparent"
                                    onClick={() => handleClosePosition(position)}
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
                <TableCell className={cn('text-right font-mono', signTone(stats.totalPnl))}>
                  {signed(stats.totalPnl)}
                </TableCell>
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

  const sortHeader = (
    <BookPhoneSortHeader
      label="Symbol"
      options={SORT_OPTIONS}
      current={sortColumn}
      onSort={handleSort}
    />
  )
>>>>>>> theirs

<<<<<<< ours
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h1 className="text-3xl font-bold tracking-tight">Positions</h1>
            {/* SUDARSHAN: "Real-time" only while ticks arrive, never "Live" for the feed. */}
            {positions.length > 0 && <LiveLine line={line} now={now} />}
          </div>
          <p className="text-muted-foreground">Monitor and manage your active trading positions</p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {/* Settings Button */}
          <Dialog open={settingsOpen} onOpenChange={setSettingsOpen}>
            <DialogTrigger asChild>
              <Button
                variant={hasActiveFilters ? 'default' : 'outline'}
                size="sm"
                className="relative"
              >
                <Settings2 className="h-4 w-4 mr-2" />
                Settings
                {hasActiveFilters && (
                  <span
                    className={cn('absolute -top-1 -right-1 w-2.5 h-2.5 rounded-full', FILTER_DOT)}
                  />
                )}
              </Button>
            </DialogTrigger>
            <DialogContent className="max-w-md">
              <DialogHeader>
                <DialogTitle>Position Settings</DialogTitle>
                <DialogDescription>Configure grouping and filters</DialogDescription>
              </DialogHeader>

              <div className="space-y-6 py-4">
                {/* Grouping */}
                <div className="space-y-3">
                  <Label className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    Grouping
                  </Label>
                  <div className="space-y-2">
                    {[
                      { value: 'none', label: 'None' },
                      { value: 'underlying', label: 'Underlying' },
                      { value: 'underlying_expiry', label: 'Underlying & Expiry' },
                    ].map((opt) => (
                      <label
                        key={opt.value}
                        className={cn(
                          'flex items-center gap-3 cursor-pointer p-2 rounded hover:bg-muted',
                          grouping === opt.value &&
                            'bg-[color:var(--brand-tint)] border border-[color:var(--brand)]'
                        )}
                      >
                        <input
                          type="radio"
                          name="grouping"
                          checked={grouping === opt.value}
                          onChange={() => {
                            setGrouping(opt.value as GroupingType)
                            setCollapsedGroups(new Set())
                          }}
                          className="accent-[color:var(--brand)]"
||||||| base
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-3xl font-bold tracking-tight">Positions</h1>
            {isPaused ? (
              <Badge
                variant="outline"
                className="bg-amber-500/10 text-amber-600 border-amber-500/30 gap-1"
              >
                <Pause className="h-3 w-3" />
                Paused
              </Badge>
            ) : isLive ? (
              <Badge
                variant="outline"
                className="bg-emerald-500/10 text-emerald-600 border-emerald-500/30 gap-1"
              >
                <Radio className="h-3 w-3 animate-pulse" />
                Live
              </Badge>
            ) : null}
          </div>
          <p className="text-muted-foreground">Monitor and manage your active trading positions</p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {/* Settings Button */}
          <Dialog open={settingsOpen} onOpenChange={setSettingsOpen}>
            <DialogTrigger asChild>
              <Button
                variant={hasActiveFilters ? 'default' : 'outline'}
                size="sm"
                className="relative"
              >
                <Settings2 className="h-4 w-4 mr-2" />
                Settings
                {hasActiveFilters && (
                  <span className="absolute -top-1 -right-1 w-2.5 h-2.5 bg-red-500 rounded-full" />
                )}
              </Button>
            </DialogTrigger>
            <DialogContent className="max-w-md">
              <DialogHeader>
                <DialogTitle>Position Settings</DialogTitle>
                <DialogDescription>Configure grouping and filters</DialogDescription>
              </DialogHeader>

              <div className="space-y-6 py-4">
                {/* Grouping */}
                <div className="space-y-3">
                  <Label className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    Grouping
                  </Label>
                  <div className="space-y-2">
                    {[
                      { value: 'none', label: 'None' },
                      { value: 'underlying', label: 'Underlying' },
                      { value: 'underlying_expiry', label: 'Underlying & Expiry' },
                    ].map((opt) => (
                      <label
                        key={opt.value}
                        className={cn(
                          'flex items-center gap-3 cursor-pointer p-2 rounded hover:bg-muted',
                          grouping === opt.value && 'bg-pink-500/10 border border-pink-500/30'
                        )}
                      >
                        <input
                          type="radio"
                          name="grouping"
                          checked={grouping === opt.value}
                          onChange={() => {
                            setGrouping(opt.value as GroupingType)
                            setCollapsedGroups(new Set())
                          }}
                          className="accent-pink-500"
=======
  const renderList = () => {
    if (isLoading)
      return (
        <>
          {sortHeader}
          <BookPhoneSkeleton />
        </>
      )
    if (error) return <BookError message={error} />
    if (filteredPositions.length === 0) return emptyState
    return (
      <>
        {sortHeader}
        {sortedGroupKeys.map((groupKey) => {
          const groupPositions = groupedPositions[groupKey]
          const isCollapsed = collapsedGroups.has(groupKey)
          const groupStats = calculateGroupStats(groupPositions)

          return (
            <React.Fragment key={groupKey}>
              {grouping !== 'none' && (
                <BookPhoneGroup
                  name={groupKey}
                  count={groupStats.count}
                  collapsed={isCollapsed}
                  onToggle={() => toggleGroup(groupKey)}
                  amount={
                    <span className={signTone(groupStats.totalPnl)}>
                      {signed(groupStats.totalPnl)}
                    </span>
                  }
                  percent={
                    <span className={signTone(groupStats.pnlPercent)}>
                      {percent(groupStats.pnlPercent)}
                    </span>
                  }
                />
              )}
              {!isCollapsed &&
                positionKeys(groupPositions).map((rowKey, index) => {
                  const position = groupPositions[index]
                  // Coerced for the reason the table gives: a squared-off
                  // position can arrive as the string "0".
                  const quantity = Number(position.quantity) || 0
                  const isOpen = quantity !== 0
                  const pnlPercent = calculatePnlPercent(position)
                  return (
                    <BookPhoneRow
                      key={rowKey}
                      symbol={
                        <ChartSymbolLink
                          symbol={position.symbol}
                          exchange={position.exchange}
                          // A 44 tap target without a taller row: a
                          // positioned ::after reaches 12 above and below
                          // and paints over the figures line, while the
                          // focus ring keeps to the symbol. A long contract
                          // name wraps rather than running under the P&L.
                          className="relative min-w-0 font-mono [overflow-wrap:anywhere] after:absolute after:inset-x-0 after:-inset-y-3"
>>>>>>> theirs
                        />
<<<<<<< ours
                        <span
                          className={cn(
                            grouping === opt.value && 'text-[color:var(--brand)] font-semibold'
                          )}
                        >
                          {opt.label}
||||||| base
                        <span
                          className={cn(grouping === opt.value && 'text-pink-500 font-semibold')}
                        >
                          {opt.label}
=======
                      }
                      tags={isCrypto ? [position.exchange] : [position.exchange, position.product]}
                      amount={
                        <span className={signTone(position.pnl)}>
                          {formatCurrency(position.pnl)}
>>>>>>> theirs
                        </span>
                      }
                      amountLabel="P&L"
                      figures={
                        <>
                          <RowFigure
                            label="Qty"
                            value={position.quantity}
                            className={
                              !isOpen
                                ? 'text-muted-foreground'
                                : quantity > 0
                                  ? 'text-buy'
                                  : 'text-sell'
                            }
                          />
                          <RowFigure
                            label="Avg Price"
                            value={formatCurrency(position.average_price)}
                          />
                          <RowFigure
                            label="LTP"
                            value={
                              position.ltp !== undefined ? formatCurrency(position.ltp) : MISSING
                            }
                          />
                        </>
                      }
                      percent={<span className={signTone(pnlPercent)}>{percent(pnlPercent)}</span>}
                      percentLabel="P&L %"
                      actions={
                        isOpen ? (
                          <Button
                            variant="danger-outline"
                            size="icon-touch"
                            onClick={() => handleClosePosition(position)}
                            aria-label={`Close ${position.symbol} position`}
                          >
                            <X />
                          </Button>
                        ) : undefined
                      }
                    />
                  )
                })}
            </React.Fragment>
          )
        })}
        <BookPhoneFooter>
          <span className="text-text-2">Total P&L:</span>
          <span className={cn('font-mono', signTone(stats.totalPnl))}>
            {signed(stats.totalPnl)}
          </span>
        </BookPhoneFooter>
      </>
    )
  }

  return (
    <div data-page-flush className="flex min-w-0 flex-col">
      <BookBand
        title="Positions"
        description="Monitor and manage your active trading positions"
        tag={<FeedTag isLive={isLive} isPaused={isPaused} />}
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

<<<<<<< ours
          {/* SUDARSHAN v0.25.0 (held review F5): the question reads the order book as it opens. */}
          <AlertDialog onOpenChange={tableExits.allAsked}>
            <AlertDialogTrigger asChild>
              <Button variant="destructive" size="sm" disabled={stats.total === 0}>
                <X className="h-4 w-4 mr-2" />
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
        </div>
      </div>
||||||| base
          <AlertDialog>
            <AlertDialogTrigger asChild>
              <Button variant="destructive" size="sm" disabled={stats.total === 0}>
                <X className="h-4 w-4 mr-2" />
                Close All
              </Button>
            </AlertDialogTrigger>
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle>Close All Positions?</AlertDialogTitle>
                <AlertDialogDescription>
                  This will close all {stats.total} open positions at market price. This action
                  cannot be undone.
                </AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel>Cancel</AlertDialogCancel>
                <AlertDialogAction onClick={handleCloseAllPositions}>Close All</AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
        </div>
      </div>
=======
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

            <CloseAllPositionsButton
              openCount={stats.total}
              onConfirm={handleCloseAllPositions}
              className={cn(BAND_BUTTON, 'max-md:ml-2 max-md:px-4')}
            />
          </>
        }
      />

      {/* Stale Data Warning */}
      {showStaleWarning && <StaleNotice />}
>>>>>>> theirs

      {/* Active Filters Bar */}
      {hasActiveFilters && (
<<<<<<< ours
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-sm text-muted-foreground">Active Filters:</span>
          {grouping !== 'none' && (
            <Badge
              variant="secondary"
              className="bg-[color:var(--brand-tint)] text-[color:var(--brand)] border-transparent"
            >
              Grouped: {grouping === 'underlying' ? 'Underlying' : 'Underlying & Expiry'}
            </Badge>
          )}
          {!isCrypto &&
            filters.product.map((v) => (
              <Badge
                key={v}
                variant="secondary"
                className="bg-[color:var(--brand-tint)] text-[color:var(--brand)] border-transparent"
              >
                {v}
              </Badge>
            ))}
          {filters.direction.map((v) => (
            <Badge
              key={v}
              variant="secondary"
              className="bg-[color:var(--brand-tint)] text-[color:var(--brand)] border-transparent"
            >
              {v}
            </Badge>
          ))}
          {filters.exchange.map((v) => (
            <Badge
              key={v}
              variant="secondary"
              className="bg-[color:var(--brand-tint)] text-[color:var(--brand)] border-transparent"
            >
              {v}
            </Badge>
          ))}
          <Button variant="outline" size="sm" className={DANGER_OUTLINE} onClick={clearFilters}>
            Clear All
          </Button>
        </div>
||||||| base
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-sm text-muted-foreground">Active Filters:</span>
          {grouping !== 'none' && (
            <Badge variant="secondary" className="bg-pink-500/10 text-pink-600 border-pink-500/30">
              Grouped: {grouping === 'underlying' ? 'Underlying' : 'Underlying & Expiry'}
            </Badge>
          )}
          {!isCrypto &&
            filters.product.map((v) => (
              <Badge
                key={v}
                variant="secondary"
                className="bg-pink-500/10 text-pink-600 border-pink-500/30"
              >
                {v}
              </Badge>
            ))}
          {filters.direction.map((v) => (
            <Badge
              key={v}
              variant="secondary"
              className="bg-pink-500/10 text-pink-600 border-pink-500/30"
            >
              {v}
            </Badge>
          ))}
          {filters.exchange.map((v) => (
            <Badge
              key={v}
              variant="secondary"
              className="bg-pink-500/10 text-pink-600 border-pink-500/30"
            >
              {v}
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
        </div>
=======
        <ActiveFiltersBar
          grouping={grouping}
          filters={filters}
          isCrypto={isCrypto}
          onClearAll={clearFilters}
        />
>>>>>>> theirs
      )}

<<<<<<< ours
      {/* Stats Cards. SUDARSHAN M20.2: two-up with larger text on a phone on its side. */}
      <div className="sd-stat-grid grid gap-4 md:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Open Positions</CardDescription>
            <CardTitle className="text-2xl">{stats.total}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Long</CardDescription>
            <CardTitle className={cn('text-2xl', BUY_INK)}>{stats.long}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Short</CardDescription>
            <CardTitle className={cn('text-2xl', SELL_INK)}>{stats.short}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Total P&L</CardDescription>
            <CardTitle
              className={cn(
                'text-2xl',
                // SUDARSHAN: greyed while its ticks are stale; the sign stays.
                tableStale ? 'text-muted-foreground' : pnlTone(stats.totalPnl)
              )}
            >
              {/* SUDARSHAN: a plus on a gain, so a greyed figure still says which way. */}
              {stats.totalPnl > 0 ? '+' : ''}
              {formatCurrency(stats.totalPnl)}
            </CardTitle>
          </CardHeader>
        </Card>
      </div>
||||||| base
      {/* Stats Cards */}
      <div className="grid gap-4 md:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Open Positions</CardDescription>
            <CardTitle className="text-2xl">{stats.total}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Long</CardDescription>
            <CardTitle className="text-2xl text-green-600">{stats.long}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Short</CardDescription>
            <CardTitle className="text-2xl text-red-600">{stats.short}</CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Total P&L</CardDescription>
            <CardTitle
              className={cn(
                'text-2xl',
                isProfit(stats.totalPnl) ? 'text-green-600' : 'text-red-600'
              )}
            >
              {formatCurrency(stats.totalPnl)}
            </CardTitle>
          </CardHeader>
        </Card>
      </div>
=======
      {/* Summary: Total P&L leads, the counts follow in ink. */}
      <StatStrip className="grid-cols-3 md:grid-cols-[minmax(0,280px)_repeat(3,minmax(0,1fr))] xl:grid-cols-[360px_repeat(3,minmax(0,1fr))]">
        <StatCell
          label="Total P&L"
          value={statsMissing ? MISSING : formatCurrency(stats.totalPnl)}
          tone={signTone(stats.totalPnl)}
          size="hero"
          className="col-span-3 md:col-span-1"
        />
        <StatCell label="Open Positions" value={statsMissing ? MISSING : stats.total} />
        <StatCell label="Long" value={statsMissing ? MISSING : stats.long} />
        <StatCell label="Short" value={statsMissing ? MISSING : stats.short} />
      </StatStrip>
>>>>>>> theirs

      {/* Positions Table */}
<<<<<<< ours
      <Card>
        <CardContent className="py-0">
          {isLoading ? (
            <div className="flex items-center justify-center py-12">
              <Loader2 className="h-8 w-8 animate-spin" />
            </div>
          ) : error ? (
            <div className="text-center py-12 text-muted-foreground">{error}</div>
          ) : positions.length === 0 ? (
            // SUDARSHAN v0.25.0: an empty book says so, as the phone's cards do; the filter words
            // below only when a filter hid a position (owner, 14 Dec: they showed with none set).
            // Phone review L6: words true with the market shut and for a position carried over.
            <EmptyState
              icon={ChartCandlestick}
              title="No open positions"
              description="Your open positions show here."
            />
          ) : filteredPositions.length === 0 ? (
            <EmptyState
              icon={ChartCandlestick}
              title="No positions match your filters"
              description="Try adjusting or clearing your filters to see results."
              action={
                hasActiveFilters ? (
                  <Button variant="ghost" size="sm" onClick={clearFilters}>
                    Clear Filters
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <SortableHeader column={0} label="Symbol" className="w-[140px]" />
                    <TableHead className="w-[80px]">Exchange</TableHead>
                    {!isCrypto && <TableHead className="w-[80px]">Product</TableHead>}
                    <SortableHeader column={3} label="Qty" className="w-[80px] text-right" />
                    <SortableHeader column={4} label="Avg Price" className="w-[120px] text-right" />
                    <TableHead className="w-[120px] text-right">LTP</TableHead>
                    <SortableHeader column={6} label="P&L" className="w-[120px] text-right" />
                    <SortableHeader column={7} label="P&L %" className="w-[100px] text-right" />
                    <TableHead className="w-[60px] text-right">Action</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {sortedGroupKeys.map((groupKey) => {
                    const groupPositions = groupedPositions[groupKey]
                    const isCollapsed = collapsedGroups.has(groupKey)
                    const groupStats = calculateGroupStats(groupPositions)

                    return (
                      <React.Fragment key={groupKey}>
                        {/* Group Header Row */}
                        {grouping !== 'none' && (
                          <TableRow
                            className="bg-muted/50 cursor-pointer hover:bg-muted"
                            onClick={() => toggleGroup(groupKey)}
                          >
                            <TableCell colSpan={6}>
                              <div className="flex items-center gap-3 py-1 font-semibold">
                                {isCollapsed ? (
                                  <ChevronRight className="h-4 w-4 text-muted-foreground" />
                                ) : (
                                  <ChevronDown className="h-4 w-4 text-muted-foreground" />
                                )}
                                <span>{groupKey}</span>
                                <Badge variant="outline" className="text-xs">
                                  {groupStats.count}
                                </Badge>
                              </div>
                            </TableCell>
                            <TableCell
                              className={cn('text-right font-bold', pnlTone(groupStats.totalPnl))}
                            >
                              {groupStats.totalPnl >= 0 ? '+' : ''}
                              {formatCurrency(groupStats.totalPnl)}
                            </TableCell>
                            <TableCell
                              className={cn(
                                'text-right font-semibold',
                                pnlTone(groupStats.pnlPercent)
                              )}
                            >
                              {groupStats.pnlPercent >= 0 ? '+' : ''}
                              {groupStats.pnlPercent.toFixed(2)}%
                            </TableCell>
                            <TableCell />
                          </TableRow>
                        )}

                        {/* Position Rows */}
                        {!isCollapsed &&
                          groupPositions.map((position, index) => {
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
                            // SUDARSHAN: a price that should be ticking and is not.
                            const stale = rowStale(position)

                            return (
                              <TableRow key={`${position.symbol}-${position.exchange}-${index}`}>
                                <TableCell className="w-[140px] font-medium">
                                  <BookSymbolLink
                                    symbol={position.symbol}
                                    exchange={position.exchange}
                                  />
                                </TableCell>
                                <TableCell className="w-[80px]">
                                  <Badge variant="outline" className={QUIET_CHIP}>
                                    {position.exchange}
                                  </Badge>
                                </TableCell>
                                {!isCrypto && (
                                  <TableCell className="w-[80px]">
                                    <Badge variant="outline" className={QUIET_CHIP}>
                                      {position.product}
                                    </Badge>
                                  </TableCell>
                                )}
                                <TableCell
                                  className={cn(
                                    'w-[80px] text-right font-medium',
                                    // A squared-off position is neither long nor
                                    // short. Colouring its 0 red read as a short.
                                    !isOpen
                                      ? 'text-muted-foreground'
                                      : quantity > 0
                                        ? BUY_INK
                                        : SELL_INK
                                  )}
                                >
                                  {position.quantity}
                                </TableCell>
                                <TableCell className="w-[120px] text-right font-mono">
                                  {formatCurrency(position.average_price)}
                                </TableCell>
                                <TableCell className="w-[120px] text-right font-mono">
                                  {/* SUDARSHAN: the last tick's direction, greyed when stale. */}
                                  <TickPrice
                                    value={position.ltp}
                                    direction={position._tick}
                                    stale={stale}
                                    format={formatCurrency}
                                  />
                                </TableCell>
                                <TableCell
                                  className={cn(
                                    'w-[120px] text-right font-medium',
                                    stale ? 'text-muted-foreground' : pnlTone(position.pnl)
                                  )}
                                >
                                  <div className="flex items-center justify-end gap-1">
                                    {isProfit(position.pnl) ? (
                                      <TrendingUp className="h-4 w-4" />
                                    ) : (
                                      <TrendingDown className="h-4 w-4" />
                                    )}
                                    {signedMoney(position.pnl, formatCurrency)}
                                  </div>
                                </TableCell>
                                <TableCell
                                  className={cn(
                                    'w-[100px] text-right',
                                    stale
                                      ? 'text-muted-foreground'
                                      : pnlTone(calculatePnlPercent(position))
                                  )}
                                >
                                  {calculatePnlPercent(position) >= 0 ? '+' : ''}
                                  {calculatePnlPercent(position).toFixed(2)}%
                                </TableCell>
                                <TableCell className="w-[60px] text-right">
                                  {isOpen && (
                                    <Button
                                      variant="ghost"
                                      size="sm"
                                      className="text-destructive hover:text-destructive hover:bg-destructive/10"
                                      onClick={() => tableExits.close(position)}
                                      aria-label={`Close ${position.symbol} position`}
                                    >
                                      <X className="h-4 w-4" />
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
                <TableFooter>
                  <TableRow className="bg-muted/50">
                    <TableCell colSpan={6} className="text-right text-muted-foreground">
                      Total P&L:
                    </TableCell>
                    <TableCell
                      className={cn(
                        'w-[120px] text-right font-bold',
                        // SUDARSHAN: greyed while its ticks are stale; the sign stays.
                        tableStale ? 'text-muted-foreground' : pnlTone(stats.totalPnl)
                      )}
                    >
                      {stats.totalPnl >= 0 ? '+' : ''}
                      {formatCurrency(stats.totalPnl)}
                    </TableCell>
                    <TableCell colSpan={2} />
                  </TableRow>
                </TableFooter>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
      {/* SUDARSHAN M6.9: Close offered again after an earlier exit's time ran out asks first. */}
      {tableExits.dialog}
||||||| base
      <Card>
        <CardContent className="py-0">
          {isLoading ? (
            <div className="flex items-center justify-center py-12">
              <Loader2 className="h-8 w-8 animate-spin" />
            </div>
          ) : error ? (
            <div className="text-center py-12 text-muted-foreground">{error}</div>
          ) : filteredPositions.length === 0 ? (
            <EmptyState
              icon={ChartCandlestick}
              title="No positions match your filters"
              description="Try adjusting or clearing your filters to see results."
              action={
                hasActiveFilters ? (
                  <Button variant="ghost" size="sm" onClick={clearFilters}>
                    Clear Filters
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <SortableHeader column={0} label="Symbol" className="w-[140px]" />
                    <TableHead className="w-[80px]">Exchange</TableHead>
                    {!isCrypto && <TableHead className="w-[80px]">Product</TableHead>}
                    <SortableHeader column={3} label="Qty" className="w-[80px] text-right" />
                    <SortableHeader column={4} label="Avg Price" className="w-[120px] text-right" />
                    <TableHead className="w-[120px] text-right">LTP</TableHead>
                    <SortableHeader column={6} label="P&L" className="w-[120px] text-right" />
                    <SortableHeader column={7} label="P&L %" className="w-[100px] text-right" />
                    <TableHead className="w-[60px] text-right">Action</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {sortedGroupKeys.map((groupKey) => {
                    const groupPositions = groupedPositions[groupKey]
                    const isCollapsed = collapsedGroups.has(groupKey)
                    const groupStats = calculateGroupStats(groupPositions)

                    return (
                      <React.Fragment key={groupKey}>
                        {/* Group Header Row */}
                        {grouping !== 'none' && (
                          <TableRow
                            className="bg-muted/50 cursor-pointer hover:bg-muted"
                            onClick={() => toggleGroup(groupKey)}
                          >
                            <TableCell colSpan={6}>
                              <div className="flex items-center gap-3 py-1 font-semibold">
                                {isCollapsed ? (
                                  <ChevronRight className="h-4 w-4 text-muted-foreground" />
                                ) : (
                                  <ChevronDown className="h-4 w-4 text-muted-foreground" />
                                )}
                                <span>{groupKey}</span>
                                <Badge variant="outline" className="text-xs">
                                  {groupStats.count}
                                </Badge>
                              </div>
                            </TableCell>
                            <TableCell
                              className={cn(
                                'text-right font-bold',
                                isProfit(groupStats.totalPnl) ? 'text-green-600' : 'text-red-600'
                              )}
                            >
                              {groupStats.totalPnl >= 0 ? '+' : ''}
                              {formatCurrency(groupStats.totalPnl)}
                            </TableCell>
                            <TableCell
                              className={cn(
                                'text-right font-semibold',
                                isProfit(groupStats.pnlPercent) ? 'text-green-600' : 'text-red-600'
                              )}
                            >
                              {groupStats.pnlPercent >= 0 ? '+' : ''}
                              {groupStats.pnlPercent.toFixed(2)}%
                            </TableCell>
                            <TableCell />
                          </TableRow>
                        )}

                        {/* Position Rows */}
                        {!isCollapsed &&
                          groupPositions.map((position, index) => {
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

                            return (
                              <TableRow key={`${position.symbol}-${position.exchange}-${index}`}>
                                <TableCell className="w-[140px] font-medium">
                                  <ChartSymbolLink
                                    symbol={position.symbol}
                                    exchange={position.exchange}
                                  />
                                </TableCell>
                                <TableCell className="w-[80px]">
                                  <Badge
                                    variant="outline"
                                    className={EXCHANGE_COLORS[position.exchange] || ''}
                                  >
                                    {position.exchange}
                                  </Badge>
                                </TableCell>
                                {!isCrypto && (
                                  <TableCell className="w-[80px]">
                                    <Badge
                                      variant="outline"
                                      className={PRODUCT_COLORS[position.product] || ''}
                                    >
                                      {position.product}
                                    </Badge>
                                  </TableCell>
                                )}
                                <TableCell
                                  className={cn(
                                    'w-[80px] text-right font-medium',
                                    // A squared-off position is neither long nor
                                    // short. Colouring its 0 red read as a short.
                                    !isOpen
                                      ? 'text-muted-foreground'
                                      : quantity > 0
                                        ? 'text-green-600'
                                        : 'text-red-600'
                                  )}
                                >
                                  {position.quantity}
                                </TableCell>
                                <TableCell className="w-[120px] text-right font-mono">
                                  {formatCurrency(position.average_price)}
                                </TableCell>
                                <TableCell className="w-[120px] text-right font-mono">
                                  {position.ltp !== undefined ? formatCurrency(position.ltp) : '-'}
                                </TableCell>
                                <TableCell
                                  className={cn(
                                    'w-[120px] text-right font-medium',
                                    isProfit(position.pnl) ? 'text-green-600' : 'text-red-600'
                                  )}
                                >
                                  <div className="flex items-center justify-end gap-1">
                                    {isProfit(position.pnl) ? (
                                      <TrendingUp className="h-4 w-4" />
                                    ) : (
                                      <TrendingDown className="h-4 w-4" />
                                    )}
                                    {formatCurrency(position.pnl)}
                                  </div>
                                </TableCell>
                                <TableCell
                                  className={cn(
                                    'w-[100px] text-right',
                                    isProfit(calculatePnlPercent(position))
                                      ? 'text-green-600'
                                      : 'text-red-600'
                                  )}
                                >
                                  {calculatePnlPercent(position) >= 0 ? '+' : ''}
                                  {calculatePnlPercent(position).toFixed(2)}%
                                </TableCell>
                                <TableCell className="w-[60px] text-right">
                                  {isOpen && (
                                    <Button
                                      variant="ghost"
                                      size="sm"
                                      className="text-destructive hover:text-destructive hover:bg-destructive/10"
                                      onClick={() => handleClosePosition(position)}
                                      aria-label={`Close ${position.symbol} position`}
                                    >
                                      <X className="h-4 w-4" />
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
                <TableFooter>
                  <TableRow className="bg-muted/50">
                    <TableCell colSpan={6} className="text-right text-muted-foreground">
                      Total P&L:
                    </TableCell>
                    <TableCell
                      className={cn(
                        'w-[120px] text-right font-bold',
                        isProfit(stats.totalPnl) ? 'text-green-600' : 'text-red-600'
                      )}
                    >
                      {stats.totalPnl >= 0 ? '+' : ''}
                      {formatCurrency(stats.totalPnl)}
                    </TableCell>
                    <TableCell colSpan={2} />
                  </TableRow>
                </TableFooter>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
=======
      <div aria-busy={isLoading || undefined} className="bg-surface">
        {phone ? renderList() : renderTable()}
      </div>
>>>>>>> theirs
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
      <AlertDialogAction onClick={onCloseAll} disabled={closesNothing}>
        Close All
      </AlertDialogAction>
    </AlertDialogFooter>
  )
}
