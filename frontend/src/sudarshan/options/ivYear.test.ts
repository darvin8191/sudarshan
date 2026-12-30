/**
 * The underlying's own IV in its last year (D9): the vectors the alert service runs too, so the page
 * and an alert say the same rank of the same days.
 */
import { describe, expect, it } from 'vitest'
import type { DayRecordAnswer } from '@/sudarshan/screener/types'
import vectors from '../../../../sudarshan/alerts/tests/vectors/iv_rank.json'
import { dayOf, ivPercent, ownDays, ownYear, workedOutWords } from './ivYear'

const recordOf = (rows: number[][]): DayRecordAnswer => ({
  underlying: 'NIFTY',
  rows: rows.map(([session, iv, workedOut]) => ({
    session,
    atm_iv: iv,
    near_iv: null,
    straddle: null,
    pcr: null,
    max_pain: null,
    vix: null,
    expiry: null,
    missed: {},
    worked_out: workedOut === 1,
  })),
  iv_rank: null,
  iv_percentile: null,
  words: '',
  pcr_words: '',
})

describe('the year of its own IV', () => {
  it.each(vectors.years)('$name', (each) => {
    const year = ownYear(ownDays(recordOf(each.rows)), each.iv, dayOf(vectors.before))
    expect(year.place.sessions).toBe(each.sessions)
    expect(year.workedOut).toBe(each.worked_out)
    if (each.few) {
      expect(year.place.kind).toBe('few')
      return
    }
    const { rank, percentile, low, high } = each
    expect(year.place).toMatchObject({ kind: 'placed', rank, percentile, low, high })
  })

  it('leaves out the session itself, and days without an IV', () => {
    const rows = vectors.years[2].rows
    const last = rows.at(-1) as number[]
    const days = ownDays(recordOf(rows))
    expect(ownYear(days, 13.42, dayOf(last[0])).place.sessions).toBe(rows.length - 1)
    const answer = recordOf(rows)
    answer.rows[3].atm_iv = null
    expect(ownDays(answer)).toHaveLength(rows.length - 1)
    expect(ownYear([], 13.42, '2026-12-30')).toEqual({
      place: { kind: 'few', sessions: 0 },
      workedOut: 0,
      since: null,
    })
  })

  it('reads a fraction as a fraction and a per cent as a per cent', () => {
    expect(ivPercent(0.1342)).toBeCloseTo(13.42, 6)
    expect(ivPercent(13.42)).toBe(13.42)
    expect(ownDays(recordOf([[20261229, 0.13424, 0]]))[0]).toEqual({
      day: '2026-12-29',
      close: 13.42,
      workedOut: false,
    })
  })

  it('counts the worked-out days in words', () => {
    const place = (sessions: number) => ({ kind: 'few', sessions }) as const
    const words = (sessions: number, workedOut: number) =>
      workedOutWords({ place: place(sessions), workedOut, since: null })
    expect(words(59, 0)).toBe('')
    expect(words(59, 50)).toBe(', 50 of them worked out from closing prices')
    expect(words(59, 59)).toBe(', all of them worked out from closing prices')
    expect(words(1, 1)).toBe(', it was worked out from closing prices')
  })
})
