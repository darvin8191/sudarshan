/**
 * SUDARSHAN M8.2 (v0.25.0): the wide option chain's B and S open the ticket with the one ticket
 * rule of every screen (`ticket/held.ts`), not upstream's NRML: a contract held in one product in
 * that product, saying so; any other with the product last picked for its segment on this device,
 * else MIS. The positions are read when the page opens; a Place is read back a moment later.
 */
import { act, fireEvent } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
const ticket = vi.hoisted(() => ({ props: [] as Array<Record<string, unknown>> }))
vi.mock('@/components/trading', () => ({
  PlaceOrderDialog: (props: Record<string, unknown> & { open: boolean }) => {
    if (!props.open) return null
    ticket.props.push(props)
    return <div role="dialog" aria-label="Order ticket" />
  },
}))
const book = vi.hoisted(() => ({ getPositions: vi.fn() }))
vi.mock('@/api/trading', () => ({ tradingApi: { getPositions: book.getPositions } }))
vi.mock('@/api/oi-profile', () => ({
  oiProfileApi: {
    getUnderlyings: vi.fn().mockResolvedValue({ status: 'success', underlyings: ['NIFTY'] }),
    getExpiries: vi.fn().mockResolvedValue({ status: 'success', expiries: ['22-DEC-2026'] }),
  },
}))
const exchanges = vi.hoisted(() => ({
  toolsFnoExchanges: [{ value: 'NFO', label: 'NFO' }],
  defaultToolsFnoExchange: 'NFO',
  defaultUnderlyings: { NFO: ['NIFTY'] },
}))
vi.mock('@/hooks/useSupportedExchanges', () => ({ useSupportedExchanges: () => exchanges }))
vi.mock('@/stores/authStore', () => ({
  useAuthStore: () => ({ apiKey: 'test-api-key', user: { broker: 'upstox' } }),
}))
vi.mock('@/hooks/useMarketStatus', () => ({
  useMarketStatus: () => ({
    isMarketOpen: () => true,
    isAnyMarketOpen: () => true,
    isLoading: false,
    error: null,
  }),
}))

import { HELD_REREAD_MS } from '@/sudarshan/ticket/held'
import { rememberProduct } from '@/sudarshan/ticket/productPref'
import { feed } from '@/test/marketDataHarness'
import { render, screen } from '@/test/test-utils'
import OptionChain from './OptionChain'

const CE = 'NIFTY22DEC2625900CE'
const PE = 'NIFTY22DEC2625900PE'

function leg(symbol: string, ltp: number) {
  return {
    symbol,
    label: 'ATM',
    ltp,
    bid: ltp - 0.5,
    ask: ltp + 0.5,
    bid_qty: 75,
    ask_qty: 75,
    open: ltp,
    high: ltp,
    low: ltp,
    prev_close: ltp,
    volume: 1000,
    oi: 5000,
    lotsize: 65,
    tick_size: 0.05,
  }
}

const CHAIN = {
  status: 'success',
  underlying: 'NIFTY',
  underlying_symbol: 'NIFTY',
  underlying_exchange: 'NSE_INDEX',
  underlying_ltp: 25900,
  underlying_prev_close: 25850,
  expiry_date: '22DEC26',
  atm_strike: 25900,
  chain: [{ strike: 25900, ce: leg(CE, 120), pe: leg(PE, 110) }],
}

async function pass(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

async function opened() {
  render(<OptionChain />)
  for (let turn = 0; turn < 4; turn += 1) await pass(0)
}

const last = () => ticket.props.at(-1)

beforeEach(() => {
  vi.useFakeTimers()
  feed.reset()
  localStorage.clear()
  ticket.props = []
  book.getPositions.mockReset().mockResolvedValue({ status: 'success', data: [] })
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(JSON.stringify(CHAIN)))
  )
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('the wide option chain’s ticket (v0.25.0)', () => {
  it('opens a fresh order in MIS, not upstream’s NRML, and says nothing of holdings', async () => {
    await opened()
    expect(book.getPositions).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByRole('button', { name: `Buy ${CE}` }))
    expect(last()).toMatchObject({ symbol: CE, exchange: 'NFO', action: 'BUY', product: 'MIS' })
    expect(last()?.heldNote).toBeUndefined()
  })

  it('opens with the product last picked for the segment on this device', async () => {
    rememberProduct('NFO', 'NRML')
    await opened()
    fireEvent.click(screen.getByRole('button', { name: `Sell ${PE}` }))
    expect(last()).toMatchObject({ symbol: PE, action: 'SELL', product: 'NRML' })
  })

  it('opens a contract held in one product in it, saying so', async () => {
    book.getPositions.mockResolvedValue({
      status: 'success',
      data: [{ symbol: CE, exchange: 'NFO', product: 'NRML', quantity: 65 }],
    })
    await opened()
    fireEvent.click(screen.getByRole('button', { name: `Sell ${CE}` }))
    expect(last()).toMatchObject({
      symbol: CE,
      action: 'SELL',
      product: 'NRML',
      heldNote: 'You hold +65 (NRML): its ticket opens in NRML.',
    })
  })

  it('reads the positions again a moment after a Place that went, never after a refusal', async () => {
    await opened()
    fireEvent.click(screen.getByRole('button', { name: `Buy ${CE}` }))
    const props = last() as { onSuccess(id: string): void; onError(m: string, o: string): void }
    act(() => props.onError('Refused', 'refused'))
    await pass(HELD_REREAD_MS + 100)
    expect(book.getPositions).toHaveBeenCalledTimes(1)
    act(() => props.onSuccess('A1'))
    await pass(HELD_REREAD_MS + 100)
    expect(book.getPositions).toHaveBeenCalledTimes(2)
  })
})
