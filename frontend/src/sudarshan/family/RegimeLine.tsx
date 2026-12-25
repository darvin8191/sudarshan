// SUDARSHAN v0.26.0 (M13.7): how TRINETRA reads the market now, on the member's Dashboard, where the
// account owner switched it on for them. TRINETRA's own short words and which way it leans (an
// arrow and a word, never colour alone), since when, and when it was read. While the TRINETRA view
// is off or has nothing to say there is no card at all; once it has stopped publishing, the card
// says so, so an old reading is never taken for the market now. Not advice, and it says that too.
import { useQuery } from '@tanstack/react-query'
import { Minus, TrendingDown, TrendingUp } from 'lucide-react'
import { cn } from '@/lib/utils'
import { familyApi } from './api'
import { clockOf } from './bits'
import { type Say, useSay, type WordKey } from './lang'
import { useShows } from './session'
import type { Regime, RegimeBias, RegimeRow } from './types'

export const REGIME_REREAD_MS = 60_000

const LEANS: Record<RegimeBias, { word: WordKey; icon: typeof Minus; colour: string }> = {
  bull: { word: 'regimeBull', icon: TrendingUp, colour: 'text-[color:var(--up)]' },
  bear: { word: 'regimeBear', icon: TrendingDown, colour: 'text-[color:var(--down)]' },
  neutral: { word: 'regimeNeutral', icon: Minus, colour: 'text-[color:var(--text-secondary)]' },
}

function whenWords(view: Regime, say: Say): string {
  if (view.read_at === null) return say('regimeNotAdvice')
  const time = clockOf(view.read_at)
  if (view.fresh === 'stopped') return say('regimeStopped', { time })
  if (view.fresh === 'stale') return say('regimeStale', { time })
  return `${say('regimeReadAt', { time })} ${say('regimeNotAdvice')}`
}

function Row({ row, current, say }: { row: RegimeRow; current: boolean; say: Say }) {
  const lean = LEANS[row.bias]
  const Icon = lean.icon
  const known = row.quality !== 'no_data'
  return (
    <li data-regime={row.instrument} className="flex items-start justify-between gap-3">
      <span className="flex min-w-0 flex-col">
        <span className="text-xs font-semibold text-muted-foreground">{row.instrument}</span>
        <span className="text-[0.9375rem] leading-tight font-bold break-words">
          {/* no label: TRINETRA's words were not the known ones, so the lean is said instead */}
          {known ? (row.label ?? say(lean.word)) : say('regimeNoData')}
        </span>
        {row.quality === 'degraded' && (
          <span className="text-xs font-medium text-[color:var(--warning-text)]">
            {say('regimeDegraded')}
          </span>
        )}
      </span>
      {known && (
        <span className="flex shrink-0 flex-col items-end">
          <span
            className={cn(
              'flex items-center gap-1 text-[0.875rem] font-bold',
              current ? lean.colour : 'text-[color:var(--stale)]'
            )}
          >
            <Icon aria-hidden="true" className="size-4" />
            {say(lean.word)}
          </span>
          {row.since !== null && (
            <span className="text-xs font-medium text-[color:var(--text-tertiary)]">
              {say('regimeSince', { time: clockOf(row.since, true) })}
            </span>
          )}
        </span>
      )}
    </li>
  )
}

export function RegimeLine() {
  const say = useSay()
  const on = useShows().regime
  const query = useQuery({
    queryKey: ['family', 'regime'],
    queryFn: ({ signal }) => familyApi.regime(signal),
    enabled: on,
    retry: false,
    staleTime: 0,
    refetchInterval: REGIME_REREAD_MS,
  })
  // A read that failed keeps the last one no longer than the next: its own time would be old.
  const view = query.error ? undefined : query.data
  if (!on || !view || view.state !== 'ok' || view.rows.length === 0) return null
  return (
    <section
      aria-labelledby="sd-family-regime"
      data-testid="regime"
      className="flex flex-col gap-2 rounded-[1.125rem] border bg-card px-4 py-3.5 shadow-[var(--shadow-card)]"
    >
      <h2 id="sd-family-regime" className="text-[0.84375rem] font-semibold text-muted-foreground">
        {say('regimeTitle')}
      </h2>
      <ul className="flex flex-col gap-2">
        {view.rows.map((row) => (
          <Row key={row.instrument} row={row} current={view.fresh === 'fresh'} say={say} />
        ))}
      </ul>
      <p className="text-xs font-medium text-[color:var(--text-tertiary)]">
        {whenWords(view, say)}
      </p>
    </section>
  )
}
