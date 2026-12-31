/**
 * The previous close under the chain's spot price (v0.31.2). Upstox sends none with an index's
 * quote and the wide chain read "Prev Close: 0.00": a quote that carries none is answered from
 * the day's history, and until that is known the answer is null (the page shows its missing
 * mark), never 0.
 */
import { act, renderHook } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const previousClose = vi.fn()
vi.mock('@/lib/trading/previousClose', async (importOriginal) => {
  const real = await importOriginal<typeof import('@/lib/trading/previousClose')>()
  return { ...real, previousClose: (...args: unknown[]) => previousClose(...args) }
})

import { type UnderlyingQuote, useUnderlyingPrevClose } from './underlyingPrevClose'

const NIFTY: UnderlyingQuote = {
  underlying_symbol: 'NIFTY',
  underlying_exchange: 'NSE_INDEX',
  underlying_ltp: 25_912.4,
  underlying_prev_close: 0,
}

/** A promise the test settles itself, so nothing here waits on a clock. */
function later<T>() {
  let settle: (value: T) => void = () => {}
  const promise = new Promise<T>((resolve) => {
    settle = resolve
  })
  return { promise, settle }
}

beforeEach(() => {
  previousClose.mockReset()
})

describe('the previous close of the chain underlying', () => {
  it('is the quote’s own when the quote carries one, and history is not asked', () => {
    const chain = { ...NIFTY, underlying_symbol: 'RELIANCE', underlying_prev_close: 1_526.4 }
    const { result } = renderHook(() => useUnderlyingPrevClose('key', chain, true))
    expect(result.current).toBe(1_526.4)
    expect(previousClose).not.toHaveBeenCalled()
  })

  it('is read from the day’s history when the quote carries none, and is not 0 meanwhile', async () => {
    const asked = later<number | null>()
    previousClose.mockReturnValue(asked.promise)
    const { result } = renderHook(() => useUnderlyingPrevClose('key', NIFTY, true))
    expect(result.current).toBeNull()
    expect(previousClose.mock.calls).toEqual([['key', 'NIFTY', 'NSE_INDEX', true]])
    await act(async () => asked.settle(25_863.5))
    expect(result.current).toBe(25_863.5)
  })

  it('asks once while the price ticks', async () => {
    previousClose.mockResolvedValue(25_863.5)
    const { result, rerender } = renderHook(
      ({ ltp }) => useUnderlyingPrevClose('key', { ...NIFTY, underlying_ltp: ltp }, true),
      { initialProps: { ltp: 25_912.4 } }
    )
    await act(async () => {})
    for (const ltp of [25_913, 25_914.2, 25_909.85]) rerender({ ltp })
    await act(async () => {})
    expect(previousClose).toHaveBeenCalledTimes(1)
    expect(result.current).toBe(25_863.5)
  })

  it('stays not known when the history cannot say it', async () => {
    previousClose.mockResolvedValue(null)
    const { result } = renderHook(() => useUnderlyingPrevClose('key', NIFTY, false))
    await act(async () => {})
    expect(result.current).toBeNull()
    expect(previousClose.mock.calls).toEqual([['key', 'NIFTY', 'NSE_INDEX', false]])
  })

  it('treats a previous close equal to the price as not carried (the rule of every screen)', async () => {
    previousClose.mockResolvedValue(25_863.5)
    const chain = { ...NIFTY, underlying_prev_close: 25_912.4 }
    const { result } = renderHook(() => useUnderlyingPrevClose('key', chain, true))
    expect(result.current).toBeNull()
    await act(async () => {})
    expect(result.current).toBe(25_863.5)
  })

  it('never shows one underlying the close of the one before it', async () => {
    const nifty = later<number | null>()
    const bank = later<number | null>()
    previousClose.mockImplementation((_key: string, symbol: string) =>
      symbol === 'NIFTY' ? nifty.promise : bank.promise
    )
    const BANK = { ...NIFTY, underlying_symbol: 'BANKNIFTY', underlying_ltp: 58_410 }
    const { result, rerender } = renderHook(
      ({ chain }) => useUnderlyingPrevClose('key', chain, true),
      { initialProps: { chain: NIFTY } }
    )
    rerender({ chain: BANK })
    // NIFTY's answer arrives after the page moved to BANKNIFTY: it is not shown.
    await act(async () => nifty.settle(25_863.5))
    expect(result.current).toBeNull()
    await act(async () => bank.settle(58_102.75))
    expect(result.current).toBe(58_102.75)
    // And back on NIFTY the answer kept for BANKNIFTY is not NIFTY's.
    previousClose.mockResolvedValue(25_863.5)
    rerender({ chain: NIFTY })
    expect(result.current).toBeNull()
    await act(async () => {})
    expect(result.current).toBe(25_863.5)
  })

  it('asks nothing without a chain, a price or the key', () => {
    expect(renderHook(() => useUnderlyingPrevClose('key', null, true)).result.current).toBeNull()
    const unpriced = { ...NIFTY, underlying_ltp: undefined }
    expect(
      renderHook(() => useUnderlyingPrevClose('key', unpriced, true)).result.current
    ).toBeNull()
    expect(renderHook(() => useUnderlyingPrevClose(null, NIFTY, true)).result.current).toBeNull()
    expect(previousClose).not.toHaveBeenCalled()
  })
})
