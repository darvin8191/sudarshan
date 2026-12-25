// The form asks for lots or for shares by the chart's name, as the server will read it: both sides
// go through the same list (sudarshan/automation/tests/symbol_vectors.json).
import { describe, expect, it } from 'vitest'
import vectors from '../../../../sudarshan/automation/tests/symbol_vectors.json'
import { inLots } from './StrategySheet'

const CHARTS = vectors.in_lots.charts as [string, boolean][]

describe('lots or shares', () => {
  it.each(CHARTS)('%s in lots: %s', (chart, lots) => {
    expect(inLots({ kind: 'same', chart })).toBe(lots)
    expect(inLots({ kind: 'same', chart: ` ${chart.toLowerCase()} ` })).toBe(lots)
  })

  it('a strategy that names its future or option is always in lots', () => {
    expect(inLots({ kind: 'future', chart: 'NSE:RELIANCE' })).toBe(true)
    expect(inLots({ kind: 'option', chart: '' })).toBe(true)
  })
})
