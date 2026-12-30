// SUDARSHAN M4.19 (D17): the parts of the Order flow page above and below its chart: the instruments,
// the price and who is ahead in words, the views and timeframes, and the bar under the finger.
import { CircleAlert, Plus } from 'lucide-react'
import { cn } from '@/lib/utils'
import { TrendArrow } from '@/sudarshan/dashboard/Trend'
import { type DaySum, type FlowBar, TIMEFRAMES, type Timeframe } from './bars'
import type { Day } from './day'
import type { FlowView, Touched } from './flowChart'
import type { ListItem } from './types'
import {
  aheadWords,
  CHIP_STATE,
  minuteWords,
  nameOf,
  priceWords,
  secondWords,
  sideOf,
  signedWords,
  units,
} from './words'

const RING = 'outline-none focus-visible:ring-2 focus-visible:ring-ring'
/** Bought and sold are sides, blue and red-orange as everywhere, each with its word or its sign. */
const SIDE_INK = {
  buyers: 'text-[color:var(--buy-solid)]',
  sellers: 'text-[color:var(--sell-solid)]',
  even: 'text-foreground',
} as const
const ARROW = { buyers: 'up', sellers: 'down', even: 'flat' } as const

/** The instruments, one chip each, and the way to add or take out. */
export function Chips({
  items,
  chosen,
  onChoose,
  onEdit,
}: {
  items: readonly ListItem[]
  chosen: string
  onChoose(id: string): void
  onEdit(): void
}) {
  return (
    <fieldset className="flex min-w-0 shrink-0 gap-1.5 overflow-x-auto bg-card px-3 [scrollbar-width:none]">
      <legend className="sr-only">Instrument</legend>
      {items.map((item) => {
        const name = nameOf(item)
        const mark = CHIP_STATE[item.state]
        const on = item.id === chosen
        return (
          <button
            key={item.id}
            type="button"
            aria-pressed={on}
            onClick={() => onChoose(item.id)}
            className={cn('flex min-h-12 shrink-0 items-center rounded-full', RING)}
          >
            <span
              className={cn(
                'flex min-h-9 items-center gap-1 rounded-full border px-3 text-sm whitespace-nowrap',
                on
                  ? 'border-[color:var(--brand)] bg-[color:var(--brand)] font-bold text-white'
                  : 'border-input bg-card font-semibold text-[color:var(--text-secondary)]'
              )}
            >
              {name.title}
              {mark && (
                <span className="flex items-center gap-0.5 text-xs font-medium">
                  <CircleAlert aria-hidden="true" className="size-3.5" />
                  {mark}
                </span>
              )}
            </span>
          </button>
        )
      })}
      <button
        type="button"
        onClick={onEdit}
        className={cn('flex min-h-12 shrink-0 items-center rounded-full', RING)}
      >
        <span className="flex min-h-9 items-center gap-1 rounded-full border border-dashed border-input px-3 text-sm font-semibold whitespace-nowrap text-primary">
          <Plus aria-hidden="true" className="size-4" />
          Edit list
        </span>
      </button>
    </fieldset>
  )
}

/** The last price and when, and the day's delta in words. */
export function Figures({ day, sum }: { day: Day; sum: DaySum }) {
  const name = nameOf(day.instrument)
  const side = sideOf(sum.delta)
  const judged = sum.bought + sum.sold > 0
  return (
    <section
      aria-label="Now"
      className="flex shrink-0 flex-wrap items-start justify-between gap-x-3 bg-card px-3 pb-1"
    >
      <div className="flex min-w-0 flex-col">
        <span
          data-testid="flow-price"
          className="sd-display text-[1.75rem] leading-none font-semibold"
        >
          {day.last === null ? 'No price yet' : priceWords(day.last, day.instrument.tick)}
        </span>
        <span className="truncate text-xs font-medium text-[color:var(--text-tertiary)]">
          {name.detail}
          {day.at_ms !== null && ` · at ${secondWords(day.at_ms)}`}
        </span>
      </div>
      {judged && (
        <div className="flex min-w-0 flex-col items-end text-right max-[359px]:items-start max-[359px]:text-left">
          <span
            data-testid="flow-ahead"
            className={cn(
              'flex items-center gap-1 text-[0.9375rem] leading-tight font-bold',
              SIDE_INK[side]
            )}
          >
            <TrendArrow direction={ARROW[side]} className="size-2.5" />
            {aheadWords(sum.delta)}
          </span>
          <span className="text-xs font-medium text-[color:var(--text-secondary)]">
            Bought {units(sum.bought)} · Sold {units(sum.sold)}
          </span>
        </div>
      )}
    </section>
  )
}

const VIEWS: ReadonlyArray<{ id: FlowView; label: string }> = [
  { id: 'delta', label: 'Delta' },
  { id: 'footprint', label: 'Footprint' },
]

/** The two views, and the timeframes both are drawn in. */
export function Toolbar({
  view,
  minutes,
  onView,
  onMinutes,
}: {
  view: FlowView
  minutes: Timeframe
  onView(view: FlowView): void
  onMinutes(minutes: Timeframe): void
}) {
  return (
    <div className="flex shrink-0 flex-wrap items-center justify-between border-b bg-card px-2">
      <div role="tablist" aria-label="View" className="flex">
        {VIEWS.map(({ id, label }) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={view === id}
            onClick={() => onView(id)}
            className={cn('flex min-h-12 min-w-12 items-center px-0.5', RING)}
          >
            <span
              className={cn(
                'flex min-h-9 items-center rounded-[0.625rem] px-2.5 text-sm',
                view === id
                  ? 'bg-[color:var(--brand)] font-bold text-white'
                  : 'font-semibold text-[color:var(--text-secondary)]'
              )}
            >
              {label}
            </span>
          </button>
        ))}
      </div>
      <fieldset className="flex items-center">
        <legend className="sr-only">Minutes a bar</legend>
        {TIMEFRAMES.map((each) => (
          <button
            key={each}
            type="button"
            aria-pressed={minutes === each}
            aria-label={`${each} minute${each === 1 ? '' : 's'} a bar`}
            onClick={() => onMinutes(each)}
            className={cn(
              'min-h-12 min-w-12 rounded-[0.625rem] text-sm whitespace-nowrap',
              RING,
              minutes === each
                ? 'font-bold text-primary underline underline-offset-4'
                : 'font-semibold text-[color:var(--text-secondary)]'
            )}
          >
            {each}m
          </button>
        ))}
      </fieldset>
    </div>
  )
}

/** The prices of a drawn row: "25,035 to 25,039.9", or the one price it holds. */
export function rowWords(row: number, height: number, tick: number | null): string {
  const low = row * height
  const high = low + height - (tick ?? 0)
  const first = priceWords(low, tick)
  return tick !== null && height > tick ? `${first} to ${priceWords(high, tick)}` : first
}

/** One bar in figures: the one under the finger, else the newest. */
export function BarStrip({
  bars,
  touched,
  height,
  tick,
  forming,
  span,
}: {
  bars: readonly FlowBar[]
  touched: Touched | null
  /** A drawn row's height; null in a view without rows. */
  height: number | null
  tick: number | null
  forming: boolean
  span: number
}) {
  const found = touched ? bars.findIndex((bar) => bar.time === touched.time) : -1
  const at = found >= 0 ? found : bars.length - 1
  const bar = bars[at]
  if (!bar) return <div aria-hidden="true" className="h-10 shrink-0 bg-card" />
  const cvd = bars.slice(0, at + 1).reduce((sum, each) => sum + each.delta, 0)
  const row =
    found >= 0 && touched?.price !== null && touched !== null && height !== null
      ? Math.floor((touched.price + (tick ?? 0) / 2) / height)
      : null
  const cell = row === null ? undefined : bar.cells.find((each) => each[0] === row)
  return (
    <section
      aria-label={found >= 0 ? 'The bar you touched' : 'The newest bar'}
      data-testid="flow-bar"
      className="flex min-h-10 shrink-0 flex-col justify-center bg-card px-3 py-0.5 text-[0.8125rem] leading-tight font-medium"
    >
      <p className="flex flex-wrap items-baseline gap-x-2.5">
        <span className="text-[color:var(--text-secondary)]">
          {minuteWords(bar.time * 1000)} to {minuteWords((bar.time + span) * 1000)}
          {forming && at === bars.length - 1 ? ', forming' : ''}
        </span>
        <span className={cn('font-bold', SIDE_INK[sideOf(bar.delta)])}>
          Delta {signedWords(bar.delta)}
        </span>
        <span className="font-semibold">CVD {signedWords(cvd)}</span>
      </p>
      <p className="text-[color:var(--text-secondary)]">
        {cell && height !== null && row !== null ? (
          <>
            {rowWords(row, height, tick)}: sold {units(cell[1])}, bought {units(cell[2])}
          </>
        ) : (
          <>
            Sold {units(bar.sold)} · Bought {units(bar.bought)}
            {bar.unjudged > 0 && ` · Not judged ${units(bar.unjudged)}`}
          </>
        )}
      </p>
    </section>
  )
}
