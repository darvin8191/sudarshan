import { describe, expect, it } from 'vitest'
import { settledLeg, timeValueEnds } from './settled'

const at = (iso: string) => Date.parse(`${iso}+05:30`)

describe('when an option has no time value left', () => {
  it('is 15:30 on the expiry day, for a stock that trades on to 15:45 too', () => {
    expect(timeValueEnds(at('2026-12-29T15:45:00'))).toBe(at('2026-12-29T15:30:00'))
    expect(timeValueEnds(at('2026-12-29T15:30:00'))).toBe(at('2026-12-29T15:30:00'))
    // A stop at midnight in India is still that day's.
    expect(timeValueEnds(at('2026-12-29T23:59:59'))).toBe(at('2026-12-29T15:30:00'))
  })

  it('is the stop itself on a day that closes earlier', () => {
    expect(timeValueEnds(at('2026-12-29T13:00:00'))).toBe(at('2026-12-29T13:00:00'))
    expect(timeValueEnds(at('2026-12-29T00:00:00'))).toBe(at('2026-12-29T00:00:00'))
  })
})

describe('a stock option with its settlement price fixed', () => {
  it('is the shares in the money and nothing otherwise, with no IV', () => {
    const rest = { iv: null, gamma: 0, theta: 0, vega: 0 }
    expect(settledLeg('c', 1310, 1300)).toEqual({ ...rest, delta: 1 })
    expect(settledLeg('c', 1310, 1320)).toEqual({ ...rest, delta: 0 })
    expect(settledLeg('p', 1310, 1320)).toEqual({ ...rest, delta: -1 })
    expect(settledLeg('p', 1310, 1300)).toEqual({ ...rest, delta: 0 })
    expect(settledLeg('c', 1310, 1310).delta).toBe(0)
    expect(settledLeg('p', 1310, 1310).delta).toBe(0)
  })
})
