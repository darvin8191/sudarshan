/**
 * What the Arbitrage page says of its spread order (SUDARSHAN v0.28.0, M6.9): kept for approval in
 * Semi-Auto it read "Spread order placed: 0/2 legs", in green.
 */
import { act, fireEvent } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
vi.mock('@/stores/authStore', () => ({
  useAuthStore: (select?: (state: unknown) => unknown) => {
    const state = { apiKey: 'test-api-key', user: { broker: 'upstox' } }
    return select ? select(state) : state
  },
}))
const { NEAR, FAR, place } = vi.hoisted(() => ({
  NEAR: 'NIFTY29DEC26FUT',
  FAR: 'NIFTY28JAN27FUT',
  place: vi.fn(),
}))
vi.mock('@/api/trading', () => ({ tradingApi: { placeBasketOrder: place } }))
vi.mock('@/api/arbitrage', () => {
  const contract = (symbol: string, expiry: string) => ({
    symbol,
    exchange: 'NFO',
    expiry,
    lotsize: 65,
    tick_size: 0.1,
  })
  const near = contract(NEAR, '29-DEC-26')
  const far = contract(FAR, '28-JAN-27')
  const pair = { id: 'NIFTY', underlying: 'NIFTY', exchange: 'NFO', type: 'near-next', near, far }
  const data = {
    pairs: [pair],
    symbols: [near, far].map(({ symbol, exchange }) => ({ symbol, exchange })),
    counts: { underlyings: 1, pairs: 1, symbols: 2 },
    generated_at: '2026-12-26T04:30:00Z',
  }
  return { arbitrageApi: { getUniverse: async () => ({ status: 'success', data }) } }
})
const toasts = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('@/utils/toast', () => ({ showToast: toasts }))

import { useThemeStore } from '@/stores/themeStore'
import { partlyWent, WAITS } from '@/sudarshan/books/approvalWords'
import { forgetTurnForTests } from '@/sudarshan/books/namedMode'
import { asThrown } from '@/sudarshan/books/sendOutcome'
import { feed } from '@/test/marketDataHarness'
import { render, screen } from '@/test/test-utils'
import Arbitrage from './Arbitrage'

async function pass(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

beforeEach(() => {
  vi.useFakeTimers()
  feed.reset()
  place.mockReset()
  for (const each of Object.values(toasts)) each.mockReset()
})
afterEach(() => vi.useRealTimers())

async function placeSpread(meanwhile = () => {}) {
  render(<Arbitrage />)
  await pass()
  await pass()
  act(() => {
    feed.push(NEAR, 'NFO', { ltp: 25900, bid_price: 25899, ask_price: 25901 })
    feed.push(FAR, 'NFO', { ltp: 26050, bid_price: 26049, ask_price: 26051 })
  })
  await pass(1_000)
  fireEvent.click(screen.getAllByRole('button', { name: /trade|sell|buy|short|long/i })[0])
  await pass()
  act(meanwhile)
  fireEvent.click(screen.getByRole('button', { name: 'Place spread order' }))
  await pass()
}

describe('a spread order', () => {
  it('sends nothing once the screen has turned under its form, says so and closes', async () => {
    useThemeStore.getState().setAppMode('analyzer')
    await placeSpread(() => useThemeStore.getState().setAppMode('live'))
    expect(place).not.toHaveBeenCalled()
    expect(toasts.error.mock.calls.map(([text]) => text)).toEqual([
      'The app was switched to Live meanwhile. Nothing was sent.',
    ])
    expect(screen.queryByRole('button', { name: 'Place spread order' })).toBeNull()
    forgetTurnForTests()
  })

  it('of which one leg went is never green: it says which way it stands and why', async () => {
    const why = 'Upstox did not answer in time, so this order may have been placed. Check Orders.'
    place.mockResolvedValue({
      status: 'success',
      results: [
        { symbol: NEAR, status: 'success', orderid: '1' },
        { symbol: FAR, status: 'error', message: why },
      ],
    })
    await placeSpread()
    expect(toasts.success).not.toHaveBeenCalled()
    expect(toasts.warning.mock.calls.map(([text]) => text)).toEqual([partlyWent(1, 2, why)])
    expect(partlyWent(1, 2, why)).toBe(
      `Only 1 of the 2 orders went out. ${why} Look at Orders before you place any of them again.`
    )
    expect(screen.queryByRole('button', { name: 'Place spread order' })).toBeNull()
  })

  it('kept for approval says that it waits, never "placed", and its form closes', async () => {
    place.mockResolvedValue({ status: 'success', mode: 'semi_auto', pending_order_id: 7 })
    await placeSpread()
    expect(place).toHaveBeenCalledTimes(1)
    expect(toasts.warning.mock.calls.map(([text]) => text)).toEqual([WAITS.orders])
    expect(toasts.success).not.toHaveBeenCalled()
    expect(screen.queryByRole('button', { name: 'Place spread order' })).toBeNull()
  })

  it('refused because the app was switched meanwhile, its form closes', async () => {
    const message = 'The app was switched to Live meanwhile. Nothing was sent.'
    const data = { status: 'error', message, mode_changed: true, platform_mode: 'live' }
    place.mockRejectedValue(asThrown(message, { status: 412, data }))
    await placeSpread()
    expect(toasts.error.mock.calls.map(([text]) => text)).toEqual([message])
    expect(screen.queryByRole('button', { name: 'Place spread order' })).toBeNull()
  })
})
