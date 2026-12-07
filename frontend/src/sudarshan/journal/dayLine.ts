// SUDARSHAN N12.4 (M3.3, M16.6): the day's recorded P&L as a small line. Pure: what is drawn and
// what is said, from the journal's kept minutes (`day_curve`) and one last point that moves with
// the P&L card's own ticks. A minute with no row carries the one before it; a minute that is not
// complete had a price older than 60 s and is drawn as a gap, never as a zero.
import { paiseText } from './money'
import type { DayCurve, DayMark, DayPoint } from './types'

export const VIEW_W = 320
export const VIEW_H = 64
const PAD_X = 4
const PAD_Y = 6

export interface Tail {
  minute: number
  pnl_paise: number
}

/** A run of minutes with no price young enough: where it starts and how long it lasts. */
export interface Gap {
  from: number
  minutes: number
}

export interface DayDrawing {
  /** One `d` per unbroken run of the line. */
  paths: string[]
  /** The y of zero, when zero is inside what is drawn. */
  zeroY: number | null
  best: { x: number; y: number } | null
  worst: { x: number; y: number } | null
  last: { x: number; y: number } | null
  gaps: Gap[]
}

/** Minutes after midnight as 09:31. */
export const clockOf = (minute: number): string =>
  `${String(Math.floor(minute / 60)).padStart(2, '0')}:${String(minute % 60).padStart(2, '0')}`

/** An instant as its IST minute after midnight. */
export const minuteOf = (ms: number): number => {
  const ist = new Date(ms + 19_800_000)
  return ist.getUTCHours() * 60 + ist.getUTCMinutes()
}

/** The runs of incomplete minutes; one still open at the end lasts to `until`. */
export function gapsOf(points: DayPoint[], until: number): Gap[] {
  const out: Gap[] = []
  let from: number | null = null
  for (const point of points) {
    if (!point.complete && from === null) from = point.minute
    if (point.complete && from !== null) {
      out.push({ from, minutes: Math.max(point.minute - from, 1) })
      from = null
    }
  }
  if (from !== null) out.push({ from, minutes: Math.max(until - from, 1) })
  return out
}

/** What to draw: the line in runs, broken at every gap, the zero rule and the marks. */
export function drawingOf(curve: DayCurve, tail: Tail | null): DayDrawing {
  const kept = curve.points
  const runs: Tail[][] = []
  let run: Tail[] = []
  for (const point of kept) {
    if (point.complete) {
      run.push({ minute: point.minute, pnl_paise: point.pnl_paise })
    } else if (run.length) {
      // the figure stood where it was until the price went old: flat up to the gap, then a break
      run.push({ minute: point.minute, pnl_paise: run[run.length - 1].pnl_paise })
      runs.push(run)
      run = []
    }
  }
  const lastKept = kept[kept.length - 1]
  if (tail && (!lastKept || tail.minute >= lastKept.minute)) {
    if (run.length && run[run.length - 1].minute === tail.minute) run.pop()
    run.push(tail)
  }
  if (run.length) runs.push(run)
  const all = runs.flat()
  const until = Math.max(tail?.minute ?? 0, lastKept?.minute ?? 0)
  const gaps = gapsOf(kept, until)
  if (!all.length) return { paths: [], zeroY: null, best: null, worst: null, last: null, gaps }

  const marks = [curve.best, curve.worst].filter((mark): mark is DayMark => mark !== null)
  const values = [...all.map((p) => p.pnl_paise), ...marks.map((m) => m.pnl_paise), 0]
  const low = Math.min(...values)
  const high = Math.max(...values)
  const first = Math.min(all[0].minute, kept[0]?.minute ?? all[0].minute)
  const span = Math.max(until - first, 1)
  const x = (minute: number) =>
    PAD_X + ((Math.min(Math.max(minute, first), until) - first) / span) * (VIEW_W - 2 * PAD_X)
  const y = (paise: number) =>
    high === low ? VIEW_H / 2 : PAD_Y + ((high - paise) / (high - low)) * (VIEW_H - 2 * PAD_Y)
  const round = (n: number) => Math.round(n * 10) / 10
  const paths = runs.map((points) =>
    points.length === 1
      ? `M${round(x(points[0].minute) - 1)} ${round(y(points[0].pnl_paise))}h2`
      : points
          .map((p, i) => `${i ? 'L' : 'M'}${round(x(p.minute))} ${round(y(p.pnl_paise))}`)
          .join('')
  )
  const at = (mark: DayMark | null) =>
    mark ? { x: round(x(minuteOf(mark.at_ms))), y: round(y(mark.pnl_paise)) } : null
  const end = all[all.length - 1]
  return {
    paths,
    zeroY: low < 0 && high > 0 ? round(y(0)) : null,
    best: at(curve.best),
    worst: at(curve.worst),
    last: { x: round(x(end.minute)), y: round(y(end.pnl_paise)) },
    gaps,
  }
}

/** "Best +₹4,200.00 at 10:42" and "worst −₹1,150.00 at 09:31", each whole so a wrap never splits one. */
export function extremeWords(curve: DayCurve): { best: string; worst: string } | null {
  if (!curve.best || !curve.worst) return null
  return {
    best: `Best ${paiseText(curve.best.pnl_paise)} at ${clockOf(minuteOf(curve.best.at_ms))}`,
    worst: `worst ${paiseText(curve.worst.pnl_paise)} at ${clockOf(minuteOf(curve.worst.at_ms))}`,
  }
}

/** "No price for 3 minutes from 10:05": the longest gap of the day, or null. */
export function gapWords(gaps: Gap[]): string | null {
  if (!gaps.length) return null
  const longest = gaps.reduce((a, b) => (b.minutes > a.minutes ? b : a))
  const n = longest.minutes
  return `No price for ${n} ${n === 1 ? 'minute' : 'minutes'} from ${clockOf(longest.from)}`
}

/** What a screen reader hears in place of the picture. */
export function spokenLine(curve: DayCurve, tail: Tail | null): string {
  const words = extremeWords(curve)
  const now = tail ? `now ${paiseText(tail.pnl_paise)}` : null
  return ["Today's P&L from your fills", now, words?.best.replace('Best', 'best'), words?.worst]
    .filter(Boolean)
    .join(', ')
}
