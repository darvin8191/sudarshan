// SUDARSHAN M7.29: widget 6 of the Overview (design 4.6): the value of the tab against the net
// money put in, one line each, drawn with openalgo-charts, the engine every chart in the app uses
// since upstream 2.0.3.0 removed lightweight-charts. The engine is loaded when this widget first
// shows, so the rest of the page does not carry it. The lines differ in weight and stroke (solid
// and dashed) and are named under the chart, never told by colour alone. Today's point follows
// the live value from the Overview, as the figures above it do. Drawn as a report
// (sudarshan/reportChart.ts): a thumb on it moves nothing, a few days spread across the card, and
// a tab's first day is a marked point.
import { useEffect, useMemo, useRef, useState } from 'react'
import { useThemeStore } from '@/stores/themeStore'
import { holdTouchMoves } from '@/sudarshan/touchHold'
import { formatNumber } from '@/sudarshan/dashboard/format'
import type { Day, PerformanceReport } from '../types'
import { rupeesText } from './format'
import { withToday } from './performance'

// The D tokens as the chart library reads colours (hex): --brand, --text-secondary, --divider
// and --border-strong of sudarshan/theme.css.
export const CHART_COLOURS = {
  value: '#0E5A73',
  put_in: '#475569',
  grid: '#EDF0F3',
  edge: '#808A99',
  text: '#475569',
} as const

const HEIGHT = 220
const SECTION = 'rounded-[1.125rem] border bg-card px-4 py-3.5 shadow-[var(--shadow-card)]'

interface Line {
  setData: (d: Point[]) => void
  update: (d: Point) => void
  applyOptions: (style: { markers: boolean }) => void
}

interface Drawing {
  value: Line
  putIn: Line
  chart: { destroy: () => void }
  /** Spreads this many days across the plot (reportChart.spreadDays). */
  spread: (count: number) => void
  length: number
  first: Day
}

/** 20261104 as the engine's time: 00:00 IST on that day, in UTC seconds, as a day's bar is. */
export const dayTime = (day: Day): number =>
  Date.UTC(Math.floor(day / 10000), (Math.floor(day / 100) % 100) - 1, day % 100) / 1000 - 19_800

type Point = { time: number; value: number }
type Pair = { value: Point; putIn: Point }
const pairOf = (p: { day: Day; value_paise: number; net_put_in_paise: number }): Pair => ({
  value: { time: dayTime(p.day), value: p.value_paise / 100 },
  putIn: { time: dayTime(p.day), value: p.net_put_in_paise / 100 },
})

export function ValueChart({
  report,
  today,
  liveValuePaise,
}: {
  report: PerformanceReport
  today: Day
  /** The tab's value at the latest tick; null when it is not live or the tab is narrowed. */
  liveValuePaise: number | null
}) {
  const points = useMemo(
    () => withToday(report.series, today, liveValuePaise, report.net_put_in_paise),
    [report.series, report.net_put_in_paise, today, liveValuePaise]
  )
  const host = useRef<HTMLDivElement>(null)
  const drawing = useRef<Drawing | null>(null)
  const latest = useRef(points)
  latest.current = points
  const [failed, setFailed] = useState(false)
  const has = points.length > 0

  // The chart is made once the library arrives, and taken down with the widget.
  useEffect(() => {
    const el = host.current
    if (!has || !el) return
    let gone = false
    // The engine makes the host take the finger: it takes its touch moves too, so a swipe let go
    // while moving leaves no fling to swallow the next tap (`touchHold.ts`).
    const release = holdTouchMoves(el)
    Promise.all([
      import('openalgo-charts'),
      import('@/lib/trading/chartTheme'),
      import('@/sudarshan/reportChart'),
    ])
      .then(([{ createChart }, { buildChartTheme }, { reportChartOptions, spreadDays }]) => {
        if (gone || !host.current) return
        const { mode, appMode } = useThemeStore.getState()
        const chart = createChart(el, reportChartOptions(buildChartTheme(mode, appMode)))
        const rupees = {
          type: 'custom' as const,
          formatter: (v: number) => formatNumber(Math.round(v)),
        }
        // A line through a single value draws nothing: one day is a marked point.
        const now = latest.current
        const one = now.length === 1
        const putIn = chart.addSeries('line', {
          priceScaleId: 'right',
          style: {
            color: CHART_COLOURS.put_in,
            lineWidth: 2,
            lineStyle: 'dashed',
            priceLineVisible: false,
            lastValueVisible: false,
            markers: one,
            markerRadius: 3,
          },
          priceFormat: rupees,
        })
        const value = chart.addSeries('line', {
          priceScaleId: 'right',
          style: {
            color: CHART_COLOURS.value,
            lineWidth: 3,
            priceLineVisible: false,
            lastValueVisible: false,
            markers: one,
            markerRadius: 4,
          },
          priceFormat: rupees,
        })
        value.setData(now.map((p) => pairOf(p).value))
        putIn.setData(now.map((p) => pairOf(p).putIn))
        spreadDays(chart, now.length)
        drawing.current = {
          value,
          putIn,
          chart,
          spread: (count) => spreadDays(chart, count),
          length: now.length,
          first: now[0]?.day ?? 0,
        }
      })
      .catch(() => setFailed(true))
    return () => {
      gone = true
      release()
      drawing.current?.chart.destroy()
      drawing.current = null
      // `destroy` releases the engine's listeners; clearing the host is what makes a redraw
      // start on an empty div rather than stack a second canvas on the first.
      el.innerHTML = ''
    }
  }, [has])

  // A tick moves the last point; any other change draws the whole series again.
  useEffect(() => {
    const d = drawing.current
    if (!d || points.length === 0) return
    const last = points[points.length - 1]
    if (last === undefined) return
    if (d.length === points.length && d.first === points[0]?.day) {
      d.value.update(pairOf(last).value)
      d.putIn.update(pairOf(last).putIn)
    } else {
      const one = points.length === 1
      d.value.applyOptions({ markers: one })
      d.putIn.applyOptions({ markers: one })
      d.value.setData(points.map((p) => pairOf(p).value))
      d.putIn.setData(points.map((p) => pairOf(p).putIn))
      d.spread(points.length)
    }
    d.length = points.length
    d.first = points[0]?.day ?? 0
  }, [points])

  const last = points[points.length - 1]
  return (
    <section aria-label="Value against money put in" className={`${SECTION} flex flex-col gap-2`}>
      <h2 className="text-base font-bold">Value and money put in</h2>
      {!has || failed ? (
        <p className="text-sm text-[color:var(--text-secondary)]">
          {failed
            ? 'The chart could not be drawn. The figures are below.'
            : (report.series_words ??
              'Daily history starts once every holding here has a closing price.')}
        </p>
      ) : (
        <>
          <div
            ref={host}
            role="img"
            aria-label={`Value ${last ? rupeesText(last.value_paise) : ''} against net money put in ${last ? rupeesText(last.net_put_in_paise) : ''}`}
            style={{ height: HEIGHT }}
            className="w-full"
          />
          <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-[color:var(--text-secondary)]">
            <li className="inline-flex items-center gap-2">
              <svg aria-hidden="true" width="24" height="6" focusable="false">
                <line x1="0" y1="3" x2="24" y2="3" stroke={CHART_COLOURS.value} strokeWidth="3" />
              </svg>
              Value{last ? ` ${rupeesText(last.value_paise)}` : ''}
            </li>
            <li className="inline-flex items-center gap-2">
              <svg aria-hidden="true" width="24" height="6" focusable="false">
                <line
                  x1="0"
                  y1="3"
                  x2="24"
                  y2="3"
                  stroke={CHART_COLOURS.put_in}
                  strokeWidth="2"
                  strokeDasharray="4 3"
                />
              </svg>
              Net money put in{last ? ` ${rupeesText(last.net_put_in_paise)}` : ''}
            </li>
          </ul>
          {report.series_words && (
            <p className="text-[0.78125rem] text-[color:var(--text-secondary)]">
              {report.series_words}
            </p>
          )}
        </>
      )}
    </section>
  )
}
