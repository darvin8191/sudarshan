/**
 * Option combinations on one line (M4.13, N1.1; owner decision C1), free of the DOM: what a
 * combination may hold, the expression its legs fold by, how their candles meet on one clock, the
 * live price, and its name. `combination.vectors.json` pins every rule here; the screens that draw
 * it come later (N1.2 to N1.5).
 *
 * - A combination is 2 to 4 legs of one underlying (any expiries), each bought or sold at a whole
 *   ratio from 1 to 5. The legs are letters A to D, so no symbol is ever parsed as arithmetic.
 * - The line is the net premium: bought legs plus, sold legs minus, each times its ratio; it may go
 *   to 0 or below (a spread) and is drawn as it is. With every leg sold it is drawn as the legs
 *   bought, the premium, and said so ("Premium of the sold legs").
 * - Candles: a bucket only once every leg has traded in that session; a leg with no trade in a
 *   later bucket of the same session carries its last close into it, never across sessions. Open
 *   and close are the signed sums; high and low the higher and lower of the two (a line: no range
 *   is claimed from the legs' own highs and lows, which need not have happened together).
 * - Live: each leg's latest price above 0 and its running volume; every leg tick gives one combined
 *   tick, stamped with the later exchange time.
 * - Studies (N1.4, owner decision C2): the combined VWAP, each leg's own VWAP since the session
 *   opened added by side and ratio, and an EMA of 20 of the line's closes.
 */
import { formatAmount } from '@/sudarshan/dashboard/format'

export interface ComboLeg {
  exchange: string
  symbol: string
  /** 1 bought, -1 sold. */
  side: 1 | -1
  /** A whole number from 1 to 5. */
  ratio: number
}

export interface Combination {
  legs: readonly ComboLeg[]
}

export const MIN_LEGS = 2
export const MAX_LEGS = 4
export const MAX_RATIO = 5
/** The names the engine's evaluator reads, one per leg in order. */
export const LETTERS = ['A', 'B', 'C', 'D'] as const

/** The words a refusal says. */
export const REFUSED = {
  few: 'A combination has two legs at least.',
  many: 'Four legs at most.',
  underlying: "A combination is of one underlying's contracts.",
  twice: 'Each leg once.',
  ratio: 'A ratio is a whole number from 1 to 5.',
  contract: 'Each leg names a contract and its exchange.',
} as const

const MONTHS = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']
/** The `contractWords` rule (dashboard/format.ts), with the year kept for ordering expiries. */
const CONTRACT = new RegExp(
  `^(.+?)(\\d{2})(${MONTHS.join('|')})(\\d{2})(?:(\\d+(?:\\.\\d+)?)(CE|PE)|FUT)$`
)

/** A leg's contract read from its symbol; a symbol that is not a derivative is its own underlying. */
export interface Contract {
  underlying: string
  /** YYYY-MM-DD, or null for a share or an index. */
  expiry: string | null
  strike: number | null
  /** 'CE', 'PE', 'FUT', or null for a share or an index. */
  right: 'CE' | 'PE' | 'FUT' | null
}

export function contractOf(symbol: string): Contract {
  const found = CONTRACT.exec(symbol.toUpperCase())
  if (!found) return { underlying: symbol.toUpperCase(), expiry: null, strike: null, right: null }
  const [, base, day, month, year, strike, right] = found
  const mm = String(MONTHS.indexOf(month) + 1).padStart(2, '0')
  return {
    underlying: base,
    expiry: `20${year}-${mm}-${day}`,
    strike: strike === undefined ? null : Number(strike),
    right: strike === undefined ? 'FUT' : (right as 'CE' | 'PE'),
  }
}

/** Why these legs are not a combination, in a trader's words; null when they are. */
export function problem(combination: Combination): string | null {
  const { legs } = combination
  if (legs.length < MIN_LEGS) return REFUSED.few
  if (legs.length > MAX_LEGS) return REFUSED.many
  if (legs.some((leg) => !leg.symbol || !leg.exchange)) return REFUSED.contract
  if (legs.some((leg) => !Number.isInteger(leg.ratio) || leg.ratio < 1 || leg.ratio > MAX_RATIO))
    return REFUSED.ratio
  const keys = new Set(legs.map((leg) => `${leg.exchange}:${leg.symbol}`.toUpperCase()))
  if (keys.size !== legs.length) return REFUSED.twice
  const underlyings = new Set(legs.map((leg) => contractOf(leg.symbol).underlying))
  return underlyings.size === 1 ? null : REFUSED.underlying
}

/** Every leg sold: the line is drawn as the legs bought, the premium. */
export function allSold(combination: Combination): boolean {
  return combination.legs.length > 0 && combination.legs.every((leg) => leg.side === -1)
}

/** Each leg's factor in the line: its side times its ratio, all bought when every leg is sold. */
export function factors(combination: Combination): number[] {
  const flip = allSold(combination) ? -1 : 1
  return combination.legs.map((leg) => leg.side * leg.ratio * flip)
}

/** The header's word for the line. */
export function lineWords(combination: Combination): string {
  return allSold(combination) ? 'Premium of the sold legs' : 'Net premium'
}

/**
 * The expression the engine folds the legs by: bought terms first, so it never opens on a minus
 * ("A+B", "B-A", "2*A-B", "A+B-C-D").
 */
export function expressionOf(combination: Combination): string {
  const terms = factors(combination).map((factor, i) => ({
    factor,
    text: `${Math.abs(factor) > 1 ? `${Math.abs(factor)}*` : ''}${LETTERS[i]}`,
  }))
  const ordered = [...terms.filter((t) => t.factor > 0), ...terms.filter((t) => t.factor < 0)]
  return ordered
    .map((t, i) => (t.factor < 0 ? `-${t.text}` : i === 0 ? t.text : `+${t.text}`))
    .join('')
}

/** A candle as the fold reads it (UTC seconds). */
export interface ComboBar {
  time: number
  open: number
  high: number
  low: number
  close: number
  volume?: number
}

/** The session a candle belongs to: its date in India. */
export const istSession = (time: number) =>
  new Date(time * 1000 + 19_800_000).toISOString().slice(0, 10)

/**
 * The legs' candles on one clock: the same buckets for every leg, only once each has traded in
 * that bucket's session, a leg with no candle of its own carrying its last close of that session
 * (no volume). A candle with a close of 0 or less is no trade.
 */
export function alignLegs(
  legBars: ReadonlyArray<readonly ComboBar[]>,
  sessionOf: (time: number) => string = istSession
): ComboBar[][] {
  const byTime = legBars.map(
    (bars) => new Map(bars.filter((bar) => bar.close > 0).map((bar) => [bar.time, bar]))
  )
  const times = [...new Set(byTime.flatMap((map) => [...map.keys()]))].sort((a, b) => a - b)
  const last: Array<{ close: number; session: string } | null> = legBars.map(() => null)
  const aligned: ComboBar[][] = legBars.map(() => [])
  for (const time of times) {
    const session = sessionOf(time)
    const row: ComboBar[] = []
    byTime.forEach((map, i) => {
      const own = map.get(time)
      if (own) {
        last[i] = { close: own.close, session }
        row.push(own)
        return
      }
      const held = last[i]
      if (held && held.session === session) {
        const c = held.close
        row.push({ time, open: c, high: c, low: c, close: c, volume: 0 })
      }
    })
    if (row.length === legBars.length) row.forEach((bar, i) => aligned[i].push(bar))
  }
  return aligned
}

/** The line's candles from aligned legs: open and close the signed sums, no range claimed. */
export function foldCombination(
  aligned: ReadonlyArray<readonly ComboBar[]>,
  by: readonly number[]
) {
  const count = aligned.length ? aligned[0].length : 0
  return Array.from({ length: count }, (_, j) => {
    let open = 0
    let close = 0
    aligned.forEach((bars, i) => {
      open += by[i] * bars[j].open
      close += by[i] * bars[j].close
    })
    const round = (value: number) => Math.round(value * 1e6) / 1e6
    return {
      time: aligned[0][j].time,
      open: round(open),
      high: round(Math.max(open, close)),
      low: round(Math.min(open, close)),
      close: round(close),
    }
  })
}

export interface ComboTick {
  price: number
  /** The later of the legs' exchange times, UTC seconds; null when no leg carried one. */
  time: number | null
  /** Each leg's running volume for the day, null where its ticks carried none. */
  volumes: Array<number | null>
}

/**
 * The latest price and running volume of each leg. `set` answers the combined tick, or null while
 * a leg has no price yet; a price of 0 or less is no price and changes nothing.
 */
export class ComboPrices {
  private readonly by: readonly number[]
  private readonly prices: Array<number | null>
  private readonly times: Array<number | null>
  private readonly volumes: Array<number | null>

  constructor(by: readonly number[]) {
    this.by = by
    this.prices = by.map(() => null)
    this.times = by.map(() => null)
    this.volumes = by.map(() => null)
  }

  /** Where a leg's history ended: a price for the other legs' first ticks to fold with. */
  seed(leg: number, price: number): void {
    if (leg < 0 || leg >= this.prices.length || !(price > 0) || this.prices[leg] !== null) return
    this.prices[leg] = price
  }

  set(leg: number, price: number, time: number | null, volume?: number): ComboTick | null {
    if (leg < 0 || leg >= this.prices.length || !Number.isFinite(price) || !(price > 0)) return null
    this.prices[leg] = price
    if (time !== null && time > 0) this.times[leg] = time
    if (volume !== undefined && Number.isFinite(volume) && volume >= 0) this.volumes[leg] = volume
    return this.combined()
  }

  /** Each leg's latest price and running volume, null where none has come. */
  legs(): Array<{ price: number | null; volume: number | null }> {
    return this.prices.map((price, i) => ({ price, volume: this.volumes[i] }))
  }

  combined(): ComboTick | null {
    let price = 0
    for (let i = 0; i < this.prices.length; i += 1) {
      const each = this.prices[i]
      if (each === null) return null
      price += this.by[i] * each
    }
    const times = this.times.filter((each): each is number => each !== null)
    return {
      price: Math.round(price * 1e6) / 1e6,
      time: times.length ? Math.max(...times) : null,
      volumes: [...this.volumes],
    }
  }
}

const SHORT_DAY = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'UTC',
  day: 'numeric',
  month: 'short',
})
const SHORT_MONTH = new Intl.DateTimeFormat('en-IN', { timeZone: 'UTC', month: 'short' })
const noon = (iso: string) => Date.parse(`${iso}T12:00:00Z`)
const strikeText = (strike: number) =>
  formatAmount(strike, Number.isInteger(strike) ? 0 : String(strike).split('.')[1].length)

/**
 * The combination's name: "NIFTY 25,900 straddle · 2 Dec", "NIFTY 25,800 PE /
 * 26,000 CE strangle · 2 Dec", "NIFTY 25,900 / 26,000 CE spread · 2 Dec", "NIFTY 25,900 CE 1:2
 * ratio · 2 Dec", "NIFTY 25,900 CE Dec / Jan calendar", else "NIFTY combination of 3 legs".
 */
export function comboName(combination: Combination): string {
  const legs = combination.legs.map((leg) => ({ ...leg, ...contractOf(leg.symbol) }))
  const underlying = legs[0]?.underlying ?? ''
  const fallback = `${underlying} combination of ${legs.length} legs`
  if (legs.length !== 2) return fallback
  const [a, b] = [...legs].sort((x, y) => (x.strike ?? 0) - (y.strike ?? 0))
  if (a.right === null || b.right === null || a.expiry === null || b.expiry === null)
    return fallback
  if (a.right !== b.right && (a.right === 'FUT' || b.right === 'FUT')) return fallback
  const at = (strike: number | null) => (strike === null ? '' : `${strikeText(strike)} `)
  if (a.expiry !== b.expiry) {
    if (a.right !== b.right || a.strike !== b.strike) return fallback
    const [near, far] = a.expiry < b.expiry ? [a.expiry, b.expiry] : [b.expiry, a.expiry]
    const words =
      SHORT_MONTH.format(noon(near)) === SHORT_MONTH.format(noon(far)) ? SHORT_DAY : SHORT_MONTH
    return `${underlying} ${at(a.strike)}${a.right} ${words.format(noon(near))} / ${words.format(noon(far))} calendar`
  }
  const day = ` · ${SHORT_DAY.format(noon(a.expiry))}`
  if (a.right === 'FUT' || b.right === 'FUT') return fallback
  if (a.right !== b.right) {
    if (a.side !== b.side || a.ratio !== b.ratio) return fallback
    if (a.strike === b.strike) return `${underlying} ${at(a.strike)}straddle${day}`
    const [put, call] = a.right === 'PE' ? [a, b] : [b, a]
    return `${underlying} ${at(put.strike)}PE / ${at(call.strike)}CE strangle${day}`
  }
  // One right, one expiry, two strikes (a contract twice is refused): a spread or a ratio.
  if (a.side === b.side) return fallback
  const strikes = `${strikeText(a.strike ?? 0)} / ${strikeText(b.strike ?? 0)} ${a.right}`
  if (a.ratio !== b.ratio) return `${underlying} ${strikes} ${a.ratio}:${b.ratio} ratio${day}`
  return `${underlying} ${strikes} spread${day}`
}

// ---- studies on a combination (N1.4, owner decision C2) ------------------------------------------

export const EMA_LENGTH = 20
const round6 = (value: number) => Math.round(value * 1e6) / 1e6

/** The EMA of closes: alpha 2 / (length + 1), seeded with the mean of the first `length`; null before. */
export function emaOf(closes: readonly number[], length = EMA_LENGTH): Array<number | null> {
  const alpha = 2 / (length + 1)
  let sum = 0
  let value = 0
  return closes.map((close, i) => {
    if (i < length) {
      sum += close
      if (i < length - 1) return null
      value = sum / length
    } else value = alpha * close + (1 - alpha) * value
    return round6(value)
  })
}

/** One leg's traded value and volume over a session's candles, at each candle's typical price. */
export interface LegSums {
  pv: number
  v: number
}

const typical = (bar: ComboBar) => (bar.high + bar.low + bar.close) / 3

/** Each leg's sums over its candles; a carried candle (no volume) adds nothing. */
export function legSums(legs: ReadonlyArray<readonly ComboBar[]>): LegSums[] {
  return legs.map((bars) =>
    bars.reduce(
      (sums, bar) => {
        const volume = bar.volume ?? 0
        return volume > 0 ? { pv: sums.pv + typical(bar) * volume, v: sums.v + volume } : sums
      },
      { pv: 0, v: 0 }
    )
  )
}

/**
 * The combined VWAP at each candle of one session, from the legs' own candles on one clock: each
 * leg's VWAP since the open (typical price times volume over volume), added by `by` (side times
 * ratio). No point until every leg has traded in the session.
 */
export function vwapPoints(
  legs: ReadonlyArray<readonly ComboBar[]>,
  by: readonly number[]
): Array<{ time: number; value: number }> {
  if (!legs.length || legs.length !== by.length) return []
  const sums = legs.map(() => ({ pv: 0, v: 0 }))
  const points: Array<{ time: number; value: number }> = []
  legs[0].forEach((first, j) => {
    let value = 0
    let traded = true
    legs.forEach((bars, i) => {
      const bar = bars[j]
      const volume = bar?.volume ?? 0
      if (bar && volume > 0) {
        sums[i].pv += typical(bar) * volume
        sums[i].v += volume
      }
      if (sums[i].v > 0) value += by[i] * (sums[i].pv / sums[i].v)
      else traded = false
    })
    if (traded) points.push({ time: first.time, value: round6(value) })
  })
  return points
}

/**
 * The combined VWAP now: each leg's session candles as read, and the volume it has traded since
 * (its running volume less the candles' volume) at its last price. Null until every leg has traded.
 */
export function vwapNow(
  sums: readonly LegSums[],
  live: ReadonlyArray<{ price: number | null; volume: number | null }>,
  by: readonly number[]
): number | null {
  if (sums.length !== by.length || live.length !== by.length) return null
  let value = 0
  for (let i = 0; i < by.length; i += 1) {
    const { price, volume } = live[i]
    const extra = price !== null && volume !== null ? Math.max(0, volume - sums[i].v) : 0
    const v = sums[i].v + extra
    if (v <= 0) return null
    value += by[i] * ((sums[i].pv + extra * (price ?? 0)) / v)
  }
  return round6(value)
}
