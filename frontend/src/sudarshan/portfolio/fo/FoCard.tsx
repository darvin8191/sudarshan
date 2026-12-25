// SUDARSHAN M7.20 (v0.26.0): futures and options in the owner's own tab, a class of its own under
// the holdings. What is open moves with ticks newer than the read (`useTabLive`: one draw a frame,
// no polling) and "Real-time" shows only while they arrive; what has expired waits, in words, for
// the settlement the owner confirms. None of it is in the tab's value, allocation or return.
import { useQuery } from '@tanstack/react-query'
import { ChevronDown, ChevronUp, Clock, Pencil, Plus, RefreshCw } from 'lucide-react'
import { useId, useMemo, useState } from 'react'
import { cn } from '@/lib/utils'
import { useBookSync } from '@/sudarshan/books/useBookSync'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import type { MarketOpen } from '@/sudarshan/dashboard/live'
import { getFo, PortfolioError, problemOf } from '../api'
import { LIVE_CAP } from '../liveTab'
import { Signed } from '../Signed'
import { SECONDARY } from '../sheets/TabFields'
import { PORTFOLIO_KEY } from '../tab/ActivityTab'
import { dayText, priceText, quantityText, rupeesText } from '../tab/format'
import type { Account, FoBook, FoClosed, FoContract, FoEntry, FoPosition } from '../types'
import { useTabLive } from '../useTabLive'
import type { ValuationFixed } from '../valuation'
import { FoSheet, type FoTarget } from './FoSheet'
import { type FoRow, pnlOf, rowsOf, sideText, totalOf } from './positions'
import { SettleSheet, type SettleTarget } from './SettleSheet'

export const APART =
  'Kept apart: none of this is in the value, allocation or return of this tab. The tax paper counts it as business income.'
const CARD = 'rounded-[1.125rem] border bg-card px-4 py-3.5 shadow-[var(--shadow-card)]'
const LABEL = 'text-xs font-semibold text-muted-foreground'
const QUIET = 'text-xs text-[color:var(--text-tertiary)]'
const LINK =
  'inline-flex min-h-12 items-center gap-1.5 text-sm font-semibold text-[color:var(--brand)] outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50'
const NO_ROWS: readonly FoRow[] = []
/** The sums of a tab that a position does not have. */
const NOTHING: ValuationFixed = {
  realised_paise: 0,
  income_paise: 0,
  fees_paise: 0,
  money_in_paise: 0,
  money_out_paise: 0,
  closed_today_paise: 0,
  closed_today_base_paise: 0,
  liabilities_paise: 0,
}

export const foOptions = (tabId: number) => ({
  queryKey: [...PORTFOLIO_KEY, 'fo', tabId] as const,
  queryFn: async ({ signal }: { signal: AbortSignal }): Promise<FoBook> => {
    const result = await getFo(tabId, signal)
    if (!result.enabled)
      throw new PortfolioError({ code: 'unavailable', message: result.message, entryId: null })
    return result.data
  },
  retry: false,
  refetchOnWindowFocus: false,
})

function Figure({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <span className={LABEL}>{label}</span>
      <span className="text-[0.9375rem] font-bold">{children}</span>
    </div>
  )
}

/** An open position: what it is, what it was opened at, the price and what it has made. */
function Open({ row, account, stale }: { row: FoRow; account: string | null; stale: boolean }) {
  const { position, contract } = row
  const made = pnlOf(position, row.price.price_u)
  return (
    <li className="flex flex-col gap-1 border-t border-[color:var(--divider)] py-2.5">
      <div className="flex items-baseline justify-between gap-3">
        <span className="min-w-0 text-sm font-semibold break-words">{contract.name}</span>
        {made === null ? (
          <span className="shrink-0 text-sm text-[color:var(--text-secondary)]">Not known yet</span>
        ) : (
          <Signed paise={made} stale={stale} className="shrink-0 text-[0.9375rem] font-bold" />
        )}
      </div>
      <div className="flex flex-wrap justify-between gap-x-3 text-sm text-[color:var(--text-secondary)]">
        <span>
          {sideText(position, contract.lot_size)}
          {account && ` · ${account}`}
        </span>
        <span>
          {position.side === 'long' ? 'Bought at ' : 'Sold at '}
          {priceText(position.avg_price_u)} ·{' '}
          {row.price.price_u === null ? 'No price yet' : `Now ${priceText(row.price.price_u)}`}
        </span>
      </div>
      {row.price.price_u !== null && position.fresh.words && row.price === position.price && (
        <span className={QUIET}>{position.fresh.words}</span>
      )}
      {!contract.listed && (
        <span className={QUIET}>It is not in today’s list of contracts, so no price comes.</span>
      )}
    </li>
  )
}

function ToSettle({
  position,
  contract,
  onSettle,
}: {
  position: FoPosition
  contract: FoContract
  onSettle: () => void
}) {
  return (
    <li className="flex flex-col gap-1.5 rounded-[0.875rem] border border-[color:var(--warning-text)] bg-[color:var(--gold-tint)] px-3 py-2.5">
      <span className="text-sm font-semibold break-words">{contract.name}</span>
      <span className="flex gap-1.5 text-sm text-[color:var(--warning-text)]">
        <Clock aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
        <span>
          {sideText(position, contract.lot_size)}, expired on {dayText(contract.expiry)}. Its profit
          or loss is not known until you enter the settlement.
        </span>
      </span>
      <button type="button" className={cn(SECONDARY, 'self-start')} onClick={onSettle}>
        Enter the settlement
      </button>
    </li>
  )
}

/** A list that opens on a tap: the trades, and the contracts that are closed. */
function Fold({ title, children }: { title: string; children: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  const Icon = open ? ChevronUp : ChevronDown
  return (
    <div className="border-t border-[color:var(--divider)]">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        className={cn(LINK, 'w-full justify-between')}
        onClick={() => setOpen((was) => !was)}
      >
        {title}
        <Icon aria-hidden="true" className="size-4" />
      </button>
      {open && <div id={id}>{children}</div>}
    </div>
  )
}

function Closed({
  closed,
  contract,
  onSettle,
}: {
  closed: FoClosed
  contract: FoContract
  onSettle: () => void
}) {
  return (
    <li className="flex flex-col gap-0.5 border-t border-[color:var(--divider)] py-2">
      <div className="flex items-baseline justify-between gap-3">
        <span className="min-w-0 text-sm font-semibold break-words">{contract.name}</span>
        <Signed paise={closed.pnl_paise} className="shrink-0 text-sm font-bold" />
      </div>
      <span className={QUIET}>
        {quantityText(closed.qty_u)} units, last closed on {dayText(closed.last_day)}
      </span>
      {contract.settle_price_u !== null && (
        <button type="button" className={cn(LINK, 'self-start')} onClick={onSettle}>
          Settled at {priceText(contract.settle_price_u)}. Change
        </button>
      )}
    </li>
  )
}

function Trade({
  entry,
  contract,
  onEdit,
}: {
  entry: FoEntry
  contract: FoContract
  onEdit: () => void
}) {
  return (
    <li className="flex items-center justify-between gap-2 border-t border-[color:var(--divider)] py-1">
      <span className="flex min-w-0 flex-col">
        <span className="text-sm font-semibold break-words">{contract.name}</span>
        <span className="text-sm text-[color:var(--text-secondary)]">
          {dayText(entry.trade_date)} · {entry.side === 'BUY' ? 'Bought' : 'Sold'} {entry.lots}{' '}
          {entry.lots === 1 ? 'lot' : 'lots'} at {priceText(entry.price_u)}
        </span>
        {entry.note && <span className={cn(QUIET, 'break-words')}>{entry.note}</span>}
      </span>
      <button
        type="button"
        aria-label={`Change the trade of ${dayText(entry.trade_date)} in ${contract.name}`}
        className="inline-flex size-12 shrink-0 items-center justify-center rounded-full text-[color:var(--brand)] outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50"
        onClick={onEdit}
      >
        <Pencil aria-hidden="true" className="size-4.5" />
      </button>
    </li>
  )
}

function Loaded({
  book,
  accounts,
  marketOpen,
  onOpen,
  onSettle,
}: {
  book: FoBook
  accounts: readonly Account[]
  marketOpen: MarketOpen
  onOpen: (target: FoTarget) => void
  onSettle: (target: SettleTarget) => void
}) {
  const rows = useMemo(() => rowsOf(book), [book])
  const live = useTabLive({
    rows: rows.length === 0 ? NO_ROWS : rows,
    fixed: NOTHING,
    readAt: book.read_at,
    marketOpen,
    enabled: rows.length > 0,
  })
  const contracts = new Map(book.contracts.map((c) => [c.id, c]))
  const total = totalOf(live.rows)
  const several = new Set(book.positions.map((p) => p.account_id)).size > 1
  const nameOf = (id: number): string => accounts.find((a) => a.id === id)?.name ?? 'An account'
  const moving = rows.some((r) => r.contract.listed)
  const waiting = book.positions.filter((p) => p.state === 'to_settle')
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className={LABEL}>Futures and options</h3>
        {moving && <LiveLine line={live.line} now={live.now} />}
      </div>
      <div className="grid grid-cols-2 gap-3">
        {rows.length > 0 && (
          <Figure label="Open now">
            {total.pnl === null ? 'Not known yet' : <Signed paise={total.pnl} />}
          </Figure>
        )}
        {book.booked_paise !== null && (
          <Figure label="Booked, before charges">
            <Signed paise={book.booked_paise} />
          </Figure>
        )}
        {book.charges_paise > 0 && (
          <Figure label="Charges">{rupeesText(book.charges_paise)}</Figure>
        )}
      </div>
      {total.unpriced > 0 && total.pnl !== null && (
        <p className="text-sm text-[color:var(--text-secondary)]">
          {total.unpriced} open position{total.unpriced === 1 ? ' has' : 's have'} no price yet and{' '}
          {total.unpriced === 1 ? 'is' : 'are'} not in that figure.
        </p>
      )}
      {waiting.length > 0 && (
        <ul aria-label="To settle" className="flex flex-col gap-2">
          {waiting.map((p) => {
            const contract = contracts.get(p.contract_id)
            return contract ? (
              <ToSettle
                key={`${p.contract_id}:${p.account_id}`}
                position={p}
                contract={contract}
                onSettle={() => onSettle({ contract, suggestedU: p.suggested_u })}
              />
            ) : null
          })}
        </ul>
      )}
      {live.rows.length > 0 && (
        <ul aria-label="Open positions">
          {live.rows.map((row) => (
            <Open
              key={`${row.contract.id}:${row.position.account_id}`}
              row={row}
              account={several ? nameOf(row.position.account_id) : null}
              stale={live.stale(row)}
            />
          ))}
        </ul>
      )}
      {live.capped > 0 && (
        <p className={QUIET}>
          {live.capped} positions past the first {LIVE_CAP} keep the price of the last read.
        </p>
      )}
      {book.closed.length > 0 && (
        <Fold title={`Closed contracts (${book.closed.length})`}>
          <ul aria-label="Closed contracts">
            {book.closed.map((c) => {
              const contract = contracts.get(c.contract_id)
              return contract ? (
                <Closed
                  key={`${c.contract_id}:${c.account_id}`}
                  closed={c}
                  contract={contract}
                  onSettle={() => onSettle({ contract, suggestedU: null })}
                />
              ) : null
            })}
          </ul>
        </Fold>
      )}
      <Fold title={`Trades (${book.entries.length})`}>
        <ul aria-label="F&O trades">
          {book.entries.map((e) => {
            const contract = contracts.get(e.contract_id)
            return contract ? (
              <Trade
                key={e.id}
                entry={e}
                contract={contract}
                onEdit={() => onOpen({ kind: 'edit', entry: e, contract })}
              />
            ) : null
          })}
        </ul>
      </Fold>
      <p className={QUIET}>{APART}</p>
    </>
  )
}

export function FoCard({
  tabId,
  accounts,
  marketOpen,
}: {
  tabId: number
  accounts: readonly Account[]
  marketOpen: MarketOpen
}) {
  const [target, setTarget] = useState<FoTarget | null>(null)
  const [settling, setSettling] = useState<SettleTarget | null>(null)
  const query = useQuery(foOptions(tabId))
  const { refetch } = query
  useBookSync(() => refetch(), { events: [], resyncMs: null })
  const book = query.data
  if (book === undefined && !query.isError) return null // the tab itself is still loading
  return (
    <section aria-label="Futures and options" className={cn(CARD, 'flex flex-col gap-3')}>
      {book === undefined ? (
        <>
          <h3 className={LABEL}>Futures and options</h3>
          <p className="text-sm text-[color:var(--text-secondary)]" aria-live="polite">
            {problemOf(query.error).message}
          </p>
          <button
            type="button"
            className={cn(SECONDARY, 'self-start')}
            onClick={() => void refetch()}
          >
            <RefreshCw aria-hidden="true" className="size-4" />
            Read F&O again
          </button>
        </>
      ) : book.contracts.length === 0 ? (
        <>
          <h3 className={LABEL}>Futures and options</h3>
          <p className="text-sm text-[color:var(--text-secondary)]">
            None in this tab. You can enter F&O trades you made at another broker.
          </p>
        </>
      ) : (
        <Loaded
          book={book}
          accounts={accounts}
          marketOpen={marketOpen}
          onOpen={setTarget}
          onSettle={setSettling}
        />
      )}
      {book !== undefined && (
        <button
          type="button"
          className={cn(SECONDARY, 'self-start')}
          onClick={() => setTarget({ kind: 'new' })}
        >
          <Plus aria-hidden="true" className="size-4" />
          Add an F&O trade
        </button>
      )}
      <FoSheet target={target} onClose={() => setTarget(null)} tabId={tabId} accounts={accounts} />
      <SettleSheet target={settling} onClose={() => setSettling(null)} />
    </section>
  )
}
