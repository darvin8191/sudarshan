import { describe, expect, it } from 'vitest'
import { DRIFT, drifted, legNow, mostOi, nearestStrike, pcrOf, type RowNow } from './chainData'
import type { ChainLeg, ChainRow } from './types'

const leg = (over: Partial<ChainLeg> = {}): ChainLeg => ({
  symbol: 'X',
  ltp: 100,
  close: 80,
  oi: 1_000,
  before: 900,
  ...over,
})
const now = (oi: number | null): RowNow['call'] => ({
  symbol: 'X',
  ltp: 1,
  percent: null,
  oi,
  change: null,
})
const row = (strike: number, call: number | null, put: number | null): RowNow => ({
  strike,
  call: now(call),
  put: now(put),
})

describe('a leg as it stands', () => {
  it('is what the service answered until its own ticks come', () => {
    expect(legNow(leg(), undefined, undefined)).toEqual({
      symbol: 'X',
      ltp: 100,
      percent: 25,
      oi: 1_000,
      change: 100,
    })
    const ticked = legNow(leg(), { ltp: 60, close: 80, oi: 850, at: 1 }, undefined)
    expect(ticked).toMatchObject({ ltp: 60, percent: -25, oi: 850, change: -50 })
  })

  it('has no change until there is something to count it from, and is never 0 for unknown', () => {
    expect(legNow(leg({ before: null }), undefined, undefined).change).toBeNull()
    expect(legNow(leg({ before: null }), { oi: 1_200, at: 1 }, 1_100).change).toBe(100)
    // the service's own count comes before this phone's
    expect(legNow(leg({ before: 900 }), { oi: 1_200, at: 1 }, 1_100).change).toBe(300)
    const unknown = legNow(leg({ ltp: null, oi: null, close: null }), undefined, undefined)
    expect(unknown).toMatchObject({ ltp: null, percent: null, oi: null, change: null })
  })
})

describe('the put-call ratio', () => {
  it('is of the strikes where both sides are known, and says how many', () => {
    const rows = [row(1, 100, 50), row(2, 100, 150), row(3, null, 999), row(4, 999, null)]
    expect(pcrOf(rows)).toEqual({ ratio: 1, strikes: 2 })
  })

  it('is not known with no call open interest, never 0 or infinite', () => {
    expect(pcrOf([])).toBeNull()
    expect(pcrOf([row(1, null, null)])).toBeNull()
    expect(pcrOf([row(1, 0, 5)])).toBeNull()
  })
})

describe('the strikes', () => {
  const ladder = Array.from(
    { length: 15 },
    (_, n): ChainRow => ({
      strike: 24_000 + n * 50,
      call: leg(),
      put: leg(),
    })
  )

  it('know the nearest to the index', () => {
    expect(nearestStrike(ladder, 24_174)).toBe(24_150)
    expect(nearestStrike(ladder, null)).toBeNull()
    expect(nearestStrike([], 24_000)).toBeNull()
  })

  it('are asked for again only once the index has left their middle', () => {
    const middle = 24_350
    expect(drifted(ladder, middle, 100)).toBe(false)
    expect(drifted(ladder, middle + 50 * DRIFT, 100)).toBe(false)
    expect(drifted(ladder, middle + 50 * (DRIFT + 1), 100)).toBe(true)
    expect(drifted(ladder, middle - 50 * (DRIFT + 1), 100)).toBe(true)
    // every listed strike is on the screen: there are no others to ask for
    expect(drifted(ladder, 1, 15)).toBe(false)
    expect(drifted(ladder, null, 100)).toBe(false)
  })

  it('give the longest bar to the most open interest', () => {
    expect(mostOi([row(1, 5, 9), row(2, 7, null)])).toBe(9)
    expect(mostOi([])).toBe(0)
  })
})
