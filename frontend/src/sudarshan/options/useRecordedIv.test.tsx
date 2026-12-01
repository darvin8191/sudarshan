/**
 * The underlying's own IV percentile from SUDARSHAN's daily record (M11.10, N2.2): each state's
 * words, and a read only when the card shows and after a reconnect, never on a timer. The record's
 * answers are made up here; the bridge is not reached.
 */
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { DayRecordAnswer, DayRecordRow } from '@/sudarshan/screener/types'

vi.mock('./api', async (original) => ({
  ...(await original<typeof import('./api')>()),
  readDayRecord: vi.fn(),
}))

import { readDayRecord } from './api'
import { ivPercent, recordedWords, useRecordedIv } from './useRecordedIv'

/** Sessions from Mon 2 Nov 2026, weekdays only, as the record keeps them (YYYYMMDD). */
function sessions(count: number): number[] {
  const out: number[] = []
  for (let day = Date.UTC(2026, 10, 2); out.length < count; day += 86_400_000) {
    const weekday = new Date(day).getUTCDay()
    if (weekday !== 0 && weekday !== 6)
      out.push(Number(new Date(day).toISOString().slice(0, 10).replaceAll('-', '')))
  }
  return out
}

function record(ivs: Array<number | null>, percentile: number | null): DayRecordAnswer {
  const rows: DayRecordRow[] = sessions(ivs.length).map((session, i) => ({
    session,
    atm_iv: ivs[i],
    near_iv: ivs[i],
    straddle: null,
    pcr: null,
    max_pain: null,
    vix: null,
    expiry: 20261229,
    missed: ivs[i] === null ? { atm_iv: 'no_price' } : {},
  }))
  return {
    underlying: 'NIFTY',
    rows,
    iv_rank: null,
    iv_percentile: percentile,
    words: '',
    pcr_words: '',
  }
}

describe("the record's line on the IV tab", () => {
  it('says the record is off, and that India VIX stands in', () => {
    expect(recordedWords('NIFTY', { state: 'off' })).toBe(
      "SUDARSHAN's daily record is off, so NIFTY's own IV percentile is not kept. India VIX above stands in for it."
    )
  })

  it('says how many sessions are recorded, and since when, while there are fewer than 20', () => {
    const seven = record([0.131, 0.128, null, 0.14, 0.135, 0.129, 0.133, 0.137], null)
    expect(recordedWords('NIFTY', { state: 'ok', record: seven })).toBe(
      "NIFTY's own IV percentile needs 20 recorded sessions: 7 so far, since 2 Nov."
    )
    expect(recordedWords('BANKNIFTY', { state: 'ok', record: record([], null) })).toBe(
      "BANKNIFTY's own IV percentile needs 20 recorded sessions: none recorded yet."
    )
  })

  it("quotes the record's own figure, its session and how many sessions it stands on", () => {
    const ivs = Array.from({ length: 46 }, (_, i) => 0.1 + (i % 10) / 100)
    const answer = record([...ivs, 0.134], 72.3)
    expect(recordedWords('NIFTY', { state: 'ok', record: answer })).toBe(
      "At the 5 Jan record (five minutes before the close), NIFTY's monthly ATM IV was 13.4%, higher than on 72% of 46 recorded sessions."
    )
  })

  it('says a refused read, and that the tab reads it again when opened', () => {
    expect(recordedWords('NIFTY', { state: 'failed' })).toBe(
      "SUDARSHAN's daily record could not be read just now. It is read again when you open this tab."
    )
  })

  it('says nothing for an underlying the record does not keep', () => {
    expect(recordedWords('SENSEX', { state: 'off' })).toBeNull()
    expect(recordedWords('RELIANCE', { state: 'reading' })).toBeNull()
  })

  it('reads a fraction as a fraction and a per cent as a per cent', () => {
    expect(ivPercent(0.1342)).toBeCloseTo(13.42, 6)
    expect(ivPercent(13.42)).toBe(13.42)
  })
})

describe('when the record is read', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.mocked(readDayRecord).mockReset().mockResolvedValue({ state: 'off' })
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('reads once when the card shows, never on a timer, and again after a reconnect', async () => {
    const { result, rerender } = renderHook(
      ({ epoch }) => useRecordedIv('NIFTY', 'NSE_INDEX', epoch),
      { initialProps: { epoch: 1 } }
    )
    expect(result.current).toEqual({ state: 'reading' })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30 * 60_000)
    })
    expect(readDayRecord).toHaveBeenCalledTimes(1)
    expect(vi.mocked(readDayRecord).mock.calls[0][0]).toBe('NIFTY')
    expect(result.current).toEqual({ state: 'off' })
    rerender({ epoch: 2 })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(readDayRecord).toHaveBeenCalledTimes(2)
  })

  it("does not read again on the socket's first sign-in, which is no reconnect", async () => {
    const { rerender } = renderHook(({ epoch }) => useRecordedIv('NIFTY', 'NSE_INDEX', epoch), {
      initialProps: { epoch: 0 },
    })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    rerender({ epoch: 1 })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(readDayRecord).toHaveBeenCalledTimes(1)
    rerender({ epoch: 2 })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(readDayRecord).toHaveBeenCalledTimes(2)
  })

  it('reads nothing for an underlying the record does not keep', async () => {
    renderHook(() => useRecordedIv('SENSEX', 'BSE_INDEX', 1))
    renderHook(() => useRecordedIv('RELIANCE', 'NSE', 1))
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(readDayRecord).not.toHaveBeenCalled()
  })
})
