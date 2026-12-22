// SUDARSHAN v0.26.0 (M4.17): the family phone's chart, drawn as plain SVG: a line or candles, the
// price axis at the right, the time under it, the last price on its own tag. It is small on
// purpose (the owner's charting library is not on a family phone) and view only: a finger on it
// reads a moment, and nothing on it can order, draw or change anything.
//
// Up and down are told by shape as well as colour (a rising candle is hollow, a falling one is
// filled). A finger or the arrow keys move the reading, which the line above the chart says in
// words, and which stays a few seconds after the finger has lifted; the page has the same figures
// as a table.
import { type KeyboardEvent, type PointerEvent, useEffect, useMemo, useRef, useState } from 'react'
import { axisDecimals, type Candle, priceTicks, rangeOf, timeMarks } from './chartData'

export const HEIGHT = 264
/** A finger covers what it reads: the reading stays this long after it lifts. */
export const LINGER_MS = 4_000
const TOP = 10
const BOTTOM = 26
/** Until the page has been measured (and in a test, which has no layout). */
const FIRST_WIDTH = 328

export interface ChartWords {
  /** The chart's spoken name. */
  name: string
  /** The reading of one candle, in words. */
  reading: (row: Candle) => string
  /** A moment on the time axis. */
  time: (t: number) => string
  price: (value: number, decimals: number) => string
}

function useWidth(ref: React.RefObject<HTMLElement | null>): number {
  const [width, setWidth] = useState(FIRST_WIDTH)
  useEffect(() => {
    const box = ref.current
    if (!box || typeof ResizeObserver === 'undefined') return
    const watch = new ResizeObserver(([entry]) => {
      const next = Math.round(entry.contentRect.width)
      if (next > 0) setWidth(next)
    })
    watch.observe(box)
    return () => watch.disconnect()
  }, [ref])
  return width
}

export function PhoneChart({
  rows,
  line,
  months,
  decimals,
  words,
  at,
  onRead,
}: {
  rows: readonly Candle[]
  line: boolean
  months: boolean
  decimals: number
  words: ChartWords
  /** The candle being read, or null: the last one. */
  at: number | null
  onRead: (index: number | null) => void
}) {
  const box = useRef<HTMLDivElement>(null)
  const width = useWidth(box)
  const last = rows[rows.length - 1]
  const frame = useMemo(() => {
    const { low, high } = rangeOf(rows, line)
    const ticks = priceTicks(low, high)
    const places = axisDecimals(ticks, decimals)
    const tag = words.price(rows[rows.length - 1].c, decimals)
    const longest = Math.max(tag.length, ...ticks.map((tick) => words.price(tick, places).length))
    const axis = Math.ceil(longest * 6.6) + 12
    return { low, high, ticks, places, tag, axis }
  }, [rows, line, decimals, words])

  const plot = Math.max(80, width - frame.axis)
  const floor = HEIGHT - BOTTOM
  const y = (price: number) =>
    TOP + ((frame.high - price) / (frame.high - frame.low || 1)) * (floor - TOP)
  // A day is drawn on the clock, so a time with no price stays empty; months are drawn day by
  // day, so a weekend takes no room.
  const first = rows[0].t
  const span = Math.max(1, last.t - first)
  const pitch = plot / Math.max(rows.length, 12)
  const inset = months ? pitch / 2 : Math.min(12, pitch / 2 + 2)
  const x = (index: number) =>
    months
      ? inset + (index / Math.max(1, rows.length - 1)) * (plot - 2 * inset)
      : inset + ((rows[index].t - first) / span) * (plot - 2 * inset)
  const body = Math.max(1.5, Math.min(14, pitch * 0.62))
  const marks = timeMarks(rows, months)

  const letGo = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const hold = () => clearTimeout(letGo.current)
  useEffect(() => () => clearTimeout(letGo.current), [])
  const read = (event: PointerEvent<HTMLDivElement>) => {
    hold()
    const left = event.clientX - (box.current?.getBoundingClientRect().left ?? 0)
    let best = 0
    for (let i = 1; i < rows.length; i += 1) {
      if (Math.abs(x(i) - left) < Math.abs(x(best) - left)) best = i
    }
    onRead(best)
  }
  const leave = (event: PointerEvent<HTMLDivElement>) => {
    hold()
    if (event.pointerType === 'touch') letGo.current = setTimeout(() => onRead(null), LINGER_MS)
    else onRead(null)
  }
  const keys = (event: KeyboardEvent) => {
    hold()
    const step = { ArrowLeft: -1, ArrowRight: 1, PageUp: 10, PageDown: -10 }[event.key]
    if (event.key === 'Escape') onRead(null)
    else if (event.key === 'Home') onRead(0)
    else if (event.key === 'End') onRead(rows.length - 1)
    else if (step) onRead(Math.min(rows.length - 1, Math.max(0, (at ?? rows.length - 1) + step)))
    else return
    event.preventDefault()
  }

  const shown = at === null ? null : Math.min(at, rows.length - 1)
  const lastX = x(rows.length - 1)
  const path = line
    ? rows.map((row, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(row.c).toFixed(1)}`).join('')
    : ''

  return (
    <div
      ref={box}
      role="slider"
      tabIndex={0}
      aria-label={words.name}
      aria-valuemin={0}
      aria-valuemax={rows.length - 1}
      aria-valuenow={shown ?? rows.length - 1}
      aria-valuetext={words.reading(rows[shown ?? rows.length - 1])}
      data-testid="phone-chart"
      onPointerDown={read}
      onPointerMove={(event) => (event.pointerType === 'mouse' || event.buttons > 0) && read(event)}
      onPointerLeave={leave}
      onPointerCancel={() => {
        hold() // the page is being scrolled: the finger was not reading
        onRead(null)
      }}
      onKeyDown={keys}
      className="w-full touch-pan-y rounded-[0.75rem] outline-none select-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <svg width={width} height={HEIGHT} aria-hidden="true" className="block max-w-full">
        {frame.ticks.map((tick) => (
          <g key={tick}>
            <line x1={0} x2={plot} y1={y(tick)} y2={y(tick)} stroke="var(--divider)" />
            <text
              x={plot + 6}
              y={y(tick) + 4}
              className="fill-[color:var(--text-tertiary)] text-[0.6875rem] tabular-nums"
            >
              {words.price(tick, frame.places)}
            </text>
          </g>
        ))}
        {marks.map((index) => (
          <text
            key={index}
            x={Math.min(plot - 18, Math.max(18, x(index)))}
            y={HEIGHT - 8}
            textAnchor="middle"
            className="fill-[color:var(--text-tertiary)] text-[0.6875rem] tabular-nums"
          >
            {words.time(rows[index].t)}
          </text>
        ))}
        {line ? (
          <>
            <path
              d={path}
              fill="none"
              stroke="var(--primary)"
              strokeWidth={2}
              strokeLinejoin="round"
              strokeLinecap="round"
              data-mark="line"
            />
            <circle
              cx={lastX}
              cy={y(last.c)}
              r={4}
              fill="var(--primary)"
              stroke="var(--card)"
              strokeWidth={2}
            />
          </>
        ) : (
          rows.map((row, i) => {
            const rising = row.c >= row.o
            const colour = rising ? 'var(--up)' : 'var(--down)'
            const top = y(Math.max(row.o, row.c))
            const height = Math.max(1, y(Math.min(row.o, row.c)) - top)
            return (
              <g key={row.t} data-mark={rising ? 'up' : 'down'} stroke={colour}>
                <line x1={x(i)} x2={x(i)} y1={y(row.h)} y2={top} />
                <line x1={x(i)} x2={x(i)} y1={top + height} y2={y(row.l)} />
                <rect
                  x={x(i) - body / 2}
                  y={top}
                  width={body}
                  height={height}
                  fill={rising ? 'var(--card)' : colour}
                />
              </g>
            )
          })
        )}
        {shown !== null && (
          <line
            data-mark="reading"
            x1={x(shown)}
            x2={x(shown)}
            y1={TOP}
            y2={floor}
            stroke="var(--text-secondary)"
          />
        )}
        <g data-mark="last">
          <rect
            x={plot + 1}
            y={y(last.c) - 9}
            width={frame.axis - 1}
            height={18}
            rx={4}
            fill="var(--primary)"
          />
          <text
            x={plot + 6}
            y={y(last.c) + 4}
            className="fill-[color:var(--primary-foreground)] text-[0.6875rem] font-semibold tabular-nums"
          >
            {frame.tag}
          </text>
        </g>
      </svg>
    </div>
  )
}
