/**
 * The alert form's arithmetic and words (M10.3), free of React. The engine counts every price
 * and level in paise (sudarshan/alerts/market/grain.py), so the form does too, with integers
 * only: a typed level becomes its upward and downward edges exactly (Decimal on the server,
 * BigInt here), and a feed price becomes paise by rounding half to even, as Python's round
 * does. The snap group of sudarshan/alerts/tests/market_vectors.json pins both sides.
 *
 * A currency contract moves in steps finer than a paisa (0.0025), so its prices are counted in
 * ten-thousandths, on both sides (M10.2, D10): `per` is how many of the units make a rupee.
 *
 * "Checks at" says where a level off the instrument's tick will be met, as the server's
 * words.checks_at says it on the saved alert; on the tick the form still shows the level as it
 * will be read ("Checks at ₹1,399.80" for "1,399.8").
 */
import type {
  AlertExchange,
  AlertKind,
  Candle,
  Frequency,
  MarketAlertsState,
  MarketDay,
  OtherExchange,
  PriceOp,
} from '@/api/marketAlerts'
import { formatPrice, formatRupees } from '@/sudarshan/dashboard/format'
import { contractParts, describe, isIndex, priceDecimals } from '@/sudarshan/watchlist/rows'
import type { OwnKind } from './kinds'

interface Exact {
  /** The digits, without the point. */
  units: bigint
  /** How many of them follow the point. */
  scale: number
}

/** A typed number: digits with an optional decimal part, Indian commas allowed. */
function exact(text: string | null | undefined): Exact | null {
  const clean = String(text ?? '')
    .trim()
    .replace(/,/g, '')
  const match = /^(\d*)(?:\.(\d*))?$/.exec(clean)
  if (!match || `${match[1]}${match[2] ?? ''}` === '') return null
  const fraction = match[2] ?? ''
  return { units: BigInt(`${match[1] || '0'}${fraction}`), scale: fraction.length }
}

/**
 * Whether typed text is a plain number the form may send: ASCII digits, Indian commas and at
 * most one '.', nothing else (no exponent, no '_', no digits of another script), or nothing at
 * all, which the server answers for. The server reads levels just as strictly.
 */
export function plainNumber(text: string): boolean {
  const clean = text.trim().replace(/,/g, '')
  return clean === '' || (/^[0-9]*\.?[0-9]*$/.test(clean) && /[0-9]/.test(clean))
}

const TEN = BigInt(10)
const ZERO = BigInt(0)
const ONE = BigInt(1)

const pow10 = (scale: number) => TEN ** BigInt(scale)
/** n / d rounded up, for n >= 0 and d > 0. */
const up = (n: bigint, d: bigint) => (n % d === ZERO ? n / d : n / d + ONE)

/** A rupee in paise, the unit of every price but a currency contract's. */
const PAISE = 100

/** How many of the units an exchange's prices are counted in make a rupee (grain.per_rupee). */
export const perRupee = (exchange: string): number => 10 ** priceDecimals(exchange)

/** A level's edges in paise: the first paisa at or above it, the last at or below it. */
export function levelEdges(level: string, per = PAISE): { up: number; down: number } | null {
  const typed = exact(level)
  if (!typed || typed.units === ZERO) return null
  const scaled = typed.units * BigInt(per)
  const d = pow10(typed.scale)
  return { up: Number(up(scaled, d)), down: Number(scaled / d) }
}

/**
 * Where a level off the instrument's tick is met, in paise: the first price on the tick at or
 * above it and the last at or below it. Null on the tick, or when either is not a number.
 */
export function tickEdges(
  level: string,
  tick: string | null,
  per = PAISE
): [number, number] | null {
  const typed = exact(level)
  const step = exact(tick ?? '0.01')
  if (!typed || !step || step.units === ZERO) return null
  const n = typed.units * pow10(step.scale)
  const d = step.units * pow10(typed.scale)
  const above = up(n, d)
  const below = n / d
  if (above === below) return null
  const paise = (k: bigint) => Number(up(k * step.units * BigInt(per), pow10(step.scale)))
  return [paise(above), paise(below)]
}

/** Python's round(): half to even. */
function roundHalfEven(x: number): number {
  const floor = Math.floor(x)
  const rest = x - floor
  if (rest > 0.5) return floor + 1
  if (rest < 0.5) return floor
  return floor % 2 === 0 ? floor : floor + 1
}

/** A feed price in paise, as the engine reads it; null unless a finite price of a paisa or more. */
export function paiseOf(price: unknown, per = PAISE): number | null {
  if (typeof price !== 'number' || !(price > 0) || !Number.isFinite(price)) return null
  const count = roundHalfEven(price * per)
  return count > 0 ? count : null
}

/** A count of units as the price's text: 10005 paise is "100.05", 842575 ten-thousandths "84.2575". */
export function unitsText(count: number, per: number): string {
  const whole = Math.trunc(count / per)
  return `${whole}.${String(count % per).padStart(String(per).length - 1, '0')}`
}

/** Paise as the price's text with two decimals: 10005 is "100.05". */
export const paiseText = (paise: number): string => unitsText(paise, PAISE)

/** A live price as the form's level: on the paisa, "812.40"; a currency contract's "84.2575". */
export function levelFrom(price: unknown, exchange = ''): string {
  const per = perRupee(exchange)
  const paise = paiseOf(price, per)
  return paise === null ? '' : unitsText(paise, per)
}

/** The currency pairs with no rupee in them, by the name before the expiry date (evening.py). */
export const FOREIGN_PAIRS: ReadonlySet<string> = new Set(['EURUSD', 'GBPUSD', 'USDJPY'])

/** Whether an instrument is quoted in rupees: not an index's points, nor a euro's dollars. */
function inRupees(symbol: string, exchange: string): boolean {
  if (isIndex(exchange)) return false
  return !FOREIGN_PAIRS.has(contractParts(symbol, exchange)?.base ?? '')
}

/** A price as the instrument is quoted: ₹1,428.25, ₹84.2575, or 25,903.15 points for an index. */
export function quoted(symbol: string, exchange: string, value: number): string {
  const decimals = priceDecimals(exchange)
  return inRupees(symbol, exchange)
    ? formatRupees(value, { decimals })
    : formatPrice(value, decimals)
}

/** The same from paise (ten-thousandths for a currency contract). */
export function priced(exchange: string, paise: number, symbol = ''): string {
  return quoted(symbol, exchange, paise / perRupee(exchange))
}

type Way = 'up' | 'down' | 'either'

export function wayOfOp(op: PriceOp): Way {
  if (op === 'crosses_above' || op === 'at_or_above') return 'up'
  if (op === 'crosses_below' || op === 'at_or_below') return 'down'
  return 'either'
}

/**
 * "Checks at ₹100.05 (nearest tick)"; on the tick, or with the tick not known (a contract still
 * being read), the level as it will be read.
 */
export function checksAtWords(
  exchange: string,
  op: PriceOp,
  level: string,
  tick: string | null,
  symbol = ''
): string | null {
  const per = perRupee(exchange)
  const edges = levelEdges(level, per)
  if (!edges) return null
  const snapped = tick === null ? null : tickEdges(level, tick, per)
  const way = wayOfOp(op)
  const said = (paise: number) => priced(exchange, paise, symbol)
  if (!snapped) return `Checks at ${said(way === 'down' ? edges.down : edges.up)}`
  const [above, below] = snapped.map(said)
  if (way === 'up') return `Checks at ${above} (nearest tick)`
  if (way === 'down') return `Checks at ${below} (nearest tick)`
  return `Checks at ${above} going up and ${below} going down (nearest ticks)`
}

export const OP_WORDS: Record<PriceOp, string> = {
  crosses_above: 'Crosses above',
  crosses_below: 'Crosses below',
  crosses: 'Crosses',
  at_or_above: 'Is at or above',
  at_or_below: 'Is at or below',
}

/**
 * What the price already says about a price alert as it would be saved: a crossing that would
 * wait for the price to come back first (a warning), or a level check that fires at once.
 */
export function priceNote(
  name: string,
  exchange: string,
  op: PriceOp,
  level: string,
  price: number | null,
  symbol = ''
): { warn: boolean; text: string } | null {
  const per = perRupee(exchange)
  const edges = levelEdges(level, per)
  const now = paiseOf(price, per)
  if (!edges || now === null) return null
  const above = priced(exchange, edges.up, symbol)
  const below = priced(exchange, edges.down, symbol)
  if (op === 'crosses_above' && now >= edges.up) {
    return {
      warn: true,
      text: `${name} is already at or above ${above}. 'Crosses above' waits for it to fall below and come back; 'Is at or above' fires at once.`,
    }
  }
  if (op === 'crosses_below' && now <= edges.down) {
    return {
      warn: true,
      text: `${name} is already at or below ${below}. 'Crosses below' waits for it to rise above and come back; 'Is at or below' fires at once.`,
    }
  }
  if (op === 'at_or_above' && now >= edges.up) {
    return { warn: false, text: `${name} is at or above ${above} now, so this fires at once.` }
  }
  if (op === 'at_or_below' && now <= edges.down) {
    return { warn: false, text: `${name} is at or below ${below} now, so this fires at once.` }
  }
  return null
}

/** What a kind starts with when the form leaves a field out (contract 1.3); see kinds.ts too. */
export const KIND_DEFAULTS: Record<
  Exclude<AlertKind, OwnKind>,
  { frequency: Frequency; candle: Candle; cooldown: number }
> = {
  price: { frequency: 'once', candle: 'day', cooldown: 0 },
  move: { frequency: 'per_candle', candle: 'day', cooldown: 0 },
  day_break: { frequency: 'per_candle', candle: 'day', cooldown: 0 },
  vwap: { frequency: 'every_time', candle: 'day', cooldown: 900 },
  time: { frequency: 'per_candle', candle: 'day', cooldown: 0 },
  oi: { frequency: 'per_candle', candle: 'day', cooldown: 0 },
  iv: { frequency: 'once', candle: 'day', cooldown: 0 },
  greek: { frequency: 'once', candle: 'day', cooldown: 0 },
  // the last minutes against the usual; the day's volume way brings its own (volume.ts)
  volume: { frequency: 'every_time', candle: 'day', cooldown: 900 },
}

/** India's clock: a time alert's time is a time of day there. */
const IST_OFFSET_MS = 5.5 * 3_600_000
const DAY_MS = 86_400_000

/**
 * Whether a time alert's time ('HH:MM') is still ahead today, at `now` (epoch ms), as the service
 * decides it: one saved at or after its time today waits for its next day (timed.py, "set after").
 */
export function aheadToday(at: string, now: number): boolean {
  const [hours, minutes] = at.split(':').map(Number)
  if (!Number.isInteger(hours) || !Number.isInteger(minutes)) return false
  const sinceMidnight = (((now + IST_OFFSET_MS) % DAY_MS) + DAY_MS) % DAY_MS
  return (hours * 60 + minutes) * 60_000 > sinceMidnight
}

/**
 * What a time alert will send, before it is saved: "Sends at 14:45 on NIFTY's expiry days: its
 * last price, the change on the day and today's high and low." Once, it names today as the
 * service decides (review L2): today while its time is still ahead (`ahead`) and today is one of
 * its days, else its next day. A contract (`contract`) has one expiry day, its own.
 */
export function timePreview(
  name: string,
  at: string,
  days: 'trading' | 'expiry',
  once: boolean,
  { contract = false, ahead = false }: { contract?: boolean; ahead?: boolean } = {}
) {
  const what = 'last price, the change on the day and today’s high and low.'
  const when = once ? `Sends once, at ${at}` : `Sends at ${at}`
  if (days === 'expiry' && contract) return `${when} on its expiry day: ${name}’s ${what}`
  if (days === 'expiry') {
    if (!once) return `${when} on ${name}’s expiry days: its ${what}`
    const today = ahead ? ', today if it is one' : ''
    return `${when} on ${name}’s next expiry day${today}: its ${what}`
  }
  if (!once) return `${when} on trading days: ${name}’s ${what}`
  return ahead
    ? `${when} today, or on the next trading day if today is not one: ${name}’s ${what}`
    : `${when} on the next trading day: ${name}’s ${what}`
}

/** The note a new expiry-day alert starts with: alerts read no positions (owner's decision A5). */
export const EXPIRY_NOTE = 'Check positions that expire today'

/** The exchanges with days and hours of their own: MCX, and the currency of NSE and BSE. */
const OTHERS: readonly OtherExchange[] = ['MCX', 'CDS', 'BCD']

/** The exchanges market alerts cover (contract 1.2). */
export const COVERED: ReadonlySet<string> = new Set<AlertExchange>([
  'NSE',
  'BSE',
  'NFO',
  'BFO',
  'NSE_INDEX',
  'BSE_INDEX',
  ...OTHERS,
])

/** The line under the form's instrument search. */
export const ALERT_VENUES =
  'NSE and BSE shares, indices, futures and options, and MCX and currency contracts.'

export function isCovered(exchange: string): exchange is AlertExchange {
  return COVERED.has(exchange.toUpperCase())
}

export function isOther(exchange: string): exchange is OtherExchange {
  return (OTHERS as readonly string[]).includes(exchange.toUpperCase())
}

/** A derivative runs to its expiry unless told otherwise; cash and indices for 60 days. */
export function isDerivative(exchange: string): boolean {
  const venue = exchange.toUpperCase()
  return venue === 'NFO' || venue === 'BFO' || isOther(venue)
}

/**
 * When MCX or a currency market trades, for one contract there, in the service's words: "MCX trades
 * until 23:55.", or its own hours where it keeps other ones than the exchange. Null for NSE and BSE,
 * whose day every screen knows, and while the service has not said.
 */
export function marketDayOf(
  markets: MarketAlertsState['markets'],
  symbol: string,
  exchange: string
): (MarketDay & { calendar: string }) | null {
  const market = markets?.[exchange.toUpperCase() as OtherExchange]
  if (!market) return null
  const name = contractParts(symbol, exchange)?.base ?? symbol
  const { words, open } = market.own.find(({ names }) => names.includes(name)) ?? market
  return { words, open, calendar: market.calendar }
}

/**
 * A result of the form's instrument search in words: "GOLDM 131000 CE" over "MCX · 5 Feb 2027", or
 * a share's symbol over its company, so a contract is told by its expiry and nothing of it is cut.
 */
export function foundWords(row: { symbol: string; exchange: string; name?: string }): {
  title: string
  detail: string
} {
  const { title, detail, underlying } = describe(row.symbol, row.exchange)
  const company = underlying === row.symbol && row.name !== row.symbol ? row.name : ''
  return { title, detail: company ? `${detail} · ${company}` : detail }
}

/** Why a choice is off for this instrument, in the server's own sentences (spec.py). */
export const NOT_FOR = {
  indexVwap: 'An index has no traded volume, so it has no VWAP. Use its future.',
  indexQuotes: 'An index has no bid or ask. Watch its last price instead.',
  breakAtClose:
    "A day high or low alert checks every trade, so 'At candle close' is not available for it.",
  quoteAtClose:
    "'At candle close' judges the last trade price. For the bid or ask, pick another frequency.",
  exchange:
    'Market alerts work on NSE and BSE shares, indices, futures and options, and on MCX and currency contracts.',
} as const

/**
 * Why no market alert is set on an exchange, in the service's own sentence (evening.py, held to
 * it by tests/vectors/evening.json); null where they are set.
 */
export function whyNotOn(exchange: string): string | null {
  return isCovered(exchange) ? null : NOT_FOR.exchange
}

/** The form's own sentences for text that is not a plain number (`plainNumber`). */
export const NOT_PLAIN = {
  level: "Type the level in plain digits, with one '.' before any decimals, like 25900 or 100.05.",
  percent: "Type the move in plain digits, with one '.' before any decimals, like 2 or 1.5.",
} as const

/** The tick an instrument is checked on: an index moves in hundredths. */
export function tickOf(exchange: string, tick: unknown): string | null {
  if (isIndex(exchange)) return '0.01'
  const text = typeof tick === 'number' ? String(tick) : typeof tick === 'string' ? tick : ''
  return exact(text) && Number(text) > 0 ? text : null
}
