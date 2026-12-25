/**
 * When a screen's held marks are read (v0.26.0, F6 of the v0.25.0 review). They were never read on
 * a timer: with the order stream down, a contract bought outside SUDARSHAN stayed off the
 * Watchlist's and the chain's sheets, whose ticket then opened in the usual product. A screen that
 * says when its market is open now takes the books' own 45 s re-read; a sheet that reads as it
 * opens has none.
 */
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The order stream is down for the whole file: no event ever arrives.
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket: null }),
}))
const book = vi.hoisted(() => ({ getPositions: vi.fn() }))
vi.mock('@/api/trading', () => ({ tradingApi: { getPositions: book.getPositions } }))

import { RESYNC_MS } from '@/sudarshan/dashboard/live'
import { useHeldTickets } from './useHeldTickets'

const CALL = 'NIFTY29DEC2625900CE'
const answer = (quantity: number) => ({
  status: 'success',
  data: quantity ? [{ symbol: CALL, exchange: 'NFO', product: 'NRML', quantity }] : [],
})

async function pass(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

function opened(marketOpen?: () => boolean | null) {
  return renderHook(() => useHeldTickets({ apiKey: 'test-key', enabled: true, marketOpen }))
}

beforeEach(() => {
  vi.useFakeTimers()
  book.getPositions.mockReset().mockResolvedValue(answer(0))
})
afterEach(() => {
  vi.useRealTimers()
})

describe('the held marks of a screen that stays open', () => {
  it('take a contract bought outside SUDARSHAN at the books’ 45 s re-read, with the order stream down', async () => {
    const { result } = opened(() => true)
    await pass(0)
    expect(result.current.marks.size).toBe(0)
    // Bought in the broker's own app a moment later.
    book.getPositions.mockResolvedValue(answer(65))
    await pass(RESYNC_MS - 1)
    expect(book.getPositions).toHaveBeenCalledTimes(1)
    await pass(1)
    expect(book.getPositions).toHaveBeenCalledTimes(2)
    expect(result.current.marks.get(`NFO:${CALL}`)).toEqual([{ quantity: 65, product: 'NRML' }])
    // "Still being read" is for the first read only: a re-read changes the marks in place.
    expect(result.current.book?.unread).toBe(false)
  })

  it('are read again while the market’s hours are not known, never while it is shut', async () => {
    let open: boolean | null = null
    opened(() => open)
    await pass(RESYNC_MS)
    expect(book.getPositions).toHaveBeenCalledTimes(2)
    open = false
    await pass(RESYNC_MS * 5)
    expect(book.getPositions).toHaveBeenCalledTimes(2)
  })

  it('are read once for a sheet that reads as it opens and gives no clock', async () => {
    opened()
    await pass(RESYNC_MS * 5)
    expect(book.getPositions).toHaveBeenCalledTimes(1)
  })
})
