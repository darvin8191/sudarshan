/**
 * SUDARSHAN E61: shares sold out of the holdings are no short. The chart drew "SHORT 40" over them
 * with an x, and one click on it bought them back; beside a real intraday short in the same share
 * it could close the wrong one of the two.
 */
import { beforeEach, expect, it, vi } from 'vitest'

const closed = vi.hoisted(() => vi.fn(async () => ({ status: 'success', message: '' })))
vi.mock('@/api/trading', async (original) => {
  const real = await original<typeof import('@/api/trading')>()
  return { ...real, tradingApi: { ...real.tradingApi, closePosition: closed } }
})

import { TradingTerminal } from './terminal'

const row = (product: string, quantity: number) => ({
  symbol: 'GOLDBEES',
  exchange: 'NSE',
  product,
  quantity,
  average_price: 100,
})

function pane(rows: unknown[]) {
  const drawn: { badge: string; qty: number }[] = []
  const terminal = Object.assign(Object.create(TradingTerminal.prototype), {
    chart: {
      addPriceLine: ({ badge, qty }: { badge: string; qty: number }) => drawn.push({ badge, qty }),
      removePrimitive: () => {},
    },
    posLine: null,
    position: null,
    lastLtp: 101,
    fmt: (n: number) => n.toFixed(2),
    trade: { getOrders: async () => [] },
    sym: { symbol: 'GOLDBEES', exchange: 'NSE' },
    orderLines: new Map(),
    api: async () => ({ data: rows }),
    refuseWhileReplaying: () => false,
    tradeMode: () => 'live',
    product: 'CNC',
  })
  return { terminal, drawn }
}

beforeEach(() => closed.mockClear())

it('draws no position line over them, and its x sends nothing', async () => {
  const { terminal, drawn } = pane([row('CNC', -40)])
  await terminal.pollBook()
  await terminal.exitPosition()
  expect(drawn).toEqual([])
  expect(closed).not.toHaveBeenCalled()
})

it('draws the intraday short beside them, and closes that one', async () => {
  const { terminal, drawn } = pane([row('CNC', -40), row('MIS', -10)])
  await terminal.pollBook()
  expect(drawn).toEqual([{ badge: 'SHORT', qty: 10 }])
  await terminal.exitPosition()
  expect(closed.mock.calls.map((call: unknown[]) => call[2])).toEqual(['MIS'])
})

it('draws shares bought today as the long they are', async () => {
  const { terminal, drawn } = pane([row('CNC', 40)])
  await terminal.pollBook()
  expect(drawn).toEqual([{ badge: 'LONG', qty: 40 }])
})
