import { AlertTriangle, Minus, Plus } from 'lucide-react'
import { type ComponentProps, useEffect, useRef, useState } from 'react'
import { Input } from '@/components/ui/input'
import { useLiveQuote } from '@/hooks/useLiveQuote'
import { cn } from '@/lib/utils'
import { figuresOf, modifyHeldWords, sendModifyHeld } from '@/sudarshan/books/modifyHold'
import { isFinalStatus } from '@/sudarshan/books/orderFold'
import { modifyOrderSend } from '@/sudarshan/books/orderSends'
import { QuoteStatus } from '@/sudarshan/books/QuoteStatus'
import {
  beginSends,
  cancelMark,
  isHeld,
  modifyMark,
  NO_ANSWER_HOLD_MS,
  noteModifyBook,
  resetSentForTests,
  SENT_HOLD_MS,
  type SentMark,
  settleSends,
  useSentMarks,
} from '@/sudarshan/books/sent'
import { usePositionsBook } from '@/sudarshan/books/useSideBook'
import { formatPrice } from '@/sudarshan/dashboard/format'
import { keypadDone } from '@/sudarshan/ticket/keypadDone'
import { OutcomeLine, outcomeText } from '@/sudarshan/ticket/OutcomeLine'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { isDerivative, priceDecimals } from '@/sudarshan/watchlist/rows'
import type { Order, Position } from '@/types/trading'
import { describe, units } from './format'
import { typeText, useContract } from './OrderSheet'
import { ACTION, ActionWords, OUTLINED, SideChip, useSandbox } from './parts'

/**
 * Modify, on a phone (M5.7, M6.9, N14.1): the page's own modify in a sheet a thumb can use while
 * the price runs. The order in words, the last price with its state, and the quantity, the price
 * and the trigger, each with minus and plus by one step (a lot or a share; a tick), what the
 * order would make or lose against the position's average where one is held, and one button.
 *
 * Nothing here sends an order. The figures are the page's own modify form (the one its wide
 * dialog edits, so a phone turned on its side keeps what was typed), and the button calls the
 * page's own modify handler, which makes the one call there is (`modifyOrderSend`,
 * books/orderSends.ts) with the same body the dialog sends for the same edit. It is called once
 * however it is tapped, and the sheet takes no tap for its first half second (the bottom sheet's
 * own rule). An answer that was lost or could not be confirmed is said "not confirmed" by that
 * call and closes the sheet onto the book, as the dialog does; a refusal keeps the sheet open
 * with what was typed.
 */

/** The three figures a modify may change, as the page's form holds them. */
export interface ModifyFigures {
  quantity: number
  price: number
  trigger_price: number
}

/** The decimals a tick is written with: 2, or more for a finer tick (0.0025). */
export function decimalsOf(tick: number): number {
  const fraction = tick.toFixed(8).replace(/0+$/, '').split('.')[1] ?? ''
  return Math.max(2, fraction.length)
}

/**
 * One step from `value` in steps of `size`, never below one step. A figure already on a step
 * moves a whole step; one between two steps goes to the nearer step in the direction asked, so
 * a typed 88.02 with a 0.05 tick becomes 88.05 on plus and 88.00 on minus. An empty or unusable
 * box starts from nothing: plus gives one step.
 */
export function stepped(
  value: number | null,
  size: number,
  direction: 'up' | 'down',
  decimals = 0
): number {
  const from = value !== null && Number.isFinite(value) && value > 0 ? value : 0
  // The count of steps to six places, so 88.05 / 0.05 reads 1761 and not 1760.9999999999998.
  const count = Math.round((from / size) * 1e6) / 1e6
  const on = Math.abs(count - Math.round(count)) < 1e-6
  const next =
    direction === 'up'
      ? on
        ? Math.round(count) + 1
        : Math.ceil(count)
      : on
        ? Math.round(count) - 1
        : Math.floor(count)
  return Number((Math.max(1, next) * size).toFixed(decimals))
}

/** A box's figure: above 0, or null. */
function positive(text: string): number | null {
  const value = Number(text)
  return text.trim() !== '' && Number.isFinite(value) && value > 0 ? value : null
}

/** Whether `value` is a whole number of `size`. */
function onStep(value: number, size: number): boolean {
  const count = value / size
  return Math.abs(count - Math.round(count)) < 1e-6
}

/**
 * Why Modify order waits while nothing is changed, naming the boxes the order has, top to
 * bottom: "Change the trigger, price or quantity first." for a stop-limit.
 */
export function waitWords(withTrigger: boolean, withPrice: boolean): string {
  const boxes = [withTrigger && 'trigger', withPrice && 'price', 'quantity'].filter(
    (each): each is string => typeof each === 'string'
  )
  const last = boxes.pop()
  return boxes.length > 0
    ? `Change the ${boxes.join(', ')} or ${last} first.`
    : `Change the ${last} first.`
}

/**
 * Why a stop-limit's two prices cannot stand together, or null: the exchange takes a SELL stop
 * only with its limit at or below its trigger, and a BUY stop with its limit at or above it.
 */
export function crossedStop(action: string, trigger: number, limit: number): string | null {
  if (String(action).toUpperCase() === 'SELL') {
    return limit > trigger
      ? 'For a SELL stop the price must be at or below the trigger. Lower the price or raise the trigger.'
      : null
  }
  return limit < trigger
    ? 'For a BUY stop the price must be at or above the trigger. Raise the price or lower the trigger.'
    : null
}

/**
 * A change sent for a working order (M1, L2 of the v0.24.0 phone review): held app-wide in the
 * books' own store (`books/sent.ts`, kind `modify`), kept across a reload as cancels are, from the
 * tap. While it has no answer, the order's card says it is on its way and every Modify of the
 * order sends nothing, a sheet closed and opened again included. A refusal lets go at once.
 * After an answer it holds until the book shows the order changed, ended or gone, or the hold's
 * time is up: 15 s after the answer, 150 s from the tap when no answer came at all (one Upstox
 * call can take 120 s). An answer lost or not confirmed is said "not confirmed": Upstox may have
 * taken it. Nothing is sent again by itself.
 */
export type ModifyMark = SentMark

export const MODIFY_HOLD_MS = { unanswered: NO_ANSWER_HOLD_MS, unconfirmed: SENT_HOLD_MS }

/** Mark an order whose change was not confirmed, as if its answer had just come. */
export function noteModifyHeld(
  sandbox: boolean,
  order: Order,
  outcome: 'unconfirmed' | 'unanswered'
) {
  const batch = beginSends('modify', sandbox, [{ id: order.orderid, figures: figuresOf(order) }])
  settleSends(batch, outcome)
}

/** A book read ends the mark of an order it shows changed, ended or gone. */
export function settleModifyMarks(sandbox: boolean, orders: readonly Order[]) {
  noteModifyBook(sandbox, orders)
}

/** Every mark of the books' store, the changes sent among them; redraws when they change. */
export const useModifyMarks = useSentMarks

export { figuresOf, modifyHeldWords, modifyMark }

/** Tests only: every mark of the books' store goes, the changes sent with them. */
export const resetModifyMarksForTests = resetSentForTests

type Quote = {
  ltp: number | undefined
  loading: boolean
  feed: ComponentProps<typeof QuoteStatus>['feed']
  calendar: ComponentProps<typeof QuoteStatus>['calendar']
}

export interface ModifySheetProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The order the page's modify was opened on. */
  order: Order | null
  /** The page's order book, for the order as it stands now. */
  orders: readonly Order[]
  /**
   * The position the order closes, as a screen that holds it already has it (null: none is
   * held). Left out, the sheet reads the positions for it, as on the Orders page.
   */
  position?: Position | null
  apiKey: string | null
  /** The page's own live quote for the order's instrument. */
  quote: Quote
  /** The page's modify form: where the boxes start, and where every edit goes. */
  form: ModifyFigures
  onForm: (figures: Partial<ModifyFigures>) => void
  /**
   * The page's own modify handler: it sends its form, closes this on anything but a refusal, and
   * answers what became of it.
   */
  onSend: () => Promise<unknown>
}

export function ModifySheet({ open, onOpenChange, order, ...rest }: ModifySheetProps) {
  if (!order) return null
  const named = describe(order.symbol, order.exchange)
  return (
    <BottomSheet
      open={open}
      onOpenChange={onOpenChange}
      title={`Modify ${named.title}`}
      description={named.detail}
      wrap
    >
      {open && <ModifyBody key={order.orderid} order={order} {...rest} />}
    </BottomSheet>
  )
}

/**
 * The same sheet for one working order on a screen with no modify form of its own: a position's
 * Modify stop or Modify target (M5.20, N14.2), on Positions and on a chart line. Its form starts
 * from the order as the Orders page's does, and its button makes the very call the Orders page
 * makes (`modifyOrderSend`), with the same body for the same edit, closing on anything but a
 * refusal. The last price is the order's own quote, read only while the sheet is open.
 */
export function OrderModifySheet({
  order,
  orders,
  position,
  apiKey,
  refresh,
  onClose,
}: {
  order: Order
  /** The screen's order book, for the order as it stands now. */
  orders: readonly Order[]
  /** The position the order closes, or null when none is held. */
  position: Position | null
  apiKey: string | null
  /** The screen's own read of the order book, made after the answer. */
  refresh: () => void
  onClose: () => void
}) {
  const [open, setOpen] = useState(true)
  const [form, setForm] = useState(() => ({
    quantity: order.quantity,
    price: order.price,
    trigger_price: order.trigger_price,
    pricetype: order.pricetype,
    product: order.product,
  }))
  const quote = useLiveQuote(order.symbol, order.exchange, { enabled: open, mode: 'LTP' })
  const close = () => {
    setOpen(false)
    onClose()
  }
  return (
    <ModifySheet
      open={open}
      onOpenChange={(next) => {
        if (!next) close()
      }}
      order={order}
      orders={orders}
      position={position}
      apiKey={apiKey}
      quote={{
        ltp: quote.data.ltp,
        loading: quote.isLoading,
        feed: quote.feed,
        calendar: quote.calendar,
      }}
      form={form}
      onForm={(figures) => setForm((now) => ({ ...now, ...figures }))}
      onSend={async () => {
        const outcome = await modifyOrderSend(order, form, refresh)
        if (outcome !== 'refused') close()
        return outcome
      }}
    />
  )
}

const LEGEND = 'text-xs font-semibold text-[color:var(--text-secondary)]'
const STEP = cn(OUTLINED, 'size-12 shrink-0 px-0')
const PROBLEM = 'text-[0.8125rem] font-semibold text-[color:var(--down)]'

function ModifyBody({
  order: opened,
  orders,
  position,
  apiKey,
  quote,
  form,
  onForm,
  onSend,
}: Omit<ModifySheetProps, 'open' | 'onOpenChange' | 'order'> & { order: Order }) {
  // The row as the book has it now: a fill or a cancel while the sheet is open is said.
  const order = orders.find((each) => each.orderid === opened.orderid) ?? opened
  const { symbol, exchange } = order
  const type = String(order.pricetype ?? '').toUpperCase()
  const withPrice = type === 'LIMIT' || type === 'SL'
  const withTrigger = type === 'SL' || type === 'SL-M'
  // What a change is told from: the order as the book has it now.
  const start = figuresOf(order)
  // The boxes as typed; each edit also goes to the page's form, as the figure it reads as.
  const [quantity, setQuantityText] = useState(String(form.quantity))
  const [price, setPriceText] = useState(String(form.price))
  const [trigger, setTriggerText] = useState(String(form.trigger_price))
  const setQuantity = (text: string) => {
    setQuantityText(text)
    onForm({ quantity: positive(text) ?? 0 })
  }
  const setPrice = (text: string) => {
    setPriceText(text)
    onForm({ price: positive(text) ?? 0 })
  }
  const setTrigger = (text: string) => {
    setTriggerText(text)
    onForm({ trigger_price: positive(text) ?? 0 })
  }
  // v0.26.0 (F4 of the v0.25.0 review): changed in another tab or on another device while this is
  // open. A box not typed in takes the order's new figure, one typed in keeps what was typed, and
  // a line says what the order is now, so a change here never puts an old figure back unseen.
  const filled = useRef(figuresOf(opened))
  // biome-ignore lint/correctness/useExhaustiveDependencies: only the book's own figures fill a box again, never an edit
  useEffect(() => {
    const was = filled.current
    filled.current = start
    if (start.quantity !== was.quantity && positive(quantity) === was.quantity)
      setQuantity(String(start.quantity))
    if (withPrice && start.price !== was.price && positive(price) === was.price)
      setPrice(String(start.price))
    if (
      withTrigger &&
      start.trigger_price !== was.trigger_price &&
      positive(trigger) === was.trigger_price
    )
      setTrigger(String(start.trigger_price))
  }, [start.quantity, start.price, start.trigger_price])
  const [busy, setBusy] = useState(false)
  const once = useRef(false)
  const sandbox = useSandbox()
  const marks = useSentMarks()
  const cancelSent = isHeld(cancelMark(marks, sandbox, order.orderid))
  // M1: a change of this order held, this sheet's own or one sent before it was opened.
  const unconfirmed = modifyHeldWords(modifyMark(marks, sandbox, order.orderid))

  const contract = useContract(apiKey, symbol, exchange)
  const tick = contract.data?.tickSize ?? null
  // A share is counted one by one; a contract by its lot, once the lot is known.
  const lot = isDerivative(exchange) ? (contract.data?.lotSize ?? null) : 1
  const decimals = tick !== null ? decimalsOf(tick) : priceDecimals(exchange)
  const money = (value: number) => formatPrice(value, decimals)

  // The position this order would close, for the line under the boxes: the screen's own when it
  // has one (nothing more is read), else read here.
  const positions = usePositionsBook({ apiKey, enabled: position === undefined })
  const held =
    position !== undefined
      ? (position ?? undefined)
      : positions.rows.find(
          (row) =>
            row.symbol === symbol &&
            row.exchange === exchange &&
            row.product === order.product &&
            Number(row.quantity) !== 0
        )

  const q = positive(quantity)
  const p = withPrice ? positive(price) : start.price
  const t = withTrigger ? positive(trigger) : start.trigger_price
  const quantityProblem =
    q === null || !Number.isInteger(q)
      ? 'Enter a whole quantity above 0.'
      : lot !== null && lot > 1 && !onStep(q, lot)
        ? `Enter a whole number of lots: 1 lot is ${units(lot)}.`
        : null
  const priceProblem = p === null ? 'Enter a price above 0.' : null
  const triggerProblem = t === null ? 'Enter a trigger price above 0.' : null
  const crossed = type === 'SL' && p !== null && t !== null ? crossedStop(order.action, t, p) : null
  const changed =
    q !== start.quantity ||
    (withPrice && p !== start.price) ||
    (withTrigger && t !== start.trigger_price)
  const ended = isFinalStatus(order.order_status)
  const valid = !quantityProblem && !priceProblem && !triggerProblem && !crossed
  // F4: said once the book shows it, and not for this sheet's own change, still being answered.
  const atOpening = figuresOf(opened)
  const moved =
    !busy &&
    !ended &&
    (start.quantity !== atOpening.quantity ||
      start.price !== atOpening.price ||
      start.trigger_price !== atOpening.trigger_price)

  const ltp = typeof quote.ltp === 'number' && quote.ltp > 0 ? quote.ltp : undefined
  // A stop the last price has already reached would trigger the moment it is taken.
  const passed =
    withTrigger && t !== null && ltp !== undefined
      ? String(order.action).toUpperCase() === 'SELL'
        ? ltp <= t
        : ltp >= t
      : false
  const shown =
    held && q !== null && tick !== null
      ? outcomeText(
          {
            kind: withTrigger ? 'stop' : 'target',
            average: Number(held.average_price) || 0,
            held: Number(held.quantity) || 0,
            limitFollowsTrigger: false,
          },
          {
            action: String(order.action).toUpperCase() === 'SELL' ? 'SELL' : 'BUY',
            priceType: type,
            price: p ?? 0,
            trigger: t ?? 0,
            quantity: q,
            ltp,
            tickSize: tick,
          }
        )
      : null

  const send = () => {
    if (!valid || !changed || ended || cancelSent || unconfirmed || once.current) return
    // M1: asked of the store as it stands, not as this render saw it, and noted before anything
    // is awaited (`sendModifyHeld`): a second sheet on the order (this one closed and opened
    // again) sends nothing while the first change has no answer, and a reload keeps it held.
    const going = sendModifyHeld(sandbox, order, onSend)
    if (!going) return
    once.current = true
    setBusy(true)
    void going
      .catch(() => {})
      .finally(() => {
        once.current = false
        setBusy(false)
      })
  }

  const field = (options: {
    id: string
    label: string
    value: string
    set: (value: string) => void
    problem: string | null
    /** The step, or null while it is not known: minus and plus wait for it. */
    size: number | null
    places: number
    /** "0.05", "1 lot (65)", "1 share": what one tap moves it by. */
    by: string
    note?: string
  }) => {
    const { id, label, value, set, problem, size, places, by, note } = options
    const move = (direction: 'up' | 'down') => {
      if (size === null) return
      set(String(stepped(positive(value), size, direction, places)))
    }
    return (
      <div className="flex flex-col gap-1.5">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3">
          <label htmlFor={id} className={LEGEND}>
            {label}
          </label>
          {size !== null && (
            <span className="text-xs font-medium text-muted-foreground">One tap: {by}</span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            aria-label={`${label} down by ${by}`}
            disabled={size === null || busy}
            onClick={() => move('down')}
            className={STEP}
          >
            <Minus aria-hidden="true" className="size-5" />
          </button>
          <Input
            id={id}
            type="number"
            inputMode={places > 0 ? 'decimal' : 'numeric'}
            enterKeyHint="done"
            min={0}
            step={size ?? 'any'}
            value={value}
            onChange={(event) => set(event.target.value)}
            aria-invalid={problem !== null || undefined}
            aria-describedby={(problem ?? note) ? `${id}-note` : undefined}
            className="h-12 min-w-0 flex-1 text-center text-base font-semibold tabular-nums"
          />
          <button
            type="button"
            aria-label={`${label} up by ${by}`}
            disabled={size === null || busy}
            onClick={() => move('up')}
            className={STEP}
          >
            <Plus aria-hidden="true" className="size-5" />
          </button>
        </div>
        {(problem ?? note) && (
          <p
            id={`${id}-note`}
            className={problem ? PROBLEM : 'text-xs font-medium text-muted-foreground'}
          >
            {problem ?? note}
          </p>
        )}
      </div>
    )
  }

  const sizes = contract.isError
    ? 'The lot and tick size could not be read, so minus and plus are off. Type the figures.'
    : 'Reading the lot and tick size.'
  // Why the button waits, naming only the boxes this order has: one line at 320 px with Larger
  // text, where "Change the quantity, the price or the trigger first." took two, the second
  // under the foot as the sheet opened. Not while a change or a cancel is on its way: the foot
  // says that, and a change of the figures would not free the button.
  const waiting =
    valid && !changed && !busy && !cancelSent && !unconfirmed
      ? waitWords(withTrigger, withPrice)
      : null
  const lots = lot === null ? 'one lot' : lot > 1 ? `1 lot (${units(lot)})` : '1'
  const ticks = tick === null ? 'one tick' : money(tick)

  return (
    <form
      // Below 360 px with Larger text the rows sit a little closer (gap 2 for 2.5): at 320 x 640
      // a stop-limit's sheet then fits whole as it opens, the line under Quantity above the foot.
      className="flex flex-col gap-2.5 max-[22.5rem]:[:root[data-text=large]_&]:gap-2"
      // v0.25.0: an order change needs a tap on its button. The keypad's Enter or Go sends
      // nothing: it only puts the keypad away.
      {...keypadDone}
    >
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
        <SideChip side={order.action} />
        <span className="font-bold">{units(Number(order.quantity) || 0)}</span>
        <span className="text-[color:var(--text-secondary)]">
          {typeText(order.pricetype)} · {order.product}
        </span>
      </p>
      <p
        data-testid="modify-last"
        className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded-[0.875rem] bg-[color:var(--surface-2)] px-3 py-2 text-sm"
      >
        <span>
          <span className="font-medium text-[color:var(--text-tertiary)]">Last price </span>
          <span className="font-bold tabular-nums">
            {ltp !== undefined ? money(ltp) : quote.loading ? 'reading' : 'not known yet'}
          </span>
        </span>
        {!quote.loading && (
          <QuoteStatus
            exchange={exchange}
            symbol={symbol}
            feed={quote.feed}
            calendar={quote.calendar}
          />
        )}
      </p>

      {moved && (
        <p
          data-testid="modify-moved"
          className="flex items-start gap-1.5 text-[0.8125rem] font-semibold text-[color:var(--warning-text)]"
        >
          <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <span>
            This order changed while this was open. It is now {units(start.quantity)}
            {withPrice && ` at ${money(start.price)}`}
            {withTrigger && `, trigger ${money(start.trigger_price)}`}. Check the boxes before you
            send.
          </span>
        </p>
      )}

      {type === 'MARKET' || ended ? (
        <p
          data-testid="modify-closed"
          className="text-sm font-medium text-[color:var(--text-secondary)]"
        >
          {ended
            ? `This order is no longer working (${String(order.order_status).toUpperCase()}), so nothing of it can be changed.`
            : 'A market order cannot be modified. Cancel it and place a new order.'}
        </p>
      ) : (
        <>
          {withTrigger &&
            field({
              id: 'modify-sheet-trigger',
              label: 'Trigger price',
              value: trigger,
              set: setTrigger,
              problem: triggerProblem,
              size: tick,
              places: decimals,
              by: ticks,
              note: tick === null ? sizes : undefined,
            })}
          {withPrice &&
            field({
              id: 'modify-sheet-price',
              label: 'Price',
              value: price,
              set: setPrice,
              problem: priceProblem ?? crossed,
              size: tick,
              places: decimals,
              by: ticks,
              note: tick === null ? sizes : undefined,
            })}
          {/* The line saying why the button waits sits with the last row it is about, closer than
              the rows sit to each other, so it is on screen as the sheet opens at 320 x 640 with
              Larger text (v0.24.0 phone review L1 took it out of the foot, which it lifted over
              the Quantity row). */}
          <div className="flex flex-col gap-1.5">
            {field({
              id: 'modify-sheet-quantity',
              label: 'Quantity',
              value: quantity,
              set: setQuantity,
              problem: quantityProblem,
              size: lot,
              places: 0,
              by: lots,
              note: lot === null ? sizes : undefined,
            })}
            {waiting && (
              <p
                id="modify-sheet-waiting"
                data-testid="modify-hint"
                className="text-xs leading-tight font-medium text-muted-foreground"
              >
                {waiting}
              </p>
            )}
          </div>
          {passed && (
            <p
              data-testid="modify-passed"
              className="flex items-start gap-1.5 text-[0.8125rem] font-semibold text-[color:var(--warning-text)]"
            >
              <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              The last price {money(ltp ?? 0)} has already reached this trigger: the stop would
              trigger at once.
            </p>
          )}
          {/* The foot stays on screen however short the phone: what it would lose, and the button.
              L1: held at the sheet's own edge (-bottom-4 against the body's padding), so it covers
              no box that fits above it and nothing scrolls past below it. */}
          <div
            data-testid="modify-foot"
            className="sticky -bottom-4 -mx-4 -mb-4 flex flex-col gap-2 border-t border-[color:var(--divider)] bg-card px-4 pt-2 pb-3"
          >
            {shown && <OutcomeLine id="modify-sheet-outcome" outcome={shown} />}
            {cancelSent && (
              <p className="text-[0.8125rem] font-semibold text-[color:var(--warning-text)]">
                A cancel for this order is on its way, so nothing more is sent for it.
              </p>
            )}
            {unconfirmed && (
              <p
                data-testid="modify-unconfirmed"
                className="text-[0.8125rem] font-semibold text-[color:var(--warning-text)]"
              >
                {unconfirmed}
              </p>
            )}
            <button
              type="button"
              onClick={send}
              disabled={!valid || !changed || busy || cancelSent || unconfirmed !== null}
              aria-describedby={
                [shown && 'modify-sheet-outcome', waiting && 'modify-sheet-waiting']
                  .filter(Boolean)
                  .join(' ') || undefined
              }
              className={cn(
                ACTION,
                'w-full bg-primary text-primary-foreground hover:bg-primary/90'
              )}
            >
              {busy ? 'Modifying' : <ActionWords sandbox={sandbox}>Modify order</ActionWords>}
            </button>
          </div>
        </>
      )}
    </form>
  )
}
