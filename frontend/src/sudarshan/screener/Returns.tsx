import { Check, Hourglass, Info, RefreshCw, TriangleAlert } from 'lucide-react'
import { Fragment, useState } from 'react'
import { cn } from '@/lib/utils'
import { LoadingCards, OUTLINED, STALE } from '@/sudarshan/books/cards/parts'
import { istTime } from '@/sudarshan/books/time'
import { directionOf, formatPercent, formatPrice, formatRupees } from '@/sudarshan/dashboard/format'
import { describe, isIndex, priceDecimals } from '@/sudarshan/watchlist/rows'
import {
  aheadLine,
  CAUTION,
  countsLine,
  EARLIER_SWITCH,
  ENTRIES_TITLE,
  HELP,
  horizonTitle,
  missedLine,
  NOT_CLOSED,
  NOT_MEASURED,
  PERIODS,
  pendingLine,
  periodWords,
  ROW_LABEL,
  SESSIONS_TITLE,
  TITLE,
} from './returnsWords'
import type {
  HorizonKey,
  Returns as ReturnsData,
  ReturnsHorizon,
  ReturnsPeriod,
  ReturnsRow,
  ScreenRow,
} from './types'
import { WORDS } from './types'
import { useReturns } from './useReturns'

const DAY = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  day: 'numeric',
  month: 'short',
})
const CARD =
  'flex flex-col gap-1.5 rounded-[1.125rem] border bg-card px-4 py-3 shadow-[var(--shadow-card)]'
const CHIP =
  'inline-flex min-h-12 items-center justify-center rounded-full border px-3.5 text-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50'

/** A percent move with its sign always, in --up or --down beside it: never colour alone. */
export function Move({ value }: { value: string }) {
  const n = Number(value)
  const direction = directionOf(n)
  return (
    <span
      data-direction={direction}
      className={cn(
        'font-bold whitespace-nowrap',
        direction === 'up' && 'text-[color:var(--up)]',
        direction === 'down' && 'text-[color:var(--down)]'
      )}
    >
      {formatPercent(n)}
    </span>
  )
}

function HorizonCard({ horizon }: { horizon: ReturnsHorizon }) {
  const title = horizonTitle(horizon)
  const missed = missedLine(horizon)
  const pending = pendingLine(horizon)
  return (
    <section aria-label={title} data-horizon={horizon.key} className={CARD}>
      <h3 className="text-[0.9375rem] font-bold">{title}</h3>
      {horizon.n > 0 && <p className="text-sm font-semibold">{countsLine(horizon)}</p>}
      {horizon.average !== null && horizon.median !== null && (
        <p className="text-sm font-medium">
          Average <Move value={horizon.average} /> · Median <Move value={horizon.median} />
        </p>
      )}
      {horizon.p25 !== null && horizon.p75 !== null && (
        <p className="text-sm font-medium">
          Middle half: <Move value={horizon.p25} /> to <Move value={horizon.p75} />
        </p>
      )}
      {horizon.index && (
        <p data-index="true" className="text-sm font-medium">
          NIFTY 50 over the same time:{' '}
          {horizon.index.average !== null && (
            <>
              <Move value={horizon.index.average} /> on average ·{' '}
            </>
          )}
          {aheadLine(horizon.index)}
        </p>
      )}
      {horizon.note && (
        <p
          data-note="true"
          className="inline-flex items-start gap-1.5 text-[0.8125rem] font-semibold text-[color:var(--warning-text)]"
        >
          <Info aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
          {horizon.note}
        </p>
      )}
      {missed && (
        <p className="text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">{missed}</p>
      )}
      {pending && (
        <p className="inline-flex items-start gap-1.5 text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
          <Hourglass aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
          {pending}
        </p>
      )}
    </section>
  )
}

function EntryLine({ row, keys }: { row: ReturnsRow; keys: readonly HorizonKey[] }) {
  const when = `${DAY.format(row.at)} ${istTime(row.at).slice(0, 5)}`
  const decimals = priceDecimals(row.exchange)
  // An index is in points, as the alerts say it, never in rupees (review L6).
  const price =
    row.price === null
      ? '—'
      : isIndex(row.exchange)
        ? formatPrice(row.price, decimals)
        : formatRupees(row.price, { decimals })
  return (
    <li data-entry={row.entry_id} className="flex flex-col gap-0.5 px-4 py-2">
      <span className="text-[0.9375rem] font-semibold">
        {describe(row.symbol, row.exchange).title} · {when} · {price}
      </span>
      <p className="text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
        {keys.map((key, index) => {
          const move = row.moves[key] ?? null
          return (
            <Fragment key={key}>
              {index > 0 && ' · '}
              <span className="whitespace-nowrap">
                {ROW_LABEL[key]}{' '}
                {move !== null ? (
                  <Move value={move} />
                ) : row.pending.includes(key) ? (
                  NOT_CLOSED
                ) : (
                  NOT_MEASURED
                )}
              </span>
            </Fragment>
          )
        })}
      </p>
    </li>
  )
}

function Cards({ horizons }: { horizons: ReturnsHorizon[] }) {
  return (
    <div className="grid grid-cols-1 gap-2 min-[40rem]:grid-cols-2">
      {horizons.map((horizon) => (
        <HorizonCard key={horizon.key} horizon={horizon} />
      ))}
    </div>
  )
}

function Figures({ data }: { data: ReturnsData }) {
  const later = data.horizons.filter((horizon) => horizon.sessions)
  const day = data.horizons.filter((horizon) => !horizon.sessions)
  // A day screen has the sessions after its entries alone (without past days, none), and an empty
  // period has nothing to count: the sample line says so, and no card of zeros stands beside it.
  if (data.entries === 0 || (data.tf === 'after_close' && !later.length)) return null
  return (
    <>
      {day.length > 0 && <Cards horizons={day} />}
      {later.length > 0 && (
        <section aria-label={SESSIONS_TITLE} className="flex flex-col gap-2 pt-1">
          <h2 className="px-1 text-base font-bold">{SESSIONS_TITLE}</h2>
          {data.words.sessions && (
            <p className="px-1 text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
              {data.words.sessions}
            </p>
          )}
          {data.words.notes?.map((note) => (
            <p
              key={note}
              data-sessions-note="true"
              className="px-1 text-[0.8125rem] font-medium text-[color:var(--text-secondary)]"
            >
              {note}
            </p>
          ))}
          <Cards horizons={later} />
        </section>
      )}
      {data.rows.length > 0 && (
        <section
          aria-label={ENTRIES_TITLE}
          className="overflow-hidden rounded-[1.125rem] border bg-card shadow-[var(--shadow-card)]"
        >
          <h3 className="px-4 pt-3 pb-1 text-[0.9375rem] font-bold">{ENTRIES_TITLE}</h3>
          <ul className="divide-y">
            {data.rows.map((row) => (
              <EntryLine
                key={row.entry_id}
                row={row}
                keys={data.horizons.map((horizon) => horizon.key)}
              />
            ))}
          </ul>
        </section>
      )}
    </>
  )
}

/**
 * A screen's After entry tab (M9.20, design GA7.8): how its own entries moved after they entered,
 * after 1, 3, 5 and 10 of its candles and to the day's close, and while past days are switched on
 * after 1, 2, 3 and 5 sessions, with NIFTY 50 over the same time, over the last 10, 30 or 100
 * sessions, with how many were measured and from which days, and the warning that this is not a
 * backtest. Read when it opens and after the screen's own run, never on a timer; it never says
 * "Real-time", since its figures are worked out, not streamed.
 */
export function Returns({ screen }: { screen: ScreenRow }) {
  const [days, setDays] = useState<ReturnsPeriod>(30)
  const [all, setAll] = useState(false)
  const query = useReturns(screen.id, days, all)
  const data = query.data
  return (
    <div data-returns="true" className="flex flex-col gap-2">
      <section aria-label={data?.words.title ?? TITLE} className={CARD}>
        <h2 className="text-base font-bold">{data?.words.title ?? TITLE}</h2>
        {data && (
          <>
            <p className="text-[0.8125rem] font-medium text-[color:var(--text-tertiary)]">
              {data.words.line}
            </p>
            <p data-sample="true" className="text-sm font-semibold">
              {data.words.sample}
            </p>
          </>
        )}
        {data && (data.earlier > 0 || all) && (
          <button
            type="button"
            role="switch"
            aria-checked={all}
            onClick={() => setAll((on) => !on)}
            className={cn(
              CHIP,
              'gap-1.5 self-start font-semibold',
              all
                ? 'border-primary bg-[color:var(--primary-tint)] text-primary'
                : 'border-[color:var(--border-strong)] bg-card text-[color:var(--text-secondary)]'
            )}
          >
            {all && <Check aria-hidden="true" className="size-4" />}
            {EARLIER_SWITCH}
          </button>
        )}
        <fieldset aria-label="Period" className="m-0 flex min-w-0 flex-wrap gap-1.5 border-0 p-0">
          {PERIODS.map((period) => (
            <button
              key={period}
              type="button"
              aria-pressed={period === days}
              onClick={() => setDays(period)}
              className={cn(
                CHIP,
                period === days
                  ? 'border-primary bg-[color:var(--primary-tint)] font-bold text-primary'
                  : 'border-border bg-card font-semibold text-[color:var(--text-secondary)]'
              )}
            >
              {periodWords(period)}
            </button>
          ))}
        </fieldset>
        <p
          data-caution="true"
          className="inline-flex items-start gap-1.5 text-[0.8125rem] font-semibold text-[color:var(--text-secondary)]"
        >
          <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          {data?.words.caution ?? CAUTION}
        </p>
        <p className="text-[0.8125rem] font-medium text-[color:var(--text-tertiary)]">{HELP}</p>
      </section>

      {!data ? (
        query.isPending ? (
          <LoadingCards count={2} />
        ) : (
          <section
            role="alert"
            className="flex flex-col items-start gap-3 rounded-[1.125rem] border border-destructive bg-card px-4 py-3.5"
          >
            <p className="flex items-start gap-2 text-sm font-semibold">
              <TriangleAlert
                aria-hidden="true"
                className="mt-0.5 size-4 shrink-0 text-[color:var(--warning-text)]"
              />
              {query.error?.message ?? WORDS.unreadable}
            </p>
            <button type="button" onClick={() => void query.refetch()} className={OUTLINED}>
              <RefreshCw aria-hidden="true" className="size-4" />
              Try again
            </button>
          </section>
        )
      ) : (
        <div className={cn('flex flex-col gap-2', query.isError && STALE)}>
          {query.isError && (
            <p role="alert" className="px-1 text-sm font-semibold text-[color:var(--warning-text)]">
              {query.error?.message ?? WORDS.unreadable}
            </p>
          )}
          <Figures data={data} />
        </div>
      )}
    </div>
  )
}
