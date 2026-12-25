import { contractOf } from '@/sudarshan/books/sandboxToast'
import { groupedNumber } from '@/sudarshan/dashboard/format'
import type { GttOrder, Holding } from '@/types/trading'

/**
 * Protect (M5.6, G1): one sell GTT on a cash holding. Pure: the words, the checks, the request
 * and the reading of the GTT book, with nothing sent from here.
 *
 * It is this narrow on purpose. Upstox places a GTT's order itself when the trigger is reached,
 * and nothing on this server sees it fire. On a cash holding a sale with no shares behind it is
 * refused by Upstox, so it can never open a short; on an F&O position it would open one. So:
 * cash holdings only (NSE or BSE shares held for delivery), one Protect per holding, always a
 * SINGLE sell at one price, and never the two-leg kind, which on Upstox opens a position first.
 */

export type ProtectStage = 'off' | 'sandbox' | 'on'

/** `sandbox` shows Protect only in Analyze mode; `on` in Live too; anything else nowhere. */
export function protectShown(stage: unknown, sandbox: boolean): boolean {
  return stage === 'on' || (stage === 'sandbox' && sandbox)
}

/** The closest a trigger may sit to the last price, as a share of it. */
export const MIN_DISTANCE = 0.005
export const STRATEGY = 'Protect'
/** The start of the hold of a Protect being placed, which is kept by its holding. */
export const PLACING = 'protect:'
const CASH = new Set(['NSE', 'BSE'])

type Held = Pick<Holding, 'symbol' | 'exchange' | 'quantity' | 'product'>

/** Shares held for delivery on NSE or BSE: the only thing Protect is offered on. */
export function protectable(holding: Held): boolean {
  const quantity = Number(holding.quantity)
  return (
    CASH.has(String(holding.exchange).toUpperCase()) &&
    String(holding.product ?? 'CNC').toUpperCase() === 'CNC' &&
    Number.isInteger(quantity) &&
    quantity > 0
  )
}

export interface Protect {
  triggerId: string
  quantity: number
  trigger: number
}

/** The working sell GTTs on a holding, as the GTT book lists them. */
export function protectsOf(holding: Held, gtts: readonly GttOrder[]): Protect[] {
  const found: Protect[] = []
  for (const gtt of gtts) {
    if (String(gtt.status).toLowerCase() !== 'active') continue
    if (gtt.symbol !== holding.symbol || gtt.exchange !== holding.exchange) continue
    const leg = gtt.legs?.[0]
    if (!leg || String(leg.action).toUpperCase() !== 'SELL') continue
    const trigger = Number(gtt.trigger_prices?.[0])
    const quantity = Number(leg.quantity)
    if (!(trigger > 0) || !(quantity > 0)) continue
    found.push({ triggerId: String(gtt.trigger_id), quantity, trigger })
  }
  return found
}

const NUMBER = groupedNumber({
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})
const UNITS = groupedNumber()

/** The card's line: "Protected: sell 50 at 1,240.00". */
export function protectedLine(protect: Protect): string {
  return `Protected: sell ${UNITS.format(protect.quantity)} at ${NUMBER.format(protect.trigger)}`
}

export type TriggerCheck =
  | { ok: true; side: 'falls' | 'rises'; distance: number; percent: number }
  | { ok: false; sentence: string }

/**
 * Whether a trigger may be sent. The last price must be known: which way the price has to move
 * is read from it, and a trigger at the price would sell at once.
 */
export function checkTrigger(trigger: number | null, last: number | null): TriggerCheck {
  if (last === null || !(last > 0)) {
    return {
      ok: false,
      sentence:
        'The last price is not showing, so Protect cannot be set just now. Try again when prices show.',
    }
  }
  if (trigger === null || !Number.isFinite(trigger) || !(trigger > 0)) {
    return { ok: false, sentence: 'Type the price at which to sell.' }
  }
  const distance = trigger - last
  const percent = (distance / last) * 100
  if (Math.abs(distance) < last * MIN_DISTANCE) {
    return {
      ok: false,
      sentence: `That is within ${MIN_DISTANCE * 100}% of the last price, where it could sell at once. Choose a price further away, or sell from the card.`,
    }
  }
  return { ok: true, side: distance < 0 ? 'falls' : 'rises', distance, percent }
}

/** Whole shares, at least one and no more than are held. */
export function checkQuantity(quantity: number | null, held: number): string | null {
  if (quantity === null || !Number.isInteger(quantity) || quantity < 1) {
    return 'Type how many shares to sell, as a whole number.'
  }
  if (quantity > held) return `You hold ${UNITS.format(held)}. Protect cannot sell more than that.`
  return null
}

/** Why a new Protect cannot be set on this holding, or null when it can. */
export function refusal(holding: Held, existing: readonly Protect[]): string | null {
  if (!protectable(holding)) {
    return 'Protect is for shares you hold for delivery. It is not offered on futures and options.'
  }
  if (existing.length > 0) {
    return `${holding.symbol} already has a Protect order. Change it or remove it first.`
  }
  return null
}

export interface ProtectRequest {
  apikey: string
  strategy: string
  trigger_type: 'SINGLE'
  exchange: string
  symbol: string
  action: 'SELL'
  product: 'CNC'
  quantity: number
  pricetype: 'LIMIT'
  price: number
  triggerprice_sl: number
  triggerprice_tg: number
}

/**
 * The one request Protect sends: a SINGLE sell for delivery at one price. A price the market
 * must fall to goes as the stop's trigger, one it must rise to as the target's; the other is 0.
 * There is no other shape: never two legs, never a buy, never another product.
 */
export function protectRequest(
  apikey: string,
  holding: Pick<Holding, 'symbol' | 'exchange'>,
  quantity: number,
  trigger: number,
  side: 'falls' | 'rises'
): ProtectRequest {
  return {
    apikey,
    strategy: STRATEGY,
    trigger_type: 'SINGLE',
    exchange: holding.exchange,
    symbol: holding.symbol,
    action: 'SELL',
    product: 'CNC',
    quantity,
    pricetype: 'LIMIT',
    price: trigger,
    triggerprice_sl: side === 'falls' ? trigger : 0,
    triggerprice_tg: side === 'rises' ? trigger : 0,
  }
}

/** What the sheet says before anything is sent. */
export const LINES = [
  'Upstox places a limit order at your price when it is reached. In a fast fall it may not fill.',
  'It stays for up to one year, or until you remove it.',
  'Sell orders from a GTT need the one-time share authorisation in the Upstox app.',
] as const

export function asks(
  symbol: string,
  quantity: number,
  trigger: number,
  side: 'falls' | 'rises'
): string {
  return `Sell ${UNITS.format(quantity)} ${symbol} if the price ${side} to ${NUMBER.format(trigger)}?`
}

export function sellQuestion(protect: Protect): string {
  return `A Protect order for ${UNITS.format(protect.quantity)} shares is active. Remove it too?`
}

export const NOT_READ = 'Protect orders could not be read just now.'

const inSandbox = (sandbox: boolean) => (sandbox ? ' in the sandbox' : '')

/**
 * The toast once a Protect is set or changed (test day TD6): what it will do, never that an
 * order was placed, since nothing is sold until the price gets there. "Protect set: ENGINERSIN
 * sells 2 in the sandbox if the price falls to 270.00."
 */
export function protectSetWords(
  kind: 'set' | 'changed',
  at: { symbol: string; quantity: number; trigger: number; side: 'falls' | 'rises' },
  sandbox: boolean
): string {
  return `Protect ${kind}: ${at.symbol} sells ${UNITS.format(at.quantity)}${inSandbox(sandbox)} if the price ${at.side} to ${NUMBER.format(at.trigger)}.`
}

/** The toast once a Protect is removed, saying what it would have sold. */
export function protectRemovedWords(symbol: string, protect: Protect, sandbox: boolean): string {
  return `Protect removed${inSandbox(sandbox)}: the order to sell ${UNITS.format(protect.quantity)} ${symbol} at ${NUMBER.format(protect.trigger)} is cancelled. ${symbol} is not protected now.`
}

/** One toast for one Protect, whichever says it first: the page's answer or the sandbox's event. */
export const protectToastId = (exchange: string, symbol: string) => `protect:${exchange}:${symbol}`

/**
 * v0.25.0: what a GTT does when it fires, its contract as the order ticket's title names it: "BUY 5
 * SBIN when the price reaches 790.00", an OCO pair's "SELL 65 NIFTY 25,900 CE · 15 Dec when the
 * price reaches 80.00 or 140.00". The words of every GTT toast, the sandbox's and the GTT tab's.
 */
export function gttDoes(gtt: {
  action: unknown
  quantity: unknown
  symbol: unknown
  exchange: unknown
  prices: readonly unknown[]
}): string {
  const prices = gtt.prices.map(Number).filter((price) => price > 0)
  const when = prices.length
    ? ` when the price reaches ${[...new Set(prices)].map((price) => NUMBER.format(price)).join(' or ')}`
    : ''
  const contract = contractOf({ symbol: gtt.symbol, exchange: gtt.exchange })
  return `${String(gtt.action ?? '').toUpperCase()} ${UNITS.format(Number(gtt.quantity) || 0)} ${contract}${when}`
}

/** A GTT set or changed, as a request for it describes it, said where it is (the sandbox or not). */
function gttSetWords(kind: 'set' | 'changed', request: Record<string, unknown>, where: string) {
  const [sl, tg] = [Number(request.triggerprice_sl) || 0, Number(request.triggerprice_tg) || 0]
  const does = gttDoes({
    action: request.action,
    quantity: request.quantity,
    symbol: request.symbol,
    exchange: request.exchange,
    prices: [sl, tg, Number(request.trigger_price) || 0],
  })
  return `GTT ${kind}${where}: ${does}. No order is placed until then.`
}

/**
 * v0.25.0: one toast for one GTT changed in the sandbox, whichever says it first: the GTT tab's
 * answer to its Modify or the sandbox's event for it.
 */
export const gttToastId = (triggerId: unknown) => `gtt:${String(triggerId ?? '')}`

/**
 * What the sandbox's event for a GTT set or changed says (TD6), in place of the generic "SELL
 * Order Placed for Symbol: ...": a Protect in Protect's words, any other GTT as a GTT that waits
 * for its price. Null for anything else (a GTT cancelled or fired, an order).
 */
export function gttToast(request: Record<string, unknown>): { text: string; id?: string } | null {
  const type = String(request.trigger_type ?? '').toUpperCase()
  if (type !== 'SINGLE' && type !== 'OCO') return null
  const kind = request.trigger_id ? 'changed' : 'set'
  const symbol = String(request.symbol ?? '')
  const quantity = Number(request.quantity) || 0
  const action = String(request.action ?? '').toUpperCase()
  const [sl, tg] = [Number(request.triggerprice_sl) || 0, Number(request.triggerprice_tg) || 0]
  if (request.strategy === STRATEGY && type === 'SINGLE' && action === 'SELL' && (sl || tg)) {
    const at = { symbol, quantity, trigger: sl || tg, side: sl ? 'falls' : 'rises' } as const
    return {
      text: protectSetWords(kind, at, true),
      id: protectToastId(String(request.exchange ?? ''), symbol),
    }
  }
  const text = gttSetWords(kind, request, ' in the sandbox')
  // v0.25.0: a change shares its toast with the GTT tab's own answer to it (it showed twice).
  return kind === 'changed' ? { text, id: gttToastId(request.trigger_id) } : { text }
}

/**
 * v0.25.0: the GTT tab's toast once its Modify went through ("GTT modified: <trigger id>"
 * before): what the GTT now does. In Analyze mode the sandbox's own toast for it, with its id,
 * so the two show as one.
 */
export function gttChangedToast(
  request: Record<string, unknown>,
  sandbox: boolean
): { text: string; id?: string } {
  const said = sandbox ? gttToast(request) : null
  return said ?? { text: gttSetWords('changed', request, '') }
}

/**
 * v0.25.0: the GTT tab's toast once its Cancel went through ("GTT cancelled: <trigger id>"
 * before): which GTT, by what it would have done. One the book did not have is said without its
 * id (v0.26.0), with where to see what is left. The sandbox says nothing of its own for a cancel.
 */
export function gttCancelledToast(
  gtt: GttOrder | undefined,
  sandbox: boolean
): { text: string; detail?: string } {
  const where = sandbox ? ' in the sandbox' : ''
  const leg = gtt?.legs?.[0]
  if (!gtt || !leg)
    return {
      text: `GTT cancelled${where}. It will not fire.`,
      detail: 'The GTT tab in Orders shows the ones still waiting.',
    }
  const does = gttDoes({
    action: leg.action,
    quantity: leg.quantity,
    symbol: gtt.symbol,
    exchange: gtt.exchange,
    prices: gtt.trigger_prices ?? [],
  })
  return { text: `GTT cancelled${where}: ${does}. It will not fire.` }
}
