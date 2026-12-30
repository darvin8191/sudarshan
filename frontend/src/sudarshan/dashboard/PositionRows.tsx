import { CandlestickChart, ChevronRight, Clock, Hourglass } from 'lucide-react'
import { type ReactNode, useCallback, useRef } from 'react'
import { Link } from 'react-router'
import { chartHref } from '@/lib/trading/chartLink'
import { cn } from '@/lib/utils'
import { units } from '@/sudarshan/books/cards/format'
// SUDARSHAN M3.3 (v0.26.0): the Positions page's own sheet, its steps and its exit hold.
import { usePositionCover } from '@/sudarshan/books/cards/PositionActions'
import {
  type BookPosition,
  exitWords,
  feedRowOf,
  PositionSheets,
  positionId,
  useExitBook,
} from '@/sudarshan/books/cards/PositionCards'
import { useSandbox } from '@/sudarshan/books/cards/parts'
import { type BookOverlay, useBookOverlay } from '@/sudarshan/books/cards/useBookOverlay'
import { bookRow, useFramePrices } from '@/sudarshan/books/cards/useFramePrices'
import { soldFromHoldings } from '@/sudarshan/books/cover'
import { useBookFeed } from '@/sudarshan/books/feed'
import { closePositionSend } from '@/sudarshan/books/orderSends'
import { exitMark, useSentMarks } from '@/sudarshan/books/sent'
import { istTime } from '@/sudarshan/books/time'
import { chartPath } from '@/sudarshan/chart/prefs'
import { usePhoneLayout } from '@/sudarshan/chart/usePhoneLayout'
import type { Position } from '@/types/trading'
import { contractWords, directionOf, formatRupees } from './format'
import type { MarketOpen, PositionRow, PositionsSnapshot } from './live'
import { TREND_TEXT, TrendArrow } from './Trend'

/** How many positions the card lists before "N more" (decision 4 default). */
export const SHOWN_POSITIONS = 5

/** What a family member's mask hides (design 7): each hidden figure reads "Hidden". */
export interface RowMask {
  quantity?: boolean
  pnl?: boolean
}

/** What a row's own sheet needs of the page (v0.26.0): the book behind the rows, and its read. */
export interface RowSheet {
  /** The position book the rows are drawn from; null when the last read of it failed. */
  snapshot: PositionsSnapshot | null
  apiKey: string | null
  marketOpen: MarketOpen
  /** Read the broker again: after an exit. */
  refresh: () => unknown
}

const MINUS = '−'

const CELL =
  'flex min-h-12 min-w-0 flex-1 flex-col justify-center rounded-sm py-1 outline-none focus-visible:ring-2 focus-visible:ring-ring'

/**
 * The contract's cell, opening its chart where the device is best served, as BookSymbolLink does
 * (the phone chart on a phone, the terminal on a wide screen), with the name a broker's app shows
 * in place of the raw symbol, which a phone row cannot fit. The whole cell is the 48dp target.
 */
function ContractLink({ row, children }: { row: PositionRow; children: ReactNode }) {
  const phone = usePhoneLayout()
  return (
    <Link
      to={phone ? chartPath(row.symbol, row.exchange) : chartHref(row.symbol, row.exchange)}
      title={`Open the chart for ${row.symbol}`}
      className={cn(CELL, 'group')}
    >
      {children}
    </Link>
  )
}

/**
 * The open positions in the P&L card (SUDARSHAN M3.3, D4): the contract, its expiry, the signed
 * quantity and the product, and the P&L with arrow and sign, largest first, five at most and then
 * "N more · See all positions". Long and short are told by the sign and, for a screen reader, by
 * Buy or Sell, never by colour alone; shares sold out of the holdings say "sold" (E61), since they
 * are no short. A row no tick has moved since the broker's read is grey with
 * a clock, and the line under the rows says when that read was.
 *
 * v0.26.0: on the owner's dashboard (`sheet`) a row opens that position's own sheet, the one the
 * Positions page opens (Stop, Target, Exit, Exit part, Add, its chart), over the dashboard; Back
 * closes it first. Without it (a family member's card) a row opens its chart, and nothing else
 * can be pressed. Exit all stays on Positions.
 */
export function PositionRows({
  rows,
  readAt,
  mask = {},
  sheet,
}: {
  rows: PositionRow[]
  readAt: number | null
  mask?: RowMask
  sheet?: RowSheet
}) {
  return sheet ? (
    <SheetRows rows={rows} readAt={readAt} mask={mask} sheet={sheet} />
  ) : (
    <Rows rows={rows} readAt={readAt} mask={mask} />
  )
}

const NO_POSITIONS: Position[] = []

/** The owner's rows: each opens its position's sheet, kept in the address as the Positions page's is. */
function SheetRows({
  rows,
  readAt,
  mask,
  sheet,
}: {
  rows: PositionRow[]
  readAt: number | null
  mask: RowMask
  sheet: RowSheet
}) {
  const { snapshot, apiKey, marketOpen, refresh } = sheet
  const { overlay, open, swap, close } = useBookOverlay()
  // A read that failed takes the rows away; a sheet already open keeps the book it was opened on.
  const book = useRef(snapshot)
  if (snapshot) book.current = snapshot
  const { positions, at } = book.current ?? { positions: NO_POSITIONS, at: null }
  useExitBook({ positions, bookAt: at, loading: snapshot === null, apiKey })
  const sandbox = useSandbox()
  const marks = useSentMarks()
  const openSheet = useCallback((row: string) => open({ act: 'sheet', row }), [open])
  return (
    <>
      <Rows
        rows={rows}
        readAt={readAt}
        mask={mask}
        onOpen={openSheet}
        noteOf={(row) => {
          const said = exitWords(exitMark(marks, sandbox, row))
          return said ? (said.chip ?? said.button) : null
        }}
      />
      {overlay !== null && at !== null && (
        <OpenPosition
          overlay={overlay}
          swap={swap}
          close={close}
          positions={positions}
          bookAt={at}
          loading={snapshot === null}
          apiKey={apiKey}
          marketOpen={marketOpen}
          refresh={refresh}
        />
      )}
    </>
  )
}

/**
 * The open sheet and what it alone needs: the order book read beside the positions as it opens
 * (afresh each time), and the position's own ticks. Mounted only while something is open, so the
 * dashboard reads and prices nothing more otherwise. Exit is the Positions page's own call.
 */
function OpenPosition({
  overlay,
  swap,
  close,
  positions,
  bookAt,
  loading,
  apiKey,
  marketOpen,
  refresh,
}: {
  overlay: BookOverlay
  swap: (next: BookOverlay) => void
  close: () => void
  positions: Position[]
  bookAt: number
  loading: boolean
  apiKey: string | null
  marketOpen: MarketOpen
  refresh: () => unknown
}) {
  const item = positions.find((position) => positionId(position) === overlay.row) as
    | BookPosition
    | undefined
  const held = item !== undefined && Number(item.quantity) !== 0
  const { rows, feed } = useFramePrices({ items: held ? [item] : [], bookAt, marketOpen })
  // Closed since: the book's own figures, as the Positions page draws a closed one.
  const target = rows[0] ?? (item ? bookRow(item, bookAt) : null)
  const { line, now, stale } = useBookFeed(target ? [feedRowOf(target)] : [], feed, marketOpen)
  const cover = usePositionCover({ positions, bookAt, apiKey })
  return (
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
      onConverted={() => void refresh()}
      onExit={(position) => closePositionSend(position, () => void refresh())}
    />
  )
}

/** The list itself; `onOpen` makes a row a button to its sheet, else it links to the chart. */
function Rows({
  rows,
  readAt,
  mask,
  onOpen,
  noteOf,
}: {
  rows: PositionRow[]
  readAt: number | null
  mask: RowMask
  /** Open the sheet of the position with this place in the book (`positionId`). */
  onOpen?: (id: string) => void
  /** What stands on the position just now ("Exit sent"), or null. */
  noteOf?: (id: string) => string | null
}) {
  if (rows.length === 0) return null
  const shown = rows.slice(0, SHOWN_POSITIONS)
  const more = rows.length - shown.length
  const anyAsRead = shown.some((row) => !row.ticking)
  return (
    <div className="mt-1 flex flex-col">
      <ul
        aria-label="Open positions"
        className="flex flex-col divide-y divide-[color:var(--divider)]"
      >
        {shown.map((row) => {
          const direction = row.pnl === null ? 'flat' : directionOf(row.pnl)
          const sold = soldFromHoldings(row)
          const side = row.quantity > 0 ? 'Buy' : 'Sell'
          const signed = `${row.quantity > 0 ? '+' : MINUS}${units(Math.abs(row.quantity))}`
          const { name, expiry } = contractWords(row.symbol)
          const id = positionId(row)
          const note = noteOf?.(id) ?? null
          const contract = (
            <>
              <span className="flex min-w-0 items-center gap-1.5 font-semibold group-hover:text-primary">
                <span className="truncate group-hover:underline">
                  {name}
                  <span className="sr-only">, </span>
                </span>
                {onOpen ? (
                  <ChevronRight
                    aria-hidden="true"
                    className="size-3.5 shrink-0 text-muted-foreground"
                  />
                ) : (
                  <CandlestickChart
                    aria-hidden="true"
                    className="size-3.5 shrink-0 text-muted-foreground"
                  />
                )}
              </span>
              <span className="truncate text-[0.75rem] font-medium text-[color:var(--text-tertiary)]">
                {[expiry, mask.quantity ? 'Hidden' : signed, row.product, sold && 'sold']
                  .filter(Boolean)
                  .join(' · ')}
                <span className="sr-only">{mask.quantity || sold ? '' : `, ${side}`}</span>
              </span>
              {note && (
                <span
                  data-sent="true"
                  className="flex min-w-0 items-center gap-1 text-[0.75rem] font-semibold text-[color:var(--warning-text)]"
                >
                  <Hourglass aria-hidden="true" className="size-3 shrink-0" />
                  <span className="min-w-0">
                    <span className="sr-only">, </span>
                    {note}
                  </span>
                </span>
              )}
            </>
          )
          const figure = (
            <span
              className={cn(
                'flex min-w-[5.75rem] shrink-0 items-center justify-end gap-1 text-[0.875rem] font-bold',
                mask.pnl || row.pnl === null
                  ? 'text-muted-foreground'
                  : row.ticking
                    ? TREND_TEXT[direction]
                    : 'text-[color:var(--text-secondary)]'
              )}
            >
              {mask.pnl || row.pnl === null ? (
                mask.pnl ? (
                  'Hidden'
                ) : (
                  '–'
                )
              ) : (
                <>
                  {row.ticking ? (
                    <TrendArrow direction={direction} className="size-2.5" />
                  ) : (
                    <Clock aria-hidden="true" className="size-3.5" />
                  )}
                  {formatRupees(row.pnl, { signed: true })}
                  {!row.ticking && <span className="sr-only"> as the broker read it</span>}
                </>
              )}
            </span>
          )
          return (
            <li key={row.key} className="flex min-h-12 items-center gap-2 text-[0.8125rem]">
              {onOpen ? (
                // The whole row is the target, its P&L too.
                <button
                  type="button"
                  aria-haspopup="dialog"
                  title={`Open ${row.symbol}: stop, target, exit, add and its chart`}
                  onClick={() => onOpen(id)}
                  className="group flex min-h-12 w-full min-w-0 items-center gap-2 rounded-sm text-left outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <span className={CELL}>{contract}</span>
                  {figure}
                </button>
              ) : (
                <>
                  <ContractLink row={row}>{contract}</ContractLink>
                  {figure}
                </>
              )}
            </li>
          )
        })}
      </ul>
      {anyAsRead && readAt !== null && (
        <p className="flex items-center gap-1 text-[0.75rem] font-medium text-[color:var(--text-tertiary)]">
          <Clock aria-hidden="true" className="size-3" />
          No tick yet on rows with a clock · broker read {istTime(readAt)}
        </p>
      )}
      {more > 0 && (
        <Link
          to="/positions"
          className="-mb-1 flex min-h-12 items-center justify-between gap-2 text-[0.84375rem] font-semibold text-primary outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
        >
          {more} more · See all positions
          <ChevronRight aria-hidden="true" className="size-4" />
        </Link>
      )}
    </div>
  )
}
