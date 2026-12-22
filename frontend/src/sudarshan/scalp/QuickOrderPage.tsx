/**
 * `/quick-order`: a phone screen for buying index options quickly (D22). The index and its level,
 * the strikes at the money, what is held with its Exit, and Buy CE and Buy PE under the thumb.
 *
 * The rules live beside it, each with its own tests: `rules.ts` (the ATM, the limit, when a price
 * is current), `press.ts` (nothing changes under a finger), `buys.ts` (one press, one order; no
 * answer is "Not sure if it was placed"), `gate.ts` (what stops a buy) and `orders.ts` (the app's
 * own senders). This file only puts them on the screen.
 *
 * It ships off (`setting.ts`): off, it reads no price and buys nothing, and says how to turn it on.
 */
import { ChevronDown, Pointer, Settings2 } from 'lucide-react'
import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router'
import { cn } from '@/lib/utils'
import { onModeChange, useThemeStore } from '@/stores/themeStore'
import { AccessNotice } from '@/sudarshan/AccessNotice'
import { type PriceAccess, usePriceAccess } from '@/sudarshan/access'
import { coverFor } from '@/sudarshan/books/cards/PositionActions'
import { exitWarning, positionId } from '@/sudarshan/books/cards/PositionCards'
import { ACTION, OUTLINED } from '@/sudarshan/books/cards/parts'
import { exitStays } from '@/sudarshan/books/cards/stays'
import { useBookOverlay } from '@/sudarshan/books/cards/useBookOverlay'
import { useFramePrices } from '@/sudarshan/books/cards/useFramePrices'
import { useBookFeed } from '@/sudarshan/books/feed'
import { useMarketCalendar } from '@/sudarshan/books/market'
import { exitMark, isHeld, sentMarksNow, useSentMarks } from '@/sudarshan/books/sent'
import { formatPrice } from '@/sudarshan/dashboard/format'
import { useNow } from '@/sudarshan/dashboard/hooks'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import { useHeaderHeight } from '@/sudarshan/layout/headerHeight'
import { SpotChange } from '@/sudarshan/options/Header'
import { expiryDay, expirySpeech } from '@/sudarshan/options/words'
import { useKillSwitch } from '@/sudarshan/risk/killSwitch'
import { heldMarks, heldProduct } from '@/sudarshan/ticket/held'
import { ticketProduct } from '@/sudarshan/ticket/productPref'
import { useRereadAfterPlace } from '@/sudarshan/ticket/useHeldTickets'
import type { Position } from '@/types/trading'
import { BuyBar } from './BuyBar'
import {
  type Buy,
  buysNow,
  claimBuy,
  dismissBuy,
  holdOf,
  QUIET_MS,
  unproven,
  useBuys,
} from './buys'
import { useLotCap } from './freeze'
import { type Block, screenBlock, sideBlock } from './gate'
import { type ExitWhat, HeldList } from './HeldList'
import { dayTotal, isOpenRow, listOrder, optionRows } from './held'
import { Ladder, type LadderRow } from './Ladder'
import { exitHalf, exitPosition, exitPositions, halfOf, sendBuy } from './orders'
import { useChangedAt, useFrozen, usePressLock } from './press'
import {
  type AskWhy,
  askReasons,
  clampLots,
  INDICES,
  type Index,
  indexOf,
  kindFor,
  marketOffered,
  type PriceState,
  type Side,
} from './rules'
import { BuyConfirm, ExitAllConfirm, ExitConfirm, ExpirySheet, SettingsSheet } from './Sheets'
import {
  asksFirst,
  changeSettings,
  type QuickSettings,
  reaches,
  setAsksFirst,
  useQuickSettings,
} from './setting'
import { orderOf, type Target, targetOf } from './target'
import { useQuickBooks } from './useQuickBooks'
import { type Picks, useQuickChain } from './useQuickChain'
import { askWarnings, buyNews, priceWarning, strikeName } from './words'

/** While a buy is not known to have been placed, the order book is read this often. */
export const LOOK_MS = 10_000

const NOTE = 'text-sm font-semibold text-[color:var(--text-secondary)]'
const LINK =
  'inline-flex min-h-12 items-center self-start rounded-sm text-sm font-semibold text-[color:var(--brand)] underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring'
const FOLLOW: Picks = { ce: null, pe: null }

export default function QuickOrderPage() {
  const settings = useQuickSettings()
  return settings.reach === 'off' ? <Setup /> : <Screen settings={settings} />
}

/** The screen as it ships: off, saying what it is and how it is turned on. */
function Setup() {
  return (
    <div data-quick-order="off" className="flex flex-col gap-3 md:mx-auto md:max-w-xl">
      <h1 className="sd-display text-[1.75rem] leading-none font-bold">Quick order</h1>
      <section className="flex flex-col gap-3 rounded-[1.125rem] border bg-card px-4 py-4 shadow-[var(--shadow-card)]">
        <h2 className="flex items-center gap-2 text-base font-bold">
          <Pointer aria-hidden="true" className="size-5 text-[color:var(--brand)]" />
          Quick order is off
        </h2>
        <p className="text-sm">
          One screen to buy NIFTY, BANKNIFTY and SENSEX options at the money, and to exit them, with
          the buttons under your thumb.
        </p>
        <ul className="flex list-disc flex-col gap-1.5 pl-5 text-sm">
          <li>Each order asks first, until you choose otherwise.</li>
          <li>It starts in Analyze mode only: buys go to the sandbox, never to Upstox.</li>
          <li>Live is a separate choice, in the settings of this screen.</li>
          <li>The choice is kept on this phone.</li>
        </ul>
        <button
          type="button"
          onClick={() => changeSettings({ reach: 'analyze' })}
          className={cn(ACTION, 'bg-primary text-primary-foreground hover:bg-primary/90')}
        >
          Turn on for Analyze mode
        </button>
      </section>
    </div>
  )
}

interface AskedBuy {
  target: Target
  why: AskWhy[]
}
interface AskedExitState {
  id: string
  what: ExitWhat
  lot: number | null
  why: AskWhy[]
}

function Screen({ settings }: { settings: QuickSettings }) {
  const [query, setQuery] = useSearchParams()
  const location = useLocation()
  const navigate = useNavigate()
  const access = usePriceAccess()
  const mode = useThemeStore((state) => state.appMode)
  const sandbox = mode === 'analyzer'
  const risk = useKillSwitch()
  const now = useNow()
  const { isOpen, anyOpen } = useMarketCalendar()
  const buys = useBuys()
  const marks = useSentMarks()
  const press = usePressLock()
  const { overlay, open, close } = useBookOverlay()
  const header = useHeaderHeight()

  // -- the index, the expiry, and what the trader has picked -------------------------------
  // The address is read once; after that it follows the screen, so a reload opens the same place.
  const [at, setAt] = useState<{ index: Index; day: string | null }>(() => ({
    index: indexOf(query.get('u')) ?? indexOf(settings.index) ?? INDICES[0],
    day: query.get('expiry'),
  }))
  const { index } = at
  const [picks, setPicks] = useState<Picks>(FOLLOW)
  const [wanted, setWanted] = useState(1)
  const [askedBuy, setAskedBuy] = useState<AskedBuy | null>(null)
  const [askedExit, setAskedExit] = useState<AskedExitState | null>(null)
  const ready = access.state === 'ready'
  const chain = useQuickChain({
    index,
    asked: at.day,
    apiKey: access.apiKey,
    enabled: ready,
    isOpen,
    now,
    sides: settings.sides,
    pins: [
      ['ce', picks.ce],
      ['pe', picks.pe],
      ...(askedBuy ? [[askedBuy.target.side, askedBuy.target.strike] as const] : []),
    ],
  })
  const { expiry } = chain
  // The expiry first shown stays the one shown, past its last minute too: it never rolls to the
  // next one by itself, under a finger that means the one it saw.
  useEffect(() => {
    if (expiry !== null) setAt((was) => (was.day === expiry ? was : { ...was, day: expiry }))
  }, [expiry])
  const named = expiry === null ? null : `${index.underlying}:${expiry}`
  useEffect(() => {
    // Not while a sheet is open: its own entry goes away with Back.
    if (named === null || overlay !== null) return
    const [underlying, day] = named.split(':')
    if (query.get('u') === underlying && query.get('expiry') === day) return
    const params = new URLSearchParams(query)
    params.set('u', underlying)
    params.set('expiry', day)
    setQuery(params, { replace: true, state: location.state })
  }, [named, overlay, query, setQuery, location.state])
  /** Another index or expiry: both sides follow its ATM; another index starts at one lot. */
  const goTo = (to: Index, day: string | null) => {
    if (to !== index) {
      changeSettings({ index: to.underlying })
      setWanted(1)
    }
    setPicks(FOLLOW)
    setAt({ index: to, day })
  }

  const books = useQuickBooks({ apiKey: access.apiKey, marketOpen: anyOpen })
  // After an order: the books now, and once more when the broker's should have caught up. An Exit
  // all's answers come close together and share the first read.
  const again = useRereadAfterPlace(books.refresh).onSuccess
  const readAt = useRef(0)
  const reread = useCallback(() => {
    const at = Date.now()
    if (Math.abs(at - readAt.current) >= 1_000) {
      readAt.current = at
      books.refresh()
    }
    again()
  }, [books.refresh, again])
  const atmRow = chain.rowOf(chain.atm)
  const anyLeg = atmRow?.ce ?? atmRow?.pe ?? null
  const lot = anyLeg?.lot ?? null
  const cap = useLotCap(access.apiKey, index, anyLeg)
  const lots = clampLots(wanted, cap)
  const kind = expiry ? kindFor(settings.kind, expiry, now) : settings.kind

  // -- what is drawn: it stands still while a finger is down -------------------------------
  const sideOf = (side: Side, strike: number | null) => {
    const leg = chain.rowOf(strike)?.[side] ?? null
    return leg && strike !== null ? { strike, leg, price: chain.priceOf(leg) } : null
  }
  const legs = {
    ce: sideOf('ce', picks.ce ?? chain.atm),
    pe: sideOf('pe', picks.pe ?? chain.atm),
  }
  const ladder: LadderRow[] = chain.shown.map((strike) => ({
    strike,
    atm: strike === chain.atm,
    ce: sideOf('ce', strike),
    pe: sideOf('pe', strike),
  }))
  const own = `${named}:${picks.ce}:${picks.pe}:${settings.sides}`
  const drawn = useFrozen({ legs, ladder }, press.down, own)
  const held = heldMarks(books.positions.rows)
  const usual = ticketProduct(index.exchange) ?? 'MIS'
  const targetFor = (side: Side, from: typeof legs.ce, ofLots: number): Target | null =>
    from === null
      ? null
      : targetOf({
          side,
          ...from,
          lots: ofLots,
          kind,
          step: settings.step,
          product: heldProduct(held.get(from.leg.key), from.leg.exchange) ?? usual,
        })
  const targets = {
    ce: targetFor('ce', drawn.legs.ce, lots),
    pe: targetFor('pe', drawn.legs.pe, lots),
  }
  const ceChanged = useChangedAt(targets.ce?.symbol ?? null)
  const peChanged = useChangedAt(targets.pe?.symbol ?? null)
  const changed = { ce: ceChanged, pe: peChanged }

  // -- what stops a buy --------------------------------------------------------------------
  const asks = asksFirst(settings, mode, now) || !reaches(settings, mode)
  const block = screenBlock({
    settings,
    mode,
    risk,
    marketOpen: chain.marketOpen,
    opensAt: chain.opensAt,
    stoppedAt: chain.stoppedAt,
    now,
  })
  const shut: Block | null = chain.dropped
    ? { why: 'Today’s expiry has stopped trading. Pick the next one.', next: { to: 'expiry' } }
    : block
  const [, wake] = useReducer((count: number) => count + 1, 0)
  useEffect(() => {
    if (buys.pressedAt === null) return
    const left = buys.pressedAt + QUIET_MS - Date.now()
    if (left <= 0) return
    const timer = setTimeout(wake, left + 10)
    return () => clearTimeout(timer)
  }, [buys.pressedAt])
  const hold = holdOf(buys, sandbox, Date.now())
  const last: Buy | null = sandbox ? buys.sandbox : buys.live

  // Not known to have been placed: the order book is read at once and every few seconds.
  const look = books.cover.orders.refresh
  const unsure = hold === 'unsure'
  useEffect(() => {
    if (!unsure) return
    void look()
    const timer = setInterval(() => void look(), LOOK_MS)
    return () => clearInterval(timer)
  }, [unsure, look])

  // -- buying ------------------------------------------------------------------------------
  const shutAll = useRef(close)
  shutAll.current = close
  // Live and the sandbox are two books: a question asked in one is not answered in the other.
  useEffect(
    () =>
      onModeChange(() => {
        setAskedBuy(null)
        setAskedExit(null)
        shutAll.current()
      }),
    []
  )
  const send = (target: Target) => {
    const order = orderOf(target)
    if (order === null || access.apiKey === null || shut !== null) return
    const buy = claimBuy(order, { sandbox, known: books.orderIds })
    if (buy)
      void sendBuy(buy, access.apiKey).then((went) => {
        if (went) reread()
      })
  }
  const pressBuy = (side: Side, target: Target, pressedAt: number) => {
    const at = Date.now()
    if (shut !== null || holdOf(buysNow(), sandbox, at) !== null) return
    const why = askReasons({
      asks,
      earlier: unproven(buysNow(), sandbox, at) !== null,
      price: target.price,
      changedAt: changed[side].at(),
      pressedAt,
    })
    if (why.length === 0) return send(target)
    setAskedBuy({ target, why })
    open({ act: 'buy', row: target.symbol })
  }
  /** The buy asked about, as it stands now: the strike pressed, its limit on the ask of the moment. */
  const buyNow = useFrozen(
    askedBuy
      ? (targetFor(
          askedBuy.target.side,
          sideOf(askedBuy.target.side, askedBuy.target.strike),
          askedBuy.target.lots
        ) ?? { ...askedBuy.target, price: { kind: 'none' } as PriceState })
      : null,
    press.down,
    askedBuy?.target.symbol ?? ''
  )
  const earlier = unproven(buys, sandbox, now)
  const buyWhy: AskWhy[] =
    askedBuy && buyNow
      ? askReasons({
          asks: true,
          earlier: earlier !== null,
          price: buyNow.price,
          changedAt: askedBuy.why.includes('moved') ? 0 : null,
          pressedAt: 0,
        })
      : []
  const buyStopped =
    shut?.why ??
    (hold === 'unsure' || hold === 'sending'
      ? 'An earlier buy has no answer yet. Wait for it.'
      : buyNow && sideBlock(buyNow.price, buyNow.quantity)
        ? 'Nobody offers this contract just now.'
        : null)

  // -- holding -----------------------------------------------------------------------------
  const rows = optionRows(books.positions.rows)
  const listed = useRef<{ sandbox: boolean; ids: string[] }>({ sandbox, ids: [] })
  const before = listed.current.sandbox === sandbox ? listed.current.ids : []
  const order = books.positions.at === null ? before : listOrder(before, rows, index.underlying)
  useEffect(() => {
    listed.current = { sandbox, ids: order }
  })
  const priced = useFramePrices({ items: rows, bookAt: books.positions.at, marketOpen: isOpen })
  const feed = useBookFeed(
    priced.rows.map((row) => ({
      exchange: row.item.exchange,
      ltp: row.ltp ?? undefined,
      quantity: row.item.quantity,
      _at: row.at,
      _live: row.live,
    })),
    priced.feed,
    isOpen
  )
  const heldRows = priced.rows.map((row) => ({
    row,
    mark: exitMark(marks, sandbox, positionId(row.item)),
    stale: feed.stale({
      exchange: row.item.exchange,
      ltp: row.ltp ?? undefined,
      quantity: row.item.quantity,
      _at: row.at,
      _live: row.live,
    }),
  }))
  const byId = new Map(heldRows.map((each) => [positionId(each.row.item), each]))
  const shownRows = order.flatMap((id) => byId.get(id) ?? [])
  const openRows = shownRows.filter(({ row }) => isOpenRow(row.item))
  const freeRows = openRows.filter(({ mark }) => !isHeld(mark))
  const others = books.positions.rows.filter(isOpenRow).length - openRows.length
  /** How current the price an exit goes at is, for what it says first. */
  const rowPrice = (each: (typeof heldRows)[number]): PriceState => {
    const venue = isOpen(each.row.item.exchange)
    if (venue === false) return { kind: 'closed' }
    if (each.stale) return { kind: 'old', at: each.row.at }
    return venue === null ? { kind: 'hours' } : { kind: 'ok' }
  }
  const exitNow = (position: Position, what: ExitWhat, ofLot: number | null) =>
    void (what === 'half'
      ? exitHalf(position, ofLot, sandbox, reread)
      : exitPosition(position, sandbox, reread))
  const pressExit = (position: Position, what: ExitWhat, ofLot: number | null) => {
    const id = positionId(position)
    const mark = exitMark(sentMarksNow(), sandbox, id)
    const earlier = mark?.expired === true
    const each = byId.get(id)
    if (isHeld(mark) || !each) return
    const why = askReasons({
      asks,
      earlier,
      price: rowPrice(each),
      changedAt: null,
      pressedAt: Date.now(),
    })
    if (why.length === 0) return exitNow(position, what, ofLot)
    setAskedExit({ id, what, lot: ofLot, why })
    open({ act: 'exit', row: id })
  }
  const exitWords = (
    why: readonly AskWhy[],
    price: PriceState,
    mark: ReturnType<typeof exitMark>
  ) => {
    const said = exitWarning(mark)
    return [...(said ? [said] : []), ...askWarnings(why, { earlier: null, price, contract: '' })]
  }
  const exiting = askedExit && overlay?.act === 'exit' ? byId.get(askedExit.id) : undefined
  const exitQuantity = exiting
    ? askedExit?.what === 'half'
      ? halfOf(exiting.row.item, askedExit.lot)
      : Math.abs(Number(exiting.row.item.quantity) || 0)
    : 0
  const worst = freeRows.map(rowPrice).find((price) => price.kind !== 'ok') ?? {
    kind: 'ok' as const,
  }

  // -- the strikes -------------------------------------------------------------------------
  const pick = (side: Side, strike: number) => {
    // The strike at the money is followed; any other stays where it was put.
    const next = strike === chain.atm ? null : strike
    changed[side].mine(chain.rowOf(strike)?.[side]?.symbol ?? null)
    setPicks({ ...picks, [side]: next })
  }
  const follow = () => {
    for (const side of ['ce', 'pe'] as const) changed[side].mine(atmRow?.[side]?.symbol ?? null)
    setPicks(FOLLOW)
  }
  const oldest = [legs.ce?.price, legs.pe?.price].find((price) => price && priceWarning(price))
  const next = useCallback(
    (from: Block) => {
      if (from.next?.to === 'risk') navigate('/risk')
      else open({ act: 'sheet', row: from.next?.to === 'expiry' ? 'expiry' : 'settings' })
    },
    [navigate, open]
  )
  const sheet = overlay?.act === 'sheet' ? overlay.row : null

  return (
    <div
      data-quick-order={settings.reach}
      onPointerDownCapture={press.onPointerDownCapture}
      style={{ minHeight: `calc(100dvh - ${header}px - 5.75rem - env(safe-area-inset-bottom))` }}
      className="-mb-5 flex flex-col gap-2.5 md:mx-auto md:mb-0 md:max-w-xl"
    >
      <div className="flex items-center justify-between gap-2">
        <h1 className="sd-display text-[1.75rem] leading-none font-bold">Quick order</h1>
        <button
          type="button"
          aria-haspopup="dialog"
          onClick={() => open({ act: 'sheet', row: 'settings' })}
          className="inline-flex size-12 items-center justify-center rounded-[0.75rem] text-[color:var(--text-secondary)] outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Settings2 aria-hidden="true" className="size-5" />
          <span className="sr-only">Quick order settings</span>
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <fieldset className="flex flex-1 gap-1">
          <legend className="sr-only">Index</legend>
          {INDICES.map((each) => (
            <button
              key={each.underlying}
              type="button"
              aria-pressed={each === index}
              onClick={() => each !== index && goTo(each, null)}
              className={cn(
                'min-h-12 flex-1 rounded-[0.75rem] border px-2 text-[0.8125rem] outline-none focus-visible:ring-2 focus-visible:ring-ring',
                each === index
                  ? 'border-primary bg-[color:var(--primary-tint)] font-bold text-primary underline underline-offset-4'
                  : 'border-[color:var(--border-subtle)] bg-card font-semibold text-[color:var(--text-secondary)]'
              )}
            >
              {each.underlying}
            </button>
          ))}
        </fieldset>
        {expiry !== null && (
          <button
            type="button"
            aria-haspopup="dialog"
            aria-label={`Expiry ${expirySpeech(expiry, now)}. Change it`}
            onClick={() => open({ act: 'sheet', row: 'expiry' })}
            className="inline-flex min-h-12 items-center gap-1 rounded-[0.75rem] border border-input bg-card px-2 text-[0.8125rem] font-bold whitespace-nowrap outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
          >
            {expiryDay(expiry)}
            <ChevronDown aria-hidden="true" className="size-4" />
          </button>
        )}
      </div>
      {!ready ? (
        <NotReady access={access} />
      ) : (
        <>
          <div className="flex min-h-6 flex-wrap items-center gap-x-2 gap-y-0.5">
            {chain.live.spot.ltp !== null && (
              <span
                data-testid="quick-level"
                className="text-xl leading-none font-bold tabular-nums"
              >
                {formatPrice(chain.live.spot.ltp, 2)}
              </span>
            )}
            <SpotChange change={chain.live.spot.change} changePct={chain.live.spot.changePct} />
            <LiveLine line={chain.live.line} now={now} className="ml-auto" />
          </div>
          {drawn.ladder.length > 0 ? (
            <Ladder
              rows={drawn.ladder}
              picked={{ ce: drawn.legs.ce?.strike ?? null, pe: drawn.legs.pe?.strike ?? null }}
              press={press}
              onPick={pick}
            />
          ) : (
            <ChainState chain={chain} />
          )}
          <HeldList
            rows={shownRows}
            others={others}
            apiKey={access.apiKey}
            sandbox={sandbox}
            total={dayTotal(priced.rows)}
            totalStale={openRows.some((each) => each.stale)}
            state={
              books.positions.failed ? 'failed' : books.positions.at === null ? 'reading' : 'ready'
            }
            onExit={pressExit}
            onExitAll={() => open({ act: 'exitall', row: null })}
          />
          <BuyBar
            mode={mode}
            product={targets.ce?.product ?? targets.pe?.product ?? usual}
            asks={asks}
            targets={targets}
            picks={picks}
            lots={lots}
            lot={lot}
            cap={cap}
            kind={kind}
            step={settings.step}
            news={last && buyNews(last, now)}
            block={shut}
            warning={oldest ? priceWarning(oldest) : null}
            hold={hold}
            press={press}
            onLots={(to) => setWanted(clampLots(to, cap))}
            onKind={() => open({ act: 'sheet', row: 'settings' })}
            onBuy={pressBuy}
            onFollow={follow}
            onLook={() => void look()}
            onDismiss={() => dismissBuy(sandbox)}
            onNext={next}
          />
        </>
      )}
      <BuyConfirm
        open={overlay?.act === 'buy' && buyNow !== null}
        target={buyNow}
        warnings={
          buyNow
            ? askWarnings(buyWhy, {
                earlier,
                price: buyNow.price,
                contract: strikeName(buyNow.strike, buyNow.side),
              })
            : []
        }
        sandbox={sandbox}
        why={buyStopped}
        onConfirm={() => buyNow && buyStopped === null && send(buyNow)}
        onClose={close}
      />
      <ExitConfirm
        asked={
          exiting && askedExit && exitQuantity > 0
            ? {
                position: exiting.row.item,
                quantity: exitQuantity,
                half: askedExit.what === 'half',
              }
            : null
        }
        warnings={exiting ? exitWords(askedExit?.why ?? [], rowPrice(exiting), exiting.mark) : []}
        cover={books.cover}
        sandbox={sandbox}
        onConfirm={() =>
          exiting && askedExit && exitNow(exiting.row.item, askedExit.what, askedExit.lot)
        }
        onClose={close}
      />
      <ExitAllConfirm
        open={overlay?.act === 'exitall'}
        positions={freeRows.map(({ row }) => row.item)}
        others={others}
        warnings={askWarnings(
          askReasons({ asks: true, earlier: false, price: worst, changedAt: null, pressedAt: 0 }),
          { earlier: null, price: worst, contract: '' }
        )}
        stays={
          books.cover.state === 'ready' &&
          freeRows.some(({ row }) => exitStays(coverFor(books.cover, row.item), row.item) !== null)
        }
        sandbox={sandbox}
        onConfirm={() =>
          void exitPositions(
            freeRows.map(({ row }) => row.item),
            sandbox,
            reread
          )
        }
        onClose={close}
      />
      <ExpirySheet
        open={sheet === 'expiry'}
        listing={chain.read.listing}
        expiry={expiry}
        now={now}
        onPick={(day) => {
          close()
          goTo(index, day)
        }}
        onClose={close}
      />
      <SettingsSheet
        open={sheet === 'settings'}
        settings={settings}
        mode={mode}
        asks={asksFirst(settings, mode, now)}
        quantity={lots * (lot ?? 0)}
        marketOrders={expiry === null || marketOffered(expiry, now)}
        onChange={changeSettings}
        onAsks={(on) => setAsksFirst(mode, on)}
        onClose={close}
      />
    </div>
  )
}

function NotReady({ access }: { access: PriceAccess }) {
  return <AccessNotice access={access} />
}

/** No strikes to show, and why. */
function ChainState({ chain }: { chain: ReturnType<typeof useQuickChain> }) {
  const { read, live, dropped } = chain
  if (dropped) return null
  const state = read.listing === null ? read.state : live.status.state
  const words = read.listing === null ? read.words : live.status.words
  if (state === 'reading')
    return (
      <output data-quick-chain="reading" className={NOTE}>
        Reading the strikes.
      </output>
    )
  if (state === 'signin')
    return (
      <div data-quick-chain="signin" className="flex flex-col gap-2">
        <p className={NOTE}>{words ?? 'Upstox is not logged in today, so there are no prices.'}</p>
        <Link to="/broker" className={cn(OUTLINED, 'self-start')}>
          Reconnect
        </Link>
      </div>
    )
  return (
    <div data-quick-chain={state} className="flex flex-col">
      <p className={NOTE}>
        {state === 'ok'
          ? 'The index level has not come yet, so the strikes at the money are not known.'
          : (words ?? 'The strikes could not be read.')}
      </p>
      <button type="button" onClick={chain.again} className={LINK}>
        Try again
      </button>
    </div>
  )
}
