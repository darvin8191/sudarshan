import { PHONE_QUERY } from '@/sudarshan/chart/usePhoneLayout'
import { formatAmount, formatPrice } from '@/sudarshan/dashboard/format'
import { contractInWords } from '@/sudarshan/ticket/TicketSymbol'
import { priceDecimals } from '@/sudarshan/watchlist/rows'
import { withoutCode } from './sendOutcome'

/**
 * SUDARSHAN v0.25.0 (the owner's Analyze session, 14 Dec): the toast for the sandbox's answer to
 * an order (`analyzer_update`, hooks/useSocket.ts), in a trader's words. A stop placed from a
 * position read "SELL Order Placed for Symbol: NIFTY15DEC2625900CE, Qty: 130, Order ID: ...": a
 * stop read as a plain sell, the contract as a code, the labels a developer's.
 *
 * - Placed: "Sandbox: order placed, buy 130 NIFTY 25,900 CE · 15 Dec at market", a limit order
 *   with ", limit 102.00", and a stop with what it waits for: "Sandbox: stop placed, sell 130
 *   NIFTY 25,900 CE · 15 Dec if the price falls to 82.50, limit 81.65" (an SL-M names no limit).
 * - A smart order (a TradingView alert, and the app's own Exit in Analyze mode) names what the
 *   sandbox sent, which its request does not: an alert's exit carries the alert's quantity, and
 *   the app's Exit sends "BUY" and "0" as placeholders (it read "BUY Order Placed ... Qty: 0"
 *   for a long being sold). "Sandbox: exit placed, sell 130 ...", or "..., for a position of
 *   130" for an entry or an add; without the answer's word, neither side nor quantity. It names
 *   a price only when it asked for market: the sandbox places every smart order at market
 *   (services/sandbox_service.py reads a `price_type` the request does not carry). An answer
 *   naming neither what it sent nor an order sent nothing: the sandbox's own sentence, in the
 *   info style ("No open position found. Not placing exit order."), never "placed".
 * - One position closed: "Sandbox: exit placed for NIFTY 25,900 CE · 15 Dec" (it read "Position
 *   close order placed for NIFTY15DEC2625900CE"); Exit all keeps the sandbox's own count.
 * - Changed: the order as it now stands ("Sandbox: stop changed, ..."). Cancelled: "Sandbox: order
 *   cancelled", its order id small under it, since that event names no contract.
 * - A split order: what it asked for, and under it how many of its orders were placed; with none
 *   placed, "split order not placed" in the refusal style, and why.
 * - Refused: the sandbox's own sentence without an error code, the contract it names as a code
 *   written in words, and the contract in words under it (v0.12.0 review L6: which order, since
 *   an alert's order was tapped by nobody) unless the sentence names it.
 *
 * The contract reads as the order ticket's title names it (`contractInWords`), a share or an
 * index by its symbol. The order id never leads; it follows, small, only where nothing else says
 * which order it was. A figure the event leaves out is left out of the words, never said as 0.
 */

/** The order's request, as the server passes it on (subscribers/socketio_subscriber.py). */
export interface SandboxRequest {
  api_type?: unknown
  symbol?: unknown
  exchange?: unknown
  action?: unknown
  quantity?: unknown
  pricetype?: unknown
  price?: unknown
  trigger_price?: unknown
  orderid?: unknown
  /** A smart order's: the position TradingView wants after it. */
  position_size?: unknown
  /** Who sent it: the app's own Exit says `APP_EXIT_STRATEGY`. */
  strategy?: unknown
  /** The product; the app's Exit names it `product_type`. */
  product?: unknown
  product_type?: unknown
}

/** The sandbox's answer to it. */
export interface SandboxAnswer {
  status?: unknown
  message?: unknown
  orderid?: unknown
  /** A smart order's: the side and quantity it sent, and whether that closes the position. */
  sent?: unknown
  /** A split order's: one answer per order. */
  results?: unknown
}

/** A toast's sentence, and the quieter line under it. */
export interface SandboxToast {
  text: string
  detail?: string
  /**
   * v0.25.0: its style when the answer's own status would mislead: an answer of success that sent
   * nothing ('info'), or a split order none of whose orders went ('error').
   */
  style?: 'info' | 'error'
}

function text(value: unknown): string {
  return value === null || value === undefined ? '' : String(value).trim()
}

/** A figure above zero, or null. */
function aboveZero(value: unknown): number | null {
  const n = typeof value === 'number' ? value : Number(text(value).replace(/,/g, ''))
  return text(value) !== '' && Number.isFinite(n) && n > 0 ? n : null
}

export function units(n: number): string {
  return Number.isInteger(n) ? formatAmount(n, 0) : String(n)
}

function toast(sentence: string, detail?: string): SandboxToast {
  return detail ? { text: sentence, detail } : { text: sentence }
}

/**
 * The request's contract as the order ticket's title names it ("NIFTY 25,900 CE · 15 Dec"), a
 * share or an index by its symbol; '' when it names none. The in-app order alerts name an
 * `order_update` frame's contract with it too (books/orderAlerts.ts).
 */
export function contractOf(request: Pick<SandboxRequest, 'symbol' | 'exchange'>): string {
  const symbol = text(request.symbol)
  return symbol ? (contractInWords(symbol, text(request.exchange).toUpperCase()) ?? symbol) : ''
}

const STOP_TYPES = new Set(['SL', 'SL-M'])

/**
 * "sell 130 NIFTY 25,900 CE · 15 Dec if the price falls to 82.50, limit 81.65": the order a
 * request describes, and whether it is a stop; null when it names no side or no symbol. `sent`
 * stands in for the request's side and quantity where the answer says what went (a null
 * quantity: none known); `marketOnly` keeps the price words to "at market".
 */
export function described(
  request: SandboxRequest,
  sent: { action?: unknown; quantity?: unknown } = {},
  marketOnly = false
): { stop: boolean; words: string } | null {
  const action = text(sent.action ?? request.action).toUpperCase()
  const symbol = text(request.symbol)
  if ((action !== 'BUY' && action !== 'SELL') || !symbol) return null
  const exchange = text(request.exchange).toUpperCase()
  const type = text(request.pricetype).toUpperCase()
  const quantity = aboveZero(sent.quantity === undefined ? request.quantity : sent.quantity)
  const price = (value: unknown) => {
    const n = aboveZero(value)
    return n === null ? null : formatPrice(n, priceDecimals(exchange))
  }
  const stop = !marketOnly && STOP_TYPES.has(type)
  let tail = ''
  if (type === 'MARKET') tail = ' at market'
  else if (!marketOnly && type === 'LIMIT') {
    const limit = price(request.price)
    if (limit) tail = `, limit ${limit}`
  } else if (stop) {
    const trigger = price(request.trigger_price)
    const limit = type === 'SL' ? price(request.price) : null
    if (trigger) tail = ` if the price ${action === 'SELL' ? 'falls' : 'rises'} to ${trigger}`
    if (limit) tail += `, limit ${limit}`
  }
  const words = [action.toLowerCase(), quantity === null ? '' : units(quantity)]
  words.push(contractOf(request))
  return { stop, words: `${words.filter(Boolean).join(' ')}${tail}` }
}

/** "Order ID 26121442317723", for the line under a toast whose event names no contract. */
function idLine(request: SandboxRequest, answer: SandboxAnswer): string | undefined {
  const id = text(answer.orderid) || text(request.orderid)
  return id ? `Order ID ${id}` : undefined
}

/**
 * v0.25.0 review M2: a smart order the sandbox sent nothing for (an exit alert from flat, a size
 * already held): its own sentence in the info style, the contract under it, as a refusal shows
 * it; with no sentence, that nothing was sent. It read "Sandbox: exit placed for ...".
 */
function nothingSent(request: SandboxRequest, answer: SandboxAnswer): SandboxToast | null {
  const contract = contractOf(request)
  const said = withoutCode(answer.message)
    ? sandboxRefusal(request, answer)
    : contract
      ? toast(`Sandbox: nothing was sent for ${contract}`)
      : null
  return said ? { ...said, style: 'info' } : null
}

function smartToast(request: SandboxRequest, answer: SandboxAnswer): SandboxToast | null {
  const sent =
    typeof answer.sent === 'object' && answer.sent !== null
      ? (answer.sent as { action?: unknown; quantity?: unknown; closes?: unknown })
      : null
  // An answer naming neither what it sent nor an order says that nothing went.
  if (!sent && !text(answer.orderid)) return nothingSent(request, answer)
  const size = text(request.position_size) === '' ? null : Number(text(request.position_size))
  // TradingView's position size is the one after the order, so its only size-0 alert is an exit.
  const exit = typeof sent?.closes === 'boolean' ? sent.closes : size === 0
  let after = ''
  if (!exit && size !== null && Number.isFinite(size) && size !== 0) {
    after = `, for a ${size < 0 ? 'short ' : ''}position of ${units(Math.abs(size))}`
  }
  const kind = exit ? 'exit' : 'order'
  // Only the answer's word on what went gives the side and the quantity: the request's are the
  // alert's own, or the app's Exit's placeholders.
  const side = text(sent?.action).toUpperCase()
  if (side === 'BUY' || side === 'SELL') {
    const order = described(request, { action: side, quantity: sent?.quantity ?? null }, true)
    if (order) return toast(`Sandbox: ${kind} placed, ${order.words}${after}`)
  }
  const contract = contractOf(request)
  return contract ? toast(`Sandbox: ${kind} placed for ${contract}${after}`) : null
}

function splitToast(request: SandboxRequest, answer: SandboxAnswer): SandboxToast | null {
  const order = described(request)
  if (!order) return null
  const results = Array.isArray(answer.results) ? answer.results : []
  const placed = results.filter(
    (one) => typeof one === 'object' && one !== null && (one as SandboxAnswer).status === 'success'
  ).length
  if (results.length > 0 && placed === 0) {
    // v0.25.0 review L4: the server answers success even when every order was refused; it showed
    // in the success style over "No order was placed". The first refusal's reason says why.
    const reasons = results.map((one) =>
      typeof one === 'object' && one !== null ? withoutCode((one as SandboxAnswer).message) : ''
    )
    const why = reasons.find(Boolean)
    return {
      text: `Sandbox: split order not placed, ${order.words}`,
      detail: why ? `No order was placed: ${why}` : 'No order was placed',
      style: 'error',
    }
  }
  let detail: string | undefined
  if (results.length > 0) {
    if (placed === 1 && results.length === 1) detail = '1 order placed'
    else if (placed === results.length) detail = `${units(placed)} orders placed`
    else detail = `${units(placed)} of ${units(results.length)} orders placed`
  }
  return toast(`Sandbox: split order, ${order.words}`, detail)
}

/**
 * The toast for an order the sandbox took: placed, changed or cancelled. Null when the event
 * names no order at all.
 */
export function sandboxOrderToast(
  request: SandboxRequest,
  answer: SandboxAnswer
): SandboxToast | null {
  const apiType = text(request.api_type)
  if (apiType === 'cancelorder') return toast('Sandbox: order cancelled', idLine(request, answer))
  if (apiType === 'closeposition') {
    // One position's: Exit all names none, and keeps the sandbox's count.
    const contract = contractOf(request)
    return contract ? toast(`Sandbox: exit placed for ${contract}`) : null
  }
  if (apiType === 'modifyorder') {
    const order = described(request)
    if (order) return toast(`Sandbox: ${order.stop ? 'stop' : 'order'} changed, ${order.words}`)
    return toast('Sandbox: order changed', idLine(request, answer))
  }
  // A smart order is never described from its request alone: its quantity is the alert's.
  let said: SandboxToast | null = null
  if (apiType === 'placesmartorder') said = smartToast(request, answer)
  else if (apiType === 'splitorder') said = splitToast(request, answer)
  else {
    const order = described(request)
    if (order) said = toast(`Sandbox: ${order.stop ? 'stop' : 'order'} placed, ${order.words}`)
  }
  if (said) return said
  const id = idLine(request, answer)
  return id ? toast('Sandbox: order placed', id) : null
}

/**
 * v0.25.0: a page's own toast for an order it placed in Live (Holdings' Buy more and Sell read
 * "Order 2612... placed", the id first): "Order placed: sell 10 SBIN at market", a stop as a
 * stop, in the words the sandbox's toast uses. Null when the order names no side or no symbol.
 * In Analyze mode a page says nothing of its own: the sandbox's toast says the same thing.
 */
export function placedToast(order: SandboxRequest): SandboxToast | null {
  const said = described(order)
  return said ? toast(`${said.stop ? 'Stop' : 'Order'} placed: ${said.words}`) : null
}

/**
 * v0.25.0: a page's own toast for a change it sent in Live (books/orderSends.ts): the order as it
 * now stands, "Change sent: sell 130 NIFTY 25,900 CE · 15 Dec, limit 102.00". It read "Order
 * modified: 2612...", the id alone. "Sent", as a cancel says it: Orders shows the change once
 * Upstox has it.
 */
export function changeSentToast(order: SandboxRequest): SandboxToast {
  const said = described(order)
  return said ? toast(`Change sent: ${said.words}`) : toast('Change sent', idLine(order, {}))
}

/** The strategy blueprints/orders.py's close route names the app's own Exit with in Analyze mode. */
export const APP_EXIT_STRATEGY = 'UI Exit Position'

/** The one toast a Cancel all's result shows, from the Orders page and from the sandbox. */
export const CANCEL_ALL_TOAST = 'sudarshan-cancel-all-result'

/**
 * v0.25.0: the id of the one toast a change, a cancel, Cancel all and the app's own Exit show in
 * Analyze mode. The page says the result from its answer (books/orderSends.ts, pages/OrderBook.tsx)
 * and the sandbox from its `analyzer_update` (hooks/useSocket.ts), both in these words and with
 * this id, so it shows once, whichever comes first (it showed twice). Keyed on what both carry
 * alike: the order's id, or the Exit's contract and product (the page's row names it `product`,
 * the server's request `product_type`). Undefined for anything else, which keeps a toast of its
 * own: a TradingView alert's exit is never folded into the app's.
 */
export function sandboxToastId(request: SandboxRequest): string | undefined {
  const apiType = text(request.api_type)
  const orderid = text(request.orderid)
  if (apiType === 'cancelorder' && orderid) return `sandbox-cancel:${orderid}`
  if (apiType === 'modifyorder' && orderid) return `sandbox-change:${orderid}`
  if (apiType === 'cancelallorder') return CANCEL_ALL_TOAST
  if (apiType === 'placesmartorder' && text(request.strategy) === APP_EXIT_STRATEGY) {
    const product = (text(request.product) || text(request.product_type)).toUpperCase()
    return `sandbox-exit:${text(request.exchange).toUpperCase()}:${text(request.symbol)}:${product}`
  }
  return undefined
}

/** Cancel all with no order working. */
export const NO_WORKING_ORDERS = 'No working orders to cancel.'

/** A Cancel all's result: its sentence and its style. */
export interface CancelAllToast {
  text: string
  style: 'success' | 'info' | 'warning' | 'error'
}

/**
 * v0.25.0 (phone review 2, M1): how long Cancel all's warning or refusal stays. It is the only
 * sentence saying an order is still working (up to 62 words), and the toaster's 3 s took it before
 * it could be read.
 */
export const CANCEL_ALL_READ_MS = 12_000

/** Where a toast rises from: the toaster's own setting unless one is given. */
type ToastPlace = 'bottom-center'

/** Whether the app shows its phone layout now (`usePhoneLayout`'s question, asked once). */
function phoneNow(): boolean {
  try {
    return typeof window.matchMedia === 'function' && window.matchMedia(PHONE_QUERY).matches
  } catch {
    return false
  }
}

/**
 * v0.26.0: whether the wide Order Book is on the page. OpenAlgo 2.0.4 draws its tools, Cancel All
 * among them, in the corner the toaster uses.
 */
function wideBookShown(): boolean {
  return document.querySelector('[data-cancel-all]') !== null
}

/**
 * v0.25.0 (phone review 2, M1): the options of Cancel all's toast, the same from each sender (the
 * Orders page, the sandbox's `analyzer_update`, the /trading dock), because the last to speak sets
 * them for the one toast. A warning or a refusal stays `CANCEL_ALL_READ_MS`, and on a phone or
 * over the wide Order Book it rises from the screen's foot: at the top it lay over the Cancel all
 * button it talks about (at 320 x 640 with Larger text, 287 px of a 640 px screen; at 1366 x 768,
 * the whole button). A success or "none working" is as before. `id` false: a toast of its own (the
 * page's when no answer came at all).
 */
export function cancelAllToastOptions(
  style: CancelAllToast['style'],
  id = true
): { id?: string; duration?: number; position?: ToastPlace } {
  const options: { id?: string; duration?: number; position?: ToastPlace } = id
    ? { id: CANCEL_ALL_TOAST }
    : {}
  if (style !== 'warning' && style !== 'error') return options
  options.duration = CANCEL_ALL_READ_MS
  if (phoneNow() || wideBookShown()) options.position = 'bottom-center'
  return options
}

function listed(value: unknown): number | null {
  return Array.isArray(value) ? value.length : null
}

/**
 * v0.25.0: the working orders a Cancel all sent no cancel for, as its answer names them
 * (`skipped_orders`: Upstox's own Cancel all leaves an after-market order, or one being placed or
 * changed). The server says the same words (blueprints/orders.py `_not_included`).
 */
export function notIncluded(count: number): string {
  return count === 1
    ? '1 working order was not included. Cancel it on its own in Orders, or wait a moment if it was placed, changed or cancelled just now.'
    : `${count} working orders were not included. Cancel them one by one in Orders, or wait a moment for any placed, changed or cancelled just now.`
}

/**
 * v0.25.0: why a Live Cancel all's cancels were refused, in the words its answer gives for each
 * (`refusals`, Upstox's own without their codes), each said once: "Reason: ..." or "Reasons:
 * ...". Empty when the answer gives none (the sandbox's, and Live with the switch off).
 */
export function cancelReasons(answer: unknown): string {
  const given =
    typeof answer === 'object' && answer !== null
      ? (answer as { refusals?: unknown }).refusals
      : null
  if (!Array.isArray(given)) return ''
  const words = new Set<string>()
  for (const item of given) {
    const said =
      typeof item === 'object' && item !== null
        ? withoutCode((item as { message?: unknown }).message)
        : ''
    if (said) words.add(/[.!?]$/.test(said) ? said : `${said}.`)
  }
  if (words.size === 0) return ''
  return `${words.size === 1 ? 'Reason' : 'Reasons'}: ${[...words].join(' ')}`
}

/**
 * v0.25.0: what a Cancel all did, counted from its answer's lists, in the words the sandbox
 * answers with (sudarshan/books/sandbox_words.py, `cancel_all`). The Orders page's answer and the
 * sandbox's `analyzer_update` are both said with it, under `CANCEL_ALL_TOAST`, so it shows once.
 * With none working it is neutral, "No working orders to cancel." (it showed as a success); with
 * a cancel refused, a refusal. The Orders page answers "info" with no lists when none was working.
 * Null for an answer that counts nothing (a refusal's own sentence says it). v0.25.0 (Live): the
 * working orders it sent no cancel for, as a warning that says to cancel them in Orders, and the
 * reasons the answer gives for its refusals.
 */
export function cancelAllToast(answer: unknown): CancelAllToast | null {
  if (typeof answer !== 'object' || answer === null) return null
  const said = answer as {
    status?: unknown
    canceled_orders?: unknown
    failed_cancellations?: unknown
    skipped_orders?: unknown
    /** v0.26.0: why, and which: Cancel all ran out of its time before it reached them. */
    note?: unknown
  }
  const cancelled = listed(said.canceled_orders)
  const failed = listed(said.failed_cancellations)
  if (cancelled === null && failed === null) {
    return said.status === 'info' ? { text: NO_WORKING_ORDERS, style: 'info' } : null
  }
  const done = cancelled ?? 0
  const refused = failed ?? 0
  const orders = `${done} order${done === 1 ? '' : 's'}`
  // v0.25.0: orders still working that it sent no cancel for are said, never "none working".
  const skipped = listed(said.skipped_orders) ?? 0
  const left = skipped > 0 ? ` ${withoutCode(said.note) || notIncluded(skipped)}` : ''
  if (refused === 0) {
    if (skipped > 0) {
      const lead = done > 0 ? `${orders} cancelled.` : 'No order was cancelled.'
      return { text: `${lead}${left}`, style: 'warning' }
    }
    return done > 0
      ? { text: `${orders} cancelled.`, style: 'success' }
      : { text: NO_WORKING_ORDERS, style: 'info' }
  }
  const them = refused === 1 ? 'it' : 'them'
  const reasons = cancelReasons(answer)
  const why = reasons ? ` ${reasons}` : ''
  return {
    style: 'error',
    text:
      done === 0
        ? `No order was cancelled: ${refused} could not be.${why} Check Orders for ${them}.${left}`
        : `${orders} cancelled; ${refused} could not be cancelled.${why} Check Orders for ${them}.${left}`,
  }
}

/**
 * v0.25.0: the one toast an order refused in Analyze mode shows. The order ticket says the
 * refusal from its answer and the sandbox from its `analyzer_update`, both with `sandboxRefusal`
 * and this id, so it shows once, whichever comes first (it showed twice). Keyed on what both
 * carry alike: the server passes the request on as its schema read it (a whole quantity, a
 * missing price as 0), so only the contract, the side and the quantity.
 */
export function refusalToastId(request: SandboxRequest): string {
  const quantity = aboveZero(request.quantity)
  const parts = [text(request.exchange).toUpperCase(), text(request.symbol)]
  parts.push(text(request.action).toUpperCase(), quantity === null ? '' : String(quantity))
  return `sandbox-refusal:${parts.join(':')}`
}

/** The symbol as a whole word of a sentence, never inside a longer one (FINNIFTY... for NIFTY...). */
function asWord(symbol: string): RegExp {
  const escaped = symbol.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return new RegExp(`(^|[^A-Z0-9])${escaped}(?![A-Z0-9])`, 'g')
}

/**
 * The toast for an order the sandbox refused: its own sentence without an error code, the
 * contract it names as a code written in words, and under it the contract in words unless the
 * sentence names it. The contract alone when it gave no sentence; null when there is neither.
 */
export function sandboxRefusal(
  request: SandboxRequest,
  answer: SandboxAnswer
): SandboxToast | null {
  const symbol = text(request.symbol)
  const contract = contractOf(request)
  let sentence = withoutCode(answer.message)
  if (!sentence) return contract ? toast(contract) : null
  if (contract !== symbol) sentence = sentence.replace(asWord(symbol), `$1${contract}`)
  const named = !contract || sentence.includes(contract)
  return toast(sentence, named ? undefined : contract)
}
