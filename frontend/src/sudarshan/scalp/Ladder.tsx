/**
 * The strikes at the money and either side of it (D22): CE at the left, PE at the right, each with
 * its last price, its change on the day and the gap between its bid and ask. A tap picks what
 * that side's Buy button buys; the picked one carries a tick, a ring and its pressed state, never
 * a colour alone. A price that is not current is grey with a clock.
 */
import { Check, Clock } from 'lucide-react'
import { cn } from '@/lib/utils'
import { directionOf, formatPercent, formatPrice } from '@/sudarshan/dashboard/format'
import { TREND_TEXT, TrendArrow } from '@/sudarshan/dashboard/Trend'
import type { LegView } from '@/sudarshan/options/model'
import { strikeWords } from '@/sudarshan/options/words'
import type { PressLock } from './press'
import type { PriceState, Side } from './rules'
import { strikeName } from './words'

export interface LadderSide {
  leg: LegView
  price: PriceState
}
export interface LadderRow {
  strike: number
  atm: boolean
  ce: LadderSide | null
  pe: LadderSide | null
}

const COLUMNS = 'grid grid-cols-[minmax(0,1fr)_3.75rem_minmax(0,1fr)] gap-1'

function Dash({ words }: { words: string }) {
  return (
    <>
      <span aria-hidden="true">&mdash;</span>
      <span className="sr-only">{words}</span>
    </>
  )
}

function Cell({
  side,
  strike,
  shown,
  picked,
  press,
  onPick,
}: {
  side: Side
  strike: number
  shown: LadderSide | null
  picked: boolean
  press: PressLock
  onPick: (side: Side, strike: number) => void
}) {
  if (shown === null)
    return (
      <span className="flex min-h-12 items-center justify-center rounded-[0.75rem] text-sm text-[color:var(--text-tertiary)]">
        <Dash words={`${strikeName(strike, side)} is not listed`} />
      </span>
    )
  const { leg, price } = shown
  const quiet = price.kind !== 'ok'
  const spread =
    leg.bid !== null && leg.ask !== null && leg.bid > 0 && leg.ask >= leg.bid
      ? leg.ask - leg.bid
      : null
  const name = `${side}:${strike}`
  return (
    <button
      type="button"
      data-cell={name}
      data-price={price.kind}
      aria-pressed={picked}
      onPointerDown={(event) => press.land(name, strike, event)}
      onClick={() => onPick(side, press.take(name, strike).value)}
      className={cn(
        'relative flex min-h-12 min-w-0 flex-wrap content-center items-center justify-between gap-x-1 rounded-[0.75rem] border px-2 py-1 text-left tabular-nums outline-none focus-visible:ring-2 focus-visible:ring-ring',
        picked
          ? 'border-primary bg-[color:var(--primary-tint)] ring-1 ring-primary ring-inset'
          : 'border-[color:var(--border-subtle)] bg-card'
      )}
    >
      <span className="sr-only">{strikeName(strike, side)}, last </span>
      <span className="flex flex-col leading-tight">
        <span
          className={cn(
            'inline-flex items-center gap-1 text-[1.0625rem] font-bold whitespace-nowrap',
            quiet && 'text-[color:var(--stale)]'
          )}
        >
          {leg.ltp === null ? <Dash words="no price yet" /> : formatPrice(leg.ltp, 2)}
          {price.kind === 'old' && <Clock aria-hidden="true" className="size-3 shrink-0" />}
        </span>
        <Change leg={leg} quiet={quiet} />
      </span>
      <span className="flex flex-col text-[0.71875rem] leading-tight font-medium whitespace-nowrap text-[color:var(--text-secondary)]">
        <span className="sr-only">, </span>
        <span>spread</span>
        <span className="font-semibold">
          {spread === null ? <Dash words="not known" /> : formatPrice(spread, 2)}
        </span>
      </span>
      {picked && (
        <Check
          aria-hidden="true"
          className="-top-1 -right-1 absolute size-4 rounded-full bg-primary p-0.5 text-primary-foreground"
        />
      )}
    </button>
  )
}

function Change({ leg, quiet }: { leg: LegView; quiet: boolean }) {
  if (leg.changePct === null) return null
  const direction = directionOf(leg.changePct, 1)
  return (
    <span
      className={cn(
        'inline-flex items-center gap-0.5 text-xs font-semibold whitespace-nowrap',
        quiet ? 'text-[color:var(--stale)]' : TREND_TEXT[direction]
      )}
    >
      <TrendArrow direction={direction} className="size-2" />
      {formatPercent(leg.changePct, 1)}
    </span>
  )
}

export function Ladder({
  rows,
  picked,
  press,
  onPick,
}: {
  rows: readonly LadderRow[]
  /** The strike each side's Buy button names. */
  picked: Record<Side, number | null>
  press: PressLock
  onPick: (side: Side, strike: number) => void
}) {
  return (
    <section aria-label="Strikes" className="flex flex-col gap-1">
      <div
        aria-hidden="true"
        className={cn(COLUMNS, 'text-xs font-bold text-[color:var(--text-secondary)]')}
      >
        <span className="px-2">CE</span>
        <span className="text-center">Strike</span>
        <span className="px-2">PE</span>
      </div>
      {rows.map((row) => {
        const cell = (side: Side) => (
          <Cell
            side={side}
            strike={row.strike}
            shown={row[side]}
            picked={picked[side] === row.strike}
            press={press}
            onPick={onPick}
          />
        )
        return (
          <div key={row.strike} data-strike={row.strike} className={COLUMNS}>
            {cell('ce')}
            <Strike strike={row.strike} atm={row.atm} />
            {cell('pe')}
          </div>
        )
      })}
    </section>
  )
}

function Strike({ strike, atm }: { strike: number; atm: boolean }) {
  return (
    <span
      className={cn(
        'flex min-h-12 flex-col items-center justify-center text-[0.9375rem] leading-tight tabular-nums',
        atm ? 'font-bold' : 'font-semibold text-[color:var(--text-secondary)]'
      )}
    >
      {strikeWords(strike)}
      {atm && (
        <span className="mt-0.5 rounded bg-[color:var(--surface-2)] px-1.5 text-[0.6875rem] font-bold tracking-wide text-foreground">
          ATM
        </span>
      )}
    </span>
  )
}
