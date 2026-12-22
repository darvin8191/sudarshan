/**
 * The intraday P&L tracker: the day's MTM curve with its drawdown beneath it,
 * the four summary cards above, and a screenshot of the lot.
 *
 * Drawn by openalgo-charts, the engine /trading uses, driven the way the other
 * read-only charts drive it (`BacktestChart`, `CandleViz`): `createChart` on a
 * host div, the app's theme tokens through `buildChartTheme`, and a theme
 * change applied with `setTheme` rather than by rebuilding the chart.
 *
 * Times arrive from the backend as real UTC milliseconds. They become real UTC
 * seconds here and nothing more: the engine labels them in IST itself, which
 * is its default zone.
 */

// Use html2canvas-pro which has native oklch color support
import html2canvas from 'html2canvas-pro'
import { Camera, RefreshCw } from 'lucide-react'
import {
  type Chart,
  createChart,
  type PriceLine,
  type SeriesApi,
  type SeriesStyle,
  withAlpha,
} from 'openalgo-charts'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
<<<<<<< ours
import { tradingApi } from '@/api/trading'
||||||| base
=======
import { fetchCSRFToken } from '@/api/client'
import { BookBand, StatCell, StatStrip } from '@/components/books-a/BookParts'
import { BAND_BUTTON, MISSING, RULE, signTone } from '@/components/books-a/bookStyles'
>>>>>>> theirs
import { Button } from '@/components/ui/button'
<<<<<<< ours
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { useMarketData } from '@/hooks/useMarketData'
||||||| base
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
=======
import { Spinner } from '@/components/ui/page-loader'
>>>>>>> theirs
import { buildChartTheme } from '@/lib/trading/chartTheme'
import { cn, makeFormatCurrency } from '@/lib/utils'
import { useAuthStore } from '@/stores/authStore'
import { type AppMode, onModeChange, type ThemeMode, useThemeStore } from '@/stores/themeStore'
// SUDARSHAN: the current MTM live, from the position book moved by ticks (M6.5).
import { useMarketCalendar } from '@/sudarshan/books/market'
import { istTime } from '@/sudarshan/books/time'
import { useBookSync, useLatestRead } from '@/sudarshan/books/useBookSync'
import { directionOf } from '@/sudarshan/dashboard/format'
import { useNow } from '@/sudarshan/dashboard/hooks'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import {
  anyOpen,
  feedLine,
  latest,
  liveMove,
  openPositions,
  type PositionsSnapshot,
} from '@/sudarshan/dashboard/live'
import { TREND_TEXT, TrendArrow } from '@/sudarshan/dashboard/Trend'
import { showToast } from '@/utils/toast'

<<<<<<< ours
async function fetchCSRFToken(): Promise<string> {
  const response = await fetch('/auth/csrf-token', {
    credentials: 'include',
  })
  const data = await response.json()
  return data.csrf_token
}

// Use html2canvas-pro which has native oklch color support
import html2canvas from 'html2canvas-pro'
import { CHART_BRANDING } from '@/sudarshan/brand'

||||||| base
async function fetchCSRFToken(): Promise<string> {
  const response = await fetch('/auth/csrf-token', {
    credentials: 'include',
  })
  const data = await response.json()
  return data.csrf_token
}

// Use html2canvas-pro which has native oklch color support
import html2canvas from 'html2canvas-pro'

=======
>>>>>>> theirs
// PnL and drawdown are plotted in separate panes rather than sharing one price
// scale. Drawdown is always <= 0 and usually an order of magnitude smaller than
// MTM, so overlaying the two flattened both. Split 3:1 in favour of the PnL
// curve, which is the one being read closely.
const PNL_PANE_WEIGHT = 3
const DRAWDOWN_PANE_WEIGHT = 1

// Drawdown keeps the amber of the Max Drawdown card above the chart, so the
// card points at the series it summarises. The theme has no token for it: its
// colours that carry a meaning are profit and loss, and those are what the MTM
// curve wears. Tailwind's yellow-500, as hex because the canvas cannot parse
// the oklch the card's class resolves to.
const COLOR_DRAWDOWN = '#eab308'

/**
 * The chart's palette and the MTM curve's colours for the current theme.
 *
 * The MTM curve is split at break-even in the theme's profit and loss colours,
 * so the colour itself says whether the day is green or red and the crossing
 * is obvious. Its value tag says where the day stands, green at or above zero
 * and red below, not which way the last minute moved; the engine colours that
 * tag from the theme's last-price pair, so the pair is set to the one colour.
 */
function chartLook(mode: ThemeMode, appMode: AppMode, lastPnl: number | null) {
  const base = buildChartTheme(mode, appMode)
  const standing = lastPnl !== null && lastPnl < 0 ? base.downColor : base.upColor
  const pnl: SeriesStyle = {
    baseValue: 0,
    topColor: base.upColor,
    bottomColor: base.downColor,
    areaTopColor: withAlpha(base.upColor, 0.28),
    areaBottomColor: withAlpha(base.downColor, 0.28),
    lineWidth: 2,
  }
  return { theme: { ...base, lastPriceUp: standing, lastPriceDown: standing }, pnl }
}

// Drawdown is also baselined at zero so the fill hangs from break-even down to
// the curve, which reads as depth rather than as a line floating in the middle
// of the pane. It is never positive, so the top half is defined but unused.
//
// Its own value tag is off: the engine colours a series' tag from the theme's
// last-price pair, which here means the MTM curve's green or red, and a green
// tag on the drawdown would read as a profit. The current drawdown is marked
// instead by an amber price line, `DRAWDOWN_LINE_ID`, kept at the last value.
const DRAWDOWN_STYLE: SeriesStyle = {
  baseValue: 0,
  topColor: COLOR_DRAWDOWN,
  bottomColor: COLOR_DRAWDOWN,
  areaTopColor: withAlpha(COLOR_DRAWDOWN, 0),
  areaBottomColor: withAlpha(COLOR_DRAWDOWN, 0.3),
  lineWidth: 2,
  lastValueVisible: false,
  priceLineVisible: false,
}
const DRAWDOWN_LINE_ID = 'pnl-drawdown-now'

interface PnLDataPoint {
  time: number
  value: number
}

interface PnLData {
  current_mtm: number
  max_mtm: number
  max_mtm_time: string
  min_mtm: number
  min_mtm_time: string
  max_drawdown: number
  pnl_series: PnLDataPoint[]
  drawdown_series: PnLDataPoint[]
}

/** The four summary figures, as the last successful read sent them. */
interface PnLMetrics {
  currentMtm: number
  maxMtm: number
  maxMtmTime: string
  minMtm: number
  minMtmTime: string
  maxDrawdown: number
}

/** What a high or low time reads when the server did not send one. */
const MISSING_TIME = '--:--'

export default function PnLTracker() {
  const mode = useThemeStore((state) => state.mode)
  const appMode = useThemeStore((state) => state.appMode)
  const { user, apiKey } = useAuthStore()
  const formatCurrency = useMemo(() => makeFormatCurrency(user?.broker), [user?.broker])

  // SUDARSHAN: the current MTM moves with every tick. Its base is the broker's
  // position book (the total P&L of every row), read when the page opens,
  // after every order event, on a reconnect, on coming back after 15 s and
  // every 45 s while a market is open; between reads each open position moves
  // it by what it has made or lost since (liveMove, as the dashboard does).
  // The curve and the other cards are the tracker's own, read by Refresh.
  const [book, setBook] = useState<PositionsSnapshot | null>(null)
  const beginBookRead = useLatestRead()
  const readBook = useCallback(async () => {
    if (!apiKey) return
    const isLatest = beginBookRead()
    const at = Date.now()
    try {
      const response = await tradingApi.getPositions(apiKey)
      if (!isLatest()) return
      if (response.status === 'success' && Array.isArray(response.data)) {
        setBook({ positions: response.data, at })
      }
    } catch {
      // The tracker's own figure stands until the next read.
    }
  }, [apiKey, beginBookRead])
  useEffect(() => {
    void readBook()
  }, [readBook])
  useEffect(() => onModeChange(() => void readBook()), [readBook])
  const { isOpen: marketOpen, anyOpen: anyMarketOpen } = useMarketCalendar()
  useBookSync(readBook, { marketOpen: anyMarketOpen })
  const held = useMemo(() => openPositions(book?.positions ?? []), [book])
  const heldSymbols = useMemo(
    () => held.map(({ symbol, exchange }) => ({ symbol, exchange })),
    [held]
  )
  const {
    data: prices,
    isAuthenticated: feedUp,
    isPaused: feedPaused,
  } = useMarketData({ symbols: heldSymbols, mode: 'LTP', enabled: heldSymbols.length > 0 })
  const now = useNow()
  const move = liveMove(book, prices)

  // State
  const [isLoading, setIsLoading] = useState(false)
  const [isCapturing, setIsCapturing] = useState(false)
<<<<<<< ours
  // SUDARSHAN: when the tracker's own figures were last worked out.
  const [trackerAt, setTrackerAt] = useState<number | null>(null)
  const [metrics, setMetrics] = useState({
    currentMtm: 0,
    maxMtm: 0,
    maxMtmTime: '--:--',
    minMtm: 0,
    minMtmTime: '--:--',
    maxDrawdown: 0,
  })
||||||| base
  const [metrics, setMetrics] = useState({
    currentMtm: 0,
    maxMtm: 0,
    maxMtmTime: '--:--',
    minMtm: 0,
    minMtmTime: '--:--',
    maxDrawdown: 0,
  })
=======
  // Null until a read succeeds, so a failed read reads -- and never a zero;
  // a Refresh that fails keeps the figures of the last read that worked.
  const [metrics, setMetrics] = useState<PnLMetrics | null>(null)
>>>>>>> theirs

  // Refs
  const chartContainerRef = useRef<HTMLDivElement>(null)
  const screenshotContainerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<Chart | null>(null)
  const pnlSeriesRef = useRef<SeriesApi | null>(null)
  const drawdownSeriesRef = useRef<SeriesApi | null>(null)
  // The last MTM drawn, which decides the colour of its value tag.
  const lastPnlRef = useRef<number | null>(null)
  // The amber mark at the current drawdown, made with the first data.
  const drawdownLineRef = useRef<PriceLine | null>(null)
  // Stable ref for formatCurrency: always holds the latest function without
  // being a useCallback/useEffect dependency. The chart price formatter reads
  // from this ref so it always uses the current broker format, while the chart
  // is built once and never rebuilt for a change of broker.
  const formatCurrencyRef = useRef(formatCurrency)
  useEffect(() => {
    formatCurrencyRef.current = formatCurrency
  }, [formatCurrency])

  // Apply the current theme, and the MTM curve's colours, to the live chart.
  // Reads the store rather than taking the theme as an argument, so the data
  // loader can call it without depending on the theme and refetching on a
  // theme switch.
  const applyLook = useCallback(() => {
    const chart = chartRef.current
    const pnlSeries = pnlSeriesRef.current
    if (!chart || !pnlSeries) return
    const { mode: m, appMode: a } = useThemeStore.getState()
    const look = chartLook(m, a, lastPnlRef.current)
    chart.setTheme(look.theme)
    pnlSeries.applyOptions(look.pnl)
  }, [])

  // Built once. The engine tracks its container's size itself, so there is no
  // resize listener, and a theme change is the effect below: the theme is read
  // here for the first paint only.
  // biome-ignore lint/correctness/useExhaustiveDependencies: theme excluded; handled by the re-theme effect
  useEffect(() => {
    const container = chartContainerRef.current
    if (!container) return

    const look = chartLook(mode, appMode, lastPnlRef.current)
    const chart = createChart(container, {
      // SUDARSHAN (v0.19.0 phone review L4): SUDARSHAN's corner mark, never the engine's own link.
      branding: CHART_BRANDING,
      theme: look.theme,
      ariaLabel: 'Intraday PnL curve and drawdown',
      // A read-only report: the keyboard belongs to the page, and the hover
      // zoom rail is chrome this chart does not need.
      shortcuts: false,
      timeNavigator: false,
    })
    const money = (price: number) => formatCurrencyRef.current(price)

    // PnL in the upper pane, split at break-even.
    const pnlSeries = chart.addSeries('baseline', {
      paneIndex: 0,
      priceScaleId: 'right',
      style: look.pnl,
      priceFormat: { type: 'custom', formatter: money },
    })
    pnlSeries.priceScale().setOptions({ marginTop: 0.1, marginBottom: 0.1 })

    // Drawdown in its own pane, under the curve it measures.
    const drawdownSeries = chart.addSeries('baseline', {
      paneIndex: 1,
      priceScaleId: 'right',
      style: DRAWDOWN_STYLE,
      priceFormat: { type: 'custom', formatter: money },
    })
    drawdownSeries.priceScale().setOptions({ marginTop: 0.1, marginBottom: 0.1 })

    // Adding the series creates the second pane; size them 3:1 now that it exists.
    chart.setPaneWeight(0, PNL_PANE_WEIGHT)
    chart.setPaneWeight(1, DRAWDOWN_PANE_WEIGHT)

    chartRef.current = chart
    pnlSeriesRef.current = pnlSeries
    drawdownSeriesRef.current = drawdownSeries

    return () => {
      chart.destroy()
      // `destroy` releases the engine's listeners; clearing the host is what
      // guarantees a remount starts on an empty div rather than stacking a
      // second canvas on the first.
      container.innerHTML = ''
      chartRef.current = null
      pnlSeriesRef.current = null
      drawdownSeriesRef.current = null
      drawdownLineRef.current = null
    }
    // react-doctor-disable-next-line react-doctor/exhaustive-deps -- the theme only seeds the first colours; the re-theme effect below applies mode and appMode in place, so rebuilding the chart for them would drop its data
  }, [])

  // Re-theme the chart in place. No rebuild and no refetch: the data is the
  // same whichever theme it is drawn in.
  // biome-ignore lint/correctness/useExhaustiveDependencies: applyLook reads the theme from the store; mode and appMode are the trigger
  useEffect(() => {
    applyLook()
  }, [mode, appMode, applyLook])

  // Load PnL data
  const loadPnLData = useCallback(async () => {
    setIsLoading(true)
    try {
      const csrfToken = await fetchCSRFToken()

      const response = await fetch('/pnltracker/api/pnl', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrfToken,
        },
        credentials: 'include',
      })

      if (!response.ok) throw new Error('Failed to fetch PnL data')

      const result = await response.json()

      if (result.status === 'success') {
        const data: PnLData = result.data

        // Update metrics
        // SUDARSHAN: and when, for the line that says where each figure comes from.
        setTrackerAt(Date.now())
        setMetrics({
          currentMtm: data.current_mtm,
          maxMtm: data.max_mtm,
          maxMtmTime: data.max_mtm_time || MISSING_TIME,
          minMtm: data.min_mtm,
          minMtmTime: data.min_mtm_time || MISSING_TIME,
          maxDrawdown: data.max_drawdown,
        })

        // Update chart. Milliseconds to seconds, still real UTC: see the
        // module docstring.
        if (pnlSeriesRef.current && data.pnl_series && Array.isArray(data.pnl_series)) {
          const pnlData = data.pnl_series
            .map((point) => ({ time: Math.floor(point.time / 1000), value: point.value }))
            .sort((a, b) => a.time - b.time)

          if (pnlData.length > 0) {
            pnlSeriesRef.current.setData(pnlData)
            lastPnlRef.current = pnlData[pnlData.length - 1].value
            // The value tag follows where the day now stands.
            applyLook()
          }
        }

        if (
          drawdownSeriesRef.current &&
          data.drawdown_series &&
          Array.isArray(data.drawdown_series)
        ) {
          const drawdownData = data.drawdown_series
            .map((point) => ({ time: Math.floor(point.time / 1000), value: point.value }))
            .sort((a, b) => a.time - b.time)

          if (drawdownData.length > 0) {
            drawdownSeriesRef.current.setData(drawdownData)
            // The current drawdown, marked in amber on its own axis.
            const now = drawdownData[drawdownData.length - 1].value
            const label = formatCurrencyRef.current(now)
            if (drawdownLineRef.current) {
              drawdownLineRef.current.setOptions({ price: now, label })
            } else if (chartRef.current) {
              drawdownLineRef.current = chartRef.current.addPriceLine(
                {
                  id: DRAWDOWN_LINE_ID,
                  price: now,
                  color: COLOR_DRAWDOWN,
                  lineWidth: 1,
                  dashed: true,
                  label,
                },
                1
              )
            }
          }
        }

        if (chartRef.current) {
          chartRef.current.fitContent()
        }
      } else {
        showToast.error(result.message || 'Failed to load PnL data', 'positions')
      }
    } catch (_error) {
      showToast.error('Failed to load PnL data. Please try again.', 'positions')
    } finally {
      setIsLoading(false)
    }
  }, [applyLook])

  // Take screenshot - html2canvas-pro supports oklch colors natively
  const takeScreenshot = async () => {
    if (!screenshotContainerRef.current) return

    setIsCapturing(true)

    // html2canvas-pro clones every canvas on the page and reads each one back
    // with getImageData, but builds those contexts without willReadFrequently,
    // so Chrome logs a performance warning per canvas on every capture. Opt the
    // clones in for the duration of the capture only.
    //
    // The isConnected guard is what makes this safe: html2canvas' clones are
    // detached when it asks for their context, while the live chart canvases are
    // in the document. Without the guard we would also flag the chart's own
    // context, which pins it to software rendering for the rest of the session.
    const originalGetContext = HTMLCanvasElement.prototype.getContext
    HTMLCanvasElement.prototype.getContext = function patchedGetContext(
      this: HTMLCanvasElement,
      contextId: string,
      options?: unknown
    ) {
      if (contextId === '2d' && !this.isConnected) {
        return originalGetContext.call(this, contextId, {
          ...(options as CanvasRenderingContext2DSettings),
          willReadFrequently: true,
        })
      }
      return originalGetContext.call(this, contextId, options as never)
    } as typeof HTMLCanvasElement.prototype.getContext

    try {
      // Match the page's own background instead of a hardcoded slate, so the
      // exported PNG does not sit on a colour the app never shows. Reading the
      // computed style also keeps it correct for any future theme.
      const pageBackground =
        getComputedStyle(document.body).backgroundColor || (mode === 'dark' ? '#1f2937' : '#ffffff')

      // The chart goes into the image as the engine's own export of itself,
      // not as html2canvas' copy of its canvases. html2canvas copies a canvas
      // by reading its pixels back, and the chart's canvases live for the whole
      // visit, so from the second capture on Chrome flags every one of them
      // for repeated readback. The engine's export is one fresh canvas per
      // capture, with the axes and the corner mark already in it.
      const chartHost = chartContainerRef.current
      const chartImage = chartRef.current?.takeScreenshot().toDataURL('image/png') ?? null

      const canvas = await html2canvas(screenshotContainerRef.current, {
        backgroundColor: pageBackground,
        scale: 2,
        logging: false,
        useCORS: true,
        ignoreElements: (element) =>
          chartImage !== null &&
          element instanceof HTMLCanvasElement &&
          chartHost?.contains(element) === true,
        onclone: (clonedDocument) => {
          if (chartImage === null) return
          const clonedHost = clonedDocument.querySelector('[data-pnl-chart]')
          if (!clonedHost) return
          const image = clonedDocument.createElement('img')
          image.src = chartImage
          image.alt = ''
          image.style.cssText = 'position:absolute;inset:0;width:100%;height:100%'
          clonedHost.appendChild(image)
        },
      })

      canvas.toBlob(
        (blob) => {
          if (!blob) return
          const url = URL.createObjectURL(blob)
          const link = document.createElement('a')
          const timestamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, -5)
          link.download = `PnL_Tracker_${timestamp}.png`
          link.href = url
          document.body.appendChild(link)
          link.click()
          document.body.removeChild(link)
          URL.revokeObjectURL(url)

          showToast.success('Screenshot saved successfully!', 'positions')
        },
        'image/png',
        1.0
      )
    } catch (_error) {
      showToast.error('Failed to capture screenshot', 'positions')
    } finally {
      // Always restore, including on the error path — a leaked prototype patch
      // would outlive this page and affect every canvas in the app.
      HTMLCanvasElement.prototype.getContext = originalGetContext
      setIsCapturing(false)
    }
  }

  // Load the day once the chart above exists to take it.
  useEffect(() => {
    loadPnLData()
  }, [loadPnLData])

<<<<<<< ours
  // SUDARSHAN: the live figure: the book's total P&L moved by ticks, or the
  // tracker's own figure when the book could not be read.
  const bookTotal = book
    ? book.positions.reduce((sum, position) => sum + (Number(position.pnl) || 0), 0)
    : null
  const currentMtm = bookTotal === null ? metrics.currentMtm : bookTotal + move.delta
  const mtmDirection = directionOf(currentMtm)
  const mtmLine = feedLine({
    now,
    marketOpen:
      held.length > 0
        ? anyOpen(held.map((position) => marketOpen(position.exchange)))
        : marketOpen('NSE'),
    lastTickAt: move.lastTickAt,
    lastUpdateAt: latest(move.lastTickAt, book?.at),
    ticksDue: held.length > 0,
    connected: feedUp && !feedPaused,
  })
  const mtmStale = (mtmLine.kind === 'delayed' || mtmLine.kind === 'connecting') && mtmLine.stale

||||||| base
=======
  const figure = (value: number | undefined) =>
    value === undefined ? MISSING : formatCurrency(value)

>>>>>>> theirs
  return (
    <div data-page-flush className="flex min-w-0 flex-col">
      <BookBand
        title="PnL Tracker"
        description="Monitor your intraday profit and loss"
        actionsClassName="max-md:ml-0 max-md:w-full"
        actions={
          <>
            <Button
              variant="secondary"
              className={cn(BAND_BUTTON, 'max-md:flex-1')}
              onClick={takeScreenshot}
              disabled={isCapturing}
            >
              {isCapturing ? (
                <>
                  <Spinner />
                  Capturing...
                </>
              ) : (
                <>
                  <Camera />
                  Screenshot
                </>
              )}
            </Button>
            <Button
              className={cn(BAND_BUTTON, 'max-md:flex-1')}
              onClick={loadPnLData}
              disabled={isLoading}
            >
              {isLoading ? (
                <>
                  <Spinner />
                  Loading...
                </>
              ) : (
                <>
                  <RefreshCw />
                  Refresh
                </>
              )}
            </Button>
          </>
        }
      />

      {/* Screenshot Container */}
<<<<<<< ours
      <div ref={screenshotContainerRef}>
        {/* Metrics Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
          {/* Current MTM */}
          {/* SUDARSHAN: live, with its status; greyed (sign and arrow kept) when stale. */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 text-sm font-medium text-muted-foreground">
                Current MTM
                {book && <LiveLine line={mtmLine} now={now} />}
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div
                className={cn(
                  'flex items-center gap-1.5 text-2xl font-bold font-mono',
                  mtmStale ? 'text-muted-foreground' : TREND_TEXT[mtmDirection]
                )}
                data-testid="current-mtm"
              >
                <TrendArrow direction={mtmDirection} className="size-3.5" />
                {formatCurrency(currentMtm)}
              </div>
              <div
                className={cn(
                  'text-sm',
                  mtmStale ? 'text-muted-foreground' : TREND_TEXT[mtmDirection]
                )}
              >
                {currentMtm >= 0 ? '+' : ''}
                {((currentMtm / 100000) * 100).toFixed(2)}%
              </div>
            </CardContent>
          </Card>

          {/* Max MTM */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium text-muted-foreground flex items-center gap-1">
                <TrendingUp className="h-4 w-4 text-green-500" />
                Max MTM
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold font-mono text-green-500">
                {formatCurrency(metrics.maxMtm)}
              </div>
              <div className="text-sm text-muted-foreground">at {metrics.maxMtmTime}</div>
            </CardContent>
          </Card>

          {/* Min MTM */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium text-muted-foreground flex items-center gap-1">
                <TrendingDown className="h-4 w-4 text-red-500" />
                Min MTM
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold font-mono text-red-500">
                {formatCurrency(metrics.minMtm)}
              </div>
              <div className="text-sm text-muted-foreground">at {metrics.minMtmTime}</div>
            </CardContent>
          </Card>

          {/* Max Drawdown */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium text-muted-foreground flex items-center gap-1">
                <AlertTriangle className="h-4 w-4 text-yellow-500" />
                Max Drawdown
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold font-mono text-yellow-500">
                {formatCurrency(Math.abs(metrics.maxDrawdown))}
              </div>
              <div className="text-sm text-muted-foreground">Peak to trough</div>
            </CardContent>
          </Card>
        </div>
||||||| base
      <div ref={screenshotContainerRef}>
        {/* Metrics Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
          {/* Current MTM */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium text-muted-foreground">
                Current MTM
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div
                className={`text-2xl font-bold font-mono ${metrics.currentMtm >= 0 ? 'text-green-500' : 'text-red-500'}`}
              >
                {formatCurrency(metrics.currentMtm)}
              </div>
              <div
                className={`text-sm ${metrics.currentMtm >= 0 ? 'text-green-500' : 'text-red-500'}`}
              >
                {metrics.currentMtm >= 0 ? '+' : ''}
                {((metrics.currentMtm / 100000) * 100).toFixed(2)}%
              </div>
            </CardContent>
          </Card>

          {/* Max MTM */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium text-muted-foreground flex items-center gap-1">
                <TrendingUp className="h-4 w-4 text-green-500" />
                Max MTM
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold font-mono text-green-500">
                {formatCurrency(metrics.maxMtm)}
              </div>
              <div className="text-sm text-muted-foreground">at {metrics.maxMtmTime}</div>
            </CardContent>
          </Card>

          {/* Min MTM */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium text-muted-foreground flex items-center gap-1">
                <TrendingDown className="h-4 w-4 text-red-500" />
                Min MTM
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold font-mono text-red-500">
                {formatCurrency(metrics.minMtm)}
              </div>
              <div className="text-sm text-muted-foreground">at {metrics.minMtmTime}</div>
            </CardContent>
          </Card>

          {/* Max Drawdown */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium text-muted-foreground flex items-center gap-1">
                <AlertTriangle className="h-4 w-4 text-yellow-500" />
                Max Drawdown
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold font-mono text-yellow-500">
                {formatCurrency(Math.abs(metrics.maxDrawdown))}
              </div>
              <div className="text-sm text-muted-foreground">Peak to trough</div>
            </CardContent>
          </Card>
        </div>
=======
      <div ref={screenshotContainerRef} className="bg-surface flex min-w-0 flex-col">
        {/* Metrics: Current MTM leads. Below 1024 it takes the first row, so
            the three after it have room for six-figure amounts. */}
        <StatStrip className="grid-cols-3 lg:grid-cols-[minmax(0,4fr)_repeat(3,minmax(0,3fr))]">
          <StatCell
            label="Current MTM"
            value={figure(metrics?.currentMtm)}
            tone={metrics ? signTone(metrics.currentMtm) : undefined}
            size="hero"
            className="col-span-3 lg:col-span-1"
            caption={
              metrics ? (
                <span className={cn('font-mono', signTone(metrics.currentMtm))}>
                  {metrics.currentMtm >= 0 ? '+' : ''}
                  {((metrics.currentMtm / 100000) * 100).toFixed(2)}%
                </span>
              ) : (
                MISSING
              )
            }
          />
          <StatCell
            label="Max MTM"
            size="trio"
            value={figure(metrics?.maxMtm)}
            tone="text-profit"
            caption={`at ${metrics?.maxMtmTime ?? MISSING_TIME}`}
          />
          <StatCell
            label="Min MTM"
            size="trio"
            value={figure(metrics?.minMtm)}
            tone="text-loss"
            caption={`at ${metrics?.minMtmTime ?? MISSING_TIME}`}
          />
          <StatCell
            label="Max Drawdown"
            size="trio"
            value={figure(metrics ? Math.abs(metrics.maxDrawdown) : undefined)}
            tone="text-warning"
            caption="Peak to trough"
          />
        </StatStrip>
>>>>>>> theirs

        {/* SUDARSHAN: where each figure comes from, in a trader's words. */}
        <p className="-mt-2 mb-4 text-xs text-muted-foreground" data-testid="mtm-sources">
          Current MTM is your open positions as the broker reports them, moving with every tick. Max
          MTM, Min MTM, Max Drawdown and the curve are worked out from today's trades and one-minute
          prices{trackerAt === null ? '' : `, as at ${istTime(trackerAt)}`}; Refresh brings them up
          to date.
        </p>

        {/* Chart Container */}
        <section aria-labelledby="pnl-curve-heading" className="flex min-w-0 flex-col">
          <div
            className={cn(
              'flex flex-wrap items-center justify-between gap-2 border-b border-line px-3 py-2 xl:px-4',
              RULE
            )}
          >
            <h2 id="pnl-curve-heading" className="text-sm leading-5 font-semibold">
              Intraday PnL Curve
            </h2>
            <div className="text-text-2 flex items-center gap-4 text-xs leading-4 max-md:text-sm">
              <span className="flex items-center gap-1.5">
                {/* Split swatch: the MTM curve is green above break-even, red below */}
                <span
                  aria-hidden="true"
                  className="inline-flex size-2.5 overflow-hidden rounded-full"
                >
                  <span className="bg-profit h-full w-1/2" />
                  <span className="bg-loss h-full w-1/2" />
                </span>
                MTM PnL
              </span>
              <span className="flex items-center gap-1.5">
                {/* The drawdown series' own colour, so the key matches the curve. */}
                <span
                  aria-hidden="true"
                  className="inline-block size-2.5 rounded-full"
                  style={{ backgroundColor: COLOR_DRAWDOWN }}
                />
                Drawdown
              </span>
            </div>
          </div>
          {/* The chart fills what the frame (--frame-h) leaves below the band
              and figures, never shorter than 420 from 768 up; 320 on a phone.
              Below 1024 the figures take two rows, so the chart gives up the second. */}
          <div
            ref={chartContainerRef}
            data-pnl-chart=""
            className="relative h-80 md:h-[max(420px,calc(100dvh-var(--frame-h)-301px))] lg:h-[max(420px,calc(100dvh-var(--frame-h)-208px))]"
          />
        </section>
      </div>

      {/* Loading Overlay */}
      {isLoading && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--scrim)]">
          <div className="bg-overlay border-line shadow-overlay flex items-center gap-3 rounded-xl border px-8 py-6">
            <Spinner size={20} />
            <span className="text-base">Loading PnL data...</span>
          </div>
        </div>
      )}
    </div>
  )
}
