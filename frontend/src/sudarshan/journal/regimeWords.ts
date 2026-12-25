/**
 * What the journal says of TRINETRA's regime at a trade's entry (J1) and of the results split by it
 * (J2). Free of React; the label is TRINETRA's own word and is quoted as it came.
 */
import { countText } from './live'
import type { RegimeSplit, TripContext } from './types'

const BIAS: Record<string, string> = { bull: 'bullish', bear: 'bearish', neutral: 'neutral' }

/** The sentence on a trade's sheet. */
export function regimeAtEntry(context: TripContext): string {
  const { instrument, known, label, bias, confidence } = context
  if (!known || !label) {
    return `TRINETRA had no fresh reading of ${instrument} when this trade was opened, so its regime is not known.`
  }
  const parts = [
    bias ? BIAS[bias] : undefined,
    confidence !== null ? `confidence ${confidence}` : undefined,
  ].filter((part) => part !== undefined)
  return `TRINETRA read ${instrument} as ${label}${parts.length ? ` (${parts.join(', ')})` : ''}.`
}

/** Under the split: the trades it leaves out, and what a small group is worth. */
export function regimeNotes(split: RegimeSplit): string[] {
  const out: string[] = []
  const known = split.rows.reduce((sum, row) => sum + row.metrics.trips, 0)
  if (split.without > 0) {
    const n = countText(split.without)
    const all = known + split.without
    out.push(
      known === 0
        ? `TRINETRA had no fresh reading at the entry of ${all === 1 ? 'the trade' : `any of the ${countText(all)} trades`} in this period.`
        : `${n} of ${countText(all)} trades ${split.without === 1 ? 'has' : 'have'} no reading: TRINETRA was not publishing at ${split.without === 1 ? 'its' : 'their'} entry, or the trade is on another market.`
    )
  }
  if (split.rows.some((row) => row.metrics.trips < split.few)) {
    out.push(`A group of under ${split.few} trades can come out either way by chance.`)
  }
  return out
}
