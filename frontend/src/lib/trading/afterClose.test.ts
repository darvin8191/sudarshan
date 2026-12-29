import type { Bar, BarsRequest, DataFeed } from 'openalgo-charts'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cashHistory, foldAfterClose } from './afterClose'
import type { SessionHours, SessionWindow } from './liveBars'
import { resetSessionHours } from './sessionHours'

/** An instant in India as the history's own time: UTC seconds. */
const at = (day: string, clock: string) => Date.parse(`${day}T${clock}:00+05:30`) / 1000

const bar = (day: string, clock: string, prices: number[], volume?: number): Bar => ({
  time: at(day, clock),
  open: prices[0],
  high: prices[1],
  low: prices[2],
  close: prices[3],
  ...(volume === undefined ? {} : { volume }),
})

const flat = (day: string, clock: string, price: number, volume?: number) =>
  bar(day, clock, [price, price, price, price], volume)

const DAY = '2026-12-29'
const index = { exchange: 'NSE_INDEX', interval: '15m' }
const share = { exchange: 'NSE', interval: '5m' }

/** The hours of the days given, each a list of `09:15-15:30`. */
function hours(days: Record<string, string[]>): SessionHours {
  const windows: SessionWindow[] = Object.entries(days).flatMap(([day, sessions]) =>
    sessions.map((session) => {
      const [open, close] = session.split('-')
      return { open: at(day, open), close: at(day, close) }
    })
  )
  return {
    sessionAt: (time) => windows.find((w) => time >= w.open && time < w.close) ?? null,
    sessionFrom: (time) => windows.find((w) => w.close > time) ?? null,
  }
}

describe('candles after the cash close (M4.1, v0.29.3)', () => {
  it("folds an index's candle of 15:30 into the last one of the day, 29 Dec 2026", () => {
    const last = bar(DAY, '15:15', [25174.6, 25223.85, 25165.15, 25223.85])
    const after = bar(DAY, '15:30', [25223.45, 25274.85, 25223.45, 25274.85])
    expect(foldAfterClose([last, after], index, null)).toEqual([
      bar(DAY, '15:15', [25174.6, 25274.85, 25165.15, 25274.85]),
    ])
  })

  it('takes nine candles of one minute, the last with the closing value', () => {
    const minutes = Array.from({ length: 8 }, (_, i) => flat(DAY, `15:3${i}`, 25223.45))
    const bars = [
      flat(DAY, '15:28', 25220),
      bar(DAY, '15:29', [25220, 25224, 25219, 25223.85]),
      ...minutes,
      bar(DAY, '15:38', [25223.45, 25274.85, 25223.45, 25274.85]),
    ]
    expect(foldAfterClose(bars, { ...index, interval: '1m' }, null)).toEqual([
      bars[0],
      bar(DAY, '15:29', [25220, 25274.85, 25219, 25274.85]),
    ])
  })

  it("adds the auction's quantity to a share's last candle, on its own exchange only", () => {
    const bars = [
      bar(DAY, '15:25', [1217, 1219, 1216, 1218], 240_000),
      flat(DAY, '15:30', 1218, 0),
      bar(DAY, '15:35', [1218, 1221, 1218, 1221], 561_063),
    ]
    expect(foldAfterClose(bars, share, null)).toEqual([
      bar(DAY, '15:25', [1217, 1221, 1216, 1221], 801_063),
    ])
    for (const exchange of ['NFO', 'BFO', 'MCX', 'CDS', 'CRYPTO', ''])
      expect(foldAfterClose(bars, { ...share, exchange }, null)).toBe(bars)
  })

  it('leaves a day, a week and a month candle, and a timeframe it does not know', () => {
    const bars = [flat(DAY, '00:00', 1221), flat(DAY, '15:30', 1221)]
    for (const interval of ['D', '1d', 'W', '1M', 'Q'])
      expect(foldAfterClose(bars, { ...share, interval }, null)).toBe(bars)
  })

  it('does so on every day of a longer list, and leaves out what is later than the auction', () => {
    const bars = [
      flat('2026-12-28', '15:15', 25340),
      flat('2026-12-28', '15:30', 25352),
      flat(DAY, '09:15', 25401.3),
      flat(DAY, '15:15', 25223.85),
      flat(DAY, '15:30', 25274.85),
      flat(DAY, '15:45', 25274.85),
      flat(DAY, '16:00', 25274.85),
    ]
    expect(foldAfterClose(bars, index, null)).toEqual([
      bar('2026-12-28', '15:15', [25340, 25352, 25340, 25352]),
      bars[2],
      bar(DAY, '15:15', [25223.85, 25274.85, 25223.85, 25274.85]),
    ])
  })

  it("stands in the session's last candle when nothing traded in it", () => {
    const bars = [flat(DAY, '15:27', 80, 10), flat(DAY, '15:36', 81, 500)]
    expect(foldAfterClose(bars, { ...share, interval: '1m' }, null)).toEqual([
      bars[0],
      flat(DAY, '15:29', 81, 500),
    ])
    const tens = [flat(DAY, '15:15', 80, 10), flat(DAY, '15:35', 81, 500)]
    expect(foldAfterClose(tens, { ...share, interval: '10m' }, null)).toEqual([
      tens[0],
      flat(DAY, '15:25', 81, 500),
    ])
  })

  it('never touches an evening session, with the calendar or without it', () => {
    const muhurat = '2027-10-29'
    const evening = ['18:00', '18:15', '18:30', '18:45'].map((clock) => flat(muhurat, clock, 26000))
    expect(foldAfterClose(evening, index, null)).toEqual(evening)
    const calendar = hours({ [muhurat]: ['18:00-19:00'] })
    expect(foldAfterClose(evening, index, calendar)).toEqual(evening)
    // Its own closing value goes to its own last candle, once the calendar knows the evening.
    expect(foldAfterClose([...evening, flat(muhurat, '19:00', 26010)], index, calendar)).toEqual([
      ...evening.slice(0, 3),
      bar(muhurat, '18:45', [26000, 26010, 26000, 26010]),
    ])
  })

  it('keeps both parts of a day with two sessions, and a day the calendar has none for', () => {
    const drill = '2027-03-06'
    const bars = [
      flat(drill, '09:45', 100),
      flat(drill, '10:00', 101),
      flat(drill, '11:30', 102),
      flat(drill, '12:15', 103),
      flat(drill, '12:30', 104),
    ]
    const two = hours({ [drill]: ['09:15-10:00', '11:30-12:30'] })
    expect(foldAfterClose(bars, index, two)).toEqual([
      bar(drill, '09:45', [100, 101, 100, 101]),
      bars[2],
      bar(drill, '12:15', [103, 104, 103, 104]),
    ])
    expect(foldAfterClose(bars, index, hours({ '2027-03-08': ['09:15-15:30'] }))).toEqual(bars)
  })
})

describe('the feed every chart reads through', () => {
  afterEach(() => resetSessionHours())

  it('answers with the folded bars and passes the request on as it is', async () => {
    const request: BarsRequest = {
      symbol: 'NIFTY',
      exchange: 'NSE_INDEX',
      interval: '15m',
      from: at(DAY, '09:15'),
      to: at(DAY, '16:00'),
    }
    const getBars = vi.fn(async () => [flat(DAY, '15:15', 25223.85), flat(DAY, '15:30', 25274.85)])
    const inner: DataFeed = { getBars }
    await expect(cashHistory(inner).getBars(request)).resolves.toEqual([
      bar(DAY, '15:15', [25223.85, 25274.85, 25223.85, 25274.85]),
    ])
    expect(getBars).toHaveBeenCalledWith(request)
  })

  it("lets a failed read fail in the feed's own words", async () => {
    const inner: DataFeed = { getBars: () => Promise.reject(new Error('no history')) }
    const request = { symbol: 'NIFTY', exchange: 'NSE_INDEX', interval: '15m' }
    await expect(cashHistory(inner).getBars(request)).rejects.toThrow('no history')
  })
})
