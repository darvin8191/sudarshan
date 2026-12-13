import { AlertTriangle, Minus, Plus } from 'lucide-react'
import { type ComponentProps, useRef, useState, useSyncExternalStore } from 'react'
import { Input } from '@/components/ui/input'
import { useLiveQuote } from '@/hooks/useLiveQuote'
import { cn } from '@/lib/utils'
import { isFinalStatus } from '@/sudarshan/books/orderFold'
import { modifyOrderSend } from '@/sudarshan/books/orderSends'
import { QuoteStatus } from '@/sudarshan/books/QuoteStatus'
import { cancelMark, isHeld, useSentMarks } from '@/sudarshan/books/sent'
import { usePositionsBook } from '@/sudarshan/books/useSideBook'
import { formatPrice } from '@/sudarshan/dashboard/format'
import { OutcomeLine, outcomeText } from '@/sudarshan/ticket/OutcomeLine'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { describe, isDerivative, priceDecimals } from '@/sudarshan/watchlist/rows'
import type { Order, Position } from '@/types/trading'
import { units } from './format'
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

/** An order's three figures as it stands: what an edit is told from. */
export function figuresOf(order: Order): ModifyFigures {
  return {
    quantity: Number(order.quantity) || 0,
    price: Number(order.price) || 0,
    trigger_price: Number(order.trigger_price) || 0,
  }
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
 * A change whose answer was lost, or that the app could not confirm: Upstox may have taken it.
 * The order is marked "not confirmed" on its card and its Modify waits, as the chart holds a
 * moved line, until the book shows the order changed or ended, or the hold's time is up: 150 s
 * with no answer at all (one Upstox call can take 120 s), 15 s after an answer the app could not
 * confirm. Nothing is sent again by itself. Kept for this page view only.
 */
export interface ModifyMark {
  sentAt: number
  /** No answer came at all: it may still be going through. */
  noAnswer: boolean
  /** The order's figures when the change was sent. */
  was: ModifyFigures
}

export const MODIFY_HOLD_MS = { unanswered: 150_000, unconfirmed: 15_000 }

const marks = new Map<string, ModifyMark>()
const timers = new Map<string, ReturnType<typeof setTimeout>>()
let shownMarks: ReadonlyMap<string, ModifyMark> = new Map()
const watchers = new Set<() => void>()
const markKey = (sandbox: boolean, orderid: string) => `${sandbox ? 'sandbox' : 'live'}:${orderid}`

function publish() {
  shownMarks = new Map(marks)
  for (const each of watchers) each()
}

function drop(key: string) {
  const timer = timers.get(key)
  if (timer !== undefined) clearTimeout(timer)
  timers.delete(key)
  return marks.delete(key)
}

/** Mark an order whose change was not confirmed. */
export function noteModifyHeld(
  sandbox: boolean,
  order: Order,
  outcome: 'unconfirmed' | 'unanswered'
) {
  const key = markKey(sandbox, order.orderid)
  drop(key)
  marks.set(key, { sentAt: Date.now(), noAnswer: outcome === 'unanswered', was: figuresOf(order) })
  timers.set(
    key,
    setTimeout(() => {
      if (drop(key)) publish()
    }, MODIFY_HOLD_MS[outcome])
  )
  publish()
}

/** A book read ends the mark of an order it shows changed, ended or gone. */
export function settleModifyMarks(sandbox: boolean, orders: readonly Order[]) {
  const prefix = markKey(sandbox, '')
  let ended = false
  for (const [key, mark] of [...marks]) {
    if (!key.startsWith(prefix)) continue
    const row = orders.find((each) => markKey(sandbox, each.orderid) === key)
    const now = row && !isFinalStatus(row.order_status) ? figuresOf(row) : null
    const same =
      now !== null &&
      now.quantity === mark.was.quantity &&
      now.price === mark.was.price &&
      now.trigger_price === mark.was.trigger_price
    if (!same) ended = drop(key) || ended
  }
  if (ended) publish()
}

export function useModifyMarks(): ReadonlyMap<string, ModifyMark> {
  return useSyncExternalStore(
    (onChange) => {
      watchers.add(onChange)
      return () => watchers.delete(onChange)
    },
    () => shownMarks,
    () => shownMarks
  )
}

export function modifyMark(
  all: ReadonlyMap<string, ModifyMark>,
  sandbox: boolean,
  orderid: string
): ModifyMark | undefined {
  return all.get(markKey(sandbox, orderid))
}

/** What an order's card says while its change is not confirmed. */
export function modifyHeldWords(mark: ModifyMark | undefined): string | null {
  if (!mark) return null
  return mark.noAnswer
    ? 'Change not confirmed: no answer came, and it may still be going through. Wait for the order to show it before changing it again.'
    : 'Change not confirmed: it may have gone through. Check the figures shown here before changing it again.'
}

export function resetModifyMarksForTests() {
  for (const key of [...marks.keys()]) drop(key)
  publish()
}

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
  const start = figuresOf(opened)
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
  const [busy, setBusy] = useState(false)
  const once = useRef(false)
  const sandbox = useSandbox()
  const cancelSent = isHeld(cancelMark(useSentMarks(), sandbox, order.orderid))
  const unconfirmed = modifyHeldWords(modifyMark(useModifyMarks(), sandbox, order.orderid))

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
    once.current = true
    setBusy(true)
    void onSend()
      .then((outcome) => {
        if (outcome === 'unconfirmed' || outcome === 'unanswered') {
          noteModifyHeld(sandbox, opened, outcome)
        }
      })
      .catch(() => undefined)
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
  const lots = lot === null ? 'one lot' : lot > 1 ? `1 lot (${units(lot)})` : '1'
  const ticks = tick === null ? 'one tick' : money(tick)

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(event) => {
        event.preventDefault()
        send()
      }}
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
          {/* The foot stays on screen however short the phone: what it would lose, and the button. */}
          <div className="sticky bottom-0 -mx-4 -mb-4 flex flex-col gap-2 border-t border-[color:var(--divider)] bg-card px-4 pt-2 pb-4">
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
              type="submit"
              disabled={!valid || !changed || busy || cancelSent || unconfirmed !== null}
              aria-describedby={shown ? 'modify-sheet-outcome' : undefined}
              className={cn(
                ACTION,
                'w-full bg-primary text-primary-foreground hover:bg-primary/90'
              )}
            >
              {busy ? 'Modifying' : <ActionWords sandbox={sandbox}>Modify order</ActionWords>}
            </button>
            {valid && !changed && (
              <p className="text-center text-xs font-medium text-muted-foreground">
                Change the quantity, the price or the trigger first.
              </p>
            )}
          </div>
        </>
      )}
    </form>
  )
}
