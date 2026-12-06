// SUDARSHAN M14.3, JD4: the equity curve and its drawdown, drawn with openalgo-charts, the engine
// every chart in the app uses since upstream 2.0.3.0 removed lightweight-charts. The engine is
// loaded when this chart first shows, so the page does not carry it before then. Two panes, each
// on its own scale and named in its corner: the closed-trade equity as an area on top, and under
// it the drawdown from the peak hanging from zero in the loss tint. One day is a point. Drawn as a
// report (sudarshan/reportChart.ts): a thumb on it moves nothing. The two are named under the
// chart too and the last values are in words, never told by colour alone (design 6.2, 6.5).
import { useEffect, useRef, useState } from 'react'
import { useThemeStore } from '@/stores/themeStore'
import { holdTouchMoves } from '@/sudarshan/touchHold'
import { directionOf, formatNumber } from '@/sudarshan/dashboard/format'
import { TrendArrow } from '@/sudarshan/dashboard/Trend'
import { tileRupees } from './analyticsWords'
import { dayWords } from './live'
import type { Equity } from './types'

/** The D tokens as the chart library reads colours (hex): --brand, --down, --down-cvd, --text-secondary, --divider, --border-strong. */
export const CHART_COLOURS = {
  equity: '#0E5A73',
  equityFill: 'rgba(14, 90, 115, 0.16)',
  down: '#C3282E',
  downFill: 'rgba(195, 40, 46, 0.22)',
  downCvd: '#AC5700',
  downCvdFill: 'rgba(172, 87, 0, 0.24)',
  grid: '#EDF0F3',
  edge: '#808A99',
  text: '#475569',
} as const

const HEIGHT = 300
/** About 175 px of equity over 105 px of drawdown: shorter, the drawdown pane's axis has room
 * for one label or none (v0.18.0 drew 0, -500 and -1,000 there). */
const EQUITY_PANE_WEIGHT = 5
const DRAWDOWN_PANE_WEIGHT = 3

/** 20261113 as the engine's time: 00:00 IST on that day, in UTC seconds, as a day's bar is. */
export const dayTime = (day: number): number =>
  Date.UTC(Math.floor(day / 10000), (Math.floor(day / 100) % 100) - 1, day % 100) / 1000 - 19_800
const SECTION = 'rounded-[1.125rem] border bg-card px-4 py-3.5 shadow-[var(--shadow-card)]'

/** Colour-blind mode swaps the loss red for its orange, as the rest of the app does. */
const colourBlind = () =>
  typeof document !== 'undefined' && document.documentElement.dataset.cvd === '1'

interface Drawing {
  chart: { destroy: () => void }
}

export function EquityChart({ equity }: { equity: Equity }) {
  const host = useRef<HTMLDivElement>(null)
  const drawing = useRef<Drawing | null>(null)
  const [failed, setFailed] = useState(false)
  const points = equity.points
  const has = points.length > 0
  const dd = equity.drawdown
  const last = points[points.length - 1]

  // biome-ignore lint/correctness/useExhaustiveDependencies: the whole series is drawn again when it changes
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
      .then(([engine, { buildChartTheme }, { reportChartOptions, spreadDays }]) => {
        const { createChart, PaneLegend } = engine
        if (gone || !host.current) return
        const cvd = colourBlind()
        const { mode, appMode } = useThemeStore.getState()
        const chart = createChart(el, reportChartOptions(buildChartTheme(mode, appMode)))
        const rupees = {
          type: 'custom' as const,
          formatter: (v: number) => formatNumber(Math.round(v)),
        }
        // An area or a baseline draws nothing through a single value: one day is a marked point.
        const one = points.length === 1
        const curve = chart.addSeries(one ? 'line' : 'area', {
          paneIndex: 0,
          priceScaleId: 'right',
          style: {
            color: CHART_COLOURS.equity,
            areaTopColor: CHART_COLOURS.equityFill,
            areaBottomColor: 'rgba(14, 90, 115, 0)',
            lineWidth: 3,
            priceLineVisible: false,
            lastValueVisible: true,
            markers: one,
            markerRadius: 4,
          },
          priceFormat: rupees,
        })
        curve.setData(points.map((p) => ({ time: dayTime(p.day), value: p.equity_paise / 100 })))
        // The drawdown is never above zero: a baseline at zero fills from the line up to it.
        const loss = cvd ? CHART_COLOURS.downCvd : CHART_COLOURS.down
        const lossFill = cvd ? CHART_COLOURS.downCvdFill : CHART_COLOURS.downFill
        const under = chart.addSeries(one ? 'line' : 'baseline', {
          paneIndex: 1,
          priceScaleId: 'right',
          style: {
            baseValue: 0,
            color: loss,
            topColor: loss,
            bottomColor: loss,
            areaTopColor: lossFill,
            areaBottomColor: lossFill,
            lineWidth: 2,
            priceLineVisible: false,
            lastValueVisible: false,
            markers: one,
            markerRadius: 3,
          },
          priceFormat: rupees,
        })
        under.setData(points.map((p) => ({ time: dayTime(p.day), value: p.drawdown_paise / 100 })))
        // Each pane named in its corner, as v0.18.0 named them beside its axis; no buttons.
        chart.addPrimitive(
          new PaneLegend({
            id: 'equity',
            title: 'Equity',
            color: CHART_COLOURS.equity,
            actions: [],
          }),
          0
        )
        chart.addPrimitive(
          new PaneLegend({ id: 'drawdown', title: 'Drawdown', color: loss, actions: [] }),
          1
        )
        // Adding the series made the second pane; give the two their heights now that it exists.
        chart.setPaneWeight(0, EQUITY_PANE_WEIGHT)
        chart.setPaneWeight(1, DRAWDOWN_PANE_WEIGHT)
        spreadDays(chart, points.length)
        drawing.current = { chart }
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
  }, [equity])

  const summary = last
    ? `Equity ${tileRupees(last.equity_paise)}. Deepest drawdown ${tileRupees(dd.max_drawdown_paise)}.`
    : ''
  // The legend's swatch is drawn in what the chart draws (review L7): orange in colour-blind mode.
  const cvd = colourBlind()
  return (
    <section aria-label="Equity curve" className={`${SECTION} flex flex-col gap-2`}>
      <h2 className="text-base font-bold">Equity and drawdown</h2>
      {!has || failed ? (
        <p className="text-sm text-[color:var(--text-secondary)]">
          {failed
            ? 'The chart could not be drawn. The figures are below.'
            : 'The curve starts with your first closed trade.'}
        </p>
      ) : (
        <div
          ref={host}
          role="img"
          aria-label={summary}
          data-testid="equity-chart"
          style={{ height: HEIGHT }}
          className="w-full"
        />
      )}
      {last && (
        <ul className="flex flex-col gap-1 text-sm text-[color:var(--text-secondary)]">
          <li className="inline-flex flex-wrap items-center gap-2">
            <svg aria-hidden="true" width="24" height="6" focusable="false">
              <line x1="0" y1="3" x2="24" y2="3" stroke={CHART_COLOURS.equity} strokeWidth="3" />
            </svg>
            <span>
              Equity, the sum of closed trades:{' '}
              <span className="inline-flex items-center gap-1 font-semibold text-foreground">
                <TrendArrow
                  direction={directionOf(last.equity_paise / 100)}
                  className="size-[0.5625rem]"
                />
                {tileRupees(last.equity_paise)}
              </span>
            </span>
          </li>
          <li className="inline-flex flex-wrap items-center gap-2" data-testid="drawdown-label">
            <svg aria-hidden="true" width="24" height="12" focusable="false">
              <rect
                x="0"
                y="0"
                width="24"
                height="12"
                fill={cvd ? CHART_COLOURS.downCvdFill : CHART_COLOURS.downFill}
              />
              <line
                x1="0"
                y1="12"
                x2="24"
                y2="12"
                stroke={cvd ? CHART_COLOURS.downCvd : CHART_COLOURS.down}
                strokeWidth="2"
              />
            </svg>
            <span>
              Drawdown, below the peak:{' '}
              <span className="font-semibold text-foreground">
                {dd.max_drawdown_paise === 0
                  ? 'none'
                  : `deepest ${tileRupees(dd.max_drawdown_paise)}`}
                {dd.max_drawdown_pct !== null && dd.max_drawdown_paise !== 0
                  ? ` (${dd.max_drawdown_pct.startsWith('-') ? '−' : ''}${dd.max_drawdown_pct.replace('-', '')}%)`
                  : ''}
              </span>
              {dd.trough_day !== null && dd.max_drawdown_paise !== 0 && (
                <> on {dayWords(dd.trough_day)}</>
              )}
              {dd.duration_state === 'recovered' && dd.duration_days !== null && (
                <>, recovered after {dd.duration_days} trading days</>
              )}
              {dd.duration_state === 'still_in_drawdown' && <>, still in drawdown</>}
            </span>
          </li>
        </ul>
      )}
    </section>
  )
}
