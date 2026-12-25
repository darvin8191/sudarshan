// SUDARSHAN v0.27.0 (M9.27): the saved scans the account owner shares with a member. A scan is a
// list that was made at a time: the screen says the time on every one, shows each symbol's price
// then, and beside it the price now, which ticks on the family socket. What the scan could not
// check stays "Not checked" with its reason, and is never a miss.
//
// Read only: there is no condition, no edit, no run and no order here. The lists are read when the
// screen opens and once a minute while it is open: when a scan was made is not market data.
import { useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, TriangleAlert } from 'lucide-react'
import { useMemo } from 'react'
import { useSearchParams } from 'react-router'
import {
  EmptyCard,
  Last,
  LoadingCards,
  ProblemCard,
  SignedPercent,
} from '@/sudarshan/books/cards/parts'
import { formatNumber, formatPercent, formatPrice } from '@/sudarshan/dashboard/format'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import { describe, priceDecimals } from '@/sudarshan/watchlist/rows'
import { familyApi } from '../api'
import { FamilyLink } from '../base'
import { NoteLine } from '../bits'
import { pairOf } from '../FindSymbol'
import { useFamilyFeed } from '../familyManager'
import { familyMarketOpen } from '../feedLine'
import { type Say, useSay } from '../lang'
import { useFamilyMeOptional } from '../session'
import type { Language, NotChecked, RingState, Scan, ScanRow } from '../types'
import { useFamilyScreen } from '../useBook'
import { wordsOf } from '../useSend'
import { useViewerLive } from '../useViewerLive'

export const SCANS_REREAD_MS = 60_000
/** The first rows follow their price; the rest keep the price of the scan, with its time. */
export const FOLLOWED = 40

const CARD =
  'flex min-h-14 w-full items-center gap-3 rounded-[1rem] border bg-card px-4 py-3 shadow-[var(--shadow-card)]'

/** "Made today at 10:30", or with its day when it was another. */
function madeWords(at: number, say: Say, language: Language | undefined): string {
  const zone = { timeZone: 'Asia/Kolkata' } as const
  const time = new Intl.DateTimeFormat('en-IN', {
    ...zone,
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).format(at)
  const dayOf = new Intl.DateTimeFormat(`${language === 'gu' ? 'gu' : 'en'}-IN-u-nu-latn`, {
    ...zone,
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  })
  const day = dayOf.format(at)
  return day === dayOf.format(Date.now())
    ? say('scanMade', { time })
    : say('scanMadeOn', { day, time })
}

/** The line of a scan: when it was made, and its counts; or why there are none. */
function factsOf(scan: Scan, say: Say, language: Language | undefined): string {
  const { run } = scan
  const said = run
    ? [
        madeWords(run.at, say, language),
        say('scanFound', { count: formatNumber(run.matches) }),
        run.not_checked > 0 ? say('scanUnchecked', { count: formatNumber(run.not_checked) }) : null,
      ]
    : [say('scanNever')]
  return [...said, scan.active ? null : say('scanPaused')].filter(Boolean).join(' · ')
}

function StateNote({ state, say }: { state: RingState; say: Say }) {
  if (state === 'ok') return null
  return <NoteLine testId="scans-note" text={say(state === 'off' ? 'scansOff' : 'scansDown')} />
}

function List() {
  const say = useSay()
  const language = useFamilyMeOptional()?.member.language
  const scans = useQuery({
    queryKey: ['family', 'scans'],
    queryFn: ({ signal }) => familyApi.scans(signal),
    retry: false,
    staleTime: 0,
    refetchOnMount: 'always',
    refetchInterval: SCANS_REREAD_MS,
  })
  if (scans.isPending) return <LoadingCards />
  if (scans.error && !scans.data)
    return <ProblemCard message={wordsOf(scans.error, say)} onRetry={() => void scans.refetch()} />
  const { state, scans: shared } = scans.data ?? { state: 'down' as const, scans: [] }
  return (
    <div className="flex flex-col gap-3">
      <p className="px-1 text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
        {say('scansLine')}
      </p>
      <StateNote state={state} say={say} />
      {state === 'ok' && shared.length === 0 && <EmptyCard title={say('scansNone')} />}
      {shared.length > 0 && (
        <ul className="flex flex-col gap-2">
          {shared.map((scan) => (
            <li key={scan.id}>
              <FamilyLink
                to={`/family/scans?id=${scan.id}`}
                data-scan={scan.id}
                className={`${CARD} outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring`}
              >
                <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <span className="text-[0.9375rem] leading-tight font-bold break-words">
                    {scan.name}
                  </span>
                  <span className="text-xs font-medium text-[color:var(--text-tertiary)]">
                    {scan.where}
                  </span>
                  <span className="text-[0.8125rem] leading-snug font-semibold text-[color:var(--text-secondary)]">
                    {factsOf(scan, say, language)}
                  </span>
                </span>
                <ChevronRight
                  aria-hidden="true"
                  className="size-5 shrink-0 text-[color:var(--text-tertiary)]"
                />
              </FamilyLink>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/** What the scan could not judge, by reason, in the screener's own words. */
function Unchecked({ data, say }: { data: NotChecked; say: Say }) {
  if (data.count === 0) return null
  return (
    <details
      data-testid="not-checked"
      className="rounded-[1rem] border bg-card shadow-[var(--shadow-card)]"
    >
      <summary className="flex min-h-12 cursor-pointer items-center gap-2 px-4 text-sm font-bold text-[color:var(--warning-text)] outline-none focus-visible:ring-2 focus-visible:ring-ring">
        <TriangleAlert aria-hidden="true" className="size-4 shrink-0" />
        {say('scanUncheckedTitle', { count: formatNumber(data.count) })}
      </summary>
      <ul className="flex flex-col gap-2 border-t px-4 py-3 text-[0.8125rem] font-medium">
        {data.groups.map((group) => (
          <li key={group.reason} className="flex items-start gap-2">
            <span className="min-w-8 shrink-0 font-bold">{formatNumber(group.count)}</span>
            <span className="flex min-w-0 flex-col">
              <span className="font-semibold">{group.reason}</span>
              {group.symbols.length > 0 && (
                <span className="break-words text-[color:var(--text-secondary)]">
                  {group.symbols.join(', ')}
                  {group.count > group.symbols.length ? ', ...' : ''}
                </span>
              )}
            </span>
          </li>
        ))}
        <li className="text-[color:var(--text-secondary)]">{say('scanNotMiss')}</li>
      </ul>
    </details>
  )
}

function Row({
  row,
  say,
  now,
}: {
  row: ScanRow
  say: Say
  /** Its price now, where the phone follows it. */
  now: { ltp: number; close: number | null; tick: 'up' | 'down' | null; stale: boolean } | null
}) {
  const named = describe(row.symbol, row.exchange)
  const then =
    row.ltp === null
      ? say('scanThenUnknown')
      : say('scanThen', { price: formatPrice(row.ltp, priceDecimals(row.exchange)) }) +
        (row.change_percent === null ? '' : ` (${formatPercent(row.change_percent)})`)
  const percent =
    now !== null && now.close !== null && now.close > 0
      ? ((now.ltp - now.close) / now.close) * 100
      : null
  return (
    <li data-symbol={row.symbol} className={CARD}>
      <span className="w-6 shrink-0 text-right text-xs font-semibold text-[color:var(--text-tertiary)] tabular-nums">
        {row.rank}
      </span>
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="truncate text-[0.9375rem] leading-tight font-semibold" title={row.symbol}>
          {named.title}
        </span>
        <span className="text-xs leading-tight font-medium text-[color:var(--text-tertiary)]">
          {then}
        </span>
      </span>
      {now !== null && (
        <span className="flex shrink-0 flex-col items-end gap-0.5">
          <Last
            value={now.ltp}
            tick={now.tick}
            stale={now.stale}
            exchange={row.exchange}
            label={null}
            className="text-base"
          />
          <SignedPercent value={percent} stale={now.stale} className="text-xs font-semibold" />
        </span>
      )}
    </li>
  )
}

function Detail({ id }: { id: number }) {
  const say = useSay()
  const language = useFamilyMeOptional()?.member.language
  const feed = useFamilyFeed().state
  const marketOpen = useMemo(() => familyMarketOpen(feed), [feed])
  const read = useQuery({
    queryKey: ['family', 'scan', id],
    queryFn: ({ signal }) => familyApi.scan(id, signal),
    retry: false,
    staleTime: 0,
    refetchOnMount: 'always',
    refetchInterval: SCANS_REREAD_MS,
  })
  const view = read.data
  const instruments = useMemo(
    () =>
      (view?.rows ?? [])
        .slice(0, FOLLOWED)
        .map((row) => ({ symbol: row.symbol, exchange: row.exchange })),
    [view]
  )
  const live = useViewerLive({ instruments, marketOpen })
  const nowOf = (row: ScanRow) => {
    const key = pairOf(row)
    const tick = live.ticks.get(key)
    if (!tick || live.capped.has(key)) return null
    return {
      ltp: tick.ltp,
      close: tick.prev_close,
      tick: live.directions.get(key) ?? null,
      stale: live.stale({ symbol: row.symbol, exchange: row.exchange }),
    }
  }

  let content = null
  if (read.isPending) content = <LoadingCards />
  else if (read.error && !view)
    content = <ProblemCard message={wordsOf(read.error, say)} onRetry={() => void read.refetch()} />
  else if (view && view.state !== 'ok') content = <StateNote state={view.state} say={say} />
  else if (view && view.scan === null) content = <EmptyCard title={say('scanGone')} />
  else if (view?.scan) {
    const { scan, rows } = view
    content = (
      <>
        <section className="flex flex-col gap-0.5 px-1">
          <h2 className="text-base leading-tight font-bold break-words">{scan.name}</h2>
          <p className="text-xs font-medium text-[color:var(--text-tertiary)]">{scan.where}</p>
          <p
            data-testid="scan-facts"
            className="text-[0.875rem] leading-snug font-semibold text-[color:var(--text-secondary)]"
          >
            {factsOf(scan, say, language)}
          </p>
          {rows.length > 0 && <LiveLine line={live.line} now={live.now} className="mt-1" />}
        </section>
        {scan.run !== null && rows.length === 0 && <EmptyCard title={say('scanEmpty')} />}
        {rows.length > 0 && (
          <ul aria-label={scan.name} className="flex flex-col gap-2">
            {rows.map((row) => (
              <Row key={pairOf(row)} row={row} say={say} now={nowOf(row)} />
            ))}
          </ul>
        )}
        {scan.run !== null && scan.run.matches > rows.length && rows.length > 0 && (
          <p className="px-1 text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
            {say('scanShown', { count: rows.length, total: formatNumber(scan.run.matches) })}
          </p>
        )}
        {view.not_checked && <Unchecked data={view.not_checked} say={say} />}
      </>
    )
  }
  return (
    <div className="flex flex-col gap-3">
      <FamilyLink
        to="/family/scans"
        className="-ml-2 inline-flex min-h-12 items-center gap-1 self-start rounded-xl px-2 text-[0.9375rem] font-semibold text-primary outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <ChevronLeft aria-hidden="true" className="size-5" />
        {say('scanBack')}
      </FamilyLink>
      {content}
    </div>
  )
}

export default function FamilyScans() {
  useFamilyScreen('scans')
  const [params] = useSearchParams()
  const id = Number(params.get('id'))
  return Number.isInteger(id) && id > 0 ? <Detail key={id} id={id} /> : <List />
}
