/**
 * What is held in options (D22): each position with its quantity, its average, its live price and
 * P&L, and its Exit and Exit half beside them, so a position takes little of a small screen. The
 * buttons are the app's own exits (`orders.ts`), held from the press as the Positions page holds
 * them; while one is held its row says why in the same words. Under them, the option buys still
 * waiting to be filled: an exit leaves them working, and each is a tap from its own Cancel on the
 * Orders page.
 */
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { cn } from '@/lib/utils'
import { figure, units } from '@/sudarshan/books/cards/format'
import { useContract } from '@/sudarshan/books/cards/OrderSheet'
import { orderLink } from '@/sudarshan/books/cards/PositionActions'
import { exitWords, heldWhy, positionId } from '@/sudarshan/books/cards/PositionCards'
import {
  ACTION,
  BUY_FILL,
  Money,
  OUTLINED,
  PositionSide,
  SELL_FILL,
  SentChip,
  SentNote,
  UNAVAILABLE,
  useWhyNot,
  WhyNot,
} from '@/sudarshan/books/cards/parts'
import type { PricedRow } from '@/sudarshan/books/cards/useFramePrices'
import type { BookOrder } from '@/sudarshan/books/orderFold'
import { contractOf } from '@/sudarshan/books/sandboxToast'
import { isHeld, type SentMark } from '@/sudarshan/books/sent'
import { formatPrice } from '@/sudarshan/dashboard/format'
import type { Order, Position } from '@/types/trading'
import { isHalf } from './halves'
import { isOpenRow } from './held'
import { halfOf } from './orders'
import type { PressLock } from './press'

export interface HeldRow {
  row: PricedRow<Position>
  mark: SentMark | undefined
  /** Its price should be moving and is not. */
  stale: boolean
}

export type ExitWhat = 'all' | 'half'
type OnExit = (position: Position, what: ExitWhat, lot: number | null, pressedAt: number) => void

const LINK =
  'inline-flex min-h-12 items-center self-start rounded-sm text-sm font-semibold text-[color:var(--brand)] underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring'
const SMALL = 'text-[0.8125rem] font-medium text-[color:var(--text-secondary)]'

const NO_HALF = 'One lot cannot be halved. Exit closes all of it.'
const NO_LOT = 'The lot size could not be read, so half is not known. Exit closes all of it.'
const LOT_READING = 'The lot size is being read. Try again in a moment.'

/** "Waiting to buy 65 NIFTY 25,900 CE · 17 Nov at 102.55: change or cancel it". */
function waitingWords(order: Order): string {
  const limit = figure(order.price)
  const at = limit !== null && limit > 0 ? ` at ${formatPrice(limit, 2)}` : ''
  const filled = figure((order as BookOrder).filled_quantity) ?? 0
  const left = Math.max(0, (Number(order.quantity) || 0) - filled)
  return `Waiting to buy ${units(left)} ${contractOf(order)}${at}: change or cancel it`
}

export function HeldList({
  rows,
  waiting,
  others,
  apiKey,
  sandbox,
  halves,
  total,
  totalStale,
  state,
  press,
  onExit,
  onExitAll,
}: {
  rows: readonly HeldRow[]
  /** Option buys not filled yet, or filled in part. */
  waiting: readonly Order[]
  /** Open positions that are not options: they are on the Positions page only. */
  others: number
  apiKey: string | null
  sandbox: boolean
  /**
   * Exit half is offered. It is this screen's own order, so in Live it comes only with the
   * setting that lets the screen send to Upstox; Exit is the app's own and is always there.
   */
  halves: boolean
  /** The day's P&L of the options, those closed today included. */
  total: number | null
  totalStale: boolean
  state: 'reading' | 'failed' | 'ready'
  press: PressLock
  onExit: OnExit
  onExitAll: () => void
}) {
  const open = rows.filter(({ row }) => isOpenRow(row.item))
  const free = open.filter(({ mark }) => !isHeld(mark))
  return (
    <section aria-label="Options held" className="flex flex-col gap-1.5">
      <div className="flex items-center justify-between gap-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-baseline justify-between gap-x-3">
          <h2 className="text-sm font-bold">
            {open.length === 0
              ? 'No options held'
              : `Options held${open.length > 1 ? `: ${open.length}` : ''}`}
          </h2>
          {total !== null && (
            <p className={cn(SMALL, 'flex items-baseline gap-x-1.5')}>
              <span>P&amp;L today</span>
              <Money value={total} stale={totalStale} className="font-bold tabular-nums" />
            </p>
          )}
        </div>
        {/* With one option held its own Exit is all there is to exit. */}
        {open.length > 1 && (
          <ExitAll
            why={free.length === 0 && open[0].mark ? heldWhy(open[0].mark) : null}
            onExitAll={onExitAll}
          />
        )}
      </div>
      {state !== 'ready' && rows.length === 0 && (
        <p className={SMALL}>
          {state === 'reading'
            ? 'Reading your positions.'
            : 'Your positions could not be read. They are read again in a moment.'}
        </p>
      )}
      {state === 'failed' && rows.length > 0 && (
        <p className="text-[0.8125rem] font-semibold text-[color:var(--warning-text)]">
          The last read of your positions failed: these are as last read.
        </p>
      )}
      {rows.length > 0 && (
        <ul className="flex flex-col gap-1.5">
          {rows.map((held) => (
            <Row
              key={positionId(held.row.item)}
              held={held}
              apiKey={apiKey}
              sandbox={sandbox}
              halves={halves}
              press={press}
              onExit={onExit}
            />
          ))}
        </ul>
      )}
      {waiting.length > 0 && (
        <ul aria-label="Buys waiting to be filled" className="flex flex-col">
          {waiting.map((order) => (
            <li key={order.orderid}>
              <Link to={orderLink(order.orderid)} data-waiting={order.symbol} className={LINK}>
                {waitingWords(order)}
              </Link>
            </li>
          ))}
        </ul>
      )}
      {others > 0 && (
        <Link to="/positions" className={LINK}>
          {others === 1 ? '1 other position is' : `${others} other positions are`} on the Positions
          page
        </Link>
      )}
    </section>
  )
}

function ExitAll({ why, onExitAll }: { why: string | null; onExitAll: () => void }) {
  const not = useWhyNot(why)
  return (
    <span className="flex max-w-[60%] flex-col items-end gap-1">
      <button
        type="button"
        data-exit="everything"
        {...not.button(onExitAll)}
        className={cn(why === null ? OUTLINED : UNAVAILABLE, 'shrink-0')}
      >
        Exit all
      </button>
      <WhyNot {...not} />
    </span>
  )
}

function Row({
  held: { row, mark, stale },
  apiKey,
  sandbox,
  halves,
  press,
  onExit,
}: {
  held: HeldRow
  apiKey: string | null
  sandbox: boolean
  halves: boolean
  press: PressLock
  onExit: OnExit
}) {
  const { item } = row
  const quantity = Number(item.quantity) || 0
  const average = figure(item.average_price)
  const name = contractOf(item)
  const facts = (
    <div className={cn(SMALL, 'flex min-w-0 flex-1 flex-col gap-0.5 leading-tight tabular-nums')}>
      <span className="flex flex-wrap items-baseline gap-x-1.5">
        <PositionSide quantity={quantity} />
        <span className="font-semibold">{item.product}</span>
      </span>
      {quantity !== 0 && (
        <span className="flex flex-wrap gap-x-1.5">
          <span className="whitespace-nowrap">
            avg {average === null ? '-' : formatPrice(average, 2)}
          </span>
          <span className={cn('whitespace-nowrap', stale && 'text-[color:var(--stale)]')}>
            now {row.ltp === null ? '-' : formatPrice(row.ltp, 2)}
          </span>
        </span>
      )}
    </div>
  )
  return (
    <li
      data-held={positionId(item)}
      className="flex flex-col gap-1 rounded-[0.875rem] border bg-card px-3 py-2 shadow-[var(--shadow-card)]"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-2">
        <span className="text-[0.9375rem] leading-tight font-bold">{name}</span>
        <Money value={row.pnl} stale={stale} className="text-[0.9375rem] font-bold tabular-nums" />
      </div>
      {quantity === 0 ? (
        facts
      ) : (
        <Actions
          position={item}
          name={name}
          mark={mark}
          apiKey={apiKey}
          sandbox={sandbox}
          halves={halves}
          press={press}
          onExit={onExit}
        >
          {facts}
        </Actions>
      )}
    </li>
  )
}

function Actions({
  position,
  name,
  mark,
  apiKey,
  sandbox,
  halves,
  press,
  onExit,
  children,
}: {
  position: Position
  name: string
  mark: SentMark | undefined
  apiKey: string | null
  sandbox: boolean
  halves: boolean
  press: PressLock
  onExit: OnExit
  children: ReactNode
}) {
  const id = positionId(position)
  const contract = useContract(apiKey, position.symbol, position.exchange)
  const lot = contract.data?.lotSize ?? null
  const words = exitWords(mark)
  const half = halfOf(position, lot)
  const holds = isHeld(mark) ? heldWhy(mark) : null
  const noHalf = contract.isPending ? LOT_READING : lot === null ? NO_LOT : NO_HALF
  const whole = useWhyNot(holds)
  const part = useWhyNot(holds ?? (half > 0 ? null : noHalf))
  const fill = Number(position.quantity) < 0 ? BUY_FILL : SELL_FILL
  /** An exit sends what its button stood for when the finger landed: half is a figure on it. */
  const now = { position, lot }
  const pressed = (what: ExitWhat) => {
    const { value, at } = press.take(`exit:${what}:${id}`, now)
    onExit(value.position, what, value.lot, at)
  }
  const button = 'w-[4.5rem] shrink-0 px-1'
  return (
    <>
      <div className="flex items-center gap-2">
        {children}
        {halves && (
          <button
            type="button"
            data-exit="half"
            onPointerDown={(event) => press.land(`exit:half:${id}`, now, event)}
            {...part.button(() => pressed('half'))}
            className={cn(
              part.why === null ? OUTLINED : UNAVAILABLE,
              button,
              'flex-col gap-0 leading-tight'
            )}
          >
            <span className="text-sm whitespace-nowrap">Exit half</span>{' '}
            {half > 0 && <span className="text-xs font-medium tabular-nums">{units(half)}</span>}
            <span className="sr-only"> of {name}</span>
          </button>
        )}
        <button
          type="button"
          data-exit="all"
          onPointerDown={(event) => press.land(`exit:all:${id}`, now, event)}
          {...whole.button(() => pressed('all'))}
          className={cn(whole.why === null ? cn(ACTION, fill) : UNAVAILABLE, button)}
        >
          Exit
          <span className="sr-only"> {name}</span>
        </button>
      </div>
      {words?.note && <SentNote text={words.note} />}
      {words?.chip && (
        <span>
          <SentChip
            label={isHalf(sandbox, id) && mark?.state === 'sent' ? 'Exit half sent' : words.chip}
          />
        </span>
      )}
      <WhyNot {...whole} />
      {halves && !whole.told && <WhyNot {...part} />}
    </>
  )
}
