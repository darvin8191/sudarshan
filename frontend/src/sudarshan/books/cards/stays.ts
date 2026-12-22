/**
 * What a question says stays behind (M6.9, N14.4; design F4). Exit closes a position and leaves
 * its working stop or target working; Cancel of a position's only stop leaves it with none; Exit
 * all cancels no order, and in Live leaves out every position an order is working to close (the
 * server's rule, `broker/upstox/api/order_api.py`, Exit all: an order working on the closing side
 * stops that position's exit). Words only: what each question sends is unchanged.
 *
 * Every sentence comes from the books the page has read, through the shared cover rule
 * (`books/cover.ts`) and the order book; when they were not read, nothing is said, never guessed.
 * Pure: every input is an argument.
 */
import type { InstrumentCover } from '@/sudarshan/books/coverBooks'
import { instrumentKey } from '@/sudarshan/books/coverBooks'
import { type BookOrder, isFinalStatus } from '@/sudarshan/books/orderFold'
import { describe } from '@/sudarshan/watchlist/rows'
import type { Order, Position } from '@/types/trading'
import { figure, signedUnits, units } from './format'
import { price } from './parts'

const word = (value: unknown): string =>
  String(value ?? '')
    .trim()
    .toUpperCase()
const rupee = (value: unknown, exchange: string): string => `₹${price(figure(value), exchange)}`
const isStop = (order: Pick<Order, 'pricetype'>): boolean =>
  word(order.pricetype) === 'SL' || word(order.pricetype) === 'SL-M'
const title = (row: Pick<Position, 'symbol' | 'exchange'>): string =>
  describe(row.symbol, row.exchange).title

/** "A", "A and B", "A, B and C", then "and 2 more" past five. */
function listed(names: string[]): string {
  const shown = names.slice(0, 5)
  if (names.length > 5) shown.push(`${names.length - 5} more`)
  return shown.length < 2
    ? (shown[0] ?? '')
    : `${shown.slice(0, -1).join(', ')} and ${shown.at(-1)}`
}

/** The working stops and targets that close one positions row (its own product's when held in two). */
function closingOrders(entry: InstrumentCover, product: string): BookOrder[] {
  const products = Object.values(entry.held ?? {}).filter((quantity) => quantity !== 0).length
  return [...entry.answer.stops, ...entry.answer.targets]
    .map((id) => entry.working.get(id))
    .filter((order): order is BookOrder => !!order)
    .filter((order) => products <= 1 || word(order.product) === word(product))
}

/** "stop for 65 (trigger ₹88.00)", "target for 65 (at ₹132.00)". */
function orderWords(order: BookOrder, entry: InstrumentCover): string {
  const left = entry.remaining.get(String(order.orderid)) ?? Number(order.quantity)
  return isStop(order)
    ? `stop for ${units(left)} (trigger ${rupee(order.trigger_price, order.exchange)})`
    : `target for ${units(left)} (at ${rupee(order.price, order.exchange)})`
}

/**
 * What Exit leaves working: "Your stop for 65 (trigger ₹88.00) stays working. Cancel it in Orders
 * after." Null when no stop or target works on the position, or the books cannot say.
 */
export function exitStays(
  entry: InstrumentCover | undefined,
  position: Pick<Position, 'product'>
): string | null {
  if (!entry?.answer.checked) return null
  const orders = closingOrders(entry, position.product)
  if (orders.length === 0) return null
  if (orders.length === 1) {
    return `Your ${orderWords(orders[0], entry)} stays working. Cancel it in Orders after.`
  }
  const what =
    orders.length === 2
      ? `${orderWords(orders[0], entry)} and your ${orderWords(orders[1], entry)}`
      : `${orders.length} stops and targets on it`
  return `Your ${what} stay working. Cancel them in Orders after.`
}

/**
 * What Cancel leaves when the order is a position's only stop: "This is the only stop on your +65
 * NIFTY 25900 CE: once it is cancelled, the position has no stop." Null for any other order, and
 * when the books cannot say.
 */
export function cancelLeaves(
  order: Pick<Order, 'orderid' | 'symbol' | 'exchange'>,
  byInstrument: ReadonlyMap<string, InstrumentCover> | null | undefined
): string | null {
  const entry = byInstrument?.get(instrumentKey(order.exchange, order.symbol))
  const held = entry?.answer.checked ? entry.answer.held : null
  if (!entry || held === null || held === 0) return null
  const stops = entry.answer.stops.filter((id) => entry.working.has(id))
  if (stops.length !== 1 || stops[0] !== String(order.orderid)) return null
  return `This is the only stop on your ${signedUnits(held)} ${title(entry)}: once it is cancelled, the position has no stop.`
}

export interface ExitAllWords {
  /** What it sends, by position: "This closes all 2 open positions at market price: sell 65 …". */
  sends: string
  /** Live: the positions it leaves open while an order works to close them. */
  leftOpen: string | null
  /** The working orders it does not cancel. */
  stays: string | null
  /**
   * Live: every open position has an order working to close it, so Exit all would close nothing
   * (the server leaves each out), or none is open any more: the question says only that, and
   * offers no Exit all.
   */
  closesNothing: boolean
}

/** What Exit all's question says once nothing is open any more. */
export const NOTHING_OPEN = 'Nothing is open any more, so there is nothing to exit.'

/**
 * What Exit all's question says. `orders` and `byInstrument` are null while the order book has
 * not been read for the mode on screen: the positions are listed, and nothing is said of orders.
 */
export function exitAllWords({
  held,
  orders,
  byInstrument,
  sandbox,
}: {
  /** The open positions, as the page shows them. */
  held: readonly Position[]
  orders: readonly Order[] | null
  byInstrument: ReadonlyMap<string, InstrumentCover> | null
  sandbox: boolean
}): ExitAllWords {
  const read = orders !== null && byInstrument !== null
  const working = (orders ?? []).filter((order) => !isFinalStatus(order.order_status))
  const entryOf = (row: Position) => byInstrument?.get(instrumentKey(row.exchange, row.symbol))
  // What is held of the row as the books work it out (a fill the row does not show yet included).
  const heldOf = (row: Position) =>
    entryOf(row)?.held?.[word(row.product)] ?? (Number(row.quantity) || 0)
  // Live: an order working on a row's closing side, in its product, keeps the server from exiting it.
  const blocked = (row: Position) =>
    working.some(
      (order) =>
        instrumentKey(order.exchange, order.symbol) === instrumentKey(row.exchange, row.symbol) &&
        word(order.product) === word(row.product) &&
        word(order.action) === (heldOf(row) > 0 ? 'SELL' : 'BUY')
    )
  const open = read && !sandbox ? held.filter(blocked) : []
  const sent = held.filter((row) => !open.includes(row))
  const n = held.length
  const exits = listed(
    sent.map((row) => {
      const quantity = heldOf(row) || Number(row.quantity) || 0
      return `${quantity > 0 ? 'sell' : 'buy'} ${units(Math.abs(quantity))} ${title(row)}`
    })
  )
  const where = sandbox ? ' in the sandbox' : ''

  // v0.26.0: the last position closed while the question was open (read again as it opened).
  if (n === 0) return { sends: NOTHING_OPEN, leftOpen: null, stays: null, closesNothing: true }

  let sends = `This closes ${n === 1 ? 'your open position' : `all ${n} open positions`} at market price${where}: ${exits}.`
  let leftOpen: string | null = null
  if (open.length > 0 && sent.length === 0) {
    sends =
      n === 1
        ? 'This closes nothing: an order is working to close your open position. Cancel it in Orders first.'
        : `This closes none of your ${n} open positions: each has an order working to close it. Cancel those orders in Orders first.`
  } else if (open.length > 0) {
    sends = `This closes ${sent.length} of your ${n} open positions at market price: ${exits}.`
    leftOpen =
      open.length === 1
        ? `${title(open[0])} stays open: an order is working to close it. Cancel that order in Orders first to close it here.`
        : `${listed(open.map(title))} stay open: each has an order working to close it. Cancel those orders in Orders first to close them here.`
  }

  let stays: string | null = null
  if (read && working.length > 0) {
    stays =
      working.length === 1
        ? 'Your working order is not cancelled.'
        : `Your ${working.length} working orders are not cancelled.`
    // The sandbox closes a position whatever works on it: its stop or target is then left working.
    const left = sandbox
      ? sent.flatMap((row) => {
          const entry = entryOf(row)
          return entry?.answer.checked
            ? closingOrders(entry, row.product).map((order) => ({ row, order, entry }))
            : []
        })
      : []
    if (left.length === 1) {
      const [{ row, order, entry }] = left
      stays += ` Your ${orderWords(order, entry)} on ${title(row)} stays working after the exit: cancel it in Orders after.`
    } else if (left.length > 1) {
      stays += ` ${left.length} stops and targets on the positions it closes stay working after the exit: cancel them in Orders after.`
    }
  }
  return { sends, leftOpen, stays, closesNothing: open.length > 0 && sent.length === 0 }
}
