/** How a screen's closes are asked for: the pace, and a read that was refused (D24, review 1). */
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const loadDailyBars = vi.fn()
vi.mock('@/sudarshan/chart/api', () => ({
  loadDailyBars: (...args: unknown[]) => loadDailyBars(...args),
}))

import { sessionBases } from './sessionBase'
import { type Asking, type BaseAsk, useBaseReads } from './useBaseReads'

const SESSION = '2026-12-22'
const asks = (count: number): BaseAsk[] =>
  Array.from({ length: count }, (_, at) => ({
    symbol: `S${at}`,
    exchange: 'NSE',
    session: SESSION,
    missing: true,
  }))
const bars = [{ day: '2026-12-21', close: 100 }]
const symbols = () => loadDailyBars.mock.calls.map((call) => call[1])
const pass = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)))

function follow(count: number, asking?: Asking) {
  const list = asks(count)
  return renderHook(() => useBaseReads('key', list, 'day', asking))
}

beforeEach(() => {
  vi.useFakeTimers({ now: Date.parse('2026-12-22T19:30:00+05:30') })
  loadDailyBars.mockReset().mockResolvedValue(bars)
  sessionBases.reset()
})
afterEach(() => {
  vi.useRealTimers()
  sessionBases.reset()
})

describe('the closes behind a list of changes', () => {
  it('makes a refused read again after the others, and says when nothing more will come', async () => {
    loadDailyBars.mockResolvedValueOnce(null).mockRejectedValueOnce(new Error('busy'))
    const { result } = follow(3, { perSecond: 2, tries: 3 })
    expect(result.current).toBe(true)
    await pass(2_100)
    expect(symbols()).toEqual(['S0', 'S1', 'S2', 'S0', 'S1'])
    expect(result.current).toBe(false)
    expect(sessionBases.of('NSE:S0', SESSION)?.close).toBe(100)
    await pass(10_000)
    expect(loadDailyBars).toHaveBeenCalledTimes(5) // each is known: nothing on a timer
  })

  it('gives a read up after its tries, and takes no candle for an answer', async () => {
    loadDailyBars.mockImplementation(async (_key, symbol) => (symbol === 'S0' ? null : []))
    const { result } = follow(2, { perSecond: 2, tries: 3 })
    await pass(10_000)
    expect(symbols()).toEqual(['S0', 'S1', 'S0', 'S0'])
    expect(result.current).toBe(false)
  })

  it('asks once for each on a screen that does not ask for more, as before', async () => {
    loadDailyBars.mockResolvedValue(null)
    follow(3)
    await pass(10_000)
    expect(symbols()).toEqual(['S0', 'S1', 'S2'])
  })
})
