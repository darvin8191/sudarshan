/**
 * The index's options under its chart (M4.15, M11.1, N13.2): the at-the-money call and put of the
 * nearest expiry, each a 48 dp chip with its name, price and signed change beside an arrow. A tap
 * opens that strike's own sheet over the chart (N15.2, `StripSheet.tsx`: the one the chain opens,
 * with Buy and Sell on each leg), a history entry the page keeps, so the phone's Back closes it;
 * nothing is ordered from here.
 *
 * Where the figures come from. The expiries and one chain read, when the chart opens, give the
 * nearest expiry's strikes and contract names (names are not market data). After that the spot is
 * the chart's own ticks, and the two legs are two more instruments on the phone's pooled
 * connection, in LTP mode, followed while the strip is on screen and let go on leaving. A re-point
 * (`atmStrip.ts`) follows the new pair and drops the old. An index future's chart follows the
 * index too, a third instrument, since its own price is off the spot by the basis. No timer reads
 * anything: the clock here only ages the figures.
 *
 * Words. The strip never says "Real-time" itself (the chart's header does, for the chart's feed);
 * a leg with no tick for 15 s while the market is open is drawn grey with a clock, and a shut
 * market says so with the time of the last figures.
 *
 * v0.25.0: the strip follows its options' own hours (`hours`, NFO's or BFO's), not the index
 * chart's: F&O trades on after the cash close, and has no pre-open. A price from the last session
 * (before today's open, or a leg not traded yet today) is drawn grey and said so in words.
 */
import { useQuery } from '@tanstack/react-query'
import { Clock } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import type { SessionHours } from '@/lib/trading/liveBars'
import { cn } from '@/lib/utils'
import { directionOf, formatPercent, formatPrice } from '@/sudarshan/dashboard/format'
import { useNow } from '@/sudarshan/dashboard/hooks'
import { lastWords } from '@/sudarshan/dashboard/LiveLine'
import { istDay, priceOf } from '@/sudarshan/dashboard/live'
import { useIstDay } from '@/sudarshan/dashboard/MarketCalendar'
import { hhmm } from '@/sudarshan/dashboard/marketPhase'
import { TREND_TEXT, TrendArrow } from '@/sudarshan/dashboard/Trend'
import { useFrameLines } from '@/sudarshan/live/useFrameLines'
import { readChain, readListing } from '@/sudarshan/options/api'
import type { SnapLeg } from '@/sudarshan/options/model'
import { expiryDay, strikeWords } from '@/sudarshan/options/words'
import type { OrderRequest } from '@/sudarshan/watchlist/SymbolSheet'
import { movedWords, stripChain, stripExpiry, stripStrike } from './atmStrip'
import type { PriceStore } from './prices'
import { StripSheet } from './StripSheet'

/** A leg with no tick for this long, while its market is open, is drawn as old. */
export const STRIP_QUIET_MS = 15_000
/** How long the strip says the money moved. */
export const MOVED_SHOWN_MS = 60_000

const META =
  'px-4 pb-1 text-[0.6875rem] leading-tight font-semibold text-[color:var(--text-secondary)]'
const positive = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : null

/** A strike's sheet over the chart (N15.2): which is open, as the page's history entry holds it. */
export interface StripSheetState {
  open: { strike: number; side: 'ce' | 'pe' } | null
  /** Whether the market is open, as the chart's feed knows it; null until it does. */
  marketOpen: boolean | null
  /** Open a strike's sheet; one already open is swapped for it. */
  onOpen: (strike: number, side: 'ce' | 'pe') => void
  onClose: () => void
  /** Buy or Sell on a leg: the page opens the app's own order ticket for it. */
  onOrder: (order: OrderRequest) => void
  /** Whether the strip shows its two legs: the page reads the positions for their sheet then. */
  onShown?: (shown: boolean) => void
}

export function AtmStrip({
  symbol,
  exchange,
  prices,
  enabled,
  closed,
  quiet,
  sheet,
  compact = false,
  hours = null,
}: {
  symbol: string
  exchange: string
  /** The chart's own price: the spot, on an index's chart. */
  prices: PriceStore
  /** Prices can be read (the login is good). */
  enabled: boolean
  /** The chart's market is shut: the figures are the last ones, and say so (without `hours`). */
  closed: boolean
  /** v0.25.0: the options' own hours, which decide over `closed` once they are known. */
  hours?: SessionHours | null
  /** The chart's own feed is not current (reconnecting, delayed, stale). */
  quiet: boolean
  /** The strike's sheet a chip opens over the chart. */
  sheet: StripSheetState
  /** On its side: the two chips alone, inside the header. */
  compact?: boolean
}) {
  const chain = stripChain(symbol, exchange)
  const day = useIstDay()
  const now = useNow()
  const mounted = useRef(Date.now())
  const { tick } = useSyncExternalStore(prices.subscribe, prices.get)

  const listed = useQuery({
    queryKey: ['sd-options-listing', chain?.exchange, chain?.underlying, day],
    queryFn: ({ signal }) => readListing(chain?.exchange ?? '', chain?.underlying ?? '', signal),
    enabled: enabled && chain !== null,
    staleTime: 60_000,
    retry: false,
  })
  const listing = listed.data?.listing ?? null
  const expiry = listing ? stripExpiry(listing.expiries, now) : null
  // One read of the chain for the contract names; never again to move a price.
  const read = useQuery({
    queryKey: ['sd-atm-strip', chain?.exchange, chain?.underlying, expiry?.date],
    queryFn: ({ signal }) =>
      readChain(chain?.exchange ?? '', chain?.underlying ?? '', expiry?.date ?? '', signal),
    enabled: enabled && chain !== null && expiry !== null,
    staleTime: Number.POSITIVE_INFINITY,
    retry: false,
  })
  const snapshot = read.data?.state === 'ok' ? read.data.chain : null
  const rows = useMemo(
    () => (snapshot?.strikes ?? []).filter((each) => each.ce && each.pe),
    [snapshot]
  )
  const strikes = useMemo(() => rows.map((each) => each.strike), [rows])
  const of = chain && expiry ? `${chain.exchange}:${chain.underlying}:${expiry.date}` : null

  const [shown, setShown] = useState<{
    of: string
    strike: number
    movedAt: number | null
  } | null>(null)
  const mine = shown !== null && shown.of === of ? shown : null
  const row = mine ? (rows.find((each) => each.strike === mine.strike) ?? null) : null
  const spotOf = chain?.future ? (listing?.spot ?? null) : null
  const instruments = useMemo(
    () => [
      ...(row?.ce ? [{ symbol: row.ce.symbol, exchange: row.ce.exchange }] : []),
      ...(row?.pe ? [{ symbol: row.pe.symbol, exchange: row.pe.exchange }] : []),
      ...(spotOf && strikes.length > 0 ? [spotOf] : []),
    ],
    [row, spotOf, strikes.length]
  )
  const { lines } = useFrameLines({ instruments, mode: 'LTP', enabled })

  const spot = chain?.future
    ? (priceOf(spotOf ? lines.get(`${spotOf.exchange}:${spotOf.symbol}`) : undefined)?.ltp ??
      positive(snapshot?.spot))
    : (positive(tick?.ltp) ?? positive(snapshot?.spot))
  useEffect(() => {
    if (of === null) return
    setShown((before) => {
      const current = before !== null && before.of === of ? before.strike : null
      const next = stripStrike(strikes, spot, current)
      if (next === current) return before
      if (next === null) return null
      return { of, strike: next, movedAt: current === null ? null : Date.now() }
    })
  }, [of, strikes, spot])

  // v0.25.0: the page reads the positions for the strike's sheet only while there are legs.
  const legsShown = chain !== null && enabled && row !== null
  const { onShown } = sheet
  useEffect(() => {
    if (!legsShown) return
    onShown?.(true)
    return () => onShown?.(false)
  }, [legsShown, onShown])

  if (chain === null || !enabled) return null
  const failed =
    listed.isError ||
    read.isError ||
    (listed.data !== undefined && listed.data.state !== 'ok' && listed.data.state !== 'none') ||
    (read.data !== undefined && read.data.state !== 'ok' && read.data.state !== 'none')
  // An index with no options listed here: nothing to show and nothing to say.
  if (listed.data?.state === 'none' || read.data?.state === 'none') return null
  if (listing && expiry === null) return null
  if (failed) {
    if (compact) return null
    return (
      <p
        data-atm-strip="unread"
        className="flex min-h-12 shrink-0 items-center gap-1 border-b bg-card px-4 text-sm font-semibold text-[color:var(--text-secondary)]"
      >
        Options not read ·
        <button
          type="button"
          onClick={() => void (listing ? read.refetch() : listed.refetch())}
          className="inline-flex min-h-12 min-w-12 items-center rounded-sm text-[color:var(--brand)] underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          Try again
        </button>
      </p>
    )
  }
  if (!row || !mine || !expiry) {
    return compact ? null : (
      <p
        data-atm-strip="reading"
        className="flex h-12 shrink-0 items-center border-b bg-card px-4 text-sm font-semibold text-[color:var(--text-secondary)]"
      >
        Reading the options
      </p>
    )
  }

  /** The newest trade of the two legs, by the exchange's time, epoch ms; 0 while neither says. */
  let latest = 0
  // v0.25.0: the options' own session, once their hours are known: shut, before today's open
  // (every price is the last session's), or open since `openedAt`.
  const session = hours ? hours.sessionAt(now / 1000) : null
  const shut = hours ? session === null : closed
  const next = hours && session === null ? (hours.sessionFrom?.(now / 1000) ?? null) : null
  const opensToday = next && istDay(next.open * 1000) === istDay(now) ? next.open * 1000 : null
  const openedAt = session ? session.open * 1000 : null
  let waiting = false
  const chip = (leg: SnapLeg, side: 'ce' | 'pe') => {
    const line = lines.get(`${leg.exchange}:${leg.symbol}`)
    const ltp = priceOf(line)?.ltp ?? positive(leg.ltp)
    const close =
      positive(line?.data.prev_close) ?? positive(line?.data.close) ?? positive(leg.close)
    const percent = ltp !== null && close !== null ? ((ltp - close) / close) * 100 : null
    const direction = percent === null ? 'flat' : directionOf(percent, 1)
    const tradeTime = positive((line?.data as Record<string, unknown> | undefined)?.last_trade_time)
    if (tradeTime !== null && tradeTime > latest) latest = tradeTime
    // A price from before this session: the last trade's time where the feed sent one, else when
    // the price came, else the chain read's.
    const tradedAt =
      tradeTime ??
      (line?.updateSource === 'websocket' ? line.lastUpdate : undefined) ??
      snapshot?.as_of ??
      0
    const last = opensToday !== null || (openedAt !== null && tradedAt < openedAt)
    if (last && opensToday === null) waiting = true
    const closedNow = shut && opensToday === null
    const old =
      !closedNow && !last && (quiet || now - (line?.lastUpdate ?? mounted.current) > STRIP_QUIET_MS)
    const grey = closedNow || last || old
    const name = `${strikeWords(mine.strike)} ${side === 'ce' ? 'CE' : 'PE'}`
    return (
      <button
        key={side}
        type="button"
        onClick={() => sheet.onOpen(mine.strike, side)}
        aria-haspopup="dialog"
        data-atm-leg={leg.symbol}
        data-atm-state={closedNow ? 'closed' : last ? 'last' : old ? 'old' : 'current'}
        aria-label={`${name}, expiry ${expiryDay(expiry.date)}: ${
          ltp === null ? 'no price yet' : `₹${formatPrice(ltp)}`
        }${percent === null ? '' : `, ${formatPercent(percent, 1)}`}${
          closedNow
            ? ', market closed'
            : last
              ? ", last session's price"
              : old
                ? ', not current'
                : ''
        }. Open its sheet`}
        className={cn(
          // px-1 and the tighter gaps here: a four-digit price with its change fits the chip at
          // 320 px with Larger text (v0.23.0 phone review L7; it overran by 2 px).
          'flex h-12 min-w-12 flex-col justify-center rounded-[0.75rem] px-1 leading-tight outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring',
          compact ? 'shrink-0' : 'min-w-0 flex-1',
          grey && 'text-[color:var(--stale)]'
        )}
      >
        <span className="flex items-center gap-1 text-[0.8125rem] font-bold whitespace-nowrap">
          {name}
          {old && <Clock aria-hidden="true" className="size-3 shrink-0" />}
        </span>
        <span className="flex items-center gap-0.5 text-xs font-semibold whitespace-nowrap">
          {ltp === null ? '—' : `₹${formatPrice(ltp)}`}
          {percent !== null && !compact && (
            <span
              className={cn('inline-flex items-center gap-0.5', !grey && TREND_TEXT[direction])}
            >
              <TrendArrow direction={direction} className="size-2" />
              {formatPercent(percent, 1)}
            </span>
          )}
          {/* On its side the strip has no line under it: the word goes on the chip. */}
          {last && compact && <span data-atm-word="last">prev</span>}
        </span>
      </button>
    )
  }
  const chips = [chip(row.ce as SnapLeg, 'ce'), chip(row.pe as SnapLeg, 'pe')]
  const opened = sheet.open && (
    <StripSheet
      underlying={chain.underlying}
      exchange={chain.exchange}
      expiry={expiry.date}
      rows={rows}
      strike={sheet.open.strike}
      side={sheet.open.side}
      atm={mine.strike}
      asOf={snapshot?.as_of ?? 0}
      strip={lines}
      now={now}
      marketOpen={sheet.marketOpen}
      onShow={(strike) => sheet.open && sheet.onOpen(strike, sheet.open.side)}
      onClose={sheet.onClose}
      onOrder={sheet.onOrder}
    />
  )
  if (compact)
    return (
      <>
        {chips}
        {opened}
      </>
    )
  const moved =
    mine.movedAt !== null && now - mine.movedAt < MOVED_SHOWN_MS
      ? movedWords(mine.strike, mine.movedAt)
      : null
  return (
    <section
      aria-label="At-the-money options"
      data-atm-strip={String(mine.strike)}
      className="shrink-0 border-b bg-card"
    >
      <div className="flex items-center gap-0.5 px-1">
        {chips[0]}
        <span
          data-atm-expiry="true"
          className="shrink-0 px-0.5 text-center text-xs leading-tight font-semibold text-[color:var(--text-secondary)]"
        >
          Expiry
          <br />
          {expiryDay(expiry.date)}
        </span>
        {chips[1]}
      </div>
      {opensToday !== null || waiting ? (
        <p data-atm-note="last" className={META}>
          Last session&apos;s prices ·{' '}
          {opensToday !== null ? `opens ${hhmm(opensToday)}` : 'no trade yet today'}
        </p>
      ) : shut ? (
        <p data-atm-note="closed" className={META}>
          Market closed{latest > 0 && ` · last ${lastWords(latest, now)}`}
        </p>
      ) : (
        moved && (
          <output data-atm-note="moved" className={cn(META, 'block')}>
            {moved}
          </output>
        )
      )}
      {opened}
    </section>
  )
}
