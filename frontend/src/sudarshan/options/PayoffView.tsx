/**
 * `/options?view=payoff`: a payoff on the phone (M11.7, N11.2), a view of the options page and not
 * a page of its own. Either what is held (`&x=NFO&u=NIFTY&from=positions`: every open F&O position
 * of the underlying) or what was picked on the chain (`&legs=`, the combination chart's form).
 *
 * Prices, the spot and each leg's IV come as ticks on the phone's pooled connection through the
 * chain model of the nearest expiry among the legs: two strikes either side of the money (for the
 * forward) and the legs themselves, counted before the window as an open sheet's instruments are,
 * so the view never follows more than the page's cap and lets everything go on leaving. Averages
 * and quantities are the positions book's, read by the books' own rules. Nothing is read on a
 * timer to move a price.
 *
 * No order code here: under picked legs, "Trade the legs" (`PayoffTrade.tsx`) opens the app's
 * existing ticket leg by leg.
 */
import { useQuery } from '@tanstack/react-query'
import { memo, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { cn } from '@/lib/utils'
import { useThemeStore } from '@/stores/themeStore'
import { AccessNotice } from '@/sudarshan/AccessNotice'
import { usePriceAccess } from '@/sudarshan/access'
import { directionOf, formatPrice, formatRupees } from '@/sudarshan/dashboard/format'
import { useMarketOpen, useNow } from '@/sudarshan/dashboard/hooks'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import { priceOf } from '@/sudarshan/dashboard/live'
import {
  CALENDAR_LOADING,
  type MarketCalendar,
  MarketCalendarSource,
  useIstDay,
} from '@/sudarshan/dashboard/MarketCalendar'
import { TREND_TEXT } from '@/sudarshan/dashboard/Trend'
import { readListing } from './api'
import { PayoffChart } from './PayoffChart'
import { MarginAll, TradeLegs } from './PayoffTrade'
import {
  dayStop,
  derivativeOf,
  ivOfPrice,
  type LegFacts,
  legsOfPicks,
  legsOfPositions,
  legWords,
  limitWords,
  type PayoffLeg,
  readPicks,
  summary,
} from './payoff'
import { useChainModel } from './useChainModel'
import { useHeldRows } from './useHeldRows'
import { foExchange, optionsPath } from './words'

const QUIET =
  'inline-flex min-h-12 items-center rounded-sm text-sm font-semibold text-[color:var(--brand)] underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring'
const NOTE = 'text-sm font-semibold text-[color:var(--text-secondary)]'
const CARD =
  'rounded-[1.125rem] border border-[color:var(--border-subtle)] bg-card px-4 py-3 shadow-[var(--shadow-card)]'

/** Strikes either side of the money the view follows: enough for the forward. */
export const PAYOFF_SIDE = 2
/** A leg with no tick for this long, while its market is open, greys the line for today. */
export const QUIET_MS = 15_000

const LONG_DAY = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'UTC',
  weekday: 'short',
  day: 'numeric',
  month: 'short',
})
const dayWords = (iso: string) => LONG_DAY.format(Date.parse(`${iso}T12:00:00Z`)).replace(',', '')

const Calendar = memo(MarketCalendarSource)

function Figure({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-[color:var(--divider)] py-1.5 last:border-b-0">
      <dt className="text-sm font-semibold text-[color:var(--text-secondary)]">{label}</dt>
      <dd className="text-right text-[0.9375rem] font-bold">{children}</dd>
    </div>
  )
}

const Signed = ({ value }: { value: number }) => (
  <span className={cn('whitespace-nowrap', TREND_TEXT[directionOf(value)])}>
    {formatRupees(value, { signed: true })}
  </span>
)

export function PayoffView() {
  const [query] = useSearchParams()
  const picks = useMemo(() => readPicks(query.get('legs')), [query])
  const held = picks === null && query.get('from') === 'positions'
  const first = picks ? derivativeOf(picks[0].symbol) : null
  const exchange = foExchange(picks ? picks[0].exchange : (query.get('x') ?? undefined))
  const underlying = (first?.underlying ?? query.get('u') ?? '').toUpperCase()
  const named = exchange !== null && exchange !== 'MCX' && /^[A-Z0-9&_-]{1,40}$/.test(underlying)

  const access = usePriceAccess()
  const appMode = useThemeStore((state) => state.appMode)
  const ready = access.state === 'ready'
  const [market, setMarket] = useState<MarketCalendar>(CALENDAR_LOADING)
  const day = useIstDay()
  const { isOpen } = useMarketOpen(market)
  const now = useNow()
  const marketOpen = named ? isOpen(exchange) : null

  const read = useQuery({
    queryKey: ['sd-options-listing', exchange, underlying, day],
    queryFn: ({ signal }) => readListing(exchange ?? '', underlying, signal),
    enabled: named && ready,
    staleTime: 60_000,
    retry: false,
  })
  const listing = read.data?.listing ?? null
  const book = useHeldRows({
    apiKey: access.apiKey,
    enabled: held && named && ready,
    marketOpen: () => marketOpen,
  })

  // The contracts wanted, before anything is known of their prices.
  const wanted = useMemo(() => {
    const symbols = picks
      ? picks.map((each) => ({ exchange: each.exchange, symbol: each.symbol }))
      : (book.rows ?? []).filter((row) => Number(row.quantity) !== 0)
    return symbols.flatMap((each) => {
      const contract = derivativeOf(each.symbol)
      return contract && contract.underlying === underlying
        ? [{ key: `${each.exchange}:${each.symbol}`.toUpperCase(), contract }]
        : []
    })
  }, [picks, book.rows, underlying])
  const dates = listing?.expiries.map((each) => each.date) ?? []
  const nearest = wanted
    .map((each) => each.contract.expiry)
    .filter((date) => dates.includes(date))
    .sort()[0]
  const expiry = nearest ?? dates[0] ?? null
  const keys = useMemo(() => wanted.map((each) => each.key), [wanted])
  const ticks = useChainModel({
    listing,
    expiry,
    apiKey: access.apiKey,
    marketOpen,
    now,
    sheet: keys,
    side: PAYOFF_SIDE,
    enabled: ready && wanted.length > 0,
  })
  const { model } = ticks

  const stops = useMemo(
    () => new Map((listing?.expiries ?? []).map((each) => [each.date, each.stops_at])),
    [listing]
  )
  const minute = Math.floor(now / 60_000)
  // biome-ignore lint/correctness/useExhaustiveDependencies: the IV of a leg outside the window follows the clock by the minute
  const factsOf = useMemo(() => {
    const byKey = new Map<string, LegFacts>()
    let chainLot: number | null = null
    for (const row of model?.rows ?? [])
      for (const leg of [row.ce, row.pe]) {
        if (!leg) continue
        chainLot ??= leg.lot
        if (keys.includes(leg.key))
          byKey.set(leg.key, {
            lot: leg.lot,
            tick: leg.tick,
            last: leg.ltp,
            iv: row.live ? leg.greeks?.iv : null,
          })
      }
    for (const each of wanted) {
      const known = byKey.get(each.key)
      const last = priceOf(ticks.lines.get(each.key))?.ltp ?? known?.last ?? null
      const stopsAt = stops.get(each.contract.expiry) ?? dayStop(each.contract.expiry)
      const iv =
        known?.iv ??
        (each.contract.right === 'FUT' || each.contract.strike === null
          ? null
          : ivOfPrice({
              price: last,
              right: each.contract.right,
              strike: each.contract.strike,
              forward: model?.forward ?? null,
              stopsAt,
              now,
            }))
      // A future, or an option of another expiry, takes the chain's lot: one underlying, one lot.
      byKey.set(each.key, { lot: known?.lot ?? chainLot, tick: known?.tick, last, iv, stopsAt })
    }
    return (key: string) => byKey.get(key) ?? null
  }, [model, ticks.lines, wanted, keys, stops, minute])

  const { legs, leftOut } = useMemo(
    () =>
      picks ? legsOfPicks(picks, factsOf) : legsOfPositions(book.rows ?? [], underlying, factsOf),
    [picks, book.rows, underlying, factsOf]
  )
  const spot = ticks.spot.ltp
  const span = useRef<{ of: string; range: [number, number] } | null>(null)
  const of = keys.join(',')
  // biome-ignore lint/correctness/useExhaustiveDependencies: today's line follows the clock by the minute
  const result = useMemo(() => {
    const got = summary(legs, spot, now, {
      forward: model?.forward ?? null,
      keep: span.current?.of === of ? span.current.range : null,
    })
    if (got) span.current = { of, range: got.range }
    return got
  }, [legs, spot, model?.forward, of, minute])

  // A leg that has never ticked is quiet from when the view opened, not from the start of time.
  const openedAt = useRef(Date.now())
  const quiet =
    marketOpen === true
      ? legs.find(
          (leg) => now - (ticks.lines.get(leg.key)?.lastUpdate ?? openedAt.current) > QUIET_MS
        )
      : undefined
  const stock = listing !== null && !listing.spot.exchange.endsWith('_INDEX')
  const chain = named ? optionsPath(exchange, underlying, { expiry }) : '/options'

  let body: React.ReactNode
  if (!named) {
    body = (
      <p data-payoff-state="none" className={NOTE}>
        This link names no legs. Pick legs on the Chain tab, or open Payoff from Positions.
      </p>
    )
  } else if (!ready) {
    body = <AccessNotice access={access} />
  } else if (!listing) {
    const failed = read.data !== undefined || read.isError
    body = (
      <div
        data-payoff-state={failed ? 'unavailable' : 'reading'}
        className="flex flex-col items-start"
      >
        <p className={NOTE}>
          {failed
            ? (read.data?.words ?? 'The expiries could not be read. Try again in a moment.')
            : 'Reading the contracts.'}
        </p>
        {failed && (
          <button type="button" onClick={() => void read.refetch()} className={QUIET}>
            Try again
          </button>
        )}
      </div>
    )
  } else if (held && book.rows === null) {
    body = (
      <div
        data-payoff-state={book.failed ? 'unavailable' : 'reading'}
        className="flex flex-col items-start"
      >
        <p className={NOTE}>
          {book.failed
            ? 'Your positions could not be read. Check the connection, then try again.'
            : 'Reading your positions.'}
        </p>
        {book.failed && (
          <button type="button" onClick={() => void book.refresh()} className={QUIET}>
            Try again
          </button>
        )}
      </div>
    )
  } else if (wanted.length === 0) {
    body = (
      <p data-payoff-state="empty" className={NOTE}>
        No open option or future position in {underlying}.
      </p>
    )
  } else if (!result) {
    const failed = ticks.status.state !== 'ok' && ticks.status.state !== 'reading' && !model
    body = (
      <div
        data-payoff-state={failed ? 'unavailable' : 'reading'}
        className="flex flex-col items-start gap-1"
      >
        <p className={NOTE}>
          {failed
            ? (ticks.status.words ?? 'The option chain could not be read. Try again in a moment.')
            : legs.length === 0 && leftOut.length > 0
              ? 'No leg can be drawn yet.'
              : 'Waiting for prices.'}
        </p>
        {leftOut.map((each) => (
          <p key={each.symbol} data-left-out={each.symbol} className={NOTE}>
            {each.words}
          </p>
        ))}
        {failed && (
          <button type="button" onClick={ticks.refresh} className={QUIET}>
            Try again
          </button>
        )}
      </div>
    )
  } else {
    const evens = result.breakevens
    body = (
      <>
        <section aria-label="Figures" className={CARD}>
          <h2 className="pb-1 text-[0.9375rem] font-bold">
            {stock ? 'At expiry, before delivery' : 'At expiry'} ({dayWords(result.expiry)})
          </h2>
          <dl>
            <Figure label={evens.length > 1 ? 'Break-evens' : 'Break-even'}>
              {evens.length === 0 ? 'none' : evens.map((each) => formatPrice(each)).join(' and ')}
            </Figure>
            <Figure label="Most it can make">{limitWords(result.maxProfit)}</Figure>
            <Figure label="Most it can lose">{limitWords(result.maxLoss)}</Figure>
            <Figure label={`If it stops at ${formatPrice(spot ?? 0)}, where it is now`}>
              <Signed value={result.atSpot} />
            </Figure>
            {held && result.marked !== null && (
              <Figure label="At the last prices">
                <Signed value={result.marked} />
              </Figure>
            )}
          </dl>
        </section>
        <PayoffChart summary={result} spot={spot ?? 0} dimToday={quiet !== undefined} />
        {quiet && result.today && (
          <p data-payoff-quiet={quiet.symbol} className={NOTE}>
            No tick from {legWords(quiet).split(' x ')[1]} for {QUIET_MS / 1000} s: the line for
            today may be old.
          </p>
        )}
        {[result.todayWhy, result.laterWhy, ...leftOut.map((each) => each.words)]
          .filter((words): words is string => words !== null)
          .map((words) => (
            <p key={words} data-payoff-note="true" className={NOTE}>
              {words}
            </p>
          ))}
        {result.expiries > 1 && (
          <p data-payoff-note="true" className={NOTE}>
            These legs have more than one expiry: the line is drawn for the day the nearest one
            stops.
          </p>
        )}
        <section aria-label="Legs" className={CARD}>
          <h2 className="pb-1 text-[0.9375rem] font-bold">
            {held ? 'What you hold' : 'Picked legs, at their last prices'}
          </h2>
          <ul className="flex flex-col">
            {legs.map((leg) => (
              <LegLine key={leg.key} leg={leg} held={held} />
            ))}
          </ul>
        </section>
        {/* N11.3: what a picked set needs, and the way to trade it. Held legs are already traded. */}
        {!held && (
          <>
            <MarginAll apiKey={access.apiKey} legs={legs} sandbox={appMode === 'analyzer'} />
            <TradeLegs legs={legs} sandbox={appMode === 'analyzer'} apiKey={access.apiKey} />
          </>
        )}
      </>
    )
  }

  return (
    <div data-payoff-view={held ? 'held' : 'picks'} className="flex flex-col gap-3">
      <Calendar key={day} onChange={setMarket} />
      <header className="flex flex-col gap-0.5">
        <div className="flex items-center justify-between gap-2">
          <h1 className="sd-display text-[1.75rem] leading-none font-bold">
            Payoff{named ? ` · ${underlying}` : ''}
          </h1>
          <Link to={chain} className={cn(QUIET, 'shrink-0')}>
            Option chain
          </Link>
        </div>
        {named && ready && wanted.length > 0 && <LiveLine line={ticks.line} now={now} />}
      </header>
      {body}
    </div>
  )
}

function LegLine({ leg, held }: { leg: PayoffLeg; held: boolean }) {
  return (
    <li
      data-payoff-leg={leg.symbol}
      className="flex flex-wrap items-baseline justify-between gap-x-3 border-b border-[color:var(--divider)] py-1.5 last:border-b-0"
    >
      <span className="text-[0.9375rem] font-bold">
        <span
          className={
            leg.side === 1 ? 'text-[color:var(--buy-solid)]' : 'text-[color:var(--sell-solid)]'
          }
        >
          {leg.side === 1 ? 'Buy' : 'Sell'}
        </span>{' '}
        {legWords(leg).split(' ').slice(1).join(' ')}
        <span className="pl-1.5 text-xs font-semibold text-[color:var(--text-secondary)]">
          {dayWords(leg.contract.expiry)}
        </span>
      </span>
      <span className="text-sm font-semibold text-[color:var(--text-secondary)]">
        {held ? `at ₹${formatPrice(leg.price)} · ` : ''}
        last {leg.last === null ? 'not read' : `₹${formatPrice(leg.last)}`}
        {leg.contract.right !== 'FUT' &&
          ` · IV ${leg.iv === null ? 'none yet' : `${leg.iv.toFixed(1)}% est.`}`}
      </span>
    </li>
  )
}
