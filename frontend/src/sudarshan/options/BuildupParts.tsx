/**
 * The parts the build-up board's two views share (M11.11): the state written in words with its two
 * arrows, a signed change, and the chips that count and filter. A state is words first; the arrows
 * and the tint only repeat them.
 */
import { cn } from '@/lib/utils'
import { directionOf, formatPercent } from '@/sudarshan/dashboard/format'
import { TREND_TEXT, TrendArrow } from '@/sudarshan/dashboard/Trend'
import { type BuildupState, type Filter, NAMED, STATE_HELP, STATE_WORDS } from './buildup'
import { STEPS, TODAY_SO_FAR } from './buildupWords'
import type { BuildUp } from './model'

/** Each state's ink on its tint. The words carry the state; the colour only repeats them. */
const TINT: Record<BuildUp, string> = {
  long_buildup: 'bg-[color:var(--up-tint)] text-[color:var(--up)]',
  short_buildup: 'bg-[color:var(--down-tint)] text-[color:var(--down)]',
  short_covering: 'bg-[color:var(--brand-tint)] text-[color:var(--info)]',
  long_unwinding: 'bg-[color:var(--gold-tint)] text-[color:var(--warning-text)]',
}

/** Which way the price and the open interest moved in each state. */
const MOVES: Record<BuildUp, readonly ['up' | 'down', 'up' | 'down']> = {
  long_buildup: ['up', 'up'],
  short_buildup: ['down', 'up'],
  short_covering: ['up', 'down'],
  long_unwinding: ['down', 'down'],
}

export const filterOf = (text: string | null): Filter =>
  NAMED.find((each) => each === text) ?? ('all' as const)

export const dash = (
  <>
    <span aria-hidden="true">&mdash;</span>
    <span className="sr-only">not available</span>
  </>
)

/**
 * The state as words, with the two arrows (price, then open interest) in front of them. An unknown
 * state says `noFigure` (which record had no figure) when the board measures from a record.
 */
export function StateTag({ state, noFigure }: { state: BuildupState; noFigure: string | null }) {
  if (state === 'unknown')
    return noFigure ? (
      <span data-buildup="unknown" className="text-xs font-semibold text-muted-foreground">
        {noFigure}
      </span>
    ) : null
  if (state === 'none')
    return (
      <span
        data-buildup="none"
        className="inline-flex items-center rounded-full border border-[color:var(--border-subtle)] px-2 py-0.5 text-xs font-semibold text-[color:var(--text-secondary)]"
      >
        {STATE_WORDS.none}
      </span>
    )
  const [price, oi] = MOVES[state]
  return (
    <span
      data-buildup={state}
      className={cn(
        'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-bold',
        TINT[state]
      )}
    >
      <TrendArrow direction={price} className="size-2" />
      <TrendArrow direction={oi} className="size-2" />
      {STATE_WORDS[state]}
      <span className="sr-only">
        : price {price}, open interest {oi}
      </span>
    </span>
  )
}

/** What the board's info button opens: the four states, when one is named, and how the list is sorted. */
export function StatesHelp({ id, futures }: { id: string; futures: boolean }) {
  return (
    <ul
      id={id}
      aria-label="What the states mean"
      className="flex flex-col gap-1 rounded-[0.875rem] border border-[color:var(--border-subtle)] bg-card px-3 py-2 text-sm text-[color:var(--text-secondary)]"
    >
      {NAMED.map((state) => (
        <li key={state}>{STATE_HELP[state]}</li>
      ))}
      <li>
        {futures
          ? "A state is named once the price has moved 0.1% from the previous close and open interest 1% from the last session's record; a future that record has no figure for shows none. "
          : "A state is named once the price has moved 0.1% and open interest 1% from the last session's close, as Upstox's chain gives it. "}
        {TODAY_SO_FAR}
      </li>
      <li>{STEPS}</li>
      <li>
        The largest OI change is first. The list is sorted again every few seconds, never while a
        finger is on it.
      </li>
    </ul>
  )
}

export function Change({ value, decimals }: { value: number | null; decimals: number }) {
  if (value === null) return null
  const direction = directionOf(value, decimals)
  return (
    <span className={cn('inline-flex items-center gap-0.5 font-bold', TREND_TEXT[direction])}>
      <TrendArrow direction={direction} className="size-2" />
      {formatPercent(value, decimals)}
    </span>
  )
}

const CHIP =
  'inline-flex min-h-12 shrink-0 items-center gap-1.5 rounded-full border px-4 text-sm font-semibold whitespace-nowrap outline-none focus-visible:ring-2 focus-visible:ring-ring'

export function Chips({
  filter,
  total,
  counts,
  onPick,
}: {
  filter: Filter
  total: number
  counts: Record<BuildUp, number> | null
  onPick: (filter: Filter) => void
}) {
  const chips: Array<{ filter: Filter; label: string; count: number | null }> = [
    { filter: 'all', label: 'All', count: total },
    ...NAMED.map((state) => ({
      filter: state,
      label: STATE_WORDS[state],
      count: counts ? counts[state] : null,
    })),
  ]
  return (
    <ul aria-label="Show" className="flex gap-2 overflow-x-auto pb-1">
      {chips.map((each) => {
        const chosen = each.filter === filter
        return (
          <li key={each.filter} className="shrink-0">
            <button
              type="button"
              aria-pressed={chosen}
              onClick={() => onPick(each.filter)}
              className={cn(
                CHIP,
                chosen
                  ? 'border-[color:var(--brand)] bg-[color:var(--primary-tint)] font-bold text-primary underline underline-offset-4'
                  : 'border-input bg-card text-foreground hover:bg-accent'
              )}
            >
              <span>{each.label}</span>{' '}
              {each.count !== null && <span data-count="true">{each.count}</span>}
            </button>
          </li>
        )
      })}
    </ul>
  )
}
