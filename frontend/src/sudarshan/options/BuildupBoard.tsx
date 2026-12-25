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
import { Info, MoreVertical } from 'lucide-react'
import { lazy, memo, Suspense, useCallback, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { PlaceOrderDialog } from '@/components/trading/PlaceOrderDialog'
import { cn } from '@/lib/utils'
import { AccessNotice } from '@/sudarshan/AccessNotice'
import { usePriceAccess } from '@/sudarshan/access'
import { toastAlertSet } from '@/sudarshan/alerts/AlertForm'
import { chartPath } from '@/sudarshan/chart/prefs'
import { formatPrice } from '@/sudarshan/dashboard/format'
import { useMarketOpen, useNow } from '@/sudarshan/dashboard/hooks'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import {
  CALENDAR_LOADING,
  type MarketCalendar,
  MarketCalendarSource,
  useIstDay,
} from '@/sudarshan/dashboard/MarketCalendar'
import { HeldContext } from '@/sudarshan/ticket/held'
import { useHeldTickets } from '@/sudarshan/ticket/useHeldTickets'
import { SymbolSheet } from '@/sudarshan/watchlist/SymbolSheet'
import { Change, Chips, dash, filterOf, StatesHelp, StateTag } from './BuildupParts'
import { BuildupStrikes, INDEX_CHOICES, indexChoice } from './BuildupStrikes'
import { countStates, type Filter, rankRows, STATE_WORDS } from './buildup'
import { futureName, NOTHING_YET, noFigureWords, recordWords, rolledWords } from './buildupWords'
import { liveRow } from './StrikeEntry'
import { useSheets } from './sheets'
import { type BoardRow, type RecordReader, useBuildupBoard } from './useBuildupBoard'
import { useSteadyOrder } from './useSteadyOrder'
import { oiWords } from './words'

const AlertFormSheet = lazy(() =>
  import('@/sudarshan/alerts/AlertForm').then((module) => ({ default: module.AlertFormSheet }))
)

const QUIET =
  'inline-flex min-h-12 items-center rounded-sm text-sm font-semibold text-[color:var(--brand)] underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring'
const NOTE = 'text-sm font-semibold text-[color:var(--text-secondary)]'
const HELP_ID = 'buildup-states'

const Row = memo(
  function Row({
    row,
    noFigure,
    onMore,
  }: {
    row: BoardRow
    /** What a row with no figure in the record says ("no figure from Fri 4 Dec"). */
    noFigure: string | null
    onMore: (key: string) => void
  }) {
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
            <StateTag state={row.state} noFigure={row.noFigure ? noFigure : null} />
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
    before.noFigure === after.noFigure &&
    before.row.key === after.row.key &&
    before.row.ltp === after.row.ltp &&
    before.row.changePct === after.row.changePct &&
    before.row.oi === after.row.oi &&
    before.row.oiChangePct === after.row.oiChangePct &&
    before.row.state === after.row.state &&
    before.row.noFigure === after.row.noFigure
)

const Calendar = memo(MarketCalendarSource)

export function BuildupBoard({
  record,
}: {
  /** Reads the last session's open interest; left out, the screener's `oi_record`. */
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
  const [help, setHelp] = useState(false)
  const sheets = useSheets()
  const marketOpen = isOpen('NFO')
  // N6.5: `&of=NIFTY` is the same board by strike; the futures are then let go.
  const index = indexChoice(query.get('of'))
  const board = useBuildupBoard({ marketOpen, now, enabled: ready && index === null, record })
  const filter = filterOf(query.get('state'))
  const known = board.record.kind === 'ok'
  const noFigure = noFigureWords(board.record)

  const pick = useCallback(
    (next: Filter) => {
      const params = new URLSearchParams(query)
      if (next === 'all') params.delete('state')
      else params.set('state', next)
      setQuery(params, { replace: true })
    },
    [query, setQuery]
  )
  const pickView = useCallback(
    (of: string | null) => {
      const params = new URLSearchParams(query)
      if (of === null) params.delete('of')
      else params.set('of', of)
      params.delete('state')
      setQuery(params, { replace: true })
    },
    [query, setQuery]
  )
  const openRow = useCallback((key: string) => sheets.open({ sheet: 'row', key }), [sheets.open])

  // A count only once something is measured: every row a dash counts nothing, never 0 (M5).
  const measured = useMemo(
    () => board.rows.some((row) => row.ltp !== null || row.oi !== null),
    [board.rows]
  )
  const counts = useMemo(
    () => (known && measured ? countStates(board.rows) : null),
    [known, measured, board.rows]
  )
  // The rows keep their places near a finger, and are ranked again at a quiet moment (v0.26.0).
  const rank = useCallback((rows: readonly BoardRow[]) => rankRows(rows, filter), [filter])
  const shown = useSteadyOrder({ rows: board.rows, rank, scope: `${filter}|${known}`, now })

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
  // v0.25.0: an order on something already held uses its product (`ticket/held.ts`). The
  // positions are read while a future's sheet or its ticket is open, and the sheet reads them.
  const held = useHeldTickets({
    apiKey: access.apiKey,
    enabled: ready && (open !== null || ticket !== null),
  })
  const list = board.list

  return (
    <div data-buildup-board="true" className="flex flex-col gap-2">
      <Calendar key={day} onChange={setMarket} />
      {/* v0.26.0: one line of words under the title, so the list starts high on a phone. */}
      <header className="flex flex-col gap-1">
        <div className="flex items-center gap-1">
          <h1 className="sd-display mr-auto text-[1.75rem] leading-none font-bold">Build-up</h1>
          <button
            type="button"
            aria-expanded={help}
            aria-controls={help ? HELP_ID : undefined}
            onClick={() => setHelp((shown) => !shown)}
            className={cn(
              'inline-flex size-12 shrink-0 items-center justify-center rounded-full text-[color:var(--brand)] outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring',
              help && 'bg-[color:var(--primary-tint)]'
            )}
          >
            <Info aria-hidden="true" className="size-5" />
            <span className="sr-only">What the states mean</span>
          </button>
          <Link to="/options" className={QUIET}>
            Option chain
          </Link>
        </div>
        {ready && index === null && (
          <p className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs font-semibold text-[color:var(--text-secondary)]">
            <LiveLine line={board.line} now={now} />
            <span data-buildup-record={board.record.kind}>{recordWords(board.record)}</span>
          </p>
        )}
        <ul aria-label="Board" className="flex gap-2 overflow-x-auto pb-1">
          {[
            { of: null as string | null, label: 'Futures' },
            ...INDEX_CHOICES.map((each) => ({
              of: each.underlying as string | null,
              label: `${each.underlying} strikes`,
            })),
          ].map((each) => {
            const chosen = (index?.underlying ?? null) === each.of
            return (
              <li key={each.label} className="shrink-0">
                <button
                  type="button"
                  aria-pressed={chosen}
                  onClick={() => pickView(each.of)}
                  className={cn(
                    'inline-flex min-h-12 items-center rounded-[0.75rem] border px-3 text-sm font-semibold whitespace-nowrap outline-none focus-visible:ring-2 focus-visible:ring-ring',
                    chosen
                      ? 'border-[color:var(--brand)] bg-[color:var(--primary-tint)] font-bold text-primary underline underline-offset-4'
                      : 'border-input bg-card text-foreground hover:bg-accent'
                  )}
                >
                  {each.label}
                </button>
              </li>
            )
          })}
        </ul>
        {help && <StatesHelp id={HELP_ID} futures={index === null} />}
      </header>

      {!ready ? (
        <AccessNotice access={access} />
      ) : index !== null ? (
        <BuildupStrikes
          key={index.underlying}
          underlying={index.underlying}
          exchange={index.exchange}
          apiKey={access.apiKey}
          isOpen={isOpen}
          now={now}
          filter={filter}
          onPick={pick}
        />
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
          {board.rows.length > 0 && !measured && !marketOpen && (
            <p data-buildup-nothing-yet="true" className={NOTE}>
              {NOTHING_YET}
            </p>
          )}
          {known && list.rolled > 0 && (
            <p data-buildup-rolled="true" className={NOTE}>
              {rolledWords(list.rolled)}
            </p>
          )}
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
                : 'A state is named only once the last session’s open interest is known. All shows every future.'}
            </p>
          ) : (
            <ul
              aria-label="Futures"
              className="rounded-[1.125rem] border border-[color:var(--border-subtle)] bg-card shadow-[var(--shadow-card)]"
            >
              {shown.map((row) => (
                <Row key={row.key} row={row} noFigure={noFigure} onMore={openRow} />
              ))}
            </ul>
          )}
        </>
      )}

      <HeldContext.Provider value={held.book}>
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
      </HeldContext.Provider>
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
        {...held.ticket}
      />
    </div>
  )
}
