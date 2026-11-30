import { describe, expect, it } from 'vitest'
import { type DayClose, ordinal, realised, spreadWords, YEAR_SESSIONS, yearOf } from './volContext'
import vectors from './volContext.vectors.json'

const FIRST = Date.UTC(2025, 5, 1)
const dayAt = (i: number) => new Date(FIRST + i * 86_400_000).toISOString().slice(0, 10)

/** [close, sessions] runs laid out on consecutive days, then the day after the last. */
function laidOut(runs: number[][], from = 0): { closes: DayClose[]; next: number } {
  const closes: DayClose[] = []
  let i = from
  for (const [close, count] of runs)
    for (let n = 0; n < count; n += 1) closes.push({ day: dayAt(i++), close })
  return { closes, next: i }
}

describe('where a value stands in its year (V1)', () => {
  for (const each of vectors.year) {
    it(each.name, () => {
      const { closes, next } = laidOut(each.runs)
      const after = 'after' in each ? laidOut(each.after as number[][], next).closes : []
      const place = yearOf([...after, ...closes], each.value, dayAt(next))
      expect(place).toMatchObject(each.expect)
      if (place.kind === 'placed') expect(place.lastDay).toBe(dayAt(next - 1))
    })
  }

  it('is a year of 252 sessions', () => {
    expect(YEAR_SESSIONS).toBe(252)
  })
})

describe('realised volatility over 20 sessions (V2)', () => {
  for (const each of vectors.realised) {
    it(each.name, () => {
      const closes = each.closes.map((close, i) => ({ day: dayAt(i), close }))
      const found = realised(closes)
      if (each.expect.kind === 'value') {
        expect(found.kind).toBe('value')
        if (found.kind === 'value') expect(found.value).toBeCloseTo(each.expect.value as number, 2)
      } else expect(found).toEqual(each.expect)
    })
  }

  it('reads closes in date order, however they arrive', () => {
    const closes = vectors.realised[0].closes.map((close, i) => ({ day: dayAt(i), close }))
    const shuffled = [...closes].reverse()
    expect(realised(shuffled)).toEqual(realised(closes))
  })
})

describe('the words', () => {
  it('says an ordinal as a trader reads it', () => {
    expect([0, 1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 61, 100].map(ordinal)).toEqual([
      '0th',
      '1st',
      '2nd',
      '3rd',
      '4th',
      '11th',
      '12th',
      '13th',
      '21st',
      '22nd',
      '23rd',
      '61st',
      '100th',
    ])
  })

  it('says how far ATM IV sits from realised, in points, with no sign to misread', () => {
    expect(spreadWords(13.1, 11.8)).toBe('1.3 points above')
    expect(spreadWords(11.0, 11.8)).toBe('0.8 points below')
    expect(spreadWords(12.8, 11.8)).toBe('1.0 points above')
    expect(spreadWords(11.84, 11.8)).toBe('level with it')
  })
})
