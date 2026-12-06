/**
 * An option combination on the full phone chart (M4.13, N1.3): `/chart?legs=...&tf=5m`, on the
 * phone chart's own registered route (technical call X1), so no page is added.
 *
 * From the top: the way back and the combination's name; its value now (the net premium, or the
 * premium of the sold legs when every leg is sold) with its change on the day and whether its legs
 * are ticking; the legs, each of which opens its strike sheet ("Trade the legs": the Options page's
 * own sheet and ticket, no order code here); the timeframes; the chart. On its side the phone
 * keeps one 48 dp strip and gives the rest to the chart.
 *
 * Ticks: every leg on this page's own Quote subscription on the shared pooled connection (at most
 * four keys, let go on leaving), each tick handed to the computed chart, candles opened on the
 * server's clock read off these frames. "Real-time" only while every leg ticks.
 */
import { ArrowLeft, SunMedium } from 'lucide-react'
import type { SessionCalendar } from 'openalgo-charts'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router'
import { Switch } from '@/components/ui/switch'
import type { SymbolData } from '@/lib/MarketDataManager'
import type { ChartStateView } from '@/lib/trading/chartState'
import { opensAtWords } from '@/lib/trading/liveStatus'
import { ServerClock } from '@/lib/trading/liveTicks'
import { sessionCalendarFor } from '@/lib/trading/sessionHours'
import { cn } from '@/lib/utils'
import { useThemeStore } from '@/stores/themeStore'
import { AccessNotice } from '@/sudarshan/AccessNotice'
import { usePriceAccess } from '@/sudarshan/access'
import { directionOf } from '@/sudarshan/dashboard/format'
import { useNow } from '@/sudarshan/dashboard/hooks'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import { ago } from '@/sudarshan/dashboard/live'
import { useFrameLines } from '@/sudarshan/live/useFrameLines'
import { legTick } from '@/sudarshan/options/straddle'
import { chainLinkOf } from '@/sudarshan/options/words'
import {
  CARRY_HELP,
  ChartOverlay,
  ComboValue,
  comboNow,
  LegsStrip,
  legsLine,
  legWords,
  mixedExpiries,
  NOT_TRADABLE_LINE,
  positive,
  Unreadable,
} from './ComboParts'
import { type Combination, type ComboLeg, comboName, contractOf } from './combination'
import { noteFrame } from './computed'
import type { ComputedChart } from './computedChart'
import {
  type ComboStudies,
  chartPath,
  comboPath,
  intervalLabel,
  isCalendarInterval,
  readComboAddress,
  readComboStudies,
  readPinned,
  saveComboStudies,
} from './prefs'
import { usePhoneSideways } from './usePhoneLayout'
import { useWakeLock } from './useWakeLock'

/** The studies a combination offers (C2), each with its line's look beside its name. */
const STUDIES = [
  { key: 'vwap', label: 'VWAP', line: 'border-dashed border-[color:var(--gold)]' },
  { key: 'ema', label: 'EMA 20', line: 'border-solid border-[color:var(--info)]' },
] as const

const ICON =
  'inline-flex size-12 shrink-0 items-center justify-center rounded-full outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring'

/**
 * A calendar read that failed is tried again after these waits during the visit, then every five
 * minutes (v0.20.0 phone review L7). Each try is a look in the shared book, which asks the server
 * again only once its own cool-off since the failure has passed: never a tight loop.
 */
const CALENDAR_RETRY_MS = [30_000, 60_000, 120_000, 300_000] as const

export default function ComboChartPage() {
  const [query] = useSearchParams()
  const address = useMemo(() => readComboAddress(query.get('legs'), query.get('tf')), [query])
  if ('problem' in address)
    return <Unreadable sentence={address.problem} legs={query.get('legs')} />
  return (
    <ComboScreen
      key={comboPath(address.combination)}
      combination={address.combination}
      interval={address.interval}
    />
  )
}

function ComboScreen({ combination, interval }: { combination: Combination; interval: string }) {
  const navigate = useNavigate()
  const location = useLocation()
  const [, setQuery] = useSearchParams()
  const access = usePriceAccess()
  const apiKey = access.state === 'ready' ? access.apiKey : null
  const appMode = useThemeStore((state) => state.appMode)
  const wake = useWakeLock()
  const sideways = usePhoneSideways()
  const now = useNow()
  const name = comboName(combination)
  const exchange = combination.legs[0].exchange
  const pinned = useMemo(() => readPinned(), [])
  const chips = pinned.includes(interval) ? pinned : [...pinned, interval]

  // Every leg on this page's own subscription: Quote mode, for the running volume.
  const instruments = useMemo(
    () => combination.legs.map(({ symbol, exchange: venue }) => ({ symbol, exchange: venue })),
    [combination]
  )
  const { lines, feed } = useFrameLines({ instruments, mode: 'Quote', enabled: apiKey !== null })
  const legLines = combination.legs.map((leg) => lines.get(`${leg.exchange}:${leg.symbol}`))

  // The server's clock, read off these frames: candles open on the exchange's minute.
  const [serverClock] = useState(() => new ServerClock())
  useEffect(() => {
    for (const line of lines.values()) noteFrame(serverClock, line)
  }, [lines, serverClock])

  // The exchange's hours: open now, or when it opens next.
  const [calendar, setCalendar] = useState<SessionCalendar | null>(null)
  useEffect(() => {
    if (!apiKey) return
    let gone = false
    let timer: ReturnType<typeof setTimeout> | undefined
    // Without the hours the screen cannot say "Stale" or "Market closed": a read that failed is
    // tried again, calmly, for as long as the screen is open (review L7).
    const read = (tries: number) => {
      const again = () => {
        if (gone) return
        const wait = CALENDAR_RETRY_MS[Math.min(tries, CALENDAR_RETRY_MS.length - 1)]
        timer = setTimeout(() => read(tries + 1), wait)
      }
      void sessionCalendarFor(exchange, apiKey).then((found) => {
        if (gone) return
        if (found) setCalendar(found)
        else again()
      }, again)
    }
    read(0)
    return () => {
      gone = true
      clearTimeout(timer)
    }
  }, [exchange, apiKey])
  const nowSec = serverClock.seconds()
  const marketOpen = calendar ? calendar.sessionAt(nowSec) !== null : null
  const opensAt =
    calendar && marketOpen === false ? (calendar.sessionFrom(nowSec)?.open ?? null) : null

  // "Real-time" only while every leg ticks: the quietest leg sets the line.
  const { line, quiet } = legsLine({ combination, lines: legLines, now, marketOpen, feed })
  const figures = comboNow(combination, legLines)
  const direction = figures === null ? 'flat' : directionOf(figures.change)
  const live = line.kind === 'live'

  // -- the chart ---------------------------------------------------------------------------
  const holder = useRef<HTMLDivElement>(null)
  const chart = useRef<ComputedChart | null>(null)
  const [ready, setReady] = useState(false)
  const [load, setLoad] = useState<ChartStateView | null>(null)
  const [attempt, setAttempt] = useState(0)
  // The combined VWAP and the EMA 20 (C2): off until picked, the choice kept on this phone.
  const [studies, setStudies] = useState<ComboStudies>(() => readComboStudies())
  const pick = (key: keyof ComboStudies) => {
    const next = { ...studies, [key]: !studies[key] }
    setStudies(next)
    saveComboStudies(next)
  }
  const mode = useRef(appMode)
  mode.current = appMode
  useEffect(() => {
    if (!apiKey) return
    let gone = false
    let made: ComputedChart | null = null
    void import('./computedChart')
      .then(({ ComputedChart }) => {
        if (gone || !holder.current) return
        made = new ComputedChart({
          container: holder.current,
          apiKey,
          appMode: mode.current,
          clock: serverClock,
          name,
          callbacks: { onLoad: (state) => !gone && setLoad(state) },
        })
        chart.current = made
        setReady(true)
      })
      .catch(() => {
        if (!gone)
          setLoad({
            kind: 'error',
            symbol: name,
            interval: '',
            message: 'The chart could not be loaded. Check the connection',
          })
      })
    return () => {
      gone = true
      chart.current = null
      made?.destroy()
      setReady(false)
    }
  }, [apiKey, serverClock, name])
  useEffect(() => {
    if (ready) chart.current?.setAppMode(appMode)
  }, [ready, appMode])
  useEffect(() => {
    if (ready) chart.current?.setStudies(studies)
  }, [ready, studies])

  // The hours a retry found also go to the chart's candle clock, whose own read was made once
  // and failed with the screen's: candles then open on the minute without a reload.
  useEffect(() => {
    if (ready && calendar) chart.current?.hoursArrived()
  }, [ready, calendar])

  const sent = useRef<Array<SymbolData | null>>([])
  // biome-ignore lint/correctness/useExhaustiveDependencies: `attempt` is Try again
  useEffect(() => {
    if (!ready) return
    sent.current = []
    void chart.current?.loadComputed(combination, interval, name)
  }, [ready, combination, interval, name, attempt])

  // Each leg's tick, once, with its running volume.
  useEffect(() => {
    if (!ready) return
    legLines.forEach((each, leg) => {
      const tick = legTick(each)
      if (!tick || sent.current[leg] === tick.line) return
      sent.current[leg] = tick.line
      const volume = positive(each?.data.volume) ?? undefined
      chart.current?.tick(leg, tick.price, tick.time, volume)
    })
  })

  const lastEpoch = useRef(feed.epoch)
  useEffect(() => {
    if (lastEpoch.current === feed.epoch) return
    lastEpoch.current = feed.epoch
    chart.current?.resync()
  }, [feed.epoch])

  const back = () => {
    if (location.key !== 'default') navigate(-1)
    else
      navigate(chainLinkOf(combination.legs[0].symbol, exchange) ?? '/options', { replace: true })
  }
  const trade = (leg: ComboLeg) => {
    const contract = contractOf(leg.symbol)
    const chain = chainLinkOf(leg.symbol, leg.exchange)
    if (
      contract.strike === null ||
      chain === null ||
      (contract.right !== 'CE' && contract.right !== 'PE')
    )
      navigate(chartPath(leg.symbol, leg.exchange))
    else
      navigate(chain, {
        state: {
          sheet: 'strike',
          strike: contract.strike,
          side: contract.right === 'CE' ? 'ce' : 'pe',
        },
      })
  }

  const value = (
    <ComboValue
      combination={combination}
      figures={figures}
      direction={direction}
      live={live}
      compact={sideways}
    />
  )
  const freshness = (
    <span className="flex flex-col items-end">
      <LiveLine line={line} now={now} />
      {line.kind === 'closed' && opensAt !== null && (
        <span className="text-xs font-medium text-[color:var(--text-tertiary)]">
          Opens {opensAtWords(opensAt, now)}
        </span>
      )}
      {/* On its side the strip names the quiet leg too, as the upright screen does (review L2). */}
      {sideways && quiet && (
        <span className="text-xs font-semibold whitespace-nowrap text-[color:var(--warning-text)]">
          No tick from {legWords(quiet.leg, mixedExpiries(combination))}
        </span>
      )}
    </span>
  )

  // The page scrolls when the controls above need the room, and the chart keeps a smallest
  // height (review L1: 52 px of plot on a 320 x 640 phone with Larger text and four legs). 12rem
  // leaves about 180 px of candles there, and binds on no common phone that had 160 px already
  // (360 x 740 with Larger text, Compact rows and four legs gives the chart 228 px).
  return (
    <main
      data-combo-chart="true"
      className="flex h-dvh flex-col overflow-x-hidden overflow-y-auto bg-[color:var(--bg-canvas)]"
    >
      {sideways ? (
        <header
          className="flex h-12 shrink-0 items-center gap-2 border-b bg-card px-1"
          data-testid="combo-strip"
        >
          <button type="button" onClick={back} aria-label="Back" className={ICON}>
            <ArrowLeft aria-hidden="true" className="size-5" />
          </button>
          <h1 className="min-w-0 flex-1 truncate text-sm font-bold">{name}</h1>
          {value}
          {freshness}
        </header>
      ) : (
        <>
          <header className="flex min-h-12 shrink-0 items-center gap-1 border-b bg-card px-1">
            <button type="button" onClick={back} aria-label="Back" className={ICON}>
              <ArrowLeft aria-hidden="true" className="size-5" />
            </button>
            <h1 className="min-w-0 flex-1 text-[0.9375rem] leading-tight font-bold">{name}</h1>
          </header>
          <section className="flex shrink-0 flex-col gap-2 bg-card px-4 pt-2 pb-3">
            <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
              {value}
              {freshness}
            </div>
            {quiet && (
              <p className="text-xs font-semibold text-[color:var(--warning-text)]">
                No tick from {legWords(quiet.leg, mixedExpiries(combination))} for{' '}
                {ago(now - quiet.since).replace(' ago', '')}.
              </p>
            )}
            <p className="text-xs font-medium text-[color:var(--text-tertiary)]">
              {NOT_TRADABLE_LINE}
            </p>
            <AccessNotice access={access} />
            <LegsStrip combination={combination} lines={legLines} onTrade={trade} />
          </section>
          <fieldset className="flex shrink-0 gap-1 overflow-x-auto bg-card px-2 pb-1">
            <legend className="sr-only">Chart interval</legend>
            {chips.map((each) => (
              <button
                key={each}
                type="button"
                aria-pressed={interval === each}
                onClick={() =>
                  setQuery({ legs: legsQuery(combination), tf: each }, { replace: true })
                }
                className={cn(
                  'min-h-12 min-w-12 rounded-[0.625rem] px-2 text-sm font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring',
                  interval === each
                    ? 'font-bold text-primary underline underline-offset-4'
                    : 'text-[color:var(--text-secondary)]'
                )}
              >
                {intervalLabel(each)}
              </button>
            ))}
          </fieldset>
          <fieldset className="flex shrink-0 gap-2 bg-card px-2 pb-1">
            <legend className="sr-only">Studies</legend>
            {STUDIES.map(({ key, label, line: look }) => (
              <button
                key={key}
                type="button"
                aria-pressed={studies[key]}
                onClick={() => pick(key)}
                className={cn(
                  'inline-flex min-h-12 items-center gap-2 rounded-[0.875rem] border border-input px-3 text-sm font-semibold outline-none focus-visible:ring-2 focus-visible:ring-ring',
                  studies[key] ? 'bg-[color:var(--primary-tint)] font-bold' : 'bg-card'
                )}
              >
                <span aria-hidden="true" className={cn('w-4 border-t-2', look)} />
                {label}
                <span className="text-xs font-medium text-[color:var(--text-secondary)]">
                  {studies[key] ? 'On' : 'Off'}
                </span>
              </button>
            ))}
          </fieldset>
        </>
      )}
      <div className="relative min-h-48 flex-1 bg-card">
        <div ref={holder} data-combo-canvas="true" className="absolute inset-0" />
        <ChartOverlay load={load} onRetry={() => setAttempt((n) => n + 1)} />
      </div>
      {!sideways && (
        <footer className="flex shrink-0 flex-col gap-1 border-t bg-card px-4 pt-1 pb-[max(0.5rem,env(safe-area-inset-bottom))]">
          <p className="text-xs font-medium text-[color:var(--text-tertiary)]">{CARRY_HELP}</p>
          {studies.vwap && (
            <p className="text-xs font-medium text-[color:var(--text-tertiary)]">
              {isCalendarInterval(interval)
                ? 'VWAP is drawn on intraday timeframes.'
                : `VWAP here is worked out from each leg's candles since ${exchange === 'NFO' || exchange === 'BFO' ? '09:15' : 'the session opened'}; Upstox's average price can differ a little.`}
            </p>
          )}
          {wake.supported && (
            <label className="flex min-h-12 items-center gap-2 text-sm font-medium">
              <SunMedium aria-hidden="true" className="size-4 text-muted-foreground" />
              Keep screen on
              <Switch checked={wake.on} onCheckedChange={wake.setOn} />
            </label>
          )}
        </footer>
      )}
    </main>
  )
}

/** The `legs` query of a combination, as `comboPath` writes it (unencoded: the router encodes). */
function legsQuery(combination: Combination): string {
  return combination.legs
    .map((leg) => `${leg.exchange}:${leg.symbol}*${leg.side * leg.ratio}`)
    .join(',')
}
