import { afterEach, describe, expect, it, vi } from 'vitest'
import { weekdayCalendar } from '@/sudarshan/watchlist/dailyFigures.fixtures'
import { loadDailyBars, loadExpiries, loadInstrument, loadPreviousOi } from './api'

/** The exchange's calendar as the chart reads it: weekdays 09:15 to 15:30, the dates closed here. */
const calendars = vi.hoisted(() => ({ asked: [] as string[], closed: [] as string[], none: false }))
vi.mock('@/lib/trading/sessionHours', () => ({
  sessionCalendarFor: async (exchange: string) => {
    calendars.asked.push(exchange)
    return calendars.none ? null : weekdayCalendar(calendars.closed)
  },
}))

/** Epoch seconds of midnight in India on a day of October 2026, as daily history stamps it. */
const day = (d: number) => Date.UTC(2026, 9, d) / 1000 - 19_800
const now = Date.UTC(2026, 9, 20, 4, 30) // 10:00 in India, Tuesday 20 October

function answer(rows: unknown) {
  const fetchMock = vi.fn(async (_url: string, init?: { body?: string }) => ({
    ok: true,
    json: async () => ({ status: 'success', data: rows, asked: init?.body }),
  }))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => {
  vi.unstubAllGlobals()
  calendars.asked = []
  calendars.closed = []
  calendars.none = false
})

describe("the previous session's open interest (C9, N4.3)", () => {
  it('on a weekday after the open, reads the session before today, asking ten days to yesterday once', async () => {
    const fetchMock = answer([
      { timestamp: day(16), oi: 1_100_000 },
      { timestamp: day(19), oi: 1_150_000 },
    ])
    expect(await loadPreviousOi('key', 'NIFTY27OCT2625900CE', 'NFO', now)).toBe(1_150_000)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const body = JSON.parse(String(fetchMock.mock.calls[0][1]?.body))
    expect(body).toMatchObject({
      symbol: 'NIFTY27OCT2625900CE',
      exchange: 'NFO',
      interval: 'D',
      start_date: '2026-10-10',
      end_date: '2026-10-19',
    })
    expect(calendars.asked).toEqual(['NFO'])
  })

  it("on a Saturday, runs from the session before Friday's: the change is Friday's, not 0", async () => {
    answer([
      { timestamp: day(22), oi: 1_100_000 },
      { timestamp: day(23), oi: 1_150_000 },
    ])
    const saturday = Date.UTC(2026, 9, 24, 4, 30) // 10:00 in India
    expect(await loadPreviousOi('key', 'NIFTY27OCT2625900CE', 'NFO', saturday)).toBe(1_100_000)
  })

  it("before Monday's open, and on a weekday holiday, runs from the session before the last one", async () => {
    answer([
      { timestamp: day(21), oi: 1_050_000 },
      { timestamp: day(22), oi: 1_100_000 },
      { timestamp: day(23), oi: 1_150_000 },
    ])
    const mondayEarly = Date.UTC(2026, 9, 26, 3, 0) // 08:30 in India
    expect(await loadPreviousOi('key', 'NIFTY27OCT2625900CE', 'NFO', mondayEarly)).toBe(1_100_000)
    calendars.closed = ['2026-10-23']
    const friday = Date.UTC(2026, 9, 23, 6, 0) // a holiday: Thursday was the last session
    expect(await loadPreviousOi('key', 'NIFTY27OCT2625900CE', 'NFO', friday)).toBe(1_050_000)
  })

  it('claims nothing when history carries no open interest, cannot be read, or the calendar cannot be read', async () => {
    answer([{ timestamp: day(19) }, { timestamp: day(16) }])
    expect(await loadPreviousOi('key', 'SBIN', 'NSE', now)).toBeNull()
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => Promise.reject(new Error('offline')))
    )
    expect(await loadPreviousOi('key', 'SBIN', 'NSE', now)).toBeNull()
    answer([{ timestamp: day(19), oi: 1_150_000 }])
    calendars.none = true
    expect(await loadPreviousOi('key', 'NIFTY27OCT2625900CE', 'NFO', now)).toBeNull()
  })
})

describe('daily candles, read once as a first snapshot (N2.1)', () => {
  it('asks for the days given and keeps each day once, oldest first, by its date in India', async () => {
    const fetchMock = answer([
      { timestamp: day(19), open: 13, high: 14, low: 12.5, close: 13.4, volume: 0, oi: 0 },
      { timestamp: day(16), open: 12, high: 13, low: 11.5, close: 12.9, volume: 10, oi: 5 },
      { timestamp: day(19) * 1000, close: 13.5 }, // the same day again, in milliseconds: the last wins
      { timestamp: day(21), close: 99 }, // after the last day asked: not kept
      { timestamp: 'x', close: 1 },
    ])
    const bars = await loadDailyBars('key', 'INDIAVIX', 'NSE_INDEX', '2026-10-10', '2026-10-19')
    expect(bars).toEqual([
      { day: '2026-10-16', open: 12, high: 13, low: 11.5, close: 12.9, volume: 10, oi: 5 },
      { day: '2026-10-19', open: null, high: null, low: null, close: 13.5, volume: null, oi: null },
    ])
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({
      apikey: 'key',
      symbol: 'INDIAVIX',
      exchange: 'NSE_INDEX',
      interval: 'D',
      start_date: '2026-10-10',
      end_date: '2026-10-19',
    })
  })

  it('answers null when history could not be read, and an empty list when it has no candles', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({ ok: false, status: 500, json: async () => ({ status: 'error' }) }))
    )
    expect(await loadDailyBars('key', 'NIFTY', 'NSE_INDEX', '2026-01-01', '2026-10-19')).toBeNull()
    answer([])
    expect(await loadDailyBars('key', 'NIFTY', 'NSE_INDEX', '2026-01-01', '2026-10-19')).toEqual([])
  })
})

describe("the master's answer for an instrument (TD2)", () => {
  const reply = (status: number, body: unknown) =>
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({ ok: status < 400, status, json: async () => body }))
    )

  it('reads the ticket facts of a listed contract', async () => {
    reply(200, { status: 'success', data: { name: 'NIFTY', lotsize: 65, tick_size: 0.05 } })
    expect(await loadInstrument('key', 'NIFTY24NOV2625000CE', 'NFO')).toEqual({
      name: 'NIFTY',
      lotSize: 65,
      tickSize: 0.05,
    })
  })

  it('tells a contract the master does not list from one that could not be read', async () => {
    reply(404, { status: 'error', message: 'Symbol NIFTY17NOV2625000CE not found in exchange NFO' })
    expect(await loadInstrument('key', 'NIFTY17NOV2625000CE', 'NFO')).toBe('unlisted')
    reply(500, { status: 'error', message: 'An error occurred' })
    expect(await loadInstrument('key', 'NIFTY17NOV2625000CE', 'NFO')).toBeNull()
    reply(403, { status: 'error', message: 'Invalid openalgo apikey' })
    expect(await loadInstrument('key', 'NIFTY17NOV2625000CE', 'NFO')).toBeNull()
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => Promise.reject(new Error('offline')))
    )
    expect(await loadInstrument('key', 'NIFTY17NOV2625000CE', 'NFO')).toBeNull()
  })

  it("reads the expiry list of an underlying's options or futures, once", async () => {
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => ({ status: 'success', data: ['24-NOV-26', '01-DEC-26'] }),
    }))
    vi.stubGlobal('fetch', fetchMock)
    expect(await loadExpiries('key', 'NIFTY', 'NFO', 'options')).toEqual(['24-NOV-26', '01-DEC-26'])
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock.mock.calls[0]).toEqual([
      '/api/v1/expiry',
      expect.objectContaining({
        body: JSON.stringify({
          apikey: 'key',
          symbol: 'NIFTY',
          exchange: 'NFO',
          instrumenttype: 'options',
        }),
      }),
    ])
    reply(500, { status: 'error' })
    expect(await loadExpiries('key', 'NIFTY', 'NFO', 'futures')).toBeNull()
  })
})
