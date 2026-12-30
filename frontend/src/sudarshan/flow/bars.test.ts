import { cumulativeDelta, diagonalImbalances } from 'openalgo-charts/profile'
import { describe, expect, it } from 'vitest'
import vectors from '../../../../sudarshan/flow/tests/vectors/sums.json'
import {
  filled,
  fittingWidth,
  rangeOf,
  rowMiddle,
  sumBars,
  summing,
  sumOf,
  WIDTHS,
  widen,
} from './bars'
import { axisWords, cumulative, footprintBars, gapBars, imbalanceFloor } from './flowChart'
import { IMBALANCE_RATIO } from './room'
import type { Cell, Minute } from './types'

/** "09:15" on the vectors' day, as the wire's epoch seconds. */
const at = (clock: string) => Date.parse(`${vectors.day}T${clock}:00+05:30`) / 1000
const minutesOf = (from: unknown) =>
  (from as Array<[string, ...unknown[]]>).map(([start, ...rest]) => [
    at(start),
    ...rest,
  ]) as unknown as Minute[]

describe('the hand-worked sums', () => {
  it.each(vectors.cases.map((each) => [each.name, each] as const))('%s', (_name, each) => {
    const bars = sumBars(minutesOf(each.from), each.minutes, each.width)
    const cvd = cumulative(bars)
    expect(
      bars.map((bar, i) => ({
        time: bar.time,
        ohlc: [bar.open, bar.high, bar.low, bar.close],
        unjudged: bar.unjudged,
        cells: bar.cells.map((cell) => [...cell]),
        sold: bar.sold,
        bought: bar.bought,
        delta: bar.delta,
        cvd: cvd[i],
      }))
    ).toEqual(each.bars.map(({ m, most: _most, ...want }) => ({ time: at(m), ...want })))
  })

  it("the counted minutes sum as any others: the service's form is the page's", () => {
    const [bar] = sumBars(minutesOf(vectors.counted.minutes), 3)
    expect([bar.sold, bar.bought, bar.unjudged]).toEqual([130, 520, 260])
    expect([bar.open, bar.high, bar.low, bar.close]).toEqual([24000.5, 24006, 23998, 24005])
  })

  it("the chart library's own sums of the same bars agree", () => {
    for (const each of vectors.cases) {
      const bars = sumBars(minutesOf(each.from), each.minutes, each.width)
      const drawn = footprintBars(bars, vectors.row * each.width, vectors.tick)
      expect(cumulativeDelta(drawn)).toEqual(cumulative(bars))
    }
  })

  it("the imbalances are the library's, on rows that stand between whole heights", () => {
    const { cells, floor, found } = vectors.imbalances
    const height = vectors.row
    const drawn = (cells as unknown as Cell[]).map(([row, sold, bought]) => ({
      price: rowMiddle(row, height, vectors.tick),
      bidVol: sold,
      askVol: bought,
    }))
    const marks = diagonalImbalances(drawn, IMBALANCE_RATIO, height, floor)
    expect(marks.map((each) => [Math.floor(each.price / height), each.side]).sort()).toEqual(found)
  })
})

describe('a sum that goes on', () => {
  it('works out again only the bars whose minutes changed, and says the same as a fresh one', () => {
    const minutes = minutesOf(vectors.cases[0].from)
    const inThrees = summing(3)
    const first = inThrees(minutes)
    const moved: Minute = [minutes[3][0], 23999, 24001, 23996, 23997, 0, [[4799, 200, 130]]]
    const next: Minute = [minutes[3][0] + 60, 23997, 23998, 23997, 23998, 0, [[4799, 0, 65]]]
    const second = inThrees([...minutes.slice(0, 3), moved, next])
    expect(second[0]).toBe(first[0])
    expect(second[1]).not.toBe(first[1])
    expect(second).toEqual(sumBars([...minutes.slice(0, 3), moved, next], 3))
    // A minute read again after a hole changes the bar in the middle, however late it comes.
    const third = inThrees([
      minutes[0],
      [...minutes[1]] as unknown as Minute,
      minutes[2],
      moved,
      next,
    ])
    expect(third[0]).not.toBe(second[0])
    expect(third).toEqual(second)
    expect(inThrees([])).toEqual([])
  })
})

describe('rows', () => {
  it('join without a volume lost, whatever the width', () => {
    const cells: Cell[] = Array.from({ length: 40 }, (_, i) => [5000 + i, i * 7, i * 3])
    for (const width of WIDTHS) {
      const joined = widen(cells, width)
      expect(joined.reduce((sum, [, sold]) => sum + sold, 0)).toBe(7 * 780)
      expect(joined.reduce((sum, [, , bought]) => sum + bought, 0)).toBe(3 * 780)
      expect(joined.map(([row]) => row)).toEqual(
        [...joined.map(([row]) => row)].sort((a, b) => a - b)
      )
    }
  })

  it('that nobody traded in are there at 0, except across a wrong print', () => {
    expect(filled([])).toEqual([])
    const cells: Cell[] = [
      [10, 5, 0],
      [13, 0, 5],
    ]
    expect(filled(cells)).toEqual([
      [10, 5, 0],
      [11, 0, 0],
      [12, 0, 0],
      [13, 0, 5],
    ])
    expect(
      filled([
        [10, 5, 0],
        [9000, 0, 5],
      ])
    ).toHaveLength(2)
  })

  it('stand at the middle of the prices that can trade in them', () => {
    expect(rowMiddle(4800, 5, 0.1)).toBeCloseTo(24002.45) // 24,000.0 to 24,004.9
    expect(rowMiddle(250, 0.05, 0.05)).toBeCloseTo(12.5) // one price a row
  })

  it('are as wide as the figures need, and do not change with every trade', () => {
    expect(fittingWidth(40, 5, 18)).toBe(1) // 9 rows
    expect(fittingWidth(160, 5, 18)).toBe(2) // 33 rows would not fit, 17 do
    expect(fittingWidth(160, 5, 18, 3)).toBe(3) // still fits, not over twice as wide
    expect(fittingWidth(160, 5, 18, 1)).toBe(2)
    expect(fittingWidth(40, 5, 18, 5)).toBe(1) // far wider than it must be
    expect(fittingWidth(1e9, 5, 18)).toBe(WIDTHS[WIDTHS.length - 1])
  })
})

describe('a day', () => {
  const minutes = minutesOf(vectors.cases[0].from)
  const bars = sumBars(minutes, 1)

  it('adds up by side, and keeps what was not judged apart', () => {
    expect(sumOf(bars)).toEqual({ sold: 1235, bought: 1365, delta: 130, unjudged: 65 })
    expect(sumOf([])).toEqual({ sold: 0, bought: 0, delta: 0, unjudged: 0 })
  })

  it('has the price range of the bars in sight, none beside them', () => {
    expect(rangeOf(bars, 0, 1)).toBeCloseTo(9)
    expect(rangeOf(bars, -3, 99)).toBeCloseTo(11)
    expect(rangeOf(bars, 7, 9)).toBeNull()
    expect(rangeOf([], 0, 3)).toBeNull()
  })

  it('calls nothing small an imbalance: at least an average cell of these bars', () => {
    const own: Cell[] = [
      [1, 100, 0],
      [2, 0, 300],
    ]
    expect(imbalanceFloor([{ ...bars[0], cells: own }])).toBe(200)
    expect(imbalanceFloor([])).toBe(0)
  })

  it('marks a stretch that was not seen at the bar that ends it, else at the first after it', () => {
    const times = [at('09:15'), at('09:18'), at('09:30')]
    const gap = (from: string, to: string) => ({
      from_ms: at(from) * 1000,
      to_ms: at(to) * 1000,
      volume: 1,
      why: 'feed' as const,
    })
    expect(gapBars([gap('09:16', '09:19')], times, 180)).toEqual([at('09:18')])
    expect(gapBars([gap('09:20', '09:25')], times, 180)).toEqual([at('09:30')])
    expect(gapBars([gap('09:40', '09:41')], times, 180)).toEqual([])
  })
})

it('the lower axes say a figure with its sign, short where it is long', () => {
  expect(axisWords(0)).toBe('0')
  expect(axisWords(96_135)).toBe('+96,135')
  expect(axisWords(-310)).toBe('−310')
  expect(axisWords(-151_385)).toBe('−1.5L')
})
