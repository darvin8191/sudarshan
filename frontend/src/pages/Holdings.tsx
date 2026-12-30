import { Download, RefreshCw, Wallet } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { tradingApi } from '@/api/trading'
import { BookBand, StaleNotice, StatCell, StatStrip } from '@/components/books-a/BookParts'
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
import { BookError } from '@/components/books-b/BookParts'
import { PlaceOrderDialog } from '@/components/trading'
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
import { calculateLiveStats, useLivePrice } from '@/hooks/useLivePrice'
import { cn, makeFormatCurrency, sanitizeCSV } from '@/lib/utils'
import { useAuthStore } from '@/stores/authStore'
import { onModeChange, useThemeStore } from '@/stores/themeStore'
// SUDARSHAN M6.9: on a phone the holdings are cards (src/sudarshan/books/cards).
import { HoldingCards } from '@/sudarshan/books/cards/HoldingCards'
// SUDARSHAN: the book re-read, status line and tick prices (src/sudarshan/books).
import { useBookFeed } from '@/sudarshan/books/feed'
import { PnlFigure, TickPrice } from '@/sudarshan/books/LiveFigures'
// SUDARSHAN v0.25.0: Buy more's and Sell's toast in a trader's words.
import { orderToastId } from '@/sudarshan/books/liveToast'
import { placedToast } from '@/sudarshan/books/sandboxToast'
import { holdingsMayChange, useBookSync, useLatestRead } from '@/sudarshan/books/useBookSync'
// SUDARSHAN M4.15: on a phone, a symbol opens the phone chart (src/sudarshan/chart).
import { BookSymbolLink } from '@/sudarshan/chart/BookSymbolLink'
import { usePhoneLayout } from '@/sudarshan/chart/usePhoneLayout'
import { directionOf } from '@/sudarshan/dashboard/format'
import { useMarketOpen } from '@/sudarshan/dashboard/hooks'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import { TREND_TEXT } from '@/sudarshan/dashboard/Trend'
import type { Holding, HoldingsStats } from '@/types/trading'
import { showToast } from '@/utils/toast'

// Add buys and Exit sells, so each wears its side's colour on an outline.
const ADD_BUTTON = 'border-buy/50 text-buy hover:bg-buy-soft hover:text-buy active:bg-buy-soft'
const EXIT_BUTTON =
  'border-sell/50 text-sell hover:bg-sell-soft hover:text-sell active:bg-sell-soft'

function formatPercent(value: number): string {
  return `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`
}

// Which holding the order dialog is currently acting on, and in which
// direction. Add buys more of the same scrip; Exit sells the full holding.
interface HoldingOrderIntent {
  symbol: string
  exchange: string
  action: 'BUY' | 'SELL'
  quantity: number
}

export default function Holdings() {
  const { apiKey, user } = useAuthStore()
  // SUDARSHAN v0.25.0: in Analyze mode the sandbox's toast says what Buy more or Sell placed.
  const sandbox = useThemeStore((state) => state.appMode) === 'analyzer'
  const formatCurrency = useMemo(() => makeFormatCurrency(user?.broker), [user?.broker])
  const [holdings, setHoldings] = useState<Holding[]>([])
  const [stats, setStats] = useState<HoldingsStats | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [showStaleWarning, setShowStaleWarning] = useState(false)
  const [orderIntent, setOrderIntent] = useState<HoldingOrderIntent | null>(null)

  // SUDARSHAN: when the shown holdings were asked for, so only newer ticks move them.
  const [bookAt, setBookAt] = useState<number | null>(null)
  const beginRead = useLatestRead()
  // SUDARSHAN M6.9: a phone's cards subscribe themselves, drawn once a frame,
  // so this page's own subscription is off there and a tick never redraws it.
  const phone = usePhoneLayout()

  // Centralized real-time price hook with WebSocket + MultiQuotes fallback
  // Automatically pauses when tab is hidden
  const {
    data: enhancedHoldings,
    feed,
    calendar,
  } = useLivePrice(holdings, {
    enabled: holdings.length > 0 && !phone,
    useMultiQuotesFallback: true,
    pauseWhenHidden: true,
    snapshotAt: bookAt,
  })
  // SUDARSHAN: the status line above the table and the rows to grey.
  const { isOpen: marketOpen, anyOpen: anyMarketOpen } = useMarketOpen(calendar)
  const { line, now, stale: rowStale } = useBookFeed(enhancedHoldings, feed, marketOpen)
  const tableStale = (line.kind === 'delayed' || line.kind === 'connecting') && line.stale

  // Calculate enhanced stats based on real-time data
  const enhancedStats = useMemo(() => {
    if (!stats) return stats

    // Check if any holding has live data
    const hasAnyLiveData = enhancedHoldings.some(
      (h) => (h as Holding & { _dataSource?: string })._dataSource !== 'rest'
    )

    // If no live data, return original REST stats
    if (!hasAnyLiveData) return stats

    // Recalculate stats with real-time data
    return calculateLiveStats(enhancedHoldings, stats)
  }, [stats, enhancedHoldings])

  const fetchHoldings = useCallback(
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
        const response = await tradingApi.getHoldings(apiKey)
        if (!isLatest()) return
        if (response.status === 'success' && response.data) {
          setHoldings(response.data.holdings || [])
          setStats(response.data.statistics)
          setBookAt(askedAt)
          setError(null)
        } else {
          setError(response.message || 'Failed to fetch holdings')
        }
      } catch {
        if (isLatest()) setError('Failed to fetch holdings')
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
    fetchHoldings()
  }, [fetchHoldings])

  // SUDARSHAN: re-read after an update that can change the holdings (an equity
  // delivery fill or rejection, the sandbox's settlement), when Upstox says
  // the holdings changed (D27), on a Socket.IO
  // reconnect, on coming back after 15 s, and every 45 s while a market is
  // open. The "being refreshed" note shows while a read on coming back runs.
  const onReturnRead = useCallback((read: Promise<void>) => {
    setShowStaleWarning(true)
    void read.finally(() => setShowStaleWarning(false))
  }, [])
  useBookSync(fetchHoldings, {
    marketOpen: anyMarketOpen,
    accept: holdingsMayChange,
    books: ['holdings'],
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
      fetchHoldings()
    })
    return () => unsubscribe()
  }, [fetchHoldings])

  const exportToCSV = () => {
    if (enhancedHoldings.length === 0) {
      showToast.error('No data to export', 'system')
      return
    }

    try {
      const headers = [
        'Symbol',
        'Exchange',
        'Quantity',
        'Avg Price',
        'LTP',
        'Product',
        'P&L',
        'P&L %',
      ]
      const rows = enhancedHoldings.map((h) => [
        sanitizeCSV(h.symbol),
        sanitizeCSV(h.exchange),
        sanitizeCSV(h.quantity),
        sanitizeCSV(h.average_price),
        sanitizeCSV(h.ltp),
        sanitizeCSV(h.product),
        sanitizeCSV(h.pnl),
        sanitizeCSV(h.pnlpercent),
      ])

      const csv = [headers, ...rows].map((row) => row.join(',')).join('\n')
      const blob = new Blob([csv], { type: 'text/csv' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      const filename = `holdings_${new Date().toISOString().split('T')[0]}.csv`
      a.download = filename
      a.click()
      // Revoke the object URL to free memory
      URL.revokeObjectURL(url)
      showToast.success(`Downloaded ${filename}`, 'clipboard')
    } catch {
      showToast.error('Failed to export CSV', 'system')
    }
  }

  const addHolding = (holding: Holding) =>
    setOrderIntent({
      symbol: holding.symbol,
      exchange: holding.exchange,
      action: 'BUY',
      quantity: holding.quantity,
    })

  const exitHolding = (holding: Holding) =>
    setOrderIntent({
      symbol: holding.symbol,
      exchange: holding.exchange,
      action: 'SELL',
      quantity: holding.quantity,
    })

  // Same order dialog the Option Chain uses, prefilled from the holding.
  // Exit defaults to the full held quantity; Add starts from the same
  // number so the user only has to change it when topping up. CNC is
  // forced because a holding is by definition a delivery position.
  // SUDARSHAN M6.9: kept in a constant, unchanged, so the phone's cards open this same ticket.
  const orderDialog = (
    <PlaceOrderDialog
      open={orderIntent !== null}
      onOpenChange={(open) => {
        if (!open) setOrderIntent(null)
      }}
      symbol={orderIntent?.symbol ?? ''}
      exchange={orderIntent?.exchange ?? ''}
      action={orderIntent?.action ?? 'BUY'}
      quantity={orderIntent?.quantity}
      product="CNC"
      priceType="MARKET"
      strategy="Holdings"
      onSuccess={(orderId, order) => {
        // SUDARSHAN v0.25.0: what was placed, never the id first ("Order 2612... placed"): "Order
        // placed: sell 10 SBIN at market", as the ticket sent it. In Analyze mode the sandbox's
        // own toast says the same, so this one would say it twice.
        if (!sandbox) {
          // v0.26.0: under the order's id, so the server's own word on it (hooks/useSocket.ts) is
          // the same toast and not a second one; no order id is shown.
          const said = placedToast(order)?.text ?? 'Order placed. See it in Orders.'
          showToast.success(said, 'orders', { id: orderToastId(orderId) })
        }
        setOrderIntent(null)
        fetchHoldings(true)
      }}
      // SUDARSHAN v0.25.0: no toast of its own for a refusal; the ticket's says it, once.
    />
  )

  // SUDARSHAN M6.9: on a phone, a card per holding instead of the wide table;
  // Buy more and Sell open the ticket above as Add and Exit do.
  const cards = phone ? (
    <HoldingCards
      holdings={holdings}
      stats={stats}
      bookAt={bookAt}
      loading={isLoading}
      error={error}
      refreshing={isRefreshing || showStaleWarning}
      apiKey={apiKey}
      marketOpen={marketOpen}
      onRefresh={fetchHoldings}
      onOrder={setOrderIntent}
      orderOpen={orderIntent !== null}
      onOrderClose={() => setOrderIntent(null)}
    />
  ) : null

  // SUDARSHAN: a figure whose ticks are stale is greyed; its sign and arrow stay (B8, M6.6).
  const tone = (value: number, stale: boolean) =>
    stale ? 'text-muted-foreground' : TREND_TEXT[directionOf(value)]
  const totalPnl = enhancedStats ? (
    <PnlFigure
      value={enhancedStats.totalprofitandloss}
      format={formatCurrency}
      stale={tableStale}
    />
  ) : (
    MISSING
  )
  const totalPercent = enhancedStats ? formatPercent(enhancedStats.totalpnlpercentage) : MISSING

  const emptyState = (
    <EmptyState
      icon={Wallet}
      title="No holdings found"
      description="Connect a broker to start tracking your portfolio."
    />
  )

  const renderTable = () => {
    if (!isLoading && error) return <BookError message={error} />
    // An empty book keeps the column names above its empty state, as Positions does.
    const empty = !isLoading && holdings.length === 0
    return (
      <>
        <Table className={BOOK_TABLE}>
          <TableHeader>
            <TableRow>
              <TableHead className={cn('w-32 xl:w-36', PIN_START, PIN_HEAD)}>
                Trading Symbol
              </TableHead>
              <TableHead className="w-20 xl:w-24">Exchange</TableHead>
              <TableHead className="w-20 text-right xl:w-24">Quantity</TableHead>
              <TableHead className="w-28 text-right xl:w-30">Avg Price</TableHead>
              <TableHead className="w-28 text-right xl:w-30">LTP</TableHead>
              <TableHead className="w-18 xl:w-20">Product</TableHead>
              <TableHead className="w-32 text-right xl:w-36">Profit and Loss</TableHead>
              <TableHead className="w-20 text-right xl:w-24">PnL %</TableHead>
              <TableHead className={cn('w-36 text-center xl:w-30', PIN_END, PIN_HEAD)}>
                Actions
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading
              ? [0, 1, 2].map((row) => (
                  <TableRow key={row} aria-hidden="true" className="hover:bg-transparent">
                    {Array.from({ length: 9 }, (_, cell) => (
                      // react-doctor-disable-next-line react-doctor/no-array-index-as-key -- placeholder cells hold nothing and never reorder
                      <TableCell key={cell}>
                        <Skeleton className={cn('h-3', cell === 0 ? 'w-28' : 'ml-auto w-14')} />
                      </TableCell>
                    ))}
                  </TableRow>
                ))
              : enhancedHoldings.map((holding, index) => (
                  // react-doctor-disable-next-line react-doctor/no-array-index-as-key -- a row holds no state and its buttons act on the holding of the same render, so a key that follows position cannot act on the wrong holding; symbol and exchange can repeat, which is what the index separates
                  <TableRow
                    key={`${holding.symbol}-${holding.exchange}-${index}`}
                    data-stale={rowStale(holding) || undefined}
                  >
                    <TableCell className={cn('font-mono font-medium', PIN_START, PIN_BODY)}>
                      <BookSymbolLink
                        symbol={holding.symbol}
                        exchange={holding.exchange}
                        wide="text"
                      />
                    </TableCell>
                    <TableCell>
                      <Badge variant="secondary" className="font-mono">
                        {holding.exchange}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-right font-mono">{holding.quantity}</TableCell>
                    <TableCell className="text-right font-mono">
                      {holding.average_price !== undefined ? (
                        formatCurrency(holding.average_price)
                      ) : (
                        <span className="text-text-3">{MISSING}</span>
                      )}
                    </TableCell>
                    <TableCell className="text-right font-mono">
                      {/* SUDARSHAN: the last tick's direction, greyed when stale. */}
                      {holding.ltp !== undefined ? (
                        <TickPrice
                          value={holding.ltp}
                          direction={holding._tick}
                          stale={rowStale(holding)}
                          format={formatCurrency}
                        />
                      ) : (
                        <span className="text-text-3">{MISSING}</span>
                      )}
                    </TableCell>
                    <TableCell>
                      <Badge variant="secondary" className="font-mono">
                        {holding.product}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-right font-mono">
                      <PnlFigure
                        value={holding.pnl}
                        format={formatCurrency}
                        stale={rowStale(holding)}
                      />
                    </TableCell>
                    <TableCell
                      className={cn(
                        'text-right font-mono',
                        tone(holding.pnlpercent, rowStale(holding))
                      )}
                    >
                      {formatPercent(holding.pnlpercent)}
                    </TableCell>
                    <TableCell className={cn('text-center', PIN_END, PIN_BODY)}>
                      <div className="flex items-center justify-center gap-2">
                        <Button
                          variant="outline"
                          className={cn('h-9 px-4 xl:h-6 xl:px-2 xl:text-xs', ADD_BUTTON)}
                          onClick={() => addHolding(holding)}
                        >
                          Add
                        </Button>
                        <Button
                          variant="outline"
                          className={cn('h-9 px-4 xl:h-6 xl:px-2 xl:text-xs', EXIT_BUTTON)}
                          onClick={() => exitHolding(holding)}
                        >
                          Exit
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
          </TableBody>
          {!isLoading && !empty && (
            <TableFooter>
              <TableRow className="hover:bg-transparent">
                <TableCell colSpan={6} className="text-text-2 text-right font-normal">
                  Total P&L:
                </TableCell>
                <TableCell className="text-right font-mono">{totalPnl}</TableCell>
                <TableCell
                  className={cn(
                    'text-right font-mono',
                    enhancedStats
                      ? tone(enhancedStats.totalpnlpercentage, tableStale)
                      : 'text-text-3'
                  )}
                >
                  {totalPercent}
                </TableCell>
                {/* Keeps the footer aligned with the Actions column and, pinned
                  with it, lets the totals pass beneath it. */}
                <TableCell className={cn(PIN_END, PIN_FOOT)} />
              </TableRow>
            </TableFooter>
          )}
        </Table>
        {empty && emptyState}
      </>
    )
  }

  // SUDARSHAN M6.9: upstream's table on a wide screen; a phone has the cards above.
  const table = phone ? null : (
    <div data-page-flush className="flex min-w-0 flex-col">
      <BookBand
        title="Investor Summary"
        description="View your holdings portfolio"
        // SUDARSHAN: "Real-time" only while ticks arrive, never "Live" for the feed.
        tag={holdings.length > 0 ? <LiveLine line={line} now={now} /> : undefined}
        actions={
          <>
            <Button
              variant="outline"
              className={cn(BAND_BUTTON, 'max-md:px-4')}
              onClick={() => fetchHoldings(true)}
              disabled={isRefreshing}
            >
              <RefreshCw className={cn(isRefreshing && 'animate-spin')} />
              Refresh
            </Button>
            <Button
              variant="outline"
              className={cn(BAND_BUTTON, 'max-md:px-4')}
              onClick={exportToCSV}
            >
              <Download />
              Export
            </Button>
          </>
        }
      />

      {/* Stale Data Warning */}
      {showStaleWarning && <StaleNotice />}

      {/* Summary: what the holdings are worth leads, in ink. Two by two on a
          phone; on a portrait tablet the value takes the whole first row so
          the other three have room for their full figures. */}
      <StatStrip className="grid-cols-2 md:grid-cols-3 lg:grid-cols-[minmax(0,4fr)_repeat(3,minmax(0,3fr))]">
        <StatCell
          label="Total Holding Value"
          value={enhancedStats ? formatCurrency(enhancedStats.totalholdingvalue) : MISSING}
          size="pair-lead"
          className="md:col-span-3 lg:col-span-1"
        />
        <StatCell
          label="Total Investment Value"
          value={enhancedStats ? formatCurrency(enhancedStats.totalinvvalue) : MISSING}
          size="pair"
        />
        <StatCell
          label="Total Profit and Loss"
          value={enhancedStats ? totalPnl : MISSING}
          size="pair"
        />
        <StatCell
          label="Total PnL Percentage"
          value={enhancedStats ? formatPercent(enhancedStats.totalpnlpercentage) : MISSING}
          tone={enhancedStats ? tone(enhancedStats.totalpnlpercentage, tableStale) : undefined}
          size="pair"
        />
      </StatStrip>

      {/* Holdings Table */}
      <div aria-busy={isLoading || undefined} className="bg-surface">
        {renderTable()}
      </div>
    </div>
  )

  // SUDARSHAN M6.9: the ticket beside the cards or the table, in the same place
  // for both, so turning the phone keeps it open with what was typed into it.
  return (
    <>
      {cards}
      {table}
      {orderDialog}
    </>
  )
}
