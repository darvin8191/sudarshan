/**
 * Build-up by strike for an index (M11.11, N6.5): the calls and puts of the followed strikes of
 * NIFTY, BANKNIFTY or SENSEX, nearest expiry, each with the board's state.
 *
 * It reads nothing of its own: the Options page's chain model (`useChainModel`) gives the prices and
 * open interest from ticks and yesterday's open interest from the chain's one snapshot. Only the
 * strikes the page follows on the socket are listed, so every figure here moves with ticks. The
 * state is the board's rule with its minimums (`buildup.ts`), not the Chain tab's tag.
 *
 * No order code and no sheet here: a tap opens the contract's chart.
 */
import { useQuery } from '@tanstack/react-query'
import { memo, useCallback, useMemo } from 'react'
import { Link } from 'react-router'
import { chartPath } from '@/sudarshan/chart/prefs'
import { formatPrice } from '@/sudarshan/dashboard/format'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import type { MarketOpen } from '@/sudarshan/dashboard/live'
import { useIstDay } from '@/sudarshan/dashboard/MarketCalendar'
import { readListing } from './api'
import { Change, Chips, dash, StateTag } from './BuildupParts'
import {
  type BuildupState,
  buildupState,
  countStates,
  type Filter,
  rankRows,
  STATE_WORDS,
} from './buildup'
import type { ChainModel, LegView } from './model'
import { useChainModel } from './useChainModel'
import { useSteadyOrder } from './useSteadyOrder'
import { expiryLabel, oiWords, strikeWords } from './words'

/** The indices the view offers, each with the exchange its options trade on. */
export const INDEX_CHOICES = [
  { underlying: 'NIFTY', exchange: 'NFO' },
  { underlying: 'BANKNIFTY', exchange: 'NFO' },
  { underlying: 'SENSEX', exchange: 'BFO' },
] as const

export const indexChoice = (text: string | null) =>
  INDEX_CHOICES.find((each) => each.underlying === text) ?? null

const NOTE = 'text-sm font-semibold text-[color:var(--text-secondary)]'
const QUIET =
  'inline-flex min-h-12 items-center rounded-sm text-sm font-semibold text-[color:var(--brand)] underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring'

export interface StrikeRow {
  key: string
  symbol: string
  exchange: string
  strike: number
  side: 'CE' | 'PE'
  name: string
  ltp: number | null
  changePct: number | null
  oi: number | null
  oiChangePct: number | null
  state: BuildupState
}

function legRow(strike: number, side: 'CE' | 'PE', leg: LegView): StrikeRow {
  // Yesterday's open interest is what the chain's change was measured from.
  const before = leg.oi !== null && leg.oiChange !== null ? leg.oi - leg.oiChange : null
  return {
    key: leg.key,
    symbol: leg.symbol,
    exchange: leg.exchange,
    strike,
    side,
    name: `${String(strike).padStart(9, '0')} ${side}`,
    ltp: leg.ltp,
    changePct: leg.changePct,
    oi: leg.oi,
    oiChangePct: leg.oiChangePct,
    state: buildupState(leg.ltp, leg.close, leg.oi, before),
  }
}

/** One row a leg of every strike the page follows on the socket. */
export function strikeRows(model: ChainModel): StrikeRow[] {
  return model.rows
    .filter((row) => row.live)
    .flatMap((row) => [
      ...(row.ce ? [legRow(row.strike, 'CE', row.ce)] : []),
      ...(row.pe ? [legRow(row.strike, 'PE', row.pe)] : []),
    ])
}

const Row = memo(
  function Row({ row }: { row: StrikeRow }) {
    return (
      <li
        data-board-row={row.key}
        className="border-b border-[color:var(--divider)] last:border-b-0"
      >
        <Link
          to={chartPath(row.symbol, row.exchange)}
          className="flex min-h-14 flex-col justify-center gap-1 px-3 py-1.5 outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
        >
          <span className="flex flex-wrap items-baseline justify-between gap-x-2">
            <span className="text-[0.9375rem] font-bold">
              {strikeWords(row.strike)} {row.side}
            </span>
            <span className="inline-flex items-baseline gap-1.5 text-sm font-semibold">
              {row.ltp === null ? dash : `₹${formatPrice(row.ltp)}`}
              <Change value={row.changePct} decimals={2} />
            </span>
          </span>
          <span className="flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5">
            <StateTag state={row.state} noFigure={null} />
            <span className="ml-auto inline-flex items-baseline gap-1.5 text-xs font-semibold text-[color:var(--text-secondary)]">
              <span>OI {row.oi === null ? dash : oiWords(row.oi)}</span>
              <Change value={row.oiChangePct} decimals={1} />
            </span>
          </span>
        </Link>
      </li>
    )
  },
  (before, after) =>
    before.row.key === after.row.key &&
    before.row.ltp === after.row.ltp &&
    before.row.changePct === after.row.changePct &&
    before.row.oi === after.row.oi &&
    before.row.oiChangePct === after.row.oiChangePct &&
    before.row.state === after.row.state
)

export function BuildupStrikes({
  underlying,
  exchange,
  apiKey,
  isOpen,
  now,
  filter,
  onPick,
}: {
  underlying: string
  exchange: 'NFO' | 'BFO'
  apiKey: string | null
  isOpen: MarketOpen
  now: number
  filter: Filter
  onPick: (filter: Filter) => void
}) {
  const day = useIstDay()
  // The expiries: the same read, under the same key, as the chain's own page.
  const read = useQuery({
    queryKey: ['sd-options-listing', exchange, underlying, day],
    queryFn: ({ signal }) => readListing(exchange, underlying, signal),
    staleTime: 60_000,
    retry: false,
  })
  const listing = read.data?.listing ?? null
  const expiry = listing?.expiries[0]?.date ?? null
  const live = useChainModel({
    listing,
    expiry,
    apiKey,
    marketOpen: listing ? isOpen(listing.exchange) : null,
    now,
  })
  const { model, status } = live
  const rows = useMemo(() => (model ? strikeRows(model) : []), [model])
  // The fallback chain has no open interest of yesterday: nothing is measured, so nothing is counted.
  const known = status.source === 'upstox'
  const counts = useMemo(() => (known ? countStates(rows) : null), [known, rows])
  // The rows keep their places near a finger, and are ranked again at a quiet moment (v0.26.0).
  const rank = useCallback((each: readonly StrikeRow[]) => rankRows(each, filter), [filter])
  const shown = useSteadyOrder({ rows, rank, scope: `${filter}|${known}`, now })

  if (!listing || !expiry) {
    const failed = read.data !== undefined || read.isError
    return (
      <div
        data-buildup-strikes={failed ? 'unavailable' : 'reading'}
        className="flex flex-col items-start"
      >
        <p className={NOTE}>
          {read.data?.words ??
            (failed
              ? 'The expiries could not be read. Try again in a moment.'
              : 'Reading the expiries.')}
        </p>
        {failed && (
          <button type="button" onClick={() => void read.refetch()} className={QUIET}>
            Try again
          </button>
        )}
      </div>
    )
  }

  return (
    <div data-buildup-strikes={status.state} className="flex flex-col gap-2">
      <div className="flex flex-col gap-1 text-xs font-semibold text-[color:var(--text-secondary)]">
        <p className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
          <span>
            {underlying} options · {expiryLabel(expiry, now)}
          </span>
          {/* No "Real-time" over a list with no row: nothing on screen is ticking (M4). */}
          {rows.length > 0 && <LiveLine line={live.line} now={now} />}
        </p>
        <p data-buildup-record={known ? 'ok' : 'off'}>
          {known
            ? "OI change since the last session's close"
            : status.state === 'reading'
              ? 'Reading the option chain.'
              : `${status.words ?? 'The option chain could not be read.'} The last session's open interest is not known, so no state is named.`}
        </p>
        {status.state !== 'ok' && status.state !== 'reading' && (
          <button type="button" onClick={live.refresh} className={QUIET}>
            Try again
          </button>
        )}
      </div>
      {model && (
        <>
          <Chips filter={filter} total={rows.length} counts={counts} onPick={onPick} />
          {shown.length === 0 ? (
            <p data-buildup-empty="true" className={NOTE}>
              {known
                ? `No strike is in ${STATE_WORDS[filter === 'all' ? 'none' : filter].toLowerCase()} just now.`
                : 'A state is named only once the last session’s open interest is known. All shows every strike.'}
            </p>
          ) : (
            <ul
              aria-label="Strikes"
              className="rounded-[1.125rem] border border-[color:var(--border-subtle)] bg-card shadow-[var(--shadow-card)]"
            >
              {shown.map((row) => (
                <Row key={row.key} row={row} />
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  )
}
