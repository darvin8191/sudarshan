/**
 * What one Buy button stands for (D22): the contract, the lots and the limit it names. Pure. A
 * press sends the target that was on the button, never one worked out afterwards.
 */
import type { LegView } from '@/sudarshan/options/model'
import type { Product } from '@/sudarshan/ticket/productPref'
import type { BuyOrder } from './buys'
import { limitFor, type OrderKind, type PriceState, type Side, slippageRupees } from './rules'

export interface Target {
  side: Side
  strike: number
  symbol: string
  exchange: string
  ask: number | null
  kind: OrderKind
  /** The limit it goes at; null for a market order, and while there is no ask to set one from. */
  limit: number | null
  /** What that limit can cost over the ask, in rupees for the whole quantity. */
  slippage: number | null
  lots: number
  quantity: number
  product: Product
  price: PriceState
}

export function targetOf({
  side,
  strike,
  leg,
  lots,
  kind,
  step,
  product,
  price,
}: {
  side: Side
  strike: number
  leg: LegView
  lots: number
  kind: OrderKind
  step: number
  product: Product
  price: PriceState
}): Target {
  const quantity = lots * (leg.lot ?? 0)
  const ask = leg.ask !== null && leg.ask > 0 ? leg.ask : null
  const limit = kind === 'LIMIT' && ask !== null ? limitFor(ask, step, leg.tick) : null
  return {
    side,
    strike,
    symbol: leg.symbol,
    exchange: leg.exchange,
    ask,
    kind,
    limit,
    slippage: limit !== null && ask !== null ? slippageRupees(ask, limit, quantity) : null,
    lots,
    quantity,
    product,
    price,
  }
}

/** The order a target sends; null when it names nothing that can go. */
export function orderOf(target: Target): BuyOrder | null {
  if (target.quantity <= 0 || target.ask === null) return null
  if (target.kind === 'LIMIT' && target.limit === null) return null
  return {
    symbol: target.symbol,
    exchange: target.exchange,
    quantity: target.quantity,
    lots: target.lots,
    product: target.product,
    kind: target.kind,
    price: target.kind === 'LIMIT' ? target.limit : null,
  }
}

/** The most it can cost: the quantity at its limit, or about that much at the ask. */
export function costOf(target: Target): number | null {
  const each = target.limit ?? target.ask
  return each === null ? null : each * target.quantity
}
