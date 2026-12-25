/**
 * The picked legs placed from one confirmation (M11.7), free of React: what is asked of the server
 * (`POST /sudarshan/books/api/legs`, sudarshan/books/legs.py) and what its answer says in a
 * trader's words. The server decides, sends one leg at a time and stops at the first that does not
 * go; nothing here sends anything.
 */
import { withoutCode } from '@/sudarshan/books/sendOutcome'
import { formatAmount, formatRupees } from '@/sudarshan/dashboard/format'
import { legWords, type PayoffLeg, tradeOrder } from './payoff'

export type PriceRule = 'MARKET' | 'LIMIT'

/** One leg as it is asked: what the confirmation showed, to the paisa. */
export interface SetLeg {
  exchange: string
  symbol: string
  action: 'BUY' | 'SELL'
  quantity: number
  product: string
  pricetype: PriceRule
  price: number
}

/** The legs in the order they go, bought ones first, each in its own product and at its price. */
export function setOf(
  legs: readonly PayoffLeg[],
  rule: PriceRule,
  productOf: (leg: PayoffLeg) => string,
  priceOf: (leg: PayoffLeg) => number
): SetLeg[] {
  return tradeOrder(legs).map((leg) => ({
    exchange: leg.exchange,
    symbol: leg.symbol,
    action: leg.side === 1 ? 'BUY' : 'SELL',
    quantity: leg.lots * leg.lotSize,
    product: productOf(leg),
    pricetype: rule,
    price: rule === 'LIMIT' ? priceOf(leg) : 0,
  }))
}

/** What became of one leg, as the server says it. */
export type LegState =
  | 'waiting'
  | 'sending'
  | 'sent'
  | 'working'
  | 'part'
  | 'filled'
  | 'refused'
  | 'cancelled'
  | 'unconfirmed'
  | 'not_sent'
const STATES = new Set<string>([
  'waiting',
  'sending',
  'sent',
  'working',
  'part',
  'filled',
  'refused',
  'cancelled',
  'unconfirmed',
  'not_sent',
])

export interface ToldLeg extends SetLeg {
  state: LegState
  filled: number
  average: number
  /** Its order has ended: nothing more fills. */
  over: boolean
  /** The broker's own words for a refusal. */
  said: string
}

/** A set as the server's record has it. */
export interface SetTold {
  request: string
  /** Epoch ms. */
  at: number
  done: boolean
  /** Why it stopped; '' while it goes on, and when every leg went. */
  stopped: string
  stoppedAt: number | null
  legs: ToldLeg[]
}

const number = (value: unknown): number =>
  typeof value === 'number' && Number.isFinite(value) ? value : 0
const text = (value: unknown): string => (typeof value === 'string' ? value : '')

/** The server's answer, or null when it is not one: an unknown shape is never read as "nothing went". */
export function readTold(body: unknown): SetTold | null {
  if (typeof body !== 'object' || body === null) return null
  const said = body as Record<string, unknown>
  if (said.status !== 'success' || !Array.isArray(said.legs) || typeof said.request !== 'string')
    return null
  const legs: ToldLeg[] = []
  for (const each of said.legs) {
    const row = each as Record<string, unknown>
    if (typeof row !== 'object' || row === null || !STATES.has(text(row.state))) return null
    legs.push({
      exchange: text(row.exchange),
      symbol: text(row.symbol),
      action: row.action === 'SELL' ? 'SELL' : 'BUY',
      quantity: number(row.quantity),
      product: text(row.product),
      pricetype: row.pricetype === 'LIMIT' ? 'LIMIT' : 'MARKET',
      price: number(row.price),
      state: row.state as LegState,
      filled: number(row.filled),
      average: number(row.average),
      over: row.over === true,
      said: text(row.said),
    })
  }
  return {
    request: said.request,
    at: number(said.at) * 1000,
    done: said.done === true,
    stopped: text(said.stopped),
    stoppedAt: typeof said.stopped_at === 'number' ? said.stopped_at : null,
    legs,
  }
}

const units = (quantity: number) => formatAmount(quantity, 0)

/** What became of a leg, in words: never by colour alone, never a code. */
export function stateWords(leg: ToldLeg, sandbox: boolean): string {
  switch (leg.state) {
    case 'waiting':
      return 'Waiting for its turn'
    case 'sending':
      return 'Sending'
    case 'sent':
      return 'Sent: Orders does not show it yet'
    case 'working':
      return leg.pricetype === 'LIMIT'
        ? `In Orders, waiting for ${formatRupees(leg.price)}`
        : 'In Orders, not filled yet'
    case 'part':
      return `Filled ${units(leg.filled)} of ${units(leg.quantity)}${leg.over ? ', the rest has ended' : ' so far'}`
    case 'filled':
      return leg.average > 0 ? `Filled at ${formatRupees(leg.average)}` : 'Filled'
    case 'refused': {
      const why = withoutCode(leg.said)
      return why ? `Refused: ${why}` : 'Refused'
    }
    case 'cancelled':
      return 'Cancelled before it filled'
    case 'unconfirmed':
      return `Not confirmed: it may have reached ${sandbox ? 'the sandbox' : 'Upstox'}`
    case 'not_sent':
      return 'Not sent'
  }
}

/** The legs of an answer that hold something: filled, whole or in part. */
export const filledLegs = (told: SetTold): ToldLeg[] => told.legs.filter((leg) => leg.filled > 0)

/** Whether an order of this leg may be at the broker: it was sent and not refused. */
export const mayHaveGone = (leg: ToldLeg): boolean =>
  !['waiting', 'not_sent', 'refused'].includes(leg.state)

/** "Buy 1 x 25,900 CE" for a leg of an answer; its symbol when the picks no longer hold it. */
export function toldName(leg: ToldLeg, legs: readonly PayoffLeg[]): string {
  const picked = legs.find((each) => each.exchange === leg.exchange && each.symbol === leg.symbol)
  return picked ? legWords(picked) : `${leg.action === 'BUY' ? 'Buy' : 'Sell'} ${leg.symbol}`
}

/** Why a set ended as it did, and what to do next. */
export function endWords(told: SetTold, legs: readonly PayoffLeg[], sandbox: boolean): string {
  const at = told.stoppedAt === null ? undefined : told.legs[told.stoppedAt]
  const name = at ? toldName(at, legs) : 'a leg'
  const where = sandbox ? 'the sandbox' : 'Upstox'
  switch (told.stopped) {
    case '': {
      const waits = told.legs.filter((leg) => leg.state !== 'filled')
      return waits.length === 0
        ? 'Every leg is filled.'
        : `Every leg was sent. ${waits.map((leg) => toldName(leg, legs)).join(', ')} ${waits.length === 1 ? 'has' : 'have'} not filled whole yet: see Orders.`
    }
    case 'refused':
      return `Stopped: ${name} was refused, so nothing after it was sent.`
    case 'cancelled':
      return `Stopped: ${name} ended before it filled whole, so nothing after it was sent.`
    case 'unconfirmed':
      return at
        ? `Stopped: ${name} is not confirmed. It may have reached ${where}, so nothing after it was sent. Check Orders before placing it again.`
        : `This set is not confirmed: some of it may have reached ${where}. Check Orders before placing any leg again.`
    case 'not_filled':
      return `Stopped: ${name} has not filled whole, so no sold leg was sent. Its order still waits: change it or cancel it in Orders.`
    case 'not_read':
      return `Stopped: Orders did not show ${name} in time, so nothing after it was sent. Check Orders before placing any leg again.`
    case 'too_slow':
      return `Stopped: ${where} took too long, so ${name} and the legs after it were not sent.`
    case 'exiting':
      return `Stopped: an exit of one of these contracts was sent meanwhile, so ${name} and the legs after it were not sent.`
    case 'limits':
      return 'Your risk limits refused these legs. Nothing was sent.'
    default:
      return 'Stopped before every leg was sent. Check Orders.'
  }
}
