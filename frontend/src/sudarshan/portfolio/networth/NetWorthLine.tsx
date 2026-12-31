// SUDARSHAN M7.41: the net worth at the close of each trading day, as a line. A day on which a part
// had no closing figure is an open gap in it, never a lower point; the days' places stay, so the
// gap is as wide as what is missing. The last point is the figure on the screen now. Not real-time
// but for that point, and it says so.
import { cn } from '@/lib/utils'
import { dayText, rupeesText } from '../tab/format'
import type { Day, NetWorthLine as Line, Paise } from '../types'

const W = 320
const H = 132
const PAD = 8

export const NO_LINE =
  'The line starts with the first closing record that has every part: your Upstox shares, cash and any mutual funds there, and a closing price for each holding in the tabs.'

type Point = { at: number; day: Day; paise: Paise }

/** The runs of days with a figure: a gap ends one and the next begins after it. */
export function runsOf(points: Line['points']): Point[][] {
  const runs: Point[][] = []
  let open = false
  points.forEach(([day, paise], at) => {
    if (paise === null) {
      open = false
      return
    }
    if (!open) runs.push([])
    open = true
    runs[runs.length - 1].push({ at, day, paise })
  })
  return runs
}

export function NetWorthLine({
  points,
  today,
  nowPaise,
  typed = false,
  className,
}: {
  points: Line['points']
  today: Day
  /** The figure now; null when a part of it is missing, and today then has no point. */
  nowPaise: Paise | null
  /** Something here is worth what the owner typed: before his first value it is at its cost. */
  typed?: boolean
  className?: string
}) {
  const kept = points.filter(([day]) => day !== today || nowPaise === null)
  const all: Line['points'] = nowPaise === null ? kept : [...kept, [today, nowPaise]]
  const runs = runsOf(points.length > 0 ? all : [])
  const known = runs.flat()
  const gaps = all.length - known.length
  if (known.length < 2) {
    return <p className="text-sm text-[color:var(--text-secondary)]">{NO_LINE}</p>
  }
  const values = known.map((point) => point.paise)
  const low = Math.min(...values)
  const high = Math.max(...values)
  const x = (at: number) => PAD + (at * (W - 2 * PAD)) / Math.max(1, all.length - 1)
  const y = (paise: number) => H - PAD - ((paise - low) / (high - low || 1)) * (H - 2 * PAD)
  const first = known[0]
  const last = known[known.length - 1]
  const lowest = known.find((point) => point.paise === low) as Point
  const highest = known.find((point) => point.paise === high) as Point
  return (
    <figure className={cn('flex flex-col gap-2', className)}>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`Net worth from ${dayText(first.day)}, ${rupeesText(first.paise)}, to ${dayText(last.day)}, ${rupeesText(last.paise)}.${gaps > 0 ? ` ${gaps} days without a full record are left open.` : ''}`}
        className="mx-auto h-auto w-full max-w-[36rem]"
      >
        <line x1={PAD} x2={W - PAD} y1={H - 1} y2={H - 1} stroke="var(--divider)" strokeWidth="1" />
        {runs.map((run) =>
          run.length === 1 ? (
            <circle
              key={run[0].day}
              cx={x(run[0].at)}
              cy={y(run[0].paise)}
              r="2.5"
              fill="var(--brand)"
            />
          ) : (
            <polyline
              key={run[0].day}
              points={run.map((point) => `${x(point.at)},${y(point.paise)}`).join(' ')}
              fill="none"
              stroke="var(--brand)"
              strokeWidth="2.5"
              strokeLinejoin="round"
            />
          )
        )}
      </svg>
      <figcaption className="flex flex-col gap-0.5 text-xs font-medium text-[color:var(--text-secondary)]">
        <span>
          {dayText(first.day)} to {dayText(last.day)}, at each day’s close
          {nowPaise !== null && '; the last point is now'}
        </span>
        <span>
          Highest {rupeesText(highest.paise)} on {dayText(highest.day)}
        </span>
        <span>
          Lowest {rupeesText(lowest.paise)} on {dayText(lowest.day)}
        </span>
        {gaps > 0 && (
          <span>
            {gaps} day{gaps === 1 ? '' : 's'} without a full record {gaps === 1 ? 'is' : 'are'} left
            open in the line.
          </span>
        )}
        {typed && (
          <span>What you value yourself is at its cost until the day of your first value.</span>
        )}
        <span>Money you add or take out moves the line too.</span>
      </figcaption>
    </figure>
  )
}
