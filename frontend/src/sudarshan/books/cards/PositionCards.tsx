import { useQuery } from '@tanstack/react-query'
import { CandlestickChart, LogOut, OctagonX, Plus, RefreshCw, TriangleAlert } from 'lucide-react'
import { memo, type ReactNode, useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { PlaceOrderDialog } from '@/components/trading/PlaceOrderDialog'
import { chartHref } from '@/lib/trading/chartLink'
import { cn } from '@/lib/utils'
import { AccessNotice } from '@/sudarshan/AccessNotice'
import { usePriceAccess, useReadWhenReady } from '@/sudarshan/access'
import { PositionAlertLink } from '@/sudarshan/alerts/PositionAlertLink' // SUDARSHAN M10.2
// SUDARSHAN M6.9 (v0.27.0): convert MIS to NRML or Delivery, where the setting offers it.
import { ConvertEntry } from '@/sudarshan/books/convert/ConvertEntry'
import { soldFromHoldings } from '@/sudarshan/books/cover'
import { useExitOrderReads } from '@/sudarshan/books/exitOrders'
import { type FeedRow, useBookFeed } from '@/sudarshan/books/feed'
import { isFinalStatus } from '@/sudarshan/books/orderFold'
import { cancelOrderSend } from '@/sudarshan/books/orderSends'
import type { TickDirection } from '@/sudarshan/books/prices'
import { EXIT_STILL_PLACING } from '@/sudarshan/books/sendOutcome'
import {
  exitMark,
  exitOrderStatuses,
  isHeld,
  marksOf,
  noteExitBook,
  type SendTarget,
  type SentMark,
  sendHeld,
  sentMarksNow,
  toldOf,
  useSentMarks,
  useSentTold,
} from '@/sudarshan/books/sent'
import { istTime } from '@/sudarshan/books/time'
import { ServerWatch } from '@/sudarshan/bracket/ServerWatch' // SUDARSHAN M5.20
import { WatchLine } from '@/sudarshan/bracket/WatchLine' // SUDARSHAN M5.20
import { chartPath } from '@/sudarshan/chart/prefs'
import { usePhoneLayout } from '@/sudarshan/chart/usePhoneLayout'
import { directionOf, formatRupees } from '@/sudarshan/dashboard/format'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import type { FeedLine, MarketOpen } from '@/sudarshan/dashboard/live'
import { TREND_TEXT, TrendArrow } from '@/sudarshan/dashboard/Trend'
// SUDARSHAN M20.7: the kill switch beside Exit all, where a trader in a hurry already is.
import { actsOn, killSwitchOn, useKillSwitch } from '@/sudarshan/risk/killSwitch'
import { TurnOnSheet } from '@/sudarshan/risk/TurnOnSheet'
import {
  PRODUCT_MEANING,
  type Product,
  productsFor,
  ticketProduct,
} from '@/sudarshan/ticket/productPref'
import { SettlementLine } from '@/sudarshan/ticket/SettlementLine'
import { contractOf } from '@/sudarshan/watchlist/api'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { spokenContract } from '@/sudarshan/watchlist/rows'
import type { Position } from '@/types/trading'
import { showToast } from '@/utils/toast'
// SUDARSHAN M5.20 (N10.3): a closing order left with no position behind it (its own file).
import { CoverCard } from './CoverCard'
import { describe, figure, sideOf, signedUnits, units } from './format'
// SUDARSHAN M5.20 (N9.3): Stop, Target and Exit part, and what covers a position (its own file).
import {
  type AskedCover,
  CoverLine,
  type CoverWords,
  coverFor,
  coverWords,
  PositionActions,
  type PositionCover,
  useAskedCover,
  usePositionCover,
} from './PositionActions'
import { PositionGroups } from './PositionGroups'
import {
  ACTION,
  BookHeading,
  BUY_FILL,
  CARD,
  Confirm,
  Details,
  EmptyCard,
  ExportIcon,
  exportBook,
  Last,
  LoadingCards,
  Money,
  OUTLINED,
  PositionSide,
  ProblemCard,
  ProductChip,
  price,
  SANDBOX_SENTENCE,
  SELL_FILL,
  SentChip,
  SentNote,
  SignedPercent,
  STALE,
  StaleBookNote,
  StaysLine,
  UNAVAILABLE,
  useSandbox,
  useWhyNot,
  WarningLine,
  WhyNot,
} from './parts'
import { ReadOnlyPositions, type ReadOnlyPositionsProps } from './ReadOnlyPositions'
// SUDARSHAN M6.9 (N14.4): what an exit and Exit all leave behind, in their questions.
import { type ExitAllWords, exitAllWords, exitStays } from './stays'
import { type BookOverlay, useBookOverlay } from './useBookOverlay'
import { bookRow, type PricedRow, useFramePrices } from './useFramePrices'
import { useHeld, useLatest } from './useLatest'

/**
 * The Positions page on a phone (M6.9): the day's P&L at the top, one card per
 * open position, the closed ones below, and a sheet per position with Exit,
 * Add, its chart and the broker's details. Everything that sends an order is
 * the page's own: Exit is upstream's close-position call and Exit all its
 * close-all, each after a confirmation; Add opens the app's order ticket.
 */

/** A position as the book sends it, with the details Upstox and the sandbox add. */
export type BookPosition = Position & {
  realised?: unknown
  unrealised?: unknown
  unrealized_pnl?: unknown
  day_buy_quantity?: unknown
  day_buy_value?: unknown
  day_sell_quantity?: unknown
  day_sell_value?: unknown
  overnight_quantity?: unknown
}

export interface PositionCardsProps {
  readOnly?: never
  /** The book as read, every position: the page's filters are not the phone's. */
  positions: Position[]
  /** When the book was asked for, so only newer ticks move it. */
  bookAt: number | null
  loading: boolean
  error: string | null
  refreshing: boolean
  apiKey: string | null
  marketOpen: MarketOpen
  /** The page's own read: `true` shows it refreshing. */
  onRefresh: (showRefresh?: boolean) => unknown
  /** The page's close-position call, the one its table's button makes. */
  onExit: (position: Position) => unknown
  /** The page's close-all call. */
  onExitAll: () => unknown
}

/** A position's place in the address: one per instrument and product. */
export function positionId(position: {
  exchange: string
  symbol: string
  product: string
}): string {
  return `${position.exchange}:${position.symbol}:${position.product}`
}

function quantityOf(position: Position): number {
  return Number(position.quantity) || 0
}

/** What an exit sent for this position holds: the position, and its size then. */
function exitTarget(position: Position): SendTarget {
  return {
    id: positionId(position),
    was: quantityOf(position),
    exchange: position.exchange,
    symbol: position.symbol,
    product: position.product,
  }
}

/**
 * An exit held by its own order, still working: what its card and its sheet's
 * Exit say. Where it wraps, it wraps at the dot ("check Orders" stays whole).
 */
export const EXIT_ORDER_OPEN = 'Exit order open\u00a0· check\u00a0Orders'

/** How an exit still held reads: on its card, in its note, and on its sheet's Exit. */
export function exitWords(
  mark: SentMark | undefined
): { chip: string | null; note: string | null; button: string } | null {
  if (!isHeld(mark)) return null
  if (mark.state === 'sending') return { chip: 'Sending exit', note: null, button: 'Sending exit' }
  // Its time is up, and only its own order, still working, holds it.
  if (mark.byOrder) {
    return { chip: EXIT_ORDER_OPEN, note: null, button: EXIT_ORDER_OPEN }
  }
  // The app said an exit for it is still being placed (its 409): wait for that one.
  if (mark.placingAt !== undefined) {
    return {
      chip: null,
      note: 'Still being placed: wait for it, then check Orders',
      button: 'Still being placed',
    }
  }
  if (mark.state === 'unconfirmed' && mark.noAnswer) {
    // The server may still be placing it: Orders may not show it yet.
    return {
      chip: null,
      note: 'No answer yet: it may still be going through',
      button: 'No answer yet',
    }
  }
  if (mark.state === 'unconfirmed') {
    return {
      chip: null,
      note: 'Not confirmed: check Orders before sending again',
      button: 'Not confirmed',
    }
  }
  const was = Math.abs(mark.was ?? 0)
  const left = Math.abs(mark.seen ?? was)
  const words =
    left > 0 && left < was ? `Exit sent · ${units(left)} of ${units(was)} left` : 'Exit sent'
  return { chip: words, note: null, button: words }
}

/**
 * What a confirmation says first when an earlier exit's time ran out with the
 * position still open: what became of that exit, as far as the book and its
 * own orders (pushed or read) say, and what this one would do.
 */
export function exitWarning(mark: SentMark | undefined): string | null {
  if (!mark?.expired) return null
  const at = istTime(mark.sentAt)
  const was = Math.abs(mark.was ?? 0)
  const left = Math.abs(mark.seen ?? was)
  const closed = left > 0 && left < was ? `${units(was - left)} of ${units(was)}` : null
  const statuses = exitOrderStatuses(mark)
  const ended = statuses.find((status) => status === 'rejected' || status === 'cancelled')
  const working = statuses.some((status) => !isFinalStatus(status))
  if (ended && !working) {
    return closed
      ? `The exit sent at ${at} closed ${closed}, and Orders shows the rest ${ended}. This sends an exit for the ${units(left)} left.`
      : `Orders shows the exit sent at ${at} ${ended}: it closed nothing. This sends a new exit.`
  }
  if (closed) {
    return `The exit sent at ${at} has closed ${closed} so far. If the rest is still open in Orders, this sends a second order for it.`
  }
  if (statuses.includes('complete') && !working) {
    return `Orders shows the exit sent at ${at} filled, but the book still shows this position. Check Positions first: a second exit would turn it the other way.`
  }
  let earlier = `The exit sent at ${at} has not shown in the book yet.`
  if (mark.placingAt !== undefined) {
    earlier = `An exit for this position was still being placed at ${istTime(mark.placingAt)} and has not shown in the book yet.`
  } else if (mark.noAnswer) {
    earlier = `The exit sent at ${at} got no answer and has not shown in the book yet.`
  } else if (mark.state === 'unconfirmed') {
    earlier = `The exit sent at ${at} was not confirmed and has not shown in the book yet.`
  }
  return `${earlier} If that order is still open in Orders, this sends a second one.`
}

/** Why a tap on Exit sends nothing: its position's exit is still held. */
export function heldWhy(mark: SentMark): string {
  const name = describe(mark.symbol, mark.exchange).title
  const at = istTime(mark.sentAt)
  if (mark.state === 'sending') {
    return `An exit for ${name} is still being sent. Wait for its answer before sending another.`
  }
  // The app said an exit for it is still being placed (its 409): its own words.
  if (mark.placingAt !== undefined && !mark.byOrder) return EXIT_STILL_PLACING
  const was = Math.abs(mark.was ?? 0)
  const left = Math.abs(mark.seen ?? was)
  let where = 'has not shown in the book yet'
  if (mark.byOrder) where = 'its order is still open'
  else if (left > 0 && left < was) where = `has closed ${units(was - left)} of ${units(was)} so far`
  else if (mark.noAnswer) {
    return `An exit for ${name} was sent at ${at} and no answer has come yet: it may still be going through. Wait for Positions or Orders to show it before sending another.`
  } else if (mark.state === 'unconfirmed') where = 'is not confirmed'
  return `An exit for ${name} was sent at ${at} and ${where}. Check Orders before sending another.`
}

/** P&L booked today: the broker's realised figure; all of it, for a closed position. */
export function realisedOf(position: BookPosition): number | null {
  const booked = figure(position.realised) ?? figure(position.today_realized_pnl)
  if (booked !== null) return booked
  return quantityOf(position) === 0 ? figure(position.pnl) : null
}

/**
 * P&L still open: the broker's unrealised figure moved by what the price has
 * done since the book was read (the move in the row's P&L), or, when the
 * broker gives none, the P&L less what was booked. Nothing for a closed one.
 */
export function unrealisedOf(row: PricedRow<BookPosition>): number | null {
  const position = row.item
  if (quantityOf(position) === 0) return 0
  const booked = figure(position.pnl)
  const moved = row.pnl !== null && booked !== null ? row.pnl - booked : 0
  const open = figure(position.unrealised) ?? figure(position.unrealized_pnl)
  if (open !== null) return open + moved
  const realised = realisedOf(position)
  return realised !== null && row.pnl !== null ? row.pnl - realised : null
}

/** Rs 1: the broker's own rounding, not a disagreement. */
const SPLIT_TOLERANCE = 1

/**
 * Whether a position's booked and open add up to its P&L, as the book read it.
 * Upstox documents realised and unrealised as the day's P&L and pnl as the
 * position's net, so on a position carried in from an earlier day they need
 * not: the split would then say something the total does not, and only the
 * total is shown. An open part worked out as the P&L less what was booked adds
 * up by itself.
 */
export function splitAddsUp(position: BookPosition): boolean {
  const pnl = figure(position.pnl)
  const booked = realisedOf(position)
  if (pnl === null || booked === null) return false
  const open = figure(position.unrealised) ?? figure(position.unrealized_pnl)
  if (open === null) return true
  return Math.abs(booked + open - pnl) <= SPLIT_TOLERANCE
}

/** The book's P&L split into booked and open, when every position says and adds up. */
export function splitOf(
  rows: PricedRow<BookPosition>[]
): { realised: number; unrealised: number } | null {
  let realised = 0
  let unrealised = 0
  for (const row of rows) {
    if (!splitAddsUp(row.item)) return null
    const booked = realisedOf(row.item)
    const open = unrealisedOf(row)
    if (booked === null || open === null) return null
    realised += booked
    unrealised += open
  }
  return { realised, unrealised }
}

/** The product Add opens the ticket with: the position's own, so the order adds to it. */
export function addProduct(position: Position): Product | undefined {
  const product = position.product as Product
  return productsFor(position.exchange).includes(product)
    ? product
    : ticketProduct(position.exchange)
}

/** The contract's lot and tick size, read once and shared with the watchlist's sheet. */
function useContract(apiKey: string | null, symbol: string, exchange: string) {
  return useQuery({
    queryKey: ['sudarshan', 'contract', exchange, symbol],
    queryFn: () => contractOf(apiKey ?? '', symbol, exchange),
    enabled: apiKey !== null,
    staleTime: 6 * 60 * 60_000,
    retry: false,
  })
}

export function feedRowOf(row: PricedRow<Position>): FeedRow {
  return {
    exchange: row.item.exchange,
    ltp: row.ltp ?? undefined,
    quantity: row.item.quantity,
    _at: row.at,
    _live: row.live,
  }
}

/** The day's positions as a CSV, from the app's own export route (B3). */
const exportPositions = () => exportBook('/positions/export', 'positions')

/** Why Exit all sends nothing with no position open. */
export const NOTHING_TO_EXIT = 'Nothing is open to exit.'

/**
 * E58: shares sold out of the holdings stand in Upstox's positions as a quantity below zero. They
 * read "−40 SHORT · No stop", counted as an open position, and Exit all's question promised to buy
 * them back, which the server never does: on the card in place of its stop, and in the sheet in
 * place of Exit, Stop and Target.
 */
export const SOLD_TODAY = 'Sold out of your holdings today'
export const SOLD_NOT_SHORT =
  'You sold these shares out of your holdings today. That is no open position: there is nothing to exit, and Exit all leaves it alone.'

function openCount(count: number): string {
  if (count === 0) return 'No open positions'
  return count === 1 ? '1 open position' : `${count} open positions`
}

function OwnerPositionCards(props: PositionCardsProps) {
  const onRefresh = useLatest(props.onRefresh)
  const onExit = useLatest(props.onExit)
  const onExitAll = useLatest(props.onExitAll)
  return <PositionBoard {...props} onRefresh={onRefresh} onExit={onExit} onExitAll={onExitAll} />
}

const PositionBoard = memo(function PositionBoard({
  positions,
  bookAt,
  loading,
  error,
  refreshing,
  apiKey,
  marketOpen,
  onRefresh,
  onExit,
  onExitAll,
}: PositionCardsProps) {
  // Only what is held is priced tick by tick, and so subscribed: a closed
  // position's figures are the book's own and never move.
  const book = positions as BookPosition[]
  const { rows: moving, feed } = useFramePrices({
    items: book.filter((position) => quantityOf(position) !== 0),
    bookAt,
    marketOpen,
  })
  // E58: shares sold out of the holdings keep the figures the book gives them, in the day's total
  // too, and are no open position: not counted, and nothing of Exit all's.
  const sold = moving.filter((row) => soldFromHoldings(row.item))
  const held = sold.length === 0 ? moving : moving.filter((row) => !soldFromHoldings(row.item))
  const closed = book
    .filter((position) => quantityOf(position) === 0)
    .map((position) => bookRow(position, bookAt))
  const rows = [...moving, ...closed]
  const { line, now, stale } = useBookFeed(rows.map(feedRowOf), feed, marketOpen)
  const { overlay, open, swap, close } = useBookOverlay()
  const openSheet = useCallback((id: string) => open({ act: 'sheet', row: id }), [open])
  // M5.20 (N9.3): the working orders behind each position, from the order book read beside this one.
  const cover = usePositionCover({ positions: book, bookAt, apiKey })
  const refresh = useCallback(() => void onRefresh(true), [onRefresh])
  // No key or no Upstox login: the notice says which, never "No open positions".
  const access = usePriceAccess()
  useReadWhenReady(access.state, error !== null, refresh)
  // Analyze mode: the book is the sandbox's, and so is every exit from it.
  const sandbox = useSandbox()

  // An exit sent holds the position's Exit (and Exit all) app-wide until the
  // book shows it closed (books/sent.ts): the broker's book can lag the order,
  // and a second exit sized from it would reverse the position. The page tells
  // the hold every book it reads (usePositionExits).
  const marks = useSentMarks()
  const exits = marksOf(marks, 'exit', sandbox)
  // Why the last Exit all sent nothing for a position, shown on its card for a while.
  const told = useSentTold()
  // SUDARSHAN M20.7: the kill switch, where the server has one.
  const risk = useKillSwitch()
  // Only where it acts on the book the page shows: a Live page with the guard at "sandbox" has
  // nothing to turn on (its Live orders are not checked); Risk is where the sandbox's is.
  const killSwitch =
    risk && actsOn(risk.stage, sandbox) ? (killSwitchOn(risk) ? 'on' : 'off') : null

  const total = rows.reduce((sum, row) => sum + (row.pnl ?? 0), 0)
  // Why Exit all cannot be sent now, if it cannot: nothing is open, or an exit
  // sent has not shown in the book yet (Exit all would size from that book too).
  const heldExit = exits.find(isHeld)
  const exitAllWhy = held.length === 0 ? NOTHING_TO_EXIT : heldExit ? heldWhy(heldExit) : null
  const figuresStale = (line.kind === 'delayed' || line.kind === 'connecting') && line.stale
  const target =
    overlay?.row != null ? (rows.find((row) => positionId(row.item) === overlay.row) ?? null) : null

  const card = (row: PricedRow<BookPosition>) => {
    const words = exitWords(exitMark(marks, sandbox, positionId(row.item)))
    const notSent = words ? null : toldOf(told, sandbox, positionId(row.item))
    const old = stale(feedRowOf(row))
    const covered = coverWords(coverFor(cover, row.item), row.item, old ? null : row.ltp)
    return (
      <PositionCard
        key={positionId(row.item)}
        id={positionId(row.item)}
        symbol={row.item.symbol}
        exchange={row.item.exchange}
        product={row.item.product}
        quantity={quantityOf(row.item)}
        average={figure(row.item.average_price)}
        ltp={row.ltp}
        tick={row.tick}
        pnl={row.pnl}
        pnlPercent={row.pnlPercent}
        stale={old}
        sentChip={words?.chip ?? null}
        sentNote={words?.note ?? null}
        notSent={notSent}
        coverText={covered?.text ?? null}
        coverState={covered?.state ?? null}
        onOpen={openSheet}
      />
    )
  }

  let content: ReactNode
  if (access.state !== 'ready') {
    content = <AccessNotice access={access} />
  } else if (positions.length === 0 && loading) {
    content = <LoadingCards />
  } else if (positions.length === 0 && error) {
    content = <ProblemCard message="Positions could not be read just now." onRetry={refresh} />
  } else if (positions.length === 0) {
    content = (
      // v0.25.0 phone review L6: true with the market shut, and for a position carried over.
      <EmptyCard title="No open positions" hint="Your open positions show here." />
    )
  } else {
    content = (
      <>
        <Summary
          total={total}
          split={splitOf(rows)}
          open={held.length}
          exitAllWhy={exitAllWhy}
          stale={figuresStale}
          onExitAll={() => open({ act: 'exitall', row: null })}
          killSwitch={killSwitch}
          onKillSwitch={() => open({ act: 'killswitch', row: null })}
        />
        <TurnOnSheet
          open={overlay?.act === 'killswitch'}
          onOpenChange={(next) => (next ? open({ act: 'killswitch', row: null }) : close())}
          stage={risk?.stage}
        />
        {error && <StaleBookNote text="Could not refresh just now. Showing the last figures." />}
        <CoverCard
          byInstrument={cover.byInstrument}
          orders={cover.orders.rows}
          loading={cover.state !== 'ready'}
          onCancel={(orderid) => cancelOrderSend(orderid, () => void cover.orders.refresh())}
          ordersLink
        />
        {held.length > 0 ? (
          <ul aria-label="Open positions" className="flex flex-col gap-2">
            {/* N11.5: positions of one underlying under a header with their subtotal and Payoff */}
            <PositionGroups rows={held}>{card}</PositionGroups>
          </ul>
        ) : (
          <EmptyCard
            title="No open positions"
            hint={
              sold.length > 0
                ? 'What you sold out of your holdings today is below.'
                : 'Everything taken today is closed.'
            }
          />
        )}
        {sold.length > 0 && (
          <section aria-labelledby="sd-sold-holdings" className="flex flex-col gap-2 pt-1">
            <h2
              id="sd-sold-holdings"
              className="px-1 text-sm font-bold text-[color:var(--text-secondary)]"
            >
              Sold from holdings ({sold.length})
            </h2>
            <ul aria-label="Sold from holdings" className="flex flex-col gap-2">
              {sold.map(card)}
            </ul>
          </section>
        )}
        {closed.length > 0 && (
          <section aria-labelledby="sd-closed-positions" className="flex flex-col gap-2 pt-1">
            <h2
              id="sd-closed-positions"
              className="px-1 text-sm font-bold text-[color:var(--text-secondary)]"
            >
              Closed ({closed.length})
            </h2>
            <ul aria-label="Closed positions" className="flex flex-col gap-2">
              {closed.map((row) => (
                <ClosedCard
                  key={positionId(row.item)}
                  id={positionId(row.item)}
                  symbol={row.item.symbol}
                  exchange={row.item.exchange}
                  product={row.item.product}
                  pnl={row.pnl}
                  onOpen={openSheet}
                />
              ))}
            </ul>
          </section>
        )}
      </>
    )
  }

  // v0.26.0: in Live, Exit all's question decides on the order book read as it opens (the wide
  // table's rule, `useAskedCover`), and the positions are read again with it, so what it closes,
  // what it leaves open and "This closes nothing" are never the last read's. In Analyze as before.
  const askingAll = overlay?.act === 'exitall'
  const asked = useAskedCover(cover, askingAll)
  const allCover = sandbox ? cover : asked.cover
  useEffect(() => {
    if (askingAll && !sandbox) void onRefresh()
  }, [askingAll, sandbox, onRefresh])

  // Exit all after an exit whose time ran out unseen says so, with the latest.
  const allEarlier = exitWarning(
    exits
      .filter((mark) => mark.expired && held.some((row) => positionId(row.item) === mark.id))
      .sort((a, b) => b.sentAt - a.sentAt)[0]
  )
  // Review L3: Exit all that would close nothing, worked out only while its question is open.
  const nothingToClose =
    askingAll &&
    exitAllQuestionWords(
      held.map((row) => row.item),
      allCover,
      sandbox
    ).closesNothing

  return (
    <div className="flex flex-col gap-3">
      {/* N14.5: the title, where the figures stand, Export and Refresh in one row. */}
      <BookHeading
        title="Positions"
        refreshing={refreshing}
        onRefresh={refresh}
        extra={<ExportIcon what="positions" run={exportPositions} />}
        status={
          access.state === 'ready' && positions.length > 0 ? (
            // Its words wrap in the title's column rather than run past it (review M2).
            <LiveLine
              line={line}
              now={now}
              className="whitespace-normal [&_span]:whitespace-normal"
            />
          ) : null
        }
        compact
      />
      {content}

      <PositionSheets
        overlay={overlay}
        swap={swap}
        close={close}
        target={target}
        loading={loading}
        stale={target !== null && stale(feedRowOf(target))}
        line={line}
        now={now}
        apiKey={apiKey}
        cover={cover}
        onConverted={refresh}
        onExit={onExit}
      />

      <Confirm
        open={askingAll}
        title="Exit all positions?"
        description={
          <ExitAllQuestion
            earlier={allEarlier}
            held={held.map((row) => row.item)}
            cover={allCover}
            orders={asked.orders}
            sandbox={sandbox}
          />
        }
        // Review L3: in Live, with every position kept open by an order working to close it, Exit
        // all would close nothing; it is not offered, and the other answer only closes the question.
        cancelLabel={nothingToClose ? 'Close' : undefined}
        confirmDisabled={nothingToClose}
        confirmLabel="Exit all"
        onConfirm={() => {
          const first = marksOf(sentMarksNow(), 'exit', sandbox).find(isHeld)
          if (first) return void showToast.warning(heldWhy(first), 'positions')
          void sendHeld(
            'exit',
            sandbox,
            held.map((row) => exitTarget(row.item)),
            () => onExitAll()
          )
        }}
        onClose={close}
      />
    </div>
  )
})

/**
 * One position's sheet and the steps taken from it: Exit's question, which makes the caller's own
 * close-position call, and Add's ticket. One set for every screen that lists positions (the cards
 * here and, from v0.26.0, the dashboard's rows, M3.3), over the caller's `useBookOverlay`, so Back
 * closes what is open before it leaves the page.
 *
 * Something open over a position the book no longer has (a mode switch, a stale link), or an exit
 * for one already closed, is closed once the book is known.
 */
export function PositionSheets({
  overlay,
  swap,
  close,
  target,
  loading,
  stale,
  line,
  now,
  apiKey,
  cover,
  onConverted,
  onExit,
}: {
  /** What the page has open; the whole book's own questions (Exit all, the kill switch) are its. */
  overlay: BookOverlay | null
  swap: (next: BookOverlay) => void
  close: () => void
  /** The position the overlay names, priced as the page shows it; null when the book has none. */
  target: PricedRow<BookPosition> | null
  /** The book is not known yet: nothing is closed for a position it does not show. */
  loading: boolean
  /** The target's price should be moving and is not. */
  stale: boolean
  line: FeedLine
  now: number
  apiKey: string | null
  /** M5.20: the working orders behind the position, for Stop, Target and Exit part. */
  cover: PositionCover
  /** SUDARSHAN M6.9 (v0.27.0): the page reads its positions again after a conversion. */
  onConverted: () => void
  /** The page's close-position call. */
  onExit: (position: Position) => unknown
}) {
  const sandbox = useSandbox()
  const marks = useSentMarks()
  const targetOpen =
    target !== null && quantityOf(target.item) !== 0 && !soldFromHoldings(target.item)
  const orphan =
    overlay !== null &&
    !loading &&
    (overlay.act === 'exitall' || overlay.act === 'killswitch'
      ? false
      : target === null || ((overlay.act === 'exit' || overlay.act === 'add') && !targetOpen))
  useEffect(() => {
    if (orphan) close()
  }, [orphan, close])

  const exiting = overlay?.act === 'exit' && targetOpen ? target : null
  const exitShown = useHeld(exiting)
  const exitName = exitShown ? describe(exitShown.item.symbol, exitShown.item.exchange).title : ''
  const exitEarlier = exitWarning(
    exitShown ? exitMark(marks, sandbox, positionId(exitShown.item)) : undefined
  )
  // N14.4: what the exit leaves behind, from the books as read (nothing while unread).
  const exitStaysText = exitShown
    ? exitStays(coverFor(cover, exitShown.item), exitShown.item)
    : null

  return (
    <>
      {overlay?.act === 'sheet' && target && (
        <PositionSheet
          row={target}
          stale={stale}
          line={line}
          now={now}
          apiKey={apiKey}
          held={exitWords(exitMark(marks, sandbox, positionId(target.item)))?.button ?? null}
          sandbox={sandbox}
          cover={cover}
          onConverted={onConverted} // SUDARSHAN M6.9 (v0.27.0)
          onClose={close}
          onExit={() => swap({ act: 'exit', row: positionId(target.item) })}
          onAdd={() => swap({ act: 'add', row: positionId(target.item) })}
        />
      )}

      <Confirm
        open={exiting !== null}
        title={`Exit ${exitName}?`}
        description={
          exitShown ? (
            <>
              {exitEarlier && <WarningLine text={exitEarlier} />}
              {exitSentence(exitShown.item, sandbox)}
              {exitStaysText && <StaysLine text={exitStaysText} />}
            </>
          ) : (
            ''
          )
        }
        cancelLabel="Keep it"
        confirmLabel="Exit"
        confirmClassName={exitShown && quantityOf(exitShown.item) < 0 ? BUY_FILL : SELL_FILL}
        onConfirm={() => {
          if (!exiting) return
          const { item } = exiting
          const mark = exitMark(sentMarksNow(), sandbox, positionId(item))
          // Held since this opened (the book showed the earlier exit working again):
          // nothing is sent, and the toast says why.
          if (isHeld(mark)) return void showToast.warning(heldWhy(mark), 'positions')
          void sendHeld('exit', sandbox, [exitTarget(item)], () => onExit(item))
        }}
        onClose={close}
      />

      {overlay?.act === 'add' && targetOpen && target && (
        <AddTicket position={target.item} apiKey={apiKey} onClose={close} />
      )}
    </>
  )
}

/**
 * The total card's actions in a row at its top right. They leave the label beside them 2rem at
 * least (with their own margin, room for "Total"), and stack where they would not: the kill
 * switch's button and Exit all left it 9 px at 320 px and at 360 px with Larger text, and the
 * label ran under the kill switch (v0.25.0). Where they left it more, nothing moved.
 */
const ACTIONS_ROW = 'flex max-w-[calc(100%-2rem)] flex-wrap items-center justify-end gap-2'

/**
 * The day's P&L in one big figure with Exit all beside it, what is booked and what is open (N14.5:
 * the count joins the total's own line, and where the figures stand is said under the page's
 * title, so the card takes two rows where it took four).
 */
function Summary({
  total,
  split,
  open,
  exitAllWhy,
  stale,
  onExitAll,
  killSwitch = null,
  onKillSwitch,
}: {
  total: number
  split: { realised: number; unrealised: number } | null
  open: number
  /**
   * Why Exit all cannot be sent just now (nothing open, or an exit sent that
   * the book has not caught up with), or null when it can.
   */
  exitAllWhy: string | null
  stale: boolean
  onExitAll: () => void
  /** SUDARSHAN M20.7: the kill switch's state, or null where the server has none. */
  killSwitch?: 'on' | 'off' | null
  onKillSwitch?: () => void
}) {
  const direction = directionOf(total)
  const exitAll = useWhyNot(exitAllWhy)
  // The actions, drawn twice: once as the float the label and the figure flow around (`ghost`:
  // hidden, out of reach of a tap, a key and a screen reader), and once for real, after what the
  // card says and laid exactly over the float. A screen reader reads "Total P&L", the count and
  // the figure first, as the card is read, then Kill switch and Exit all (v0.24.0 phone review:
  // it read the buttons first, the float coming first in the page). The look is the float's.
  const actions = (ghost: boolean) => (
    <>
      {killSwitch === 'on' &&
        (ghost ? (
          <span className={cn(OUTLINED, 'sd-risk-chip')}>
            <OctagonX aria-hidden="true" className="size-4" />
            Kill switch on
          </span>
        ) : (
          <Link to="/risk" className={cn(OUTLINED, 'sd-risk-chip')}>
            <OctagonX aria-hidden="true" className="size-4" />
            Kill switch on
          </Link>
        ))}
      {killSwitch === 'off' && (
        <button
          type="button"
          disabled={ghost || undefined}
          onClick={ghost ? undefined : onKillSwitch}
          aria-haspopup="dialog"
          className={cn(OUTLINED, 'border-destructive text-destructive')}
        >
          <OctagonX aria-hidden="true" className="size-4" />
          Kill switch
        </button>
      )}
      <button
        type="button"
        {...(ghost ? { disabled: true } : exitAll.button(onExitAll))}
        aria-haspopup={exitAllWhy === null ? 'dialog' : undefined}
        className={
          exitAllWhy === null ? cn(OUTLINED, 'border-destructive text-destructive') : UNAVAILABLE
        }
      >
        <LogOut aria-hidden="true" className="size-4" />
        Exit all
      </button>
    </>
  )
  return (
    <section
      aria-labelledby="sd-positions-total"
      className="flex flex-col gap-1 rounded-[1.125rem] border bg-card px-4 py-3 shadow-[var(--shadow-card)]"
    >
      {/*
        Exit all (and the kill switch) stand at the card's top right, floated: the label and the
        figure flow beside them where they fit, and where the figure does not (320 px, Larger
        text, a long figure) it goes under them at the card's whole width. Exit all never falls
        under the total (it did at 320 x 640 with Larger text), and nothing overlaps.
      */}
      <div className="relative">
        <span
          aria-hidden="true"
          inert
          data-actions-float=""
          className={cn('invisible float-right mb-1 ml-3', ACTIONS_ROW)}
        >
          {actions(true)}
        </span>
        <div className="flex flex-wrap items-baseline gap-x-1.5 text-[0.84375rem] font-semibold text-muted-foreground">
          <h2 id="sd-positions-total">Total P&amp;L</h2>
          <span className="text-[0.78125rem] font-medium text-[color:var(--text-tertiary)]">
            <span aria-hidden="true">· </span>
            {openCount(open)}
          </span>
        </div>
        {/* A plain block holding one unbreakable inline box: a line that cannot take it beside
            the float moves under the float (a flex box here would sit beside it and overflow). */}
        <p
          data-testid="positions-total"
          data-stale={stale || undefined}
          className={cn('mt-0.5 leading-none', stale ? STALE : TREND_TEXT[direction])}
        >
          <span data-figure="" className="inline-flex items-center gap-2 align-top">
            <TrendArrow direction={direction} className="size-[0.9375rem]" />
            <span className="sd-display text-[2rem] leading-[1.05] font-bold whitespace-nowrap">
              {formatRupees(total, { signed: true })}
            </span>
          </span>
          {stale && <span className="sr-only">Stale</span>}
        </p>
        <span data-actions="" className={cn('absolute top-0 right-0 ml-3', ACTIONS_ROW)}>
          {actions(false)}
        </span>
      </div>
      {split && (
        <p className="flex flex-wrap gap-x-3.5 gap-y-0.5 text-[0.8125rem] text-muted-foreground">
          <span>
            Realised <Money value={split.realised} className="font-bold" />
          </span>
          <span>
            Unrealised <Money value={split.unrealised} stale={stale} className="font-bold" />
          </span>
        </p>
      )}
      <WhyNot why={exitAll.why} id={exitAll.id} told={exitAll.told} />
    </section>
  )
}

/** One open position: redrawn only when its own figures change. */
const PositionCard = memo(function PositionCard({
  id,
  symbol,
  exchange,
  product,
  quantity,
  average,
  ltp,
  tick,
  pnl,
  pnlPercent,
  stale,
  sentChip,
  sentNote,
  notSent,
  coverText = null,
  coverState = null,
  onOpen,
}: {
  id: string
  symbol: string
  exchange: string
  product: string
  quantity: number
  average: number | null
  ltp: number | null
  tick: TickDirection | null
  pnl: number | null
  pnlPercent: number | null
  stale: boolean
  /** Its exit is held: "Exit sent", "Exit sent · 65 of 130 left". */
  sentChip: string | null
  /** Its exit got no answer: what to do before sending another. */
  sentNote: string | null
  /** Exit all sent nothing for it just now: why, in the app's words. */
  notSent: string | null
  /** M5.20: what protects it, "Stop ₹88.00 for 65" or "No stop"; null while the books cannot say. */
  coverText?: string | null
  coverState?: CoverWords['state'] | null
  onOpen: (id: string) => void
}) {
  const named = describe(symbol, exchange)
  const sold = soldFromHoldings({ exchange, product, quantity })
  return (
    <li data-stale={stale || undefined} data-position={id}>
      <button type="button" aria-haspopup="dialog" onClick={() => onOpen(id)} className={CARD}>
        <span className="flex items-center justify-between gap-2">
          <span className="flex min-w-0 flex-wrap items-center gap-2">
            <ProductChip product={product} />
            <PositionSide quantity={quantity} sold={sold} />
            {sentChip && <SentChip label={sentChip} />}
          </span>
          <Last value={ltp} tick={tick} stale={stale} exchange={exchange} className="text-sm" />
        </span>
        <span className="flex items-baseline justify-between gap-3">
          <span
            className="min-w-0 truncate text-[0.9375rem] leading-tight font-semibold"
            title={symbol}
          >
            {named.title}
          </span>
          <Money value={pnl} stale={stale} className="text-base leading-tight font-bold" />
        </span>
        <span className="flex items-baseline justify-between gap-3">
          {/* v0.16.0 phone review L5: with Larger text at 320 px it read "Avg 25,850...". The
              line wraps, the average price whole on its own line where it must. */}
          <span className="min-w-0 text-xs leading-tight font-medium text-[color:var(--text-tertiary)]">
            {named.detail} ·{' '}
            <span className="whitespace-nowrap">Avg {price(average, exchange)}</span>
          </span>
          <SignedPercent value={pnlPercent} stale={stale} className="text-xs font-semibold" />
        </span>
        {sentNote && <SentNote text={sentNote} />}
        {!sentNote && notSent && <SentNote text={notSent} state="not-sent" />}
        {sold ? (
          <span className="text-xs font-semibold text-[color:var(--text-secondary)]">
            {SOLD_TODAY}
          </span>
        ) : (
          coverText && coverState && <CoverLine text={coverText} state={coverState} />
        )}
        {/* SUDARSHAN B7 (M5.21): an open stock contract in its expiry week. */}
        {quantity !== 0 && <SettlementLine symbol={symbol} exchange={exchange} />}
        {/* SUDARSHAN M5.20: what the server keeps for it, or that it is not watching. */}
        {quantity !== 0 && !sold && (
          <WatchLine symbol={symbol} exchange={exchange} product={product} />
        )}
      </button>
    </li>
  )
})

/** A position closed today: muted, still showing what it booked. */
const ClosedCard = memo(function ClosedCard({
  id,
  symbol,
  exchange,
  product,
  pnl,
  onOpen,
}: {
  id: string
  symbol: string
  exchange: string
  product: string
  pnl: number | null
  onOpen: (id: string) => void
}) {
  const named = describe(symbol, exchange)
  return (
    <li data-position={id} data-closed="true">
      <button
        type="button"
        aria-haspopup="dialog"
        onClick={() => onOpen(id)}
        className={cn(CARD, 'bg-[color:var(--surface-2)] shadow-none')}
      >
        <span className="flex items-baseline justify-between gap-3">
          <span
            className="min-w-0 truncate text-[0.9375rem] leading-tight font-semibold text-[color:var(--text-secondary)]"
            title={symbol}
          >
            {named.title}
          </span>
          <Money value={pnl} className="text-[0.9375rem] leading-tight font-bold" />
        </span>
        <span className="flex items-baseline justify-between gap-3 text-xs font-medium text-[color:var(--text-tertiary)]">
          <span className="min-w-0 truncate">
            {named.detail} · {product} · Closed
          </span>
          <span>Booked</span>
        </span>
      </button>
    </li>
  )
})

/** One position's sheet: its P&L, Exit and Add, its chart, and what the broker says about it. */
function PositionSheet({
  row,
  stale,
  line,
  now,
  apiKey,
  held,
  sandbox,
  cover,
  onConverted,
  onClose,
  onExit,
  onAdd,
}: {
  row: PricedRow<BookPosition>
  stale: boolean
  line: FeedLine
  now: number
  apiKey: string | null
  /** Its exit is held, and Exit waits, saying why: "Exit sent", "Not confirmed". */
  held: string | null
  /** Analyze mode: Exit and Add go to the sandbox, and say so. */
  sandbox: boolean
  /** M5.20: the working orders behind the position, for Stop, Target and Exit part. */
  cover: PositionCover
  /** SUDARSHAN M6.9 (v0.27.0): the page reads its positions again after a conversion. */
  onConverted: () => void
  onClose: () => void
  onExit: () => void
  onAdd: () => void
}) {
  const position = row.item
  const { symbol, exchange, product } = position
  const named = describe(symbol, exchange)
  const quantity = quantityOf(position)
  const side = sideOf(quantity)
  const sold = soldFromHoldings(position)
  const phone = usePhoneLayout()
  const contract = useContract(side && !sold ? apiKey : null, symbol, exchange)
  // Booked and open apart only when they add up to the P&L at the top (see splitAddsUp).
  const split = splitAddsUp(position)
  const realised = split ? realisedOf(position) : null
  const unrealised = split ? unrealisedOf(row) : null
  const dayBuy = [figure(position.day_buy_quantity), figure(position.day_buy_value)] as const
  const daySell = [figure(position.day_sell_quantity), figure(position.day_sell_value)] as const
  const overnight = figure(position.overnight_quantity)
  const traded = (pair: readonly [number | null, number | null]) =>
    `${pair[0] === null ? '-' : units(pair[0])} · ${pair[1] === null ? '-' : formatRupees(pair[1])}`

  return (
    <BottomSheet
      open
      onOpenChange={(next) => {
        if (!next) onClose()
      }}
      title={named.title}
      description={named.detail}
      // Two lines where one would cut the contract's name (v0.23.0 phone review L6: "NIFTY 259…").
      wrap
      aside={
        <div className="flex flex-col items-end gap-0.5 pt-2">
          <Money
            value={row.pnl}
            stale={side !== null && stale}
            className="sd-display text-[1.5rem] leading-none font-bold"
            arrowClassName="size-3"
          />
          {side && (
            <SignedPercent value={row.pnlPercent} stale={stale} className="text-sm font-semibold" />
          )}
        </div>
      }
    >
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="flex items-center gap-2">
            <ProductChip product={product} />
            <PositionSide quantity={quantity} sold={sold} />
          </span>
          {side && <LiveLine line={line} now={now} />}
        </div>

        {sold ? (
          <p className="text-sm font-medium text-[color:var(--text-secondary)]">{SOLD_NOT_SHORT}</p>
        ) : side ? (
          <div className="flex flex-col gap-2">
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                aria-haspopup="dialog"
                disabled={held !== null}
                onClick={onExit}
                className={cn(
                  ACTION,
                  'flex-col gap-0 py-1.5',
                  side === 'LONG' ? SELL_FILL : BUY_FILL
                )}
              >
                <span className="flex items-center gap-1.5 font-bold">
                  <LogOut aria-hidden="true" className="size-4" />
                  Exit
                </span>
                <span className="text-[0.71875rem] font-semibold">
                  {held ??
                    `${side === 'LONG' ? 'Sell' : 'Buy'} ${units(Math.abs(quantity))} ${sandbox ? 'in the sandbox' : 'at market'}`}
                </span>
              </button>
              <button
                type="button"
                aria-haspopup="dialog"
                disabled={!contract.data}
                onClick={onAdd}
                className={cn(
                  ACTION,
                  'flex-col gap-0 py-1.5',
                  side === 'LONG' ? BUY_FILL : SELL_FILL
                )}
              >
                <span className="flex items-center gap-1.5 font-bold">
                  <Plus aria-hidden="true" className="size-4" />
                  Add
                </span>
                <span className="text-[0.71875rem] font-semibold">
                  {side === 'LONG' ? 'Buy more' : 'Sell more'}
                  {sandbox ? ' in the sandbox' : ''}
                </span>
              </button>
            </div>
            <PositionActions
              position={position}
              ltp={row.ltp}
              live={!stale}
              apiKey={apiKey}
              sandbox={sandbox}
              cover={cover}
              exitHeld={held !== null}
              modifyHere
            />
            {/* SUDARSHAN M6.9 (v0.27.0): draws nothing unless the server's setting offers it. */}
            <ConvertEntry
              position={position}
              apiKey={apiKey}
              sandbox={sandbox}
              cover={cover}
              exitHeld={held !== null}
              onConverted={onConverted}
            />
            {/* SUDARSHAN M5.20: the stop, target and trail the server keeps; nothing while off. */}
            <ServerWatch {...{ position, ltp: row.ltp, apiKey, sandbox, cover }} />
            {/* SUDARSHAN M10.2 (v0.28.0): the way to an alert on this position's profit or loss. */}
            <PositionAlertLink position={position} />
            {contract.isPending && apiKey !== null && (
              <p className="text-xs font-medium text-muted-foreground">Reading the lot size.</p>
            )}
            {contract.isError && (
              <p className="flex flex-wrap items-center gap-x-2 text-xs font-medium text-[color:var(--warning-text)]">
                The lot size could not be read, so the order ticket stays shut.
                <button
                  type="button"
                  onClick={() => void contract.refetch()}
                  className="min-h-12 font-semibold text-[color:var(--brand)] underline underline-offset-2"
                >
                  Try again
                </button>
              </p>
            )}
          </div>
        ) : (
          <p className="text-sm font-medium text-muted-foreground">
            Closed. The P&amp;L above is what it booked.
          </p>
        )}

        {/* v0.26.0: over the dashboard on a wide screen the chart is the terminal's, as its rows' was. */}
        <Link
          to={phone ? chartPath(symbol, exchange) : chartHref(symbol, exchange)}
          aria-label={`Open the chart for ${symbol} on ${exchange}`}
          className={cn(OUTLINED, 'w-full')}
        >
          <CandlestickChart aria-hidden="true" className="size-5" />
          Chart
        </Link>

        <Details
          rows={[
            side !== null && {
              label: 'Average price',
              value: price(figure(position.average_price), exchange),
            },
            side !== null && {
              label: 'Last price',
              value: (
                <Last
                  value={row.ltp}
                  tick={row.tick}
                  stale={stale}
                  exchange={exchange}
                  label={null}
                />
              ),
            },
            realised !== null && { label: 'Realised', value: <Money value={realised} /> },
            side !== null &&
              unrealised !== null && {
                label: 'Unrealised',
                value: <Money value={unrealised} stale={stale} />,
              },
            (dayBuy[0] !== null || dayBuy[1] !== null) && {
              label: 'Bought today',
              value: traded(dayBuy),
            },
            (daySell[0] !== null || daySell[1] !== null) && {
              label: 'Sold today',
              value: traded(daySell),
            },
            overnight !== null && { label: 'Overnight quantity', value: signedUnits(overnight) },
            {
              label: 'Product',
              value: PRODUCT_MEANING[product as Product]
                ? `${product} · ${PRODUCT_MEANING[product as Product]}`
                : product,
            },
          ]}
        />
      </div>
    </BottomSheet>
  )
}

/**
 * Add: the app's order ticket on the position's side and product, one lot to
 * start with. It opens only once the lot size is known: a derivative ticket
 * counts in lots, and a guessed lot of one would misstate every quantity.
 */
function AddTicket({
  position,
  apiKey,
  onClose,
}: {
  position: Position
  apiKey: string | null
  onClose: () => void
}) {
  const contract = useContract(apiKey, position.symbol, position.exchange)
  if (!contract.data) return null
  return (
    <PlaceOrderDialog
      open
      onOpenChange={(next) => {
        if (!next) onClose()
      }}
      symbol={position.symbol}
      exchange={position.exchange}
      action={quantityOf(position) < 0 ? 'SELL' : 'BUY'}
      lotSize={contract.data.lotSize}
      tickSize={contract.data.tickSize}
      product={addProduct(position)}
      strategy="Positions"
    />
  )
}

/**
 * Exit all's question, on the phone and on the wide page alike (N14.4): an earlier exit whose time
 * ran out, what it closes by position, what it leaves open in Live, and what it does not cancel.
 * Its words are worked out only while it is shown: a frame of ticks never names every card.
 */
function ExitAllQuestion({
  earlier,
  held,
  cover,
  orders = null,
  sandbox,
}: {
  earlier: string | null
  /** The open positions, as the page shows them. */
  held: Position[]
  /** The order book beside them; left out, or unread, nothing is said of orders. */
  cover?: PositionCover
  /** v0.26.0: how the read of the orders asked as the question opened stands, while it has none. */
  orders?: AskedCover['orders']
  sandbox: boolean
}) {
  const words = exitAllQuestionWords(held, cover, sandbox)
  return (
    <>
      {earlier && <WarningLine text={earlier} />}
      {/* Closing nothing, it has nothing to undo either (v0.24.0 phone review L3). */}
      {words.closesNothing
        ? words.sends
        : `${words.sends} ${sandbox ? SANDBOX_SENTENCE : 'This cannot be undone.'}`}
      {words.leftOpen && <StaysLine text={words.leftOpen} />}
      {words.stays && <StaysLine text={words.stays} />}
      {orders && !words.closesNothing && <OrdersAsked state={orders} />}
    </>
  )
}

/** v0.26.0: what Exit all's question says of the orders until it has read them, or when it cannot. */
export const ORDERS_ASKED = {
  reading:
    'Reading your orders now. A position with an order working to close it stays open: this will name it.',
  failed:
    'Your orders could not be read just now, so this cannot say what stays open. Exit all reads them again before it sends anything, and names each position it leaves open.',
} as const

/** That line: said aloud when it changes, with a sign beside it, never colour alone. */
function OrdersAsked({ state }: { state: 'reading' | 'failed' }) {
  const Icon = state === 'reading' ? RefreshCw : TriangleAlert
  return (
    <output
      data-orders={state}
      className={cn(
        'mt-2 flex items-start gap-1.5 font-semibold',
        state === 'reading'
          ? 'text-[color:var(--text-primary)]'
          : 'text-[color:var(--warning-text)]'
      )}
    >
      <Icon
        aria-hidden="true"
        className={cn('mt-0.5 size-4 shrink-0', state === 'reading' && 'animate-spin')}
      />
      {ORDERS_ASKED[state]}
    </output>
  )
}

/** Exit all's words for the books as read; worked out only while its question is open. */
function exitAllQuestionWords(
  held: Position[],
  cover: PositionCover | undefined,
  sandbox: boolean
): ExitAllWords {
  const read = cover?.state === 'ready'
  return exitAllWords({
    held,
    orders: read && cover ? cover.orders.rows : null,
    byInstrument: read && cover ? cover.byInstrument : null,
    sandbox,
  })
}

/** What an exit sends, as its confirmation says it. */
function exitSentence(position: Position, sandbox: boolean): string {
  const quantity = quantityOf(position)
  return `${sideOf(quantity) === 'SHORT' ? 'Buys' : 'Sells'} ${units(Math.abs(quantity))} (${position.product}) at market price${sandbox ? ' in the sandbox' : ''} to close this position. ${sandbox ? SANDBOX_SENTENCE : 'This cannot be undone.'}`
}

/**
 * A page's books told to the exit hold (M6.9): every positions book it reads, so an exit's hold
 * ends when the position is seen closed, and the order book for an exit waiting on its own order
 * (exitOrders.ts). The Positions page's side, the chart's, and the dashboard's (v0.26.0).
 */
export function useExitBook({
  positions,
  bookAt,
  loading,
  apiKey,
}: {
  positions: Position[]
  /** When the shown book was asked for. */
  bookAt: number | null
  loading: boolean
  apiKey: string | null
}): void {
  const sandbox = useSandbox()
  // Each book read tells the exits sent in the book it was read from (a mode
  // switch alone changes nothing until the other book has been read).
  const bookMode = useRef({ at: bookAt, sandbox })
  useEffect(() => {
    if (bookMode.current.at !== bookAt) bookMode.current = { at: bookAt, sandbox }
    if (loading || bookAt === null) return
    noteExitBook(
      bookMode.current.sandbox,
      positions.map((position) => ({ id: positionId(position), quantity: quantityOf(position) })),
      bookAt
    )
  }, [positions, bookAt, loading, sandbox])
  useExitOrderReads(sandbox, apiKey)
}

/**
 * The Positions page's side of the exit hold (M6.9), on a phone and on a wide
 * screen alike: every book the page reads is told to the hold (`useExitBook`), and the
 * wide table's Close and Close All are held as the phone's Exit is (a phone
 * turned on its side shows the table). A tap on a held one sends nothing and
 * says why; Close offered again after an earlier exit's time ran out asks
 * first, with the same warning the phone's confirmation shows, and so does
 * Close All (`allWarning`, for the page's own confirmation). The page renders
 * `dialog`.
 */
export function usePositionExits({
  onClose,
  onCloseAll,
  positions,
  bookAt,
  loading,
  apiKey,
  cover,
}: {
  onClose: (position: Position) => unknown
  onCloseAll: () => unknown
  positions: Position[]
  /** When the shown book was asked for. */
  bookAt: number | null
  loading: boolean
  apiKey: string | null
  /** N14.4: the order book beside the positions; given, Close and Close All say what stays. */
  cover?: PositionCover
}): {
  close: (position: Position) => void
  closeAll: () => void
  allWarning: string | null
  /** N14.4: Close All's question in full, as the phone's Exit all says it. */
  allQuestion: ReactNode
  /**
   * v0.25.0 (v0.24.0 phone review L3, on the wide table): in Live, every open position has an
   * order working to close it, so Close All would close nothing: it is not offered. Asked only
   * while the question is open, never on a frame of ticks.
   */
  allClosesNothing: () => boolean
  /**
   * v0.25.0 (held review F5): tell it when Close All's question opens and closes. In Live the
   * question decides on the order book read as it opens, never on an earlier read: until that one
   * answers, or when it fails, it says so (v0.26.0) and Close All is offered.
   */
  allAsked: (open: boolean) => void
  dialog: ReactNode
} {
  const sandbox = useSandbox()
  const marks = useSentMarks()
  // The position Close asks about first, by its place: the book can change under the dialog.
  const [asking, setAsking] = useState<string | null>(null)

  useExitBook({ positions, bookAt, loading, apiKey })

  const refuse = (mark: SentMark) => showToast.warning(heldWhy(mark), 'positions')
  const send = (position: Position) =>
    void sendHeld('exit', sandbox, [exitTarget(position)], () => onClose(position))
  // E58: shares sold out of the holdings are not open, and Close All leaves them alone.
  const open = positions.filter(
    (position) => quantityOf(position) !== 0 && !soldFromHoldings(position)
  )
  const allWarning = exitWarning(
    marksOf(marks, 'exit', sandbox)
      .filter((mark) => mark.expired && open.some((position) => positionId(position) === mark.id))
      .sort((a, b) => b.sentAt - a.sentAt)[0]
  )
  // Closed, or gone from the book, while it asked: nothing left to close.
  const askedPosition = open.find((position) => positionId(position) === asking) ?? null
  useEffect(() => {
    if (asking !== null && askedPosition === null && !loading) setAsking(null)
  }, [asking, askedPosition, loading])
  const asked = asking ? exitMark(marks, sandbox, asking) : undefined
  const read = cover?.state === 'ready'
  // Held review F5: Close All's question, in Live, on the order book read as it opened (a stop
  // cancelled outside the app since the table's read no longer keeps it off). Analyze as before.
  const [askingAll, setAskingAll] = useState(false)
  const allRead = useAskedCover(cover, askingAll)
  const allCover = sandbox ? cover : allRead.cover

  return {
    close: (position) => {
      const mark = exitMark(sentMarksNow(), sandbox, positionId(position))
      if (mark && !mark.expired) return refuse(mark)
      // SUDARSHAN: the table's Close always asks first (it used to send at once), saying what
      // it will send; an earlier exit whose time ran out unseen adds what is known of it.
      setAsking(positionId(position))
    },
    // Held while any exit is, as the phone's Exit all is: it sizes from the same book.
    allClosesNothing: () => exitAllQuestionWords(open, allCover, sandbox).closesNothing,
    allAsked: setAskingAll,
    closeAll: () => {
      // Nothing it can close: nothing is sent, however the tap got here.
      if (exitAllQuestionWords(open, allCover, sandbox).closesNothing) return
      const first = marksOf(sentMarksNow(), 'exit', sandbox).find(isHeld)
      if (first) return refuse(first)
      void sendHeld('exit', sandbox, open.map(exitTarget), () => onCloseAll())
    },
    allWarning,
    allQuestion: (
      <ExitAllQuestion
        earlier={allWarning}
        held={open}
        cover={allCover}
        orders={allRead.orders}
        sandbox={sandbox}
      />
    ),
    dialog: (
      <TableExitConfirm
        position={askedPosition}
        warning={exitWarning(asked)}
        cover={read ? cover : undefined}
        sandbox={sandbox}
        onConfirm={(position) => {
          const mark = exitMark(sentMarksNow(), sandbox, positionId(position))
          if (isHeld(mark)) return refuse(mark)
          send(position)
        }}
        onClose={() => setAsking(null)}
      />
    ),
  }
}

/** The wide table's Close, always asked first (and says what an earlier exit left unseen). */
function TableExitConfirm({
  position,
  warning,
  cover,
  sandbox,
  onConfirm,
  onClose,
}: {
  position: Position | null
  warning: string | null
  /** N14.4: the books as read, for the working stop or target the exit leaves (the phone's words). */
  cover?: PositionCover
  sandbox: boolean
  onConfirm: (position: Position) => void
  onClose: () => void
}) {
  const shown = useHeld(position)
  const stays = shown && cover ? exitStays(coverFor(cover, shown), shown) : null
  // Gone with the table (the phone turned upright): never reopened by a turn back.
  const close = useLatest(onClose)
  useEffect(() => () => close(), [close])
  return (
    <Confirm
      open={position !== null}
      title={
        shown
          ? `Exit ${spokenContract(shown.symbol, shown.exchange)}: ${sideOf(quantityOf(shown)) === 'SHORT' ? 'buy' : 'sell'} ${units(Math.abs(quantityOf(shown)))} at market?`
          : ''
      }
      description={
        shown ? (
          <>
            {warning && <WarningLine text={warning} />}
            {exitSentence(shown, sandbox)}
            {stays && <StaysLine text={stays} />}
          </>
        ) : (
          ''
        )
      }
      cancelLabel="Keep it"
      confirmLabel="Exit"
      confirmClassName={shown && quantityOf(shown) < 0 ? BUY_FILL : SELL_FILL}
      onConfirm={() => {
        if (position) onConfirm(position)
      }}
      onClose={onClose}
    />
  )
}

// SUDARSHAN P6 D4 (M3.1): `readOnly` is the viewer's path. It dispatches to a board of its own that
// holds no Exit, no Add and no order ticket, and reads nothing from the owner's endpoints. The
// owner's board below it is unchanged.
export function PositionCards(props: PositionCardsProps | ReadOnlyPositionsProps) {
  if (props.readOnly) return <ReadOnlyPositions {...props} />
  return <OwnerPositionCards {...props} />
}
