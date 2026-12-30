/**
 * Order flow (M4.19, D17): who bought and who sold, minute by minute and price by price, for the near
 * futures of NIFTY and BANKNIFTY and for up to eight instruments the owner adds. Two views of a day:
 * Delta (candles, each bar's delta, the day's cumulative delta) and Footprint (sold at the bid x
 * bought at the ask in every price row of a bar).
 *
 * The figures are sudarshan-flow's, through OpenAlgo's bridge (`sudarshan/flow/README.md`): the day is
 * read once and then carried on by the service's pushes, at most two a second, while this page holds
 * the instrument. Market data only: no order starts here, and Sandbox and Live show the same.
 *
 * The screen is one phone height: the instruments, the price with who is ahead in words, the views,
 * the bar under the finger, and the chart takes the rest. Its state is in the address:
 * `/order-flow?i=NIFTY&view=footprint&m=3&day=2026-12-22`; `?symbol=&exchange=` (the phone chart's
 * link) opens that instrument, or offers to add it.
 */
import {
  ArrowLeft,
  CalendarDays,
  CircleAlert,
  Info,
  LoaderCircle,
  Power,
  RefreshCw,
  Users,
} from 'lucide-react'
import { type ReactNode, useCallback, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router'
import { cn } from '@/lib/utils'
import { usePhoneSideways } from '@/sudarshan/chart/usePhoneLayout'
import { useNow } from '@/sudarshan/dashboard/hooks'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import { type FlowError, problemOf } from '@/sudarshan/flow/api'
import { fittingWidth, rangeOf, summing, sumOf, type Timeframe } from '@/sudarshan/flow/bars'
import { FlowCanvas } from '@/sudarshan/flow/FlowCanvas'
import { BarStrip, Chips, Figures, Toolbar } from '@/sudarshan/flow/FlowParts'
import { AboutSheet, DaySheet, ListSheet } from '@/sudarshan/flow/FlowSheets'
import type { FlowChartData, FlowView, Touched } from '@/sudarshan/flow/flowChart'
import { asMinutes, asView, readPrefs, savePrefs } from '@/sudarshan/flow/prefs'
import { roomOf } from '@/sudarshan/flow/room'
import type { FlowList, ListItem, Minute } from '@/sudarshan/flow/types'
import { useFlowDay, useFlowList, useSaveList } from '@/sudarshan/flow/useFlow'
import {
  emptyWords,
  feedLine,
  listedAs,
  opensWords,
  SOURCE_LINE,
  shortDate,
  stateWords,
} from '@/sudarshan/flow/words'

const RING = 'outline-none focus-visible:ring-2 focus-visible:ring-ring'
const ICON = cn(
  'inline-flex size-12 shrink-0 items-center justify-center rounded-full hover:bg-accent',
  RING
)
const ACTION = cn(
  'inline-flex min-h-12 items-center justify-center gap-2 rounded-[0.875rem] border border-input bg-card px-4 text-[0.9375rem] font-semibold hover:bg-accent disabled:opacity-60',
  RING
)
const NONE: readonly Minute[] = []

export default function OrderFlow() {
  const list = useFlowList()
  if (list.data) return <Screen list={list.data} />
  if (list.isPending) {
    return (
      <Frame>
        <Notice
          icon={<LoaderCircle aria-hidden="true" className="size-6 animate-spin" />}
          title="Reading order flow"
        />
      </Frame>
    )
  }
  return (
    <Frame>
      <Problem problem={problemOf(list.error)} onRetry={() => void list.refetch()} />
    </Frame>
  )
}

/** Switched off, not the owner, or not answering: the cause, and the next step. */
function Problem({ problem, onRetry }: { problem: FlowError; onRetry(): void }) {
  if (problem.code === 'off') {
    return (
      <Notice
        icon={<Power aria-hidden="true" className="size-6" />}
        title={problem.message}
        said="Switched on, it counts who bought at the ask and who sold at the bid in NIFTY's and BANKNIFTY's near futures, and in the instruments you add."
      >
        <Link to="/system/switches" className={ACTION}>
          Open Features
        </Link>
      </Notice>
    )
  }
  if (problem.code === 'forbidden') {
    return <Notice icon={<Users aria-hidden="true" className="size-6" />} title={problem.message} />
  }
  return (
    <Notice icon={<CircleAlert aria-hidden="true" className="size-6" />} title={problem.message}>
      <button type="button" onClick={onRetry} className={ACTION}>
        <RefreshCw aria-hidden="true" className="size-4" />
        Try again
      </button>
    </Notice>
  )
}

function Notice({
  icon,
  title,
  said,
  children,
}: {
  icon: ReactNode
  title: string
  said?: string
  children?: ReactNode
}) {
  return (
    <div
      aria-live="polite"
      data-testid="flow-notice"
      className="m-4 flex flex-col items-center gap-2 rounded-[1.125rem] border bg-card px-4 py-6 text-center shadow-[var(--shadow-card)]"
    >
      <span className="text-[color:var(--text-secondary)]">{icon}</span>
      <p className="text-base font-bold">{title}</p>
      {said && (
        <p className="max-w-sm text-sm font-medium text-[color:var(--text-secondary)]">{said}</p>
      )}
      {children}
    </div>
  )
}

/** The page's own bar over whatever it shows: the way back, its name, and what stands beside it. */
function Frame({
  children,
  under,
  aside,
}: {
  children: ReactNode
  /** Under the name: how fresh the figures are. */
  under?: ReactNode
  aside?: ReactNode
}) {
  const navigate = useNavigate()
  const location = useLocation()
  const back = () => {
    const first = (globalThis.history?.state as { idx?: unknown } | null)?.idx === 0
    if (location.key === 'default' || first) navigate('/dashboard')
    else navigate(-1)
  }
  return (
    <main
      data-order-flow="true"
      className="flex min-h-0 flex-1 flex-col overflow-x-hidden overflow-y-auto bg-[color:var(--bg-canvas)]"
    >
      <header className="flex min-h-13 shrink-0 items-center gap-1 bg-card px-1">
        <button type="button" onClick={back} aria-label="Back" className={ICON}>
          <ArrowLeft aria-hidden="true" className="size-5" />
        </button>
        <div className="flex min-w-0 flex-1 flex-col">
          <h1 className="truncate text-[1.0625rem] leading-tight font-bold">Order flow</h1>
          {under}
        </div>
        {aside}
      </header>
      {children}
    </main>
  )
}

function Screen({ list }: { list: FlowList }) {
  const [query, setQuery] = useSearchParams()
  const [prefs] = useState(readPrefs)
  const sideways = usePhoneSideways()
  const now = useNow()
  const { items } = list

  const linked = query.get('symbol')
  const venue = query.get('exchange') ?? ''
  const named = linked ? listedAs(items, linked, venue) : undefined
  const wanted = named?.id ?? query.get('i') ?? prefs.id
  const item = items.find((each) => each.id === wanted) ?? items[0]
  const view = asView(query.get('view')) ?? prefs.view
  const minutes = asMinutes(query.get('m')) ?? prefs.minutes
  const askedDay = /^\d{4}-\d{2}-\d{2}$/.test(query.get('day') ?? '') ? query.get('day') : null
  const [width, setWidth] = useState(prefs.width)

  /** One choice more in the address, kept as what the page opens with next time (never the day). */
  const choose = useCallback(
    (next: { id?: string; view?: FlowView; minutes?: Timeframe; day?: string | null }) => {
      const kept = {
        id: next.id ?? item.id,
        view: next.view ?? view,
        minutes: next.minutes ?? minutes,
        width,
      }
      savePrefs(kept)
      const day = next.day === undefined ? (next.id === undefined ? askedDay : null) : next.day
      setQuery(
        { i: kept.id, view: kept.view, m: String(kept.minutes), ...(day ? { day } : {}) },
        { replace: true }
      )
    },
    [item.id, view, minutes, width, askedDay, setQuery]
  )
  const pickWidth = (next: number | null) => {
    setWidth(next)
    savePrefs({ id: item.id, view, minutes, width: next })
  }

  const { day, pending, problem, room, refetch } = useFlowDay(item.id, askedDay)
  const [sheet, setSheet] = useState<'list' | 'day' | 'about' | null>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [touched, setTouched] = useState<Touched | null>(null)

  // -- what is drawn --------------------------------------------------------------------------
  const all = day?.bars ?? NONE
  const inBars = useMemo(() => summing(minutes), [minutes])
  const plain = useMemo(() => inBars(all), [inBars, all])
  const sum = useMemo(() => sumOf(plain), [plain])
  const row = day?.row ?? null
  // Rows as wide as the prices in sight need for their figures to be read, unless a width was picked.
  const key = `${day?.id}|${day?.day}|${minutes}`
  const [seen, setSeen] = useState<{ key: string; from: number; to: number } | null>(null)
  const widthBefore = useRef<{ key: string; width: number } | null>(null)
  const fits = useMemo(() => {
    if (row === null || size.width === 0) return 1
    const { rows, bars } = roomOf(size.width, size.height)
    const last = plain.length - 1
    const { from, to } = seen?.key === key ? seen : { from: last - bars + 1, to: last }
    const range = rangeOf(plain, from, to)
    if (range === null) return 1
    const before = widthBefore.current?.key === key ? widthBefore.current.width : null
    const next = fittingWidth(range, row, rows, before)
    widthBefore.current = { key, width: next }
    return next
  }, [plain, row, size, seen, key])
  const joined = width ?? fits
  const inWideRows = useMemo(() => summing(minutes, joined), [minutes, joined])
  const bars = useMemo(
    () => (view === 'footprint' && joined > 1 ? inWideRows(all) : plain),
    [all, plain, view, joined, inWideRows]
  )
  const forming = day !== null && day.forming !== null
  const data = useMemo<FlowChartData>(
    () => ({
      key,
      bars,
      height: row === null ? null : row * joined,
      tick: day?.instrument.tick ?? 0,
      gaps: day?.gaps ?? [],
      span: minutes * 60,
    }),
    [key, bars, row, joined, day?.instrument.tick, day?.gaps, minutes]
  )

  const today = day === null || day.day === day.today
  const said = day && askedDay === null ? stateWords(day.state) : null
  const serverNow = now + (day?.offset ?? 0)
  const opens =
    day?.state === 'closed'
      ? day.next_ms
      : day?.state === 'before'
        ? (day.session?.start_ms ?? null)
        : null
  const fresh = day && (
    <span className="flex flex-wrap items-center gap-x-1.5 text-xs font-medium text-[color:var(--text-tertiary)]">
      {askedDay !== null && !today ? (
        'An earlier day'
      ) : (
        <>
          <LiveLine line={feedLine(day, room, now)} now={now} />
          {opens !== null && opens > serverNow && opensWords(opens, serverNow)}
        </>
      )}
    </span>
  )

  return (
    <Frame
      under={fresh}
      aside={
        day && (
          <>
            <button
              type="button"
              onClick={() => setSheet('day')}
              className={cn(
                'inline-flex min-h-12 shrink-0 items-center gap-1.5 rounded-[0.625rem] px-2 text-sm font-semibold hover:bg-accent',
                RING
              )}
            >
              <CalendarDays aria-hidden="true" className="size-4" />
              {today ? 'Today' : shortDate(day.day)}
              <span className="sr-only">, choose the day</span>
            </button>
            <button
              type="button"
              onClick={() => setSheet('about')}
              aria-label="How it is counted, and the rows"
              className={ICON}
            >
              <Info aria-hidden="true" className="size-5" />
            </button>
          </>
        )
      }
    >
      {!sideways && (
        <Chips
          items={items}
          chosen={item.id}
          onChoose={(id) => choose({ id })}
          onEdit={() => setSheet('list')}
        />
      )}
      {linked && !named && (
        <Offer list={list} symbol={linked} exchange={venue} onAdded={(id) => choose({ id })} />
      )}
      {problem && (
        <p
          role="alert"
          className="flex shrink-0 items-center justify-between gap-2 bg-card px-3 text-sm font-medium"
        >
          <span className="flex items-start gap-1.5">
            <CircleAlert
              aria-hidden="true"
              className="mt-0.5 size-4 shrink-0 text-[color:var(--warning-text)]"
            />
            {problem.message}
          </span>
          <button
            type="button"
            onClick={refetch}
            className={cn(ACTION, 'shrink-0 whitespace-nowrap')}
          >
            Try again
          </button>
        </p>
      )}
      {said && (
        <output className="flex shrink-0 items-start gap-1.5 bg-[color:var(--gold-tint)] px-3 py-2 text-[0.8125rem] font-medium text-[color:var(--gold-ink)]">
          <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          {said}
        </output>
      )}
      {day ? (
        <>
          <Figures day={day} sum={sum} />
          <Toolbar
            view={view}
            minutes={minutes}
            onView={(next) => choose({ view: next })}
            onMinutes={(next) => choose({ minutes: next })}
          />
          {!sideways && (
            <BarStrip
              bars={bars}
              touched={touched}
              height={view === 'footprint' ? data.height : null}
              tick={day.instrument.tick}
              forming={forming}
              span={minutes * 60}
            />
          )}
          <FlowCanvas
            data={data}
            view={view}
            empty={emptyWords(day)}
            onTouch={setTouched}
            onSize={setSize}
            onView={({ from, to }) => setSeen({ key, from, to })}
          />
          <footer className="shrink-0 border-t bg-card px-3 pt-1 pb-[max(0.25rem,env(safe-area-inset-bottom))] text-xs font-medium text-[color:var(--text-tertiary)]">
            {SOURCE_LINE}
          </footer>
        </>
      ) : (
        pending && (
          <Notice
            icon={<LoaderCircle aria-hidden="true" className="size-6 animate-spin" />}
            title="Reading the day"
          />
        )
      )}
      <ListSheet
        open={sheet === 'list'}
        onOpenChange={(open) => !open && setSheet(null)}
        list={list}
        onAdded={(added: ListItem) => {
          setSheet(null)
          choose({ id: added.id })
        }}
      />
      {day && (
        <>
          <DaySheet
            open={sheet === 'day'}
            onOpenChange={(open) => !open && setSheet(null)}
            day={day}
            asked={askedDay}
            onPick={(next) => {
              setSheet(null)
              choose({ day: next })
            }}
          />
          <AboutSheet
            open={sheet === 'about'}
            onOpenChange={(open) => !open && setSheet(null)}
            day={day}
            sum={sum}
            width={width}
            shown={joined}
            onWidth={pickWidth}
          />
        </>
      )}
    </Frame>
  )
}

/** The instrument a link named that is not in the list: added with one tap, never by the link. */
function Offer({
  list,
  symbol,
  exchange,
  onAdded,
}: {
  list: FlowList
  symbol: string
  exchange: string
  onAdded(id: string): void
}) {
  const save = useSaveList()
  const add = () =>
    save.mutate(
      {
        version: list.version,
        items: [
          ...list.items.flatMap((item) =>
            item.fixed || item.symbol === null
              ? []
              : [{ symbol: item.symbol, exchange: item.exchange }]
          ),
          { symbol, exchange },
        ],
      },
      { onSuccess: () => onAdded(`${exchange}:${symbol}`) }
    )
  return (
    <div className="flex shrink-0 items-center justify-between gap-2 bg-[color:var(--gold-tint)] px-3 py-1 text-sm font-medium text-[color:var(--gold-ink)]">
      <span role={save.isError ? 'alert' : undefined} className="min-w-0 [overflow-wrap:anywhere]">
        {save.isError
          ? problemOf(save.error, 'write').message
          : `${symbol} is not in your order flow list.`}
      </span>
      <button
        type="button"
        disabled={save.isPending}
        onClick={add}
        className={cn(ACTION, 'shrink-0 whitespace-nowrap')}
      >
        Add it
      </button>
    </div>
  )
}
