// components/trading/PlaceOrderDialog.tsx
// Reusable order placement dialog with real-time quotes and market depth
// Uses WebSocket for real-time data with REST API fallback (like Holdings/Positions)

<<<<<<< ours
import { X } from 'lucide-react'
import { useCallback, useEffect, useId, useRef, useState } from 'react'
||||||| base
import { useCallback, useEffect, useState } from 'react'
=======
import { type ReactNode, useCallback, useId, useState } from 'react'
>>>>>>> theirs
import { tradingApi } from '@/api/trading'
import { MODE_PLATE } from '@/components/layout/AccountControls'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useLiveQuote } from '@/hooks/useLiveQuote'
import { MICRO, RULE_LINE as RULE } from '@/lib/classes'
import { ChromeIcon } from '@/lib/trading/glyphs'
import { currencySign } from '@/lib/trading/quoteCurrency'
import { cn } from '@/lib/utils'
import { useAuthStore } from '@/stores/authStore'
<<<<<<< ours
import { useThemeStore } from '@/stores/themeStore'
// SUDARSHAN M5.20 (N9): what a ticket opened from a position is told; it changes nothing sent.
import { type PositionTicket, stopLimitFor } from '@/sudarshan/books/positionOrders'
// SUDARSHAN: where the quote stands (Real-time, Reconnecting, Updated, Market closed).
import { QuoteStatus } from '@/sudarshan/books/QuoteStatus'
// SUDARSHAN (v0.23.0 review H1): how an answer short of success stands; it changes nothing sent.
import { answeredHeld, type HeldOutcome } from '@/sudarshan/books/sendOutcome'
// M20.3 (v0.16.0 phone review L3): quantities grouped the way Display settings ask.
import { groupedNumber } from '@/sudarshan/dashboard/format'
// SUDARSHAN M20.7: the kill switch's line on the ticket.
import { KillSwitchNote } from '@/sudarshan/risk/RiskBanner'
// SUDARSHAN B6 (M5.10): the journal's charges estimate for the order; it changes nothing sent.
import { ChargesLine } from '@/sudarshan/ticket/ChargesLine'
// SUDARSHAN B5 (M5.9): the margin the order needs and the funds available; it holds nothing back.
import { MarginLine } from '@/sudarshan/ticket/MarginLine'
// SUDARSHAN M5.20 (N9.2): what an order opened from a position would make or lose. Words only.
import { OutcomeLine, outcomeText } from '@/sudarshan/ticket/OutcomeLine'
// SUDARSHAN (v0.17.0 review L3): a Repeat of a stop the price has passed says so before Place.
import { PassedTriggerLine, passedTriggerText } from '@/sudarshan/ticket/PassedTriggerLine'
// SUDARSHAN M5.11 N17.4: minus and plus on the quantity, one lot (one share in cash) a step.
import { QuantitySteps, steppedQuantity } from '@/sudarshan/ticket/QuantitySteps'
import { SettlementLine } from '@/sudarshan/ticket/SettlementLine'
// SUDARSHAN B4 (M5.11): size by risk, which fills the quantity box and sends nothing.
import { SizeByRisk } from '@/sudarshan/ticket/SizeByRisk'
import { entryOf } from '@/sudarshan/ticket/sizeHelper'
// SUDARSHAN M20.2 (v0.17.0 phone review L5, N17.4): a contract in words above its code, which
// breaks only between its parts.
import { TicketTitleSymbol } from '@/sudarshan/ticket/TicketSymbol'
// SUDARSHAN (v0.23.0 review H1, L8): a Place that may have gone reads "not confirmed". Words only.
import {
  sayTicketFailure,
  ticketFailure,
  ticketRefusalReason,
} from '@/sudarshan/ticket/ticketFailure'
// SUDARSHAN M6.9: a ticket that has just opened takes no tap for half a second.
import { useOpenGuard } from '@/sudarshan/watchlist/openGuard'
||||||| base
=======
import { useThemeStore } from '@/stores/themeStore'
>>>>>>> theirs
import { showToast } from '@/utils/toast'
import { CloseButton } from './dialogs/DialogParts'
import { MarketDepthPanel } from './MarketDepthPanel'
import { QuoteHeader } from './QuoteHeader'

// Price types for order dialog
// Backend API accepts: MARKET, LIMIT, SL (Stop Loss Limit), SL-M (Stop Loss Market)
const PRICE_TYPES = [
  { value: 'MARKET', label: 'Market' },
  { value: 'LIMIT', label: 'Limit' },
  { value: 'SL-M', label: 'SL-M' }, // Stop Loss Market (trigger only)
  { value: 'SL', label: 'SL-L' }, // Stop Loss Limit (trigger + price)
] as const

// Product types based on exchange. The code is the value sent; the plain word
// beside it says what the code means.
const FNO_PRODUCT_TYPES = [
  { value: 'NRML', label: 'NRML', word: 'Overnight' },
  { value: 'MIS', label: 'MIS', word: 'Intraday' },
] as const

const EQUITY_PRODUCT_TYPES = [
  { value: 'CNC', label: 'CNC', word: 'Delivery' },
  { value: 'MIS', label: 'MIS', word: 'Intraday' },
] as const

/** A note under a field: lot size, tick size. */
const NOTE = 'text-xs leading-4 text-text-3 whitespace-nowrap'

/** 36 in the dialog, 44 where a finger does the pointing. */
const CONTROL_HEIGHT = 'h-11 md:h-9'

/**
 * Radix Select sets its height through data-size, which a plain height class
 * cannot outrank.
 */
const SELECT_HEIGHT = 'data-[size=default]:h-11 md:data-[size=default]:h-9'

/**
 * A finger's 44 for each row of the ticket's pickers on a phone; the desk
 * keeps the list's own rows.
 */
const OPTION = 'max-md:min-h-11'

/**
 * The sheet a phone opens the ticket as: the screen's width, standing on its
 * bottom edge, the hairline along its top only and its top corners rounded.
 * It rises from the edge it stands on rather than growing from the middle,
 * and stops short of the top so the band above it stays in sight.
 */
const PHONE_SHEET = [
  'max-md:top-auto max-md:bottom-0 max-md:left-0 max-md:max-h-[calc(100dvh-3rem)] max-md:max-w-none sm:max-md:max-w-none',
  'max-md:translate-x-0 max-md:translate-y-0 max-md:rounded-b-none max-md:border-x-0 max-md:border-b-0',
  'max-md:data-[state=open]:slide-in-from-bottom max-md:data-[state=closed]:slide-out-to-bottom max-md:data-[state=open]:zoom-in-100 max-md:data-[state=closed]:zoom-out-100',
].join(' ')

/**
 * The coin a crypto symbol is counted in: BTC for BTCUSDT, BTCINR and
 * BTC26DEC2698000CE, C98 for C98USDT, 1000SHIB for 1000SHIBUSDFUT. The coin
 * may hold digits, so it ends at the quote currency or at an expiry
 * (26DEC26), not at the first digit. Undefined when neither follows it.
 */
function coinOf(symbol: string): string | undefined {
  return /^([A-Z0-9]+?)(?=USDT|USD|INR|\d{2}[A-Z]{3}\d{2})/.exec(symbol)?.[1]
}

/**
 * What a crypto quantity counts, where the ticket can tell. A fractional lot
 * is a step of the coin on every venue, so the coin is the word. A whole lot
 * is contracts on one venue and coins on another, and the ticket is not told
 * which, so it names neither rather than the wrong one.
 */
function cryptoUnit(symbol: string, lotSize: number): string | undefined {
  return Number.isInteger(lotSize) ? undefined : coinOf(symbol)
}

/**
 * The second half of the Lots toggle: units on an Indian derivative, and on
 * crypto the coin where it is known.
 */
function unitsWord(exchange: string, symbol: string, lotSize: number): string {
  return (exchange === 'CRYPTO' && cryptoUnit(symbol, lotSize)) || 'Units'
}

/**
 * The word after the quantity. Indian cash counts shares and Indian
 * derivatives lots or units. Where the Lots toggle shows, the word is the
 * chosen half's; otherwise crypto counts the coin where that is known.
 */
function quantityUnit(
  exchange: string,
  symbol: string,
  lotSize: number,
  usesLots: boolean,
  mode: 'lots' | 'shares'
): string | undefined {
  if (usesLots) return mode === 'lots' ? 'Lots' : unitsWord(exchange, symbol, lotSize)
  if (exchange === 'CRYPTO') return cryptoUnit(symbol, lotSize)
  return isFnOExchange(exchange) ? 'Units' : 'Shares'
}

/** A labelled field: the micro label (with anything beside it) over its control. */
function Field({
  label,
  htmlFor,
  aside,
  className,
  children,
}: {
  label: string
  htmlFor?: string
  aside?: ReactNode
  className?: string
  children: ReactNode
}) {
  return (
    <div className={cn('flex min-w-0 flex-col gap-2', className)}>
      <div className="flex min-h-4 items-center justify-between gap-2">
        <Label htmlFor={htmlFor} className={MICRO}>
          {label}
        </Label>
        {aside}
      </div>
      {children}
    </div>
  )
}

/**
 * A price box between a minus and a plus that move it one tick. The two are
 * named "-" and "+", while the glyphs are what the eye reads.
 *
 * On a phone the three are drawn as one 44 box, the steps on the box's own
 * ground with a hairline between each part, the figure in the middle between
 * the two steps and the currency's sign quiet at the box's left, before the
 * figure, as the dock prints money. Each part keeps its own edge rather than
 * the box drawing one round all three, so every part is the full 44 to a
 * finger.
 */
function PriceStepper({
  id,
  value,
  tickSize,
  currency,
  className,
  onChange,
  onBlur,
  onStep,
}: {
  id: string
  value: number
  tickSize: number
  currency: string
  className?: string
  onChange: (value: number) => void
  onBlur: () => void
  onStep: (direction: 'up' | 'down') => void
}) {
  return (
    <div className={cn('flex items-center gap-1 max-md:gap-0', className)}>
      <Button
        type="button"
        variant="outline"
        size="icon-lg"
        className="size-11 md:size-9 max-md:rounded-r-none max-md:bg-raised"
        onClick={() => onStep('down')}
      >
        <ChromeIcon id="minus" size={16} />
        <span className="sr-only">-</span>
      </Button>
      <div className="relative min-w-0 flex-1">
        <Input
          id={id}
          type="number"
          value={value}
          onChange={(e) => onChange(parseFloat(e.target.value) || 0)}
          onBlur={onBlur}
          className={cn(
            CONTROL_HEIGHT,
            'text-right font-mono max-md:rounded-none max-md:border-x-0 max-md:px-8 max-md:text-center'
          )}
          step={tickSize}
          min={0}
        />
        <span
          aria-hidden="true"
          className="pointer-events-none absolute inset-y-0 left-3 flex items-center text-sm text-text-3 md:hidden"
        >
          {currency}
        </span>
      </div>
      <Button
        type="button"
        variant="outline"
        size="icon-lg"
        className="size-11 md:size-9 max-md:rounded-l-none max-md:bg-raised"
        onClick={() => onStep('up')}
      >
        <ChromeIcon id="plus" size={16} />
        <span className="sr-only">+</span>
      </Button>
    </div>
  )
}

export interface PlaceOrderDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  symbol?: string
  exchange?: string
  action?: 'BUY' | 'SELL'
  quantity?: number
  lotSize?: number
  tickSize?: number
  product?: 'MIS' | 'NRML' | 'CNC'
  priceType?: 'MARKET' | 'LIMIT' | 'SL' | 'SL-M'
  /**
   * Starting limit and trigger prices, for a caller that already has one: a
   * chart row clicked at a price. Left out, a LIMIT or SL ticket fills its
   * price from the live LTP as before.
   */
  price?: number
  triggerPrice?: number
  strategy?: string
  /**
   * Where to send the confirmed order. Left out, it posts through
   * tradingApi.placeOrder as it always has. The chart supplies one so its
   * ticket goes through the terminal's trade feed, which asserts the page's
   * mode against the server before anything is sent; a ticket must not be
   * the one order route that decides on the server's global switch.
   */
  place?: (order: TicketOrder) => Promise<{ orderId: string }>
  /**
   * The element the dialog is portalled into, for a caller that is the
   * fullscreen element: nothing outside it paints, so a dialog on body would
   * open unseen and take focus. Null or absent means body, as before.
   */
  container?: HTMLElement | null
  /**
   * SUDARSHAN (v0.17.0 review L3): Repeat's ticket. A stop whose trigger the last price has
   * already passed gets a line before Place saying it would fill (or trigger) at once. Words only.
   */
  warnPassedTrigger?: boolean
  /**
   * SUDARSHAN M5.20 (N9): the ticket was opened from a position (Stop, Target, Exit part). For a
   * stop-limit, the limit follows the trigger as it is edited (1% past it, at least 50 paise)
   * until the price box is touched, then never again. A prefill only: Place sends what the boxes
   * hold, as it always has.
   */
  fromPosition?: PositionTicket
  /**
   * SUDARSHAN (v0.25.0): what the account holds of this contract and the product the ticket
   * was opened in for it, for a caller with no sheet before the ticket (the chart's Buy and
   * Sell). Words only: Place sends what the boxes hold, as it always has.
   */
  heldNote?: string
  /** SUDARSHAN v0.25.0: with the order as it was sent, for a caller's own words (Holdings). */
  onSuccess?: (orderId: string, order: TicketOrder) => void
  /**
   * SUDARSHAN (v0.23.0 review H1, H2): `outcome` says whether the order may have reached the
   * broker all the same (`unconfirmed`, `unanswered`) or was refused before anything was sent.
   */
  onError?: (error: string, outcome?: TicketFailure) => void
  /** SUDARSHAN (v0.23.0 review H2): Place was pressed and the order is about to be sent, once. */
  onSend?: () => void
}

/** How a Place that did not succeed stands: refused, or possibly at the broker all the same. */
export type TicketFailure = 'refused' | HeldOutcome

/** The confirmed order, in the shape the placeorder endpoint takes. */
export interface TicketOrder {
  symbol: string
  exchange: string
  action: 'BUY' | 'SELL'
  quantity: number
  pricetype: 'MARKET' | 'LIMIT' | 'SL' | 'SL-M'
  product: 'MIS' | 'NRML' | 'CNC'
  price?: number
  trigger_price?: number
}

/**
 * The lot count a starting quantity stands for. The box shows lots on a
 * derivative segment while the order carries units, so the two are derived
 * from one figure here rather than seeded separately: a 150-unit ticket on a
 * 75-lot contract reads 2, not 1.
 */
export function lotsFor(quantity: number | undefined, lotSize: number): number {
  if (quantity === undefined || lotSize <= 0) return 1
  return Math.max(1, Math.round(quantity / lotSize))
}

// SUDARSHAN (v0.13.0 verify N2): the decimals a tick needs, never fewer than two. A currency
// contract's tick is 0.0025; cut to two decimals its price is off the tick again.
export function tickDecimals(tickSize: number): number {
  if (!(tickSize > 0)) return 2
  const fraction = tickSize.toFixed(8).replace(/0+$/, '').split('.')[1] ?? ''
  return Math.max(2, fraction.length)
}

// Tick size validation helpers
export function roundToTick(price: number, tickSize: number): number {
  if (tickSize <= 0) return price
  // Use toFixed to avoid floating point precision issues (e.g., 140.95000000000002)
  return Number((Math.round(price / tickSize) * tickSize).toFixed(tickDecimals(tickSize)))
}

function adjustPrice(price: number, tickSize: number, direction: 'up' | 'down'): number {
  const rounded = roundToTick(price, tickSize)
  const decimals = tickDecimals(tickSize)
  if (direction === 'up') {
    return Number((rounded + tickSize).toFixed(decimals))
  }
  return Math.max(0, Number((rounded - tickSize).toFixed(decimals)))
}

// Check if exchange is F&O/Commodity/Currency (uses NRML/MIS)
// NSE, BSE = Equity → CNC/MIS
// NFO, BFO, CDS, BCD, MCX, NCDEX, NCO = F&O/Currency/Commodity → NRML/MIS
// CRYPTO = crypto derivatives (utils/constants.py): NRML/MIS in lots, no CNC
function isFnOExchange(exchange: string): boolean {
  return ['NFO', 'BFO', 'MCX', 'CDS', 'BCD', 'NCDEX', 'NCO', 'CRYPTO'].includes(exchange)
}

// SUDARSHAN (v0.13.0 review M2): the ticket at phone size and in the D tokens. Presentation
// only: nothing here changes what the ticket sends.
const SIDE_FILL = {
  BUY: 'bg-[color:var(--buy-solid)] text-white hover:bg-[color:var(--buy-solid)] hover:opacity-90',
  SELL: 'bg-[color:var(--sell-solid)] text-white hover:bg-[color:var(--sell-solid)] hover:opacity-90',
} as const
const SIDE_INK = {
  BUY: 'text-[color:var(--buy-solid)]',
  SELL: 'text-[color:var(--sell-solid)]',
} as const
/** A control a thumb can hit: 48 dp. */
const TOUCH = 'h-12 min-w-12'
/** The footer's two buttons: at least 48 dp tall, a long label on two lines inside it. */
const FOOT = 'h-auto min-h-12 whitespace-normal leading-tight'
const STEP = 'size-12 shrink-0 px-0 text-lg'
/** Quantities, grouped the way Display settings ask at every call (Indian unless changed). */
const UNITS = groupedNumber()

/**
 * The order as one line, shown beside the Place button (v0.13.0 review H1): on a phone the body
 * scrolls, so the price can be off screen when the button is pressed. The line never is.
 * "SELL 1 SBIN · LIMIT 803.00 · CNC"; a stop adds its trigger; lots are said with the units.
 *
 * v0.13.0 verify N2: the prices are the ones the order carries, on the tick and with the tick's
 * decimals (803.127 typed reads 803.15, as it is sent), and the exchange is named when it is not
 * the instrument's usual one: BSE for a share, or any pick other than the one the ticket opened on.
 */
export function orderLine(order: {
  action: 'BUY' | 'SELL'
  quantity: number
  lots?: number
  symbol: string
  priceType: 'MARKET' | 'LIMIT' | 'SL' | 'SL-M'
  price: number
  trigger: number
  product: string
  tickSize?: number
  exchange?: string
  /** The exchange the ticket opened on. */
  usualExchange?: string
}): { side: string; rest: string } {
  const type = PRICE_TYPES.find((entry) => entry.value === order.priceType)?.label ?? ''
  const lots =
    order.lots === undefined ? '' : ` (${order.lots} ${order.lots === 1 ? 'lot' : 'lots'})`
  const tick = order.tickSize ?? 0.05
  const said = (value: number) => roundToTick(value, tick).toFixed(tickDecimals(tick))
  const price =
    order.priceType === 'LIMIT' || order.priceType === 'SL' ? ` ${said(order.price)}` : ''
  const trigger =
    order.priceType === 'SL' || order.priceType === 'SL-M' ? `, trigger ${said(order.trigger)}` : ''
  const elsewhere =
    order.exchange !== undefined &&
    order.exchange !== '' &&
    (order.exchange === 'BSE' ||
      (order.usualExchange !== undefined &&
        order.usualExchange !== '' &&
        order.exchange !== order.usualExchange))
  const venue = elsewhere ? ` on ${order.exchange}` : ''
  return {
    side: order.action,
    rest: `${UNITS.format(order.quantity)}${lots} ${order.symbol}${venue} · ${type.toUpperCase()}${price}${trigger} · ${order.product}`,
  }
}

export function PlaceOrderDialog({
  open,
  onOpenChange,
  symbol = '',
  exchange = '',
  action: initialAction = 'BUY',
  quantity: initialQuantity,
  lotSize = 1,
  tickSize = 0.05,
  product: initialProduct = 'NRML',
  priceType: initialPriceType = 'MARKET',
  price: initialPrice,
  triggerPrice: initialTriggerPrice,
  strategy = 'OptionChain',
  place,
  container,
  warnPassedTrigger = false,
  fromPosition,
  heldNote,
  onSuccess,
  onError,
  onSend,
}: PlaceOrderDialogProps) {
  const { apiKey } = useAuthStore()
<<<<<<< ours
  // SUDARSHAN B5: Analyze mode's funds are the sandbox's; the margin line says so.
  const sandbox = useThemeStore((state) => state.appMode) === 'analyzer'
  // SUDARSHAN M6.9: the second tap of a double tap on the Add, Buy more or Sell
  // that opened the ticket lands on it (on SELL, at 412x915, after "Buy more").
  const guard = useOpenGuard(open)
||||||| base
=======
  const appMode = useThemeStore((s) => s.appMode)
  const fieldId = useId()
>>>>>>> theirs

  // Form state
  // SUDARSHAN (SCR-P item 7): each number box is its label's, so it has a name to be found and read by.
  const fieldId = useId()
  const [formAction, setFormAction] = useState<'BUY' | 'SELL'>(initialAction)
  const [formQuantity, setFormQuantity] = useState(initialQuantity ?? lotSize)
  const [formPriceType, setFormPriceType] = useState(initialPriceType)
  const [formProduct, setFormProduct] = useState(initialProduct)
  const [formPrice, setFormPrice] = useState(0)
  const [formTriggerPrice, setFormTriggerPrice] = useState(0)
  // SUDARSHAN M5.20 (N9): once the price box is touched, the limit is the trader's own.
  const priceTouched = useRef(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  // SUDARSHAN (v0.13.0 verify N1): the guard against a second Place. State is read as the last
  // render left it, so presses in one task all saw "not submitting" and each sent an order.
  const sending = useRef(false)
  const [isDepthExpanded, setIsDepthExpanded] = useState(false)
  const [quantityMode, setQuantityMode] = useState<'lots' | 'shares'>('lots')
  const [lotMultiplier, setLotMultiplier] = useState(1)

  // Equity trades on either cash exchange. The caller supplies the starting
  // exchange; for NSE/BSE the user may switch, since the same scrip is listed
  // on both. Everything else is contract-specific and stays fixed.
  const [formExchange, setFormExchange] = useState(exchange)
  const exchange_ = formExchange || exchange
  const isEquityExchange = exchange_ === 'NSE' || exchange_ === 'BSE'

  // Get available product types based on exchange
  const productTypes = isFnOExchange(exchange_) ? FNO_PRODUCT_TYPES : EQUITY_PRODUCT_TYPES

  // Lots are a derivatives concept. Cash equity has no lot size worth showing.
  const usesLots = isFnOExchange(exchange_) && lotSize > 1

  // Centralized live quote + depth with REST fallback (like useLivePrice for Holdings/Positions)
  // SUDARSHAN: one REST snapshot when the ticket opens, then ticks; no polling while open.
  const {
    data: liveData,
    isLoading: isLoadingQuotes,
    isConnected,
    feed: quoteFeed,
    calendar: quoteCalendar,
  } = useLiveQuote(symbol, exchange_, {
    enabled: open && !!symbol && !!exchange_,
    mode: 'Depth',
    useQuotesFallback: true,
    useDepthFallback: true,
  })

  // Reset the form when the dialog opens, or when its values change while it
  // is open. Done during render rather than in an effect, so the dialog never
  // shows the previous order's figures for a frame.
  const formInputs = {
    open,
    initialAction,
    initialQuantity,
    lotSize,
    initialPriceType,
    initialProduct,
    initialPrice,
    initialTriggerPrice,
    exchange,
  }
  // Null until the first render, so a dialog mounted already open is reset too:
  // its initial state is not checked against the exchange. Compared with
  // Object.is, as effect dependencies are, so a NaN price counts as unchanged
  // instead of resetting the form on every render.
  const [seenInputs, setSeenInputs] = useState<typeof formInputs | null>(null)
  if (
    seenInputs === null ||
    (Object.keys(formInputs) as Array<keyof typeof formInputs>).some(
      (key) => !Object.is(formInputs[key], seenInputs[key])
    )
  ) {
    setSeenInputs(formInputs)
    if (open) {
      setFormAction(initialAction)
      setFormQuantity(initialQuantity ?? lotSize)
      setFormPriceType(initialPriceType)
      // Set default product based on exchange, validate initialProduct is valid for exchange
      const isFnO = isFnOExchange(exchange)
      const defaultProduct = isFnO ? 'NRML' : 'CNC'
      // Validate product: CNC not valid for F&O, NRML not valid for equity
      const validProducts = isFnO ? ['NRML', 'MIS'] : ['CNC', 'MIS']
      const productToUse =
        initialProduct && validProducts.includes(initialProduct) ? initialProduct : defaultProduct
      setFormProduct(productToUse)
      // A supplied price survives the LTP fill below, which only writes over 0.
      setFormPrice(initialPrice ?? 0)
      setFormTriggerPrice(initialTriggerPrice ?? 0)
      priceTouched.current = false
      setIsDepthExpanded(false)
      // Cash equity has no lots, so the quantity box must show the real share
      // count. Defaulting to 'lots' here displayed lotMultiplier (1) while
      // formQuantity held the actual size -- opening Exit on a 70-share holding
      // showed "1" in the box and would have placed 70.
      setQuantityMode(isFnOExchange(exchange) && lotSize > 1 ? 'lots' : 'shares')
      // Derived from the same figure as formQuantity above, so the Lots box
      // and the order it places agree: the chart's ticket arrives in units
      // for however many lots its pane asked for, and a box reading 1 over
      // an order of 150 is the mistake the ticket exists to prevent.
      setLotMultiplier(lotsFor(initialQuantity, lotSize))
      setFormExchange(exchange)
    }
  }

  // Use data from centralized hook
  const mergedData = {
    ltp: liveData.ltp,
    close: liveData.close,
    change: liveData.change,
    change_percent: liveData.changePercent,
    bidPrice: liveData.bidPrice,
    askPrice: liveData.askPrice,
    bidSize: liveData.bidSize,
    askSize: liveData.askSize,
    depth: liveData.depth,
  }

  const displayChange = mergedData.change
  const displayChangePercent = mergedData.change_percent

<<<<<<< ours
  // Set price to LTP when switching to LIMIT and LTP is available
  useEffect(() => {
    if (formPriceType !== 'MARKET' && mergedData.ltp && formPrice === 0) {
      // SUDARSHAN (v0.13.0 phone fix): decided on the price as it stands, not as this render saw
      // it. A ticket that opens with a price ("Buy at 803.00") while the last price is already
      // known ran this in the same pass as the reset above, and the last price replaced the
      // price that was asked for.
      const ltp = mergedData.ltp
      setFormPrice((current) => (current === 0 ? roundToTick(ltp, tickSize) : current))
    }
  }, [formPriceType, mergedData.ltp, formPrice, tickSize])
||||||| base
  // Set price to LTP when switching to LIMIT and LTP is available
  useEffect(() => {
    if (formPriceType !== 'MARKET' && mergedData.ltp && formPrice === 0) {
      setFormPrice(roundToTick(mergedData.ltp, tickSize))
    }
  }, [formPriceType, mergedData.ltp, formPrice, tickSize])
=======
  // Set price to LTP when switching to LIMIT and LTP is available. During
  // render, so the box never shows 0 first; it settles at once because the
  // price it writes is never 0.
  const ltpPrice = mergedData.ltp ? roundToTick(mergedData.ltp, tickSize) : 0
  if (formPriceType !== 'MARKET' && formPrice === 0 && ltpPrice !== 0) setFormPrice(ltpPrice)
>>>>>>> theirs

  // Validation - determine which price fields are needed:
  // LIMIT: price only
  // SL-M (Stop Loss Market): trigger price only
  // SL (Stop Loss Limit): both price and trigger price
  const needsPrice = formPriceType === 'LIMIT' || formPriceType === 'SL'
  const needsTrigger = formPriceType === 'SL-M' || formPriceType === 'SL'

  const isValid = useCallback(() => {
    if (!symbol || !exchange_) return false
    // A caller's own route (the chart's trade feed) carries its own key, so
    // only the bare API post needs the one in the auth store.
    if (!place && !apiKey) return false
    if (formQuantity <= 0) return false
    if (needsPrice && formPrice <= 0) return false
    if (needsTrigger && formTriggerPrice <= 0) return false
    return true
  }, [
    symbol,
    exchange_,
    place,
    apiKey,
    formQuantity,
    needsPrice,
    formPrice,
    needsTrigger,
    formTriggerPrice,
  ])

  // Submit order
  const handleSubmit = async () => {
    if (!isValid()) {
      showToast.error('Please fill all required fields')
      return
    }

    if (!place && !apiKey) {
      showToast.error('API key not found. Please set up your API key.')
      onError?.('API key not found')
      return
    }

    // SUDARSHAN (v0.13.0 verify N1): claimed before anything awaits; one order however it is pressed.
    if (sending.current) return
    sending.current = true
    setIsSubmitting(true)
    onSend?.()
    // Price types are now directly mapped to API values
    // Backend accepts: MARKET, LIMIT, SL (Stop Loss Limit), SL-M (Stop Loss Market)
    const apiPriceType = formPriceType as 'MARKET' | 'LIMIT' | 'SL' | 'SL-M'

    // SUDARSHAN v0.25.0: built before the call, so a refusal's toast can name what was refused.
    const order: TicketOrder = {
      exchange: exchange_,
      symbol,
      action: formAction,
      quantity: formQuantity,
      pricetype: apiPriceType,
      product: formProduct,
      // SUDARSHAN (v0.13.0 verify N2): on the tick, as the box's blur leaves it and as the line
      // beside Place says it. A press that never blurred the box sent the price as typed.
      ...(needsPrice && { price: roundToTick(formPrice, tickSize) }),
      ...(needsTrigger && { trigger_price: roundToTick(formTriggerPrice, tickSize) }),
    }
    try {
      // A caller's own route (the chart's trade feed, which checks the mode
      // before it posts) takes the order whole and reports by throwing.
      if (place) {
        const placed = await place(order)
        onSuccess?.(placed.orderId, order)
        onOpenChange(false)
        return
      }

      if (!apiKey) throw new Error('API key not found. Please set up your API key.')
      const response = await tradingApi.placeOrder({ apikey: apiKey, strategy, ...order })

      // Response structure: { status: "success", orderid: "..." } or { status: "error", message: "..." }
      // Note: orderid is at root level, not in data field
      const orderid = (response as unknown as { orderid?: string }).orderid
      if (response.status === 'success' && orderid) {
        // Toast is shown by useSocket when WebSocket receives order update
        onSuccess?.(orderid, order)
        onOpenChange(false)
      } else {
        // SUDARSHAN (v0.23.0 review H1): a 2xx that is not the app's own answer, or one it marks
        // not confirmed, may have reached the broker: said so, never as a failure.
        const held = answeredHeld(response)
        // SUDARSHAN v0.25.0: said once in Analyze mode, never with an error code.
        const errorMsg = sayTicketFailure(order, held ?? 'refused', response.message, sandbox)
        onError?.(errorMsg, held ?? 'refused')
      }
    } catch (err: unknown) {
      // SUDARSHAN (v0.23.0 review H1, L8): no answer, or an answer the app could not confirm, is
      // said as "not confirmed" in a sentence, never in the failure's own words ("timeout exceeded").
      // v0.25.0: a refusal's reason without an error code, and said once in Analyze mode, where
      // the sandbox says it too (sudarshan/ticket/ticketFailure.ts).
      const failure = ticketFailure(err)
      const errorMsg = sayTicketFailure(order, failure, ticketRefusalReason(err), sandbox)
      onError?.(errorMsg, failure)
    } finally {
      sending.current = false
      setIsSubmitting(false)
    }
  }

  // SUDARSHAN M5.20 (N9): the price box, by hand; and the trigger box, which takes a
  // position's stop-limit's limit with it until then. Neither sends anything.
  const changePrice = (next: number) => {
    priceTouched.current = true
    setFormPrice(next)
  }
  const changeTrigger = (next: number) => {
    setFormTriggerPrice(next)
    if (
      fromPosition?.limitFollowsTrigger &&
      formPriceType === 'SL' &&
      !priceTouched.current &&
      next > 0
    ) {
      setFormPrice(stopLimitFor(next, formAction, tickSize))
    }
  }

  // Quantity change handler
  const handleQuantityChange = (value: string) => {
    const num = parseInt(value, 10) || 0
    if (quantityMode === 'lots') {
      // In lots mode, multiply by lot size
      setFormQuantity(num * lotSize)
      setLotMultiplier(num)
    } else {
      // In shares mode, ensure it's a multiple of lot size
      const roundedQty = Math.max(lotSize, Math.round(num / lotSize) * lotSize)
      setFormQuantity(roundedQty)
      setLotMultiplier(roundedQty / lotSize)
    }
  }

  // SUDARSHAN M5.11 N17.4: a step changes the box and the order together, as typing does.
  const stepQuantity = (step: 1 | -1) => {
    const next = steppedQuantity(formQuantity, lotSize, step)
    setFormQuantity(next.quantity)
    setLotMultiplier(next.lots)
  }

  // Get display quantity based on mode
  const displayQuantity = quantityMode === 'lots' ? lotMultiplier : formQuantity

  // SUDARSHAN B4: the size the risk allows, in units, into the quantity box.
  const fillQuantity = (units: number) => {
    setFormQuantity(units)
    setLotMultiplier(Math.max(1, Math.round(units / lotSize)))
  }

  // Determine if we're still loading initial data
  const isLoading = isLoadingQuotes && !mergedData.ltp && !isConnected

<<<<<<< ours
  const line = orderLine({
    action: formAction,
    quantity: formQuantity,
    lots: usesLots ? lotMultiplier : undefined,
    symbol,
    priceType: formPriceType,
    price: formPrice,
    trigger: formTriggerPrice,
    product: formProduct,
    tickSize,
    exchange: exchange_,
    usualExchange: exchange,
  })
  // SUDARSHAN (v0.17.0 review L3): from the fields as they stand, so it follows an edit or a tick;
  // in the words of where the order goes, the sandbox or Upstox (v0.18.0 verification V3).
  const passed = warnPassedTrigger
    ? passedTriggerText(
        {
          action: formAction,
          priceType: formPriceType,
          trigger: formTriggerPrice,
          price: formPrice,
          ltp: mergedData.ltp,
          tickSize,
        },
        sandbox
      )
    : null
  // SUDARSHAN M5.20 (N9.2): from the boxes as they stand, against the position's average.
  const closes = fromPosition
    ? outcomeText(fromPosition, {
        action: formAction,
        priceType: formPriceType,
        price: formPrice,
        trigger: formTriggerPrice,
        quantity: formQuantity,
        ltp: mergedData.ltp,
        tickSize,
      })
    : null
  const described = [
    `${fieldId}-summary`,
    passed ? `${fieldId}-passed` : '',
    closes ? `${fieldId}-outcome` : '',
    heldNote ? `${fieldId}-held` : '',
  ]
    .filter(Boolean)
    .join(' ')

||||||| base
=======
  // Crypto venues have no product types, so the ticket shows no Product
  // picker there; the order carries the product it was opened with.
  const isCrypto = exchange_ === 'CRYPTO'
  const unit = quantityUnit(exchange_, symbol, lotSize, usesLots, quantityMode)
  const currency = currencySign(exchange_, symbol)
  const isBuy = formAction === 'BUY'
  const ids = {
    quantity: `${fieldId}-quantity`,
    unit: `${fieldId}-unit`,
    exchange: `${fieldId}-exchange`,
    priceType: `${fieldId}-price-type`,
    product: `${fieldId}-product`,
    price: `${fieldId}-price`,
    trigger: `${fieldId}-trigger`,
  }

  const sideButton = (side: 'BUY' | 'SELL') => {
    const on = formAction === side
    return (
      <Button
        type="button"
        variant={on ? (side === 'BUY' ? 'buy' : 'sell') : 'outline'}
        size="lg"
        aria-pressed={on}
        className={cn(CONTROL_HEIGHT, 'flex-1 font-mono text-sm', !on && 'text-text-2')}
        onClick={() => setFormAction(side)}
      >
        {side}
      </Button>
    )
  }

  // The Lots / Units switch sits on the overlay, so the chosen half is the
  // lighter of the two grounds in every look.
  const modeButton = (mode: 'lots' | 'shares', label: string) => (
    <button
      type="button"
      aria-pressed={quantityMode === mode}
      onClick={() => setQuantityMode(mode)}
      className={cn(
        'relative inline-flex items-center rounded-sm border px-[7px] text-xs font-medium transition-colors duration-120 motion-reduce:transition-none',
        // A finger needs 44: the half draws 28 on a phone, at least 44 wide,
        // and its target reaches 8 further above and below its edge. The
        // layer is placed from inside the 1px border, hence 9.
        'after:absolute after:inset-x-0 after:-inset-y-[9px] md:after:content-none max-md:min-w-11 max-md:justify-center',
        'focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring',
        quantityMode === mode
          ? 'border-line bg-surface text-foreground dark:border-line-strong dark:bg-pressed'
          : 'border-transparent text-text-2 hover:text-foreground'
      )}
    >
      {label}
    </button>
  )

  // The tick size note sits under the box on the desk and at the label's
  // right on a phone, where the sheet has the width beside the label and not
  // the height under the box. One note placed by the grid, so it reads once.
  const priceField = (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-2 gap-y-2">
      <Label htmlFor={ids.price} className={cn(MICRO, 'col-start-1 row-start-1')}>
        Price
      </Label>
      <PriceStepper
        id={ids.price}
        value={formPrice}
        tickSize={tickSize}
        currency={currency}
        className="col-span-2 row-start-2"
        onChange={setFormPrice}
        onBlur={() => setFormPrice(roundToTick(formPrice, tickSize))}
        onStep={(direction) => setFormPrice(adjustPrice(formPrice, tickSize, direction))}
      />
      <p
        className={cn(
          NOTE,
          'col-start-2 row-start-1 justify-self-end md:col-span-2 md:col-start-1 md:row-start-3 md:-mt-1 md:justify-self-start'
        )}
      >
        Tick size: <span className="font-mono text-text-2">{tickSize}</span>
      </p>
    </div>
  )

  const triggerField = (
    <Field label="Trigger Price" htmlFor={ids.trigger}>
      <PriceStepper
        id={ids.trigger}
        value={formTriggerPrice}
        tickSize={tickSize}
        currency={currency}
        onChange={setFormTriggerPrice}
        onBlur={() => setFormTriggerPrice(roundToTick(formTriggerPrice, tickSize))}
        onStep={(direction) =>
          setFormTriggerPrice(adjustPrice(formTriggerPrice, tickSize, direction))
        }
      />
    </Field>
  )

>>>>>>> theirs
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
<<<<<<< ours
        {...guard.handlers}
        data-settling={guard.settling || undefined}
        // SUDARSHAN: on a short window the body scrolls inside the viewport and the title and
        // the Place / Cancel buttons stay in reach (the dialog is a three-row grid).
        className="sm:max-w-[420px] max-h-[calc(100dvh-1rem)] grid-rows-[auto_minmax(0,1fr)_auto] gap-3 overflow-hidden p-4"
||||||| base
        className="sm:max-w-[420px]"
=======
        className={cn(
          'flex max-h-[calc(100dvh-2rem)] flex-col gap-0 overflow-hidden p-0 sm:max-w-[420px]',
          PHONE_SHEET
        )}
>>>>>>> theirs
        aria-describedby={undefined}
        container={container}
        showCloseButton={false}
      >
<<<<<<< ours
        <DialogHeader>
          {/* M20.2 (v0.16.0 phone review H2): the symbol wraps under the side when the title
              has no room for it (Larger text at 320 px read "SELL S..."); it is never cut.
              v0.17.0 verification V5: below 360 px with Larger text the lead is read, not shown
              (`sd-ticket-lead`, theme.css), so the side and the symbol share one line.
              v0.17.0 phone review L5: a long contract symbol breaks only between its parts. */}
          <DialogTitle className="flex flex-wrap items-center gap-x-2 gap-y-0.5 pr-10 text-left">
            <span className="sd-ticket-lead">Place Order -</span>
            <span className={SIDE_INK[formAction]}>{formAction}</span>
            {/* SUDARSHAN M20.2 N17.4: "NIFTY 25,900 CE · 8 Dec" over its code; a share as before. */}
            <TicketTitleSymbol symbol={symbol} exchange={exchange} />
||||||| base
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <span>Place Order -</span>
            <span className={formAction === 'BUY' ? 'text-green-500' : 'text-red-500'}>
              {formAction}
            </span>
            <span className="text-muted-foreground font-normal text-sm truncate">{symbol}</span>
=======
        {/* The side rule: the whole ticket takes the side's colour. In
            Analyzer it is hatched, as every draft surface is. */}
        <div
          aria-hidden="true"
          className={cn(
            'h-1 shrink-0',
            isBuy
              ? 'bg-buy [.analyzer_&]:bg-[repeating-linear-gradient(135deg,var(--buy)_0_1.5px,var(--buy-soft)_1.5px_6px)]'
              : 'bg-sell [.analyzer_&]:bg-[repeating-linear-gradient(135deg,var(--sell)_0_1.5px,var(--sell-soft)_1.5px_6px)]'
          )}
        />
        {/* The phone sheet's grabber, as the app's other phone sheets draw
            it, in its own row so a title that wraps never runs into it. */}
        <span
          aria-hidden="true"
          className="mx-auto mt-1 h-1 w-9 shrink-0 rounded-full bg-line-strong md:hidden"
        />

        <DialogHeader className="shrink-0 flex-row items-center justify-between gap-3 pt-4 pr-4 pb-3 pl-5 max-md:pt-0 max-md:pr-1.5 max-md:pb-0 max-md:pl-4">
          {/* A long option symbol wraps to its own line rather than losing its strike. */}
          <DialogTitle className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-2 leading-6">
            <span className="shrink-0 whitespace-nowrap">Place Order -</span>
            <span
              className={cn(
                'shrink-0 font-mono font-medium whitespace-nowrap',
                isBuy ? 'text-buy' : 'text-sell'
              )}
            >
              {formAction}
            </span>
            <span className="min-w-0 max-w-full truncate font-mono text-sm leading-5 font-normal text-text-3">
              {symbol}
            </span>
>>>>>>> theirs
          </DialogTitle>
          <span className={cn(MODE_PLATE, 'h-5 px-1.5')}>
            {appMode === 'live' ? 'Live' : 'Analyze'}
          </span>
          <DialogClose asChild>
            <CloseButton />
          </DialogClose>
        </DialogHeader>
        {/* SUDARSHAN (review M2): the close button at 48 dp, over the title row's corner. */}
        <DialogClose
          aria-label="Close"
          className="absolute top-0 right-0 flex size-12 items-center justify-center rounded-md text-[color:var(--text-secondary)] outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <X className="size-5" aria-hidden="true" />
        </DialogClose>

<<<<<<< ours
        {/* M20.2 (test day V5): below 360 px with Larger text its top padding goes (`sd-ticket-body`). */}
        <div
          data-testid="ticket-body"
          className="sd-ticket-body space-y-3 py-1 min-h-0 overflow-y-auto"
        >
          {/* SUDARSHAN M20.7: the kill switch's line; it disables nothing (a Buy can close a short). */}
          <KillSwitchNote />
          {/* Quote Header - merged WebSocket + REST data */}
          <QuoteHeader
            exchange={exchange_}
            ltp={mergedData.ltp}
            prevClose={mergedData.close}
            change={displayChange}
            changePercent={displayChangePercent}
            bidPrice={mergedData.bidPrice}
            askPrice={mergedData.askPrice}
            bidSize={mergedData.bidSize}
            askSize={mergedData.askSize}
            isLoading={isLoading}
          />
          {/* SUDARSHAN: never old numbers that look current. */}
          {!isLoading && mergedData.ltp !== undefined && quoteFeed && quoteCalendar && (
            <QuoteStatus
              exchange={exchange_}
              symbol={symbol}
              feed={quoteFeed}
              calendar={quoteCalendar}
              className="-mt-2"
            />
          )}

          {/* SUDARSHAN (review H1): side, quantity, price type, product, price and trigger come
              first, in that order, so a phone held upright shows them without scrolling. Size by
              risk, the exchange and the depth follow. */}
||||||| base
        <div className="space-y-4 py-2">
          {/* Quote Header - merged WebSocket + REST data */}
          <QuoteHeader
            exchange={exchange_}
            ltp={mergedData.ltp}
            prevClose={mergedData.close}
            change={displayChange}
            changePercent={displayChangePercent}
            bidPrice={mergedData.bidPrice}
            askPrice={mergedData.askPrice}
            bidSize={mergedData.bidSize}
            askSize={mergedData.askSize}
            isLoading={isLoading}
          />

          {/* Market Depth Panel - only from WebSocket */}
          <MarketDepthPanel
            depth={mergedData.depth}
            isExpanded={isDepthExpanded}
            onToggle={() => setIsDepthExpanded(!isDepthExpanded)}
            maxLevels={5}
          />

=======
        <div className="flex min-h-0 flex-col gap-4 overflow-y-auto px-5 pb-5 max-md:px-4">
          {/* Quote and depth - merged WebSocket + REST data */}
          <div className="flex flex-col gap-2">
            <QuoteHeader
              symbol={symbol}
              exchange={exchange_}
              ltp={mergedData.ltp}
              prevClose={mergedData.close}
              change={displayChange}
              changePercent={displayChangePercent}
              bidPrice={mergedData.bidPrice}
              askPrice={mergedData.askPrice}
              bidSize={mergedData.bidSize}
              askSize={mergedData.askSize}
              isLoading={isLoading}
              currency={currency}
            />

            {/* Market Depth Panel - only from WebSocket */}
            <MarketDepthPanel
              depth={mergedData.depth}
              isExpanded={isDepthExpanded}
              onToggle={() => setIsDepthExpanded(!isDepthExpanded)}
              maxLevels={5}
            />
          </div>

>>>>>>> theirs
          {/* Action Toggle */}
<<<<<<< ours
          <div className="space-y-1">
            <Label id={`${fieldId}-action`} className="text-xs">
              Action
            </Label>
            {/* biome-ignore lint/a11y/useSemanticElements: a pressed pair under its label, not a fieldset */}
            <div role="group" aria-labelledby={`${fieldId}-action`} className="flex gap-2">
              {(['BUY', 'SELL'] as const).map((side) => (
                <Button
                  key={side}
                  type="button"
                  variant={formAction === side ? 'default' : 'outline'}
                  aria-pressed={formAction === side}
                  className={cn(
                    'flex-1 font-bold tracking-wide',
                    TOUCH,
                    formAction === side && SIDE_FILL[side]
                  )}
                  onClick={() => setFormAction(side)}
                >
                  {side}
                </Button>
              ))}
||||||| base
          <div className="space-y-2">
            <Label className="text-xs">Action</Label>
            <div className="flex gap-2">
              <Button
                type="button"
                variant={formAction === 'BUY' ? 'default' : 'outline'}
                className={cn('flex-1', formAction === 'BUY' && 'bg-green-600 hover:bg-green-700')}
                onClick={() => setFormAction('BUY')}
              >
                BUY
              </Button>
              <Button
                type="button"
                variant={formAction === 'SELL' ? 'default' : 'outline'}
                className={cn('flex-1', formAction === 'SELL' && 'bg-red-600 hover:bg-red-700')}
                onClick={() => setFormAction('SELL')}
              >
                SELL
              </Button>
=======
          <Field label="Action">
            <div className="flex gap-2">
              {sideButton('BUY')}
              {sideButton('SELL')}
>>>>>>> theirs
            </div>
<<<<<<< ours
          </div>

          {/* Quantity with Mode Toggle */}
          {/* M20.2 (v0.16.0 phone review H2): with Larger text the label row read "Total qty:
              6" for 65 and the Shares button was cut by the ticket's edge. The row wraps, each
              figure whole, and the box gives way to the Lots and Shares pair, never the pair. */}
          <div className="space-y-1">
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-0.5">
              <Label htmlFor={`${fieldId}-quantity`} className="text-xs">
                Quantity
              </Label>
              {usesLots && (
                <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-muted-foreground">
                  <span className="whitespace-nowrap">Lot size: {lotSize}</span>
                  <span className="whitespace-nowrap">Total qty: {UNITS.format(formQuantity)}</span>
                </div>
              )}
            </div>
            {/* SUDARSHAN M5.11 N17.4: the box between its minus and plus; where the row is too
                narrow for the Lots and Shares pair beside them, the pair goes under. */}
            <div className="flex flex-wrap gap-2">
              <QuantitySteps
                unit={usesLots ? 'lot' : isEquityExchange ? 'share' : 'unit'}
                onStep={stepQuantity}
              >
                <Input
                  id={`${fieldId}-quantity`}
                  type="number"
                  inputMode="numeric"
                  value={displayQuantity}
                  onChange={(e) => handleQuantityChange(e.target.value)}
                  min={1}
                  className="h-12 min-w-0 flex-1"
                />
              </QuantitySteps>
              {/* Cash equity trades in shares - there is no lot. Showing a
                  Lots/Shares toggle and "Lot size: 1" on NSE/BSE is noise that
                  implies a concept the segment does not have. */}
              {usesLots && (
                // biome-ignore lint/a11y/useSemanticElements: a pressed pair, not a form fieldset
                <div role="group" aria-label="Quantity in" className="flex shrink-0 gap-1">
                  {(['lots', 'shares'] as const).map((mode) => (
                    <button
                      key={mode}
                      type="button"
                      aria-pressed={quantityMode === mode}
                      onClick={() => setQuantityMode(mode)}
                      className={cn(
                        'rounded-md border px-3 text-sm font-medium',
                        TOUCH,
                        quantityMode === mode
                          ? 'border-primary bg-primary text-primary-foreground'
                          : 'border-input bg-transparent text-[color:var(--text-secondary)]'
                      )}
                    >
                      {mode === 'lots' ? 'Lots' : 'Shares'}
                    </button>
                  ))}
||||||| base
          </div>

          {/* Quantity with Mode Toggle */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <Label className="text-xs">Quantity</Label>
              {/* Cash equity trades in shares - there is no lot. Showing a
                  Lots/Shares toggle and "Lot size: 1" on NSE/BSE is noise that
                  implies a concept the segment does not have. */}
              {usesLots && (
                <div className="flex gap-1">
                  <button
                    type="button"
                    onClick={() => setQuantityMode('lots')}
                    className={cn(
                      'px-2 py-0.5 text-[10px] rounded',
                      quantityMode === 'lots'
                        ? 'bg-primary text-primary-foreground'
                        : 'bg-muted text-muted-foreground hover:bg-muted/80'
                    )}
                  >
                    Lots
                  </button>
                  <button
                    type="button"
                    onClick={() => setQuantityMode('shares')}
                    className={cn(
                      'px-2 py-0.5 text-[10px] rounded',
                      quantityMode === 'shares'
                        ? 'bg-primary text-primary-foreground'
                        : 'bg-muted text-muted-foreground hover:bg-muted/80'
                    )}
                  >
                    Shares
                  </button>
=======
          </Field>

          {/* Quantity, with the exchange beside it on cash equity */}
          <div className="flex gap-3">
            <Field
              label="Quantity"
              htmlFor={ids.quantity}
              className="flex-1"
              aside={
                // Cash equity trades in shares - there is no lot. Showing a
                // Lots/Units toggle and "Lot size: 1" on NSE/BSE is noise that
                // implies a concept the segment does not have.
                usesLots && (
                  <div className="flex h-8 gap-0.5 rounded-md bg-raised p-0.5 md:h-6 dark:bg-surface">
                    {modeButton('lots', 'Lots')}
                    {modeButton('shares', unitsWord(exchange_, symbol, lotSize))}
                  </div>
                )
              }
            >
              <div className="flex flex-col gap-1">
                <div className="relative">
                  {/* The figure sits at the right with its unit after it, as
                      "250 Shares". The padding is the unit's own width, so the
                      browser's spinner sits between the two and never under
                      the word. The unit describes the box to a screen reader. */}
                  <Input
                    id={ids.quantity}
                    type="number"
                    value={displayQuantity}
                    onChange={(e) => handleQuantityChange(e.target.value)}
                    min={1}
                    aria-describedby={unit ? ids.unit : undefined}
                    className={cn(CONTROL_HEIGHT, 'text-right font-mono')}
                    style={unit ? { paddingRight: `calc(${unit.length}ch + 1rem)` } : undefined}
                  />
                  {unit && (
                    <span
                      id={ids.unit}
                      className="pointer-events-none absolute inset-y-0 right-3 flex items-center font-mono text-base text-text-3 md:text-sm"
                    >
                      {unit}
                    </span>
                  )}
>>>>>>> theirs
                </div>
<<<<<<< ours
              )}
            </div>
||||||| base
              )}
            </div>
            <Input
              type="number"
              value={displayQuantity}
              onChange={(e) => handleQuantityChange(e.target.value)}
              min={1}
            />
            {usesLots && (
              <div className="flex justify-between text-[10px] text-muted-foreground">
                <span>Lot size: {lotSize}</span>
                <span>Total qty: {formQuantity}</span>
              </div>
            )}
=======
                {usesLots && (
                  <div className="flex justify-between gap-2 tabular-nums">
                    <span className={NOTE}>
                      Lot size: <span className="font-mono text-text-2">{lotSize}</span>
                    </span>
                    {/* One element of plain text: the figure cannot take its
                        own span here without splitting the line. */}
                    <span className={NOTE}>Total qty: {formQuantity}</span>
                  </div>
                )}
              </div>
            </Field>

            {/* Exchange, for cash equity only. The same scrip is listed on both
                NSE and BSE, so the user picks where to route. Derivatives are
                contract-specific and stay on the exchange they came from. */}
            {isEquityExchange && (
              <Field label="Exchange" htmlFor={ids.exchange} className="w-28 shrink-0">
                <Select value={exchange_} onValueChange={setFormExchange}>
                  <SelectTrigger id={ids.exchange} className={cn(SELECT_HEIGHT, 'font-mono')}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="NSE" className={cn(OPTION, 'font-mono')}>
                      NSE
                    </SelectItem>
                    <SelectItem value="BSE" className={cn(OPTION, 'font-mono')}>
                      BSE
                    </SelectItem>
                  </SelectContent>
                </Select>
              </Field>
            )}
>>>>>>> theirs
          </div>

          {/* Price Type and Product in row */}
<<<<<<< ours
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <Label id={`${fieldId}-pricetype`} className="text-xs">
                Price Type
              </Label>
||||||| base
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-2">
              <Label className="text-xs">Price Type</Label>
=======
          {/* Side by side from the small breakpoint; a phone stacks them, or
              "NRML · Overnight" loses its word to the chevron. */}
          <div className={cn('grid grid-cols-1 gap-3', !isCrypto && 'sm:grid-cols-2')}>
            <Field label="Price Type" htmlFor={ids.priceType}>
>>>>>>> theirs
              <Select
                value={formPriceType}
                onValueChange={(v) => setFormPriceType(v as typeof formPriceType)}
              >
<<<<<<< ours
                <SelectTrigger
                  aria-labelledby={`${fieldId}-pricetype`}
                  className="data-[size=default]:h-12"
                >
||||||| base
                <SelectTrigger>
=======
                <SelectTrigger id={ids.priceType} className={SELECT_HEIGHT}>
>>>>>>> theirs
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {PRICE_TYPES.map((pt) => (
<<<<<<< ours
                    <SelectItem key={pt.value} value={pt.value} className="min-h-12">
                      {pt.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label id={`${fieldId}-product`} className="text-xs">
                Product
              </Label>
              <Select
                value={formProduct}
                onValueChange={(v) => setFormProduct(v as typeof formProduct)}
              >
                <SelectTrigger
                  aria-labelledby={`${fieldId}-product`}
                  className="data-[size=default]:h-12"
                >
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {productTypes.map((pt) => (
                    <SelectItem key={pt.value} value={pt.value} className="min-h-12">
||||||| base
                    <SelectItem key={pt.value} value={pt.value}>
                      {pt.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label className="text-xs">Product</Label>
              <Select
                value={formProduct}
                onValueChange={(v) => setFormProduct(v as typeof formProduct)}
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {productTypes.map((pt) => (
                    <SelectItem key={pt.value} value={pt.value}>
=======
                    <SelectItem key={pt.value} value={pt.value} className={OPTION}>
>>>>>>> theirs
                      {pt.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
<<<<<<< ours
            </div>
          </div>

          {/* Price Input (conditional) */}
          {needsPrice && (
            <div className="space-y-1">
              <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-0.5">
                <Label htmlFor={`${fieldId}-price`} className="text-xs">
                  Price
                </Label>
                <span className="whitespace-nowrap text-xs text-muted-foreground">
                  Tick size: {tickSize}
                </span>
              </div>
              <div className="flex gap-2">
                <Button
                  type="button"
                  variant="outline"
                  className={STEP}
                  aria-label="Lower the price by one tick"
                  onClick={() => changePrice(adjustPrice(formPrice, tickSize, 'down'))}
||||||| base
            </div>
          </div>

          {/* Price Input (conditional) */}
          {needsPrice && (
            <div className="space-y-2">
              <Label className="text-xs">Price</Label>
              <div className="flex gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="px-2"
                  onClick={() => setFormPrice(adjustPrice(formPrice, tickSize, 'down'))}
=======
            </Field>
            {!isCrypto && (
              <Field label="Product" htmlFor={ids.product}>
                <Select
                  value={formProduct}
                  onValueChange={(v) => setFormProduct(v as typeof formProduct)}
>>>>>>> theirs
                >
<<<<<<< ours
                  -
                </Button>
                <Input
                  id={`${fieldId}-price`}
                  type="number"
                  inputMode="decimal"
                  value={formPrice}
                  onChange={(e) => changePrice(parseFloat(e.target.value) || 0)}
                  onBlur={() => setFormPrice(roundToTick(formPrice, tickSize))}
                  className="h-12 flex-1 text-center"
                  step={tickSize}
                  min={0}
                />
                <Button
                  type="button"
                  variant="outline"
                  className={STEP}
                  aria-label="Raise the price by one tick"
                  onClick={() => changePrice(adjustPrice(formPrice, tickSize, 'up'))}
                >
                  +
                </Button>
              </div>
            </div>
          )}
||||||| base
                  -
                </Button>
                <Input
                  type="number"
                  value={formPrice}
                  onChange={(e) => setFormPrice(parseFloat(e.target.value) || 0)}
                  onBlur={() => setFormPrice(roundToTick(formPrice, tickSize))}
                  className="flex-1 text-center"
                  step={tickSize}
                  min={0}
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="px-2"
                  onClick={() => setFormPrice(adjustPrice(formPrice, tickSize, 'up'))}
                >
                  +
                </Button>
              </div>
              <p className="text-[10px] text-muted-foreground">Tick size: {tickSize}</p>
            </div>
          )}
=======
                  <SelectTrigger id={ids.product} className={SELECT_HEIGHT}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {productTypes.map((pt) => (
                      <SelectItem key={pt.value} value={pt.value} className={OPTION}>
                        <span className="font-mono font-medium">{pt.label}</span>
                        <span className="text-text-3">·</span>
                        <span className="text-text-2">{pt.word}</span>
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </Field>
            )}
          </div>
>>>>>>> theirs

<<<<<<< ours
          {/* Trigger Price Input (conditional) */}
          {needsTrigger && (
            <div className="space-y-1">
              <Label htmlFor={`${fieldId}-trigger`} className="text-xs">
                Trigger Price
              </Label>
              <div className="flex gap-2">
                <Button
                  type="button"
                  variant="outline"
                  className={STEP}
                  aria-label="Lower the trigger price by one tick"
                  onClick={() => changeTrigger(adjustPrice(formTriggerPrice, tickSize, 'down'))}
                >
                  -
                </Button>
                <Input
                  id={`${fieldId}-trigger`}
                  type="number"
                  inputMode="decimal"
                  value={formTriggerPrice}
                  onChange={(e) => changeTrigger(parseFloat(e.target.value) || 0)}
                  onBlur={() => changeTrigger(roundToTick(formTriggerPrice, tickSize))}
                  className="h-12 flex-1 text-center"
                  step={tickSize}
                  min={0}
                />
                <Button
                  type="button"
                  variant="outline"
                  className={STEP}
                  aria-label="Raise the trigger price by one tick"
                  onClick={() => changeTrigger(adjustPrice(formTriggerPrice, tickSize, 'up'))}
                >
                  +
                </Button>
              </div>
||||||| base
          {/* Trigger Price Input (conditional) */}
          {needsTrigger && (
            <div className="space-y-2">
              <Label className="text-xs">Trigger Price</Label>
              <div className="flex gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="px-2"
                  onClick={() =>
                    setFormTriggerPrice(adjustPrice(formTriggerPrice, tickSize, 'down'))
                  }
                >
                  -
                </Button>
                <Input
                  type="number"
                  value={formTriggerPrice}
                  onChange={(e) => setFormTriggerPrice(parseFloat(e.target.value) || 0)}
                  onBlur={() => setFormTriggerPrice(roundToTick(formTriggerPrice, tickSize))}
                  className="flex-1 text-center"
                  step={tickSize}
                  min={0}
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="px-2"
                  onClick={() => setFormTriggerPrice(adjustPrice(formTriggerPrice, tickSize, 'up'))}
                >
                  +
                </Button>
              </div>
=======
          {/* Price and trigger: side by side when the order takes both */}
          {needsPrice && needsTrigger ? (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {priceField}
              {triggerField}
>>>>>>> theirs
            </div>
<<<<<<< ours
          )}

          {/* SUDARSHAN B4 (M5.11): a risk and a stop give whole lots for the quantity box. */}
          <SizeByRisk
            exchange={exchange_}
            side={formAction}
            lotSize={usesLots ? lotSize : 1}
            entry={entryOf({
              priceType: formPriceType,
              price: formPrice,
              trigger: formTriggerPrice,
              ltp: mergedData.ltp,
            })}
            onFill={fillQuantity}
          />

          {/* Exchange, for cash equity only. The same scrip is listed on both
              NSE and BSE, so the user picks where to route. Derivatives are
              contract-specific and stay on the exchange they came from. */}
          {isEquityExchange && (
            <div className="space-y-1">
              <Label id={`${fieldId}-exchange`} className="text-xs">
                Exchange
              </Label>
              <Select value={exchange_} onValueChange={setFormExchange}>
                <SelectTrigger
                  aria-labelledby={`${fieldId}-exchange`}
                  className="data-[size=default]:h-12"
                >
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="NSE" className="min-h-12">
                    NSE
                  </SelectItem>
                  <SelectItem value="BSE" className="min-h-12">
                    BSE
                  </SelectItem>
                </SelectContent>
              </Select>
            </div>
          )}

          {/* Market Depth Panel - only from WebSocket */}
          <MarketDepthPanel
            depth={mergedData.depth}
            isExpanded={isDepthExpanded}
            onToggle={() => setIsDepthExpanded(!isDepthExpanded)}
            maxLevels={5}
          />

          {/* SUDARSHAN B7 (M5.21): a stock contract in its expiry week is settled by delivery. */}
          <SettlementLine symbol={symbol} exchange={exchange_} />

          {/* SUDARSHAN B5 (M5.9): read on open and on change; it never holds the button back. */}
          <MarginLine
            apiKey={apiKey}
            sandbox={sandbox}
            order={{
              symbol,
              exchange: exchange_,
              action: formAction,
              quantity: formQuantity,
              pricetype: formPriceType,
              product: formProduct,
              price: formPrice,
              triggerPrice: formTriggerPrice,
            }}
          />

          {/* SUDARSHAN B6 (M5.10): read on open and on change; a tap shows the parts. */}
          <ChargesLine
            ltp={mergedData.ltp}
            order={{
              symbol,
              exchange: exchange_,
              action: formAction,
              quantity: formQuantity,
              pricetype: formPriceType,
              product: formProduct,
              price: formPrice,
              triggerPrice: formTriggerPrice,
            }}
          />
||||||| base
          )}
=======
          ) : needsPrice ? (
            priceField
          ) : needsTrigger ? (
            triggerField
          ) : null}
>>>>>>> theirs
        </div>

<<<<<<< ours
        {/* SUDARSHAN (v0.17.0 review L3): outside the body, so it is on screen when Place is. */}
        {passed && <PassedTriggerLine id={`${fieldId}-passed`} text={passed} />}
        {/* SUDARSHAN M5.20 (N9.2): beside it, what the order would make or lose from the average. */}
        {closes && <OutcomeLine id={`${fieldId}-outcome`} outcome={closes} />}
        {/* SUDARSHAN (v0.25.0): what is held of the contract, and the product it opened in. */}
        {heldNote && (
          <p
            id={`${fieldId}-held`}
            data-testid="ticket-held-note"
            className="text-[0.8125rem] leading-snug font-semibold text-[color:var(--text-secondary)]"
||||||| base
        <DialogFooter className="gap-2 sm:gap-0">
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={isSubmitting}>
            Cancel
          </Button>
          <Button
            onClick={handleSubmit}
            disabled={!isValid() || isSubmitting}
            className={cn(
              formAction === 'BUY'
                ? 'bg-green-600 hover:bg-green-700'
                : 'bg-red-600 hover:bg-red-700'
            )}
=======
        {/* On a phone the row stands clear of the home indicator. */}
        <DialogFooter
          className={cn(
            'shrink-0 flex-row gap-2 border-t px-5 py-3 max-md:px-4 max-md:pb-[max(0.75rem,env(safe-area-inset-bottom))]',
            RULE
          )}
        >
          <Button
            variant="outline"
            size="lg"
            className={CONTROL_HEIGHT}
            onClick={() => onOpenChange(false)}
            disabled={isSubmitting}
          >
            Cancel
          </Button>
          <Button
            variant={isBuy ? 'buy' : 'sell'}
            size="lg"
            onClick={handleSubmit}
            disabled={!isValid() || isSubmitting}
            className={cn(CONTROL_HEIGHT, 'flex-1')}
>>>>>>> theirs
          >
            {heldNote}
          </p>
        )}

        {/* SUDARSHAN (review H1): the order in one line beside its button, always on screen. */}
        <DialogFooter className="flex-col gap-2 sm:flex-row sm:items-center sm:gap-2">
          <p
            id={`${fieldId}-summary`}
            data-testid="ticket-summary"
            className="min-w-0 flex-1 text-left text-sm leading-snug font-medium text-[color:var(--text-primary)] [overflow-wrap:anywhere]"
          >
            <span className={cn('font-bold', SIDE_INK[formAction])}>{line.side}</span> {line.rest}
          </p>
          {/* M20.2 (v0.16.0 phone review H2): a label wider than its half of the row (Larger
              text at 320 px) goes onto a second line inside its button, never past its edge. */}
          <div className="grid grid-cols-2 gap-2 sm:flex sm:shrink-0">
            <Button
              variant="outline"
              className={cn(TOUCH, FOOT)}
              onClick={() => onOpenChange(false)}
              disabled={isSubmitting}
            >
              Cancel
            </Button>
            <Button
              onClick={handleSubmit}
              disabled={!isValid() || isSubmitting || guard.settling}
              aria-describedby={described}
              className={cn(TOUCH, FOOT, 'font-bold', SIDE_FILL[formAction])}
            >
              {isSubmitting ? 'Placing...' : `Place ${formAction} Order`}
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
