import { describe, expect, it } from 'vitest'
import type { LegView } from '@/sudarshan/options/model'
import type { Position } from '@/types/trading'
import { dayTotal, isOpenRow, listOrder, optionOf, optionRows } from './held'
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

  it('are listed with the index on the screen first, and keep their places once closed', () => {
    const rows = [row(BANK), row(CE), row('NIFTY17NOV2626000CE', { quantity: 0 })]
    const first = listOrder([], rows, 'NIFTY')
    expect(first).toEqual([id(CE), id(BANK)])
    const closed = [row(BANK), row(CE, { quantity: 0 }), row('NIFTY17NOV2625950PE')]
    expect(listOrder(first, closed, 'BANKNIFTY')).toEqual([
      id(CE),
      id(BANK),
      id('NIFTY17NOV2625950PE'),
    ])
    expect(listOrder(first, [row(BANK)], 'NIFTY')).toEqual([id(BANK)])
    expect(isOpenRow(closed[1])).toBe(false)
  })

  it('have a day’s P&L once every one of them has a figure', () => {
    expect(dayTotal([{ pnl: 100 }, { pnl: -40 }])).toBe(60)
    expect(dayTotal([{ pnl: 100 }, { pnl: null }])).toBeNull()
    expect(dayTotal([])).toBeNull()
  })
})
