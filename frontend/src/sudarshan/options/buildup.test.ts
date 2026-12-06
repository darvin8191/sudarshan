import { describe, expect, it } from 'vitest'
import vectors from '../../../../sudarshan/screener/tests/vectors/buildup.json'
import {
  buildupState,
  changePct,
  countStates,
  MIN_OI_PCT,
  MIN_PRICE_PCT,
  moved,
  type Ranked,
  rankRows,
  STATE_WORDS,
} from './buildup'

interface Case {
  id: string
  price: [number, number]
  oi: [number | null, number]
  expect: string
  min_price?: string
  min_oi?: string
}
const cases = vectors.cases as unknown as Case[]

describe('the build-up rule on the screener’s vectors (M11.11, N6.2)', () => {
  it('holds the minimums the vector file names', () => {
    expect(String(MIN_PRICE_PCT)).toBe(vectors.defaults.min_price)
    expect(String(MIN_OI_PCT)).toBe(vectors.defaults.min_oi)
    expect(cases.length).toBeGreaterThanOrEqual(18)
  })

  it.each(cases.map((each) => [each.id, each] as const))('%s', (_id, each) => {
    const [close, last] = each.price
    const [before, oi] = each.oi
    const got = buildupState(
      last / 100,
      close / 100,
      oi,
      before,
      Number(each.min_price ?? vectors.defaults.min_price),
      Number(each.min_oi ?? vectors.defaults.min_oi)
    )
    expect(got).toBe(each.expect)
  })

  it('reads price up with open interest down as short covering, not as long unwinding', () => {
    // The case that tells the rule from one keyed on open interest alone.
    expect(buildupState(1005, 1000, 970_000, 1_000_000)).toBe('short_covering')
    expect(buildupState(995, 1000, 970_000, 1_000_000)).toBe('long_unwinding')
    expect(buildupState(1005, 1000, 1_030_000, 1_000_000)).toBe('long_buildup')
    expect(buildupState(995, 1000, 1_030_000, 1_000_000)).toBe('short_buildup')
  })

  it('says unknown, never none, when a figure is missing', () => {
    expect(buildupState(1005, 1000, 970_000, null)).toBe('unknown')
    expect(buildupState(1005, 1000, 970_000, undefined)).toBe('unknown')
    expect(buildupState(1005, 1000, null, 1_000_000)).toBe('unknown')
    expect(buildupState(null, 1000, 970_000, 1_000_000)).toBe('unknown')
    expect(buildupState(1005, null, 970_000, 1_000_000)).toBe('unknown')
    // A price of 0 is no price, and a change is never measured from 0.
    expect(buildupState(0, 1000, 970_000, 1_000_000)).toBe('unknown')
    expect(buildupState(1005, 0, 970_000, 1_000_000)).toBe('unknown')
    expect(buildupState(Number.NaN, 1000, 970_000, 1_000_000)).toBe('unknown')
  })

  it('counts a move that sits exactly on a minimum, whatever a float makes of it', () => {
    // 0.1 + 0.2 style traps: 1,001.00 against 1,000.00 is exactly 0.1%.
    expect(buildupState(1001, 1000, 1_010_000, 1_000_000)).toBe('long_buildup')
    expect(buildupState(1000.9, 1000, 1_010_000, 1_000_000)).toBe('none')
    expect(buildupState(0.35, 0.3, 101, 100)).toBe('long_buildup')
    expect(moved(100_100, 100_000, 0.1)).toBe(1)
    expect(moved(100_099, 100_000, 0.1)).toBe(0)
    expect(moved(5, 5, 0)).toBe(0)
  })

  it('has words for every state, and none of them an instruction or a forecast', () => {
    for (const words of Object.values(STATE_WORDS))
      expect(words).not.toMatch(/\b(buy|sell|bullish|bearish|will)\b/i)
    expect(STATE_WORDS.none).toBe('No clear build-up')
  })

  it('measures a change in percent of its reference, and from nothing when there is none', () => {
    expect(changePct(105, 100)).toBeCloseTo(5)
    expect(changePct(95, 100)).toBeCloseTo(-5)
    expect(changePct(95, 0)).toBeNull()
    expect(changePct(95, null)).toBeNull()
    expect(changePct(undefined, 100)).toBeNull()
  })
})

describe('the board’s chips and order (M11.11, N6.3)', () => {
  const row = (name: string, state: Ranked['state'], oiChangePct: number | null): Ranked => ({
    name,
    state,
    oiChangePct,
  })
  const rows = [
    row('A', 'long_buildup', 2),
    row('B', 'long_buildup', 9),
    row('C', 'short_covering', -12),
    row('D', 'none', 0.4),
    row('E', 'unknown', null),
    row('F', 'long_unwinding', -3),
    row('G', 'short_covering', -4),
  ]

  it('counts only the rows that have one of the four states', () => {
    expect(countStates(rows)).toEqual({
      long_buildup: 2,
      short_buildup: 0,
      short_covering: 2,
      long_unwinding: 1,
    })
  })

  it('sorts a state by the size of its open-interest change, largest first', () => {
    expect(rankRows(rows, 'long_buildup').map((each) => each.name)).toEqual(['B', 'A'])
    expect(rankRows(rows, 'short_covering').map((each) => each.name)).toEqual(['C', 'G'])
    expect(rankRows(rows, 'short_buildup')).toEqual([])
  })

  it('sorts All by the size of the change, with no figure from yesterday last', () => {
    expect(rankRows(rows, 'all').map((each) => each.name)).toEqual([
      'C',
      'B',
      'G',
      'F',
      'A',
      'D',
      'E',
    ])
  })

  it('keeps rows with the same move in name order, so they never swap between frames', () => {
    const same = [row('Z', 'unknown', null), row('M', 'unknown', null), row('A', 'unknown', null)]
    expect(rankRows(same, 'all').map((each) => each.name)).toEqual(['A', 'M', 'Z'])
    expect(same.map((each) => each.name)).toEqual(['Z', 'M', 'A'])
  })
})
