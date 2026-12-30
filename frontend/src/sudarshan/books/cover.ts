/**
 * Closing orders against what is held (M5.20): which working orders protect a
 * position, which add up to more than it, and which were left working after the
 * position they closed was gone. A stop and a target placed by hand are two
 * orders; when one fills the other still works, and a SELL stop left on an
 * option that is no longer held opens a short.
 *
 * This is the phone's copy of `sudarshan/books/cover.py`. Both read one vector
 * file (`sudarshan/books/tests/vectors/cover.json`), so a card here and a
 * message from the server cannot disagree. Pure: every input is an argument,
 * nothing is read and nothing is sent. The answer keeps the vector file's field
 * names.
 *
 * For ONE instrument:
 *
 * - `held`: the signed quantity held in each product, or null when it could
 *   not be worked out. The instrument is judged as one across its products: a
 *   conversion (MIS to NRML in the broker's app) moves quantity between rows
 *   with no order.
 * - `orders`: its working orders. MARKET orders are left out (they are on
 *   their way), and so is one marked `holdings` (a delivery sale of shares held
 *   from an earlier day, which no positions row backs).
 * - `lastFill`: the newest fill on it, or null when nothing filled today.
 *
 * The answer names orders by id:
 *
 * - `stops` and `targets`: working orders on the side that reduces the holding;
 *   a stop is an SL or SL-M, a target a LIMIT; `covered_*` are their sums and
 *   `excess_*` how far each sum is above the quantity held.
 * - `leftover`: when nothing is held, or the last fill took the holding through
 *   zero, every working order on the last fill's side placed before that fill.
 *   One placed after it is a new idea (a breakout entry) and is never named.
 * - `checked` false: nothing is named, and that is "not checked", never
 *   "nothing left".
 */

export interface CoverOrder {
  id: string
  side: string
  /** Quantity less what has filled. */
  remaining: number
  pricetype: string
  product: string
  /** Only its order against the last fill's `at` matters. */
  placed_at: number | null
  trigger?: number
  price?: number
  /** A delivery sale from holdings: never a position's order. */
  holdings?: boolean
}

export interface CoverFill {
  side: string
  at: number
  /** The fill's size, when known: a holding is "through zero" only by a fill larger than what it left. */
  quantity?: number
}

export type CoverEffect = 'opens_short' | 'opens_long' | 'adds_short' | 'adds_long'

export interface Cover {
  checked: boolean
  /** The net quantity held across products; null when not checked. */
  held: number | null
  stops: string[]
  targets: string[]
  covered_stop: number
  covered_target: number
  excess_stop: number
  excess_target: number
  leftover: string[]
  /** What a leftover would do if it filled. */
  effect: CoverEffect | null
}

const STOP_TYPES = new Set(['SL', 'SL-M'])
const TARGET_TYPES = new Set(['LIMIT'])

const unchecked = (): Cover => ({
  checked: false,
  held: null,
  stops: [],
  targets: [],
  covered_stop: 0,
  covered_target: 0,
  excess_stop: 0,
  excess_target: 0,
  leftover: [],
  effect: null,
})

function whole(value: unknown): number | null {
  if (value === null || value === undefined || typeof value === 'boolean') return null
  if (typeof value === 'string' && value.trim() === '') return null
  const number = Number(value)
  return Number.isInteger(number) ? number : null
}

function numberOf(value: unknown): number | null {
  if (value === null || value === undefined || typeof value === 'boolean') return null
  if (typeof value === 'string' && value.trim() === '') return null
  const number = Number(value)
  return Number.isNaN(number) ? null : number
}

const word = (value: unknown): string =>
  String(value ?? '')
    .trim()
    .toUpperCase()

const CASH_EXCHANGES = new Set(['NSE', 'BSE'])

/**
 * Whether a positions row is shares sold out of the holdings (E58): a cash (NSE, BSE) delivery
 * quantity below zero. Delivery cannot be sold short, so it is no position: nothing to exit, no
 * stop to place, and nothing for Exit all to buy back. The server's `sold_from_holdings` is the
 * same, and Exit all leaves such a row alone in both modes.
 */
export function soldFromHoldings(row: {
  exchange: unknown
  product: unknown
  quantity: unknown
}): boolean {
  return (
    CASH_EXCHANGES.has(word(row.exchange)) &&
    word(row.product) === 'CNC' &&
    (numberOf(row.quantity) ?? 0) < 0
  )
}

/**
 * What is held, as the rule is asked it (v0.23.0 server review M2). A cash (NSE, BSE) delivery
 * quantity below zero is a sale from holdings, not a short position: it counts as 0 held, so a
 * resting BUY limit is never read as "more than you hold" against it. The server's
 * `held_for_rule` is the same, on the same vectors.
 */
export function heldForRule<T extends Readonly<Record<string, unknown>> | null>(
  exchange: unknown,
  held: T
): T {
  if (held === null || !CASH_EXCHANGES.has(word(exchange))) return held
  const out: Record<string, unknown> = { ...held }
  for (const [product, quantity] of Object.entries(held)) {
    if (soldFromHoldings({ exchange, product, quantity })) out[product] = 0
  }
  return out as T
}

/** What one instrument's working orders mean for what is held of it. */
export function cover(
  held: Readonly<Record<string, unknown>> | null,
  orders: readonly Readonly<CoverOrder>[],
  lastFill: Readonly<CoverFill> | null
): Cover {
  if (held === null) return unchecked()
  const byProduct = new Map<string, number>()
  for (const [product, quantity] of Object.entries(held)) {
    const units = whole(quantity)
    if (units === null) return unchecked()
    byProduct.set(word(product), units)
  }
  let net = 0
  for (const units of byProduct.values()) net += units

  const working: Array<{
    id: string
    signed: number
    pricetype: string
    product: string
    at: number | null
  }> = []
  for (const order of orders) {
    const pricetype = word(order.pricetype)
    if (pricetype === 'MARKET' || order.holdings === true) continue
    const remaining = whole(order.remaining)
    const side = word(order.side)
    if (remaining === null || (side !== 'BUY' && side !== 'SELL')) return unchecked()
    if (!STOP_TYPES.has(pricetype) && !TARGET_TYPES.has(pricetype)) return unchecked()
    if (remaining <= 0) continue
    working.push({
      id: String(order.id ?? ''),
      signed: side === 'BUY' ? remaining : -remaining,
      pricetype,
      product: word(order.product),
      at: numberOf(order.placed_at),
    })
  }

  const out = unchecked()
  out.checked = true
  out.held = net
  const others: typeof working = []
  for (const order of working) {
    if (net !== 0 && Math.sign(order.signed) === -Math.sign(net)) {
      if (STOP_TYPES.has(order.pricetype)) {
        out.stops.push(order.id)
        out.covered_stop += Math.abs(order.signed)
      } else {
        out.targets.push(order.id)
        out.covered_target += Math.abs(order.signed)
      }
    } else {
      others.push(order)
    }
  }
  out.excess_stop = Math.max(0, out.covered_stop - Math.abs(net))
  out.excess_target = Math.max(0, out.covered_target - Math.abs(net))

  if (lastFill === null) return out
  const fillSide = word(lastFill.side)
  const fillAt = numberOf(lastFill.at)
  if ((fillSide !== 'BUY' && fillSide !== 'SELL') || fillAt === null) return out
  const fillSign = fillSide === 'BUY' ? 1 : -1
  if (net !== 0) {
    // Through zero only when the fill is known to have been larger than what it left.
    const quantity = whole(lastFill.quantity)
    if (quantity === null || Math.sign(net) !== fillSign || quantity <= Math.abs(net)) return out
  }
  for (const order of others) {
    if (Math.sign(order.signed) !== fillSign || order.at === null || order.at >= fillAt) continue
    // An order that reduces what its own product still holds is that holding's, not a leftover.
    const own = byProduct.get(order.product) ?? 0
    if (own !== 0 && Math.sign(own) === -Math.sign(order.signed)) continue
    out.leftover.push(order.id)
  }
  if (out.leftover.length > 0) {
    const way = fillSign < 0 ? 'short' : 'long'
    out.effect = `${net === 0 ? 'opens' : 'adds'}_${way}` as CoverEffect
  }
  return out
}

/** How much of what is held no working order of a kind covers yet; null when not checked. */
export function uncovered(answer: Cover, kind: 'stop' | 'target'): number | null {
  if (!answer.checked || answer.held === null) return null
  const covered = kind === 'stop' ? answer.covered_stop : answer.covered_target
  return Math.max(0, Math.abs(answer.held) - covered)
}
