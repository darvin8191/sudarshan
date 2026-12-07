/**
 * The payoff's line (M11.7, N11.2): the result at expiry across the underlying's prices, the line
 * for today beside it when it can be drawn, where the underlying is now and the break-evens. An
 * SVG, no chart engine. Profit and loss are told apart by the side of the zero line, a hatch under
 * the loss and the words at the axis, never by colour alone. A finger on it (or the arrow keys)
 * reads one price and its result; the surface takes the finger, so reading never scrolls the page.
 */
import { useEffect, useId, useRef, useState } from 'react'
import { cn } from '@/lib/utils'
import { directionOf, formatPrice, formatRupees } from '@/sudarshan/dashboard/format'
import { TREND_TEXT } from '@/sudarshan/dashboard/Trend'
import { holdTouchMoves } from '@/sudarshan/touchHold'
import { type PayoffSummary, resultAt, STEPS } from './payoff'

const AXIS = 'absolute text-[0.6875rem] font-semibold text-[color:var(--text-secondary)]'

function Money({ value }: { value: number }) {
  return (
    <span className={cn('font-bold', TREND_TEXT[directionOf(value)])}>
      {formatRupees(value, { signed: true })}
    </span>
  )
}

export function PayoffChart({
  summary,
  spot,
  dimToday,
}: {
  summary: PayoffSummary
  spot: number
  /** A leg has gone quiet: the line for today is drawn grey. */
  dimToday: boolean
}) {
  const id = useId()
  const surface = useRef<HTMLDivElement>(null)
  const [read, setRead] = useState<number | null>(null)
  const [lo, hi] = summary.range
  const { points } = summary
  useEffect(() => (surface.current ? holdTouchMoves(surface.current) : undefined), [])

  const values = points.flatMap((point) =>
    point.today === null ? [point.expiry] : [point.expiry, point.today]
  )
  const top = Math.max(0, ...values)
  const bottom = Math.min(0, ...values)
  const room = (top - bottom || 1) * 0.1
  const x = (price: number) => ((price - lo) / (hi - lo || 1)) * 100
  const y = (value: number) => ((top + room - value) / (top - bottom + 2 * room)) * 100
  const path = (of: (point: (typeof points)[number]) => number) =>
    points
      .map((point, i) => `${i ? 'L' : 'M'}${x(point.price).toFixed(2)} ${y(of(point)).toFixed(2)}`)
      .join('')
  const expiryLine = path((point) => point.expiry)
  const first = points[0]
  const last = points[points.length - 1]
  const area =
    first && last
      ? `${expiryLine}L${x(last.price).toFixed(2)} ${y(0).toFixed(2)}L${x(first.price).toFixed(2)} ${y(0).toFixed(2)}Z`
      : ''
  const zero = y(0)

  const at = read !== null ? Math.min(hi, Math.max(lo, read)) : null
  const reading = at !== null ? resultAt(points, at) : null
  const fromPointer = (clientX: number) => {
    const box = surface.current?.getBoundingClientRect()
    if (!box || box.width <= 0) return
    setRead(lo + Math.min(1, Math.max(0, (clientX - box.left) / box.width)) * (hi - lo))
  }
  const step = (hi - lo) / STEPS
  const words =
    at !== null && reading
      ? `At ${formatPrice(at)}: ${formatRupees(reading.expiry, { signed: true })} at expiry${
          reading.today !== null ? `, ${formatRupees(reading.today, { signed: true })} today` : ''
        }`
      : `Underlying at ${formatPrice(spot)}`
  const apart =
    summary.breakevens.length === 2 && x(summary.breakevens[1]) - x(summary.breakevens[0]) < 24

  return (
    <figure className="flex flex-col gap-1">
      <div
        ref={surface}
        data-payoff-chart="true"
        role="slider"
        tabIndex={0}
        aria-label="Read the payoff at a price"
        aria-valuemin={Math.round(lo)}
        aria-valuemax={Math.round(hi)}
        aria-valuenow={Math.round(at ?? spot)}
        aria-valuetext={words}
        onPointerDown={(event) => fromPointer(event.clientX)}
        onPointerMove={(event) => {
          if (event.pointerType === 'mouse' && event.buttons === 0) return
          fromPointer(event.clientX)
        }}
        onKeyDown={(event) => {
          const from = at ?? spot
          if (event.key === 'ArrowLeft') setRead(Math.max(lo, from - step))
          else if (event.key === 'ArrowRight') setRead(Math.min(hi, from + step))
          else if (event.key === 'Escape' || event.key === 'Home') setRead(null)
          else return
          event.preventDefault()
        }}
        className="relative h-52 touch-none overflow-hidden rounded-[0.875rem] border border-[color:var(--border-subtle)] bg-card outline-none select-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <svg
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          aria-hidden="true"
          focusable="false"
          className="absolute inset-0 size-full"
        >
          <defs>
            <pattern id={`${id}-hatch`} width="3" height="3" patternUnits="userSpaceOnUse">
              <path
                d="M0 3 3 0"
                stroke="var(--down)"
                strokeWidth="0.5"
                vectorEffect="non-scaling-stroke"
              />
            </pattern>
            <clipPath id={`${id}-up`}>
              <rect x="0" y="0" width="100" height={zero} />
            </clipPath>
            <clipPath id={`${id}-down`}>
              <rect x="0" y={zero} width="100" height={100 - zero} />
            </clipPath>
          </defs>
          <path d={area} fill="var(--up-tint)" clipPath={`url(#${id}-up)`} data-region="profit" />
          <path
            d={area}
            fill={`url(#${id}-hatch)`}
            clipPath={`url(#${id}-down)`}
            data-region="loss"
          />
          <line
            x1="0"
            x2="100"
            y1={zero}
            y2={zero}
            stroke="var(--border-strong)"
            strokeWidth="1"
            vectorEffect="non-scaling-stroke"
          />
          {summary.breakevens.map((each) => (
            <line
              key={each}
              data-breakeven={each}
              x1={x(each)}
              x2={x(each)}
              y1={zero - 4}
              y2={zero + 4}
              stroke="var(--text-primary)"
              strokeWidth="2"
              vectorEffect="non-scaling-stroke"
            />
          ))}
          {summary.today && (
            <path
              d={path((point) => point.today ?? 0)}
              data-line="today"
              fill="none"
              stroke={dimToday ? 'var(--stale)' : 'var(--brand)'}
              strokeWidth="2"
              strokeDasharray="5 4"
              vectorEffect="non-scaling-stroke"
            />
          )}
          <path
            d={expiryLine}
            data-line="expiry"
            fill="none"
            stroke="var(--text-primary)"
            strokeWidth="2.5"
            strokeLinejoin="round"
            vectorEffect="non-scaling-stroke"
          />
          <line
            data-marker="spot"
            x1={x(spot)}
            x2={x(spot)}
            y1="0"
            y2="100"
            stroke="var(--brand)"
            strokeWidth="1.5"
            vectorEffect="non-scaling-stroke"
          />
          {at !== null && (
            <line
              data-marker="read"
              x1={x(at)}
              x2={x(at)}
              y1="0"
              y2="100"
              stroke="var(--text-primary)"
              strokeWidth="1"
              strokeDasharray="2 3"
              vectorEffect="non-scaling-stroke"
            />
          )}
        </svg>
        <span className={cn(AXIS, 'top-1 left-1.5')}>+ Profit</span>
        <span className={cn(AXIS, 'bottom-1 left-1.5')}>− Loss</span>
        <span
          className={cn(AXIS, 'right-1.5 -translate-y-1/2 bg-card px-0.5')}
          style={{ top: `${zero}%` }}
        >
          ₹0
        </span>
        <span
          className={cn(
            AXIS,
            'top-1 rounded-sm bg-card px-1 text-[color:var(--brand)]',
            x(spot) > 60 ? '-translate-x-full' : ''
          )}
          style={{ left: `calc(${x(spot)}% + ${x(spot) > 60 ? -4 : 4}px)` }}
        >
          Now {formatPrice(spot)}
        </span>
      </div>
      <div
        aria-hidden="true"
        className="relative h-4 text-[0.6875rem] font-semibold text-[color:var(--text-secondary)]"
      >
        <span className="absolute left-0">{formatPrice(lo, 0)}</span>
        <span className="absolute right-0">{formatPrice(hi, 0)}</span>
        {!apart &&
          summary.breakevens.length <= 2 &&
          summary.breakevens
            .filter((each) => x(each) > 18 && x(each) < 82)
            .map((each) => (
              <span
                key={each}
                className="absolute -translate-x-1/2 text-foreground"
                style={{ left: `${x(each)}%` }}
              >
                {formatPrice(each)}
              </span>
            ))}
      </div>
      <figcaption className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs font-semibold text-[color:var(--text-secondary)]">
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden="true" className="h-0.5 w-5 bg-[color:var(--text-primary)]" />
          At expiry
        </span>
        {summary.today && (
          <span className="inline-flex items-center gap-1.5">
            <span
              aria-hidden="true"
              className={cn(
                'w-5 border-t-2 border-dashed',
                dimToday ? 'border-[color:var(--stale)]' : 'border-[color:var(--brand)]'
              )}
            />
            Today (est.)
          </span>
        )}
        <span className="inline-flex items-center gap-1.5">
          <svg aria-hidden="true" viewBox="0 0 12 12" className="size-3">
            <path d="M0 12 12 0M0 6 6 0M6 12 12 6" stroke="var(--down)" strokeWidth="1.5" />
          </svg>
          Loss
        </span>
      </figcaption>
      <output data-payoff-read={at === null ? 'none' : 'price'} className="min-h-5 text-sm">
        {at !== null && reading ? (
          <>
            At {formatPrice(at)}: <Money value={reading.expiry} /> at expiry
            {reading.today !== null && (
              <>
                {' · '}
                <Money value={reading.today} /> today (est.)
              </>
            )}
          </>
        ) : (
          <span className="font-semibold text-[color:var(--text-secondary)]">
            Touch the chart to read a price.
          </span>
        )}
      </output>
    </figure>
  )
}
