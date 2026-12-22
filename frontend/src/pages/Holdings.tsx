import {
  AlertTriangle,
  Download,
  Loader2,
  RefreshCw,
  TrendingDown,
  TrendingUp,
  Wallet,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { tradingApi } from '@/api/trading'
import { PlaceOrderDialog } from '@/components/trading'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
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
import { TickPrice } from '@/sudarshan/books/LiveFigures'
// SUDARSHAN v0.25.0: Buy more's and Sell's toast in a trader's words.
import { orderToastId } from '@/sudarshan/books/liveToast'
import { placedToast } from '@/sudarshan/books/sandboxToast'
import {
  BUY_OUTLINE,
  DOWN_TEXT,
  pnlTone,
  SELL_OUTLINE,
  signedMoney,
  UP_TEXT,
  WARNING_BOX,
  WARNING_INK,
} from '@/sudarshan/books/tableColours' // SUDARSHAN B8 (M6.6)
import { holdingsMayChange, useBookSync, useLatestRead } from '@/sudarshan/books/useBookSync'
// SUDARSHAN M4.15: on a phone, a symbol opens the phone chart (src/sudarshan/chart).
import { BookSymbolLink } from '@/sudarshan/chart/BookSymbolLink'
import { usePhoneLayout } from '@/sudarshan/chart/usePhoneLayout'
import { useMarketOpen } from '@/sudarshan/dashboard/hooks'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import type { Holding, HoldingsStats } from '@/types/trading'
import { showToast } from '@/utils/toast'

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
  // delivery fill or rejection, the sandbox's settlement), on a Socket.IO
  // reconnect, on coming back after 15 s, and every 45 s while a market is
  // open. The "being refreshed" note shows while a read on coming back runs.
  const onReturnRead = useCallback((read: Promise<void>) => {
    setShowStaleWarning(true)
    void read.finally(() => setShowStaleWarning(false))
  }, [])
  useBookSync(fetchHoldings, {
    marketOpen: anyMarketOpen,
    accept: holdingsMayChange,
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

  const isProfit = (value: number) => value >= 0
  // SUDARSHAN: a total or a row whose ticks are stale is greyed; its sign and arrow stay.
  const totalsTone = (value: number | undefined) =>
    tableStale
      ? 'text-muted-foreground'
      : value !== undefined && isProfit(value)
        ? UP_TEXT
        : DOWN_TEXT
  const rowTone = (value: number, stale: boolean) =>
    stale ? 'text-muted-foreground' : pnlTone(value)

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

  // SUDARSHAN M6.9: upstream's table, unchanged, on a wide screen.
  const table = phone ? null : (
    <div className="space-y-6">
      {/* Stale Data Warning */}
      {showStaleWarning && (
        <Alert variant="default" className={WARNING_BOX}>
          <AlertTriangle className={cn('h-4 w-4', WARNING_INK)} />
          <AlertDescription className={WARNING_INK}>
            Data is being refreshed after tab was inactive...
          </AlertDescription>
        </Alert>
      )}

      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h1 className="text-3xl font-bold tracking-tight">Investor Summary</h1>
            {/* SUDARSHAN: "Real-time" only while ticks arrive, never "Live" for the feed. */}
            {holdings.length > 0 && <LiveLine line={line} now={now} />}
          </div>
          <p className="text-muted-foreground">View your holdings portfolio</p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => fetchHoldings(true)}
            disabled={isRefreshing}
          >
            <RefreshCw className={cn('h-4 w-4 mr-2', isRefreshing && 'animate-spin')} />
            Refresh
          </Button>
          <Button variant="outline" size="sm" onClick={exportToCSV}>
            <Download className="h-4 w-4 mr-2" />
            Export
          </Button>
        </div>
      </div>

      {/* Stats Cards. SUDARSHAN M20.2: two-up with larger text on a phone on its side. */}
      <div className="sd-stat-grid grid gap-4 md:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Total Holding Value</CardDescription>
            <CardTitle className="text-2xl text-primary">
              {enhancedStats ? formatCurrency(enhancedStats.totalholdingvalue) : '---'}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Total Investment Value</CardDescription>
            <CardTitle className="text-2xl">
              {enhancedStats ? formatCurrency(enhancedStats.totalinvvalue) : '---'}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Total Profit and Loss</CardDescription>
            <CardTitle className={cn('text-2xl', totalsTone(enhancedStats?.totalprofitandloss))}>
              {enhancedStats ? (
                <div className="flex items-center gap-1">
                  {isProfit(enhancedStats.totalprofitandloss) ? (
                    <TrendingUp className="h-5 w-5" />
                  ) : (
                    <TrendingDown className="h-5 w-5" />
                  )}
                  {signedMoney(enhancedStats.totalprofitandloss, formatCurrency)}
                </div>
              ) : (
                '---'
              )}
            </CardTitle>
          </CardHeader>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Total PnL Percentage</CardDescription>
            <CardTitle className={cn('text-2xl', totalsTone(enhancedStats?.totalpnlpercentage))}>
              {enhancedStats ? formatPercent(enhancedStats.totalpnlpercentage) : '---'}
            </CardTitle>
          </CardHeader>
        </Card>
      </div>

      {/* Holdings Table */}
      <Card>
        <CardContent className="py-0">
          {isLoading ? (
            <div className="flex items-center justify-center py-12">
              <Loader2 className="h-8 w-8 animate-spin" />
            </div>
          ) : error ? (
            <div className="text-center py-12 text-muted-foreground">{error}</div>
          ) : holdings.length === 0 ? (
            <EmptyState
              icon={Wallet}
              title="No holdings found"
              description="Connect a broker to start tracking your portfolio."
            />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Trading Symbol</TableHead>
                    <TableHead>Exchange</TableHead>
                    <TableHead className="text-right">Quantity</TableHead>
                    <TableHead className="text-right">Avg Price</TableHead>
                    <TableHead className="text-right">LTP</TableHead>
                    <TableHead>Product</TableHead>
                    <TableHead className="text-right">Profit and Loss</TableHead>
                    <TableHead className="text-right">PnL %</TableHead>
                    <TableHead className="text-center">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {enhancedHoldings.map((holding, index) => (
                    <TableRow
                      key={`${holding.symbol}-${holding.exchange}-${index}`}
                      data-stale={rowStale(holding) || undefined}
                    >
                      <TableCell className="font-medium">
                        <BookSymbolLink
                          symbol={holding.symbol}
                          exchange={holding.exchange}
                          wide="text"
                        />
                      </TableCell>
                      <TableCell>
                        <Badge variant="outline">{holding.exchange}</Badge>
                      </TableCell>
                      <TableCell className="text-right font-mono">{holding.quantity}</TableCell>
                      <TableCell className="text-right font-mono">
                        {holding.average_price !== undefined
                          ? formatCurrency(holding.average_price)
                          : '-'}
                      </TableCell>
                      <TableCell className="text-right font-mono">
                        {/* SUDARSHAN: the last tick's direction, greyed when stale. */}
                        <TickPrice
                          value={holding.ltp}
                          direction={holding._tick}
                          stale={rowStale(holding)}
                          format={formatCurrency}
                        />
                      </TableCell>
                      <TableCell>
                        <Badge variant="secondary">{holding.product}</Badge>
                      </TableCell>
                      <TableCell
                        className={cn(
                          'text-right font-medium',
                          rowTone(holding.pnl, rowStale(holding))
                        )}
                      >
                        <div className="flex items-center justify-end gap-1">
                          {isProfit(holding.pnl) ? (
                            <TrendingUp className="h-4 w-4" />
                          ) : (
                            <TrendingDown className="h-4 w-4" />
                          )}
                          {signedMoney(holding.pnl, formatCurrency)}
                        </div>
                      </TableCell>
                      <TableCell
                        className={cn('text-right', rowTone(holding.pnlpercent, rowStale(holding)))}
                      >
                        {formatPercent(holding.pnlpercent)}
                      </TableCell>
                      <TableCell className="text-center">
                        <div className="flex items-center justify-center gap-2">
                          <Button
                            size="sm"
                            variant="outline"
                            className={cn('h-7 px-3', BUY_OUTLINE)}
                            onClick={() =>
                              setOrderIntent({
                                symbol: holding.symbol,
                                exchange: holding.exchange,
                                action: 'BUY',
                                quantity: holding.quantity,
                              })
                            }
                          >
                            Add
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            className={cn('h-7 px-3', SELL_OUTLINE)}
                            onClick={() =>
                              setOrderIntent({
                                symbol: holding.symbol,
                                exchange: holding.exchange,
                                action: 'SELL',
                                quantity: holding.quantity,
                              })
                            }
                          >
                            Exit
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
                <TableFooter>
                  <TableRow className="bg-muted/50">
                    <TableCell colSpan={6} className="text-right text-muted-foreground">
                      Total P&L:
                    </TableCell>
                    <TableCell
                      className={cn(
                        'text-right font-bold',
                        totalsTone(enhancedStats?.totalprofitandloss)
                      )}
                    >
                      {enhancedStats
                        ? `${enhancedStats.totalprofitandloss >= 0 ? '+' : ''}${formatCurrency(enhancedStats.totalprofitandloss)}`
                        : '-'}
                    </TableCell>
                    <TableCell
                      className={cn(
                        'text-right font-bold',
                        totalsTone(enhancedStats?.totalpnlpercentage)
                      )}
                    >
                      {enhancedStats ? formatPercent(enhancedStats.totalpnlpercentage) : '-'}
                    </TableCell>
                    {/* Keeps the footer aligned with the Actions column */}
                    <TableCell />
                  </TableRow>
                </TableFooter>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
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
