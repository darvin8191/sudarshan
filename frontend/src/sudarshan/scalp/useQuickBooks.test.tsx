/** Which book a read is told to, when Live and the sandbox switch under it. */
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
vi.mock('@/api/trading', () => ({
  SEND_TIMEOUT_MS: 45_000,
  tradingApi: { getPositions: vi.fn(), getOrders: vi.fn() },
}))

import { tradingApi } from '@/api/trading'
import { useThemeStore } from '@/stores/themeStore'
import {
  beginSends,
  exitMark,
  resetSentForTests,
  sentMarksNow,
  settleSends,
} from '@/sudarshan/books/sent'
import { manualClock } from '@/test/frames'
import { buysNow, claimBuy, resetBuysForTests, settleBuy } from './buys'
import { useQuickBooks } from './useQuickBooks'

const NOW = Date.UTC(2026, 10, 16, 5, 12, 6)
const SYMBOL = 'NIFTY17NOV2625900CE'
const ID = `NFO:${SYMBOL}:MIS`
const getPositions = vi.mocked(tradingApi.getPositions)
const getOrders = vi.mocked(tradingApi.getOrders)
const tick = (ms = 0) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })

beforeEach(() => {
  manualClock()
  vi.setSystemTime(NOW)
  resetBuysForTests()
  resetSentForTests()
  useThemeStore.getState().setAppMode('live')
  getPositions.mockReset().mockResolvedValue({ status: 'success', data: [] } as never)
  getOrders.mockReset().mockResolvedValue({ status: 'success', data: { orders: [] } } as never)
})
afterEach(() => vi.useRealTimers())

const open = () => renderHook(() => useQuickBooks({ apiKey: 'k', marketOpen: () => true }))

it('a switch alone tells the other mode’s holds nothing: its own book does, once it is read', async () => {
  open()
  await tick()
  // An exit sent in the sandbox a moment ago, and the Live book, which has no such position.
  act(() => {
    settleSends(
      beginSends('exit', true, [
        { id: ID, was: 65, exchange: 'NFO', symbol: SYMBOL, product: 'MIS' },
      ]),
      'sent'
    )
  })
  getPositions.mockReturnValue(new Promise(() => {}) as never)
  await tick(10)
  act(() => useThemeStore.getState().setAppMode('analyzer'))
  await tick(10)
  expect(exitMark(sentMarksNow(), true, ID)).toBeDefined()
})

it('a Live order is never taken for the sandbox’s buy in question', async () => {
  const order = {
    symbol: SYMBOL,
    exchange: 'NFO',
    quantity: 65,
    lots: 1,
    product: 'MIS',
    kind: 'LIMIT',
    price: 102.9,
  } as const
  const buy = claimBuy(order, { sandbox: true, known: [] })
  settleBuy(buy?.id ?? '', { phase: 'unsure', noAnswer: true, said: null })
  await tick(100)
  const row = {
    symbol: SYMBOL,
    exchange: 'NFO',
    action: 'BUY',
    quantity: 65,
    product: 'MIS',
    orderid: 'L1',
    order_status: 'complete',
    timestamp: '2026-11-16 10:42:07',
  }
  getOrders.mockResolvedValue({ status: 'success', data: { orders: [row] } } as never)
  open()
  await tick()
  getOrders.mockReturnValue(new Promise(() => {}) as never)
  act(() => useThemeStore.getState().setAppMode('analyzer'))
  await tick(10)
  expect(buysNow().sandbox?.phase).toBe('unsure')
})

it('the positions are read again every 45 s while a market is open', async () => {
  open()
  await tick()
  const before = getPositions.mock.calls.length
  await tick(45_000)
  expect(getPositions.mock.calls.length).toBe(before + 1)
})
