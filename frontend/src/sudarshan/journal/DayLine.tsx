// SUDARSHAN N12.4 (M3.3, M16.6): the day's recorded P&L under the dashboard card's total. The
// journal keeps the path by the minute on the server, so it is there when the phone is opened at
// noon. The kept minutes are a record, read once and again after an order event, a reconnect, a
// return to the page and the journal's usual re-sync; the line's last point is the journal's own
// last figure moved by what the card's total has moved since that read, so its end moves with
// every tick and nothing is asked of the server for it. Drawn in ink: the best and the worst
// are named in words with their signs and times, never told by colour alone.
import { useCallback, useEffect, useRef, useState } from 'react'
import { journalCall } from './api'
import {
  clockOf,
  drawingOf,
  extremeWords,
  gapWords,
  minuteOf,
  spokenLine,
  type Tail,
  VIEW_H,
  VIEW_W,
} from './dayLine'
import { PAISE_PER_RUPEE, type DayCurve } from './types'
import { useJournalSync } from './useJournalSync'

interface DayLineProps {
  /** The card's own total now, in rupees: Upstox's figure moved by ticks. */
  cardPnl: number
  /** Ticks are arriving for the card's positions: only then does the last point move. */
  ticking: boolean
  /** The instant the card last heard a tick or a read (the last point's minute). */
  at: number
  marketOpen?: () => boolean | null
}

interface Kept {
  curve: DayCurve
  /** The card's total at the read: what the last point's move is measured from. */
  cardPnl: number
}

export function DayLine({ cardPnl, ticking, at, marketOpen }: DayLineProps) {
  const [kept, setKept] = useState<Kept | null>(null)
  const card = useRef(cardPnl)
  useEffect(() => {
    card.current = cardPnl
  })
  const read = useCallback(async () => {
    try {
      const answer = await journalCall('day_curve')
      setKept(answer.enabled ? { curve: answer.data, cardPnl: card.current } : null)
    } catch {
      // quiet: the card's own figures stand without the line, and the next read tries again
    }
  }, [])
  useJournalSync(read, { marketOpen })
  useEffect(() => {
    void read()
  }, [read])

  const curve = kept?.curve
  if (!curve || (!curve.points.length && !curve.now)) return null
  const now = curve.now
  const moved = ticking && now?.fresh ? Math.round((cardPnl - kept.cardPnl) * PAISE_PER_RUPEE) : 0
  const tail: Tail | null = now?.fresh
    ? { minute: Math.max(minuteOf(at), minuteOf(now.at_ms)), pnl_paise: now.pnl_paise + moved }
    : null
  const drawing = drawingOf(curve, tail)
  const extremes = extremeWords(curve)
  const gap = gapWords(drawing.gaps)
  const waiting = now && !now.fresh ? now.waiting : 0

  return (
    <div className="mt-1 flex flex-col gap-1" data-testid="day-line">
      {drawing.paths.length > 0 && (
        <svg
          viewBox={`0 0 ${VIEW_W} ${VIEW_H}`}
          preserveAspectRatio="none"
          role="img"
          aria-label={spokenLine(curve, tail)}
          className="h-16 w-full text-foreground"
        >
          {drawing.zeroY !== null && (
            <line
              x1="0"
              x2={VIEW_W}
              y1={drawing.zeroY}
              y2={drawing.zeroY}
              stroke="var(--border-strong)"
              strokeWidth="1"
              strokeDasharray="3 3"
              vectorEffect="non-scaling-stroke"
            />
          )}
          {drawing.paths.map((d) => (
            <path
              key={d}
              d={d}
              fill="none"
              stroke="currentColor"
              strokeWidth="1.75"
              strokeLinejoin="round"
              strokeLinecap="round"
              vectorEffect="non-scaling-stroke"
            />
          ))}
          {drawing.best && (
            <circle
              data-mark="best"
              cx={drawing.best.x}
              cy={drawing.best.y}
              r="3"
              fill="var(--up)"
            />
          )}
          {drawing.worst && (
            <rect
              data-mark="worst"
              x={drawing.worst.x - 3}
              y={drawing.worst.y - 3}
              width="6"
              height="6"
              fill="var(--down)"
            />
          )}
          {drawing.last && tail && (
            <circle
              data-mark="now"
              cx={drawing.last.x}
              cy={drawing.last.y}
              r="2.5"
              fill="var(--surface-card)"
              stroke="currentColor"
              strokeWidth="1.5"
            />
          )}
        </svg>
      )}
      {extremes && (
        <p className="flex flex-wrap gap-x-1.5 text-[0.78125rem] font-medium text-muted-foreground">
          <span className="whitespace-nowrap">{extremes.best}</span>
          <span aria-hidden="true">·</span>
          <span className="whitespace-nowrap">{extremes.worst}</span>
        </p>
      )}
      {waiting > 0 && (
        <p className="text-[0.75rem] font-medium text-[color:var(--warning-text)]">
          Waiting for a price on {waiting} open {waiting === 1 ? 'position' : 'positions'}
          {now ? `, so the line stops at ${clockOf(minuteOf(now.at_ms))}` : ''}.
        </p>
      )}
      {gap && <p className="text-[0.75rem] font-medium text-[color:var(--text-tertiary)]">{gap}</p>}
      {now?.approximate && (
        <p className="text-[0.75rem] font-medium text-[color:var(--text-tertiary)]">
          Approximate: a position carried from an earlier day is measured from its entry price.
        </p>
      )}
      <p className="text-[0.75rem] font-medium text-[color:var(--text-tertiary)]">
        From your fills, before charges. Upstox&apos;s own figure is the total above.
      </p>
    </div>
  )
}
