import { describe, expect, it } from 'vitest'
import vectors from '../../../../sudarshan/screener/tests/vectors/buildup.json'
import { buildupState, changePct, MIN_OI_PCT, MIN_PRICE_PCT, moved, STATE_WORDS } from './buildup'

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
