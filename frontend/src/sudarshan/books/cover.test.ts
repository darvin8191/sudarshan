/**
 * Closing orders against what is held (M5.20 N10.1): the phone's rule on the
 * vector file the server's `sudarshan/books/cover.py` reads too.
 */
import { describe, expect, it } from 'vitest'
import vectors from '../../../../sudarshan/books/tests/vectors/cover.json'
import {
  type CoverFill,
  type CoverOrder,
  cover,
  heldForRule,
  soldFromHoldings,
  uncovered,
} from './cover'

interface Case {
  name: string
  held: Record<string, number> | null
  orders: CoverOrder[]
  last_fill: CoverFill | null
  want: ReturnType<typeof cover>
}
const cases = vectors.cases as unknown as Case[]
const named = (name: string): Case => {
  const found = cases.find((one) => one.name === name)
  if (!found) throw new Error(`no vector named ${name}`)
  return found
}

describe('heldForRule: a sale from holdings is nothing held (v0.23.0 server review M2)', () => {
  const held = vectors.cash_held as unknown as Array<{
    name: string
    exchange: string
    held: Record<string, number> | null
    want: Record<string, number> | null
  }>
  it.each(held)('$name', (vector) => {
    const before = JSON.stringify(vector)
    expect(heldForRule(vector.exchange, vector.held)).toEqual(vector.want)
    expect(JSON.stringify(vector)).toBe(before)
  })

  it('the vector is what the rule is asked: as a short, the BUY limit read as more than is held', () => {
    const vector = (
      vectors.cases as unknown as Array<
        Case & { exchange?: string; held_before?: Record<string, number> }
      >
    ).find((one) => one.held_before !== undefined)
    if (!vector?.held_before || !vector.exchange) throw new Error('no such vector')
    expect(heldForRule(vector.exchange, vector.held_before)).toEqual(vector.held)
    const wrong = cover(vector.held_before, vector.orders, vector.last_fill)
    expect(wrong.targets).toEqual(['B1'])
    expect(wrong.excess_target).toBe(40)
  })
})

describe('soldFromHoldings: shares sold out of the holdings are no position (E58)', () => {
  const rows = vectors.sold_from_holdings as unknown as Array<{
    name: string
    exchange: string
    product: string
    quantity: unknown
    want: boolean
  }>
  it.each(rows)('$name: $want', ({ exchange, product, quantity, want }) => {
    expect(soldFromHoldings({ exchange, product, quantity })).toBe(want)
  })
})

describe('cover: closing orders against what is held', () => {
  it.each(cases)('$name', (vector) => {
    const before = JSON.stringify(vector)
    expect(cover(vector.held, vector.orders, vector.last_fill)).toEqual(vector.want)
    expect(JSON.stringify(vector)).toBe(before)
  })

  it('never names an order placed after the fill, and names the same order placed before it', () => {
    // A rule that named every working order on a flat instrument would flag a fresh entry stop.
    const vector = named('flat, and a buy stop placed after the last fill is a new entry')
    expect(cover(vector.held, vector.orders, vector.last_fill).leftover).toEqual([])
    const fill = vector.last_fill as CoverFill
    const older = [{ ...vector.orders[0], placed_at: fill.at - 1 }]
    const answer = cover(vector.held, older, fill)
    expect(answer.leftover).toEqual(['E1'])
    expect(answer.effect).toBe('opens_long')
  })

  it('says not checked, never nothing left, when what is held is unknown', () => {
    expect(cover(null, [], null).checked).toBe(false)
    expect(cover({ MIS: 'many' }, [], null).checked).toBe(false)
    expect(uncovered(cover(null, [], null), 'stop')).toBeNull()
  })

  it('counts what no working order covers yet', () => {
    const answer = cover(
      { MIS: 130 },
      [{ id: 'S', side: 'SELL', remaining: 65, pricetype: 'SL', product: 'MIS', placed_at: 1 }],
      null
    )
    expect(uncovered(answer, 'stop')).toBe(65)
    expect(uncovered(answer, 'target')).toBe(130)
    const over = cover(
      { MIS: 65 },
      [{ id: 'S', side: 'SELL', remaining: 130, pricetype: 'SL-M', product: 'MIS', placed_at: 1 }],
      null
    )
    expect(uncovered(over, 'stop')).toBe(0)
  })
})
