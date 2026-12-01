/**
 * The parts of the full-screen combination chart (M4.13, N1.3) that are not the screen itself:
 * its words, the line's value now, the legs strip ("Trade the legs"), the chart's state, and the
 * page a link that cannot be read gets. `ComboChartPage.tsx` lays them out.
 */
import { Link } from 'react-router'
import type { SymbolData } from '@/lib/MarketDataManager'
import { type ChartStateView, chartStateCopy } from '@/lib/trading/chartState'
import { cn } from '@/lib/utils'
import {
  type Direction,
  formatAmount,
  formatPercent,
  formatPrice,
} from '@/sudarshan/dashboard/format'
import { type FeedLine, feedLine, STALE_MS } from '@/sudarshan/dashboard/live'
import { TREND_TEXT, TrendArrow } from '@/sudarshan/dashboard/Trend'
import type { FeedState } from '@/sudarshan/live/useFrameLines'
import { chainLinkOf } from '@/sudarshan/options/words'
import { type Combination, type ComboLeg, contractOf, factors, lineWords } from './combination'

export const NOT_TRADABLE_LINE =
  "Not tradable: this chart adds up the legs' prices. Trade the legs from their sheet."
export const CARRY_HELP =
  'A leg with no trade in a candle carries its last price from earlier today.'

const SHORT_DAY = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'UTC',
  day: 'numeric',
  month: 'short',
})

export const positive = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : null

/**
 * "25,900 CE · 2 Dec", "FUT · 30 Dec": a leg in the strip, its underlying in the title above. When
 * every leg shares one expiry the title carries it, and `expiry` false leaves it out: "25,900 CE".
 */
export function legWords(leg: ComboLeg, expiry = true): string {
  const contract = contractOf(leg.symbol)
  if (contract.expiry === null) return leg.symbol
  if (!expiry)
    return contract.strike === null
      ? 'FUT'
      : `${formatAmount(contract.strike, 0)} ${contract.right}`
  const day = SHORT_DAY.format(Date.parse(`${contract.expiry}T12:00:00Z`))
  const what =
    contract.strike === null ? 'FUT' : `${formatAmount(contract.strike, 0)} ${contract.right}`
  return `${what} · ${day}`
}

/** The line's value now and its change on the day, from each leg's tick and previous close. */
export function comboNow(combination: Combination, lines: ReadonlyArray<SymbolData | undefined>) {
  const by = factors(combination)
  let value = 0
  let before = 0
  let known = true
  lines.forEach((line, i) => {
    const ltp = positive(line?.data.ltp)
    const previous = positive(line?.data.prev_close) ?? positive(line?.data.close)
    if (ltp === null || previous === null) known = false
    else {
      value += by[i] * ltp
      before += by[i] * previous
    }
  })
  if (!known || lines.length !== by.length) return null
  const round = (x: number) => Math.round(x * 100) / 100
  return {
    value: round(value),
    change: round(value - before),
    percent: before > 0 ? ((value - before) / before) * 100 : null,
  }
}

/** A link that cannot be read: the sentence, and the way to where combinations open from. */
/**
 * Where the legs' figures stand (rule 7): "Real-time" only while every leg ticks, so the quietest
 * leg sets the line, and a leg that has gone quiet while the connection is up is named with the
 * moment of its last tick (null when it has none yet).
 */
export function legsLine({
  combination,
  lines,
  now,
  marketOpen,
  feed,
}: {
  combination: Combination
  lines: ReadonlyArray<SymbolData | undefined>
  now: number
  marketOpen: boolean | null
  feed: FeedState
}): { line: FeedLine; quiet: { leg: ComboLeg; since: number } | null } {
  const ticks = lines.map((each) =>
    each?.updateSource === 'websocket' ? (each.lastUpdate ?? null) : null
  )
  const oldest = (times: Array<number | null>) =>
    times.length === 0 || times.some((time) => time === null)
      ? null
      : Math.min(...(times as number[]))
  const line = feedLine({
    now,
    marketOpen,
    lastTickAt: oldest(ticks),
    lastUpdateAt: oldest(lines.map((each) => each?.lastUpdate ?? null)),
    connected: feed.connected,
    polling: feed.fallback,
  })
  if (line.kind !== 'delayed' || !feed.connected) return { line, quiet: null }
  const at = ticks.findIndex((time) => time !== null && now - time > STALE_MS)
  const leg = combination.legs[at]
  return { line, quiet: leg && ticks[at] !== null ? { leg, since: ticks[at] as number } : null }
}

export function Unreadable({ sentence, legs }: { sentence: string; legs: string | null }) {
  const first = (legs ?? '').split(',')[0]?.split('*')[0]?.split(':') ?? []
  const back = (first.length === 2 && chainLinkOf(first[1], first[0])) || '/options'
  return (
    <main className="flex min-h-dvh flex-col items-start gap-3 bg-[color:var(--bg-canvas)] p-4">
      <h1 className="sd-display text-xl font-bold">Combination chart</h1>
      <p role="alert" className="text-sm font-semibold">
        {sentence} Open a combination from the Options page.
      </p>
      <Link
        to={back}
        className="inline-flex min-h-12 items-center rounded-[0.875rem] bg-primary px-4 text-[0.9375rem] font-semibold text-primary-foreground"
      >
        Back to Options
      </Link>
    </main>
  )
}

export type ComboFigures = NonNullable<ReturnType<typeof comboNow>>

/** The line's value now, with its change on the day; muted while its legs are not ticking. */
export function ComboValue({
  combination,
  figures,
  direction,
  live,
  compact,
}: {
  combination: Combination
  figures: ComboFigures | null
  direction: Direction
  live: boolean
  /** The phone on its side: one 48 dp strip, the words kept for screen readers. */
  compact: boolean
}) {
  return (
    <p
      className={cn('flex min-w-0 items-baseline gap-x-2', !compact && 'flex-wrap')}
      data-combo-value="true"
    >
      <span
        className={cn(
          'text-xs font-semibold text-[color:var(--text-secondary)]',
          compact && 'sr-only'
        )}
      >
        {lineWords(combination)}
      </span>
      <span
        className={cn(
          'sd-display leading-tight font-bold whitespace-nowrap',
          compact ? 'text-base' : 'text-[1.375rem]',
          !live && 'text-muted-foreground'
        )}
      >
        {figures === null ? '—' : formatPrice(figures.value)}
      </span>
      {figures !== null && (
        <span
          className={cn(
            'inline-flex items-center gap-1 text-sm font-bold whitespace-nowrap',
            live ? TREND_TEXT[direction] : 'text-muted-foreground'
          )}
        >
          <TrendArrow direction={direction} className="size-2.5" />
          {direction === 'down' ? '−' : direction === 'up' ? '+' : ''}
          {formatAmount(Math.abs(figures.change))}
          {figures.percent !== null && ` (${formatPercent(figures.percent, 1)})`}
        </span>
      )}
    </p>
  )
}

/** Whether a combination's legs differ in expiry (a calendar): each leg then names its own. */
export const mixedExpiries = (combination: Combination) =>
  new Set(combination.legs.map((leg) => contractOf(leg.symbol).expiry)).size > 1

/** Each leg with its side, ratio and price; a tap opens its strike sheet ("Trade the legs"). */
export function LegsStrip({
  combination,
  lines,
  onTrade,
}: {
  combination: Combination
  lines: ReadonlyArray<SymbolData | undefined>
  onTrade: (leg: ComboLeg) => void
}) {
  const expiry = mixedExpiries(combination)
  // Two to a row, so every leg is in view at 360 px and nothing scrolls sideways.
  return (
    <ul aria-label="Trade the legs" className="grid grid-cols-2 gap-2">
      {combination.legs.map((leg, i) => {
        const ltp = positive(lines[i]?.data.ltp)
        const side = leg.side === 1 ? 'Buy' : 'Sell'
        const words = legWords(leg, expiry)
        return (
          <li key={leg.symbol} className="min-w-0">
            <button
              type="button"
              onClick={() => onTrade(leg)}
              aria-label={`Trade ${legWords(leg)}: ${side.toLowerCase()} ${leg.ratio} in the combination${ltp === null ? '' : `, at ${formatPrice(ltp)}`}`}
              className="flex min-h-12 w-full flex-col items-start justify-center rounded-[0.875rem] border border-input bg-card px-3 py-1 text-left outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
            >
              <span className="text-sm font-bold">
                <span
                  className={
                    leg.side === 1
                      ? 'text-[color:var(--buy-solid)]'
                      : 'text-[color:var(--sell-solid)]'
                  }
                >
                  {side} {leg.ratio} ×
                </span>{' '}
                {words}
              </span>
              <span className="text-xs font-semibold text-[color:var(--text-secondary)]">
                {ltp === null ? 'no price yet' : formatPrice(ltp)}
              </span>
            </button>
          </li>
        )
      })}
    </ul>
  )
}

/** Loading, no candles, or failed, over the chart, with Try again. */
export function ChartOverlay({
  load,
  onRetry,
}: {
  load: ChartStateView | null
  onRetry: () => void
}) {
  const copy = load && load.kind !== 'ready' ? chartStateCopy(load) : null
  if (!copy || !load) return null
  if (load.kind === 'loading')
    return (
      <p
        role={copy.role}
        className="pointer-events-none absolute inset-0 flex items-center justify-center text-xs font-medium text-muted-foreground"
      >
        {copy.title}
      </p>
    )
  return (
    <div
      role={copy.role}
      data-chart-state={load.kind}
      className="absolute inset-0 flex flex-col items-center justify-center gap-1 bg-card/90 p-3 text-center"
    >
      <p className="text-sm font-semibold">{copy.title}</p>
      <p className="text-xs leading-relaxed text-muted-foreground">{copy.text}</p>
      <button
        type="button"
        onClick={onRetry}
        className="inline-flex min-h-12 items-center rounded-full px-4 text-sm font-semibold text-primary outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
      >
        Try again
      </button>
    </div>
  )
}
