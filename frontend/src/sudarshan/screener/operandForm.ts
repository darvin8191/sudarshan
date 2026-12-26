/**
 * What the operand sheet offers and builds (design 5.2), as plain functions a test calls: the
 * tabs (Price, Indicators, Volume, OI & options, Events, Market, Number), the items of each, an operand
 * started from an item with the screen's own timeframe, and the range of each parameter in words.
 * Events (M9.13, GA8.3): days to a share's next ex-date and to a contract's expiry.
 */
import {
  BREADTH,
  BUILDUP_STATES,
  EVENTS,
  FIELD_BY_ID,
  FIELDS,
  INDICATOR_BY_ID,
  INDICATORS,
  type IndicatorInfo,
  OI_NOW,
  OPTION_BY_ID,
  OPTIONS,
  type ParamInfo,
  TIMEFRAMES,
} from './catalog'
import type {
  BreadthFigure,
  Offset,
  OiFigure,
  OiNowFigure,
  Operand,
  PastState,
  TimeFrame,
} from './types'

export type OperandTab = 'price' | 'indicators' | 'volume' | 'oi' | 'events' | 'market' | 'number'

export const OPERAND_TABS: Array<{ id: OperandTab; label: string }> = [
  { id: 'price', label: 'Price' },
  { id: 'indicators', label: 'Indicators' },
  { id: 'volume', label: 'Volume' },
  { id: 'oi', label: 'OI & options' },
  { id: 'events', label: 'Events' },
  { id: 'market', label: 'Market' },
  { id: 'number', label: 'Number' },
]

export type Pick =
  | { kind: 'field'; id: string }
  | { kind: 'ind'; id: string }
  | { kind: 'oi'; what: OiFigure | OiNowFigure }
  | { kind: 'opt'; id: string }
  | { kind: 'event'; id: 'ex_days' | 'expiry_days' }
  | { kind: 'breadth'; id: BreadthFigure }
  | { kind: 'num' }
  | { kind: 'math' }

export interface Item {
  key: string
  label: string
  tab: OperandTab
  pick: Pick
}

const VOLUME_FIELDS = new Set(['volume', 'turnover'])
const VOLUME_INDICATORS = new Set(['obv', 'rvol', 'avg_turnover'])

const fieldItem = (id: string, tab: OperandTab): Item => ({
  key: `field:${id}`,
  label: FIELD_BY_ID.get(id)?.label ?? id,
  tab,
  pick: { kind: 'field', id },
})

export const ITEMS: Item[] = [
  ...FIELDS.filter((f) => f.id !== 'oi' && !VOLUME_FIELDS.has(f.id)).map((f) =>
    fieldItem(f.id, 'price')
  ),
  ...INDICATORS.filter((i) => !VOLUME_INDICATORS.has(i.id)).map(
    (i): Item => ({
      key: `ind:${i.id}`,
      label: i.label,
      tab: 'indicators',
      pick: { kind: 'ind', id: i.id },
    })
  ),
  ...[...VOLUME_FIELDS].map((id) => fieldItem(id, 'volume')),
  ...INDICATORS.filter((i) => VOLUME_INDICATORS.has(i.id)).map(
    (i): Item => ({
      key: `ind:${i.id}`,
      label: i.label,
      tab: 'volume',
      pick: { kind: 'ind', id: i.id },
    })
  ),
  fieldItem('oi', 'oi'),
  { key: 'oi:buildup', label: 'OI build-up', tab: 'oi', pick: { kind: 'oi', what: 'buildup' } },
  {
    key: 'oi:oi_change_pct',
    label: 'OI change %',
    tab: 'oi',
    pick: { kind: 'oi', what: 'oi_change_pct' },
  },
  {
    key: 'oi:oi_change',
    label: 'OI change (quantity)',
    tab: 'oi',
    pick: { kind: 'oi', what: 'oi_change' },
  },
  ...OI_NOW.map(
    (o): Item => ({
      key: `oi:${o.id}`,
      label: o.label,
      tab: 'oi',
      pick: { kind: 'oi', what: o.id },
    })
  ),
  ...OPTIONS.map(
    (o): Item => ({
      key: `opt:${o.id}`,
      label: o.label,
      tab: 'oi',
      pick: { kind: 'opt', id: o.id },
    })
  ),
  ...EVENTS.map(
    (e): Item => ({
      key: `event:${e.id}`,
      label: e.label,
      tab: 'events',
      pick: { kind: 'event', id: e.id },
    })
  ),
  ...BREADTH.map(
    (b): Item => ({
      key: `breadth:${b.id}`,
      label: b.label,
      tab: 'market',
      pick: { kind: 'breadth', id: b.id },
    })
  ),
  { key: 'num', label: 'A number', tab: 'number', pick: { kind: 'num' } },
]

export const itemsOf = (tab: OperandTab): Item[] => ITEMS.filter((item) => item.tab === tab)

/** Items whose words contain what was typed, across every tab; none for an empty search. */
export function searchItems(text: string): Item[] {
  const needle = text.trim().toLowerCase()
  if (!needle) return []
  return ITEMS.filter((item) => item.label.toLowerCase().includes(needle))
}

/** The tab an item is on: where the sheet opens for an operand already chosen. */
export function tabOfPick(pick: Pick): OperandTab {
  const key =
    'id' in pick ? `${pick.kind}:${pick.id}` : pick.kind === 'oi' ? `oi:${pick.what}` : pick.kind
  return ITEMS.find((item) => item.key === key)?.tab ?? 'price'
}

/** Which item an operand is: what the sheet shows selected when it opens on it. */
export function pickOf(operand: Operand): Pick {
  if ('num' in operand) return { kind: 'num' }
  if ('field' in operand) return { kind: 'field', id: operand.field }
  if ('ind' in operand) return { kind: 'ind', id: operand.ind }
  if ('oi' in operand) return { kind: 'oi', what: operand.oi }
  if ('opt' in operand) return { kind: 'opt', id: operand.opt }
  if ('event' in operand) return { kind: 'event', id: operand.event }
  if ('breadth' in operand) return { kind: 'breadth', id: operand.breadth }
  return { kind: 'math' }
}

/** The timeframes a pick can be read on: every one, or what the indicator allows. */
export function timeframesOf(pick: Pick): TimeFrame[] {
  if (pick.kind === 'ind') return INDICATOR_BY_ID.get(pick.id)?.tfs ?? TIMEFRAMES
  return TIMEFRAMES
}

/** Whether a pick reads candles (so takes a timeframe and an offset). */
export function readsCandles(pick: Pick): boolean {
  if (pick.kind === 'field') return FIELD_BY_ID.get(pick.id)?.candle === true
  return pick.kind === 'ind'
}

/** The indicator's parameters at their defaults. */
export function defaultsOf(info: IndicatorInfo): Record<string, number | string> {
  return Object.fromEntries(info.params.map((param) => [param.name, param.default]))
}

/** Whether an open interest reading is measured from an earlier moment (not one figure). */
const measured = (what: OiFigure | OiNowFigure): what is OiFigure =>
  !OI_NOW.some((each) => each.id === what)

/** An operand started from an item, on the timeframe the screen's own candles are. */
export function starting(pick: Pick, tf: TimeFrame): Operand {
  switch (pick.kind) {
    case 'num':
      return { num: '0' }
    case 'field':
      return FIELD_BY_ID.get(pick.id)?.candle ? { field: pick.id, tf } : { field: pick.id }
    case 'ind': {
      const info = INDICATOR_BY_ID.get(pick.id)
      const allowed = info?.tfs
      const chosen = allowed && !allowed.includes(tf) ? allowed[0] : tf
      return { ind: pick.id, p: info ? defaultsOf(info) : {}, tf: chosen }
    }
    case 'oi':
      return measured(pick.what)
        ? { oi: pick.what, window: { kind: 'day' } }
        : { oi: pick.what as OiNowFigure }
    case 'opt': {
      const info = OPTION_BY_ID.get(pick.id)
      return {
        opt: pick.id,
        ...(info?.underlying ? { underlying: 'NIFTY' } : {}),
        ...(info?.timed ? { tf } : {}),
        ...(info?.side ? { side: 'CE' as const } : {}),
        ...(info?.near ? { strikes: 0, window: { kind: 'open' as const } } : {}),
      }
    }
    case 'event':
      return pick.id === 'ex_days' ? { event: 'ex_days', kind: 'any' } : { event: 'expiry_days' }
    case 'breadth':
      return { breadth: pick.id }
    default:
      return { num: '0' }
  }
}

/** The range of a parameter in words: 'a whole number from 2 to 200'. */
export function rangeWords(param: ParamInfo): string {
  if (param.kind === 'choice') return ''
  const low = param.low ?? null
  const high = param.high ?? null
  const what = param.kind === 'int' ? 'a whole number' : 'a number'
  if (low !== null && high !== null) return `${what} from ${low} to ${high}`
  return what
}

/** 'length' -> 'length', 'atr_length' -> 'ATR length': a parameter as a sentence names it. */
const lowerName = (name: string) => name.replace(/_/g, ' ')

/**
 * The service's sentence when a parameter value is outside what the indicator takes, else null:
 * "RSI length must be a whole number from 2 to 200." (spec.check words, vectors SE40 and SE52).
 */
export function paramError(info: IndicatorInfo, param: ParamInfo, value: unknown): string | null {
  const who = `${info.label} ${lowerName(param.name)}`
  if (param.kind === 'choice') {
    return param.choices.includes(String(value))
      ? null
      : `${who} must be one of: ${param.choices.join(', ')}.`
  }
  const text = String(value ?? '').trim()
  const n = Number(text)
  const valid = text !== '' && Number.isFinite(n) && (param.kind === 'dec' || Number.isInteger(n))
  const inside =
    valid && (param.low === null || n >= param.low) && (param.high === null || n <= param.high)
  return inside ? null : `${who} must be ${rangeWords(param)}.`
}

/** Each parameter of an indicator operand that is out of range, by name. */
export function operandProblems(operand: Operand): Map<string, string> {
  const out = new Map<string, string>()
  if (
    'at' in operand &&
    typeof operand.at === 'object' &&
    (operand.at.ago < 1 || operand.at.ago > 100)
  ) {
    out.set('at', operand.at.ago > 100 ? AGO_WORDS : 'Pick 1 candle ago or more.')
  }
  if (!('ind' in operand)) return out
  const info = INDICATOR_BY_ID.get(operand.ind)
  if (!info) return out
  for (const param of info.params) {
    const error = paramError(info, param, operand.p?.[param.name] ?? param.default)
    if (error) out.set(param.name, error)
  }
  return out
}

/** Typed numbers: the service's sentence (vector SE37). */
export const NUMBER_WORDS = 'Type a number, like 55 or 2500.50.'

/** What a minute-candle offset says on a day or week candle (vectors SE4 and SE4b), or null. */
export function offsetRefusal(at: Offset | undefined, tf: TimeFrame | undefined): string | null {
  if (typeof tf === 'number' || tf === undefined) return null
  if (at !== 'first_today' && at !== 'last_prev_day') return null
  const what = at === 'first_today' ? "Today's first candle" : "Yesterday's last candle"
  return `${what} is for minute candles. For ${tf === 'D' ? 'day' : 'week'} candles, use 1 candle ago.`
}

/** The service's sentence for looking back too far (vector SE35). */
export const AGO_WORDS = 'You can look back 100 candles at most.'
/**
 * Under the candle chips while Day or Week is picked: what the past days cannot see (their README,
 * "What it cannot see"; v0.27.0 history review 6). Said where the condition is built, because no
 * "Not checked" line ever names it: such a share is judged, on mixed prices.
 */
const PAST_DAYS_NOTE =
  'With past days switched on: a bonus of less than about one share for three, in a share no screen was following that day, can go unseen. If Upstox has not adjusted them, its earlier days still show the old, higher prices.'

/**
 * What the picked candles rest on, under the candle chips: the service's own sentence for minute
 * candles (the 15-minute candles of earlier days and how far they are read, or that the size starts
 * afresh each morning), and what the past days cannot see for a day or a week.
 */
export function candleNote(tf: TimeFrame | undefined, past: PastState | undefined): string | null {
  if (tf === 'D' || tf === 'W') return PAST_DAYS_NOTE
  if (tf === undefined || past === undefined) return null
  return tf % 15 === 0 ? past.words.quarter : past.words.other
}

export const BUILDUP_NAMES = BUILDUP_STATES
