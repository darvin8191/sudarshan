/**
 * "What moves NIFTY" (D24): the index, how many of its shares are up, and the points each of the
 * heaviest shares gives or takes, tick by tick. The parts and "the other N shares" add up to the
 * index's move.
 */
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { cn } from '@/lib/utils'
import { directionOf, formatPercent, formatPoints, formatPrice } from '@/sudarshan/dashboard/format'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import type { MarketOpen } from '@/sudarshan/dashboard/live'
import { type DayFacts, dayWords } from '@/sudarshan/dashboard/marketPhase'
import { TREND_TEXT, TrendArrow } from '@/sudarshan/dashboard/Trend'
import { type IndexShares, readIndexShares } from './api'
import { type Breadth, breadthOf, indexParts, type Part } from './moves'
import { CARD, NOTE, Signed, TITLE } from './parts'
import { useIndexMoves } from './useIndexMoves'
import { weightsWords } from './words'

export type IndexName = 'NIFTY' | 'BANKNIFTY'
export const INDEX_TABS: Array<{ name: IndexName; label: string }> = [
  { name: 'NIFTY', label: 'NIFTY 50' },
  { name: 'BANKNIFTY', label: 'NIFTY BANK' },
]

function BreadthBar({ breadth, total }: { breadth: Breadth; total: number }) {
  const known = total - breadth.unknown.length
  const segments = [
    { key: 'up', count: breadth.up, className: 'bg-[color:var(--up)]' },
    { key: 'same', count: breadth.same, className: 'bg-[color:var(--border-strong)]' },
    { key: 'down', count: breadth.down, className: 'bg-[color:var(--down)]' },
  ].filter((segment) => segment.count > 0)
  return (
    <div data-testid="breadth" className="flex flex-col gap-1">
      <div aria-hidden="true" className="flex h-2 gap-0.5 overflow-hidden rounded-full">
        {segments.map(({ key, count, className }) => (
          <span key={key} className={className} style={{ flexGrow: count, flexBasis: 0 }} />
        ))}
      </div>
      <p className="flex flex-wrap items-center gap-x-3 text-sm font-semibold">
        <span className="inline-flex items-center gap-1 text-[color:var(--up)]">
          <TrendArrow direction="up" className="size-2.5" />
          {breadth.up} up
        </span>
        <span className="inline-flex items-center gap-1 text-[color:var(--down)]">
          <TrendArrow direction="down" className="size-2.5" />
          {breadth.down} down
        </span>
        {breadth.same > 0 && <span>{breadth.same} unchanged</span>}
        {known < total && (
          <span className="text-[color:var(--text-tertiary)]">
            no figure for{' '}
            {breadth.unknown.length === 1 ? breadth.unknown[0] : breadth.unknown.length}
          </span>
        )}
      </p>
    </div>
  )
}

/** One side's shares, the biggest first: the name, the figure, and a bar on one scale for both. */
function Side({
  title,
  rows,
  most,
  up,
}: {
  title: string
  rows: Part[]
  most: number
  up: boolean
}) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <h3 className="flex items-center gap-1 text-[0.8125rem] font-semibold text-[color:var(--text-secondary)]">
        <TrendArrow
          direction={up ? 'up' : 'down'}
          className={cn('size-2.5', TREND_TEXT[up ? 'up' : 'down'])}
        />
        {title}
      </h3>
      {rows.length === 0 ? (
        <p className={NOTE}>None</p>
      ) : (
        <ul className="flex flex-col gap-1">
          {rows.map((row) => (
            <li key={row.symbol} className="flex flex-col gap-0.5">
              <span className="flex items-baseline justify-between gap-1.5 text-[0.8125rem] leading-[1.125rem]">
                <span className="min-w-0 font-semibold break-words">{row.symbol}</span>
                <Signed value={row.points} decimals={1} className="shrink-0">
                  {formatPoints(row.points, 1)}
                </Signed>
              </span>
              <span aria-hidden="true" className="h-1 rounded-full bg-[color:var(--divider)]">
                <span
                  className={cn(
                    'block h-full rounded-full',
                    up ? 'bg-[color:var(--up)]' : 'bg-[color:var(--down)]'
                  )}
                  style={{ width: `${Math.max((Math.abs(row.points) / most) * 100, 3)}%` }}
                />
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

const SIDES = 'grid grid-cols-2 gap-x-4 gap-y-2 @max-[15rem]:grid-cols-1'

interface Follow {
  apiKey: string
  marketOpen: MarketOpen
  dayFacts: DayFacts | null
}

export function MovesCard(props: Follow) {
  const [name, setName] = useState<IndexName>('NIFTY')
  const [attempt, setAttempt] = useState(0)
  const label = INDEX_TABS.find((each) => each.name === name)?.label ?? name
  return (
    <section aria-labelledby="sd-market-moves" className={cn(CARD, '@container pt-1.5')}>
      <h2 id="sd-market-moves" className="sr-only">
        What moves {label}
      </h2>
      <fieldset className="-mx-1 flex min-w-0 gap-1" aria-label="Index">
        {INDEX_TABS.map((each) => (
          <button
            key={each.name}
            type="button"
            aria-pressed={each.name === name}
            onClick={() => setName(each.name)}
            className={cn(
              'min-h-12 flex-1 border-b-[3px] text-[0.9375rem] font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring',
              each.name === name
                ? 'border-[color:var(--brand)] font-bold text-primary'
                : 'border-transparent text-[color:var(--text-secondary)]'
            )}
          >
            {each.label}
          </button>
        ))}
      </fieldset>
      {/* Each index is followed and read by itself: one picked while the other's prices are still
          being read makes its own read, and Try again makes them all anew. */}
      <Moves
        key={`${name}:${attempt}`}
        name={name}
        label={label}
        onRetry={() => setAttempt((n) => n + 1)}
        {...props}
      />
    </section>
  )
}

/** A sentence and the one thing to do about it. */
function Failed({ words, onRetry }: { words: string; onRetry: () => void }) {
  return (
    <div className="flex flex-col items-start gap-1">
      <p role="alert" className="text-sm font-semibold text-foreground">
        {words}
      </p>
      <button
        type="button"
        onClick={onRetry}
        className="inline-flex min-h-12 items-center rounded-sm text-sm font-semibold text-[color:var(--brand)] outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        Try again
      </button>
    </div>
  )
}

function Moves({
  name,
  label,
  apiKey,
  marketOpen,
  dayFacts,
  onRetry,
}: Follow & { name: IndexName; label: string; onRetry: () => void }) {
  const list = useQuery<IndexShares, Error>({
    queryKey: ['sudarshan-market-index', name],
    queryFn: ({ signal }) => readIndexShares(name, signal),
    staleTime: Number.POSITIVE_INFINITY,
    retry: false,
  })
  const index = list.data ?? null
  const now = useIndexMoves(apiKey, index, marketOpen, dayFacts)
  if (list.isError && !list.isFetching)
    return <Failed words={list.error.message} onRetry={() => void list.refetch()} />
  if (index === null) return <p className={NOTE}>Reading the list of its shares</p>

  const { move, level, shares, line, stale, status } = now
  const change = move === null ? null : ((move.level - move.base) / move.base) * 100
  const direction = change === null ? 'flat' : directionOf(change)
  const breadth = breadthOf(shares)
  // The points wait for every share they name: a sum with the biggest still missing says nothing.
  const weighed = index.weights.map((each) => each.symbol)
  const unread = weighed.filter((symbol) => breadth.unknown.includes(symbol)).length
  const parts =
    move !== null && unread < weighed.length && (unread === 0 || status === 'ready')
      ? indexParts(index.weights, shares, move)
      : null
  const most = parts
    ? Math.max(...[...parts.up, ...parts.down].map((part) => Math.abs(part.points)), 0)
    : 0

  return (
    // Ticks due and not coming: every figure in here loses its colour with the index's own.
    <div
      data-stale={stale || undefined}
      className={cn(
        'flex flex-col gap-2',
        stale && 'text-[color:var(--stale)] [--down:var(--stale)] [--up:var(--stale)]'
      )}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <p className="flex flex-wrap items-baseline gap-x-2 font-bold">
          <span className="sd-display text-[1.5rem] leading-tight font-semibold">
            {level === null ? '\u2014' : formatPrice(level)}
          </span>
          {move !== null && change !== null && (
            <span
              data-testid="move"
              className={cn(
                'inline-flex items-center gap-1 text-[0.9375rem]',
                TREND_TEXT[direction]
              )}
            >
              <TrendArrow direction={direction} className="size-2.5" />
              {formatPoints(parts?.total ?? move.level - move.base, 1)} ({formatPercent(change)})
            </span>
          )}
        </p>
        <p className="flex flex-wrap items-center gap-x-1.5 text-xs font-semibold text-muted-foreground">
          <LiveLine now={now.now} line={line} />
          {/* Whose move it is: the session's day, or in words where no trade has named it yet. */}
          {line.kind === 'closed' && level !== null && (
            <span>{`· ${now.session ? dayWords(now.session) : 'last session'}`}</span>
          )}
        </p>
      </div>

      {/* A count of shares not read yet is no count: nothing is called 0 before it is known. */}
      {status === 'ready' ? (
        <BreadthBar breadth={breadth} total={shares.length} />
      ) : status === 'reading' ? (
        <p data-testid="reading" className={NOTE}>
          {level === null
            ? 'Reading the prices'
            : `Reading the closes before it: ${shares.length - breadth.unknown.length} of ${shares.length} shares`}
        </p>
      ) : status === 'early' ? (
        <p data-testid="early" className={NOTE}>
          Its shares have not traded yet this morning. Their part in the move shows once they do.
        </p>
      ) : (
        <Failed words={`The prices behind ${label}'s move could not be read.`} onRetry={onRetry} />
      )}

      {parts && (
        <>
          <h3 className={cn(TITLE, 'pt-1')}>Points from its biggest shares</h3>
          <div className={SIDES}>
            <Side up title="Pulling up" most={most} rows={parts.up} />
            <Side up={false} title="Pulling down" most={most} rows={parts.down} />
          </div>
          <p className="flex items-baseline justify-between gap-2 border-t border-[color:var(--divider)] pt-1.5 text-[0.8125rem] font-semibold">
            <span>
              The other {parts.others.count} {parts.others.count === 1 ? 'share' : 'shares'}
            </span>
            <Signed value={parts.others.points} decimals={1}>
              <span data-testid="others">{formatPoints(parts.others.points, 1)}</span>
            </Signed>
          </p>
        </>
      )}
      {(parts || index.weights.length === 0) && <p className={NOTE}>{weightsWords(index)}</p>}
    </div>
  )
}
