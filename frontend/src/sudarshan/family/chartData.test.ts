import { describe, expect, it } from 'vitest'
import {
  axisDecimals,
  type Candle,
  inMinutes,
  inWeeks,
  MOST_CANDLES,
  priceTicks,
  rangeOf,
  rowsOf,
  sizeFor,
  timeMarks,
  withPrice,
  withToday,
} from './chartData'

// 09:15 in India on Monday 16 November 2026, in epoch seconds
const OPEN = Date.UTC(2026, 10, 16, 3, 45) / 1000
const at = (n: number, c = 100 + n): Candle => ({
  t: OPEN + n * 60,
  o: c - 1,
  h: c + 2,
  l: c - 2,
  c,
})
const minutes = (count: number) => Array.from({ length: count }, (_, n) => at(n))
const DAY = 86_400

describe('the candles of the answer', () => {
  it('are rows, and a row that is not whole is left out', () => {
    const rows = rowsOf({
      t: [OPEN, OPEN + 60, OPEN + 120],
      o: [1, 2, 3],
      h: [2, Number.NaN, 4],
      l: [1, 1, 2],
      c: [2, 2, 3],
    })
    expect(rows.map((row) => row.t)).toEqual([OPEN, OPEN + 120])
  })
})

describe('a live price', () => {
  it('moves the last candle: its high, its low and its close', () => {
    const rows = minutes(2)
    const up = withPrice(rows, 110, (OPEN + 90) * 1000)
    expect(up[1]).toEqual({ t: OPEN + 60, o: 100, h: 110, l: 99, c: 110 })
    const down = withPrice(up, 90, (OPEN + 100) * 1000)
    expect(down[1]).toMatchObject({ h: 110, l: 90, c: 90 })
    expect(rows[1].c).toBe(101) // the rows given are not changed
  })

  it('begins a new candle in a new minute, and the first one of all', () => {
    const rows = withPrice(minutes(2), 105, (OPEN + 185) * 1000)
    expect(rows).toHaveLength(3)
    expect(rows[2]).toEqual({ t: OPEN + 180, o: 105, h: 105, l: 105, c: 105 })
    expect(withPrice([], 105, OPEN * 1000)).toHaveLength(1)
  })

  it('changes nothing when it is older, of another day, the same, or no price', () => {
    const rows = minutes(3)
    expect(withPrice(rows, 105, (OPEN + 59) * 1000)).toBe(rows)
    expect(withPrice(rows, 105, (OPEN + DAY) * 1000)).toBe(rows)
    expect(withPrice(rows, 102, (OPEN + 130) * 1000)).toBe(rows)
    expect(withPrice(rows, 0, (OPEN + 130) * 1000)).toBe(rows)
  })

  it('is the last point of six months: a day of its own, or the last day moved', () => {
    const days = [at(0), { ...at(0), t: OPEN + DAY }]
    const next = withToday(days, 120, (OPEN + 2 * DAY) * 1000)
    expect(next).toHaveLength(3)
    expect(next[2].c).toBe(120)
    expect(withToday(next, 121, (OPEN + 2 * DAY + 600) * 1000)).toHaveLength(3)
    expect(withToday(days, 120, (OPEN - DAY) * 1000)).toBe(days)
    expect(withToday([], 120, OPEN * 1000)).toEqual([])
  })
})

describe('larger candles', () => {
  it('sit on the clock and keep the first open, the extremes and the last close', () => {
    const rows = inMinutes(minutes(12), 5)
    expect(rows.map((row) => row.t)).toEqual([OPEN, OPEN + 300, OPEN + 600])
    expect(rows[0]).toEqual({ t: OPEN, o: 99, h: 106, l: 98, c: 104 })
    expect(inMinutes(minutes(3), 1)).toHaveLength(3)
  })

  it('are weeks from Monday to Sunday', () => {
    const days = [0, 1, 4, 7, 8].map((n) => ({ ...at(n), t: OPEN + n * DAY }))
    expect(inWeeks(days).map((row) => row.t)).toEqual([OPEN, OPEN + 7 * DAY])
  })

  it('grow with the day so that each can be seen', () => {
    expect(sizeFor(minutes(1))).toBe(1)
    expect(sizeFor(minutes(MOST_CANDLES))).toBe(1)
    expect(sizeFor(minutes(MOST_CANDLES + 1))).toBe(5)
    expect(sizeFor(minutes(375))).toBe(15)
    expect(sizeFor(minutes(890))).toBe(30)
    for (const count of [46, 226, 375, 890]) {
      const rows = minutes(count)
      expect(inMinutes(rows, sizeFor(rows)).length).toBeLessThanOrEqual(MOST_CANDLES + 1)
    }
  })
})

describe('the axes', () => {
  it('have round prices inside the range', () => {
    expect(priceTicks(23_981, 24_112)).toEqual([24_000, 24_050, 24_100])
    expect(priceTicks(99.1, 101.2)).toEqual([99.5, 100, 100.5, 101])
    expect(priceTicks(5, 5)).toEqual([5])
    for (const [low, high] of [
      [1, 9],
      [0.05, 0.9],
      [57_000, 58_430],
      [12.3, 12.9],
      [1, 100_000],
    ]) {
      const ticks = priceTicks(low, high)
      expect(ticks.length).toBeGreaterThanOrEqual(2)
      expect(ticks.length).toBeLessThanOrEqual(6)
      expect(ticks[0]).toBeGreaterThanOrEqual(low)
      expect(ticks[ticks.length - 1]).toBeLessThanOrEqual(high)
    }
    expect(axisDecimals([24_000, 24_050], 2)).toBe(0)
    expect(axisDecimals([99.5, 100], 2)).toBe(2)
  })

  it('leave air above and below, by closes for a line and by highs and lows for candles', () => {
    const rows = minutes(10)
    const line = rangeOf(rows, true)
    const candles = rangeOf(rows, false)
    expect(line.low).toBeLessThan(100)
    expect(line.high).toBeGreaterThan(109)
    expect(candles.low).toBeLessThan(line.low)
    const flat = rangeOf([{ t: OPEN, o: 50, h: 50, l: 50, c: 50 }], true)
    expect(flat.high).toBeGreaterThan(flat.low)
  })

  it('name whole hours of a day and the first day of a month, only as many as fit', () => {
    const rows = minutes(375)
    const marks = timeMarks(rows, false)
    expect(marks.length).toBeLessThanOrEqual(4)
    for (const index of marks) expect((rows[index].t + 5.5 * 3600) % 3600).toBe(0)
    const days = Array.from({ length: 120 }, (_, n) => ({ ...at(0), t: OPEN + n * DAY }))
    const months = timeMarks(days, true).map((index) => new Date(days[index].t * 1000).getUTCDate())
    expect(months.every((day) => day === 1)).toBe(true)
  })
})
