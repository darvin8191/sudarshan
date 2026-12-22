// SUDARSHAN v0.26.0 (M4.17): the view-only chart of one symbol the member already sees, where the
// owner switched charts on for them. Today, or the last six months, as a line or as candles; a
// finger on it reads a moment. There is no order, no position, no drawing and no setting here.
//
// The candles come once from the family service (Upstox's history through the price feed's request
// governor, or the service's own ticks while that is switched off); after that the socket's ticks
// move the last candle (rule 7: nothing polls). What is not shown is said in words under the chart:
// the history switched off on the server, or not read just now, and from when the prices are.
import { useQuery } from '@tanstack/react-query'
import { Info } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'
import { cn } from '@/lib/utils'
import {
  EmptyCard,
  Last,
  LoadingCards,
  ProblemCard,
  SignedPercent,
} from '@/sudarshan/books/cards/parts'
import { NotRealTime } from '@/sudarshan/books/cards/readOnlyParts'
import { formatPrice } from '@/sudarshan/dashboard/format'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import { describe, priceDecimals } from '@/sudarshan/watchlist/rows'
import { familyApi } from '../api'
import {
  type Candle,
  inMinutes,
  inWeeks,
  istDayOf,
  rowsOf,
  sizeFor,
  withPrice,
  withToday,
} from '../chartData'
import { pairOf } from '../FindSymbol'
import { useFamilyFeed } from '../familyManager'
import { familyMarketOpen } from '../feedLine'
import { OUTLINE } from '../forms'
import { type Say, useSay } from '../lang'
import { PhoneChart } from '../PhoneChart'
import { useFamilyMeOptional } from '../session'
import type { ChartSpan, ChartView, Language } from '../types'
import { useFamilyScreen } from '../useBook'
import { wordsOf } from '../useSend'
import { useViewerLive } from '../useViewerLive'

/** The three indices every member sees: the page opens on the first. */
const INDICES = [
  { symbol: 'NIFTY', exchange: 'NSE_INDEX', name: 'NIFTY 50' },
  { symbol: 'BANKNIFTY', exchange: 'NSE_INDEX', name: 'NIFTY BANK' },
  { symbol: 'INDIAVIX', exchange: 'NSE_INDEX', name: 'INDIA VIX' },
] as const
/** A table shows this many of the latest candles. */
const TABLE_ROWS = 60

function clocks(language: Language | undefined) {
  const locale = `${language === 'gu' ? 'gu' : 'en'}-IN-u-nu-latn`
  const zone = { timeZone: 'Asia/Kolkata' } as const
  const minute = new Intl.DateTimeFormat('en-IN', {
    ...zone,
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  })
  const day = new Intl.DateTimeFormat(locale, { ...zone, day: 'numeric', month: 'short' })
  const month = new Intl.DateTimeFormat(locale, { ...zone, month: 'short' })
  return {
    minute: (t: number) => minute.format(t * 1000),
    day: (t: number) => day.format(t * 1000),
    month: (t: number) => month.format(t * 1000),
  }
}

/**
 * The candles of the last answer, moved by the ticks that came after it. A tick is stamped with
 * the phone's own clock, which can be minutes off: it is put on the server's by the difference
 * the answer showed (`receivedAt`: when it came, on the phone's clock).
 */
function useMoving(
  view: ChartView | undefined,
  receivedAt: number,
  tick: { ltp: number; at: number; live: boolean } | undefined
): Candle[] {
  const [rows, setRows] = useState<Candle[]>([])
  const span = view?.span
  const skew = view ? view.at - receivedAt : 0
  // The ticks of this visit are kept apart from the answer: a re-read (after a reconnect) starts
  // from the service's candles again and is moved on by the newest tick.
  useEffect(() => setRows(view ? rowsOf(view.candles) : []), [view])
  useEffect(() => {
    if (!tick?.live || !span) return
    const at = tick.at + skew
    setRows((now) => (span === 'day' ? withPrice(now, tick.ltp, at) : withToday(now, tick.ltp, at)))
  }, [tick, span, skew])
  return rows
}

function Choice<T extends string>({
  name,
  value,
  options,
  onChange,
}: {
  name: string
  value: T
  options: ReadonlyArray<{ value: T; label: string }>
  onChange: (next: T) => void
}) {
  return (
    <fieldset className="flex min-w-0 flex-1 rounded-[0.875rem] border bg-card p-0.5">
      <legend className="sr-only">{name}</legend>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
          className={cn(
            'min-h-12 min-w-0 flex-1 rounded-[0.75rem] px-1 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring',
            option.value === value
              ? 'bg-[color:var(--primary-tint)] font-bold text-primary'
              : 'font-semibold text-[color:var(--text-secondary)]'
          )}
        >
          {option.label}
        </button>
      ))}
    </fieldset>
  )
}

/** What the chart does not show, and why, in words (never a blank where history would be). */
function noteOf(view: ChartView, empty: boolean, say: Say, minute: (t: number) => string) {
  if (view.note === null) return null
  const why = say(view.note === 'history_off' ? 'chartHistoryOff' : 'chartHistoryDown')
  if (view.span === 'months') return `${why} ${say('chartNoMonths')}`
  if (empty || view.since === null) return `${why} ${say('chartFromNow')}`
  return `${why} ${say('chartSince', { time: minute(view.since / 1000) })}`
}

export default function FamilyChart() {
  useFamilyScreen('chart')
  const say = useSay()
  const language = useFamilyMeOptional()?.member.language
  const time = useMemo(() => clocks(language), [language])
  const [params, setParams] = useSearchParams()
  const symbol = (params.get('symbol') ?? INDICES[0].symbol).toUpperCase()
  const exchange = (params.get('exchange') ?? INDICES[0].exchange).toUpperCase()
  const [span, setSpan] = useState<ChartSpan>('day')
  const [shape, setShape] = useState<'line' | 'candles'>('line')
  const [reading, setReading] = useState<number | null>(null)

  const feed = useFamilyFeed().state
  const marketOpen = useMemo(() => familyMarketOpen(feed), [feed])
  const instruments = useMemo(() => [{ symbol, exchange }], [symbol, exchange])
  const live = useViewerLive({ instruments, marketOpen })
  const key = pairOf({ symbol, exchange })
  const tick = live.ticks.get(key)
  const capped = live.capped.has(key)
  const stale = live.stale({ symbol, exchange })

  const query = useQuery({
    queryKey: ['family', 'chart', exchange, symbol, span],
    queryFn: ({ signal }) => familyApi.chart({ symbol, exchange, span }, signal),
    retry: false,
    staleTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true, // back from the phone's lock screen: the ticks between are missing
  })
  const { refetch } = query
  // The server's feed came back after a break: the candles between are read, once.
  const before = useRef(feed)
  useEffect(() => {
    if (before.current === 'reconnecting' && feed === 'realtime') void refetch()
    before.current = feed
  }, [feed, refetch])

  const moving = useMoving(query.data, query.dataUpdatedAt, tick)
  const months = span === 'months'
  const size = months ? null : sizeFor(moving)
  const drawn = useMemo(() => {
    if (shape === 'line') return moving
    return months ? inWeeks(moving) : inMinutes(moving, size ?? 1)
  }, [moving, shape, months, size])
  // A new symbol, span or shape has other candles: the reading goes back to the last.
  // biome-ignore lint/correctness/useExhaustiveDependencies: these three are the trigger
  useEffect(() => setReading(null), [key, span, shape])

  const decimals = priceDecimals(exchange)
  const price = (value: number, places = decimals) => formatPrice(value, places)
  const words = useMemo(() => {
    const at = (t: number) => (months ? time.day(t) : time.minute(t))
    return {
      name: say('chartSpoken', { symbol }),
      time: (t: number) => (months ? time.month(t) : time.minute(t)),
      price: (value: number, places: number) => formatPrice(value, places),
      reading: (row: Candle) =>
        shape === 'line'
          ? `${at(row.t)} · ${formatPrice(row.c, decimals)}`
          : say('chartReading', {
              time: at(row.t),
              open: formatPrice(row.o, decimals),
              high: formatPrice(row.h, decimals),
              low: formatPrice(row.l, decimals),
              close: formatPrice(row.c, decimals),
            }),
    }
  }, [say, symbol, months, time, shape, decimals])

  const named = describe(symbol, exchange)
  const view = query.data
  const name = view?.name && view.name !== symbol ? view.name : named.title
  const ltp = tick?.ltp ?? null
  const close = tick?.prev_close ?? null
  const percent = ltp !== null && close !== null && close > 0 ? ((ltp - close) / close) * 100 : null
  const note = view ? noteOf(view, drawn.length === 0, say, time.minute) : null
  const isIndex = INDICES.some((each) => each.symbol === symbol && each.exchange === exchange)
  const today = istDayOf(Date.now() / 1000)
  const older = drawn.length > 0 && !months && istDayOf(drawn[0].t) !== today
  const at = reading === null ? null : Math.min(reading, drawn.length - 1)

  return (
    <div className="flex flex-col gap-3">
      {isIndex && (
        <fieldset className="-mx-4 min-w-0">
          <legend className="sr-only">{say('chartIndices')}</legend>
          <div data-scrolls="" className="flex gap-1.5 overflow-x-auto px-4 [scrollbar-width:none]">
            {INDICES.map((each) => (
              <button
                key={each.symbol}
                type="button"
                aria-pressed={each.symbol === symbol}
                onClick={() =>
                  setParams({ symbol: each.symbol, exchange: each.exchange }, { replace: true })
                }
                className="group flex min-h-12 shrink-0 items-center outline-none"
              >
                <span
                  className={cn(
                    'flex h-9 items-center rounded-full border px-3.5 text-sm group-focus-visible:ring-2 group-focus-visible:ring-ring',
                    each.symbol === symbol
                      ? 'border-primary bg-[color:var(--primary-tint)] font-bold text-primary'
                      : 'border-input bg-card font-semibold text-[color:var(--text-secondary)]'
                  )}
                >
                  {each.name}
                </span>
              </button>
            ))}
          </div>
        </fieldset>
      )}

      <section
        aria-label={name}
        className="flex flex-col gap-2 rounded-[1.125rem] border bg-card px-3 py-3.5 shadow-[var(--shadow-card)]"
      >
        <div className="flex items-start justify-between gap-3 px-1">
          <span className="flex min-w-0 flex-col">
            <span className="text-base leading-tight font-bold break-words">{name}</span>
            <span className="text-xs font-medium text-[color:var(--text-tertiary)]">
              {name === named.title ? named.detail : `${named.title} · ${named.detail}`}
            </span>
          </span>
          {!capped && (
            <span className="flex shrink-0 flex-col items-end">
              <Last
                value={ltp}
                tick={live.directions.get(key) ?? null}
                stale={stale}
                exchange={exchange}
                label={null}
                className="text-lg font-bold"
              />
              <SignedPercent value={percent} stale={stale} className="text-xs font-semibold" />
            </span>
          )}
        </div>
        <p className="flex min-h-5 items-center px-1">
          {capped ? <NotRealTime readAt={null} /> : <LiveLine line={live.line} now={live.now} />}
        </p>
        {drawn.length > 0 && (
          <>
            <p
              data-testid="chart-reading"
              className="min-h-10 px-1 text-[0.8125rem] leading-snug font-semibold text-[color:var(--text-secondary)] tabular-nums"
            >
              {words.reading(drawn[at ?? drawn.length - 1])}
            </p>
            <PhoneChart
              rows={drawn}
              line={shape === 'line'}
              months={months}
              decimals={decimals}
              words={words}
              at={at}
              onRead={setReading}
            />
            <p className="px-1 text-xs font-medium text-[color:var(--text-tertiary)]">
              {[
                older ? say('chartOlder', { day: time.day(drawn[0].t) }) : null,
                shape === 'line'
                  ? null
                  : months
                    ? say('chartWeekly')
                    : say('chartSize', { minutes: size ?? 1 }),
                say('chartTouch'),
              ]
                .filter(Boolean)
                .join(' ')}
            </p>
          </>
        )}
        {query.isPending && <LoadingCards />}
        {query.error && drawn.length === 0 && (
          <ProblemCard message={wordsOf(query.error, say)} onRetry={() => void refetch()} />
        )}
        {view && drawn.length === 0 && !query.error && (
          <EmptyCard title={say('chartEmpty')} hint={note ? undefined : say('chartEmptyHint')} />
        )}
        {note && (
          <output
            data-testid="chart-note"
            className="flex items-start gap-2 rounded-xl bg-[color:var(--gold-tint)] px-3 py-2.5 text-[0.8125rem] leading-snug font-semibold text-[color:var(--warning-text)]"
          >
            <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
            <span>{note}</span>
          </output>
        )}
        {view?.note === 'history_down' && (
          <button type="button" className={OUTLINE} onClick={() => void refetch()}>
            {say('tryAgain')}
          </button>
        )}
      </section>

      <div className="flex gap-2">
        <Choice
          name={say('chartSpan')}
          value={span}
          options={[
            { value: 'day', label: say('chartDay') },
            { value: 'months', label: say('chartMonths') },
          ]}
          onChange={setSpan}
        />
        <Choice
          name={say('chartShape')}
          value={shape}
          options={[
            { value: 'line', label: say('chartLine') },
            { value: 'candles', label: say('chartCandles') },
          ]}
          onChange={setShape}
        />
      </div>

      {drawn.length > 0 && (
        <details className="rounded-[1.125rem] border bg-card shadow-[var(--shadow-card)]">
          <summary className="flex min-h-12 cursor-pointer items-center px-4 text-[0.9375rem] font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring">
            {say('chartTable')}
          </summary>
          <table className="mb-3 w-full text-[0.8125rem] tabular-nums">
            <thead>
              <tr className="text-xs text-[color:var(--text-tertiary)]">
                <th scope="col" className="px-4 py-1 text-left font-medium">
                  {say('chartTime')}
                </th>
                <th scope="col" className="px-4 py-1 text-right font-medium">
                  {say('chartPrice')}
                </th>
              </tr>
            </thead>
            <tbody>
              {(months ? inWeeks(moving) : inMinutes(moving, size ?? 1))
                .slice(-TABLE_ROWS)
                .reverse()
                .map((row) => (
                  <tr key={row.t} className="border-t border-[color:var(--divider)]">
                    <th scope="row" className="px-4 py-1.5 text-left font-medium">
                      {months ? time.day(row.t) : time.minute(row.t)}
                    </th>
                    <td className="px-4 py-1.5 text-right font-semibold">{price(row.c)}</td>
                  </tr>
                ))}
            </tbody>
          </table>
        </details>
      )}
    </div>
  )
}
