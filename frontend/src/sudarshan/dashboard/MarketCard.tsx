/**
 * "Market today" on the Dashboard (D24): what FIIs and DIIs did in the last published session, and
 * the way to the page with the rest. The whole card is the link. It asks for the cash figures only
 * (the server keeps them for the day, and the phone the last ones it was given), follows no price,
 * and without a figure it is still the way in, never an empty box or a zero.
 */
import { Activity, ChevronRight } from 'lucide-react'
import { Link } from 'react-router'
import { cn } from '@/lib/utils'
import type { CashDay } from '@/sudarshan/market/api'
import { useFlows } from '@/sudarshan/market/useFlows'
import { crore } from '@/sudarshan/market/words'
import { directionOf } from './format'
import { dayWords } from './marketPhase'
import { TREND_TEXT, TrendArrow } from './Trend'

function Net({ who, figure, withDay }: { who: string; figure: CashDay; withDay: boolean }) {
  const direction = directionOf(figure.net, 0)
  return (
    <span className="flex min-w-0 flex-col">
      <span className="text-[0.8125rem] font-semibold text-[color:var(--text-secondary)]">
        {who}
        {withDay && ` · ${dayWords(figure.day)}`}
      </span>
      <span
        className={cn(
          'inline-flex items-center gap-1 text-[0.9375rem] font-bold whitespace-nowrap',
          TREND_TEXT[direction]
        )}
      >
        <TrendArrow direction={direction} className="size-2" />
        {crore(figure.net)}
      </span>
    </span>
  )
}

export function MarketCard({ ready }: { ready: boolean }) {
  const figures = useFlows('cash', { ready }).data?.figures ?? null
  const sides = [
    { who: 'FII', figure: figures?.fii },
    { who: 'DII', figure: figures?.dii },
  ].flatMap(({ who, figure }) => (figure ? [{ who, figure }] : []))
  const days = new Set(sides.map(({ figure }) => figure.day))
  const one = days.size === 1 ? [...days][0] : null
  return (
    <Link
      to="/market"
      className="flex flex-col gap-1.5 rounded-[1.125rem] border bg-card px-4 py-3 shadow-[var(--shadow-card)] outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
    >
      <span className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-2 text-[0.9375rem] font-bold">
          <Activity aria-hidden="true" className="size-4 shrink-0" />
          Market today
        </span>
        <ChevronRight aria-hidden="true" className="size-4 shrink-0 text-primary" />
      </span>
      {sides.length > 0 ? (
        <>
          <span className="grid grid-cols-2 gap-x-3">
            {sides.map((side) => (
              <Net key={side.who} {...side} withDay={one === null} />
            ))}
          </span>
          <span className="text-xs font-medium text-[color:var(--text-secondary)]">
            {one ? `Cash, ${dayWords(one)}` : 'Cash'} · see what moves NIFTY
          </span>
        </>
      ) : (
        <span className="text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
          FII and DII figures, and what moves NIFTY
        </span>
      )}
    </Link>
  )
}
