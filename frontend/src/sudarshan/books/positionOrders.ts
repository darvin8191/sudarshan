/**
 * The order ticket a position's Stop, Target and Exit part open with (M5.20,
 * N9). Pure: every input is an argument, nothing is read and nothing is sent.
 * What it returns is only where the app's own order ticket starts; the trader
 * changes any of it there, and the ticket sends what its boxes hold.
 *
 * - Side: SELL for a long, BUY for a short. Product: the position's own.
 * - Quantity: what is held less what working orders of that kind already cover
 *   (`cover.ts`), in whole lots. Nothing left to cover: no ticket.
 * - Stop: 20% from the average for an option (below it for one bought, above
 *   it for one sold), 1% for anything else, or the distance last used. An
 *   option's stop is a stop-limit whose limit is 1% past the trigger and at
 *   least 50 paise, never inside it; a future's or a share's is SL-M.
 * - Target: a LIMIT the same distance the other way.
 * - Exit part: a LIMIT at the last price for one lot (one share in cash).
 *
 * Prices are worked as whole numbers (ten-thousandths of a rupee), so a tick of
 * 0.05 or of 0.0025 lands exactly. `positionOrders.vectors.json` is the contract.
 */

const UNIT = 10_000
const whole = (price: number): number => Math.round(price * UNIT)
const back = (units: number): number => units / UNIT

/** The tick used when the instrument's own is not usable. */
const DEFAULT_TICK = 0.05
/** An option's stop and target start this far from the average; anything else's this far. */
export const OPTION_DISTANCE = 0.2
export const OTHER_DISTANCE = 0.01
/** A remembered distance outside these is not used: it was a slip, not a habit. */
export const MIN_DISTANCE = 0.001
export const MAX_DISTANCE = 0.9
/** A stop-limit's limit is this share of the trigger past it, and at least this many rupees. */
const LIMIT_SHARE = 0.01
const LIMIT_FLOOR = 0.5

export type Side = 'BUY' | 'SELL'
export type TicketKind = 'stop' | 'target' | 'part'

/** What the rule reads of a position. */
export interface HeldPosition {
  symbol: string
  exchange: string
  product: string
  /** Signed: above 0 long, below 0 short. */
  quantity: number
  average_price: number
}

export interface ContractSizes {
  lotSize: number
  tickSize: number
}

/** Where the ticket starts. `price` and `triggerPrice` are present only for a type that carries them. */
export interface PositionOrder {
  kind: TicketKind
  action: Side
  quantity: number
  product: string
  priceType: 'LIMIT' | 'SL' | 'SL-M'
  price?: number
  triggerPrice?: number
}

const CASH = new Set(['NSE', 'BSE'])

/** An option contract, by its name: a strike and CE or PE on a derivatives exchange. */
export function isOption(symbol: string, exchange: string): boolean {
  return !CASH.has(exchange.toUpperCase()) && /\d(CE|PE)$/.test(symbol.toUpperCase())
}

/** The distance a ticket starts with: the one last used if it is sane, else the segment's own. */
export function startDistance(option: boolean, remembered?: number | null): number {
  if (
    typeof remembered === 'number' &&
    Number.isFinite(remembered) &&
    remembered >= MIN_DISTANCE &&
    remembered <= MAX_DISTANCE
  ) {
    return remembered
  }
  return option ? OPTION_DISTANCE : OTHER_DISTANCE
}

function tickOf(contract: ContractSizes): number {
  const tick = whole(contract.tickSize)
  return tick > 0 ? tick : whole(DEFAULT_TICK)
}

/** Snapped to the tick: down, up or to the nearest; never below one tick. */
function snap(units: number, tick: number, way: 'down' | 'up' | 'near'): number {
  const steps = units / tick
  const snapped =
    (way === 'down' ? Math.floor(steps) : way === 'up' ? Math.ceil(steps) : Math.round(steps)) *
    tick
  return Math.max(tick, snapped)
}

/**
 * The limit a stop-limit's trigger takes: 1% of the trigger past it and at
 * least 50 paise, snapped further from the trigger so it is never inside it (a
 * sell's limit below, a buy's above), and never under one tick.
 */
export function stopLimitFor(trigger: number, action: Side, tickSize: number): number {
  const tick = tickOf({ lotSize: 1, tickSize })
  const at = whole(trigger)
  const gap = Math.max(Math.round(at * LIMIT_SHARE), whole(LIMIT_FLOOR))
  return back(action === 'SELL' ? snap(at - gap, tick, 'down') : snap(at + gap, tick, 'up'))
}

/** What is left to cover, in whole lots; 0 when nothing is. */
function quantityLeft(position: HeldPosition, contract: ContractSizes, covered: number): number {
  const lot = contract.lotSize > 0 ? contract.lotSize : 1
  const left = Math.abs(position.quantity) - Math.max(0, covered)
  return left > 0 ? Math.floor(left / lot) * lot : 0
}

const usable = (position: HeldPosition): boolean =>
  Number.isFinite(position.quantity) &&
  position.quantity !== 0 &&
  Number.isFinite(position.average_price) &&
  position.average_price > 0

/** The stop ticket for a position, or null when it is covered already or cannot be worked out. */
export function stopTicket(
  position: HeldPosition,
  contract: ContractSizes,
  covered: number,
  prefs: { distance?: number | null } = {}
): PositionOrder | null {
  if (!usable(position)) return null
  const quantity = quantityLeft(position, contract, covered)
  if (quantity <= 0) return null
  const long = position.quantity > 0
  const option = isOption(position.symbol, position.exchange)
  const distance = startDistance(option, prefs.distance)
  const tick = tickOf(contract)
  const action: Side = long ? 'SELL' : 'BUY'
  const average = whole(position.average_price)
  // Away from the price: a sell stop's trigger down, a buy stop's up.
  const trigger = back(
    long
      ? snap(Math.round(average * (1 - distance)), tick, 'down')
      : snap(Math.round(average * (1 + distance)), tick, 'up')
  )
  const base = { kind: 'stop' as const, action, quantity, product: position.product }
  if (!option) return { ...base, priceType: 'SL-M', triggerPrice: trigger }
  return {
    ...base,
    priceType: 'SL',
    triggerPrice: trigger,
    price: stopLimitFor(trigger, action, contract.tickSize),
  }
}

/** The target ticket: a LIMIT the stop's distance the other way. */
export function targetTicket(
  position: HeldPosition,
  contract: ContractSizes,
  covered: number,
  prefs: { distance?: number | null } = {}
): PositionOrder | null {
  if (!usable(position)) return null
  const quantity = quantityLeft(position, contract, covered)
  if (quantity <= 0) return null
  const long = position.quantity > 0
  const distance = startDistance(isOption(position.symbol, position.exchange), prefs.distance)
  const average = whole(position.average_price)
  const price = back(
    snap(Math.round(average * (long ? 1 + distance : 1 - distance)), tickOf(contract), 'near')
  )
  return {
    kind: 'target',
    action: long ? 'SELL' : 'BUY',
    quantity,
    product: position.product,
    priceType: 'LIMIT',
    price,
  }
}

/** Exit part: a LIMIT at the last price for one lot; null when no last price is known. */
export function partTicket(
  position: HeldPosition,
  contract: ContractSizes,
  ltp: number | null | undefined
): PositionOrder | null {
  if (!usable(position) || typeof ltp !== 'number' || !Number.isFinite(ltp) || ltp <= 0) return null
  const lot = contract.lotSize > 0 ? contract.lotSize : 1
  return {
    kind: 'part',
    action: position.quantity > 0 ? 'SELL' : 'BUY',
    quantity: Math.min(lot, Math.abs(position.quantity)),
    product: position.product,
    priceType: 'LIMIT',
    price: back(snap(whole(ltp), tickOf(contract), 'near')),
  }
}

/** The price an order would close at: a stop's trigger, a limit's price. */
export function closingPrice(order: {
  priceType: string
  price?: number
  triggerPrice?: number
}): number | null {
  const at =
    order.priceType === 'SL' || order.priceType === 'SL-M' ? order.triggerPrice : order.price
  return typeof at === 'number' && Number.isFinite(at) && at > 0 ? at : null
}

/**
 * What closing `quantity` at `price` makes (above 0) or loses (below 0) against
 * the average, in paise: for a long (price - average) x quantity, for a short
 * the other way round.
 */
export function outcome(
  order: { quantity: number; price: number },
  average: number,
  long: boolean
): number {
  const move = whole(order.price) - whole(average)
  return Math.round(((long ? move : -move) * order.quantity) / (UNIT / 100))
}

/** How far a placed stop or target stood from the average, as a share of it: what is remembered. */
export function distanceUsed(price: number, average: number): number | null {
  if (!(price > 0) || !(average > 0)) return null
  const distance = Math.abs(price - average) / average
  return distance >= MIN_DISTANCE && distance <= MAX_DISTANCE ? Number(distance.toFixed(4)) : null
}

/**
 * What the ticket is told when it opens from a position (the ticket's one
 * marked prop): the position's average and signed size, for the line under the
 * ticket, and whether a stop-limit's limit follows its trigger until the price
 * box is touched.
 */
export interface PositionTicket {
  kind: TicketKind
  average: number
  /** Signed quantity held. */
  held: number
  limitFollowsTrigger: boolean
  /** What it is held as, where the ticket lets the order's own be changed. */
  product?: string
  exchange?: string
  beside?: BesidePosition | null
}

/** What else the books show that weighs on an exit of the position; null when not read. */
export interface BesidePosition {
  /** What its other working stops and targets already close. */
  resting: number
  /** The underlying's name when the account has also sold another contract of it: this may cover it. */
  sold: string | null
}

/** Whether an order in this product, on this exchange, can close the position it was opened from. */
export function sameHolding(
  from: Pick<PositionTicket, 'product' | 'exchange'>,
  order: { product?: string; exchange?: string }
): boolean {
  const same = (held?: string, asked?: string) =>
    held === undefined || asked === undefined || held.toUpperCase() === asked.toUpperCase()
  return same(from.product, order.product) && same(from.exchange, order.exchange)
}

export function ticketNote(
  position: HeldPosition,
  order: PositionOrder,
  beside: BesidePosition | null = null
): PositionTicket {
  return {
    kind: order.kind,
    average: position.average_price,
    held: position.quantity,
    limitFollowsTrigger: order.priceType === 'SL',
    product: position.product,
    exchange: position.exchange,
    beside,
  }
}

/** The order ticket's own props for a position's order: where it starts, never what it sends. */
export function ticketProps(
  position: HeldPosition,
  contract: ContractSizes,
  order: PositionOrder,
  beside: BesidePosition | null = null
) {
  return {
    symbol: position.symbol,
    exchange: position.exchange,
    action: order.action,
    quantity: order.quantity,
    lotSize: contract.lotSize,
    tickSize: contract.tickSize,
    product: order.product as 'MIS' | 'NRML' | 'CNC',
    priceType: order.priceType,
    price: order.price,
    triggerPrice: order.triggerPrice,
    fromPosition: ticketNote(position, order, beside),
  }
}
