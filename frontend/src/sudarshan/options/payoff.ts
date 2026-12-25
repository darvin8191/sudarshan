/**
 * A payoff on the phone (M11.7, N11.1), free of React and of any clock: positions held, or legs
 * picked on the chain, as one result line across the underlying's prices. Vectors in
 * `payoff.vectors.json` pin every rule here.
 *
 * - The arithmetic is upstream's `lib/strategyMath.ts`, imported and never copied: this file only
 *   turns what the phone holds into its legs and reads its answer. A change upstream shows in the
 *   vectors.
 * - The expiry line is the result when the nearest expiry among the legs stops trading: each of
 *   that expiry's options at its intrinsic value. A leg of a later expiry is valued at its own IV
 *   on that day; with no IV it too is taken at intrinsic value, and the summary says so.
 * - The line for today is drawn only when every option has an IV. Otherwise the expiry line stands
 *   alone and `todayWhy` says which leg has none.
 * - A quantity that is not whole lots is left out in words, never rounded.
 * - Money is rounded to the paisa and a slope that never ends is `Infinity`, shown as "not limited".
 */
import { impliedVolatility } from '@/lib/optionGreeks'
import { computePayoff, nearestLegDays, type StrategyLeg, totalPnlAt } from '@/lib/strategyMath'
import { type Contract, contractOf } from '@/sudarshan/chart/combination'
import { contractWords, formatAmount, formatRupees, toNumber } from '@/sudarshan/dashboard/format'
import { timeValueEnds } from './settled'

const DAY_MS = 86_400_000
const YEAR_MS = 365 * DAY_MS
const MONTHS = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']

/** The most legs one payoff takes from the chain's picks (the combination's own cap). */
export const MAX_PICKS = 4
/** The most lots one picked leg takes. */
export const MAX_LOTS = 5
/** Points the line is worked out at, beside every strike and break-even. */
export const STEPS = 120

/** One leg of a payoff. */
export interface PayoffLeg {
  /** EXCHANGE:SYMBOL, the market-data key. */
  key: string
  exchange: string
  symbol: string
  contract: Contract & { expiry: string; right: 'CE' | 'PE' | 'FUT' }
  /** 1 bought, -1 sold. */
  side: 1 | -1
  lots: number
  lotSize: number
  /** What it was taken at, per unit: the average of a position, the last price of a pick. */
  price: number
  /** Its last price, per unit; null when none has come. */
  last: number | null
  /** Its IV in percent; null when it has none. Never used for a future. */
  iv: number | null
  /** When the contract stops trading, epoch ms; null takes 15:30 in India on its expiry day. */
  stopsAt: number | null
  /** The contract's tick size, for the ticket a leg opens; null when not read. */
  tickSize: number | null
}

/** A row that could not become a leg, with why in a trader's words. */
export interface LeftOut {
  symbol: string
  words: string
}

export interface Legs {
  legs: PayoffLeg[]
  leftOut: LeftOut[]
}

/** What the chain knows of a contract that the positions book does not. */
export interface LegFacts {
  lot: number | null
  tick?: number | null
  last?: number | null
  iv?: number | null
  stopsAt?: number | null
}

/** A positions row as the book sends it (figures may arrive as text). */
export interface HeldRow {
  symbol: string
  exchange: string
  quantity: number | string
  average_price: number | string
  ltp?: number | string | null
}

const positive = (value: number | null | undefined): number | null =>
  typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : null

/** A derivative's contract, or null for a share or an index. */
export function derivativeOf(symbol: string): PayoffLeg['contract'] | null {
  const contract = contractOf(symbol)
  if (contract.expiry === null || contract.right === null) return null
  return { ...contract, expiry: contract.expiry, right: contract.right }
}

const nameOf = (symbol: string) => contractWords(symbol).name

/**
 * The open F&O positions of one underlying, every expiry, as legs: the side from the sign, the
 * price the average. `factsOf` gives each contract's lot size and, when the chain has them, its
 * last price, IV and stop.
 */
export function legsOfPositions(
  rows: readonly HeldRow[],
  underlying: string,
  factsOf: (key: string) => LegFacts | null
): Legs {
  const legs: PayoffLeg[] = []
  const leftOut: LeftOut[] = []
  const wanted = underlying.toUpperCase()
  for (const row of rows) {
    const contract = derivativeOf(row.symbol)
    if (!contract || contract.underlying !== wanted) continue
    const quantity = toNumber(row.quantity)
    if (quantity === null || quantity === 0) continue
    const exchange = row.exchange.toUpperCase()
    const symbol = row.symbol.toUpperCase()
    const key = `${exchange}:${symbol}`
    const facts = factsOf(key)
    const lot = positive(facts?.lot)
    const held = formatAmount(Math.abs(quantity), 0)
    if (lot === null) {
      leftOut.push({
        symbol,
        words: `${nameOf(symbol)} is left out: its lot size is not read yet.`,
      })
      continue
    }
    if (!Number.isInteger(Math.abs(quantity) / lot)) {
      leftOut.push({
        symbol,
        words: `${nameOf(symbol)} is left out: ${held} is not a whole number of lots of ${formatAmount(lot, 0)}.`,
      })
      continue
    }
    const average = positive(toNumber(row.average_price))
    if (average === null) {
      leftOut.push({ symbol, words: `${nameOf(symbol)} is left out: it has no average price.` })
      continue
    }
    legs.push({
      key,
      exchange,
      symbol,
      contract,
      side: quantity > 0 ? 1 : -1,
      lots: Math.abs(quantity) / lot,
      lotSize: lot,
      price: average,
      last: positive(facts?.last) ?? positive(toNumber(row.ltp)),
      iv: positive(facts?.iv),
      stopsAt: facts?.stopsAt ?? null,
      tickSize: positive(facts?.tick),
    })
  }
  return { legs, leftOut }
}

/** A leg picked on the chain: its side and how many lots. */
export interface Pick {
  exchange: string
  symbol: string
  side: 1 | -1
  lots: number
}

/** Picked legs as a payoff, each taken at its last price. A leg with no price yet is left out. */
export function legsOfPicks(
  picks: readonly Pick[],
  factsOf: (key: string) => LegFacts | null
): Legs {
  const legs: PayoffLeg[] = []
  const leftOut: LeftOut[] = []
  for (const pick of picks.slice(0, MAX_PICKS)) {
    const symbol = pick.symbol.toUpperCase()
    const exchange = pick.exchange.toUpperCase()
    const contract = derivativeOf(symbol)
    if (!contract) {
      leftOut.push({ symbol, words: `${symbol} is left out: it is not an option or a future.` })
      continue
    }
    const key = `${exchange}:${symbol}`
    const facts = factsOf(key)
    const lot = positive(facts?.lot)
    const last = positive(facts?.last)
    if (lot === null || last === null) {
      leftOut.push({
        symbol,
        words: `${nameOf(symbol)} is left out: its ${lot === null ? 'lot size' : 'price'} is not read yet.`,
      })
      continue
    }
    const lots = Number.isInteger(pick.lots) ? Math.min(MAX_LOTS, Math.max(1, pick.lots)) : 1
    legs.push({
      key,
      exchange,
      symbol,
      contract,
      side: pick.side,
      lots,
      lotSize: lot,
      price: last,
      last,
      iv: positive(facts?.iv),
      stopsAt: facts?.stopsAt ?? null,
      tickSize: positive(facts?.tick),
    })
  }
  return { legs, leftOut }
}

// ---- the address ---------------------------------------------------------------------------------

const LEG = /^([A-Z_]{2,12}):([A-Z0-9&_.-]{1,60})(?:\*([+-]?\d{1,2}))?$/

/**
 * Picks from an address: `NFO:NIFTY17NOV2625900CE*1,NFO:NIFTY17NOV2626000CE*-2` (EXCHANGE:SYMBOL
 * times lots, minus for sold; the combination chart's own form). Null when nothing can be read; a
 * part that cannot be read is dropped, as are legs of another underlying than the first's.
 */
export function readPicks(text: string | null): Pick[] | null {
  const picks: Pick[] = []
  const seen = new Set<string>()
  let underlying: string | null = null
  for (const part of (text ?? '').split(',')) {
    const found = LEG.exec(part.trim().toUpperCase())
    if (!found) continue
    const [, exchange, symbol, factor] = found
    const signed = factor === undefined ? 1 : Number(factor)
    const contract = derivativeOf(symbol)
    if (!contract || signed === 0 || Math.abs(signed) > MAX_LOTS) continue
    if (underlying !== null && contract.underlying !== underlying) continue
    if (seen.has(`${exchange}:${symbol}`)) continue
    seen.add(`${exchange}:${symbol}`)
    underlying = contract.underlying
    picks.push({ exchange, symbol, side: signed < 0 ? -1 : 1, lots: Math.abs(signed) })
    if (picks.length === MAX_PICKS) break
  }
  return picks.length ? picks : null
}

/** The address's `legs` for these picks. */
export function picksText(picks: readonly Pick[]): string {
  return picks.map((each) => `${each.exchange}:${each.symbol}*${each.side * each.lots}`).join(',')
}

/** `/options?view=payoff&...`: held positions of an underlying, or picked legs. */
export function payoffPath(
  of: { exchange: string; underlying: string } | { picks: readonly Pick[] }
): string {
  const query = new URLSearchParams({ view: 'payoff' })
  if ('picks' in of) query.set('legs', picksText(of.picks))
  else {
    query.set('x', of.exchange)
    query.set('u', of.underlying)
    query.set('from', 'positions')
  }
  return `/options?${query.toString()}`
}

// ---- the IV of a leg the chain's window does not price ---------------------------------------------

/**
 * A leg's IV in percent from its own price, Black-76 on the forward given (the chain's own
 * method); null when the price cannot be inverted.
 */
export function ivOfPrice({
  price,
  right,
  strike,
  forward,
  stopsAt,
  now,
}: {
  price: number | null
  right: 'CE' | 'PE'
  strike: number
  forward: number | null
  stopsAt: number
  now: number
}): number | null {
  if (price === null || forward === null) return null
  const years = (timeValueEnds(stopsAt) - now) / YEAR_MS
  const sigma = impliedVolatility(price, right === 'CE' ? 'c' : 'p', forward, strike, years, 0)
  return sigma !== null && Number.isFinite(sigma) && sigma > 0 ? sigma * 100 : null
}

// ---- the summary -------------------------------------------------------------------------------

/** 15:30 in India on an ISO day, epoch ms: when a contract stops if nobody said otherwise. */
export const dayStop = (iso: string) => Date.parse(`${iso}T10:00:00Z`)

const stopOf = (leg: PayoffLeg) => leg.stopsAt ?? dayStop(leg.contract.expiry)

/** "2026-11-17" as upstream's legs carry it: "17NOV26". */
function upstreamExpiry(iso: string): string {
  const [year, month, day] = iso.split('-')
  return `${day}${MONTHS[Number(month) - 1]}${year.slice(2)}`
}

/** Our leg as upstream's arithmetic reads it. */
export function strategyLeg(
  leg: PayoffLeg,
  at: { spot: number; forward?: number | null; nearest: string }
): StrategyLeg {
  const option = leg.contract.right !== 'FUT'
  return {
    id: leg.key,
    segment: option ? 'OPTION' : 'FUTURE',
    side: leg.side === 1 ? 'BUY' : 'SELL',
    lots: leg.lots,
    lotSize: leg.lotSize,
    expiry: upstreamExpiry(leg.contract.expiry),
    strike: option ? (leg.contract.strike ?? undefined) : undefined,
    optionType: option ? (leg.contract.right as 'CE' | 'PE') : undefined,
    price: leg.price,
    iv: option ? (leg.iv ?? 0) : 0,
    active: true,
    symbol: leg.symbol,
    exchange: leg.exchange,
    expiryTs: timeValueEnds(stopOf(leg)) / 1000,
    // The chain's forward is the nearest expiry's: only its legs are pinned to it.
    ...(option && leg.contract.expiry === at.nearest && positive(at.forward) !== null
      ? { referenceUnderlying: at.spot, forwardPrice: at.forward as number }
      : {}),
  }
}

export interface PayoffPoint {
  price: number
  expiry: number
  /** The result today at this price; null when the line for today is not drawn. */
  today: number | null
}

export interface PayoffSummary {
  /** The expiry the line is valued at: the nearest among the legs, ISO. */
  expiry: string
  /** More than one expiry among the legs. */
  expiries: number
  points: PayoffPoint[]
  /** The prices the line spans. */
  range: [number, number]
  breakevens: number[]
  /** `Infinity` when it is not limited. */
  maxProfit: number
  /** A loss is negative; `-Infinity` when it is not limited. */
  maxLoss: number
  /** The result at expiry if the underlying stops where it is now. */
  atSpot: number
  /** What the legs make or lose at their last prices; null while a leg has none. */
  marked: number | null
  today: boolean
  /** Why the line for today is not drawn, in a trader's words; null when it is. */
  todayWhy: string | null
  /** A leg of a later expiry had no IV and was taken at intrinsic value: said on screen. */
  laterWhy: string | null
}

const paise = (value: number) => (Number.isFinite(value) ? Math.round(value * 100) / 100 : value)

/**
 * The prices a line spans: every strike, every break-even and the spot, with room either side.
 * `previous` is kept while it still holds them all with the spot in its middle three fifths, so
 * the axis does not move under the reader with every tick.
 */
export function rangeFor(
  marks: readonly number[],
  spot: number,
  previous: readonly [number, number] | null = null
): [number, number] {
  const all = [spot, ...marks.filter((value) => Number.isFinite(value) && value > 0)]
  const low = Math.min(...all)
  const high = Math.max(...all)
  if (previous) {
    const [lo, hi] = previous
    const edge = (hi - lo) * 0.05
    const inner = (hi - lo) * 0.2
    if (low >= lo + edge && high <= hi - edge && spot >= lo + inner && spot <= hi - inner)
      return [lo, hi]
  }
  const half = Math.max((high - low) * 0.85, spot * 0.006)
  const middle = (low + high) / 2
  return [Math.max(0, middle - half), middle + half]
}

/**
 * The payoff of these legs with the underlying at `spot`. Null with no leg or no spot.
 * `forward` is the chain's forward for the nearest expiry, when it has one.
 */
export function summary(
  legs: readonly PayoffLeg[],
  spot: number | null,
  now: number,
  {
    forward = null,
    keep = null,
  }: {
    forward?: number | null
    /** The span drawn before: kept while everything still fits it (`rangeFor`). */
    keep?: readonly [number, number] | null
  } = {}
): PayoffSummary | null {
  if (legs.length === 0 || spot === null || !(spot > 0)) return null
  const expiries = [...new Set(legs.map((leg) => leg.contract.expiry))].sort()
  const first = [...legs].sort((a, b) => stopOf(a) - stopOf(b))[0]
  const nearest = first.contract.expiry
  const mine = legs.map((leg) => strategyLeg(leg, { spot, forward, nearest }))
  const clock = new Date(now)
  const days = nearestLegDays(mine, clock)

  const options = legs.filter((leg) => leg.contract.right !== 'FUT')
  const noIv = options.find((leg) => leg.iv === null)
  const over = days <= 0
  const today = !over && noIv === undefined
  const todayWhy = today
    ? null
    : over
      ? now < stopOf(first)
        ? 'What these contracts settle at was fixed at 15:30, so the expiry line is the result.'
        : 'These contracts have stopped trading, so the expiry line is the result.'
      : `The line for today needs every option's IV. ${nameOf((noIv as PayoffLeg).symbol)} has none yet, so only the expiry line is drawn.`
  const later = options.find((leg) => leg.contract.expiry !== nearest && leg.iv === null)
  const laterWhy = later
    ? `${nameOf(later.symbol)} expires later and has no IV yet: it is taken at its intrinsic value.`
    : null

  const strikes = options.flatMap((leg) => (leg.contract.strike ? [leg.contract.strike] : []))
  const rough = computePayoff(mine, spot, days, 0, [spot * 0.8, spot * 1.2], 8, 0, 0, clock)
  const span = rangeFor([...strikes, ...rough.breakevens], spot, keep)
  const result = computePayoff(mine, spot, days, 0, span, STEPS, 0, 0, clock)
  const points = result.samples
    .filter((sample) => sample.underlying >= span[0] && sample.underlying <= span[1])
    .map((sample) => ({
      price: sample.underlying,
      expiry: paise(sample.expiry),
      today: today ? paise(sample.tplus0) : null,
    }))
  const marked = legs.every((leg) => leg.last !== null)
    ? paise(
        legs.reduce(
          (total, leg) =>
            total + leg.side * ((leg.last as number) - leg.price) * leg.lots * leg.lotSize,
          0
        )
      )
    : null
  return {
    expiry: nearest,
    expiries: expiries.length,
    points,
    range: span,
    breakevens: result.breakevens.filter((value) => value > 0).map(paise),
    maxProfit: paise(result.maxProfit),
    maxLoss: paise(result.maxLoss),
    atSpot: paise(totalPnlAt(mine, spot, days, 0, 0, clock)),
    marked,
    today,
    todayWhy,
    laterWhy,
  }
}

/** "₹3,627.00", or "not limited" for a slope that never ends. A loss is said as its size. */
export function limitWords(value: number): string {
  return Number.isFinite(value) ? formatRupees(Math.abs(value)) : 'not limited'
}

/** "Buy 1 x 25,900 CE": a leg as its chip says it. */
export function legWords(leg: Pick | PayoffLeg): string {
  const name = nameOf(leg.symbol).split(' ').slice(1).join(' ') || leg.symbol
  return `${leg.side === 1 ? 'Buy' : 'Sell'} ${leg.lots} x ${name}`
}

// ---- positions by underlying ---------------------------------------------------------------------

export interface PositionGroup<T> {
  underlying: string
  /** Some row of it is an option or a future. */
  derivatives: boolean
  rows: T[]
  /** The rows' own P&L added up; null when a row has none. */
  pnl: number | null
}

/**
 * Positions by underlying: the groups holding an option or a future first, each group in the
 * order its first row came, the rows in their own order inside it. A share groups with its own
 * derivatives.
 */
export function groupsOf<T extends { symbol: string }>(
  rows: readonly T[],
  pnlOf: (row: T) => number | null
): PositionGroup<T>[] {
  const groups = new Map<string, PositionGroup<T>>()
  for (const row of rows) {
    const contract = contractOf(row.symbol)
    let group = groups.get(contract.underlying)
    if (!group) {
      group = { underlying: contract.underlying, derivatives: false, rows: [], pnl: 0 }
      groups.set(contract.underlying, group)
    }
    group.rows.push(row)
    if (contract.right !== null) group.derivatives = true
    const pnl = pnlOf(row)
    group.pnl = group.pnl === null || pnl === null ? null : group.pnl + pnl
  }
  const all = [...groups.values()]
  return [...all.filter((group) => group.derivatives), ...all.filter((group) => !group.derivatives)]
}

/** The line's result at any price in its span, between the points either side of it. */
export function resultAt(
  points: readonly PayoffPoint[],
  price: number
): { expiry: number; today: number | null } | null {
  if (points.length === 0) return null
  const last = points.length - 1
  if (price <= points[0].price) return { expiry: points[0].expiry, today: points[0].today }
  if (price >= points[last].price) return { expiry: points[last].expiry, today: points[last].today }
  const after = points.findIndex((point) => point.price >= price)
  const a = points[after - 1]
  const b = points[after]
  const share = (price - a.price) / (b.price - a.price)
  const between = (from: number, to: number) => paise(from + (to - from) * share)
  return {
    expiry: between(a.expiry, b.expiry),
    today: a.today !== null && b.today !== null ? between(a.today, b.today) : null,
  }
}

// ---- trading picked legs, and their margin (N11.3) -------------------------------------------------

/** The order the legs' tickets open in: every bought leg before any sold one, each in its place. */
export function tradeOrder<T extends { side: 1 | -1 }>(legs: readonly T[]): T[] {
  return [...legs.filter((leg) => leg.side === 1), ...legs.filter((leg) => leg.side === -1)]
}

/** One leg as the margin calculator takes it: a market order for its quantity. */
export interface MarginRow {
  symbol: string
  exchange: string
  action: 'BUY' | 'SELL'
  quantity: string
  product: string
  pricetype: 'MARKET'
  price: '0'
  trigger_price: '0'
}

/**
 * The legs as one list for the margin calculator, so a hedge is priced with what it hedges. Each
 * leg in the product its ticket would open with (v0.25.0: a held leg's own product), `productOf`.
 */
export function marginRows(
  legs: readonly PayoffLeg[],
  productOf: (leg: PayoffLeg) => string | undefined
): MarginRow[] {
  return legs.map((leg) => ({
    symbol: leg.symbol,
    exchange: leg.exchange,
    action: leg.side === 1 ? 'BUY' : 'SELL',
    quantity: String(leg.lots * leg.lotSize),
    product: productOf(leg) ?? 'NRML',
    pricetype: 'MARKET',
    price: '0',
    trigger_price: '0',
  }))
}
