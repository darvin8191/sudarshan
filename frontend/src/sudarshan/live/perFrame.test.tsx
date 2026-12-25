/**
 * M11.1, v0.26.0: `useMarketData`'s `perFrame`, which the wide option chain asks for: however many
 * of its legs tick in one frame, the screen is drawn once, with the newest line of each. Every
 * other screen keeps upstream's way, a draw a tick.
 */
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))

import { useMarketData } from '@/hooks/useMarketData'
import { frames } from '@/test/frames'
import { feed } from '@/test/marketDataHarness'

const SYMBOLS = ['A', 'B'].map((symbol) => ({ symbol, exchange: 'NFO' }))

function mount(perFrame?: boolean) {
  let draws = 0
  const view = renderHook(() => {
    draws += 1
    return useMarketData({ symbols: SYMBOLS, mode: 'Depth', perFrame })
  })
  return {
    prices: () => [...view.result.current.data].map(([key, line]) => `${key} ${line.data.ltp}`),
    draws: () => draws,
    unmount: view.unmount,
  }
}
/** Three messages from the socket, each a task of its own. */
function tape() {
  for (const [symbol, ltp] of [
    ['A', 1],
    ['B', 5],
    ['A', 2],
  ] as const)
    act(() => feed.push(symbol, 'NFO', { ltp }))
}

beforeEach(() => {
  feed.reset()
  frames.install()
})
afterEach(() => vi.unstubAllGlobals())

describe('useMarketData, a draw a frame', () => {
  it('draws the ticks of one frame together, the newest of each instrument', () => {
    const screen = mount(true)
    const before = screen.draws()
    tape()
    expect(screen.prices()).toEqual([])
    expect(screen.draws()).toBe(before)
    act(() => frames.flush())
    expect(screen.prices()).toEqual(['NFO:A 2', 'NFO:B 5'])
    expect(screen.draws()).toBe(before + 1)
  })

  it('leaves nothing waiting once the screen has gone', () => {
    const screen = mount(true)
    tape()
    screen.unmount()
    expect(frames.pending).toBe(0)
    expect(feed.live()).toEqual([])
  })

  it('draws every tick at once for a screen that does not ask for it', () => {
    const screen = mount()
    const before = screen.draws()
    tape()
    expect(screen.prices()).toEqual(['NFO:A 2', 'NFO:B 5'])
    expect(screen.draws()).toBe(before + 3)
  })
})
