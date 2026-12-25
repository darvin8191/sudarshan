/**
 * Open interest, IV and delta alerts on the form (M10.2 types 5 to 7): what the form shows for a
 * typed level, as the alert service will store it, and the words that say which contracts have
 * which figure. The arithmetic is the service's own (sudarshan/alerts/market/figures.py) and is
 * held to the same vectors (sudarshan/alerts/tests/vectors/figures.json, group `snap`).
 */
import type { AlertKind, BuildUp, OiParams } from '@/api/marketAlerts'

export type Snapped = 'percent' | 'iv' | 'delta' | 'ratio'

const PLACES: Record<Snapped, number> = { percent: 2, iv: 1, delta: 2, ratio: 2 }
const TEN = BigInt(10)

/**
 * Typed text as the service stores it: an IV level with one decimal ("18.55" is "18.6"), a delta
 * and a put-call ratio with two ("0.3" is "0.30"), a percent with at most two and no trailing zeros.
 * Half goes up.
 * Null for anything but plain digits with one '.': a delta is typed without its sign.
 */
export function snap(what: Snapped, text: string): string | null {
  const typed = text.trim()
  if (!/^(\d+\.?\d*|\.\d+)$/.test(typed)) return null
  const places = PLACES[what]
  const [whole, frac = ''] = typed.split('.')
  let units = BigInt(`${whole || '0'}${frac.slice(0, places).padEnd(places, '0')}`)
  if (Number(frac[places] ?? '0') >= 5) units += BigInt(1)
  const scale = TEN ** BigInt(places)
  let decimals = (units % scale).toString().padStart(places, '0')
  if (what === 'percent') decimals = decimals.replace(/0+$/, '')
  const head = (units / scale).toString()
  return decimals ? `${head}.${decimals}` : head
}

/** The three kinds judged on a figure that is not a price. */
export const FIGURE_KINDS = new Set<AlertKind>(['oi', 'iv', 'greek'])

/** What kind of contract a symbol is, by its ending, as the service reads it (spec.py). */
export function contractOf(symbol: string, exchange: string): 'option' | 'future' | null {
  const venue = exchange.toUpperCase()
  if (venue !== 'NFO' && venue !== 'BFO') return null
  const name = symbol.toUpperCase()
  if (name.endsWith('CE') || name.endsWith('PE')) return 'option'
  return name.endsWith('FUT') ? 'future' : null
}

/** Why a figure kind is off for this instrument, in the server's own sentences (spec.py). */
export const FIGURE_NOT_FOR = {
  contract: 'Open interest exists on futures and options. Pick a contract.',
  option: 'IV and delta are an option’s. Pick a call or a put.',
  close: 'This is not a trade in a candle, so ‘At candle close’ is not available for it.',
} as const

/** Said under an open interest alert's fields: what its change counts from (owner's decision). */
export const OI_BASE_WORDS =
  'Today this counts from the open interest at the moment you set it. From the next session it counts from the last figure of the session before.'

/** Where screener hits are set: they are alerts too, but not made on this form. */
export const SCREENER_WORDS = 'Screener hits are set on each screen: open the screen, then Alerts.'

export const BUILD_UPS: Array<{ value: OiParams['what']; label: string }> = [
  { value: 'change', label: 'OI change' },
  { value: 'long_buildup', label: 'Long build-up' },
  { value: 'short_buildup', label: 'Short build-up' },
  { value: 'short_covering', label: 'Short covering' },
  { value: 'long_unwinding', label: 'Long unwinding' },
]

/** What a build-up means, in words under the choice: the price's side and the way of the OI. */
export const BUILD_UP_MEANS: Record<BuildUp, string> = {
  long_buildup: 'Price above the previous close and open interest up by:',
  short_buildup: 'Price below the previous close and open interest up by:',
  short_covering: 'Price above the previous close and open interest down by:',
  long_unwinding: 'Price below the previous close and open interest down by:',
}

/** The percent a new open interest alert starts at: 5 for a future, 10 for an option. */
export function startPercent(symbol: string, exchange: string): string {
  return contractOf(symbol, exchange) === 'future' ? '5' : '10'
}

/** What the form reads back under a typed level: "Checks at 18.6%", "Checks at 0.30". */
/** Whether typed text is a delta the service takes: 0.05 to 0.95 once rounded, without a sign. */
export function deltaInRange(text: string): boolean {
  const shown = snap('delta', text)
  return shown !== null && Number(shown) >= 0.05 && Number(shown) <= 0.95
}

export function checksFigure(what: 'iv' | 'delta', text: string): string | null {
  const shown = snap(what, text)
  if (shown === null) return null
  // A delta out of range is refused, never read back as if it would be checked (review L1).
  if (what === 'delta' && !deltaInRange(text)) return null
  return what === 'iv' ? `Checks at ${shown}%` : `Checks at ${shown}`
}

/** The form's own sentences for text that is not a plain number. */
export const FIGURE_NOT_PLAIN = {
  oi_percent: "Type the change in plain digits, with one '.' before any decimals, like 5 or 2.5.",
  iv_level: "Type the IV in plain digits, with one '.' before any decimal, like 18.5.",
  delta_level: 'Type the delta without its sign, from 0.05 to 0.95, like 0.30.',
} as const

/** Open interest as the alert's messages say it: '3.42Cr', '14.2L', '85,300' (three figures). */
export function oiText(count: number): string {
  for (const [size, unit] of [
    [10_000_000, 'Cr'],
    [100_000, 'L'],
  ] as const) {
    if (count >= size) return `${Number((count / size).toPrecision(3))}${unit}`
  }
  return new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 }).format(count)
}

type Tick = { oi?: unknown; iv?: unknown; greeks?: { delta?: unknown } | null }
/** A figure no tick has brought yet: a dash, and words for whoever cannot see it. */
const NONE_YET = '\u2014 not received yet'
const figure = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) ? value : null

/**
 * The figure an open interest, IV or delta alert watches, as the page's own Quote ticks carry it:
 * 'OI 14.2L', 'IV 18.6%', 'Delta 0.31'; a dash with words in its place while no tick has brought
 * it. Display only: the alert service judges on its own feed. An IV is shown only in the unit the
 * server says the feed uses, never in a guessed one.
 */
export function figureNow(
  kind: 'oi' | 'iv' | 'greek',
  tick: Tick | undefined,
  ivUnit: 'fraction' | 'percent' | null | undefined
): string {
  if (kind === 'oi') {
    const oi = figure(tick?.oi)
    return oi !== null && oi > 0 ? `OI ${oiText(Math.round(oi))}` : `OI ${NONE_YET}`
  }
  if (kind === 'iv') {
    const iv = figure(tick?.iv)
    if (!ivUnit) return 'IV \u2014 its unit is not set on the server'
    if (iv === null || iv <= 0) return `IV ${NONE_YET}`
    return `IV ${(ivUnit === 'fraction' ? iv * 100 : iv).toFixed(1)}%`
  }
  const delta = figure(tick?.greeks?.delta)
  return delta === null ? `Delta ${NONE_YET}` : `Delta ${Math.abs(delta).toFixed(2)}`
}
