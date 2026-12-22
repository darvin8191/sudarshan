// SUDARSHAN v0.26.0 (M11.12): the read-only option chain of the indices the account owner shares
// with a member. The strikes nearest the index, calls on the left and puts on the right: the last
// price and its change today, the open interest and its change, and the put-call ratio of what is
// on the screen. There is no Buy or Sell, no basket, no greek and no link to an order.
//
// The names come once from the family service; the figures tick on the family socket (rule 7:
// nothing polls). The screen asks for the strikes again when the index has moved away from the
// middle of them, when its first price comes, and after the socket was lost (the service forgets
// what a phone follows when it restarts, so the legs are followed again only after its answer).
import { useQuery } from '@tanstack/react-query'
import { Info } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { cn } from '@/lib/utils'
import { EmptyCard, Last, LoadingCards, ProblemCard, STALE } from '@/sudarshan/books/cards/parts'
import { NotRealTime } from '@/sudarshan/books/cards/readOnlyParts'
import {
  formatCompact,
  formatNumber,
  formatPercent,
  formatPrice,
} from '@/sudarshan/dashboard/format'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import { familyApi } from '../api'
import {
  drifted,
  type LegNow,
  legNow,
  mostOi,
  nearestStrike,
  pcrOf,
  type RowNow,
} from '../chainData'
import { pairOf } from '../FindSymbol'
import { useFamilyFeed } from '../familyManager'
import { familyMarketOpen } from '../feedLine'
import { type Say, useSay } from '../lang'
import { useFamilyMeOptional, useShows } from '../session'
import type { ChainIndex, ChainView, Language } from '../types'
import { useFamilyScreen } from '../useBook'
import { wordsOf } from '../useSend'
import { type Instrument, useViewerLive } from '../useViewerLive'

/** The strikes are asked for again at most this often while the index runs away from them. */
export const RECENTRE_MS = 5_000

const NAMES: Record<ChainIndex, string> = {
  NIFTY: 'NIFTY 50',
  BANKNIFTY: 'NIFTY BANK',
  FINNIFTY: 'NIFTY FIN SERVICE',
  MIDCPNIFTY: 'NIFTY MIDCAP SELECT',
  SENSEX: 'SENSEX',
}

/** An open interest's change, with its sign: 0 has none. */
const changeText = (value: number) =>
  value === 0 ? '0' : `${value > 0 ? '+' : '−'}${formatCompact(value)}`

function dayOf(iso: string, language: Language | undefined): string {
  return new Intl.DateTimeFormat(`${language === 'gu' ? 'gu' : 'en'}-IN-u-nu-latn`, {
    timeZone: 'UTC',
    day: 'numeric',
    month: 'short',
  }).format(new Date(`${iso}T00:00:00Z`))
}

const CLOCK = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

function Chips<T extends string>({
  legend,
  options,
  value,
  onChange,
}: {
  legend: string
  options: ReadonlyArray<{ value: T; label: string }>
  value: T | null
  onChange: (next: T) => void
}) {
  return (
    <fieldset className="-mx-4 min-w-0">
      <legend className="sr-only">{legend}</legend>
      <div data-scrolls="" className="flex gap-1.5 overflow-x-auto px-4 [scrollbar-width:none]">
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            aria-pressed={option.value === value}
            onClick={() => onChange(option.value)}
            className="group flex min-h-12 shrink-0 items-center outline-none"
          >
            <span
              className={cn(
                'flex h-9 items-center rounded-full border px-3.5 text-sm whitespace-nowrap group-focus-visible:ring-2 group-focus-visible:ring-ring',
                option.value === value
                  ? 'border-primary bg-[color:var(--primary-tint)] font-bold text-primary'
                  : 'border-input bg-card font-semibold text-[color:var(--text-secondary)]'
              )}
            >
              {option.label}
            </span>
          </button>
        ))}
      </div>
    </fieldset>
  )
}

function OiCell({ leg, most, side }: { leg: LegNow | null; most: number; side: 'call' | 'put' }) {
  const oi = leg?.oi ?? null
  return (
    <td
      className={cn('px-1.5 py-1 align-middle', side === 'call' ? 'text-left' : 'text-right')}
      data-oi={side}
    >
      <span className="block text-[0.8125rem] leading-tight font-semibold">
        {oi === null ? '-' : formatCompact(oi)}
      </span>
      <span className="block text-[0.6875rem] leading-tight font-medium text-[color:var(--text-tertiary)]">
        {leg?.change == null ? ' ' : changeText(leg.change)}
      </span>
      <span
        aria-hidden="true"
        className={cn('mt-0.5 flex h-[3px]', side === 'put' && 'justify-end')}
      >
        <span
          className="h-full rounded-full bg-primary/45"
          style={{ width: `${oi !== null && most > 0 ? Math.max(3, (oi / most) * 100) : 0}%` }}
        />
      </span>
    </td>
  )
}

function PriceCell({
  leg,
  stale,
  side,
}: {
  leg: LegNow | null
  stale: boolean
  side: 'call' | 'put'
}) {
  const ltp = leg?.ltp ?? null
  return (
    <td
      className={cn('px-1 py-1 align-middle', side === 'call' ? 'text-right' : 'text-left')}
      data-price={side}
      data-stale={(stale && ltp !== null) || undefined}
    >
      <span
        className={cn(
          'block text-[0.875rem] leading-tight font-bold',
          stale && ltp !== null && STALE
        )}
      >
        {ltp === null ? '-' : formatPrice(ltp)}
        {stale && ltp !== null && <span className="sr-only"> stale</span>}
      </span>
      <span className="block text-[0.6875rem] leading-tight font-medium text-[color:var(--text-tertiary)]">
        {leg?.percent == null ? ' ' : formatPercent(leg.percent, 1)}
      </span>
    </td>
  )
}

/** What the chain does not have yet, and why. */
function noteOf(view: ChainView, say: Say): string | null {
  if (view.note === null) return null
  if (view.note === 'not_loaded') return say('chainNotLoaded')
  return say(view.note === 'no_spot' ? 'chainNoSpot' : 'chainNoneListed')
}

export default function FamilyChain() {
  useFamilyScreen('chain')
  const say = useSay()
  const language = useFamilyMeOptional()?.member.language
  const shared = useShows().chain
  const [picked, setPicked] = useState<ChainIndex | null>(null)
  const index = picked !== null && shared.includes(picked) ? picked : (shared[0] ?? null)
  const [expiry, setExpiry] = useState<string | null>(null)
  const feed = useFamilyFeed().state
  const marketOpen = useMemo(() => familyMarketOpen(feed), [feed])

  const query = useQuery({
    queryKey: ['family', 'chain', index, expiry],
    queryFn: ({ signal }) =>
      familyApi.chain({ index: index as ChainIndex, ...(expiry ? { expiry } : {}) }, signal),
    enabled: index !== null,
    retry: false,
    staleTime: 0,
    refetchOnMount: 'always',
  })
  const { refetch, isFetching } = query
  const view = query.data

  // The socket was lost and came back: the service may be a new one that knows no chain of ours, so
  // the legs are let go, the chain is asked for, and its legs are followed again.
  const [paused, setPaused] = useState(false)
  const before = useRef(feed)
  useEffect(() => {
    if (before.current === null && feed !== null && view !== undefined) {
      setPaused(true)
      void refetch().finally(() => setPaused(false))
    }
    before.current = feed
  }, [feed, refetch, view])

  const instruments = useMemo<Instrument[]>(() => {
    if (!view || paused) return []
    const legs = view.rows.flatMap((row) => [row.call, row.put]).filter((leg) => leg !== null)
    const exchange = view.exchange ?? ''
    return [
      ...(view.spot ? [{ symbol: view.spot.symbol, exchange: view.spot.exchange }] : []),
      ...legs.map((leg) => ({ symbol: leg.symbol, exchange })),
    ]
  }, [view, paused])
  const live = useViewerLive({ instruments, marketOpen })

  const spotKey = view?.spot ? pairOf(view.spot) : ''
  const spotTick = live.ticks.get(spotKey)
  const spot = spotTick?.ltp ?? view?.spot_price ?? null
  const spotClose = spotTick?.prev_close ?? null

  // The first open interest this phone had for a leg the service had none for yet.
  const seen = useRef(new Map<string, number>())
  const rows = useMemo<RowNow[]>(() => {
    if (!view) return []
    const now = (leg: ChainView['rows'][number]['call']): LegNow | null => {
      if (leg === null) return null
      const key = pairOf({ symbol: leg.symbol, exchange: view.exchange ?? '' })
      const tick = live.ticks.get(key)
      const oi = live.oi.get(key)
      if (leg.before === null && oi !== undefined && !seen.current.has(key)) {
        seen.current.set(key, oi)
      }
      const said = tick ? { ltp: tick.ltp, close: tick.prev_close, at: tick.at } : undefined
      return legNow(
        leg,
        said || oi !== undefined
          ? { at: 0, ...said, ...(oi !== undefined ? { oi } : {}) }
          : undefined,
        seen.current.get(key)
      )
    }
    return view.rows.map((row) => ({ strike: row.strike, call: now(row.call), put: now(row.put) }))
  }, [view, live.ticks, live.oi])

  // Other strikes: the index's first price has come, or it has left the middle of these.
  const asked = useRef(0)
  const wants =
    view !== undefined &&
    ((view.note === 'no_spot' && spot !== null) || drifted(view.rows, spot, view.listed))
  useEffect(() => {
    if (!wants || isFetching || Date.now() - asked.current < RECENTRE_MS) return
    asked.current = Date.now()
    void refetch()
  }, [wants, isFetching, refetch])

  const nearest = nearestStrike(rows, spot)
  const most = mostOi(rows)
  const pcr = pcrOf(rows)
  const capped = rows.some((row) =>
    [row.call, row.put].some(
      (leg) =>
        leg !== null &&
        live.capped.has(pairOf({ symbol: leg.symbol, exchange: view?.exchange ?? '' }))
    )
  )
  const staleLeg = (leg: LegNow | null) =>
    leg !== null && live.stale({ symbol: leg.symbol, exchange: view?.exchange ?? '' })
  const note = view ? noteOf(view, say) : null
  const spotPercent =
    spot !== null && spotClose !== null && spotClose > 0
      ? ((spot - spotClose) / spotClose) * 100
      : null

  if (index === null) return <EmptyCard title={say('notShared')} />
  return (
    <div className="flex flex-col gap-3">
      {shared.length > 1 && (
        <Chips
          legend={say('chainIndices')}
          options={shared.map((each) => ({ value: each, label: NAMES[each] }))}
          value={index}
          onChange={(next) => {
            setPicked(next)
            setExpiry(null)
          }}
        />
      )}
      {view && view.expiries.length > 0 && (
        <Chips
          legend={say('chainExpiries')}
          options={view.expiries.map(({ date }) => ({ value: date, label: dayOf(date, language) }))}
          value={view.expiry}
          onChange={setExpiry}
        />
      )}

      {query.isPending ? (
        <LoadingCards />
      ) : query.error && !view ? (
        <ProblemCard message={wordsOf(query.error, say)} onRetry={() => void refetch()} />
      ) : (
        view && (
          <section
            aria-label={view.name}
            className="-mx-2 flex flex-col gap-2 rounded-[1.125rem] border bg-card py-3.5 shadow-[var(--shadow-card)]"
          >
            <div className="flex items-start justify-between gap-3 px-3">
              <span className="flex min-w-0 flex-col">
                <span className="text-base leading-tight font-bold">
                  {view.spot ? view.name : NAMES[index]}
                </span>
                <LiveLine line={live.line} now={live.now} className="mt-0.5" />
              </span>
              <span className="flex shrink-0 flex-col items-end">
                <Last
                  value={spot}
                  tick={live.directions.get(spotKey) ?? null}
                  stale={view.spot !== null && live.stale(view.spot)}
                  exchange={view.spot?.exchange ?? 'NSE_INDEX'}
                  label={null}
                  className="text-lg font-bold"
                />
                {spotPercent !== null && (
                  <span className="text-xs font-semibold text-[color:var(--text-secondary)]">
                    {formatPercent(spotPercent)}
                  </span>
                )}
              </span>
            </div>
            {rows.length > 0 && (
              <p
                data-testid="chain-pcr"
                className="px-3 text-[0.8125rem] font-semibold text-[color:var(--text-secondary)]"
              >
                {pcr === null
                  ? say('chainPcrNone')
                  : say('chainPcr', { ratio: pcr.ratio.toFixed(2), count: pcr.strikes })}
                {view.lot_size !== null && ` · ${say('chainLot', { size: view.lot_size })}`}
              </p>
            )}
            {capped && (
              <div className="px-3">
                <NotRealTime readAt={null} />
              </div>
            )}
            {rows.length > 0 && (
              <table className="w-full table-fixed text-center tabular-nums">
                <caption className="px-3 pb-1 text-left text-xs font-medium text-[color:var(--text-tertiary)]">
                  {say('chainCaption', { name: view.name })}
                </caption>
                <colgroup>
                  <col className="w-[21%]" />
                  <col className="w-[20%]" />
                  <col className="w-[18%]" />
                  <col className="w-[20%]" />
                  <col className="w-[21%]" />
                </colgroup>
                <thead className="text-[0.6875rem] text-[color:var(--text-tertiary)]">
                  <tr>
                    <th scope="colgroup" colSpan={2} className="px-1.5 text-left font-bold">
                      {say('chainCalls')}
                    </th>
                    <td />
                    <th scope="colgroup" colSpan={2} className="px-1.5 text-right font-bold">
                      {say('chainPuts')}
                    </th>
                  </tr>
                  <tr>
                    <th scope="col" className="px-1.5 text-left font-medium">
                      {say('chainOi')}
                    </th>
                    <th scope="col" className="px-1 text-right font-medium">
                      {say('chainPrice')}
                    </th>
                    <th scope="col" className="font-medium">
                      {say('chainStrike')}
                    </th>
                    <th scope="col" className="px-1 text-left font-medium">
                      {say('chainPrice')}
                    </th>
                    <th scope="col" className="px-1.5 text-right font-medium">
                      {say('chainOi')}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => {
                    const near = row.strike === nearest
                    return (
                      <tr
                        key={row.strike}
                        data-strike={row.strike}
                        data-nearest={near || undefined}
                        className={cn(
                          'h-12 border-t border-[color:var(--divider)]',
                          near && 'bg-[color:var(--primary-tint)]'
                        )}
                      >
                        <OiCell leg={row.call} most={most} side="call" />
                        <PriceCell leg={row.call} stale={staleLeg(row.call)} side="call" />
                        <th
                          scope="row"
                          className={cn(
                            'text-[0.8125rem]',
                            near ? 'font-bold text-primary' : 'font-semibold'
                          )}
                        >
                          {formatNumber(row.strike)}
                          {near && <span className="sr-only">, {say('chainNearest')}</span>}
                        </th>
                        <PriceCell leg={row.put} stale={staleLeg(row.put)} side="put" />
                        <OiCell leg={row.put} most={most} side="put" />
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            )}
            {rows.length > 0 && (
              <p
                data-testid="chain-base"
                className="px-3 text-xs font-medium text-[color:var(--text-tertiary)]"
              >
                {view.base === 'close'
                  ? say('chainSinceClose')
                  : say('chainSince', { time: CLOCK.format(view.since ?? view.at) })}
              </p>
            )}
            {note && (
              <output
                data-testid="chain-note"
                className="mx-3 flex items-start gap-2 rounded-xl bg-[color:var(--gold-tint)] px-3 py-2.5 text-[0.8125rem] leading-snug font-semibold text-[color:var(--warning-text)]"
              >
                <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
                <span>{note}</span>
              </output>
            )}
          </section>
        )
      )}
    </div>
  )
}
