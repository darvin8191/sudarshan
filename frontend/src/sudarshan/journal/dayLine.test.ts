import { describe, expect, it } from 'vitest'
import { clockOf, drawingOf, extremeWords, gapsOf, gapWords, minuteOf, spokenLine } from './dayLine'
import type { DayCurve } from './types'

const IST_0931 = Date.UTC(2026, 11, 7, 4, 1, 0) // 09:31 IST
const IST_1042 = Date.UTC(2026, 11, 7, 5, 12, 30)

const curve = (over: Partial<DayCurve> = {}): DayCurve => ({
  day: 20261207,
  points: [
    { minute: 571, pnl_paise: -115_000, complete: true },
    { minute: 600, pnl_paise: 100_000, complete: true },
    { minute: 642, pnl_paise: 420_000, complete: true },
  ],
  best: { pnl_paise: 420_000, at_ms: IST_1042 },
  worst: { pnl_paise: -115_000, at_ms: IST_0931 },
  now: null,
  ...over,
})

describe('dayLine', () => {
  it('reads an instant as its IST minute and a minute as a clock', () => {
    expect(minuteOf(IST_0931)).toBe(9 * 60 + 31)
    expect(clockOf(571)).toBe('09:31')
  })

  it('says the best and the worst with sign, rupees and time', () => {
    expect(extremeWords(curve())).toEqual({
      best: 'Best +₹4,200.00 at 10:42',
      worst: 'worst −₹1,150.00 at 09:31',
    })
    expect(extremeWords(curve({ best: null }))).toBeNull()
  })

  it('draws one unbroken run, a zero rule between a loss and a profit, and the marks', () => {
    const drawing = drawingOf(curve(), null)
    expect(drawing.paths).toHaveLength(1)
    expect(drawing.zeroY).not.toBeNull()
    // the worst is the lowest point drawn, the best the highest
    expect(drawing.worst?.y).toBeGreaterThan(drawing.best?.y ?? 0)
    expect(drawing.gaps).toEqual([])
  })

  it('draws an incomplete minute as a gap, never as a zero', () => {
    const points = [
      { minute: 600, pnl_paise: 100_000, complete: true },
      { minute: 605, pnl_paise: 100_000, complete: false },
      { minute: 608, pnl_paise: 90_000, complete: true },
    ]
    const drawing = drawingOf(curve({ points, best: null, worst: null }), null)
    expect(drawing.paths).toHaveLength(2) // the line breaks: nothing joins 10:00 to 10:08
    // flat from 10:00 to where the price went old, then nothing until 10:08
    expect(drawing.paths[0]).toMatch(/^M4 (\S+)L\S+ \1$/)
    expect(drawing.gaps).toEqual([{ from: 605, minutes: 3 }])
    expect(gapWords(drawing.gaps)).toBe('No price for 3 minutes from 10:05')
    expect(drawing.zeroY).toBeNull() // every figure is above zero: no zero is drawn in
  })

  it('counts a gap still open up to now, and one minute as "1 minute"', () => {
    const points = [{ minute: 605, pnl_paise: 1, complete: false }]
    expect(gapsOf(points, 606)).toEqual([{ from: 605, minutes: 1 }])
    expect(gapWords([{ from: 605, minutes: 1 }])).toBe('No price for 1 minute from 10:05')
    expect(gapWords([])).toBeNull()
  })

  it('ends the line at the live point, replacing a kept point of the same minute', () => {
    const still = drawingOf(curve(), { minute: 642, pnl_paise: 420_000 })
    const moved = drawingOf(curve(), { minute: 650, pnl_paise: 300_000 })
    expect(moved.last?.x).toBeGreaterThanOrEqual(still.last?.x ?? 0)
    expect(moved.last?.y).toBeGreaterThan(still.last?.y ?? 0) // lower on screen: it fell
    expect(moved.paths[0]).not.toBe(still.paths[0])
  })

  it('has words for a screen reader in place of the picture', () => {
    expect(spokenLine(curve(), { minute: 650, pnl_paise: 300_000 })).toBe(
      "Today's P&L from your fills, now +₹3,000.00, best +₹4,200.00 at 10:42, worst −₹1,150.00 at 09:31"
    )
  })

  it('draws nothing from nothing', () => {
    const drawing = drawingOf(curve({ points: [], best: null, worst: null }), null)
    expect(drawing.paths).toEqual([])
    expect(drawing.last).toBeNull()
  })
})
