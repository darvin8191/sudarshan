/** M11.1, v0.26.0: a strike whose figures have not changed keeps its row, so it is not drawn again. */
import { describe, expect, it } from 'vitest'
import type { OptionChainResponse } from '@/types/option-chain'
import { steadyChain } from './steadyChain'

const leg = (symbol: string, more: Record<string, unknown> = {}) => ({
  symbol,
  label: 'OTM1',
  ltp: 100,
  bid: 99.5,
  ask: 100.5,
  bid_qty: 65,
  ask_qty: 130,
  volume: 5000,
  oi: 12_000,
  implied_volatility: 13.421,
  delta: 0.51234,
  gamma: 0.00121,
  theta: -8.114,
  vega: 11.902,
  ...more,
})
const chain = (rows: Array<[number, object | null, object | null]>) =>
  ({
    status: 'success',
    underlying: 'NIFTY',
    underlying_ltp: 25_900,
    chain: rows.map(([strike, ce, pe]) => ({ strike, ce, pe })),
  }) as unknown as OptionChainResponse

describe('steadyChain', () => {
  const before = chain([
    [25_900, leg('C1'), leg('P1')],
    [25_950, leg('C2'), leg('P2')],
  ])

  it('keeps the rows that stand and takes the one that moved', () => {
    const next = chain([
      [25_900, leg('C1'), leg('P1')],
      [25_950, leg('C2', { ltp: 100.05 }), leg('P2')],
    ])
    const got = steadyChain(before, next)
    expect(got.chain[0]).toBe(before.chain[0])
    expect(got.chain[1]).toBe(next.chain[1])
    expect(got).not.toBe(before) // the page's own figures (the spot, the forward) are the new ones
  })

  it.each([
    ['open interest', { oi: 12_065 }],
    ['volume', { volume: 5065 }],
    ['the best bid', { bid: 99.55 }],
    ['a bid quantity', { bid_qty: 130 }],
    ['the label', { label: 'ATM' }],
    ['the contract', { symbol: 'C9' }],
    ['an IV drawn differently', { implied_volatility: 13.426 }],
    ['a delta drawn differently', { delta: 0.51236 }],
    ['a greek that went', { gamma: null }],
  ])('a change of %s draws the row again', (_name, change) => {
    const next = chain([[25_900, leg('C1', change), leg('P1')]])
    expect(steadyChain(before, next).chain[0]).toBe(next.chain[0])
  })

  it('a greek that moved in a digit not drawn does not, until the drift reaches one', () => {
    const step = (iv: number) => chain([[25_900, leg('C1', { implied_volatility: iv }), leg('P1')]])
    let held = steadyChain(before, step(13.422))
    expect(held.chain[0]).toBe(before.chain[0])
    held = steadyChain(held, step(13.424))
    expect(held.chain[0]).toBe(before.chain[0])
    const drifted = step(13.426)
    expect(steadyChain(held, drifted).chain[0]).toBe(drifted.chain[0])
  })

  it('a leg that is not there, a new strike and a first chain are taken as they come', () => {
    const next = chain([
      [25_900, null, leg('P1')],
      [26_000, leg('C3'), leg('P3')],
    ])
    expect(steadyChain(before, next).chain).toEqual(next.chain)
    expect(steadyChain(before, next).chain[0]).toBe(next.chain[0])
    expect(steadyChain(null, next)).toBe(next)
    const none = chain([[25_900, null, leg('P1')]])
    expect(steadyChain(none, chain([[25_900, null, leg('P1')]])).chain[0]).toBe(none.chain[0])
  })
})
