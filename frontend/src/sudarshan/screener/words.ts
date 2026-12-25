/**
 * A clause as the owner reads it: a sentence of chips, `[15 min] [EMA 20] [crosses above]
 * [15 min] [EMA 50]` (design 5.2). Plain functions, so a test can call them.
 */
import {
  BREADTH_BY_ID,
  EVENT_BY_ID,
  EVENT_KINDS,
  FIELD_BY_ID,
  GROUP_TITLES,
  INDICATOR_BY_ID,
  type IndicatorInfo,
  OI_NOW_BY_ID,
  OPERATOR_BY_ID,
  OPTION_BY_ID,
} from './catalog'
import type { Clause, Offset, OiOperand, Operand, TimeFrame } from './types'

export function tfWords(tf: TimeFrame | undefined): string {
  if (tf === undefined) return ''
  if (tf === 'D') return 'Day'
  if (tf === 'W') return 'Week'
  return tf === 60 ? '60 min' : `${tf} min`
}

export function offsetWords(at: Offset | undefined): string {
  if (at === undefined || at === 0) return 'Latest candle'
  if (at === 'first_today') return "Today's first candle"
  if (at === 'last_prev_day') return "Yesterday's last candle"
  return at.ago === 1 ? '1 candle ago' : `${at.ago} candles ago`
}

const plainNumber = (value: unknown): string => String(value)

/** 'EMA 20', 'MACD 12, 26, 9', 'MACD signal': the label, its parameters and a non-default output. */
export function indicatorWords(
  ind: string,
  params: Record<string, number | string> | undefined,
  out?: string
): string {
  const info: IndicatorInfo | undefined = INDICATOR_BY_ID.get(ind)
  if (!info) return ind
  const shown = info.params
    .map((param) => ({ param, value: params?.[param.name] ?? param.default }))
    // A source or kind left at its default is not worth a word; one the owner changed is.
    .filter(({ param, value }) => param.kind !== 'choice' || value !== param.default)
  const numbers = shown
    .filter(({ param }) => param.name !== 'source')
    .map(({ value }) => plainNumber(value))
  const source = shown.find(({ param }) => param.name === 'source')
  const base = numbers.length > 0 ? `${info.label} ${numbers.join(', ')}` : info.label
  const title = source ? `${base} of ${plainNumber(source.value).replace(/_/g, ' ')}` : base
  return out && out !== info.outs[0] ? `${title} ${out.replace(/_/g, ' ')}` : title
}

export interface Chips {
  /** The timeframe chip, when the operand reads candles. */
  tf: string | null
  /** The operand itself. */
  text: string
  /** The offset chip, when it is not the latest candle. */
  at: string | null
}

const OI_WORDS: Record<OiOperand['oi'], string> = {
  buildup: 'OI build-up',
  oi_change_pct: 'OI change %',
  oi_change: 'OI change',
}

/** What an open interest change is measured from (M9.9). */
export function windowWords(window: OiOperand['window']): string {
  if (window.kind === 'day') return "since yesterday's close"
  if (window.kind === 'open') return 'since the open'
  return window.kind === 'minutes' ? `last ${window.n} min` : `${window.n} candles`
}

/** How many strikes around the ATM a figure adds up; nothing for the ATM strike alone. */
const nearWords = (each: number): string | null =>
  each > 0 ? `${each} ${each === 1 ? 'strike' : 'strikes'} each side` : null

const BUILDUP = {
  long_buildup: 'Long build-up',
  short_buildup: 'Short build-up',
  short_covering: 'Short covering',
  long_unwinding: 'Long unwinding',
  none: 'None',
} as const

export function operandChips(operand: Operand | undefined): Chips {
  if (!operand) return { tf: null, text: '', at: null }
  if ('num' in operand) return { tf: null, text: operand.num, at: null }
  if ('field' in operand) {
    const info = FIELD_BY_ID.get(operand.field)
    return {
      tf: info?.candle ? tfWords(operand.tf) : null,
      text: info?.label ?? operand.field,
      at:
        info?.candle && operand.at !== undefined && operand.at !== 0
          ? offsetWords(operand.at)
          : null,
    }
  }
  if ('ind' in operand) {
    return {
      tf: tfWords(operand.tf),
      text: indicatorWords(operand.ind, operand.p, operand.out),
      at: operand.at !== undefined && operand.at !== 0 ? offsetWords(operand.at) : null,
    }
  }
  if ('oi' in operand) {
    if (!('window' in operand))
      return { tf: null, text: OI_NOW_BY_ID.get(operand.oi)?.label ?? operand.oi, at: null }
    return {
      tf: operand.window.kind === 'candles' ? tfWords(operand.tf) : null,
      text: `${OI_WORDS[operand.oi]} (${windowWords(operand.window)})`,
      at: null,
    }
  }
  if ('opt' in operand) {
    const info = OPTION_BY_ID.get(operand.opt)
    const base = info?.label ?? operand.opt
    // M9.10: 'ATM delta (NIFTY call)', 'ATM delta (put)' of the row's own underlying; M9.9:
    // 'ATM OI change (NIFTY call, 2 strikes each side, last 30 min)'.
    const whose = [
      operand.underlying && operand.underlying !== 'self' ? operand.underlying : null,
      info?.side ? (operand.side === 'PE' ? 'put' : 'call') : null,
    ]
      .filter(Boolean)
      .join(' ')
    const of = [
      whose,
      info?.near ? nearWords(operand.strikes ?? 0) : null,
      info?.near ? windowWords(operand.window ?? { kind: 'open' }) : null,
    ]
      .filter(Boolean)
      .join(', ')
    return {
      tf: info?.timed ? tfWords(operand.tf) : null,
      text: of ? `${base} (${of})` : base,
      at: null,
    }
  }
  if ('event' in operand) {
    // M9.13: 'Days to ex-date (Dividend)', 'Days to ex-date', 'Days to expiry'.
    const base = EVENT_BY_ID.get(operand.event)?.label ?? operand.event
    const kind = operand.event === 'ex_days' && operand.kind && operand.kind !== 'any'
    const of = kind
      ? ` (${EVENT_KINDS.find((k) => k.id === operand.kind)?.label ?? operand.kind})`
      : ''
    return { tf: null, text: `${base}${of}`, at: null }
  }
  if ('breadth' in operand) {
    return {
      tf: null,
      text: `% of ${BREADTH_BY_ID.get(operand.breadth)?.label ?? 'F&O stocks'}`,
      at: null,
    }
  }
  const sign = { add: '+', sub: '-', mul: '×', div: '÷' }[operand.math]
  const [a, b] = operand.args.map((arg) => inline(arg))
  return { tf: null, text: `${a} ${sign} ${b}`, at: null }
}

/** An operand on one line, for a calculation: '1.5 × SMA 20 (Volume)'. */
function inline(operand: Operand): string {
  const { tf, text, at } = operandChips(operand)
  return [tf, text, at].filter(Boolean).join(' ')
}

export const operatorWords = (id: string): string => OPERATOR_BY_ID.get(id)?.label ?? id

/**
 * The operator chip: its words with the arguments written in, as the owner reads them: 'Crosses
 * above', 'Is within 0.5 % of', 'Is rising for 3 candles', 'Is between 30 and 70', 'Is Doji'.
 */
export function operatorChip(clause: Pick<Clause, 'op' | 'args'>): string {
  const args = clause.args ?? {}
  const word = (value: unknown) => (value === undefined || value === '' ? '?' : String(value))
  switch (clause.op) {
    case 'between':
      return `Is between ${word(args.low)} and ${word(args.high)}`
    case 'within_pct':
      return `Is within ${word(args.pct)} % of`
    case 'rising':
      return `Is rising for ${word(args.n)} candles`
    case 'falling':
      return `Is falling for ${word(args.n)} candles`
    case 'is':
      return `Is ${typeof args.name === 'string' ? stateWords(args.name) : '?'}`
    default:
      return operatorWords(clause.op)
  }
}

/** 'bullish_engulfing' -> 'Bullish engulfing'; a build-up state in its own words. */
export function stateWords(name: string): string {
  if (name in BUILDUP) return BUILDUP[name as keyof typeof BUILDUP]
  const spaced = name.replace(/_/g, ' ')
  return spaced.charAt(0).toUpperCase() + spaced.slice(1)
}

/** The whole clause as one sentence, for a screen reader. */
export function clauseSentence(clause: Clause): string {
  const info = OPERATOR_BY_ID.get(clause.op)
  const parts = [inline(clause.left), operatorChip(clause).toLowerCase()]
  if (info?.arity === 'binary' && clause.right) parts.push(inline(clause.right))
  return parts.join(' ')
}

export { GROUP_TITLES }

/** '60 candles of 15 min and 20 of day': the history a screen reads before it can judge. */
export function needsWords(needs: Record<string, number> | undefined): string | null {
  const parts = Object.entries(needs ?? {})
    .filter(([, count]) => Number.isFinite(count) && count > 0)
    .map(([tf, count]) => {
      const frame = tf === 'D' ? 'D' : tf === 'W' ? 'W' : Number(tf)
      const label =
        frame === 'D' || frame === 'W'
          ? tfWords(frame).toLowerCase()
          : Number.isInteger(frame)
            ? tfWords(frame as TimeFrame)
            : tf
      return { label, count }
    })
  if (parts.length === 0) return null
  const text = parts
    .map(({ label, count }, i) =>
      i === 0 ? `${count} candles of ${label}` : `${count} of ${label}`
    )
    .join(' and ')
  return `Needs ${text} before it can judge every instrument.`
}

/** True when a reason says the history is still being collected (day and week candles at first). */
export const isWarming = (reason: string) => /warming up/i.test(reason)

/** The line that explains a warming-up reason, or null when no reason is one. */
export function warmingNote(reasons: readonly string[]): string | null {
  return reasons.some(isWarming)
    ? 'Some conditions are still collecting candles. They judge once enough history is in.'
    : null
}
