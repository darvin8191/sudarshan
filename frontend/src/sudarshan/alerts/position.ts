/**
 * One position's profit or loss (M10.2, D9) on the form: what it holds, what it sends and what
 * it says. The rules are the alert service's (sudarshan/alerts/market/kinds/position.py); the
 * figure is the one the Positions page shows (books/prices.ts), which the service works out by the
 * same cases (tests/vectors/position.json).
 */
import type { PositionParams } from '@/api/marketAlerts'
import type { Position } from '@/types/trading'
import type { KindPart } from './kinds'
import { isCovered, isOther } from './words'

export interface PositionForm {
  side: PositionParams['side']
  /** As typed. */
  amount: string
  /** The picked position's product; null until one is picked. */
  product: string | null
}

export const quantityOf = (position: Position): number => Number(position.quantity) || 0

/** Why no such alert is set on MCX and currency, in the service's words (kinds/position.py). */
export const NOT_FOLLOWED =
  'A profit or a loss is followed on NSE and BSE positions only for now. Set a price alert on this contract instead.'

/** A position an alert can be set on: open, on NSE or BSE, not a sale of holdings. */
export function canWatch(position: Position): boolean {
  const { exchange, product } = position
  const quantity = quantityOf(position)
  return (
    quantity !== 0 &&
    isCovered(exchange) &&
    !isOther(exchange) &&
    !(product === 'CNC' && quantity < 0)
  )
}

/** The most the service takes, in rupees: 100 crore. */
const MOST = 1_000_000_000
/** Plain digits, commas between them, and at most two decimals (grain.TYPED, then paise). */
const TYPED = /^(?:\d+(?:,\d+)*(?:\.\d{0,2})?|\.\d{1,2})$/

/** The typed amount in rupees, or null when it is not one the service would take. */
export function amountOf(text: string): number | null {
  const typed = text.trim()
  if (!TYPED.test(typed)) return null
  const value = Number(typed.replace(/,/g, ''))
  return value > 0 && value <= MOST ? value : null
}

export const amountWords = (side: PositionForm['side']): string =>
  `Enter the ${side} in rupees, a number above 0.`

/** Whether a position's figure now is already past the amount: the alert then goes at once. */
export function reached(own: Pick<PositionForm, 'side' | 'amount'>, pnl: number | null): boolean {
  const amount = amountOf(own.amount)
  if (amount === null || pnl === null) return false
  return own.side === 'profit' ? pnl >= amount : pnl <= -amount
}

/** A delivery buy leaves the positions by itself, and its alert ends with that. */
const TO_HOLDINGS =
  ' A delivery buy moves to your holdings by the next trading day, and the alert ends then.'

export const POSITION: KindPart<PositionForm> = {
  label: 'Profit or loss',
  start: { frequency: 'once', candle: 'day', cooldown: 0 },
  onceADay: true,
  blank: { side: 'profit', amount: '', product: null },
  from: (params) => {
    const { side, amount, product } = params as PositionParams
    return { side, amount, product }
  },
  params: ({ side, amount, product }) => {
    const typed = amountOf(amount)
    // As the service stores it, so a save whose answer was lost is found again by the same params.
    return { side, amount: typed === null ? amount.trim() : String(typed), product: product ?? '' }
  },
  problem: ({ side, amount, product }) => {
    if (product === null) return { field: 'product', text: 'Pick one of your open positions.' }
    return amountOf(amount) === null ? { field: 'amount', text: amountWords(side) } : null
  },
  shown: () => ['product', 'side', 'amount'],
  rare: 'elsewhere',
  off: (_symbol, exchange) => (isOther(exchange) ? NOT_FOLLOWED : undefined),
  note: ({ product }) =>
    `The figure is the one Positions shows for this position, with what was booked on it today, and it is checked on every trade. The alert ends when the position is closed; one opened later is not it.${product === 'CNC' ? TO_HOLDINGS : ''}`,
  looks: (params) => ((params as PositionParams).side === 'profit' ? 'at_or_above' : 'at_or_below'),
}
