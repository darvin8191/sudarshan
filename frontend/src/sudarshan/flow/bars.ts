// SUDARSHAN M4.19 (D17): what the page works out from the service's minutes, with no I/O and no
// chart: bars of 3, 5 and 15 minutes, wider rows, deltas and the day's sums. A row of a minute holds
// the prices from `row` heights up to, not including, `row + 1` heights, so rows join into wider ones
// exactly. The hand-worked cases are `sudarshan/flow/tests/vectors/sums.json`.
import type { Cell, Minute } from './types'

export const TIMEFRAMES = [1, 3, 5, 15] as const
export type Timeframe = (typeof TIMEFRAMES)[number]

/** How many of the service's rows may be joined into one: 5 points become 10, 15, 20, 25, 50. */
export const WIDTHS = [1, 2, 3, 4, 5, 10, 20, 50, 100] as const

export interface FlowBar {
  /** Its start, epoch seconds. */
  time: number
  open: number
  high: number
  low: number
  close: number
  /** Traded in it, side not known. */
  unjudged: number
  /** Its rows from the lowest, each [the row's number, sold, bought]. */
  cells: Cell[]
  sold: number
  bought: number
  /** Bought less sold. */
  delta: number
}

/** Rows joined by `width`, from the lowest. */
export function widen(cells: readonly Cell[], width: number): Cell[] {
  const rows = new Map<number, [number, number]>()
  for (const [row, sold, bought] of cells) {
    const at = Math.floor(row / width)
    const held = rows.get(at)
    if (held) {
      held[0] += sold
      held[1] += bought
    } else rows.set(at, [sold, bought])
  }
  return [...rows.entries()]
    .sort((a, b) => a[0] - b[0])
    .map(([row, [sold, bought]]) => [row, sold, bought] as const)
}

/** The minutes (from the oldest) as bars of `minutes` each, their rows joined by `width`. */
export function sumBars(all: readonly Minute[], minutes: number, width = 1): FlowBar[] {
  const span = minutes * 60
  const bars: FlowBar[] = []
  let parts: Cell[] = []
  const finish = () => {
    const bar = bars[bars.length - 1]
    if (!bar) return
    bar.cells = widen(parts, width)
    for (const [, sold, bought] of bar.cells) {
      bar.sold += sold
      bar.bought += bought
    }
    bar.delta = bar.bought - bar.sold
  }
  for (const [start, open, high, low, close, unjudged, cells] of all) {
    const time = start - (start % span)
    const bar = bars[bars.length - 1]
    if (bar && bar.time === time) {
      bar.high = Math.max(bar.high, high)
      bar.low = Math.min(bar.low, low)
      bar.close = close
      bar.unjudged += unjudged
      parts.push(...cells)
      continue
    }
    finish()
    parts = [...cells]
    bars.push({ time, open, high, low, close, unjudged, cells: [], sold: 0, bought: 0, delta: 0 })
  }
  finish()
  return bars
}

export interface DaySum {
  sold: number
  bought: number
  delta: number
  unjudged: number
}

/** The day's judged volume by side, and what could not be judged. */
export function sumOf(bars: readonly FlowBar[]): DaySum {
  const sum: DaySum = { sold: 0, bought: 0, delta: 0, unjudged: 0 }
  for (const bar of bars) {
    sum.sold += bar.sold
    sum.bought += bar.bought
    sum.delta += bar.delta
    sum.unjudged += bar.unjudged
  }
  return sum
}

/** Every row from the lowest to the highest traded one, the ones nobody traded in at 0. */
export function filled(cells: readonly Cell[]): Cell[] {
  if (cells.length === 0) return []
  const by = new Map(cells.map((cell) => [cell[0], cell]))
  const from = cells[0][0]
  const to = cells[cells.length - 1][0]
  // A price far from the rest (one wrong print) would ask for thousands of empty rows.
  if (to - from > 400) return [...cells]
  return Array.from({ length: to - from + 1 }, (_, i) => by.get(from + i) ?? [from + i, 0, 0])
}

/** The middle of a row in rupees, over the prices that can trade in it. */
export function rowMiddle(row: number, height: number, tick: number): number {
  return row * height + Math.max(0, height - tick) / 2
}

/** The highest less the lowest price of the bars from index `from` to `to`; null when there are none. */
export function rangeOf(bars: readonly FlowBar[], from: number, to: number): number | null {
  const some = bars.slice(Math.max(0, from), Math.max(0, to + 1))
  if (some.length === 0) return null
  return Math.max(...some.map((bar) => bar.high)) - Math.min(...some.map((bar) => bar.low))
}

/**
 * How wide the rows are drawn unless the owner picked a width: the narrowest whose figures can be read,
 * with at most `most` rows over the price range in sight. The width before is kept while it still fits
 * and is not over twice as wide as it must be, so the rows do not change with every trade.
 */
export function fittingWidth(
  range: number,
  height: number,
  most: number,
  before: number | null = null
): number {
  const fits = (width: number) => range / (height * width) + 1 <= most
  const need = WIDTHS.find(fits) ?? WIDTHS[WIDTHS.length - 1]
  return before !== null && before >= need && before <= need * 2 ? before : need
}
