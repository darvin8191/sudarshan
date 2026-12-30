import { TrendingDown, TrendingUp } from 'lucide-react'
import { roundToTick, tickDecimals } from '@/components/trading/PlaceOrderDialog'
import { units } from '@/sudarshan/books/cards/format'
import { soldFromHoldings } from '@/sudarshan/books/cover'
import { outcome, type PositionTicket, sameHolding } from '@/sudarshan/books/positionOrders'
import { formatAmount } from '@/sudarshan/dashboard/format'

/**
 * What an order opened from a position would make or lose (M5.20, N9.2): one line under the
 * ticket, from the boxes as they stand, against the position's average. "At ₹88.00 this closes
 * 65 for about ₹1,430 less than you paid." A stop is read at its trigger, a limit at its price, a
 * market order at the last price. Words only: the ticket and what Place sends are unchanged.
 *
 * An order for more than is held says what the rest would do, since a closing order larger than
 * the position opens one the other way.
 */

export interface OutcomeFields {
  action: 'BUY' | 'SELL'
  priceType: string
  /** As typed; the order carries them on the tick, and so do these words. */
  price: number
  trigger: number
  quantity: number
  ltp: number | undefined
  tickSize: number
  /** Where the ticket lets them be changed: in another, the order closes nothing. */
  product?: string
  exchange?: string
}

export interface Outcome {
  text: string
  /** Made, lost or neither: the line's sign and colour go with its words. */
  tone: 'up' | 'down' | 'flat'
}

/** Whole rupees when the sum is whole, else to the paisa. */
function rupees(paise: number): string {
  const value = Math.abs(paise) / 100
  return `₹${formatAmount(value, Number.isInteger(value) ? 0 : 2)}`
}

/**
 * The sentence, or null when the ticket is not closing the position it opened from (the side
 * was switched to add to it, or the product or exchange to one it is not held in) or has no price
 * to read yet.
 */
export function outcomeText(from: PositionTicket, order: OutcomeFields): Outcome | null {
  const held = Math.abs(from.held)
  if (!(held > 0) || !(from.average > 0) || !(order.quantity > 0)) return null
  const long = from.held > 0
  if (order.action !== (long ? 'SELL' : 'BUY') || !sameHolding(from, order)) return null
  const type = order.priceType
  const raw =
    type === 'SL' || type === 'SL-M' ? order.trigger : type === 'LIMIT' ? order.price : order.ltp
  if (raw === undefined || !(raw > 0)) return null
  const at = roundToTick(raw, order.tickSize)
  const closes = Math.min(order.quantity, held)
  const paise = outcome({ quantity: closes, price: at }, from.average, long)
  const said = `₹${formatAmount(at, tickDecimals(order.tickSize))}`
  const where = type === 'MARKET' ? `At the last price ${said}` : `At ${said}`
  const basis = long ? 'you paid' : 'you received'
  // A long sold higher brings in more than was paid; a short bought back higher costs more
  // than was received.
  const more = long ? paise > 0 : paise < 0
  // For a short, "more than you received" is the loss and "less" the profit: said in words too
  // (v0.23.0 phone review L4), since it reads the other way round from a long.
  const named = long ? '' : paise > 0 ? ', a profit' : ', a loss'
  const result =
    paise === 0
      ? `for about what ${basis}`
      : `for about ${rupees(paise)} ${more ? 'more' : 'less'} than ${basis}${named}`
  const extra = order.quantity - closes
  // Delivery shares cannot be sold short: the rest can only be shares of an earlier day (E61).
  const shares = soldFromHoldings({ exchange: from.exchange, product: from.product, quantity: -1 })
  const does =
    long && shares
      ? 'can only come from your holdings'
      : `would open a new ${long ? 'short' : 'long'} position`
  const beyond = extra > 0 ? ` You hold ${units(held)}: the other ${units(extra)} ${does}.` : ''
  return {
    text: `${where} this closes ${units(closes)} ${result}.${beyond}`,
    tone: paise > 0 ? 'up' : paise < 0 ? 'down' : 'flat',
  }
}

const INK = {
  up: 'text-[color:var(--up)]',
  down: 'text-[color:var(--down)]',
  flat: 'text-[color:var(--text-secondary)]',
} as const

/** The line itself, with a sign beside its colour; `id` describes the Place button. */
export function OutcomeLine({ id, outcome: shown }: { id: string; outcome: Outcome }) {
  return (
    <output
      id={id}
      data-testid="ticket-outcome"
      data-tone={shown.tone}
      className={`flex items-start gap-1.5 text-[0.8125rem] leading-snug font-semibold ${INK[shown.tone]}`}
    >
      {shown.tone === 'up' && <TrendingUp aria-hidden="true" className="mt-0.5 size-4 shrink-0" />}
      {shown.tone === 'down' && (
        <TrendingDown aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
      )}
      <span>{shown.text}</span>
    </output>
  )
}
