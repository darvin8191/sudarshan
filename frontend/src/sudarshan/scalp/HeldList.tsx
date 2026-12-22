/**
 * What is held in options (D22): each position with its quantity, its average, its live price and
 * P&L, and its Exit and Exit half. The buttons are the app's own exits (`orders.ts`), held from
 * the press as the Positions page holds them; while one is held its row says why in the same
 * words. A position that has closed keeps its place for the visit, without buttons.
 */
import { Link } from 'react-router'
import { cn } from '@/lib/utils'
import { figure, units } from '@/sudarshan/books/cards/format'
import { useContract } from '@/sudarshan/books/cards/OrderSheet'
import { exitWords, heldWhy, positionId } from '@/sudarshan/books/cards/PositionCards'
import {
  ACTION,
  BUY_FILL,
  Money,
  OUTLINED,
  PositionSide,
  ProductChip,
  SELL_FILL,
  SentChip,
  SentNote,
  UNAVAILABLE,
  useWhyNot,
  WhyNot,
} from '@/sudarshan/books/cards/parts'
import type { PricedRow } from '@/sudarshan/books/cards/useFramePrices'
import { contractOf } from '@/sudarshan/books/sandboxToast'
import { isHeld, type SentMark } from '@/sudarshan/books/sent'
import { formatPrice } from '@/sudarshan/dashboard/format'
import type { Position } from '@/types/trading'
import { isHalf } from './halves'
import { isOpenRow } from './held'
import { halfOf } from './orders'

export interface HeldRow {
  row: PricedRow<Position>
  mark: SentMark | undefined
  /** Its price should be moving and is not. */
  stale: boolean
}

export type ExitWhat = 'all' | 'half'

const NO_HALF = 'One lot cannot be halved. Exit closes all of it.'
const NO_LOT = 'The lot size could not be read, so half is not known. Exit closes all of it.'
const LOT_READING = 'The lot size is being read. Try again in a moment.'

export function HeldList({
  rows,
  others,
  apiKey,
  sandbox,
  total,
  totalStale,
  state,
  onExit,
  onExitAll,
}: {
  rows: readonly HeldRow[]
  /** Open positions that are not options: they are on the Positions page only. */
  others: number
  apiKey: string | null
  sandbox: boolean
  /** The day's P&L of the options, those closed today included. */
  total: number | null
  totalStale: boolean
  state: 'reading' | 'failed' | 'ready'
  onExit: (position: Position, what: ExitWhat, lot: number | null) => void
  onExitAll: () => void
}) {
  const open = rows.filter(({ row }) => isOpenRow(row.item))
  const free = open.filter(({ mark }) => !isHeld(mark))
  return (
    <section aria-label="Options held" className="flex flex-col gap-2">
      <div className="flex min-h-12 items-center justify-between gap-2">
        <div className="flex min-w-0 flex-col">
          <h2 className="text-[0.9375rem] leading-tight font-bold">
            {open.length === 0 ? 'No options held' : 'Options held'}
          </h2>
          {total !== null && (
            <p className="flex flex-wrap items-baseline gap-x-1.5 text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
              <span>P&amp;L today</span>
              <Money value={total} stale={totalStale} className="font-bold tabular-nums" />
            </p>
          )}
        </div>
        {open.length > 0 && (
          <ExitAll
            count={free.length}
            why={free.length === 0 && open[0].mark ? heldWhy(open[0].mark) : null}
            onExitAll={onExitAll}
          />
        )}
      </div>
      {state !== 'ready' && rows.length === 0 && (
        <p className="text-sm font-medium text-[color:var(--text-secondary)]">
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
        <ul className="flex flex-col gap-2">
          {rows.map((held) => (
            <Row
              key={positionId(held.row.item)}
              held={held}
              apiKey={apiKey}
              sandbox={sandbox}
              onExit={onExit}
            />
          ))}
        </ul>
      )}
      {others > 0 && (
        <Link
          to="/positions"
          className="inline-flex min-h-12 items-center self-start rounded-sm text-sm font-semibold text-[color:var(--brand)] underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {others === 1 ? '1 other position is' : `${others} other positions are`} on the Positions
          page
        </Link>
      )}
    </section>
  )
}

function ExitAll({
  count,
  why,
  onExitAll,
}: {
  count: number
  why: string | null
  onExitAll: () => void
}) {
  const not = useWhyNot(why)
  return (
    <span className="flex max-w-[60%] flex-col items-end gap-1">
      <button
        type="button"
        data-exit="everything"
        {...not.button(onExitAll)}
        className={cn(why === null ? OUTLINED : UNAVAILABLE, 'shrink-0')}
      >
        Exit all{count > 1 ? ` ${count}` : ''}
      </button>
      <WhyNot {...not} />
    </span>
  )
}

function Row({
  held: { row, mark, stale },
  apiKey,
  sandbox,
  onExit,
}: {
  held: HeldRow
  apiKey: string | null
  sandbox: boolean
  onExit: (position: Position, what: ExitWhat, lot: number | null) => void
}) {
  const { item } = row
  const quantity = Number(item.quantity) || 0
  const id = positionId(item)
  const average = figure(item.average_price)
  return (
    <li
      data-held={id}
      className="flex flex-col gap-1 rounded-[0.875rem] border bg-card px-3 py-2 shadow-[var(--shadow-card)]"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-2">
        <span className="text-[0.9375rem] leading-tight font-bold">{contractOf(item)}</span>
        <Money value={row.pnl} stale={stale} className="text-[0.9375rem] font-bold tabular-nums" />
      </div>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[0.8125rem] font-medium text-[color:var(--text-secondary)] tabular-nums">
        <PositionSide quantity={quantity} />
        {quantity !== 0 && (
          <>
            <span>avg {average === null ? '-' : formatPrice(average, 2)}</span>
            <span className={cn(stale && 'text-[color:var(--stale)]')}>
              now {row.ltp === null ? '-' : formatPrice(row.ltp, 2)}
            </span>
          </>
        )}
        <ProductChip product={item.product} />
      </div>
      {isOpenRow(item) && (
        <Actions position={item} mark={mark} apiKey={apiKey} sandbox={sandbox} onExit={onExit} />
      )}
    </li>
  )
}

function Actions({
  position,
  mark,
  apiKey,
  sandbox,
  onExit,
}: {
  position: Position
  mark: SentMark | undefined
  apiKey: string | null
  sandbox: boolean
  onExit: (position: Position, what: ExitWhat, lot: number | null) => void
}) {
  const contract = useContract(apiKey, position.symbol, position.exchange)
  const lot = contract.data?.lotSize ?? null
  const words = exitWords(mark)
  const half = halfOf(position, lot)
  const holds = isHeld(mark) ? heldWhy(mark) : null
  const noHalf = contract.isPending ? LOT_READING : lot === null ? NO_LOT : NO_HALF
  const whole = useWhyNot(holds)
  const part = useWhyNot(holds ?? (half > 0 ? null : noHalf))
  const fill = Number(position.quantity) < 0 ? BUY_FILL : SELL_FILL
  const name = contractOf(position)
  return (
    <div className="flex flex-col gap-1.5 pt-1">
      {words?.note && <SentNote text={words.note} />}
      {words?.chip && (
        <span>
          <SentChip
            label={
              isHalf(sandbox, positionId(position)) && mark?.state === 'sent'
                ? 'Exit half sent'
                : words.chip
            }
          />
        </span>
      )}
      <div className="grid grid-cols-2 gap-2">
        <button
          type="button"
          data-exit="half"
          {...part.button(() => onExit(position, 'half', lot))}
          className={part.why === null ? OUTLINED : UNAVAILABLE}
        >
          Exit half{half > 0 ? ` (${units(half)})` : ''}
          <span className="sr-only"> of {name}</span>
        </button>
        <button
          type="button"
          data-exit="all"
          {...whole.button(() => onExit(position, 'all', lot))}
          className={whole.why === null ? cn(ACTION, fill) : UNAVAILABLE}
        >
          Exit
          <span className="sr-only"> {name}</span>
        </button>
      </div>
      <WhyNot {...whole} />
      {!whole.told && <WhyNot {...part} />}
    </div>
  )
}
