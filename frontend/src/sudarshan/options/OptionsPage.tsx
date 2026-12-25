/**
 * `/options`: the option chain on the phone (M11.1, O4). One chain model, read by every tab.
 *
 * The address is `/options/<NFO|BFO>/<underlying>?expiry=YYYY-MM-DD&strike=N&tab=straddle`
 * (`words.optionsPath`;
 * the underlying's own exchange is taken too, so another screen can link with what it has). A bare
 * `/options` opens the underlying and expiry last used on this phone, NIFTY's nearest the first
 * time. Prices, open interest, IV and the Greeks move with ticks for the followed window; the far
 * strikes are the snapshot's and say their time.
 *
 * `/options?view=buildup` is the F&O build-up board (M11.11, `BuildupBoard.tsx`) and
 * `/options?view=payoff` the payoff (M11.7, `PayoffView.tsx`): views of this page, not pages of
 * their own.
 *
 * No order code here: the tabs open the existing strike sheet and, from it, the existing ticket.
 */
import { useQuery } from '@tanstack/react-query'
import { Unplug } from 'lucide-react'
import { memo, useCallback, useEffect, useMemo, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate, useParams, useSearchParams } from 'react-router'
import { PlaceOrderDialog } from '@/components/trading/PlaceOrderDialog'
import { cn } from '@/lib/utils'
import { useThemeStore } from '@/stores/themeStore'
import { AccessNotice } from '@/sudarshan/AccessNotice'
import { usePriceAccess } from '@/sudarshan/access'
import { comboPath } from '@/sudarshan/chart/prefs'
import { useMarketOpen, useNow } from '@/sudarshan/dashboard/hooks'
import {
  CALENDAR_LOADING,
  type MarketCalendar,
  MarketCalendarSource,
  useIstDay,
} from '@/sudarshan/dashboard/MarketCalendar'
import { HELD_REREAD_MS, HeldContext } from '@/sudarshan/ticket/held'
import { type PlacedHandlers, useHeldTickets } from '@/sudarshan/ticket/useHeldTickets'
import type { OrderRequest } from '@/sudarshan/watchlist/SymbolSheet'
import { readListing } from './api'
import { BuildupBoard } from './BuildupBoard'
import { ChainTab } from './ChainTab'
import { Header } from './Header'
import { IvTab } from './IvTab'
import { LegSheets } from './LegSheets'
import { OiTab } from './OiTab'
import { PayoffView } from './PayoffView'
import { wideChainPath } from './phoneChain'
import { readLastChain, saveLastChain } from './prefs'
import { StraddleTab } from './StraddleTab'
import { StrikeEntry } from './StrikeEntry'
import { useSheets } from './sheets'
import { clockTime } from './TimedRefresh'
import { UnderlyingSheet } from './UnderlyingSheet'
import { useChainModel } from './useChainModel'
import { foExchange, optionsPath } from './words'

// Kept for the tests that wait on it: the wait itself lives with the ticket's held rule.
export { HELD_REREAD_MS }

const ACTION =
  'inline-flex min-h-12 items-center justify-center rounded-[0.875rem] bg-primary px-6 text-base font-semibold text-primary-foreground outline-none hover:bg-primary/90 focus-visible:ring-[3px] focus-visible:ring-ring/50'
const QUIET =
  'inline-flex min-h-12 items-center rounded-sm text-sm font-semibold text-[color:var(--brand)] underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring'
const NOTE = 'text-sm font-semibold text-[color:var(--text-secondary)]'

type Tab = 'chain' | 'oi' | 'iv' | 'straddle'
const TABS: Array<{ tab: Tab; label: string }> = [
  { tab: 'chain', label: 'Chain' },
  { tab: 'oi', label: 'OI' },
  { tab: 'iv', label: 'IV' },
  { tab: 'straddle', label: 'Straddle' },
]
const tabOf = (text: string | null): Tab => TABS.find((each) => each.tab === text)?.tab ?? 'chain'

export const LOGIN_NEEDED = "Today's Upstox login is needed to read the option chain."
const WIDE_CHAIN = 'Open the wide option chain'

/** The card that stands in for the chain while today's Upstox login is missing. */
function LoginNeeded({ words }: { words: string }) {
  return (
    <section
      data-options-state="signin"
      className="flex flex-col items-start gap-2 rounded-[1.125rem] border border-[color:var(--gold)] bg-card px-4 py-3.5 shadow-[var(--shadow-card)]"
    >
      <h2 className="flex items-start gap-2.5 text-[0.9375rem] font-bold">
        <span className="flex size-8 shrink-0 items-center justify-center rounded-[0.625rem] bg-[color:var(--gold-tint)] text-[color:var(--gold-ink)]">
          <Unplug aria-hidden="true" className="size-[1.125rem]" />
        </span>
        <span className="pt-1">{words}</span>
      </h2>
      <Link to="/broker" className={ACTION}>
        Reconnect
      </Link>
    </section>
  )
}

/**
 * The parts below do not change with a tick, so they are kept out of the once-a-frame redraw: the
 * calendar's reader, the tab strip, and the app's own order ticket.
 */
const Calendar = memo(MarketCalendarSource)

const TabStrip = memo(function TabStrip({ tab, onPick }: { tab: Tab; onPick: (tab: Tab) => void }) {
  return (
    <div
      role="tablist"
      aria-label="Views of the chain"
      className="grid grid-flow-col auto-cols-fr gap-1 border-b border-[color:var(--border-subtle)]"
    >
      {TABS.map((each) => (
        <button
          key={each.tab}
          type="button"
          role="tab"
          id={`sd-options-tab-${each.tab}`}
          aria-selected={tab === each.tab}
          aria-controls="sd-options-panel"
          onClick={() => onPick(each.tab)}
          className={cn(
            '-mb-px min-h-12 border-b-[3px] text-[0.9375rem] font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring',
            tab === each.tab
              ? 'border-[color:var(--brand)] font-bold text-primary'
              : 'border-transparent text-[color:var(--text-secondary)]'
          )}
        >
          {each.label}
        </button>
      ))}
    </div>
  )
})

/**
 * The app's own order ticket, opened by the strike sheet's Buy and Sell: no order code here. A
 * Place that went, or may have gone (not confirmed), is told to the page (`placed`), which
 * reads the held marks again; what the ticket sends is its own, unchanged.
 */
const Ticket = memo(function Ticket({
  order,
  onClose,
  placed,
}: {
  order: OrderRequest | null
  onClose: () => void
  placed: PlacedHandlers
}) {
  return (
    <PlaceOrderDialog
      open={order !== null}
      onOpenChange={(next) => {
        if (!next) onClose()
      }}
      symbol={order?.item.symbol ?? ''}
      exchange={order?.item.exchange ?? ''}
      action={order?.action ?? 'BUY'}
      lotSize={order?.contract.lotSize ?? 1}
      tickSize={order?.contract.tickSize ?? 0.05}
      product={order?.product}
      strategy="Options"
      {...placed}
    />
  )
})

/**
 * SUDARSHAN (M11.11, N6.4): `/options?view=buildup` is the build-up board; `?view=payoff` the
 * payoff of what is held or picked (M11.7, N11.2); anything else, the chain.
 */
export default function OptionsPage() {
  const [query] = useSearchParams()
  const view = query.get('view')
  return view === 'buildup' ? <BuildupBoard /> : view === 'payoff' ? <PayoffView /> : <ChainPage />
}

function ChainPage() {
  const params = useParams<{ exchange: string; underlying: string }>()
  const [query, setQuery] = useSearchParams()
  const navigate = useNavigate()
  const location = useLocation()
  const exchange = foExchange(params.exchange)
  const underlying = (params.underlying ?? '').toUpperCase()
  const named = exchange !== null && /^[A-Z0-9&_-]{1,40}$/.test(underlying)

  const access = usePriceAccess()
  const [market, setMarket] = useState<MarketCalendar>(CALENDAR_LOADING)
  const day = useIstDay()
  const { isOpen } = useMarketOpen(market)
  const now = useNow()
  const sheets = useSheets()
  const picking = sheets.sheet?.sheet === 'underlying'
  /** What the open strike sheet needs followed, beside the window. */
  const [sheetFollows, setSheetFollows] = useState<string[]>([])
  /** What the Straddle tab needs followed: a far strike's two legs, nothing for a window strike. */
  const [straddleFollows, setStraddleFollows] = useState<string[]>([])
  const [legFollow, setLegFollow] = useState<string | null>(null)
  const follows = useMemo(
    () => [...straddleFollows, ...sheetFollows, ...(legFollow ? [legFollow] : [])],
    [straddleFollows, sheetFollows, legFollow]
  )
  const appMode = useThemeStore((state) => state.appMode)

  // The expiries: read when the chain is named and again on a new day in India.
  const read = useQuery({
    queryKey: ['sd-options-listing', exchange, underlying, day],
    queryFn: ({ signal }) => readListing(exchange ?? '', underlying, signal),
    enabled: named && exchange !== 'MCX',
    staleTime: 60_000,
    retry: false,
  })
  const listing = read.data?.listing ?? null
  const asked = query.get('expiry')
  const [remembered] = useState(() => readLastChain())
  const dates = listing?.expiries.map((each) => each.date) ?? []
  // v0.25.0: an expiry the address names that is not listed (passed, or never one) gives the first
  // live expiry, not the one remembered: the listing holds only the expiries that still trade.
  const lastUsed =
    remembered.underlying === underlying && remembered.expiry && dates.includes(remembered.expiry)
      ? remembered.expiry
      : null
  const expiry = (asked ? (dates.includes(asked) ? asked : null) : lastUsed) ?? dates[0] ?? null

  useEffect(() => {
    if (listing && expiry && (listing.exchange === 'NFO' || listing.exchange === 'BFO'))
      saveLastChain({ exchange: listing.exchange, underlying: listing.underlying, expiry })
  }, [listing, expiry])
  // v0.25.0 (seen 14 Dec: ?expiry=2026-11-23 while 15 Dec was shown): the address says the expiry
  // shown. One it names that the listing lacks is replaced by it, the rest of the address kept.
  useEffect(() => {
    if (!listing || !expiry || !asked || asked === expiry) return
    const params = new URLSearchParams(query)
    params.set('expiry', expiry)
    setQuery(params, { replace: true, state: location.state })
  }, [listing, expiry, asked, query, setQuery, location.state])

  const ready = access.state === 'ready'
  const tab = tabOf(query.get('tab'))
  const live = useChainModel({
    listing,
    expiry,
    apiKey: access.apiKey,
    marketOpen: listing ? isOpen(listing.exchange) : null,
    now,
    sheet: follows,
    vix: tab === 'iv', // N2.1: India VIX only while the IV tab shows
    enabled: ready,
  })
  // SUDARSHAN M11.1 N15.4: the legs held are marked on the Chain tab, from the positions book the
  // payoff reads and by its rules: read when the chain is drawn, after an order event, on a
  // reconnect, on return and every 45 s while the market is open (v0.26.0, F6). H1: also while a
  // strike sheet or its ticket is open over another tab (the Straddle tab's Trade the legs), for
  // the product below.
  const ordering =
    sheets.sheet?.sheet === 'strike' ||
    sheets.sheet?.sheet === 'leg' ||
    sheets.sheet?.sheet === 'ticket'
  const book = useHeldTickets({
    apiKey: access.apiKey,
    enabled: ready && (tab === 'chain' || ordering) && live.model !== null,
    marketOpen: () => (listing ? isOpen(listing.exchange) : null),
  })
  // H1 (v0.24.0 phone review): an order on something already held uses its product. The strike
  // sheet and a leg's own sheet read these positions (`HeldContext`), open a leg held in one
  // product in it and say so; a Place is read back into the marks a moment later (`book.ticket`).
  const held = book.marks
  // A leg's own sheet keeps that leg followed, as the strike sheet it came from did.
  const legOpen = sheets.sheet?.sheet === 'leg' ? sheets.sheet : null
  const legKey =
    (legOpen &&
      live.model?.rows.find((each) => each.strike === legOpen.strike)?.[legOpen.side]?.key) ||
    null
  useEffect(() => setLegFollow(legKey), [legKey])
  const pickTab = useCallback(
    (next: Tab) => {
      const params = new URLSearchParams(query)
      if (next === 'chain') params.delete('tab')
      else params.set('tab', next)
      setQuery(params, { replace: true })
    },
    [query, setQuery]
  )
  const pickExpiry = useCallback(
    (next: string) => {
      const params = new URLSearchParams(query)
      params.set('expiry', next)
      setQuery(params, { replace: true })
    },
    [query, setQuery]
  )
  const openStraddle = useCallback(
    (strike: number) => {
      const params = new URLSearchParams(query)
      params.set('tab', 'straddle')
      params.set('strike', String(strike))
      setQuery(params, { replace: true })
    },
    [query, setQuery]
  )
  // N11.4: the picked legs live in the address, so a reload keeps them.
  const pickLegs = useCallback(
    (text: string) => {
      const params = new URLSearchParams(query)
      if (text) params.set('picks', text)
      else params.delete('picks')
      setQuery(params, { replace: true, state: location.state })
    },
    [query, setQuery, location.state]
  )
  const pickUnderlying = useCallback(() => sheets.open({ sheet: 'underlying' }), [sheets.open])
  const openStrike = useCallback(
    (strike: number, side: 'ce' | 'pe') => sheets.open({ sheet: 'strike', strike, side }),
    [sheets.open]
  )

  if (!named) {
    const last = readLastChain()
    // v0.25.0: a remembered expiry before today in India has passed: the address names none, and
    // the page opens the first live one.
    const expiry = last.expiry !== null && last.expiry >= day ? last.expiry : null
    return <Navigate replace to={optionsPath(last.exchange, last.underlying, { expiry })} />
  }

  // The picker's own history entry is replaced by the chain picked, so Back leaves the page.
  const pick = (to: 'NFO' | 'BFO', name: string) =>
    navigate(optionsPath(to, name), { replace: true })
  const sheet = picking && (
    <UnderlyingSheet current={underlying} onPick={pick} onClose={sheets.close} />
  )
  const other = (
    <button type="button" onClick={pickUnderlying} className={QUIET}>
      Pick another underlying
    </button>
  )
  const calendar = <Calendar key={day} onChange={setMarket} />

  if (!listing || !expiry) {
    const state =
      exchange === 'MCX' ? 'none' : (read.data?.state ?? (read.isError ? 'unavailable' : 'reading'))
    const words =
      exchange === 'MCX'
        ? 'Upstox has no option chain for MCX. Use the wide option chain for it.'
        : (read.data?.words ??
          (state === 'reading'
            ? 'Reading the expiries.'
            : 'The expiries could not be read. Try again in a moment.'))
    return (
      <div data-options-page="true" className="flex flex-col gap-3">
        {calendar}
        <h1 className="sd-display text-[1.75rem] leading-none font-bold">{underlying} options</h1>
        <div data-options-state={state} className="flex flex-col items-start gap-1">
          <p className={NOTE}>{words}</p>
          {state === 'none' && (
            <Link to={wideChainPath(exchange, underlying)} className={QUIET}>
              {WIDE_CHAIN}
            </Link>
          )}
          {state === 'unavailable' && (
            <button type="button" onClick={() => void read.refetch()} className={QUIET}>
              Try again
            </button>
          )}
          {state !== 'reading' && other}
        </div>
        {sheet}
      </div>
    )
  }

  const { status, model } = live
  const ticket = sheets.sheet?.sheet === 'ticket' ? sheets.sheet.order : null
  const dim = live.line.kind !== 'live' && live.line.kind !== 'closed' && !live.feed.connected
  const strikeAsked = Number(query.get('strike'))
  const startAt = query.get('strike') && Number.isFinite(strikeAsked) ? strikeAsked : null
  const sheetFeed = {
    lines: live.lines,
    directions: live.directions,
    feed: live.feed,
    now,
    marketOpen: isOpen(listing.exchange),
  }
  const strike = sheets.sheet?.sheet === 'strike' ? sheets.sheet.strike : 0
  const openLeg = (of: number, side: 'ce' | 'pe') => sheets.open({ sheet: 'leg', strike: of, side })
  const loggedOut = access.state === 'upstox-logged-out' || status.state === 'signin'
  const heldAt = model ? clockTime(model.asOf) : null
  return (
    <HeldContext.Provider value={book.book}>
      <div data-options-page="true" className="flex flex-col gap-3">
        {calendar}
        <Header
          listing={listing}
          expiry={expiry}
          live={live}
          now={now}
          bare={!ready || loggedOut}
          onUnderlying={pickUnderlying}
          onExpiry={pickExpiry}
        />
        {loggedOut ? (
          <LoginNeeded
            words={status.state === 'signin' && status.words ? status.words : LOGIN_NEEDED}
          />
        ) : !ready ? (
          <AccessNotice access={access} />
        ) : (
          <>
            {status.state === 'reading' && !model && (
              <output data-options-state="reading" className={NOTE}>
                Reading the option chain.
              </output>
            )}
            {status.state !== 'ok' && status.state !== 'reading' && (
              <div data-options-state={status.state} className="flex flex-col items-start">
                <p className={NOTE}>
                  {status.words}
                  {model &&
                    ` Prices keep moving; open interest is as of ${heldAt}.${status.source === 'fallback' ? ' OI change is not available.' : ''}`}
                </p>
                {status.state === 'none' ? (
                  <Link to={wideChainPath(listing.exchange, listing.underlying)} className={QUIET}>
                    {WIDE_CHAIN}
                  </Link>
                ) : (
                  <button type="button" onClick={live.refresh} className={QUIET}>
                    Try again
                  </button>
                )}
              </div>
            )}
            {model && <TabStrip tab={tab} onPick={pickTab} />}
            {model && (
              <div role="tabpanel" id="sd-options-panel" aria-labelledby={`sd-options-tab-${tab}`}>
                {tab === 'oi' && <OiTab model={model} dim={dim} />}
                {tab === 'iv' && (
                  <IvTab
                    model={model}
                    dim={dim}
                    vol={{
                      apiKey: access.apiKey,
                      underlying: listing.spot,
                      vix: live.vix,
                      feed: live.feed,
                      marketOpen: isOpen('NSE_INDEX'),
                      now,
                    }}
                  />
                )}
                {tab === 'chain' && (
                  <ChainTab
                    model={model}
                    chainKey={`${listing.exchange}:${listing.underlying}:${expiry}`}
                    context={{
                      underlying: listing.underlying,
                      expiry,
                      spot: live.spot,
                      line: live.line,
                      now,
                    }}
                    directions={live.directions}
                    dim={dim}
                    startAt={startAt}
                    onOpen={openStrike}
                    onStraddle={openStraddle}
                    onCombine={(legs) => navigate(comboPath({ legs }))}
                    picks={query.get('picks')}
                    onPicks={pickLegs}
                    heldLegs={held}
                    heldUnread={book.failed}
                  />
                )}
                {tab === 'straddle' && access.apiKey && (
                  <StraddleTab
                    model={model}
                    chainKey={`${listing.exchange}:${listing.underlying}:${expiry}`}
                    underlying={listing.underlying}
                    startAt={startAt}
                    followed={live.plan.strikes}
                    lines={live.lines}
                    epoch={live.feed.epoch}
                    apiKey={access.apiKey}
                    appMode={appMode}
                    dim={dim}
                    onFollow={setStraddleFollows}
                    onTrade={openStrike}
                    onFullChart={navigate}
                  />
                )}
              </div>
            )}
            {model && (
              <LegSheets
                model={model}
                expiry={expiry}
                leg={legOpen}
                adding={sheets.sheet?.sheet === 'addToList' ? sheets.sheet : null}
                onAddToList={(leg) => sheets.open({ ...leg, sheet: 'addToList' })}
                alert={sheets.sheet?.sheet === 'alert' ? sheets.sheet.alert : null}
                apiKey={access.apiKey}
                feed={sheetFeed}
                onClose={sheets.close}
                onOrder={(order) => sheets.open({ sheet: 'ticket', order })}
                onAlert={(alert) => sheets.open({ sheet: 'alert', alert })}
              />
            )}
            {model && sheets.sheet?.sheet === 'strike' && (
              <StrikeEntry
                listing={listing}
                expiry={expiry}
                model={model}
                asOf={model.asOf}
                strike={sheets.sheet.strike}
                side={sheets.sheet.side}
                onLeg={(side) => openLeg(strike, side)}
                feed={sheetFeed}
                onClose={sheets.close}
                onOrder={(order) => sheets.open({ sheet: 'ticket', order })}
                onFollow={setSheetFollows}
              />
            )}
          </>
        )}
        {/* v0.25.0: on a phone /optionchain opens this page; the wide table, on purpose, from its
            foot (a chain with no options already offers it above). */}
        {status.state !== 'none' && (
          <Link
            to={wideChainPath(listing.exchange, listing.underlying)}
            data-options-wide="true"
            className={cn(QUIET, 'self-start')}
          >
            {WIDE_CHAIN}
          </Link>
        )}
        <Ticket order={ticket} onClose={sheets.close} placed={book.ticket} />
        {sheet}
      </div>
    </HeldContext.Provider>
  )
}
