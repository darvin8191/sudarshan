/**
 * v0.21.0 phone review L3: after one failed read of the hours the server was next asked 510 s
 * later, because the screen's looks at 30, 90 and 210 s all fell inside the shared book's
 * five-minute cool-off, where a look asks nobody. The next look is now timed to the cool-off's
 * end. The real book runs here (`sessionHours.ts`); only `fetch` and the clock are faked.
 */
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { resetSessionHours } from '@/lib/trading/sessionHours'
import { useSessionCalendar } from './useSessionCalendar'

const START = Date.UTC(2026, 9, 21, 4, 40) // 10:10 in India, a Wednesday
const asked: number[] = [] // seconds after START of each request for the hours
let failing = 0

const answer = (data: unknown) =>
  ({ ok: true, status: 200, json: async () => ({ status: 'success', data }) }) as Response

beforeEach(() => {
  vi.useFakeTimers({ now: START, toFake: ['Date', 'setTimeout', 'clearTimeout'] })
  asked.length = 0
  failing = 0
  resetSessionHours()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      if (url !== '/admin/api/timings') return answer([])
      asked.push(Math.round((Date.now() - START) / 1000))
      if (failing > 0) {
        failing -= 1
        throw new Error('no answer')
      }
      return answer([{ exchange: 'NFO', start_offset: 33_300_000, end_offset: 55_800_000 }])
    })
  )
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
  resetSessionHours()
})

/** The clock moved on in 15 s steps, as a phone review would. */
async function pass(seconds: number) {
  for (let done = 0; done < seconds; done += 15)
    await act(async () => vi.advanceTimersByTimeAsync(15_000))
}

describe('the hours read again after a failed read', () => {
  it('asks the server again when the cool-off ends, not 510 s later', async () => {
    failing = 1
    const view = renderHook(() => useSessionCalendar('NFO', 'key'))
    await pass(15)
    expect(asked).toEqual([0])
    expect(view.result.current).toBeNull()
    await pass(285) // five minutes after the failure: nothing was asked meanwhile
    expect(asked).toEqual([0])
    await pass(15)
    expect(asked).toEqual([0, 301])
    expect(view.result.current).not.toBeNull()
    await pass(3600) // it has the hours: it asks no more
    expect(asked).toEqual([0, 301])
  })

  it('never asks more than once a cool-off while the read keeps failing', async () => {
    failing = 3
    const view = renderHook(() => useSessionCalendar('NFO', 'key'))
    await pass(900)
    expect(asked).toEqual([0, 301, 602])
    expect(view.result.current).toBeNull()
    await pass(15)
    expect(asked).toEqual([0, 301, 602, 903])
    expect(view.result.current).not.toBeNull()
  })

  it('stops looking when the screen is left', async () => {
    failing = 5
    const view = renderHook(() => useSessionCalendar('NFO', 'key'))
    await pass(15)
    view.unmount()
    await pass(900)
    expect(asked).toEqual([0])
  })
})
