import { describe, expect, it } from 'vitest'
import { formatPoints } from '@/sudarshan/dashboard/format'
import { breadthOf, indexParts, type Parts, type ShareChange } from './moves'

const share = (symbol: string, percent: number | null): ShareChange => ({ symbol, percent })
const INDEX = { level: 25912.35, base: 25803.9 }
/** What the card shows, added up the way a reader would: to one place, from the figures drawn. */
const sum = ({ up, down, others }: Parts) =>
  Math.round([...up, ...down].reduce((all, part) => all + part.points * 10, others.points * 10)) /
  10

describe('the parts of an index in its move', () => {
  it('is weight x change x previous close, the biggest first on each side', () => {
    const parts = indexParts(
      [
        { symbol: 'INFY', weight: 3.46 },
        { symbol: 'HDFCBANK', weight: 11.09 },
        { symbol: 'ICICIBANK', weight: 9.99 },
        { symbol: 'RELIANCE', weight: 7.65 },
      ],
      [
        share('HDFCBANK', 0.92),
        share('ICICIBANK', 0.61),
        share('RELIANCE', -0.74),
        share('INFY', -1.25),
        share('TCS', 2),
      ],
      INDEX
    )
    // 11.09% x 0.92% x 25,803.9 = 26.33 points, and so on
    expect(parts.up).toEqual([
      { symbol: 'HDFCBANK', points: 26.3 },
      { symbol: 'ICICIBANK', points: 15.7 },
    ])
    expect(parts.down).toEqual([
      { symbol: 'RELIANCE', points: -14.6 },
      { symbol: 'INFY', points: -11.2 },
    ])
    expect(parts.total).toBe(108.4)
    expect(parts.others).toEqual({ count: 1, points: 92.2 })
    expect(sum(parts)).toBe(parts.total)
  })

  it('adds up to the index move whatever is rounded, missing, flat or beyond five a side', () => {
    const weights = Array.from({ length: 10 }, (_, at) => ({ symbol: `S${at}`, weight: 5.05 }))
    for (let round = 0; round < 40; round += 1) {
      const shares = Array.from({ length: 50 }, (_, at) =>
        share(`S${at}`, (at * 7 + round) % 11 === 0 ? null : Math.sin(at * 3 + round) * 1.7)
      )
      const index = { level: 25000 + Math.cos(round) * 180.37, base: 25000 }
      const parts = indexParts(weights, shares, index)
      expect(sum(parts)).toBe(parts.total)
      expect(parts.up.length).toBeLessThanOrEqual(5)
      expect(parts.down.length).toBeLessThanOrEqual(5)
      expect(parts.up.length + parts.down.length + parts.others.count).toBe(50)
    }
  })

  it('rounds an exact half as the headline writes it, up and down alike', () => {
    for (const [level, total, written] of [
      [99.75, -0.3, '\u22120.3'],
      [100.25, 0.3, '+0.3'],
      [87.25, -12.8, '\u221212.8'],
    ] as const) {
      const parts = indexParts([], [share('A', 1)], { level, base: 100 })
      expect(parts.total).toBe(total)
      expect(formatPoints(level - 100, 1)).toBe(written)
      expect(formatPoints(parts.others.points, 1)).toBe(written)
    }
  })

  it('leaves a share without a price, or with no part to show, among the others', () => {
    const parts = indexParts(
      [
        { symbol: 'A', weight: 10 },
        { symbol: 'B', weight: 9 },
        { symbol: 'C', weight: 8 },
      ],
      [share('A', null), share('B', 0), share('C', 0.0001), share('D', 1)],
      INDEX
    )
    expect([parts.up, parts.down]).toEqual([[], []])
    expect(parts.others).toEqual({ count: 4, points: 108.4 })
  })
})

describe('the breadth of an index', () => {
  it('counts up, down and unchanged, and never a share it has no change of', () => {
    const shares = [share('A', 0.01), share('B', -0.01), share('C', 0), share('D', null)]
    expect(breadthOf(shares)).toEqual({ up: 1, down: 1, same: 1, unknown: ['D'] })
  })
})
