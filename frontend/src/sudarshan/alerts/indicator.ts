/**
 * Indicator alerts on the form (M10.2 type 3): what the form holds for each choice, what it sends
 * and what it refuses, in the alert service's own sentences. The rules are the service's
 * (sudarshan/alerts/market/kinds/indicator.py) and are held to the same vectors
 * (sudarshan/alerts/tests/vectors/indicators.json, group `typed`).
 */
import type { Candle, IndicatorParams } from '@/api/marketAlerts'
import { snap } from './figures'
import type { KindPart } from './kinds'

export type IndicatorWhat = IndicatorParams['what']

/** The figures as typed, each choice with its own: going back to one finds them as they were. */
export interface IndicatorForm {
  what: IndicatorWhat
  direction: IndicatorParams['direction']
  /** The EMA the price crosses. */
  length: string
  /** Two EMAs: the shorter one and the longer. */
  fast: string
  slow: string
  /** The RSI's length and its level. */
  rsi: string
  level: string
}

/** A typed field, by the service's name for it. */
export type IndicatorField = 'length' | 'slow' | 'level'

const EMA = [2, 200] as const
const RSI = [2, 50] as const
const LEVEL = [1, 99] as const

/** Which typed text stands under each of the service's fields for the choice made. */
export const TYPED: Record<
  IndicatorWhat,
  Partial<Record<IndicatorField, 'length' | 'fast' | 'slow' | 'rsi' | 'level'>>
> = {
  price_ema: { length: 'length' },
  ema_ema: { length: 'fast', slow: 'slow' },
  rsi: { length: 'rsi', level: 'level' },
}

/** A whole number of candles as typed; null for anything else. */
function candles(text: string): number | null {
  const typed = text.trim()
  return /^\d{1,4}$/.test(typed) ? Number(typed) : null
}

/**
 * What is wrong with each typed field, by the service's rules and in its words. The field being
 * typed in (`typing`) is not refused for a start that more digits can still mend ("1" on its way
 * to 14).
 */
export function indicatorProblems(
  own: IndicatorForm,
  typing: string | null = null
): Partial<Record<IndicatorField, string>> {
  const out: Partial<Record<IndicatorField, string>> = {}
  const length = (
    field: IndicatorField,
    text: string,
    name: string,
    [low, high]: readonly [number, number]
  ): number | null => {
    const count = candles(text)
    if (count !== null && count >= low && count <= high) return count
    const started = text.trim() === '' || (count !== null && count < low)
    if (!(field === typing && started)) {
      out[field] = `Pick ${name} from ${low} to ${high} candles.`
    }
    return null
  }
  if (own.what === 'price_ema') length('length', own.length, 'an EMA length', EMA)
  if (own.what === 'ema_ema') {
    const fast = length('length', own.fast, "the first EMA's length", EMA)
    const slow = length('slow', own.slow, "the second EMA's length", EMA)
    const typed = typing === 'length' || typing === 'slow'
    if (fast !== null && slow !== null && fast >= slow && !typed) {
      out.length =
        'The first EMA must be the shorter one: give it a smaller length than the second.'
    }
  }
  if (own.what === 'rsi') {
    length('length', own.rsi, 'an RSI length', RSI)
    const level = snap('percent', own.level)
    const inRange = level !== null && Number(level) >= LEVEL[0] && Number(level) <= LEVEL[1]
    const started = own.level.trim() === '' || (level !== null && Number(level) < LEVEL[0])
    if (!inRange && !(typing === 'level' && started)) {
      out.level = `Enter the RSI level, from ${LEVEL[0]} to ${LEVEL[1]}.`
    }
  }
  return out
}

export function indicatorParams(own: IndicatorForm): IndicatorParams {
  const { what, direction } = own
  if (what === 'price_ema') return { what, direction, length: Number(own.length.trim()) }
  if (what === 'ema_ema') {
    return { what, direction, length: Number(own.fast.trim()), slow: Number(own.slow.trim()) }
  }
  const level = snap('percent', own.level) ?? own.level.trim()
  return { what, direction, length: Number(own.rsi.trim()), level }
}

const BLANK: IndicatorForm = {
  what: 'price_ema',
  direction: 'above',
  length: '20',
  fast: '9',
  slow: '21',
  rsi: '14',
  level: '70',
}

function indicatorForm(params: IndicatorParams): IndicatorForm {
  const { what, direction, length } = params
  const own = { ...BLANK, what, direction }
  if (what === 'price_ema') return { ...own, length: String(length) }
  if (what === 'ema_ema') return { ...own, fast: String(length), slow: String(params.slow) }
  return { ...own, rsi: String(length), level: params.level ?? '' }
}

/** Said under the fields: when it is judged, and on which figures. */
function indicatorNote(own: IndicatorForm, candle: Candle): string {
  const when = candle === 'day' ? 'the day’s candle closes' : `each ${candle}-minute candle closes`
  const name = own.what === 'rsi' ? 'RSI' : 'EMA'
  return `Checked when ${when}, never inside it. The ${name} is worked on closing prices, as on a chart of the same candles. Until enough earlier candles are read, its card says it is waiting.`
}

const LOOKS = { above: 'crosses_above', below: 'crosses_below', either: 'crosses' } as const

export const INDICATOR: KindPart<IndicatorForm> = {
  label: 'Indicator',
  start: { frequency: 'at_close', candle: 15, cooldown: 0 },
  blank: BLANK,
  from: (params) => indicatorForm(params as IndicatorParams),
  params: indicatorParams,
  problem: (own) => {
    const [first] = Object.entries(indicatorProblems(own))
    return first ? { field: first[0], text: first[1] } : null
  },
  shown: (own) => ['what', 'direction', ...Object.keys(TYPED[own.what])],
  frequencies: [
    { value: 'at_close', label: 'At candle close' },
    { value: 'once', label: 'Once' },
  ],
  candles: [
    { value: 5, label: '5 min' },
    { value: 15, label: '15 min' },
    { value: 60, label: '60 min' },
    { value: 'day', label: 'Day' },
  ],
  note: indicatorNote,
  looks: (params) => LOOKS[(params as IndicatorParams).direction],
}
