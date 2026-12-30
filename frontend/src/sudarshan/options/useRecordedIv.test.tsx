/**
 * The underlying's own IV rank from SUDARSHAN's daily record (M11.10, N2.2; D9): each state's words,
 * the days worked out from closing prices told apart from the measured ones, and a read only when the
 * tab shows and after a reconnect, never on a timer. The record's answers are made up here; the bridge
 * is not reached.
 */
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { DayRecordAnswer, DayRecordRow } from '@/sudarshan/screener/types'

vi.mock('./api', async (original) => ({
  ...(await original<typeof import('./api')>()),
  readDayRecord: vi.fn(),
}))

import { readDayRecord } from './api'
import { rankHint, recordedWords, useRecordedIv } from './useRecordedIv'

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

/** `workedOut`: how many of the first days were worked out from closing prices. */
function record(ivs: Array<number | null>, workedOut = 0): DayRecordAnswer {
  const rows: DayRecordRow[] = sessions(ivs.length).map((session, i) => ({
    session,
    atm_iv: ivs[i],
    near_iv: i < workedOut ? null : ivs[i],
    straddle: null,
    pcr: null,
    max_pain: null,
    vix: null,
    expiry: 20261229,
    missed: ivs[i] === null ? { atm_iv: 'no_price' } : {},
    worked_out: i < workedOut,
  }))
  return {
    underlying: 'NIFTY',
    rows,
    iv_rank: null,
    iv_percentile: null,
    words: '',
    pcr_words: '',
  }
}

const ok = (answer: DayRecordAnswer) => ({ state: 'ok', record: answer }) as const
/** 10% to 19%, round and round. */
const round = (count: number) => Array.from({ length: count }, (_, i) => (10 + (i % 10)) / 100)

describe("the record's line on the IV tab", () => {
  it('says the record is off, and that India VIX stands in', () => {
    expect(recordedWords('NIFTY', { state: 'off' })).toBe(
      "SUDARSHAN's daily record is off, so NIFTY's own IV rank is not kept. India VIX above stands in for it."
    )
    expect(rankHint('NIFTY', { state: 'off' })).toBeUndefined()
  })

  it('says how many sessions are held, and since when, while there are fewer than 60', () => {
    const seven = record([0.131, 0.128, null, 0.14, 0.135, 0.129, 0.133, 0.137])
    expect(recordedWords('NIFTY', ok(seven))).toBe(
      "NIFTY's own IV rank needs 60 sessions before the last one: 6 so far, since 2 Nov."
    )
    expect(rankHint('NIFTY', ok(seven))).toBeUndefined()
    expect(recordedWords('NIFTY', ok(record(round(60), 50)))).toBe(
      "NIFTY's own IV rank needs 60 sessions before the last one: 59 so far, since 2 Nov, 50 of them worked out from closing prices."
    )
    expect(recordedWords('BANKNIFTY', ok(record([])))).toBe(
      "BANKNIFTY's own IV rank needs 60 sessions before the last one: none is kept yet."
    )
    expect(recordedWords('NIFTY', ok(record([0.13])))).toBe(
      "NIFTY's own IV rank needs 60 sessions before the last one: 2 Nov is the first."
    )
  })

  it("places the record's own last figure, and says how many days were worked out from closing prices", () => {
    const answer = ok(record([...round(80), 0.1342], 70))
    expect(recordedWords('NIFTY', answer)).toBe(
      "At the 22 Feb record (five minutes before the close), NIFTY's monthly ATM IV was 13.4%: IV rank 38, higher than on 40% of its last 80 sessions (10.0% to 19.0%), 70 of them worked out from closing prices."
    )
    expect(rankHint('NIFTY', answer)).toBe('IV rank 38 at the 22 Feb record')
    expect(recordedWords('NIFTY', ok(record([...round(80), 0.1342])))).toMatch(
      /its last 80 sessions \(10\.0% to 19\.0%\)\.$/
    )
  })

  it('says it when the last figure itself was worked out, and when every day was', () => {
    const answer = ok(record([...round(80), 0.1342], 81))
    expect(recordedWords('BANKNIFTY', answer)).toBe(
      "Worked out from the 22 Feb closing prices, BANKNIFTY's monthly ATM IV was 13.4%: IV rank 38, higher than on 40% of its last 80 sessions (10.0% to 19.0%), all of them worked out from closing prices."
    )
    expect(rankHint('BANKNIFTY', answer)).toBe('IV rank 38 at the 22 Feb close')
  })

  it('has no rank in a year of one IV', () => {
    const flat = ok(record(Array.from({ length: 70 }, () => 0.125)))
    expect(recordedWords('NIFTY', flat)).toMatch(/was 12\.5%: higher than on 0% of its last 69/)
    expect(rankHint('NIFTY', flat)).toBeUndefined()
  })

  it('says a refused read, and that the tab reads it again when opened', () => {
    expect(recordedWords('NIFTY', { state: 'failed' })).toBe(
      "SUDARSHAN's daily record could not be read just now. It is read again when you open this tab."
    )
  })

  it('says nothing for an underlying the record does not keep', () => {
    expect(recordedWords('SENSEX', { state: 'off' })).toBeNull()
    expect(recordedWords('RELIANCE', { state: 'reading' })).toBeNull()
    expect(rankHint('SENSEX', ok(record(round(90))))).toBeUndefined()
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

  it('reads once when the tab shows, never on a timer, and again after a reconnect', async () => {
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
