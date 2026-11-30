import { describe, expect, it } from 'vitest'
import type { DailyBar } from '@/sudarshan/chart/api'
import {
  listedBefore,
  oiChange,
  oiSession,
  previousOi,
  shiftDay,
  yearBefore,
  yearRange,
} from './dailyFigures'
import { weekdayCalendar } from './dailyFigures.fixtures'
import vectors from './dailyFigures.vectors.json'

const at = (text: string) => Date.parse(`${text.replace(' ', 'T')}:00+05:30`)
const bar = (day: string, over: Partial<DailyBar> = {}): DailyBar => ({
  day,
  open: null,
  high: null,
  low: null,
  close: null,
  volume: null,
  oi: null,
  ...over,
})

describe('the session open interest belongs to', () => {
  for (const each of vectors.session)
    it(each.name, () => {
      const calendar = 'calendar' in each ? null : weekdayCalendar(each.closed ?? [])
      expect(oiSession(at(each.now), calendar)).toBe(each.expect)
    })
})

describe("the previous session's open interest", () => {
  for (const each of vectors.previous)
    it(each.name, () => {
      const bars = (each.bars as Array<[string, number | null]>).map(([day, oi]) =>
        bar(day, { oi })
      )
      expect(previousOi(bars, each.session)).toBe(each.expect)
      expect(listedBefore(bars, each.session)).toBe(each.listed)
    })
})

describe('the change since the previous session', () => {
  for (const each of vectors.change)
    it(each.name, () => {
      const found = oiChange(each.now, each.previous)
      if (each.expect === null) expect(found).toBeNull()
      else {
        expect(found?.change).toBe(each.expect.change)
        expect(found?.percent).toBeCloseTo(each.expect.percent, 5)
      }
    })
})

describe('the 52-week high and low', () => {
  for (const each of vectors.year)
    it(each.name, () => {
      const total = each.runs.reduce((sum, run) => sum + run[2], 0)
      const bars: DailyBar[] = []
      let i = 0
      for (const [high, low, count] of each.runs)
        for (let n = 0; n < count; n += 1, i += 1)
          bars.push(bar(shiftDay(each.today, i - total), { high, low }))
      // A bar dated today is not part of the year before it.
      bars.push(bar(each.today, { high: 99_999, low: 1 }))
      const [high, low] = each.live as Array<number | null>
      expect(yearRange(yearBefore(bars, each.today), high, low)).toEqual(each.expect)
    })
})
