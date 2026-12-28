/**
 * The rules of the quick-order screen (D22), free of React and of any clock: every input is an
 * argument, and nothing here reads a price or sends an order.
 *
 * - The ATM follows the index, a little late on purpose: it changes once the index is a tenth of a
 *   strike past the middle between two, so it does not flip back and forth at the middle.
 * - A limit is the best ask plus the trader's step, up to the contract's tick; what the step
 *   allows over the ask is a rupee figure for the quantity on the screen.
 * - One order is at most what the exchange takes in one (the freeze quantity), in whole lots, and
 *   never more than the scalping terminal's own cap (`blueprints/scalping.py`, MAX_LOTS).
 * - A price is current only while whoever says it can be believed (`askOf`) and it is of today's
 *   session. Anything else says so first (`priceState`), and a shut market or a stopped contract
 *   sells nothing here.
 */
import type { SymbolData } from '@/lib/MarketDataManager'
import { STALE_MS } from '@/sudarshan/dashboard/live'
import { bookKept } from '@/sudarshan/live/tickTime'
import type { LegView } from '@/sudarshan/options/model'
import { atmStrike } from '@/sudarshan/options/window'
import { daysLeft } from '@/sudarshan/options/words'

/** The indices whose options this screen buys, in the order of its buttons. */
export const INDICES = [
  { underlying: 'NIFTY', exchange: 'NFO' },
  { underlying: 'BANKNIFTY', exchange: 'NFO' },
  { underlying: 'SENSEX', exchange: 'BFO' },
] as const

export type Index = (typeof INDICES)[number]

/** The index an address names, or null for one this screen does not offer. */
export function indexOf(underlying: string | null | undefined): Index | null {
  const name = (underlying ?? '').toUpperCase()
  return INDICES.find((each) => each.underlying === name) ?? null
}

export type Side = 'ce' | 'pe'
export type OrderKind = 'LIMIT' | 'MARKET'

/** How far past the middle between two strikes the index goes before the ATM changes: a share of their gap. */
export const ATM_MARGIN = 0.1

/**
 * The at-the-money strike to show now. It is the strike nearest the index, but the one already
 * shown stays until the index is `ATM_MARGIN` of the gap past the middle. A strike the ladder no
 * longer lists gives way at once.
 */
export function nextAtm(
  strikes: readonly number[],
  spot: number | null,
  shown: number | null
): number | null {
  const kept = shown !== null && strikes.includes(shown) ? shown : null
  const nearest = atmStrike(spot, strikes)
  if (nearest === null || spot === null) return kept
  if (kept === null || nearest === kept) return nearest
  const middle = (nearest + kept) / 2
  const past = nearest > kept ? spot - middle : middle - spot
  return past > Math.abs(nearest - kept) * ATM_MARGIN ? nearest : kept
}

/** Prices are worked in ten-thousandths of a rupee, so a tick of 0.05 or 0.0025 lands exactly. */
const UNIT = 10_000
const whole = (price: number): number => Math.round(price * UNIT)
const DEFAULT_TICK = 0.05

/** The steps offered over the ask, in rupees, and the one the screen starts with. */
export const STEPS = [0, 0.25, 0.5, 1, 2, 5] as const
export const DEFAULT_STEP = 0.5

/** The limit a buy goes at: the ask and the step, up to the next tick. */
export function limitFor(ask: number, step: number, tick: number | null): number {
  const size = whole(tick !== null && tick > 0 ? tick : DEFAULT_TICK)
  return (Math.ceil((whole(ask) + whole(Math.max(0, step))) / size) * size) / UNIT
}

/** What a limit lets a buy pay over the ask, in rupees for the whole quantity. */
export function slippageRupees(ask: number, limit: number, quantity: number): number {
  return (Math.max(0, whole(limit) - whole(ask)) * quantity) / UNIT
}

/** The scalping terminal's own cap on one order, in lots (`blueprints/scalping.py`). */
export const MAX_LOTS = 20

/**
 * The most lots one order may carry: the exchange's freeze quantity in whole lots, never over
 * `MAX_LOTS`. A freeze quantity not known (0, or 1 in older lists) leaves the cap; an unknown lot
 * size leaves nothing to order.
 */
export function lotCap(lot: number | null, freeze: number | null): number {
  if (lot === null || !(lot > 0)) return 0
  if (freeze === null || !(freeze > 1)) return MAX_LOTS
  return Math.min(MAX_LOTS, Math.floor(freeze / lot))
}

/** `lots` inside what one order may carry; at least one while anything may be ordered. */
export function clampLots(lots: number, cap: number): number {
  if (cap <= 0) return 0
  return Math.min(cap, Math.max(1, Math.floor(Number.isFinite(lots) ? lots : 1)))
}

/** A contract expiring later than this many days takes no market order here. */
export const MARKET_DAYS = 35

/**
 * Whether a market order is offered on an index option: on the expiries of the coming month,
 * where there is a book to meet it. A farther contract trades thinly and goes as a limit order.
 */
export function marketOffered(expiry: string, now: number): boolean {
  return daysLeft(expiry, now) <= MARKET_DAYS
}

/** The kind an order on this expiry goes as: the trader's choice, a limit where no market order is offered. */
export function kindFor(chosen: OrderKind, expiry: string, now: number): OrderKind {
  return chosen === 'MARKET' && !marketOffered(expiry, now) ? 'LIMIT' : chosen
}

/** Whether a contract's ask can be bought at now, and if not, or not as it stands, why. */
export type PriceState =
  | { kind: 'ok' }
  /** The market is shut: nothing is sold here until it opens. */
  | { kind: 'closed' }
  /** The contract itself stopped trading, on its expiry day. */
  | { kind: 'stopped'; at: number }
  /** Nobody offers it, or no price has come. */
  | { kind: 'none' }
  /** The ask is not current: `at` is when it was read, null when that is not known. */
  | { kind: 'old'; at: number | null }
  /** The ask is current and the market's hours could not be read. */
  | { kind: 'hours' }

/** One contract's ask, and whether whoever says it can be believed now. */
export interface Ask {
  ask: number | null
  /** What moment it is of, by the exchange's time: its tick's, or the chain's read. Null when that is
   *  not known. */
  askAt: number | null
  current: boolean
}

/**
 * The ask of a leg, by who says it. A tick's stands until the next one, while no change can have been
 * missed (`bookKept`); the chain's is a word of its moment, good for `STALE_MS` after it was asked
 * for. One source's time is never taken for the other's: on 28 Dec 2026 the last price ticking made
 * the ask of a chain read a minute before look current.
 */
export function askOf(
  leg: Pick<LegView, 'ask' | 'askTicked' | 'askRead'>,
  line: SymbolData | undefined,
  chain: {
    /** When the server read it. */
    asOf: number | null
    /** When it was asked for, by this phone's clock. */
    askedAt: number | null
  },
  feed: {
    /** The connection that is up now. */
    epoch: number
    /** Since when its ticks have come without a pause. */
    since: number | null
  },
  now: number
): Ask {
  const times = [leg.askTicked ? line?.bookAt : null, leg.askRead ? chain.asOf : null]
  const known = times.filter((at): at is number => typeof at === 'number')
  const read = leg.askRead && chain.askedAt !== null && now - chain.askedAt <= STALE_MS
  return {
    ask: leg.ask,
    askAt: known.length > 0 ? Math.max(...known) : null,
    current: read || (leg.askTicked && bookKept(line, feed.epoch, feed.since)),
  }
}

/** What the screen knows of one contract's ask. */
export interface AskFacts extends Ask {
  /** The newest tick of anything the screen follows. */
  feedTickAt: number | null
  /** The market-data socket is up and signed in. */
  connected: boolean
  marketOpen: boolean | null
  /** When today's session opened, when it is known: a price from before it is not today's. */
  openedAt: number | null
  /** When the contract stops trading. */
  stopsAt: number | null
}

/**
 * A quiet contract on a feed that ticks is current: its book has not changed (`askOf`). Nothing is
 * while the socket is down or silent, or from before today's open.
 */
export function priceState(facts: AskFacts, now: number): PriceState {
  if (facts.stopsAt !== null && now >= facts.stopsAt) return { kind: 'stopped', at: facts.stopsAt }
  if (facts.marketOpen === false) return { kind: 'closed' }
  if (facts.ask === null || !(facts.ask > 0)) return { kind: 'none' }
  const today = facts.askAt !== null && (facts.openedAt === null || facts.askAt >= facts.openedAt)
  const alive = facts.connected && facts.feedTickAt !== null && now - facts.feedTickAt <= STALE_MS
  if (!alive || !today || !facts.current) return { kind: 'old', at: facts.askAt }
  return facts.marketOpen === null ? { kind: 'hours' } : { kind: 'ok' }
}

/** A buy may go on this state, after it is said where it is not `ok`. */
export function mayBuy(state: PriceState): boolean {
  return state.kind === 'ok' || state.kind === 'old' || state.kind === 'hours'
}

/**
 * What a finger lands on is asked about first when it changed by itself less than this long before
 * the touch, or at any time after it: a slow phone can draw a new strike between the touch and
 * the moment it handles it.
 */
export const JUST_MOVED_MS = 400
/**
 * The same after something over the screen has closed (a question, a sheet, the app's menu): a
 * second tap meant for it lands on whatever lay beneath, an Exit or a Buy, and an impatient one
 * comes later than a double tap's.
 */
export const JUST_CLOSED_MS = 1_000

/** Why a press asks before it sends, whatever the switch says. `closed` is an exit's: a buy is not offered then. */
export type AskWhy = 'switch' | 'earlier' | 'closed' | 'old' | 'hours' | 'moved'

/**
 * Every reason this press asks first, the most telling first; none when it may send at once.
 * With "Ask before each order" off, a press still asks when an earlier order was never confirmed,
 * when the price is not current, and when what is under the finger changed on its way there.
 */
export function askReasons({
  asks,
  earlier,
  price,
  changedAt,
  closedAt = null,
  pressedAt,
}: {
  /** The switch. */
  asks: boolean
  /** An earlier order of the same kind ended its hold without being confirmed. */
  earlier: boolean
  price?: PriceState
  /** When what the button names, or its place, last changed by itself; null when it has not. */
  changedAt: number | null
  /** When something over the button last closed, or was last tapped. */
  closedAt?: number | null
  /** When the finger touched the glass (`press.ts`, touchedAt), not when the page handled it. */
  pressedAt: number
}): AskWhy[] {
  const why: AskWhy[] = []
  if (earlier) why.push('earlier')
  if (price?.kind === 'closed') why.push('closed')
  if (price?.kind === 'old') why.push('old')
  if (price?.kind === 'hours') why.push('hours')
  const lately = (at: number | null, within: number) => at !== null && pressedAt - at < within
  if (lately(changedAt, JUST_MOVED_MS) || lately(closedAt, JUST_CLOSED_MS)) why.push('moved')
  if (asks) why.push('switch')
  return why
}
