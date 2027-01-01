/**
 * What the phone chart remembers on this device: the timeframe last chosen,
 * the timeframes pinned above the chart, and the last instrument opened.
 * Browser storage only, read defensively: a private window or blocked
 * storage gives the defaults, never an error.
 *
 * A timeframe is the broker's own name for it, as `/api/v1/intervals` lists
 * them: 1m, 15m, 1h, D, W, M. Its chip reads 1D, 1W and 1M for the last three.
 */
import type { SeriesType } from 'openalgo-charts'
import { intervalSeconds } from '@/lib/trading/intervals'
import { type Combination, type ComboLeg, problem, REFUSED } from './combination'
import { MAX_STUDIES, type StudyEntry } from './phoneStudies'

/** What is pinned on a phone that has pinned nothing yet, short to long. */
export const DEFAULT_PINNED: readonly string[] = ['1m', '3m', '5m', '15m', '1h', 'D']

/** Six pinned chips and More fit a 360 px phone at 48 dp a tap. */
export const MAX_PINNED = 6

export const DEFAULT_INTERVAL = '5m'

/** What a bare /chart opens when nothing was opened on this device before. */
export const DEFAULT_INSTRUMENT = { symbol: 'NIFTY', exchange: 'NSE_INDEX' } as const

/**
 * The chart styles the phone offers (C2). Renko, Kagi and the rest stay in the
 * full terminal. Heikin Ashi is the engine's transform of the candles, one
 * element a bar, so its tier is loaded the first time it is chosen.
 */
export const CHART_STYLES = [
  { value: 'candlestick', label: 'Candles', series: 'candlestick', glyph: 'chart-candlestick' },
  {
    value: 'hollow-candle',
    label: 'Hollow candles',
    series: 'hollow-candle',
    glyph: 'chart-hollow-candle',
  },
  { value: 'bar', label: 'Bars', series: 'bar', glyph: 'chart-bar' },
  { value: 'line', label: 'Line', series: 'line', glyph: 'chart-line' },
  {
    value: 'heikin-ashi',
    label: 'Heikin Ashi',
    series: 'candlestick',
    glyph: 'chart-heikin-ashi',
    transform: 'heikin-ashi',
  },
] as const satisfies ReadonlyArray<{
  value: string
  label: string
  series: SeriesType
  glyph: string
  transform?: string
}>

export type ChartStyle = (typeof CHART_STYLES)[number]['value']
export type ChartStyleDef = (typeof CHART_STYLES)[number] & { transform?: string }

export const DEFAULT_STYLE: ChartStyle = 'candlestick'

export function isChartStyle(value: unknown): value is ChartStyle {
  return CHART_STYLES.some((style) => style.value === value)
}

export function styleOf(style: ChartStyle): ChartStyleDef {
  return CHART_STYLES.find((def) => def.value === style) ?? CHART_STYLES[0]
}

const INTERVAL_KEY = 'sudarshan-chart-interval'
const PINNED_KEY = 'sudarshan-chart-pinned'
const STYLE_KEY = 'sudarshan-chart-style'
const STUDIES_KEY = 'sudarshan-chart-studies'
const LAST_KEY = 'sudarshan-chart-last'
const DRAG_KEY = 'sudarshan-chart-drag-orders'
const AWAKE_KEY = 'sudarshan-chart-keep-screen-on'

type Store = Pick<Storage, 'getItem' | 'setItem'>

function store(): Store | null {
  try {
    return globalThis.localStorage ?? null
  } catch {
    return null
  }
}

/** A timeframe as a broker names one: 30s, 1m, 15m, 1h, 4h, D, W or M. */
export function isInterval(value: unknown): value is string {
  return typeof value === 'string' && /^(?:[1-9]\d{0,2}[smh]|[DWM])$/.test(value)
}

/** The broker's name for a saved timeframe, or null; an older build saved the day as 1D. */
export function normalizeInterval(value: unknown): string | null {
  if (value === '1D') return 'D'
  return isInterval(value) ? value : null
}

/** A timeframe's chip: 1m, 1h, and 1D, 1W, 1M for a day, a week and a month. */
export function intervalLabel(interval: string): string {
  return interval === 'D' || interval === 'W' || interval === 'M' ? `1${interval}` : interval
}

const UNITS: Record<string, [string, string]> = {
  s: ['second', 'seconds'],
  m: ['minute', 'minutes'],
  h: ['hour', 'hours'],
}
const CALENDAR: Record<string, string> = { D: '1 day', W: '1 week', M: '1 month' }

/** A timeframe in words: 1 minute, 15 minutes, 1 day. */
export function intervalName(interval: string): string {
  const parts = /^(\d+)([smh])$/.exec(interval)
  if (!parts) return CALENDAR[interval] ?? interval
  const n = Number(parts[1])
  const [one, many] = UNITS[parts[2]]
  return `${n} ${n === 1 ? one : many}`
}

/** How long a timeframe's candle is, in seconds, to order chips short to long. */
export function intervalSpan(interval: string): number {
  const seconds = intervalSeconds(interval)
  if (seconds !== null) return seconds
  return { D: 86_400, W: 604_800, M: 2_678_400 }[interval] ?? Number.MAX_SAFE_INTEGER
}

/** A day, a week or a month: its candles are stamped with a date, not a time. */
export function isCalendarInterval(interval: string): boolean {
  return interval === 'D' || interval === 'W' || interval === 'M'
}

/** The timeframe last chosen on this device. */
export function readInterval(storage: Store | null = store()): string {
  try {
    return normalizeInterval(storage?.getItem(INTERVAL_KEY)) ?? DEFAULT_INTERVAL
  } catch {
    return DEFAULT_INTERVAL
  }
}

export function saveInterval(interval: string, storage: Store | null = store()): void {
  try {
    storage?.setItem(INTERVAL_KEY, interval)
  } catch {
    /* kept for this visit only */
  }
}

/** Short to long, each once. */
function ordered(intervals: readonly string[]): string[] {
  return [...new Set(intervals)].sort((a, b) => intervalSpan(a) - intervalSpan(b))
}

/** The timeframes pinned above the chart on this device, short to long. */
export function readPinned(storage: Store | null = store()): string[] {
  try {
    const saved: unknown = JSON.parse(storage?.getItem(PINNED_KEY) ?? 'null')
    if (Array.isArray(saved)) {
      const kept = ordered(saved.map(normalizeInterval).filter((v): v is string => v !== null))
      if (kept.length) return kept.slice(0, MAX_PINNED)
    }
  } catch {
    /* fall through to the default */
  }
  return [...DEFAULT_PINNED]
}

export function savePinned(pinned: readonly string[], storage: Store | null = store()): void {
  try {
    storage?.setItem(PINNED_KEY, JSON.stringify(pinned))
  } catch {
    /* kept for this visit only */
  }
}

/**
 * Pin a timeframe, or unpin it. Refused, with the list unchanged, when six are
 * pinned already (`full`) or when it is the last one pinned (`last`).
 */
export function togglePin(
  pinned: readonly string[],
  interval: string
): { pinned: string[]; refused?: 'full' | 'last' } {
  if (pinned.includes(interval)) {
    if (pinned.length <= 1) return { pinned: [...pinned], refused: 'last' }
    return { pinned: pinned.filter((p) => p !== interval) }
  }
  if (pinned.length >= MAX_PINNED) return { pinned: [...pinned], refused: 'full' }
  return { pinned: ordered([...pinned, interval]) }
}

/** The chart style chosen on this device, for every instrument. */
export function readStyle(storage: Store | null = store()): ChartStyle {
  try {
    const saved = storage?.getItem(STYLE_KEY)
    return isChartStyle(saved) ? saved : DEFAULT_STYLE
  } catch {
    return DEFAULT_STYLE
  }
}

export function saveStyle(style: ChartStyle, storage: Store | null = store()): void {
  try {
    storage?.setItem(STYLE_KEY, style)
  } catch {
    /* kept for this visit only */
  }
}

function isStudyEntry(value: unknown): value is StudyEntry {
  if (!value || typeof value !== 'object') return false
  const entry = value as { id?: unknown; settings?: unknown }
  return (
    typeof entry.id === 'string' &&
    entry.id.length > 0 &&
    entry.id.length <= 120 &&
    !!entry.settings &&
    typeof entry.settings === 'object' &&
    !Array.isArray(entry.settings)
  )
}

/** The indicator set on this device (C3), one for every instrument, `MAX_STUDIES` at most, in order. */
export function readStudies(storage: Store | null = store()): StudyEntry[] {
  try {
    const saved: unknown = JSON.parse(storage?.getItem(STUDIES_KEY) ?? '[]')
    if (!Array.isArray(saved)) return []
    return saved
      .filter(isStudyEntry)
      .slice(0, MAX_STUDIES)
      .map((entry) => ({ id: entry.id, settings: { ...entry.settings } }))
  } catch {
    return []
  }
}

export function saveStudies(set: readonly StudyEntry[], storage: Store | null = store()): void {
  try {
    storage?.setItem(STUDIES_KEY, JSON.stringify(set))
  } catch {
    /* kept for this visit only */
  }
}

/** The instrument last opened on this device, or the default. */
export function readLastInstrument(storage: Store | null = store()): {
  symbol: string
  exchange: string
} {
  try {
    const saved = JSON.parse(storage?.getItem(LAST_KEY) ?? 'null') as {
      symbol?: unknown
      exchange?: unknown
    } | null
    if (
      saved &&
      typeof saved.symbol === 'string' &&
      saved.symbol.trim() &&
      typeof saved.exchange === 'string' &&
      saved.exchange.trim()
    )
      return { symbol: saved.symbol, exchange: saved.exchange }
  } catch {
    /* fall through to the default */
  }
  return { ...DEFAULT_INSTRUMENT }
}

export function saveLastInstrument(
  symbol: string,
  exchange: string,
  storage: Store | null = store()
): void {
  try {
    storage?.setItem(LAST_KEY, JSON.stringify({ symbol, exchange }))
  } catch {
    /* kept for this visit only */
  }
}

/** The phone chart's path for an instrument. */
export function chartPath(symbol: string, exchange: string): string {
  return `/chart/${encodeURIComponent(exchange)}/${encodeURIComponent(symbol)}`
}

// ---- an option combination's address (M4.13, N1.3; technical call X1) ------------------------------

/** The venues a combination's legs trade on: the derivatives exchanges. */
export const COMBO_EXCHANGES: readonly string[] = ['NFO', 'BFO', 'MCX', 'CDS', 'BCD']

/** One leg in the address: EXCHANGE:SYMBOL*ratio, the ratio signed (minus for sold), 1 if left out. */
const LEG = /^([A-Z_]{2,12}):([A-Z0-9&_.-]{1,60})(?:\*([+-]?\d+(?:\.\d+)?))?$/

/** The words a link that cannot be read says, before "Open a combination from the Options page." */
export const ADDRESS_WORDS = {
  none: 'This link names no legs.',
  leg: (part: string) => `This link's leg "${part}" could not be read.`,
  exchange: (venue: string) => `${venue} is not an exchange an option combination trades on.`,
} as const

export type ComboAddress = { combination: Combination; interval: string } | { problem: string }

/**
 * A combination's chart from its address: `/chart?legs=NFO:NIFTY02DEC2625900CE*1,NFO:NIFTY02DEC2625900PE*1&tf=5m`.
 * A leg is EXCHANGE:SYMBOL*ratio, minus for a sold leg (`*-2`). What cannot be read is said in a
 * trader's words, the combination's own refusals included; a timeframe not given or not read is 5m.
 */
export function readComboAddress(legs: string | null, tf: string | null = null): ComboAddress {
  const parts = (legs ?? '')
    .split(',')
    .map((part) => part.trim())
    .filter((part) => part !== '')
  if (!parts.length) return { problem: ADDRESS_WORDS.none }
  const read: ComboLeg[] = []
  for (const part of parts) {
    const found = LEG.exec(part.toUpperCase())
    if (!found) return { problem: ADDRESS_WORDS.leg(part.slice(0, 80)) }
    const [, exchange, symbol, factor] = found
    if (!COMBO_EXCHANGES.includes(exchange)) return { problem: ADDRESS_WORDS.exchange(exchange) }
    const signed = factor === undefined ? 1 : Number(factor)
    if (!Number.isFinite(signed) || signed === 0) return { problem: REFUSED.ratio }
    read.push({ exchange, symbol, side: signed < 0 ? -1 : 1, ratio: Math.abs(signed) })
  }
  const combination = { legs: read }
  const refusal = problem(combination)
  if (refusal) return { problem: refusal }
  return { combination, interval: normalizeInterval(tf) ?? DEFAULT_INTERVAL }
}

/** The phone chart's path for a combination, at a timeframe when one is given. */
export function comboPath(combination: Combination, interval?: string): string {
  const legs = combination.legs
    .map((leg) => `${leg.exchange}:${encodeURIComponent(leg.symbol)}*${leg.side * leg.ratio}`)
    .join(',')
  return `/chart?legs=${legs}${interval ? `&tf=${encodeURIComponent(interval)}` : ''}`
}

// ---- a combination's studies (N1.4, owner decision C2) -------------------------------------------

/** The combined VWAP and the EMA 20 on a combination: both off until picked. */
export interface ComboStudies {
  vwap: boolean
  ema: boolean
}

const COMBO_STUDIES_KEY = 'sudarshan-combo-studies'
export const NO_COMBO_STUDIES: ComboStudies = { vwap: false, ema: false }

/** The studies picked on this phone, for every combination; none when nothing is kept. */
export function readComboStudies(storage: Store | null = store()): ComboStudies {
  try {
    const saved: unknown = JSON.parse(storage?.getItem(COMBO_STUDIES_KEY) ?? 'null')
    if (!saved || typeof saved !== 'object') return { ...NO_COMBO_STUDIES }
    const picked = saved as { vwap?: unknown; ema?: unknown }
    return { vwap: picked.vwap === true, ema: picked.ema === true }
  } catch {
    return { ...NO_COMBO_STUDIES }
  }
}

export function saveComboStudies(studies: ComboStudies, storage: Store | null = store()): void {
  try {
    storage?.setItem(COMBO_STUDIES_KEY, JSON.stringify(studies))
  } catch {
    /* kept for this visit only */
  }
}

/**
 * "Move orders by dragging" (M4.7, N7), on this phone: off until it is turned
 * on here, and off again wherever the setting cannot be read.
 */
export function readDragOrders(storage: Store | null = store()): boolean {
  try {
    return storage?.getItem(DRAG_KEY) === 'on'
  } catch {
    return false
  }
}

export function saveDragOrders(on: boolean, storage: Store | null = store()): void {
  try {
    storage?.setItem(DRAG_KEY, on ? 'on' : 'off')
  } catch {
    /* kept for this visit only */
  }
}

/** "Keep screen on" (M4.16, E101), on this phone: off until it is turned on here. */
export function readKeepScreenOn(storage: Store | null = store()): boolean {
  try {
    return storage?.getItem(AWAKE_KEY) === 'on'
  } catch {
    return false
  }
}

export function saveKeepScreenOn(on: boolean, storage: Store | null = store()): void {
  try {
    storage?.setItem(AWAKE_KEY, on ? 'on' : 'off')
  } catch {
    /* kept for this visit only */
  }
}

/**
 * "Options under an index chart" (M4.15, N13.2), on this phone: on until it is turned off here,
 * and on wherever the setting cannot be read. Off, nothing is read or followed for it.
 */
const ATM_STRIP_KEY = 'sudarshan-chart-atm-strip'

export function readAtmStrip(storage: Store | null = store()): boolean {
  try {
    return storage?.getItem(ATM_STRIP_KEY) !== 'off'
  } catch {
    return true
  }
}

export function saveAtmStrip(on: boolean, storage: Store | null = store()): void {
  try {
    storage?.setItem(ATM_STRIP_KEY, on ? 'on' : 'off')
  } catch {
    /* kept for this visit only */
  }
}
