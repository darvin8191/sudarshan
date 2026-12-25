/** The two books as the cover rule's inputs (M5.20 N9.3). */
import { describe, expect, it } from 'vitest'
import type { Order, Position } from '@/types/trading'
import { coverOfBooks, filledOf, heldOf, instrumentKey, rowCovered } from './coverBooks'
import type { BookOrder } from './orderFold'

const CALL = 'NIFTY10DEC2625900CE'
const row = (over: Record<string, unknown> = {}): Position =>
  ({
    symbol: CALL,
    exchange: 'NFO',
    product: 'MIS',
    quantity: 65,
    average_price: 110,
    ltp: 118,
    pnl: 0,
    pnlpercent: 0,
    day_buy_quantity: 65,
    day_sell_quantity: 0,
    ...over,
  }) as Position
const order = (over: Record<string, unknown>): Order =>
  ({
    symbol: CALL,
    exchange: 'NFO',
    action: 'SELL',
    quantity: 65,
    price: 0,
    trigger_price: 0,
    pricetype: 'MARKET',
    product: 'MIS',
    orderid: 'X',
    order_status: 'complete',
    timestamp: '2026-12-07 09:20:00',
    ...over,
  }) as Order
const BUY = order({ orderid: 'B1', action: 'BUY' })
const STOP = order({
  orderid: 'S1',
  pricetype: 'SL',
  price: 87.1,
  trigger_price: 88,
  order_status: 'trigger pending',
  timestamp: '2026-12-07 09:21:00',
})
const TARGET = order({
  orderid: 'T1',
  pricetype: 'LIMIT',
  price: 132,
  order_status: 'open',
  timestamp: '2026-12-07 09:22:00',
})
const key = instrumentKey('NFO', CALL)

describe('what is held, from the row and the fills it does not show yet', () => {
  it('adds a fill the order book has and the row has not', () => {
    // The target filled a moment ago; the row still says 65 bought, none sold.
    const filled = { ...TARGET, order_status: 'complete' } as BookOrder
    expect(heldOf([row()], [BUY, STOP, filled] as BookOrder[])).toEqual({ MIS: 0 })
  })

  it('uses the rows as read when an order does not say how much filled', () => {
    // An open limit order may have part-filled: the REST book does not say.
    expect(heldOf([row()], [BUY, TARGET] as BookOrder[])).toEqual({ MIS: 65 })
    expect(filledOf(TARGET as BookOrder)).toBeNull()
    expect(filledOf({ ...TARGET, filled_quantity: 30 } as BookOrder)).toBe(30)
    expect(filledOf(STOP as BookOrder)).toBe(0)
  })

  it('uses the rows as read when they do not say what was traded today, or show more than the book', () => {
    const bare = row({ day_buy_quantity: undefined, day_sell_quantity: undefined })
    expect(heldOf([bare], [BUY] as BookOrder[])).toEqual({ MIS: 65 })
    // Converted in the broker's app: the NRML row has no order behind it.
    const converted = row({ product: 'NRML' })
    expect(heldOf([converted], [BUY] as BookOrder[])).toEqual({ NRML: 65 })
  })
})

describe('an instrument the positions do not list (v0.27.0)', () => {
  // 65 carried from yesterday and sold today at 10:00, a BUY stop of his still working, and no
  // positions row of the contract: today's orders alone say "short 65".
  const sold = order({ orderid: 'X1', order_status: 'complete', timestamp: '2026-12-07 10:00:00' })
  const stop = order({
    orderid: 'B1',
    action: 'BUY',
    pricetype: 'SL',
    trigger_price: 140,
    price: 141,
    order_status: 'trigger pending',
    timestamp: '2026-12-07 09:20:00',
  })
  const at = Date.parse('2026-12-07T10:00:00')

  it('is read from its fills a moment after them, as a position opened just now is', () => {
    const entry = coverOfBooks([], [sold, stop], () => null, at + 5_000).get(key)
    expect(entry?.held).toEqual({ MIS: -65 })
    expect(entry?.answer.checked).toBe(true)
  })

  it('is not checked once the row is overdue, or with no clock: never flat, never short', () => {
    for (const now of [at + 3_600_000, null]) {
      const entry = coverOfBooks([], [sold, stop], () => null, now).get(key)
      expect(entry?.held).toBeNull()
      expect(entry?.answer.checked).toBe(false)
      expect(entry?.answer.leftover).toEqual([])
    }
  })

  it('is read as before when a row lists it, whatever the time', () => {
    const flat = row({ quantity: 0, day_buy_quantity: 0, day_sell_quantity: 65 })
    const entry = coverOfBooks([flat], [sold, stop], () => null, at + 3_600_000).get(key)
    expect(entry?.held).toEqual({ MIS: 0 })
    expect(entry?.answer.checked).toBe(true)
  })
})

describe('the books through the rule', () => {
  it('names the stop left working the moment the target is known to have filled', () => {
    const filled = { ...TARGET, order_status: 'complete' }
    const heard = (id: string) => (id === 'T1' ? Date.parse('2026-12-07T10:30:00') : null)
    const entry = coverOfBooks([row()], [BUY, STOP, filled], heard).get(key)
    expect(entry?.held).toEqual({ MIS: 0 })
    expect(entry?.answer.leftover).toEqual(['S1'])
    expect(entry?.answer.effect).toBe('opens_short')
  })

  it('names nothing for a stop placed after the last fill', () => {
    const closed = row({ quantity: 0, day_sell_quantity: 65 })
    const exit = order({ orderid: 'M1', timestamp: '2026-12-07 09:40:00' })
    const fresh = { ...STOP, action: 'BUY', timestamp: '2026-12-07 09:45:00' }
    const entry = coverOfBooks([closed], [BUY, exit, fresh]).get(key)
    expect(entry?.answer.checked).toBe(true)
    expect(entry?.answer.leftover).toEqual([])
  })

  it('answers nothing while either book is unread', () => {
    expect(coverOfBooks([row()], null).size).toBe(0)
    expect(coverOfBooks(null, [BUY, STOP]).get(key)?.answer.checked).toBe(false)
  })

  it('leaves a delivery sale from holdings out, and keeps one backed by shares bought today', () => {
    const sell = order({
      symbol: 'INFY',
      exchange: 'NSE',
      product: 'CNC',
      pricetype: 'LIMIT',
      price: 1650,
      quantity: 10,
      orderid: 'H1',
      order_status: 'open',
    })
    const alone = coverOfBooks([], [sell]).get(instrumentKey('NSE', 'INFY'))
    expect(alone?.answer.targets).toEqual([])
    const bought = row({
      symbol: 'INFY',
      exchange: 'NSE',
      product: 'CNC',
      quantity: 10,
      day_buy_quantity: undefined,
    })
    const backed = coverOfBooks([bought], [sell]).get(instrumentKey('NSE', 'INFY'))
    expect(backed?.answer.targets).toEqual(['H1'])
  })

  // v0.23.0 server review M2: the sale read as a short of 10, and the card said "BUY limit
  // orders for 50, 40 more than you hold".
  it('reads a sale from holdings as nothing held: a resting BUY limit is not more than is held', () => {
    const sold = row({
      symbol: 'INFY',
      exchange: 'NSE',
      product: 'CNC',
      quantity: -10,
      day_buy_quantity: 0,
      day_sell_quantity: 10,
    })
    const sale = order({
      symbol: 'INFY',
      exchange: 'NSE',
      product: 'CNC',
      action: 'SELL',
      pricetype: 'MARKET',
      quantity: 10,
      orderid: 'X1',
      order_status: 'complete',
    })
    const resting = order({
      symbol: 'INFY',
      exchange: 'NSE',
      product: 'CNC',
      action: 'BUY',
      pricetype: 'LIMIT',
      price: 1500,
      quantity: 50,
      orderid: 'B1',
      order_status: 'open',
    })
    const entry = coverOfBooks([sold], [sale, resting]).get(instrumentKey('NSE', 'INFY'))
    expect(entry?.answer.checked).toBe(true)
    expect(entry?.answer.held).toBe(0)
    expect(entry?.answer.targets).toEqual([])
    expect(entry?.answer.excess_target).toBe(0)
    // The same row as an intraday short is a position, and the BUY limit closes it.
    const short = coverOfBooks(
      [{ ...sold, product: 'MIS' }],
      [
        { ...sale, product: 'MIS' },
        { ...resting, product: 'MIS' },
      ]
    ).get(instrumentKey('NSE', 'INFY'))
    expect(short?.answer.targets).toEqual(['B1'])
    expect(short?.answer.excess_target).toBe(40)
  })

  it('counts a row only against its own product when two products hold the instrument', () => {
    const both = [
      row({ day_buy_quantity: undefined }),
      row({ product: 'NRML', day_buy_quantity: undefined }),
    ]
    const entry = coverOfBooks(both, [STOP]).get(key)
    if (!entry) throw new Error('no entry')
    expect(entry.answer.covered_stop).toBe(65)
    expect(rowCovered(entry, 'MIS', 'stop')).toBe(65)
    expect(rowCovered(entry, 'NRML', 'stop')).toBe(0)
    const one = coverOfBooks([row({ product: 'NRML', day_buy_quantity: undefined })], [STOP]).get(
      key
    )
    if (!one) throw new Error('no entry')
    // Converted: the MIS stop still covers the NRML row.
    expect(rowCovered(one, 'NRML', 'stop')).toBe(65)
  })
})
