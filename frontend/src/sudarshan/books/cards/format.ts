/**
 * Figures and words for the phone books (M6.9), as plain functions a test can
 * call. Prices take the exchange's decimals and no rupee sign, as a broker's
 * book shows them; money (P&L, value) takes the sign and the rupee mark from
 * the dashboard's formatters, so every screen writes a figure the same way.
 */
import { bookStatus } from '@/sudarshan/books/orderFold'
import { contractWords, formatAmount, toNumber } from '@/sudarshan/dashboard/format'
import { type Described, describe as describePlain, isDerivative } from '@/sudarshan/watchlist/rows'

const MINUS = '−'

/** A figure the broker may send as a number, a numeric string, null or not at all. */
export function figure(value: unknown): number | null {
  if (typeof value === 'number' || typeof value === 'string') return toNumber(value)
  return null
}

/** 1,050 or 0.25: a quantity, Indian grouping for whole units. */
export function units(value: number): string {
  return Number.isInteger(value) ? formatAmount(value, 0) : String(Math.abs(value))
}

/** +65 or −30: a position's quantity with its sign. */
export function signedUnits(value: number): string {
  if (value > 0) return `+${units(value)}`
  if (value < 0) return `${MINUS}${units(value)}`
  return '0'
}

/**
 * A contract as every book card, sheet and question names it (v0.26.0): the Watchlist's own words
 * with the strike grouped, as the order ticket, the toasts and the dashboard write it
 * ("NIFTY 25,900 CE"; the books read "NIFTY 25900 CE"). Anything else keeps its symbol.
 */
export function describe(symbol: string, exchange: string): Described {
  const plain = describePlain(symbol, exchange)
  return isDerivative(exchange) ? { ...plain, title: contractWords(symbol).name } : plain
}

/** Which way a position faces, as a broker's book says it. */
export function sideOf(quantity: number): 'LONG' | 'SHORT' | null {
  if (quantity > 0) return 'LONG'
  if (quantity < 0) return 'SHORT'
  return null
}

/** An order's status, as its chip reads and what can still be done with it. */
export interface OrderState {
  /** COMPLETE, REJECTED, CANCELLED, OPEN, TRIGGER PENDING, PENDING, or the broker's own word. */
  label: string
  tone: 'up' | 'down' | 'working' | 'muted'
  /** The filter chip it belongs to; null for a status the book does not know. */
  filter: 'open' | 'executed' | 'rejected' | 'cancelled' | null
  /** Still at the exchange, so it can be modified or cancelled. */
  working: boolean
}

/** The book's own statuses, one shared object each, so a card handed one is not redrawn for a copy. */
const STATES: Record<string, OrderState> = {
  complete: { label: 'COMPLETE', tone: 'up', filter: 'executed', working: false },
  rejected: { label: 'REJECTED', tone: 'down', filter: 'rejected', working: false },
  cancelled: { label: 'CANCELLED', tone: 'muted', filter: 'cancelled', working: false },
  open: { label: 'OPEN', tone: 'working', filter: 'open', working: true },
  'trigger pending': { label: 'TRIGGER PENDING', tone: 'working', filter: 'open', working: true },
  // Waiting for the exchange to accept it: shown as working, but nothing is
  // offered on it until the broker says it is open.
  pending: { label: 'PENDING', tone: 'working', filter: 'open', working: false },
}

/** Statuses outside the book's words, as met, for the same reason. */
const OTHER = new Map<string, OrderState>()

/**
 * The chip for an order's status. A status outside the book's own words keeps
 * the broker's word, in a neutral chip, with nothing to do on it: the order
 * book's re-read will say what it became.
 */
export function orderState(raw: string): OrderState {
  const status = bookStatus(raw)
  if (status !== null && STATES[status]) return STATES[status]
  const label =
    String(raw ?? '')
      .trim()
      .toUpperCase() || 'UNKNOWN'
  let state = OTHER.get(label)
  if (!state) {
    state = { label, tone: 'muted', filter: null, working: false }
    if (OTHER.size < 50) OTHER.set(label, state)
  }
  return state
}

/**
 * A broker's timestamp as a number to sort by, newest first. The same three
 * shapes the upstream books read: ISO and "2026-10-20 10:41:51", the Noren
 * "10:41:51 20-10-2026", and "20-10-2026 10:41:51".
 */
export function momentOf(timestamp: string | null | undefined): number {
  if (!timestamp) return 0
  let date = new Date(timestamp)
  if (Number.isNaN(date.getTime())) {
    const noren = timestamp.match(/^(\d{2}:\d{2}:\d{2})\s+(\d{2})-(\d{2})-(\d{4})$/)
    if (noren) date = new Date(`${noren[4]}-${noren[3]}-${noren[2]}T${noren[1]}`)
  }
  if (Number.isNaN(date.getTime())) {
    const dmy = timestamp.match(/^(\d{2})-(\d{2})-(\d{4})\s+(\d{2}:\d{2}:\d{2})$/)
    if (dmy) date = new Date(`${dmy[3]}-${dmy[2]}-${dmy[1]}T${dmy[4]}`)
  }
  return date.getTime() || 0
}

/**
 * "10:41:51": the time of day a broker's timestamp carries, read from the
 * text itself, so the phone's own time zone cannot move it.
 */
export function clockOf(timestamp: string | null | undefined): string {
  if (!timestamp) return ''
  const match = String(timestamp).match(/(\d{1,2}):(\d{2})(?::(\d{2}))?/)
  if (!match) return ''
  const [, hours, minutes, seconds] = match
  return `${hours.padStart(2, '0')}:${minutes}${seconds ? `:${seconds}` : ''}`
}

/**
 * How far the last price stands from where a working order waits (N14.3): a stop from its
 * trigger, a limit from its price, in rupees and as a share of the last price, with the order's
 * side. "Last price ₹30.00 (25.4%) above the SELL trigger". Null for a market order, and
 * whenever a figure is missing: a distance is never worked out from a guess.
 */
export function distanceText(
  order: { action: unknown; pricetype: unknown; price: unknown; trigger_price: unknown },
  ltp: number | null,
  decimals = 2
): string | null {
  const type = String(order.pricetype ?? '').toUpperCase()
  const stop = type === 'SL' || type === 'SL-M'
  if (!stop && type !== 'LIMIT') return null
  const level = figure(stop ? order.trigger_price : order.price)
  if (level === null || !(level > 0) || ltp === null || !(ltp > 0)) return null
  const side = String(order.action ?? '').toUpperCase() === 'SELL' ? 'SELL' : 'BUY'
  const what = `the ${side} ${stop ? 'trigger' : 'limit'}`
  // In the smallest unit shown, so 118 less 88 is 30.00 and never 29.999999999999996.
  const unit = 10 ** decimals
  const gap = Math.round(ltp * unit) - Math.round(level * unit)
  if (gap === 0) return `Last price is at ${what}`
  const percent = ((Math.abs(gap) / unit / ltp) * 100).toFixed(1)
  return `Last price ₹${formatAmount(Math.abs(gap) / unit, decimals)} (${percent}%) ${gap > 0 ? 'above' : 'below'} ${what}`
}
