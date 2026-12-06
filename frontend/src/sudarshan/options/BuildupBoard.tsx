/**
 * `/options?view=buildup`: the F&O build-up board (M11.11, N6.4). Every F&O underlying's nearest
 * future with its price change, its open-interest change since the last session's record and one
 * of four states written beside it, counted in chips and sorted by open-interest change.
 *
 * Prices and open interest move with ticks (`useBuildupBoard`); nothing here reads market data on
 * a timer. A state is words first: two arrows (price, open interest) and a tint only repeat them.
 * When yesterday's open interest is not known the board says so under its title and shows prices
 * and open interest with no state at all, never a guess.
 *
 * No order code here: a tap on a row opens the contract's chart, and its "More" button (or a long
 * press) opens the watchlist's own symbol sheet, whose Buy and Sell open the app's own ticket.
 */
import { MoreVertical } from 'lucide-react'
import { lazy, memo, Suspense, useCallback, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { PlaceOrderDialog } from '@/components/trading/PlaceOrderDialog'
import { cn } from '@/lib/utils'
import { AccessNotice } from '@/sudarshan/AccessNotice'
import { usePriceAccess } from '@/sudarshan/access'
import { toastAlertSet } from '@/sudarshan/alerts/AlertForm'
import { chartPath } from '@/sudarshan/chart/prefs'
import { directionOf, formatPercent, formatPrice } from '@/sudarshan/dashboard/format'
import { useMarketOpen, useNow } from '@/sudarshan/dashboard/hooks'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import {
  CALENDAR_LOADING,
  type MarketCalendar,
  MarketCalendarSource,
  useIstDay,
} from '@/sudarshan/dashboard/MarketCalendar'
import { TREND_TEXT, TrendArrow } from '@/sudarshan/dashboard/Trend'
import { SymbolSheet } from '@/sudarshan/watchlist/SymbolSheet'
import {
  type BuildupState,
  countStates,
  type Filter,
  NAMED,
  rankRows,
  STATE_HELP,
  STATE_WORDS,
} from './buildup'
import { futureName, NEW_TODAY, recordWords, TODAY_SO_FAR } from './buildupWords'
import type { BuildUp } from './model'
import { liveRow } from './StrikeEntry'
import { useSheets } from './sheets'
import { type BoardRow, type RecordReader, useBuildupBoard } from './useBuildupBoard'
import { oiWords } from './words'

const AlertFormSheet = lazy(() =>
  import('@/sudarshan/alerts/AlertForm').then((module) => ({ default: module.AlertFormSheet }))
)

const QUIET =
  'inline-flex min-h-12 items-center rounded-sm text-sm font-semibold text-[color:var(--brand)] underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring'
const NOTE = 'text-sm font-semibold text-[color:var(--text-secondary)]'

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

const filterOf = (text: string | null): Filter =>
  NAMED.find((each) => each === text) ?? ('all' as const)

const dash = (
  <>
    <span aria-hidden="true">&mdash;</span>
    <span className="sr-only">not available</span>
  </>
)

/** The state as words, with the two arrows (price, then open interest) in front of them. */
export function StateTag({ state, newToday }: { state: BuildupState; newToday: boolean }) {
  if (state === 'unknown')
    return newToday ? (
      <span data-buildup="unknown" className="text-xs font-semibold text-muted-foreground">
        {NEW_TODAY}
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

function Change({ value, decimals }: { value: number | null; decimals: number }) {
  if (value === null) return null
  const direction = directionOf(value, decimals)
  return (
    <span className={cn('inline-flex items-center gap-0.5 font-bold', TREND_TEXT[direction])}>
      <TrendArrow direction={direction} className="size-2" />
      {formatPercent(value, decimals)}
    </span>
  )
}

const Row = memo(
  function Row({ row, onMore }: { row: BoardRow; onMore: (key: string) => void }) {
    const name = futureName(row.underlying, row.expiry)
    return (
      <li
        data-board-row={row.key}
        className="flex items-stretch border-b border-[color:var(--divider)] last:border-b-0"
      >
        <Link
          to={chartPath(row.symbol, row.exchange)}
          onContextMenu={(event) => {
            // A long press on the phone: the row's own sheet, not the browser's menu.
            event.preventDefault()
            onMore(row.key)
          }}
          className="flex min-h-14 min-w-0 flex-1 flex-col justify-center gap-1 py-1.5 pl-3 outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
        >
          <span className="flex flex-wrap items-baseline justify-between gap-x-2">
            <span className="text-[0.9375rem] font-bold">{name}</span>
            <span className="inline-flex items-baseline gap-1.5 text-sm font-semibold">
              {row.ltp === null ? dash : `₹${formatPrice(row.ltp)}`}
              <Change value={row.changePct} decimals={2} />
            </span>
          </span>
          <span className="flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5">
            <StateTag state={row.state} newToday={row.newToday} />
            <span className="ml-auto inline-flex items-baseline gap-1.5 text-xs font-semibold text-[color:var(--text-secondary)]">
              <span>OI {row.oi === null ? dash : oiWords(row.oi)}</span>
              <Change value={row.oiChangePct} decimals={1} />
            </span>
          </span>
        </Link>
        <button
          type="button"
          onClick={() => onMore(row.key)}
          aria-haspopup="dialog"
          className="inline-flex min-h-12 w-12 shrink-0 items-center justify-center text-[color:var(--text-secondary)] outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
        >
          <MoreVertical aria-hidden="true" className="size-5" />
          <span className="sr-only">More for {name}</span>
        </button>
      </li>
    )
  },
  (before, after) =>
    before.onMore === after.onMore &&
    before.row.key === after.row.key &&
    before.row.ltp === after.row.ltp &&
    before.row.changePct === after.row.changePct &&
    before.row.oi === after.row.oi &&
    before.row.oiChangePct === after.row.oiChangePct &&
    before.row.state === after.row.state &&
    before.row.newToday === after.row.newToday
)

const Calendar = memo(MarketCalendarSource)

const CHIP =
  'inline-flex min-h-12 shrink-0 items-center gap-1.5 rounded-full border px-4 text-sm font-semibold whitespace-nowrap outline-none focus-visible:ring-2 focus-visible:ring-ring'

function Chips({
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

export function BuildupBoard({
  record,
}: {
  /** Reads yesterday's open interest; left out, the board asks nothing and says it is not kept. */
  record?: RecordReader
}) {
  const [query, setQuery] = useSearchParams()
  const navigate = useNavigate()
  const access = usePriceAccess()
  const ready = access.state === 'ready'
  const [market, setMarket] = useState<MarketCalendar>(CALENDAR_LOADING)
  const day = useIstDay()
  const { isOpen } = useMarketOpen(market)
  const now = useNow()
  const sheets = useSheets()
  const marketOpen = isOpen('NFO')
  const board = useBuildupBoard({ marketOpen, now, enabled: ready, record })
  const filter = filterOf(query.get('state'))
  const known = board.record.kind === 'ok'

  const pick = useCallback(
    (next: Filter) => {
      const params = new URLSearchParams(query)
      if (next === 'all') params.delete('state')
      else params.set('state', next)
      setQuery(params, { replace: true })
    },
    [query, setQuery]
  )
  const openRow = useCallback((key: string) => sheets.open({ sheet: 'row', key }), [sheets.open])

  const counts = useMemo(() => (known ? countStates(board.rows) : null), [known, board.rows])
  const shown = useMemo(() => rankRows(board.rows, filter), [board.rows, filter])

  const open = sheets.sheet?.sheet === 'row' ? sheets.sheet.key : null
  const opened = open ? (board.rows.find((each) => each.key === open) ?? null) : null
  const sheetRow = opened
    ? liveRow(
        {
          exchange: opened.exchange,
          symbol: opened.symbol,
          key: opened.key,
          name: opened.symbol,
          lot: null,
          tick: null,
          expiry: opened.expiry,
          isin: null,
        },
        null,
        now,
        { lines: board.lines, directions: board.directions, feed: board.feed, now, marketOpen }
      )
    : null
  const ticket = sheets.sheet?.sheet === 'ticket' ? sheets.sheet.order : null
  const alert = sheets.sheet?.sheet === 'alert' ? sheets.sheet.alert : null
  const list = board.list

  return (
    <div data-buildup-board="true" className="flex flex-col gap-3">
      <Calendar key={day} onChange={setMarket} />
      <header className="flex flex-col gap-1">
        <div className="flex items-center justify-between gap-2">
          <h1 className="sd-display text-[1.75rem] leading-none font-bold">Build-up</h1>
          <Link to="/options" className={QUIET}>
            Option chain
          </Link>
        </div>
        {ready && (
          <>
            <p className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
              <span className={NOTE}>Stock and index futures</span>
              <LiveLine line={board.line} now={now} />
            </p>
            <p data-buildup-record={board.record.kind} className={NOTE}>
              {recordWords(board.record)}
            </p>
          </>
        )}
      </header>

      {!ready ? (
        <AccessNotice access={access} />
      ) : list.state === 'reading' ? (
        <output data-buildup-list="reading" className={NOTE}>
          Reading the list of futures.
        </output>
      ) : list.state !== 'ok' ? (
        <div data-buildup-list={list.state} className="flex flex-col items-start">
          <p className={NOTE}>
            {list.words ?? 'The list of futures could not be read. Try again in a moment.'}
          </p>
          <button type="button" onClick={board.refresh} className={QUIET}>
            Try again
          </button>
        </div>
      ) : (
        <>
          <Chips filter={filter} total={board.rows.length} counts={counts} onPick={pick} />
          <details className="text-sm text-[color:var(--text-secondary)]">
            <summary className="inline-flex min-h-12 cursor-pointer items-center font-semibold text-[color:var(--brand)] underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring">
              What the states mean
            </summary>
            <ul className="flex flex-col gap-1 pb-2">
              {NAMED.map((state) => (
                <li key={state}>{STATE_HELP[state]}</li>
              ))}
              <li>
                A state is named once the price has moved 0.1% from the previous close and open
                interest 1% from the last session's record. {TODAY_SO_FAR}
              </li>
            </ul>
          </details>
          {list.leftOut > 0 && (
            <p data-buildup-left-out="true" className={NOTE}>
              {list.leftOut} more {list.leftOut === 1 ? 'future is' : 'futures are'} listed and not
              followed here: the board follows {board.rows.length} at a time.
            </p>
          )}
          {shown.length === 0 ? (
            <p data-buildup-empty="true" className={NOTE}>
              {known
                ? `No future is in ${STATE_WORDS[filter === 'all' ? 'none' : filter].toLowerCase()} just now.`
                : 'A state is named only once yesterday’s open interest is known. All shows every future.'}
            </p>
          ) : (
            <ul
              aria-label="Futures"
              className="rounded-[1.125rem] border border-[color:var(--border-subtle)] bg-card shadow-[var(--shadow-card)]"
            >
              {shown.map((row) => (
                <Row key={row.key} row={row} onMore={openRow} />
              ))}
            </ul>
          )}
        </>
      )}

      <SymbolSheet
        row={sheetRow}
        listName="Build-up"
        apiKey={access.apiKey}
        marketOpen={marketOpen}
        feed={board.feed}
        now={now}
        onClose={sheets.close}
        onOrder={(order) => sheets.open({ sheet: 'ticket', order })}
        onAlert={(prefill) => sheets.open({ sheet: 'alert', alert: prefill })}
      />
      {alert && (
        <Suspense fallback={null}>
          <AlertFormSheet
            prefill={alert}
            onClose={sheets.close}
            onSaved={(saved) => {
              sheets.close()
              toastAlertSet(saved, navigate)
            }}
          />
        </Suspense>
      )}
      {/* The app's own order ticket, opened by the sheet's Buy and Sell: no order code here. */}
      <PlaceOrderDialog
        open={ticket !== null}
        onOpenChange={(next) => {
          if (!next) sheets.close()
        }}
        symbol={ticket?.item.symbol ?? ''}
        exchange={ticket?.item.exchange ?? ''}
        action={ticket?.action ?? 'BUY'}
        lotSize={ticket?.contract.lotSize ?? 1}
        tickSize={ticket?.contract.tickSize ?? 0.05}
        product={ticket?.product}
        strategy="Build-up"
      />
    </div>
  )
}
