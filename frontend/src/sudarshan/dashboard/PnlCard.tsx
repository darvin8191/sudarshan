import { AlertTriangle, Wallet } from 'lucide-react'
import { useMemo } from 'react'
import { Skeleton } from '@/components/ui/skeleton'
import { useMarketData } from '@/hooks/useMarketData'
import { cn } from '@/lib/utils'
import { istTime } from '@/sudarshan/books/time'
import { DayLine } from '@/sudarshan/journal/DayLine'
import { segmentOf } from '@/sudarshan/ticket/productPref'
import { directionOf, formatRupees, toNumber } from './format'
import { useNow } from './hooks'
import { LiveLine } from './LiveLine'
import {
  anyOpen,
  feedLine,
  latest,
  liveMove,
  type MarketOpen,
  openPositions,
  type PositionsSnapshot,
  positionRows,
} from './live'
import { type DayFacts, preOpenUntil } from './marketPhase'
import { PositionRows, type RowMask } from './PositionRows'
import { TREND_TEXT, TrendArrow } from './Trend'

/** The funds summary /auth/dashboard-data returns, figures as strings. */
export interface DashboardFunds {
  availablecash: string
  collateral: string
  m2munrealized: string
  m2mrealized: string
  utiliseddebits: string
  /** SUDARSHAN M3.1: beside zeros that are no balance, from midnight to 5:30 (fundsWords.ts). */
  service_closed?: boolean
}

/**
 * How much of the margin is in use, from the fields the funds call returns.
 *
 * With Upstox (the V3 funds mapping in broker/upstox/api/funds.py) the cash
 * available and the pledge available are both what is left after margin used,
 * and margin used counts cash and pledge alike, so the three together are all
 * the margin there is. A negative available (a shortfall) adds nothing to it,
 * which reads as 100% used. Null when there is nothing to measure against,
 * as outside the broker's funds hours, when every figure comes back zero.
 */
export function marginUse(
  funds: DashboardFunds
): { used: number; total: number; percent: number } | null {
  const used = Math.max(toNumber(funds.utiliseddebits) ?? 0, 0)
  const available = Math.max(toNumber(funds.availablecash) ?? 0, 0)
  const pledge = Math.max(toNumber(funds.collateral) ?? 0, 0)
  const total = used + available + pledge
  if (total <= 0) return null
  return { used, total, percent: (used / total) * 100 }
}

function percentLabel(percent: number): string {
  if (percent <= 0) return '0%'
  if (percent < 1) return '<1%'
  if (percent >= 100) return '100%'
  // 99.6% of the margin is not all of it: never round up to a full bar's label.
  return `${Math.min(99, Math.round(percent))}%`
}

interface PnlCardProps {
  funds: DashboardFunds | null
  loading: boolean
  /** The position book, read just before these funds; null when it could not be read. */
  positions?: PositionsSnapshot | null
  /** When the funds and the position book were last read. */
  syncedAt?: number | null
  /** The last re-read failed, so the figures shown are from the one before it. */
  syncFailed?: boolean
  /** Read the broker again now (SUDARSHAN D3: the failed read's Try again). */
  onRetry?: () => void
  /** What a family member's mask hides in the position rows (design 7). */
  mask?: RowMask
  marketOpen?: MarketOpen
  /**
   * SUDARSHAN N12.4: draw the day's recorded P&L (the journal's, from the owner's fills) under
   * the total. The owner's Live dashboard alone sets it; without it nothing is read.
   */
  dayLine?: boolean
  /** v0.25.0: the day's facts, so the card's line says the pre-open while it runs. */
  dayFacts?: DayFacts | null
  /**
   * SUDARSHAN M3.3 (v0.26.0): the owner's API key. Given, a position row opens that position's
   * own sheet over the dashboard (PositionRows.tsx); the owner's dashboard alone gives it.
   */
  apiKey?: string | null
}

const NOT_KNOWN: MarketOpen = () => null

/**
 * Today's P&L, live, then the funds available and the share of margin in use.
 *
 * The broker's own figures are the base: realised and unrealised as the funds
 * call reports them, re-read together with the position book after every order
 * event and every 45 seconds while a market is open. Between re-reads the
 * unrealised part moves on every tick of an open position, by what that
 * position has made or lost since the book was read (`liveMove`, priced by the
 * Positions page's own evaluator). Realised P&L moves only with a trade, and a
 * trade re-reads the broker. Funds and margin are as of the last re-read.
 */
export function PnlCard({
  funds,
  loading,
  positions = null,
  syncedAt = null,
  syncFailed = false,
  onRetry,
  mask,
  marketOpen = NOT_KNOWN,
  dayLine = false,
  dayFacts = null,
  apiKey,
}: PnlCardProps) {
  const held = useMemo(() => openPositions(positions?.positions ?? []), [positions])
  const symbols = useMemo(() => held.map(({ symbol, exchange }) => ({ symbol, exchange })), [held])
  const {
    data: prices,
    isAuthenticated,
    isPaused,
  } = useMarketData({ symbols, mode: 'LTP', enabled: symbols.length > 0 })
  const now = useNow()
  const move = liveMove(positions, prices)

  const realised = toNumber(funds?.m2mrealized) ?? 0
  const unrealised = (toNumber(funds?.m2munrealized) ?? 0) + move.delta
  const pnl = realised + unrealised
  const available = toNumber(funds?.availablecash) ?? 0
  const pledge = toNumber(funds?.collateral) ?? 0
  const margin = funds ? marginUse(funds) : null
  const showFigures = !loading && funds !== null
  const direction = directionOf(pnl)
  const line = feedLine({
    now,
    marketOpen:
      held.length > 0
        ? anyOpen(held.map((position) => marketOpen(position.exchange)))
        : marketOpen('NSE'),
    lastTickAt: move.lastTickAt,
    lastUpdateAt: latest(move.lastTickAt, syncedAt),
    ticksDue: held.length > 0,
    held: held.length > 0,
    connected: isAuthenticated && !isPaused,
    // v0.25.0 phone review L3: F&O has no pre-open. Only a held share says it, or nothing held,
    // where the card follows the cash market; F&O positions follow their own hours.
    preOpenUntil:
      held.length === 0 || held.some((position) => segmentOf(position.exchange) === 'cash')
        ? preOpenUntil(dayFacts, now)
        : null,
  })
  // Figures that ticks should be moving and are not: greyed, keeping sign and
  // arrow, so an old number never looks current. Realised P&L does not move
  // with prices, so it keeps its colour.
  const stale = (line.kind === 'delayed' || line.kind === 'connecting') && line.stale

  return (
    <section
      aria-labelledby="sd-pnl-title"
      aria-busy={loading || undefined}
      className="flex flex-col gap-1 rounded-[1.125rem] border bg-card px-4 py-3.5 shadow-[var(--shadow-card)]"
    >
      {/* The title keeps one line. The feed line sits beside it, its two parts on two lines
          there if they must, and goes under it when even its widest part has no room beside
          it (320 px with Larger text), never over it or outside the card. */}
      <div className="flex min-h-5 flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <h2
          id="sd-pnl-title"
          className="shrink-0 text-[0.84375rem] font-semibold whitespace-nowrap text-muted-foreground"
        >
          Today&apos;s P&amp;L
        </h2>
        {showFigures && (
          <LiveLine line={line} now={now} className="min-w-min grow basis-0 justify-end" />
        )}
      </div>

      {showFigures ? (
        <p
          className={cn(
            'flex items-center gap-2',
            stale ? 'text-muted-foreground' : TREND_TEXT[direction]
          )}
          data-testid="pnl-total"
        >
          <TrendArrow direction={direction} className="size-[0.9375rem]" />
          <span className="sd-display text-[2.625rem] leading-[1.05] font-bold">
            {formatRupees(pnl, { signed: true })}
          </span>
        </p>
      ) : (
        <Skeleton className="my-1 h-10 w-52" />
      )}

      {showFigures && (
        <p className="flex flex-wrap gap-x-3.5 gap-y-0.5 text-[0.8125rem] text-muted-foreground">
          <span>
            Realised{' '}
            <strong className={cn('font-bold', TREND_TEXT[directionOf(realised)])}>
              {formatRupees(realised, { signed: true })}
            </strong>
          </span>
          <span>
            Unrealised{' '}
            <strong
              className={cn(
                'font-bold',
                stale ? 'text-muted-foreground' : TREND_TEXT[directionOf(unrealised)]
              )}
              data-testid="pnl-unrealised"
            >
              {formatRupees(unrealised, { signed: true })}
            </strong>
          </span>
        </p>
      )}

      {/* SUDARSHAN N12.4 (M3.3): the day's path as the journal recorded it; its end moves with ticks. */}
      {showFigures && dayLine && (
        <DayLine
          cardPnl={pnl}
          ticking={line.kind === 'live'}
          at={latest(move.lastTickAt, syncedAt) ?? now}
          marketOpen={() =>
            held.length > 0
              ? anyOpen(held.map((position) => marketOpen(position.exchange)))
              : marketOpen('NSE')
          }
        />
      )}

      {showFigures && positions && held.length === 0 && (
        <p className="text-[0.78125rem] font-medium text-[color:var(--text-tertiary)]">
          No open positions
        </p>
      )}
      {/* SUDARSHAN M3.3 (D4): the open positions, live from the same ticks; on the owner's
          dashboard (v0.26.0) a row opens its position's sheet, which outlives a failed read. */}
      {showFigures && (positions || apiKey !== undefined) && (
        <PositionRows
          rows={positionRows(positions, prices)}
          readAt={syncedAt}
          mask={mask}
          sheet={
            apiKey === undefined
              ? undefined
              : { snapshot: positions, apiKey, marketOpen, refresh: () => onRetry?.() }
          }
        />
      )}

      {/* SUDARSHAN D3 (M3.1): a failed re-read keeps the last figures and says when they were read. */}
      {showFigures && syncFailed && (
        <div className="flex flex-wrap items-center gap-x-2 text-[0.78125rem] font-medium">
          <output className="flex items-start gap-1.5">
            <AlertTriangle
              aria-hidden="true"
              className="mt-px size-3.5 shrink-0 text-[color:var(--warning-text)]"
            />
            Could not read the broker{syncedAt ? ` · last read ${istTime(syncedAt)}` : ''}
          </output>
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="-my-2 inline-flex min-h-12 items-center rounded-lg px-2 font-semibold text-[color:var(--brand)] outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
            >
              Try again
            </button>
          )}
        </div>
      )}

      <div aria-hidden="true" className="my-2 h-px bg-[color:var(--divider)]" />

      <div className="flex items-center justify-between gap-3">
        <span className="flex items-center gap-2 text-sm font-medium text-muted-foreground">
          <Wallet aria-hidden="true" className="size-[1.125rem]" />
          Funds available
        </span>
        {showFigures ? (
          <span
            className={cn(
              'sd-display text-[1.375rem] leading-[1.1] font-semibold',
              available < 0 && TREND_TEXT.down
            )}
          >
            {formatRupees(available)}
          </span>
        ) : (
          <Skeleton className="h-6 w-28" />
        )}
      </div>

      {showFigures && pledge > 0 && (
        <div className="flex items-center justify-between gap-3 text-[0.8125rem] font-medium text-muted-foreground">
          <span>Collateral</span>
          <span className="font-semibold text-foreground">{formatRupees(pledge)}</span>
        </div>
      )}

      {showFigures && margin && (
        <div className="mt-0.5 flex flex-col gap-1">
          <p className="flex justify-between gap-3 text-[0.78125rem] font-medium text-muted-foreground">
            <span>
              Margin used {formatRupees(margin.used, { decimals: 0 })} of{' '}
              {formatRupees(margin.total, { decimals: 0 })}
            </span>
            <span className="font-semibold text-foreground">{percentLabel(margin.percent)}</span>
          </p>
          {/* The words above carry the figure; the bar only shows it. */}
          <div
            aria-hidden="true"
            data-testid="margin-bar"
            className="h-1.5 overflow-hidden rounded-full bg-[color:var(--surface-3)]"
          >
            <div
              className="h-full rounded-full bg-primary"
              style={{
                width: `${margin.percent > 0 ? Math.max(Math.min(margin.percent, 100), 1.5) : 0}%`,
              }}
            />
          </div>
        </div>
      )}

      {showFigures && !margin && (
        <p className="text-[0.78125rem] font-medium text-muted-foreground">No margin in use</p>
      )}

      {/* SUDARSHAN D3 (M3.1): funds, margin and realised P&L are as of the broker's last read. */}
      {showFigures && syncedAt !== null && !syncFailed && (
        <p className="mt-1 text-[0.75rem] font-medium text-[color:var(--text-tertiary)]">
          Broker read {istTime(syncedAt)}
        </p>
      )}
    </section>
  )
}
