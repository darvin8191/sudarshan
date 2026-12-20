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
 *   (services/sandbox_service.py reads a `price_type` the request does not carry).
 * - One position closed: "Sandbox: exit placed for NIFTY 25,900 CE · 15 Dec" (it read "Position
 *   close order placed for NIFTY15DEC2625900CE"); Exit all keeps the sandbox's own count.
 * - Changed: the order as it now stands ("Sandbox: stop changed, ..."). Cancelled: "Sandbox: order
 *   cancelled", its order id small under it, since that event names no contract.
 * - A split order: what it asked for, and under it how many of its orders were placed.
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
}

function text(value: unknown): string {
  return value === null || value === undefined ? '' : String(value).trim()
}

/** A figure above zero, or null. */
function aboveZero(value: unknown): number | null {
  const n = typeof value === 'number' ? value : Number(text(value).replace(/,/g, ''))
  return text(value) !== '' && Number.isFinite(n) && n > 0 ? n : null
}

function units(n: number): string {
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
function described(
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

function smartToast(request: SandboxRequest, answer: SandboxAnswer): SandboxToast | null {
  const sent =
    typeof answer.sent === 'object' && answer.sent !== null
      ? (answer.sent as { action?: unknown; quantity?: unknown; closes?: unknown })
      : null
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
  let detail: string | undefined
  if (results.length > 0) {
    if (placed === 0) detail = 'No order was placed'
    else if (placed === 1 && results.length === 1) detail = '1 order placed'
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
