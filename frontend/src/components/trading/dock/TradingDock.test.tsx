/**
 * The dock's SUDARSHAN parts (v0.25.0): what its positions say is held, handed to the terminal's
 * tickets through the bridge (`sudarshan/ticket/held.ts`), with no read of its own.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({
  getOrders: vi.fn(),
  getPositions: vi.fn(),
  getTrades: vi.fn(),
  modifyOrder: vi.fn(),
}))
vi.mock('@/api/trading', () => ({ tradingApi: api }))
vi.mock('@/hooks/useLivePrice', () => ({
  useLivePrice: (items: unknown[]) => ({ data: items, isLive: false }),
}))

import { useThemeStore } from '@/stores/themeStore'
import { act, cleanup, render, waitFor } from '@/test/test-utils'
import type { ChartOrderBridge } from './chartOrderBridge'
import { TradingDock } from './TradingDock'

const CE = 'NIFTY22DEC2625900CE'

function mount() {
  const bridge: { current: ChartOrderBridge | null } = { current: null }
  const view = render(
    <TradingDock
      tab="orders"
      onTabChange={vi.fn()}
      apiKey="test-key"
      onPick={vi.fn()}
      activeSymbol={null}
      tradingLocked={() => false}
      bridge={bridge}
    />
  )
  return { view, bridge }
}

beforeEach(() => {
  useThemeStore.setState({ appMode: 'live' })
  api.getOrders.mockReset().mockResolvedValue({ status: 'success', data: { orders: [] } })
  api.getTrades.mockReset().mockResolvedValue({ status: 'success', data: [] })
  api.getPositions.mockReset().mockResolvedValue({
    status: 'success',
    data: [{ symbol: CE, exchange: 'NFO', product: 'NRML', quantity: 65, average_price: 100 }],
  })
  api.modifyOrder.mockReset()
})
afterEach(cleanup)

describe('the dock’s positions, for the terminal’s tickets (v0.25.0)', () => {
  it('says the positions are being read until they answer, then what is held', async () => {
    let answer: (value: unknown) => void = () => {}
    api.getPositions.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    const { bridge } = mount()
    await waitFor(() => expect(bridge.current).not.toBeNull())
    expect(bridge.current?.held?.().unread).toBe('reading')
    await act(async () =>
      answer({
        status: 'success',
        data: [{ symbol: CE, exchange: 'NFO', product: 'NRML', quantity: 65 }],
      })
    )
    await waitFor(() => expect(bridge.current?.held?.().unread).toBe(false))
    expect(bridge.current?.held?.().marks.get(`NFO:${CE}`)).toEqual([
      { quantity: 65, product: 'NRML' },
    ])
    // The dock's own book: nothing was read for the tickets.
    expect(api.getPositions).toHaveBeenCalledTimes(1)
  })

  it('says the positions could not be read when the dock’s read failed', async () => {
    api.getPositions.mockResolvedValue({ status: 'error', message: 'down' })
    const { bridge } = mount()
    // The app's query client asks once more a second later before it calls the read failed.
    await waitFor(() => expect(bridge.current?.held?.().unread).toBe(true), { timeout: 4000 })
    expect(api.getPositions).toHaveBeenCalledTimes(2)
  })
})
