// SUDARSHAN P6 D5 (M8.15): the lists the account owner shares with a member, read only, and since
// v0.27.0 the member's own small list, where the owner switched it on for them. One list at a time
// behind chips; each row is a symbol, its last price and the day's change. A shared list has no
// add, no reorder, no Buy or Sell, no option chain and no depth. The member's own list takes a
// symbol on or off, and nothing else: it has no figure of the owner's and nothing to order with.
//
// Prices tick on the family socket, up to the socket's cap of symbols in screen order: a row
// past it says "Not real-time · too many symbols open" instead of a price (rule 7), and a
// screen whose feed is not delivering says so in the status line, never "Real-time". A list's
// own membership is not market data: it is read when the screen opens and re-read once a minute.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, X } from 'lucide-react'
import { type ReactNode, useMemo, useState } from 'react'
import { cn } from '@/lib/utils'
import {
  EmptyCard,
  Last,
  LoadingCards,
  ProblemCard,
  SignedPercent,
} from '@/sudarshan/books/cards/parts'
import { NotRealTime } from '@/sudarshan/books/cards/readOnlyParts'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import { describe } from '@/sudarshan/watchlist/rows'
import { familyApi } from '../api'
import { FamilyLink } from '../base'
import { FindSymbol, pairOf as keyOf } from '../FindSymbol'
import { useFamilyFeed } from '../familyManager'
import { familyMarketOpen } from '../feedLine'
import { OUTLINE, Problem } from '../forms'
import { useSay } from '../lang'
import { chartPath } from '../navigation'
import { useShows } from '../session'
import { LIMITS, type ListRow, type OwnList } from '../types'
import { useFamilyScreen } from '../useBook'
import { useSend, wordsOf } from '../useSend'
import { useViewerLive } from '../useViewerLive'

/** The list's own membership is re-read this often: it is not market data (rule 7). */
export const LIST_REREAD_MS = 60_000

const LISTS_KEY = ['family', 'watchlists'] as const
const OWN_KEY = ['family', 'own_list'] as const
const listKey = (id: number) => ['family', 'watchlist', id] as const
const OWN = 'own'

function Row({
  row,
  ltp,
  prevClose,
  tick,
  stale,
  capped,
  chart,
  remove,
}: {
  row: ListRow
  ltp: number | null
  prevClose: number | null
  tick: 'up' | 'down' | null
  stale: boolean
  capped: boolean
  /** Where the owner switched charts on: the row opens its symbol's, and this is what it says. */
  chart?: string
  /** On the member's own list only: takes the row off it. */
  remove?: { label: string; onClick: () => void; disabled: boolean }
}) {
  const named = describe(row.symbol, row.exchange)
  const percent =
    ltp !== null && prevClose !== null && prevClose > 0
      ? ((ltp - prevClose) / prevClose) * 100
      : null
  return (
    <li
      data-symbol={row.symbol}
      data-stale={stale || undefined}
      className={cn(
        'flex min-h-14 w-full items-center rounded-[1rem] border bg-card shadow-[var(--shadow-card)]',
        remove ? 'pl-4' : 'px-4'
      )}
    >
      <RowBody row={row} chart={chart}>
        <span className="flex items-baseline justify-between gap-3">
          <span
            className="min-w-0 truncate text-[0.9375rem] leading-tight font-semibold"
            title={row.symbol}
          >
            {named.title}
          </span>
          {!capped && (
            <Last
              value={ltp}
              tick={tick}
              stale={stale}
              exchange={row.exchange}
              label={null}
              className="text-base"
            />
          )}
        </span>
        <span className="flex items-baseline justify-between gap-3 text-xs leading-tight font-medium text-[color:var(--text-tertiary)]">
          <span className="min-w-0 truncate">
            {row.name && row.name !== row.symbol ? `${row.name} · ` : ''}
            {named.detail}
          </span>
          {!capped && <SignedPercent value={percent} stale={stale} className="font-semibold" />}
        </span>
        {capped && <NotRealTime readAt={null} />}
      </RowBody>
      {remove && (
        <button
          type="button"
          aria-label={remove.label}
          disabled={remove.disabled}
          onClick={remove.onClick}
          className="flex size-12 shrink-0 items-center justify-center rounded-xl text-[color:var(--text-tertiary)] outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
        >
          <X aria-hidden="true" className="size-5" />
        </button>
      )}
    </li>
  )
}

const BODY = 'flex min-h-14 min-w-0 flex-1 flex-col justify-center gap-1 py-2.5'

/** A row's own lines: a link to its chart where charts are switched on, else just the lines. */
function RowBody({ row, chart, children }: { row: ListRow; chart?: string; children: ReactNode }) {
  if (!chart) return <span className={BODY}>{children}</span>
  return (
    <FamilyLink
      to={chartPath(row)}
      aria-label={chart}
      className={cn(
        BODY,
        'rounded-[0.75rem] outline-none focus-visible:ring-2 focus-visible:ring-ring'
      )}
    >
      {children}
    </FamilyLink>
  )
}

/** The member's own list: its rows, and the two writes it has. Read only while it is switched on. */
function useOwnList(on: boolean) {
  const say = useSay()
  const client = useQueryClient()
  const [removed, setRemoved] = useState<ListRow | null>(null)
  const list = useQuery({
    queryKey: OWN_KEY,
    queryFn: () => familyApi.ownList(),
    enabled: on,
    retry: false,
    staleTime: 0,
    refetchOnMount: 'always',
    refetchInterval: LIST_REREAD_MS,
  })
  const sending = useSend(say)
  const write = async (run: () => Promise<OwnList>): Promise<boolean> => {
    const now = await sending.send(run)
    if (!now) return false
    await client.cancelQueries({ queryKey: OWN_KEY }) // a read made before the write is older
    client.setQueryData(OWN_KEY, now)
    return true
  }
  const pair = (row: ListRow) => ({ symbol: row.symbol, exchange: row.exchange })
  return {
    list,
    removed,
    pending: sending.pending,
    problem: sending.problem,
    clear: sending.clear,
    add: async (row: ListRow) => {
      if (await write(() => familyApi.ownAdd(pair(row)))) setRemoved(null)
    },
    remove: async (row: ListRow) => {
      if (await write(() => familyApi.ownRemove(pair(row)))) setRemoved(row)
    },
  }
}

function Chip({
  on,
  name,
  count,
  onClick,
}: {
  on: boolean
  name: string
  count: number
  onClick: () => void
}) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onClick}
      className="group flex min-h-12 shrink-0 items-center outline-none"
    >
      <span
        className={cn(
          'flex h-9 items-center gap-1.5 rounded-full border px-3.5 text-sm group-focus-visible:ring-2 group-focus-visible:ring-ring',
          on
            ? 'border-primary bg-[color:var(--primary-tint)] font-bold text-primary'
            : 'border-input bg-card font-semibold text-[color:var(--text-secondary)]'
        )}
      >
        {name}
        <span className="tabular-nums">{count}</span>
      </span>
    </button>
  )
}

export default function FamilyWatchlist() {
  useFamilyScreen('watchlist')
  const say = useSay()
  const { own_list: ownOn, chart: chartOn } = useShows()
  const feed = useFamilyFeed().state
  const marketOpen = useMemo(() => familyMarketOpen(feed), [feed])
  const lists = useQuery({
    queryKey: LISTS_KEY,
    queryFn: () => familyApi.watchlists(),
    retry: false,
    staleTime: 0,
    refetchOnMount: 'always',
    refetchInterval: LIST_REREAD_MS,
  })
  const own = useOwnList(ownOn)
  const [finding, setFinding] = useState(false)
  const [chosen, setChosen] = useState<number | typeof OWN | null>(null)
  const available = lists.data ?? []
  // A list the owner stopped sharing falls back to the first one that is left; with none shared,
  // the member's own list is the screen.
  const shared = available.find((each) => each.id === chosen) ?? available[0] ?? null
  const mine = ownOn && (chosen === OWN || (shared === null && !lists.isPending && !lists.error))
  const selected = mine ? null : shared
  const view = useQuery({
    queryKey: listKey(selected?.id ?? -1),
    queryFn: () => familyApi.watchlist(selected?.id ?? -1),
    enabled: selected !== null,
    retry: false,
    staleTime: 0,
    refetchOnMount: 'always',
    refetchInterval: LIST_REREAD_MS,
  })
  const read = mine ? own.list : view
  const rows = useMemo(() => read.data?.rows ?? [], [read.data])
  const instruments = useMemo(
    () => rows.map((row) => ({ symbol: row.symbol, exchange: row.exchange })),
    [rows]
  )
  const live = useViewerLive({ instruments, marketOpen })
  const name = mine ? say('ownTitle') : (selected?.name ?? '')
  const most = own.list.data?.most ?? LIMITS.own_symbols
  const ownRows = own.list.data?.rows ?? []

  let content
  if (!mine && lists.isPending) {
    content = <LoadingCards />
  } else if (!mine && lists.error && available.length === 0) {
    content = (
      <ProblemCard message={wordsOf(lists.error, say)} onRetry={() => void lists.refetch()} />
    )
  } else if (!mine && selected === null) {
    content = <EmptyCard title={say('noLists')} />
  } else if (read.isPending) {
    content = <LoadingCards />
  } else if (read.error && rows.length === 0) {
    content = <ProblemCard message={wordsOf(read.error, say)} onRetry={() => void read.refetch()} />
  } else if (rows.length === 0) {
    content = mine ? (
      <EmptyCard title={say('ownEmpty')} hint={say('ownEmptyHint')} />
    ) : (
      <EmptyCard title={say('listEmpty')} hint={say('listEmptyHint')} />
    )
  } else {
    content = (
      <ul aria-label={name} className="flex flex-col gap-2">
        {rows.map((row) => {
          const tick = live.ticks.get(keyOf(row))
          return (
            <Row
              key={keyOf(row)}
              row={row}
              ltp={tick?.ltp ?? null}
              prevClose={tick?.prev_close ?? null}
              tick={live.directions.get(keyOf(row)) ?? null}
              stale={live.stale({ symbol: row.symbol, exchange: row.exchange })}
              capped={live.capped.has(keyOf(row))}
              chart={chartOn ? say('chartOpen', { symbol: row.symbol }) : undefined}
              remove={
                mine
                  ? {
                      label: say('ownRemove', { symbol: row.symbol }),
                      onClick: () => void own.remove(row),
                      disabled: own.pending,
                    }
                  : undefined
              }
            />
          )
        })}
      </ul>
    )
  }

  return (
    <div className="flex flex-col gap-3">
      <p className="px-1 text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
        {mine ? say('ownLine', { most }) : say('listsLine')}
      </p>
      {available.length + (ownOn ? 1 : 0) > 1 && (
        <fieldset className="-mx-4 min-w-0">
          <legend className="sr-only">{say('listsSpoken')}</legend>
          <div className="flex gap-1.5 overflow-x-auto px-4 [scrollbar-width:none]">
            {available.map((each) => (
              <Chip
                key={each.id}
                on={each.id === selected?.id}
                name={each.name}
                count={each.count}
                onClick={() => setChosen(each.id)}
              />
            ))}
            {ownOn && (
              <Chip
                on={mine}
                name={say('ownTitle')}
                count={ownRows.length}
                onClick={() => setChosen(OWN)}
              />
            )}
          </div>
        </fieldset>
      )}
      {(selected !== null || mine) && rows.length > 0 && (
        <p className="flex min-h-5 items-center px-1">
          <LiveLine line={live.line} now={live.now} />
        </p>
      )}
      {content}
      {mine && !own.list.isPending && !(own.list.error && rows.length === 0) && (
        <div className="flex flex-col gap-2">
          {own.removed && (
            <output className="flex min-h-12 items-center justify-between gap-3 rounded-xl border bg-card pl-3 text-[0.875rem]">
              <span className="min-w-0 py-2">
                {say('ownRemoved', { symbol: own.removed.symbol })}
              </span>
              <button
                type="button"
                disabled={own.pending}
                onClick={() => own.removed && void own.add(own.removed)}
                className="min-h-12 shrink-0 rounded-xl px-3 font-semibold text-primary outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
              >
                {say('ownPutBack')}
              </button>
            </output>
          )}
          {own.problem && !finding && <Problem text={own.problem} />}
          {ownRows.length >= most ? (
            <p className="px-1 text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
              {say('ownFull', { most })}
            </p>
          ) : (
            <button
              type="button"
              className={OUTLINE}
              onClick={() => {
                own.clear()
                setFinding(true)
              }}
            >
              <Plus aria-hidden="true" className="size-5" />
              {say('ownAdd')}
            </button>
          )}
        </div>
      )}
      {ownOn && (
        <FindSymbol
          open={finding}
          onOpenChange={setFinding}
          onList={new Set(ownRows.map(keyOf))}
          full={ownRows.length >= most}
          pending={own.pending}
          problem={own.problem}
          onPick={(row) => void own.add(row)}
        />
      )}
    </div>
  )
}
