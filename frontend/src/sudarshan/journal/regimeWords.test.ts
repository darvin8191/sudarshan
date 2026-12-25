/** The words of TRINETRA's regime at a trade's entry and of the split by it. */
import { describe, expect, it } from 'vitest'
import { metrics } from './fixtures'
import { regimeAtEntry, regimeNotes } from './regimeWords'

const row = (name: string, trips: number) => ({ name, metrics: metrics({ trips }) })

describe('the regime at entry', () => {
  it('quotes the label as it came, with the index, the bias and the confidence', () => {
    const known = {
      instrument: 'BANKNIFTY',
      known: true,
      label: 'FII distribution',
      bias: 'bear',
      confidence: '0.71',
    }
    expect(regimeAtEntry(known)).toBe(
      'TRINETRA read BANKNIFTY as FII distribution (bearish, confidence 0.71).'
    )
    expect(regimeAtEntry({ ...known, bias: null, confidence: null })).toBe(
      'TRINETRA read BANKNIFTY as FII distribution.'
    )
  })

  it('says a reading that is not known is not, and guesses nothing', () => {
    const words = regimeAtEntry({
      instrument: 'NIFTY',
      known: false,
      label: null,
      bias: null,
      confidence: null,
    })
    expect(words).toContain('no fresh reading of NIFTY when this trade was opened')
    expect(words).toContain('not known')
  })
})

describe('the split by it', () => {
  it('says how many trades it leaves out, and what a small group is worth', () => {
    expect(
      regimeNotes({ rows: [row('Mark-up', 21), row('Sideways', 3)], without: 6, few: 20 })
    ).toEqual([
      '6 of 30 trades have no reading: TRINETRA was not publishing at their entry, or the trade is on another market.',
      'A group of under 20 trades can come out either way by chance.',
    ])
    expect(regimeNotes({ rows: [row('Mark-up', 21)], without: 1, few: 20 })).toEqual([
      '1 of 22 trades has no reading: TRINETRA was not publishing at its entry, or the trade is on another market.',
    ])
    expect(regimeNotes({ rows: [row('Mark-up', 21)], without: 0, few: 20 })).toEqual([])
  })

  it('says so when no trade has one', () => {
    expect(regimeNotes({ rows: [], without: 4, few: 20 })).toEqual([
      'TRINETRA had no fresh reading at the entry of any of the 4 trades in this period.',
    ])
    expect(regimeNotes({ rows: [], without: 1, few: 20 })[0]).toContain('of the trade in')
  })
})
