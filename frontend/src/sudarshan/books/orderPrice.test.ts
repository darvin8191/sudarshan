import { describe, expect, it } from 'vitest'
import { byShownPrice, shownPrice } from './orderPrice'

const market = (price: number, average_price: number) => ({
  pricetype: 'MARKET',
  price,
  average_price,
})
const limit = (price: number) => ({ pricetype: 'LIMIT', price })

describe('the price an order is sorted and exported by', () => {
  it('is a market order’s average, never the price the sandbox kept for its margin', () => {
    expect(shownPrice(market(102.95, 103.15))).toBe(103.15)
    expect(shownPrice(market(102.95, 0))).toBeNull()
    expect(shownPrice({ pricetype: 'SL-M', price: 87.1, average_price: '86.95' })).toBe(86.95)
    expect(shownPrice({ pricetype: 'SL-M', price: 87.1 })).toBeNull()
  })

  it('is the limit price of an order that has one, filled or not, as text or as a number', () => {
    expect(shownPrice(limit(101))).toBe(101)
    expect(shownPrice({ pricetype: 'SL', price: '87.10', average_price: 87 })).toBe(87.1)
    expect(shownPrice({ pricetype: 'LIMIT', price: 0 })).toBeNull()
  })

  it('sorts by it, with an order that has no price last both ways', () => {
    const book = [market(102.95, 0), limit(105), market(110, 101), limit(99)]
    const sorted = (direction: 'asc' | 'desc') =>
      [...book].sort((a, b) => byShownPrice(a, b, direction)).map(shownPrice)
    expect(sorted('asc')).toEqual([99, 101, 105, null])
    expect(sorted('desc')).toEqual([105, 101, 99, null])
  })
})
