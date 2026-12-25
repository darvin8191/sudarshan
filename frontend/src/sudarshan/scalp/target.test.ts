import { describe, expect, it } from 'vitest'
import type { LegView } from '@/sudarshan/options/model'
import type { Order, Position } from '@/types/trading'
import { dayTotal, LINGER_MS, listRows, optionOf, optionRows, waitingBuys } from './held'
import { costOf, orderOf, targetOf } from './target'

const leg = (over: Partial<LegView> = {}): LegView =>
  ({
    key: 'NFO:NIFTY17NOV2625900CE',
    symbol: 'NIFTY17NOV2625900CE',
    exchange: 'NFO',
    lot: 65,
    tick: 0.05,
    ltp: 102,
    bid: 101.95,
    ask: 102.05,
    ...over,
  }) as LegView
const target = (over: Partial<Parameters<typeof targetOf>[0]> = {}) =>
  targetOf({
    side: 'ce',
    strike: 25_900,
    leg: leg(),
    lots: 2,
    kind: 'LIMIT',
    step: 0.5,
    product: 'MIS',
    price: { kind: 'ok' },
    ...over,
  })

describe('what a Buy button stands for', () => {
  it('names a limit above the ask, what that can cost, and the order it sends', () => {
    const each = target()
    expect(each).toMatchObject({ ask: 102.05, limit: 102.55, slippage: 65, quantity: 130 })
    expect(costOf(each)).toBeCloseTo(13_331.5)
    expect(orderOf(each)).toEqual({
      symbol: 'NIFTY17NOV2625900CE',
      exchange: 'NFO',
      quantity: 130,
      lots: 2,
      product: 'MIS',
      kind: 'LIMIT',
      price: 102.55,
    })
  })

  it('at market has no limit and no price', () => {
    const each = target({ kind: 'MARKET' })
    expect(each).toMatchObject({ limit: null, slippage: null })
    expect(orderOf(each)).toMatchObject({ kind: 'MARKET', price: null })
  })

  it('sends nothing without an ask, without a lot size, or for no lots', () => {
    expect(orderOf(target({ leg: leg({ ask: null }) }))).toBeNull()
    expect(orderOf(target({ leg: leg({ ask: 0 }) }))).toBeNull()
    expect(orderOf(target({ leg: leg({ lot: null }) }))).toBeNull()
    expect(orderOf(target({ lots: 0 }))).toBeNull()
    expect(orderOf(target({ kind: 'MARKET', leg: leg({ ask: null }) }))).toBeNull()
  })
})

describe('the options held', () => {
  const row = (symbol: string, over: Partial<Position> = {}): Position => ({
    symbol,
    exchange: 'NFO',
    product: 'MIS',
    quantity: 65,
    average_price: 100,
    ltp: 101,
    pnl: 65,
    pnlpercent: 1,
    ...over,
  })
  const CE = 'NIFTY17NOV2625900CE'
  const BANK = 'BANKNIFTY24NOV2658900PE'
  const id = (symbol: string) => `NFO:${symbol}:MIS`

  it('are options of the two option exchanges, by their underlying; a future or a share is not', () => {
    expect(optionOf(row(CE))).toBe('NIFTY')
    expect(optionOf(row(BANK))).toBe('BANKNIFTY')
    expect(optionOf(row('SENSEX19NOV2684500CE', { exchange: 'BFO' }))).toBe('SENSEX')
    expect(optionOf(row('VEDL25NOV26292.5CE'))).toBe('VEDL')
    expect(optionOf(row('NIFTY24NOV26FUT'))).toBeNull()
    expect(optionOf(row('INFY', { exchange: 'NSE' }))).toBeNull()
    expect(optionRows([row(CE), row('NIFTY24NOV26FUT')])).toHaveLength(1)
  })

  it('are listed with the index on the screen first, each in its place', () => {
    const rows = [row(BANK), row(CE), row('NIFTY17NOV2626000CE', { quantity: 0 })]
    const first = listRows([], rows, 'NIFTY', 0)
    expect(first.map((each) => each.id)).toEqual([id(CE), id(BANK)])
    const more = [row('NIFTY17NOV2625950PE'), ...rows]
    expect(listRows(first, more, 'BANKNIFTY', 0).map((each) => each.id)).toEqual([
      id(CE),
      id(BANK),
      id('NIFTY17NOV2625950PE'),
    ])
    expect(listRows(first, [row(BANK)], 'NIFTY', 0).map((each) => each.id)).toEqual([id(BANK)])
  })

  it('keep a closed one in its place for a few seconds, then let it go', () => {
    const first = listRows([], [row(CE), row(BANK)], 'NIFTY', 1_000)
    const closed = [row(CE, { quantity: 0 }), row(BANK)]
    const then = listRows(first, closed, 'NIFTY', 2_000)
    expect(then).toEqual([
      { id: id(CE), closedAt: 2_000 },
      { id: id(BANK), closedAt: null },
    ])
    const kept = listRows(then, closed, 'NIFTY', 2_000 + LINGER_MS - 1)
    expect(kept[0]).toEqual({ id: id(CE), closedAt: 2_000 })
    expect(listRows(kept, closed, 'NIFTY', 2_000 + LINGER_MS)).toHaveLength(1)
    // Bought again meanwhile: it is open, in the same place.
    expect(listRows(kept, [row(CE), row(BANK)], 'NIFTY', 60_000)[0]).toEqual({
      id: id(CE),
      closedAt: null,
    })
  })

  it('come with the option buys that still wait, and with no other order', () => {
    const order = (over: Partial<Order>): Order =>
      ({ ...row(CE), action: 'BUY', order_status: 'open', orderid: 'A1', ...over }) as Order
    const orders = [
      order({}),
      order({ orderid: 'A2', order_status: 'complete' }),
      order({ orderid: 'A3', order_status: 'rejected' }),
      order({ orderid: 'A4', action: 'SELL' }),
      order({ orderid: 'A5', symbol: 'INFY', exchange: 'NSE' }),
      order({ orderid: 'A6', order_status: 'pending' }),
    ]
    expect(waitingBuys(orders).map((each) => each.orderid)).toEqual(['A1', 'A6'])
  })

  it('have a day’s P&L once every one of them has a figure', () => {
    expect(dayTotal([{ pnl: 100 }, { pnl: -40 }])).toBe(60)
    expect(dayTotal([{ pnl: 100 }, { pnl: null }])).toBeNull()
    expect(dayTotal([])).toBeNull()
  })
})
