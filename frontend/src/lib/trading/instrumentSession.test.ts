import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  instrumentSessionDays,
  instrumentSessionFor,
  readInstrumentSession,
  resetInstrumentSessions,
} from './instrumentSession'

/** Epoch ms of a time in India on Thursday 10 December 2026. */
const dec10 = (h: number, mi: number) => Date.UTC(2026, 11, 10, h, mi) - 19_800_000

const answer = (data: unknown, ok = true) =>
  Promise.resolve({
    ok,
    status: ok ? 200 : 503,
    json: () => Promise.resolve(ok ? { status: 'success', data } : { status: 'error' }),
  })

describe('an instrument session facts (review M1, M2, M3)', () => {
  const fetchMock = vi.fn()
  beforeEach(() => {
    resetInstrumentSessions()
    fetchMock.mockReset()
    vi.stubGlobal('fetch', fetchMock)
  })
  afterEach(() => vi.unstubAllGlobals())

  it('reads the closing window in chart seconds and the stop in epoch ms', () => {
    expect(
      readInstrumentSession({
        day: '2026-12-10',
        stops_at: null,
        closing: { from: dec10(15, 30), until: dec10(15, 45) },
      })
    ).toEqual({
      day: '2026-12-10',
      stopsAt: null,
      closing: { from: dec10(15, 30) / 1000, until: dec10(15, 45) / 1000 },
      lastClosing: null,
      delivery: null,
    })
    expect(readInstrumentSession({ day: '2026-12-08', stops_at: 1_765_188_000_000 })).toEqual({
      day: '2026-12-08',
      stopsAt: 1_765_188_000_000,
      closing: null,
      lastClosing: null,
      delivery: null,
    })
    // SUDARSHAN B7 (M5.21): a stock contract's delivery expiry, only as a date
    expect(readInstrumentSession({ day: '2026-12-28', delivery: '2026-12-29' })?.delivery).toBe(
      '2026-12-29'
    )
    expect(readInstrumentSession({ day: '2026-12-28', delivery: true })?.delivery).toBeNull()
    expect(readInstrumentSession(null)).toBeNull()
    expect(readInstrumentSession({ stops_at: 1 })).toBeNull()
    expect(
      readInstrumentSession({ day: 'd', closing: { from: dec10(15, 45), until: dec10(15, 30) } })
        ?.closing
    ).toBeNull()
  })

  it("reads the last session's window, its day and when it stops holding, in chart seconds (v0.25.0)", () => {
    const fri0900 = dec10(9, 0) + 86_400_000
    const read = readInstrumentSession({
      day: '2026-12-11',
      stops_at: null,
      closing: null,
      last_closing: {
        day: '2026-12-10',
        from: dec10(15, 30),
        until: dec10(15, 45),
        holds_until: fri0900,
      },
    })
    expect(read?.lastClosing).toEqual({
      day: '2026-12-10',
      from: dec10(15, 30) / 1000,
      until: dec10(15, 45) / 1000,
      holdsUntil: fri0900 / 1000,
    })
    // An unknown end, or one before the window's own: it holds for values stamped inside only.
    for (const holds of [null, dec10(15, 40)])
      expect(
        readInstrumentSession({
          day: '2026-12-11',
          last_closing: {
            day: '2026-12-10',
            from: dec10(15, 30),
            until: dec10(15, 45),
            holds_until: holds,
          },
        })?.lastClosing?.holdsUntil
      ).toBeNull()
    // No day, or a window that cannot be read: none.
    expect(
      readInstrumentSession({
        day: 'd',
        last_closing: { from: dec10(15, 30), until: dec10(15, 45) },
      })?.lastClosing
    ).toBeNull()
    expect(
      readInstrumentSession({
        day: 'd',
        last_closing: { day: '2026-12-10', from: dec10(15, 45), until: dec10(15, 30) },
      })?.lastClosing
    ).toBeNull()
  })

  it('asks once per instrument per day, from the server', async () => {
    fetchMock.mockReturnValue(answer({ day: '2026-12-10', stops_at: null, closing: null }))
    const now = dec10(11, 0)
    await instrumentSessionFor('RELIANCE', 'NSE', now)
    await instrumentSessionFor('RELIANCE', 'NSE', now + 60_000)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(String(fetchMock.mock.calls[0][0])).toBe(
      '/sudarshan/session/instrument?symbol=RELIANCE&exchange=NSE'
    )
    await instrumentSessionFor('RELIANCE', 'NSE', now + 86_400_000) // the next day
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('keeps only today and the previous day, so a page open for weeks holds no more (review N3)', async () => {
    fetchMock.mockReturnValue(answer({ day: '2026-12-10', stops_at: null, closing: null }))
    const day = 86_400_000
    for (let i = 0; i < 5; i++)
      await instrumentSessionFor('RELIANCE', 'NSE', dec10(11, 0) + i * day)
    expect(fetchMock).toHaveBeenCalledTimes(5)
    expect(instrumentSessionDays()).toEqual(['2026-12-13', '2026-12-14'])
    // an instrument asked the day before is still there the next morning
    await instrumentSessionFor('RELIANCE', 'NSE', dec10(11, 0) + 4 * day + 60_000)
    expect(fetchMock).toHaveBeenCalledTimes(5)
  })

  it('leaves the chart on the exchange hours when the server cannot say, and asks again later', async () => {
    fetchMock.mockReturnValueOnce(answer(null, false))
    const now = dec10(11, 0)
    expect(await instrumentSessionFor('NIFTY', 'NSE_INDEX', now)).toBeNull()
    expect(await instrumentSessionFor('NIFTY', 'NSE_INDEX', now + 60_000)).toBeNull()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    fetchMock.mockReturnValueOnce(answer({ day: '2026-12-10', stops_at: null, closing: null }))
    expect(await instrumentSessionFor('NIFTY', 'NSE_INDEX', now + 5 * 60_000)).not.toBeNull()
    expect(await instrumentSessionFor('', 'NSE')).toBeNull()
  })
})
