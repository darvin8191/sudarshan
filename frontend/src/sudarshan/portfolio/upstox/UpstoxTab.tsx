// SUDARSHAN M7.1-M7.4, M7.15: the Upstox tab, read-only. Holdings, Positions, Funds, Allocation,
// Performance and History, each
// read by the service from Upstox on the Analytics Token and moved only by ticks between reads.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { FlaskConical, LoaderCircle, RefreshCw, TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { useThemeStore } from '@/stores/themeStore'
import { useMarketOpen } from '@/sudarshan/dashboard/hooks'
import {
  CALENDAR_LOADING,
  type MarketCalendar,
  MarketCalendarSource,
  useIstDay,
} from '@/sudarshan/dashboard/MarketCalendar'
import { PortfolioError, portfolioCall, problemOf } from '../api'
import { Segments, UPSTOX_LABELS } from '../StubViews'
import { SECONDARY } from '../sheets/TabFields'
import { PORTFOLIO_KEY } from '../tab/ActivityTab'
import { TAX_KEY } from '../tax/keys'
import type { UpstoxAllocation } from '../types'
import { UPSTOX_VIEWS, type UpstoxView } from '../usePortfolioOverlay'
import { AllocationView } from './AllocationView'
import { FundsView } from './FundsView'
import { HistoryView } from './HistoryView'
import { HoldingsView } from './HoldingsView'
import { PerformanceView } from './PerformanceView'
import { PositionsView } from './PositionsView'
import { CARD } from './parts'
import { PnlView, TradesView } from './ReportsView'
import { type BookView, useUpstoxBook, useUpstoxFunds } from './useUpstoxBook'
import { useUpstoxLive } from './useUpstoxLive'

export const ANALYZE_WORDS = 'Your real Upstox account. Analyze-mode orders are not in it.'

function Waiting() {
  return (
    <p
      className="flex items-center justify-center gap-2 py-8 text-sm text-[color:var(--text-secondary)]"
      aria-live="polite"
    >
      <LoaderCircle aria-hidden="true" className="size-4 animate-spin" />
      Reading your Upstox account
    </p>
  )
}

function Failed({ error, retry }: { error: unknown; retry: () => void }) {
  return (
    <div
      className={`${CARD} flex flex-col items-center gap-3 px-6 py-8 text-center`}
      aria-live="polite"
    >
      <TriangleAlert aria-hidden="true" className="size-6 text-[color:var(--text-secondary)]" />
      <p className="text-base font-bold">{problemOf(error).message}</p>
      <button type="button" className={SECONDARY} onClick={retry}>
        <RefreshCw aria-hidden="true" className="size-4" />
        Try again
      </button>
    </div>
  )
}

function BookPart({
  view,
  marketOpen,
  anyOpen,
}: {
  view: BookView
  marketOpen: (exchange: string) => boolean | null
  anyOpen: () => boolean | null
}) {
  const query = useUpstoxBook(view, anyOpen)
  const funds = useUpstoxFunds(view === 'holdings', anyOpen)
  const book = query.data
  const live = useUpstoxLive({
    holdings: book?.holdings?.data ?? [],
    positions: book?.positions?.data ?? [],
    marketOpen,
    enabled: view === 'holdings' || view === 'positions',
  })
  if (query.isPending) return <Waiting />
  if (query.isError && !book) return <Failed error={query.error} retry={() => query.refetch()} />
  if (!book) return <Waiting />
  return (
    <>
      {query.isError && (
        <p
          aria-live="polite"
          className="mb-3 rounded-[0.875rem] border border-[color:var(--warning-text)] bg-[color:var(--gold-tint)] px-3 py-2 text-sm font-medium text-[color:var(--warning-text)]"
        >
          {problemOf(query.error).message}
        </p>
      )}
      {view === 'holdings' && <HoldingsView part={book.holdings} live={live} funds={funds} />}
      {view === 'positions' && (
        <PositionsView positions={book.positions} mtf={book.mtf} live={live} />
      )}
      {view === 'funds' && <FundsView part={book.funds} />}
    </>
  )
}

/** One of the service's own answers for the Upstox tab, read when the view opens. */
function useUpstoxAnswer<Op extends 'upstox_allocation' | 'upstox_performance'>(
  op: Op,
  key: readonly unknown[],
  enabled = true
) {
  return useQuery({
    queryKey: [...PORTFOLIO_KEY, op, ...key],
    queryFn: async () => {
      const result = await portfolioCall(op)
      if (!result.enabled) {
        throw new PortfolioError({ code: 'unavailable', message: result.message, entryId: null })
      }
      return result.data
    },
    retry: false,
    refetchOnWindowFocus: false,
    enabled,
  })
}

/**
 * M7.15: Allocation and Performance. Both stand on the holdings the Holdings view reads (the
 * same query, the same re-sync and the same ticks), so their value is real-time while ticks
 * arrive; the classes and the return are the service's own answers.
 */
function ParityPart({
  view,
  marketOpen,
  anyOpen,
}: {
  view: 'allocation' | 'performance'
  marketOpen: (exchange: string) => boolean | null
  anyOpen: () => boolean | null
}) {
  const query = useUpstoxBook('holdings', anyOpen)
  const part = query.data?.holdings
  const live = useUpstoxLive({
    holdings: part?.data ?? [],
    positions: [],
    marketOpen,
  })
  // The classes are asked again when the set of holdings changes: a share bought since is
  // classified by the service, not left to look unclassified.
  const held = (part?.data ?? [])
    .map((row) => row.instrument_key)
    .sort()
    .join(',')
  const client = useQueryClient()
  const classes = useUpstoxAnswer('upstox_allocation', [held], view === 'allocation' && !!part)
  const report = useUpstoxAnswer('upstox_performance', [], view === 'performance')
  // N8.2: the closing records for the value line, the History view's own read (one cache).
  const records = useUpstoxHistory(view === 'performance')
  if (view === 'performance') {
    if (report.isPending) return <Waiting />
    if (report.isError) return <Failed error={report.error} retry={() => report.refetch()} />
    return (
      <PerformanceView
        report={report.data}
        part={part}
        live={live}
        records={records.data ?? (records.isError ? 'unread' : 'reading')}
      />
    )
  }
  if (query.isPending) return <Waiting />
  if (query.isError && !part) return <Failed error={query.error} retry={() => query.refetch()} />
  return (
    <>
      {classes.isError && (
        <div className="mb-3">
          <Failed error={classes.error} retry={() => classes.refetch()} />
        </div>
      )}
      <AllocationView
        part={part}
        allocation={classes.data}
        reading={classes.isPending}
        live={live}
        // N8.1: what was saved moves the bars at once; the service's own answer follows.
        onClassified={(saved) => {
          client.setQueryData<UpstoxAllocation>(
            [...PORTFOLIO_KEY, 'upstox_allocation', held],
            (was) =>
              was && {
                ...was,
                classes: [
                  ...was.classes.filter((c) => c.instrument_key !== saved.instrument_key),
                  saved,
                ],
              }
          )
          void classes.refetch()
          // An ETF's tag changes the tax paper, whichever year is opened next.
          if (saved.etf) void client.invalidateQueries({ queryKey: TAX_KEY })
        }}
      />
    </>
  )
}

/** The closing records, read once when a view that shows them opens; never on a timer. */
function useUpstoxHistory(enabled = true) {
  return useQuery({
    queryKey: [...PORTFOLIO_KEY, 'upstox-history'],
    queryFn: async () => {
      const result = await portfolioCall('upstox_history')
      if (!result.enabled) {
        throw new PortfolioError({ code: 'unavailable', message: result.message, entryId: null })
      }
      return result.data
    },
    retry: false,
    refetchOnWindowFocus: false,
    enabled,
  })
}

function HistoryPart() {
  const query = useUpstoxHistory()
  if (query.isPending) return <Waiting />
  if (query.isError) return <Failed error={query.error} retry={() => query.refetch()} />
  return <HistoryView history={query.data} />
}

export function UpstoxTab({
  view,
  onView,
}: {
  view: UpstoxView
  onView: (view: UpstoxView) => void
}) {
  const analyzer = useThemeStore((s) => s.appMode) === 'analyzer'
  const [market, setMarket] = useState<MarketCalendar>(CALENDAR_LOADING)
  const day = useIstDay()
  const { isOpen, anyOpen } = useMarketOpen(market)
  return (
    <div className="flex flex-col gap-3">
      <MarketCalendarSource key={day} onChange={setMarket} />
      <Segments views={UPSTOX_VIEWS} labels={UPSTOX_LABELS} value={view} onChange={onView} />
      {analyzer && (
        <p className="flex items-center gap-2 rounded-[0.875rem] border border-[color:var(--sandbox-border)] bg-[color:var(--sandbox-tint)] px-3 py-2 text-sm font-medium text-[color:var(--sandbox-ink)]">
          <FlaskConical aria-hidden="true" className="size-4 shrink-0" />
          {ANALYZE_WORDS}
        </p>
      )}
      {view === 'history' ? (
        <HistoryPart />
      ) : view === 'trades' ? (
        <TradesView />
      ) : view === 'pnl' ? (
        <PnlView />
      ) : view === 'allocation' || view === 'performance' ? (
        <ParityPart key={view} view={view} marketOpen={isOpen} anyOpen={anyOpen} />
      ) : (
        <BookPart key={view} view={view} marketOpen={isOpen} anyOpen={anyOpen} />
      )}
    </div>
  )
}
