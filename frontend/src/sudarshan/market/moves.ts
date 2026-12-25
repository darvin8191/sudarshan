/**
 * What moves an index, and how many of its shares are up (D24): plain functions of the shares'
 * changes, the index's own move and the weights NSE's index company last published.
 *
 * A share's part in points = its weight x its change in per cent x the index's previous close.
 * The weights are of one day and drift with prices until the next ones are typed, so a part is
 * close, not exact; the rest of the index ("the other N shares") is the index's own move less the
 * parts shown, so what is on the screen adds up to the index's move, to the last figure shown.
 */
export interface Weight {
  symbol: string
  weight: number
}

/** One share as the page follows it: its change on the previous close, null while not known. */
export interface ShareChange {
  symbol: string
  percent: number | null
}

/** The index's own move: its level and the close it is measured from. */
export interface IndexMove {
  level: number
  base: number
}

export interface Part {
  symbol: string
  points: number
}

/** How many shares each side lists: the rest are among "the other N shares". */
export const PER_SIDE = 5

export interface Parts {
  /** The biggest first, each more than 0.0 in the figures shown. */
  up: Part[]
  down: Part[]
  /** Every share not listed: the smaller parts, and those without a weight or a price. */
  others: { count: number; points: number }
  /** The index's move, as shown: the parts and the others add up to it. */
  total: number
}

/** To one place, a half away from zero on both sides, as the figures are written (`formatPoints`). */
const tenth = (value: number) => (Math.sign(value) * Math.round(Math.abs(value) * 10)) / 10

export function indexParts(
  weights: readonly Weight[],
  shares: readonly ShareChange[],
  index: IndexMove
): Parts {
  const changes = new Map(shares.map((share) => [share.symbol, share.percent]))
  const parts = weights.flatMap(({ symbol, weight }) => {
    const percent = changes.get(symbol)
    if (percent === undefined || percent === null) return []
    const points = tenth((weight * percent * index.base) / 10_000)
    return points === 0 ? [] : [{ symbol, points }]
  })
  const up = parts.filter((part) => part.points > 0).sort((a, b) => b.points - a.points)
  const down = parts.filter((part) => part.points < 0).sort((a, b) => a.points - b.points)
  const listed = [...up.splice(0, PER_SIDE), ...down.splice(0, PER_SIDE)]
  const total = tenth(index.level - index.base)
  const shown = listed.reduce((sum, part) => sum + part.points, 0)
  return {
    up: listed.filter((part) => part.points > 0),
    down: listed.filter((part) => part.points < 0),
    others: { count: shares.length - listed.length, points: tenth(total - shown) },
    total,
  }
}

export interface Breadth {
  up: number
  down: number
  same: number
  /** Shares whose change is not known; they are in none of the three. */
  unknown: string[]
}

export function breadthOf(shares: readonly ShareChange[]): Breadth {
  const out: Breadth = { up: 0, down: 0, same: 0, unknown: [] }
  for (const { symbol, percent } of shares) {
    if (percent === null) out.unknown.push(symbol)
    else if (percent > 0) out.up += 1
    else if (percent < 0) out.down += 1
    else out.same += 1
  }
  return out
}
