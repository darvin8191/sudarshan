/**
 * Where a dragged order line may go (M4.7, N7.1), on `lineDrag.vectors.json`.
 */
import { describe, expect, it } from 'vitest'
import type { Order } from '@/types/trading'
import {
  backWords,
  type LinePart,
  MOVE_WAIT_MS,
  type MoveTarget,
  movingWords,
  NO_ANSWER_WAIT_MS,
  type SentMove,
  settle,
  target,
  unmovable,
} from './lineDrag'
import vectors from './lineDrag.vectors.json'

type Row = (string | number)[]

const orderOf = (row: Row): Order =>
  ({
    symbol: 'NIFTY09DEC2626000CE',
    exchange: 'NFO',
    product: 'MIS',
    orderid: 'A1',
    timestamp: '',
    action: row[0],
    pricetype: row[1],
    quantity: row[2],
    price: row[3],
    trigger_price: row[4],
    order_status: row[5],
  }) as Order

const drop = (row: Row, at: (string | number | null)[]) =>
  target(
    orderOf(row),
    at[0] as LinePart,
    at[1] as number,
    at[2] as number | null,
    at[3] as number | null
  )

describe('target', () => {
  for (const each of vectors.target)
    it(each.name, () => {
      const got = drop(each.order, each.drop)
      if (each.expect === null) return expect(got).toBeNull()
      if (typeof each.expect === 'string') return expect(got).toEqual({ problem: each.expect })
      const move = got as MoveTarget
      const [price, trigger, from, to] = each.expect
      expect([move.form.price, move.form.trigger_price, move.from, move.to]).toEqual([
        price,
        trigger,
        from,
        to,
      ])
      // Quantity and type go back as they are.
      expect(move.form.quantity).toBe(each.order[2])
      expect(move.form.pricetype).toBe(each.order[1])
    })

  it('a dragged stop-limit trigger takes its limit with it: never a buy limit under its trigger', () => {
    // Trigger 100.00, limit 100.50, trigger dragged to 103.00. A rule that moved the trigger
    // alone would send limit 100.50 under trigger 103.00.
    const move = drop(
      ['BUY', 'SL', 65, 100.5, 100, 'trigger pending'],
      ['trigger', 103, 0.05, null]
    )
    expect((move as MoveTarget).form).toEqual({
      pricetype: 'SL',
      quantity: 65,
      price: 103.5,
      trigger_price: 103,
    })
  })

  it('asks about what is left to fill and sends the whole quantity back', () => {
    const order = { ...orderOf(['BUY', 'LIMIT', 130, 102.5, 0, 'open']), pending_quantity: 65 }
    const move = target(order, 'price', 104.05, 0.05, null) as MoveTarget
    expect(move.question).toBe('Move BUY 65 LIMIT from ₹102.50 to ₹104.05?')
    expect(move.form.quantity).toBe(130)
  })

  it('a height that is not a price is no move', () => {
    expect(
      drop(['BUY', 'LIMIT', 65, 102.5, 0, 'open'], ['price', Number.NaN, 0.05, null])
    ).toBeNull()
  })
})

describe('the words', () => {
  for (const each of vectors.words)
    it(each.name, () => {
      const move = drop(each.order, each.drop) as MoveTarget
      expect(move.question).toBe(each.question)
      expect(move.warnings).toEqual(each.warnings)
    })

  it('never says "arm"', () => {
    expect(JSON.stringify(vectors)).not.toMatch(/\barm(ed|ing)?\b/i)
  })
})

describe('unmovable', () => {
  for (const each of vectors.unmovable)
    it(each.name, () => {
      expect(unmovable(orderOf(each.order), each.flags)).toBe(each.expect)
    })
})

describe('settle', () => {
  for (const each of vectors.settle)
    it(each.name, () => {
      const [part, from, to, reads] = each.move as [LinePart, number, number, number]
      const move: SentMove = { orderid: 'A1', part, from, to, sentAt: 1_000, reads }
      const order = each.order ? orderOf(each.order) : null
      expect(settle(move, order, 1_000 + each.after)).toBe(each.expect)
    })
})

describe('what the label and the notice say', () => {
  const move: SentMove = {
    orderid: 'A1',
    part: 'price',
    from: 102.5,
    to: 104.05,
    sentAt: 0,
    reads: 0,
  }
  it('a sent move', () => {
    // No time on the label: with one it ran past a 320 px screen with Larger text (review M6).
    expect(movingWords(move, 2)).toBe('Moving to ₹104.05 · sent')
  })
  it('a move that may have gone is not confirmed, never failed, and waits its whole time', () => {
    const lost: SentMove = { ...move, held: 'unanswered' }
    expect(movingWords(lost, 2)).toBe('To ₹104.05 · not confirmed')
    expect(backWords(lost, 2, false)).toBe(
      'This move was not confirmed, and Upstox still shows ₹102.50 for this order. Open Orders to check it before moving it again.'
    )
    const old = { price: 102.5, trigger_price: 0, order_status: 'open', pricetype: 'LIMIT' }
    // Two reads at the old price end an accepted move; a lost answer's book may not have it yet.
    expect(settle({ ...move, reads: 2 }, old, 1000)).toBe('back')
    expect(settle({ ...lost, reads: 2 }, old, 1000)).toBe('moving')
    expect(settle(lost, old, NO_ANSWER_WAIT_MS - 1)).toBe('moving')
    expect(settle(lost, old, NO_ANSWER_WAIT_MS)).toBe('back')
    const unsure: SentMove = { ...move, held: 'unconfirmed', reads: 5 }
    expect(settle(unsure, old, MOVE_WAIT_MS - 1)).toBe('moving')
    expect(settle(unsure, old, MOVE_WAIT_MS)).toBe('back')
    expect(settle(lost, { ...old, price: 104.05 }, 1000)).toBe('done')
  })
  it('a move the book did not take', () => {
    expect(backWords(move, 2, false)).toBe(
      'Upstox still shows ₹102.50 for this order. Open Orders to check it.'
    )
    expect(backWords(move, 2, true)).toBe(
      'The sandbox still shows ₹102.50 for this order. Open Orders to check it.'
    )
  })
})
