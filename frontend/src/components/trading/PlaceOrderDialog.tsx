// components/trading/PlaceOrderDialog.tsx
// Reusable order placement dialog with real-time quotes and market depth
// Uses WebSocket for real-time data with REST API fallback (like Holdings/Positions)

import { X } from 'lucide-react'
import { useCallback, useId, useRef, useState } from 'react'
import { tradingApi } from '@/api/trading'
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
import { cn } from '@/lib/utils'
import { useAuthStore } from '@/stores/authStore'
import { useThemeStore } from '@/stores/themeStore'
// SUDARSHAN v0.28.0: an order kept for approval (Semi-Auto) is said as waiting, never as failed.
import { OrderWaits, sayWaits, type WaitKind, waitKindOf } from '@/sudarshan/books/approvalWords'
// SUDARSHAN M5.20 (N9): what a ticket opened from a position is told; it changes nothing sent.
import { type ModeWord, modeChanged, stillIn } from '@/sudarshan/books/namedMode'
import { type PositionTicket, stopLimitFor } from '@/sudarshan/books/positionOrders'
// SUDARSHAN: where the quote stands (Real-time, Reconnecting, Updated, Market closed).
import { QuoteStatus } from '@/sudarshan/books/QuoteStatus'
// SUDARSHAN (v0.23.0 review H1): how an answer short of success stands; it changes nothing sent.
import { answeredHeld, type HeldOutcome, waitsForApproval } from '@/sudarshan/books/sendOutcome'
// M20.3 (v0.16.0 phone review L3): quantities grouped the way Display settings ask.
import { groupedNumber } from '@/sudarshan/dashboard/format'
// SUDARSHAN M20.7: the kill switch's line on the ticket.
import { KillSwitchNote } from '@/sudarshan/risk/RiskBanner'
// SUDARSHAN B6 (M5.10): the journal's charges estimate for the order; it changes nothing sent.
import { ChargesLine } from '@/sudarshan/ticket/ChargesLine'
// SUDARSHAN B5 (M5.9): the margin the order needs and the funds available; it holds nothing back.
import { MarginLine } from '@/sudarshan/ticket/MarginLine'
import { MoreBelow } from '@/sudarshan/ticket/MoreBelow'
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
import { contractInWords, TicketTitleSymbol } from '@/sudarshan/ticket/TicketSymbol'
// SUDARSHAN (v0.23.0 review H1, L8): a Place that may have gone reads "not confirmed". Words only.
import {
  sayTicketFailure,
  ticketFailure,
  ticketRefusalReason,
} from '@/sudarshan/ticket/ticketFailure'
// SUDARSHAN (E35, v0.29.2): the number boxes can be emptied, and keep what is typed.
import { useTypedNumber } from '@/sudarshan/ticket/typedNumber'
// SUDARSHAN M6.9: a ticket that has just opened takes no tap for half a second.
import { useOpenGuard } from '@/sudarshan/watchlist/openGuard'
import { showToast } from '@/utils/toast'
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

// Product types based on exchange
const FNO_PRODUCT_TYPES = [
  { value: 'NRML', label: 'NRML' },
  { value: 'MIS', label: 'MIS' },
] as const

const EQUITY_PRODUCT_TYPES = [
  { value: 'CNC', label: 'CNC' },
  { value: 'MIS', label: 'MIS' },
] as const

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
  // v0.26.0: a contract in the title's words ("NIFTY 25,900 CE · 29 Dec"), never by its code.
  const name = contractInWords(order.symbol, order.exchange ?? '') ?? order.symbol
  return {
    side: order.action,
    rest: `${UNITS.format(order.quantity)}${lots} ${name}${venue} · ${type.toUpperCase()}${price}${trigger} · ${order.product}`,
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
  // SUDARSHAN B5: Analyze mode's funds are the sandbox's; the margin line says so.
  const sandbox = useThemeStore((state) => state.appMode) === 'analyzer'
  // SUDARSHAN M6.9: the second tap of a double tap on the Add, Buy more or Sell
  // that opened the ticket lands on it (on SELL, at 412x915, after "Buy more").
  const guard = useOpenGuard(open)

  // Form state
  // SUDARSHAN (SCR-P item 7): each number box is its label's, so it has a name to be found and read by.
  const fieldId = useId()
  // SUDARSHAN (E47): the part of the ticket that scrolls, for the line naming a box below it.
  const bodyRef = useRef<HTMLDivElement>(null)
  const [formAction, setFormAction] = useState<'BUY' | 'SELL'>(initialAction)
  const [formQuantity, setFormQuantity] = useState(initialQuantity ?? lotSize)
  const [formPriceType, setFormPriceType] = useState(initialPriceType)
  const [formProduct, setFormProduct] = useState(initialProduct)
  const [formPrice, setFormPrice] = useState(0)
  const [formTriggerPrice, setFormTriggerPrice] = useState(0)
  // SUDARSHAN M5.20 (N9): once the price box is touched, the limit is the trader's own.
  const [priceTouched, setPriceTouched] = useState(false)
  // SUDARSHAN (E35, v0.29.2): the trader brought the price to nothing; the last price stays out.
  const [priceEmptied, setPriceEmptied] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  // SUDARSHAN D22: the mode it was filled in for. The app looks at the server's mode when the phone
  // wakes, so the screen can turn under an open ticket: that order is refused, never sent (stillIn).
  const mode: ModeWord = sandbox ? 'analyze' : 'live'
  const [openedIn, setOpenedIn] = useState(mode)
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
      // Only as it opens: the other book's rows can change its inputs once the screen has turned.
      if (!seenInputs?.open) setOpenedIn(mode)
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
      setPriceTouched(false)
      setPriceEmptied(false)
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

  // Set price to LTP when switching to LIMIT and LTP is available. During
  // render, so the box never shows 0 first; it settles at once because the
  // price it writes is never 0.
  // SUDARSHAN (v0.13.0 phone fix): decided on the price as it stands after the reset above, not
  // as this render saw it. A ticket that opens with a price ("Buy at 803.00") while the last
  // price is already known runs both in one pass, and the last price replaced the one asked for.
  const ltpPrice = mergedData.ltp ? roundToTick(mergedData.ltp, tickSize) : 0
  // SUDARSHAN (E35, v0.29.2): never into a box the trader emptied. It came back as the last digit
  // went, and the next digits typed stood behind it: 5 made an order at 189.05.
  if (formPriceType !== 'MARKET' && formPrice === 0 && ltpPrice !== 0 && !priceEmptied) {
    setFormPrice((current) => (current === 0 ? ltpPrice : current))
  }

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
    const waiting = (kind: WaitKind) => {
      onError?.(sayWaits(kind), 'refused')
      onOpenChange(false)
    }
    try {
      stillIn(openedIn, mode) // SUDARSHAN D22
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
      } else if (waitsForApproval(response)) {
        // SUDARSHAN v0.28.0: it waits in the Action Center. Nothing is at the broker, so a caller's
        // hold lets go; and the ticket closes, or a second press would leave a second order there.
        waiting(waitKindOf(response, apiPriceType))
      } else {
        // SUDARSHAN (v0.23.0 review H1): a 2xx that is not the app's own answer, or one it marks
        // not confirmed, may have reached the broker: said so, never as a failure.
        const held = answeredHeld(response)
        // SUDARSHAN v0.25.0: said once in Analyze mode, never with an error code.
        const errorMsg = sayTicketFailure(order, held ?? 'refused', response.message, sandbox)
        onError?.(errorMsg, held ?? 'refused')
      }
    } catch (err: unknown) {
      if (err instanceof OrderWaits) return waiting(err.kind) // SUDARSHAN v0.28.0: the chart's feed
      // SUDARSHAN (v0.23.0 review H1, L8): no answer, or an answer the app could not confirm, is
      // said as "not confirmed" in a sentence, never in the failure's own words ("timeout exceeded").
      // v0.25.0: a refusal's reason without an error code, and said once in Analyze mode, where
      // the sandbox says it too (sudarshan/ticket/ticketFailure.ts).
      const failure = ticketFailure(err)
      const errorMsg = sayTicketFailure(order, failure, ticketRefusalReason(err), sandbox)
      onError?.(errorMsg, failure)
      // SUDARSHAN D22 (v0.28.0): the screen is in the other mode now, and this ticket was filled in
      // for the one before: it closes, so a second tap on Place is not a real order.
      if (modeChanged(err)) onOpenChange(false)
    } finally {
      sending.current = false
      setIsSubmitting(false)
    }
  }

  // SUDARSHAN M5.20 (N9): the price box, by hand; and the trigger box, which takes a
  // position's stop-limit's limit with it until then. Neither sends anything.
  const changePrice = (next: number) => {
    setPriceTouched(true)
    setPriceEmptied(next === 0)
    setFormPrice(next)
    return next
  }
  const changeTrigger = (next: number) => {
    setFormTriggerPrice(next)
    if (fromPosition?.limitFollowsTrigger && formPriceType === 'SL' && !priceTouched && next > 0) {
      setFormPrice(stopLimitFor(next, formAction, tickSize))
    }
    return next
  }

  // Quantity change handler. SUDARSHAN (E35, v0.29.2): it answers with what the box stands for,
  // and an emptied box is no quantity in Shares either (it was one lot, or one share).
  const handleQuantityChange = (value: string) => {
    const num = parseInt(value, 10) || 0
    if (quantityMode === 'lots') {
      // In lots mode, multiply by lot size
      setFormQuantity(num * lotSize)
      setLotMultiplier(num)
      return num
    } else {
      // In shares mode, ensure it's a multiple of lot size
      const roundedQty = num > 0 ? Math.max(lotSize, Math.round(num / lotSize) * lotSize) : 0
      setFormQuantity(roundedQty)
      setLotMultiplier(roundedQty / lotSize)
      return roundedQty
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

  // SUDARSHAN (E35, v0.29.2): each box keeps the text typed into it, an empty one too.
  // `seenInputs` is another one each time the form is filled in anew, by an opening or its caller.
  const quantityBox = useTypedNumber(displayQuantity, handleQuantityChange, { form: seenInputs })
  const priceBox = useTypedNumber(formPrice, (text) => changePrice(parseFloat(text) || 0), {
    leave: () => {
      const onTick = roundToTick(formPrice, tickSize)
      if (onTick !== formPrice) changePrice(onTick)
    },
    form: seenInputs,
  })
  const triggerBox = useTypedNumber(
    formTriggerPrice,
    (text) => changeTrigger(parseFloat(text) || 0),
    { leave: () => changeTrigger(roundToTick(formTriggerPrice, tickSize)), form: seenInputs }
  )
  // A step from an empty box starts at the last price, as it did when that filled the box. None
  // goes under one tick: a price of 0 is no price, and the step after it jumped to the last one.
  const stepPrice = (direction: 'up' | 'down') => {
    const from = priceBox.value === '' ? ltpPrice : formPrice
    changePrice(Math.max(tickSize, adjustPrice(from, tickSize, direction)))
  }

  // SUDARSHAN B4: the size the risk allows, in units, into the quantity box.
  const fillQuantity = (units: number) => {
    setFormQuantity(units)
    setLotMultiplier(Math.max(1, Math.round(units / lotSize)))
  }

  // Determine if we're still loading initial data
  const isLoading = isLoadingQuotes && !mergedData.ltp && !isConnected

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
        product: formProduct,
        exchange: exchange_,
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

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        {...guard.handlers}
        data-settling={guard.settling || undefined}
        // SUDARSHAN: on a short window the body scrolls inside the viewport and the title and
        // the Place / Cancel buttons stay in reach (the dialog is a three-row grid).
        // `sd-ticket` (E47): on a short phone screen its rows stand closer (theme.css).
        className="sd-ticket sm:max-w-[420px] max-h-[calc(100dvh-1rem)] grid-rows-[auto_minmax(0,1fr)_auto] gap-3 overflow-hidden p-4"
        aria-describedby={undefined}
        container={container}
        showCloseButton={false}
      >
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
          </DialogTitle>
        </DialogHeader>
        {/* SUDARSHAN (review M2): the close button at 48 dp, over the title row's corner. */}
        <DialogClose
          aria-label="Close"
          className="absolute top-0 right-0 flex size-12 items-center justify-center rounded-md text-[color:var(--text-secondary)] outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <X className="size-5" aria-hidden="true" />
        </DialogClose>

        {/* M20.2 (test day V5): below 360 px with Larger text its top padding goes (`sd-ticket-body`). */}
        <div
          ref={bodyRef}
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
            // SUDARSHAN: never old numbers that look current.
            status={
              mergedData.ltp !== undefined &&
              quoteFeed &&
              quoteCalendar && (
                <QuoteStatus
                  exchange={exchange_}
                  symbol={symbol}
                  feed={quoteFeed}
                  calendar={quoteCalendar}
                />
              )
            }
          />

          {/* SUDARSHAN (review H1): side, quantity, price type, product, trigger and price come
              first, in that order, so a phone held upright shows them without scrolling. Size by
              risk, the exchange and the depth follow. */}
          {/* Action Toggle */}
          <div className="space-y-1">
            <Label id={`${fieldId}-action`} className="sd-ticket-label text-xs">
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
            </div>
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
                  {...quantityBox}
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
                </div>
              )}
            </div>
          </div>

          {/* Price Type and Product in row */}
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <Label id={`${fieldId}-pricetype`} className="text-xs">
                Price Type
              </Label>
              <Select
                value={formPriceType}
                onValueChange={(v) => {
                  setFormPriceType(v as typeof formPriceType)
                  setPriceEmptied(false) // SUDARSHAN (E35): a type picked is filled anew
                }}
              >
                <SelectTrigger
                  aria-labelledby={`${fieldId}-pricetype`}
                  className="data-[size=default]:h-12"
                >
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {PRICE_TYPES.map((pt) => (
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
                      {pt.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>

          {/* Trigger Price Input (conditional). SUDARSHAN (E47): before the price, which on a
              position's stop follows it. */}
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
                  {...triggerBox}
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
            </div>
          )}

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
                  onClick={() => stepPrice('down')}
                >
                  -
                </Button>
                <Input
                  id={`${fieldId}-price`}
                  type="number"
                  inputMode="decimal"
                  {...priceBox}
                  className="h-12 flex-1 text-center"
                  step={tickSize}
                  min={0}
                />
                <Button
                  type="button"
                  variant="outline"
                  className={STEP}
                  aria-label="Raise the price by one tick"
                  onClick={() => stepPrice('up')}
                >
                  +
                </Button>
              </div>
            </div>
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
            from={fromPosition}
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

          {/* SUDARSHAN (E47): on a screen too short for them all, the first box not in sight. */}
          <MoreBelow
            body={bodyRef}
            boxes={[
              ...(needsTrigger ? [{ id: `${fieldId}-trigger`, name: 'Trigger price' }] : []),
              ...(needsPrice ? [{ id: `${fieldId}-price`, name: 'Price' }] : []),
            ]}
          />
        </div>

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
            <span className={cn('font-bold', SIDE_INK[formAction])}>{line.side}</span>{' '}
            {/* SUDARSHAN (E47): a line never ends inside "SL-L". */}
            {line.rest.split(/(SL-[LM])/).map((part, n) =>
              n % 2 === 0 ? (
                part
              ) : (
                <span key={part} className="whitespace-nowrap">
                  {part}
                </span>
              )
            )}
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
