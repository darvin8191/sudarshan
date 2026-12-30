/**
 * SUDARSHAN N17.3 (design F15): the family card's cover line, through the owner card's own rule.
 * Synthetic rows only, in the shapes the service sends (the portfolio's Upstox rows, masked).
 */
import { describe, expect, it } from 'vitest'
import { PRICE_SCALE, QTY_SCALE } from '@/sudarshan/portfolio/types'
import type { MaskedPosition } from './books'
import { familyCover } from './cover'
import type { MaskedOrder } from './ordersView'

const KEY = 'NSE_FO|43919'
const u = (units: number) => units * QTY_SCALE
const px = (rupees: number) => Math.round(rupees * PRICE_SCALE)

const long = (units = 65, over: Partial<MaskedPosition> = {}): MaskedPosition => ({
  instrument_key: KEY,
  exchange: 'NFO',
  symbol: 'NIFTY08DEC2625900CE',
  product: 'I',
  side: units > 0 ? 'long' : 'short',
  qty_u: u(units),
  day_buy_qty_u: u(Math.max(units, 0)),
  day_sell_qty_u: u(Math.max(-units, 0)),
  ...over,
})

let next = 0
const order = (over: Partial<MaskedOrder> = {}): MaskedOrder => ({
  order_id: `26120800000${++next}`,
  instrument_key: KEY,
  exchange: 'NFO',
  symbol: 'NIFTY08DEC2625900CE',
  product: 'I',
  order_type: 'SL',
  transaction_type: 'SELL',
  status: 'trigger pending',
  qty_u: u(65),
  filled_qty_u: 0,
  pending_qty_u: u(65),
  trigger_price_u: px(88),
  price_u: px(87),
  placed_at: Date.parse('2026-12-08T10:05:00+05:30'),
  ...over,
})
const entry = (units = 65) =>
  order({
    order_type: 'MARKET',
    transaction_type: units > 0 ? 'BUY' : 'SELL',
    status: 'complete',
    qty_u: u(Math.abs(units)),
    filled_qty_u: u(Math.abs(units)),
    pending_qty_u: 0,
    trigger_price_u: 0,
    placed_at: Date.parse('2026-12-08T10:00:00+05:30'),
  })

const say = (row: MaskedPosition, orders: MaskedOrder[] | null, rows = [row]) =>
  familyCover(row, rows, orders)

describe("the family card's cover line (N17.3)", () => {
  it('names the stop that covers the whole position', () => {
    expect(say(long(), [entry(), order()])).toEqual({ text: 'Stop ₹88.00 for 65', state: 'ok' })
  })

  it('reads a stop that has triggered as a stop still, whatever Upstox lists it as', () => {
    for (const order_type of ['LIMIT', 'MARKET', 'SL', 'SL-M']) {
      const hit = order({ order_type, status: 'open' })
      expect(say(long(), [entry(), hit])).toEqual({ text: 'Stop ₹88.00 for 65', state: 'ok' })
    }
    const target = order({ order_type: 'LIMIT', status: 'open', trigger_price_u: 0 })
    expect(say(long(), [entry(), target])).toEqual({ text: 'No stop', state: 'none' })
  })

  it('says No stop when nothing working protects it', () => {
    expect(say(long(), [entry()])).toEqual({ text: 'No stop', state: 'none' })
    const done = order({ status: 'cancelled', pending_qty_u: 0 })
    expect(say(long(), [entry(), done])).toEqual({ text: 'No stop', state: 'none' })
  })

  it('says how much a stop covers, and when stops come to more than is held, never "you hold"', () => {
    const half = say(long(130), [entry(130), order()])
    expect(half).toEqual({ text: 'Stop ₹88.00 covers 65 of 130', state: 'ok' })
    const two = say(long(), [
      entry(),
      order({ qty_u: u(30), pending_qty_u: u(30) }),
      order({ qty_u: u(35), pending_qty_u: u(35) }),
    ])
    expect(two).toEqual({ text: '2 stops for 65', state: 'ok' })
    const over = say(long(), [entry(), order({ qty_u: u(130), pending_qty_u: u(130) })])
    expect(over).toEqual({ text: 'Stop ₹88.00 for 130, 65 more than is held', state: 'over' })
    for (const line of [half, two, over]) expect(line?.text).not.toMatch(/you/i)
  })

  it("covers a short with a BUY stop, the owner's rule both ways", () => {
    const stop = order({ transaction_type: 'BUY', trigger_price_u: px(132), price_u: px(133) })
    expect(say(long(-65), [entry(-65), stop])).toEqual({ text: 'Stop ₹132.00 for 65', state: 'ok' })
  })

  it('names no trigger the mask removed, and says nothing without quantities or orders', () => {
    const hiddenPrice = order()
    delete hiddenPrice.trigger_price_u
    delete hiddenPrice.price_u
    expect(say(long(), [entry(), hiddenPrice])).toEqual({ text: 'Stop for 65', state: 'ok' })
    const hidden = long()
    delete hidden.qty_u
    expect(say(hidden, [entry(), order()])).toBeNull()
    expect(say(long(), null)).toBeNull()
    const noSizes = order()
    delete noSizes.qty_u
    delete noSizes.pending_qty_u
    delete noSizes.filled_qty_u
    expect(say(long(), [entry(), noSizes])).toBeNull()
  })

  it("counts only the instrument's own orders, and never a sale from holdings as a share's stop", () => {
    const other = order({ instrument_key: 'NSE_FO|43920', symbol: 'NIFTY08DEC2626000CE' })
    expect(say(long(), [entry(), other])).toEqual({ text: 'No stop', state: 'none' })
    const share = {
      instrument_key: 'NSE_EQ|INE002A01018',
      exchange: 'NSE',
      symbol: 'RELIANCE',
    }
    const intraday = long(20, share)
    const bought = { ...entry(20), ...share }
    const fromHoldings = {
      ...order({ qty_u: u(20), pending_qty_u: u(20) }),
      ...share,
      product: 'D',
    }
    expect(say(intraday, [bought, fromHoldings])).toEqual({ text: 'No stop', state: 'none' })
    const itsOwn = { ...fromHoldings, product: 'I' }
    expect(say(intraday, [bought, itsOwn])).toEqual({ text: 'Stop ₹88.00 for 20', state: 'ok' })
  })
})
