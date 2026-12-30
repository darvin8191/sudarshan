// SUDARSHAN M4.19 (D17): the chart of the Order flow page. The engine and this page's host for it load
// here, with the page; the engine's footprint tier only when that view is asked for (flowChart.ts).
import { ChevronsRight, RefreshCw } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useThemeStore } from '@/stores/themeStore'
import type { BarsInSight, FlowChart, FlowChartData, FlowView, Touched } from './flowChart'

const NOT_LOADED = 'The chart could not be loaded. Check the connection, then try again.'

export function FlowCanvas({
  data,
  view,
  empty,
  onTouch,
  onSize,
  onView,
}: {
  data: FlowChartData
  view: FlowView
  /** What an empty chart says. */
  empty: string
  onTouch(touched: Touched | null): void
  onSize(size: { width: number; height: number }): void
  onView(view: BarsInSight): void
}) {
  const appMode = useThemeStore((state) => state.appMode)
  const holder = useRef<HTMLDivElement>(null)
  const chart = useRef<FlowChart | null>(null)
  const [ready, setReady] = useState(false)
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [away, setAway] = useState(false)
  const [tops, setTops] = useState<number[]>([])
  const now = useRef({ appMode, view, onTouch, onSize, onView })
  now.current = { appMode, view, onTouch, onSize, onView }

  // biome-ignore lint/correctness/useExhaustiveDependencies: `attempt` is Try again
  useEffect(() => {
    let gone = false
    let made: FlowChart | null = null
    setFailed(false)
    void import('./flowChart')
      .then(({ FlowChart: Host }) => {
        if (gone || !holder.current) return
        made = new Host({
          container: holder.current,
          appMode: now.current.appMode,
          view: now.current.view,
          onTouch: (touched) => now.current.onTouch(touched),
          onView: (seen) => {
            setAway(seen.away)
            now.current.onView(seen)
          },
          onFailed: () => setFailed(true),
        })
        chart.current = made
        setReady(true)
      })
      .catch(() => {
        if (!gone) setFailed(true)
      })
    return () => {
      gone = true
      chart.current = null
      made?.destroy()
      setReady(false)
    }
  }, [attempt])

  useEffect(() => {
    if (ready) chart.current?.setAppMode(appMode)
  }, [ready, appMode])
  useEffect(() => {
    if (!ready) return
    chart.current?.setView(view)
    now.current.onTouch(null)
  }, [ready, view])
  useEffect(() => {
    if (ready) chart.current?.show(data)
  }, [ready, data])

  // The lower panes' names stand at their tops, wherever the engine puts them.
  // biome-ignore lint/correctness/useExhaustiveDependencies: a view or a mode builds the chart anew
  useEffect(() => {
    const element = holder.current
    if (!element || !ready) return
    const measure = () => {
      now.current.onSize({ width: element.clientWidth, height: element.clientHeight })
      setTops(chart.current?.paneTops() ?? [])
    }
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(element)
    return () => watch.disconnect()
  }, [ready, view, appMode])

  return (
    <div className="relative min-h-48 flex-1 bg-card" data-flow-canvas={view}>
      <div
        ref={holder}
        role="img"
        aria-label={
          view === 'delta'
            ? 'Candles, the delta of each bar, and the cumulative delta of the day'
            : 'Footprint: sold at the bid and bought at the ask, price by price, in each bar'
        }
        className="absolute inset-0"
      />
      {view === 'delta' &&
        data.bars.length > 0 &&
        ['', 'Delta', 'CVD'].map((name, i) =>
          name !== '' && tops[i] !== undefined ? (
            <span
              key={name}
              style={{ top: tops[i] + 2 }}
              className="pointer-events-none absolute left-1.5 bg-card px-0.5 text-[0.6875rem] font-semibold text-[color:var(--text-secondary)]"
            >
              {name}
            </span>
          ) : null
        )}
      {data.bars.length === 0 && !failed && (
        <p className="pointer-events-none absolute inset-0 flex items-center justify-center bg-card px-6 text-center text-[0.9375rem] font-medium text-[color:var(--text-secondary)]">
          {empty}
        </p>
      )}
      {away && data.bars.length > 0 && !failed && (
        <button
          type="button"
          onClick={() => chart.current?.toEnd()}
          className="absolute right-[3.75rem] bottom-8 z-10 inline-flex min-h-12 items-center gap-1 rounded-full border border-input bg-card px-3 text-sm font-semibold shadow-[var(--shadow-card)] outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          Newest
          <ChevronsRight aria-hidden="true" className="size-4" />
        </button>
      )}
      {failed && (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-card px-6 text-center">
          <p role="alert" className="text-[0.9375rem] font-medium">
            {NOT_LOADED}
          </p>
          <button
            type="button"
            onClick={() => setAttempt((n) => n + 1)}
            className="inline-flex min-h-12 items-center gap-2 rounded-[0.875rem] border border-input bg-card px-4 text-[0.9375rem] font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <RefreshCw aria-hidden="true" className="size-4" />
            Try again
          </button>
        </div>
      )}
    </div>
  )
}
