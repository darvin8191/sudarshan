/**
 * N14.4 (design F4): what the exit, cancel and Exit all questions say stays behind, worked out
 * from the books the page has read. Nothing is said when they were not read.
 */
import { expect, describe as group, it } from 'vitest'
import { coverOfBooks } from '@/sudarshan/books/coverBooks'
import type { Order, Position } from '@/types/trading'
import { cancelLeaves, exitAllWords, exitStays } from './stays'

const CALL = 'NIFTY08DEC2625900CE'
const SOLD = 'NIFTY08DEC2626000CE'
const LONG = {
  symbol: CALL,
  exchange: 'NFO',
  product: 'MIS',
  quantity: 65,
  average_price: 110,
} as Position
const SHORT = {
  symbol: SOLD,
  exchange: 'NFO',
  product: 'NRML',
  quantity: -65,
  average_price: 90,
} as Position
const SHARES = {
  symbol: 'RELIANCE',
  exchange: 'NSE',
  product: 'MIS',
  quantity: 20,
  average_price: 1400,
} as Position

const order = (over: Partial<Order>): Order => ({
  symbol: CALL,
  exchange: 'NFO',
  action: 'SELL',
  quantity: 65,
  price: 87.1,
  trigger_price: 88,
  pricetype: 'SL',
  product: 'MIS',
  orderid: 'S1',
  order_status: 'trigger pending',
  timestamp: '2026-12-08 09:21:00',
  ...over,
})
const STOP = order({})
const TARGET = order({
  orderid: 'T1',
  pricetype: 'LIMIT',
  price: 132,
  trigger_price: 0,
  order_status: 'open',
})
const ENTRY = order({
  symbol: 'RELIANCE',
  exchange: 'NSE',
  action: 'BUY',
  quantity: 10,
  pricetype: 'LIMIT',
  price: 1380,
  trigger_price: 0,
  orderid: 'E1',
  order_status: 'open',
})

const coverOf = (positions: Position[], orders: Order[]) => coverOfBooks(positions, orders)
const entryOf = (positions: Position[], orders: Order[], symbol = CALL, exchange = 'NFO') =>
  coverOf(positions, orders).get(`${exchange}:${symbol}`)

group('Exit says which of its orders stay working', () => {
  it('names the one stop, or the stop and the target, with where to cancel them', () => {
    expect(exitStays(entryOf([LONG], [STOP]), LONG)).toBe(
      'Your stop for 65 (trigger ₹88.00) stays working. Cancel it in Orders after.'
    )
    expect(exitStays(entryOf([LONG], [STOP, TARGET]), LONG)).toBe(
      'Your stop for 65 (trigger ₹88.00) and your target for 65 (at ₹132.00) stay working. Cancel them in Orders after.'
    )
    const three = [STOP, TARGET, order({ orderid: 'S2', trigger_price: 80, price: 79 })]
    expect(exitStays(entryOf([{ ...LONG, quantity: 130 }], three), LONG)).toBe(
      'Your 3 stops and targets on it stay working. Cancel them in Orders after.'
    )
  })

  it('says nothing with no stop or target working, or with the books unread', () => {
    expect(exitStays(entryOf([LONG], []), LONG)).toBeNull()
    expect(exitStays(entryOf([LONG], [order({ order_status: 'cancelled' })]), LONG)).toBeNull()
    expect(exitStays(undefined, LONG)).toBeNull()
    // Orders read, positions not: the rule could not check, so nothing is guessed.
    expect(exitStays(coverOfBooks(null, [STOP]).get(`NFO:${CALL}`), LONG)).toBeNull()
  })

  it('held in two products, names only the orders of the row it closes', () => {
    const nrml = { ...LONG, product: 'NRML' } as Position
    const entry = entryOf([LONG, nrml], [order({ product: 'NRML' })])
    expect(exitStays(entry, LONG)).toBeNull()
    expect(exitStays(entry, nrml)).toBe(
      'Your stop for 65 (trigger ₹88.00) stays working. Cancel it in Orders after.'
    )
  })
})

group('Cancel says when it takes a position’s only stop', () => {
  it('says the position is left with no stop, with its side and size', () => {
    expect(cancelLeaves(STOP, coverOf([LONG], [STOP, TARGET]))).toBe(
      'This is the only stop on your +65 NIFTY 25,900 CE: once it is cancelled, the position has no stop.'
    )
    const cover = order({
      symbol: SOLD,
      action: 'BUY',
      product: 'NRML',
      orderid: 'S9',
      price: 121,
      trigger_price: 120,
    })
    expect(cancelLeaves(cover, coverOf([SHORT], [cover]))).toBe(
      'This is the only stop on your −65 NIFTY 26,000 CE: once it is cancelled, the position has no stop.'
    )
  })

  it('says nothing for a target, one of two stops, a stop with nothing held, or unread books', () => {
    expect(cancelLeaves(TARGET, coverOf([LONG], [STOP, TARGET]))).toBeNull()
    const two = [STOP, order({ orderid: 'S2', trigger_price: 80, price: 79 })]
    expect(cancelLeaves(STOP, coverOf([{ ...LONG, quantity: 130 }], two))).toBeNull()
    expect(cancelLeaves(STOP, coverOf([{ ...LONG, quantity: 0 }], [STOP]))).toBeNull()
    expect(cancelLeaves(STOP, null)).toBeNull()
    expect(cancelLeaves(STOP, coverOfBooks(null, [STOP]))).toBeNull()
  })
})

group('Exit all names what it closes and what stays', () => {
  const words = (held: Position[], orders: Order[] | null, sandbox = false) =>
    exitAllWords({
      held,
      orders,
      byInstrument: orders === null ? null : coverOf(held, orders),
      sandbox,
    })

  it('lists each position it closes, side and size, and says no order is cancelled', () => {
    expect(words([LONG, SHORT, SHARES], [ENTRY])).toEqual({
      sends:
        'This closes all 3 open positions at market price: sell 65 NIFTY 25,900 CE, buy 65 NIFTY 26,000 CE and sell 20 RELIANCE.',
      leftOpen: null,
      stays: 'Your working order is not cancelled.',
      closesNothing: false,
    })
    expect(words([LONG], []).stays).toBeNull()
  })

  it('in Live, leaves out a position an order is working to close, and says so', () => {
    expect(words([LONG, SHORT, SHARES], [STOP, ENTRY])).toEqual({
      sends:
        'This closes 2 of your 3 open positions at market price: buy 65 NIFTY 26,000 CE and sell 20 RELIANCE.',
      leftOpen:
        'NIFTY 25,900 CE stays open: an order is working to close it. Cancel that order in Orders first to close it here.',
      stays: 'Your 2 working orders are not cancelled.',
      closesNothing: false,
    })
    const cover = order({
      symbol: SOLD,
      action: 'BUY',
      product: 'NRML',
      orderid: 'S9',
      price: 121,
      trigger_price: 120,
    })
    expect(words([LONG, SHORT], [STOP, cover])).toEqual({
      sends:
        'This closes none of your 2 open positions: each has an order working to close it. Cancel those orders in Orders first.',
      leftOpen: null,
      stays: 'Your 2 working orders are not cancelled.',
      closesNothing: true,
    })
    // An order in another product does not stop the exit (the server keys it by product too).
    expect(words([LONG], [order({ product: 'NRML' })]).leftOpen).toBeNull()
  })

  // v0.24.0 phone review L3: Exit all that would close nothing says so, and only then. Fails on
  // the old words, which had no such answer.
  it('says when Exit all would close nothing: in Live, every position kept open by its order', () => {
    expect(words([LONG], [STOP])).toMatchObject({
      sends:
        'This closes nothing: an order is working to close your open position. Cancel it in Orders first.',
      closesNothing: true,
    })
    // One closes: something is sent. The sandbox closes whatever works on it. Unread: not known.
    expect(words([LONG, SHARES], [STOP]).closesNothing).toBe(false)
    expect(words([LONG], [STOP], true).closesNothing).toBe(false)
    expect(words([LONG], null).closesNothing).toBe(false)
  })

  // v0.26.0: the positions are read again as the question opens, so the last one can close under it.
  it('says that nothing is open any more, never "all 0 open positions", and offers no exit', () => {
    for (const sandbox of [false, true])
      expect(words([], [STOP], sandbox)).toEqual({
        sends: 'Nothing is open any more, so there is nothing to exit.',
        leftOpen: null,
        stays: null,
        closesNothing: true,
      })
  })

  it('in Analyze closes every position, and says which stop is left working', () => {
    expect(words([LONG, SHARES], [STOP, ENTRY], true)).toEqual({
      sends:
        'This closes all 2 open positions at market price in the sandbox: sell 65 NIFTY 25,900 CE and sell 20 RELIANCE.',
      leftOpen: null,
      stays:
        'Your 2 working orders are not cancelled. Your stop for 65 (trigger ₹88.00) on NIFTY 25,900 CE stays working after the exit: cancel it in Orders after.',
      closesNothing: false,
    })
  })

  it('names five and counts the rest; with the order book unread it says nothing of orders', () => {
    const many = ['A', 'B', 'C', 'D', 'E', 'F', 'G'].map(
      (name) => ({ ...SHARES, symbol: name }) as Position
    )
    expect(words(many, null)).toEqual({
      sends:
        'This closes all 7 open positions at market price: sell 20 A, sell 20 B, sell 20 C, sell 20 D, sell 20 E and 2 more.',
      leftOpen: null,
      stays: null,
      closesNothing: false,
    })
    expect(words([LONG], null).sends).toBe(
      'This closes your open position at market price: sell 65 NIFTY 25,900 CE.'
    )
  })
})
