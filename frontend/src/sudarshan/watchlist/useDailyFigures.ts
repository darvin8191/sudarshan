/**
 * The daily reads behind a row's OI change and 52-week figures (M8.3, N4.3; owner decision L2).
 *
 * Only rows whose list draws one of those figures are read: a contract's last few daily candles for
 * its open interest, a share's or an index's year for its high and low, through `/api/v1/history`
 * (`loadDailyBars`, to yesterday). One read per row per day in India, kept in
 * `localStorage['sudarshan-wl-daily:<YYYY-MM-DD>']` (at most 600 rows, earlier days dropped; memory
 * when storage refuses). When a list opens at most 60 rows are read, 4 a second, the rows on screen
 * first; a row read later is one that comes into view. A read that fails is tried again when a
 * list opens again. Nothing is read on a timer: the open interest itself moves with every tick.
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { loadDailyBars } from '@/sudarshan/chart/api'
import { istDay } from '@/sudarshan/dashboard/live'
import {
  listedBefore,
  OI_DAYS,
  oiSession,
  previousOi,
  type SessionSource,
  shiftDay,
  YEAR_DAYS,
  type YearRange,
  yearBefore,
} from './dailyFigures'
import { kindOf } from './figures'
import type { Figure } from './v2/types'

export const STORE_PREFIX = 'sudarshan-wl-daily:'
export const MAX_ENTRIES = 600
/** Rows read when a list opens, before any comes into view. */
export const OPEN_READS = 60
export const READS_PER_SECOND = 4

/** What a row's daily figures stand on, for the cells. */
export interface RowDaily {
  state: 'reading' | 'failed' | 'ok'
  /** A contract's open interest at the previous session's close; null when not known. */
  prevOi?: number | null
  /** False for a contract listed in the session its open interest belongs to. */
  listed?: boolean
  /** A share's or an index's year before today. */
  year?: YearRange | null
}

interface Entry {
  oi?: Array<[string, number | null]>
  year?: YearRange | null
}
type Store = Record<string, Entry>
interface Row {
  key: string
  symbol: string
  exchange: string
}

const memory = new Map<string, Store>()
const inflight = new Set<string>()

function stored(day: string): Store {
  const held = memory.get(day)
  if (held) return held
  let found: Store = {}
  try {
    const parsed = JSON.parse(window.localStorage.getItem(STORE_PREFIX + day) ?? 'null') as unknown
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) found = parsed as Store
  } catch {
    // storage refused: this visit's memory is all there is
  }
  memory.set(day, found)
  return found
}

function keep(day: string, key: string, entry: Entry): void {
  const { [key]: _, ...rest } = stored(day)
  const names = Object.keys(rest)
  const next: Store = {}
  for (const name of names.slice(Math.max(0, names.length - MAX_ENTRIES + 1)))
    next[name] = rest[name]
  next[key] = entry
  memory.clear()
  memory.set(day, next)
  try {
    window.localStorage.setItem(STORE_PREFIX + day, JSON.stringify(next))
    for (let i = window.localStorage.length - 1; i >= 0; i -= 1) {
      const name = window.localStorage.key(i)
      if (name?.startsWith(STORE_PREFIX) && name !== STORE_PREFIX + day)
        window.localStorage.removeItem(name)
    }
  } catch {
    // kept in memory for the visit
  }
}

type CalendarFor = (exchange: string, apiKey: string) => Promise<SessionSource | null>

/** The exchange's calendar, loaded only when a row's OI change is shown (it brings the chart engine). */
const loadCalendar: CalendarFor = (exchange, apiKey) =>
  import('@/lib/trading/sessionHours').then(
    ({ sessionCalendarFor }) => sessionCalendarFor(exchange, apiKey),
    () => null
  )

/** What a row is read for at these figures: a contract's open interest, a share's year, or nothing. */
function readFor(row: Row, shown: readonly Figure[]): 'oi' | 'year' | null {
  const kind = kindOf(row.symbol, row.exchange)
  if ((kind === 'future' || kind === 'option') && shown.includes('oichg')) return 'oi'
  if ((kind === 'share' || kind === 'index') && (shown.includes('yhigh') || shown.includes('ylow')))
    return 'year'
  return null
}

export function useDailyFigures({
  apiKey,
  rows,
  shown,
  list,
  listKey,
  now,
  calendarFor = loadCalendar,
}: {
  apiKey: string | null
  /** The rows in the order shown: the own rows, then the rows that follow the price. */
  rows: readonly Row[]
  shown: readonly Figure[]
  /** The list's own element: a row's figures carry `data-row-key`, which tells what is on screen. */
  list: HTMLElement | null
  /** Changes when another list opens: the 60 start again, and a read that failed is tried again. */
  listKey: string
  now: number
  /** Where the exchange calendars come from; tests hand their own. */
  calendarFor?: CalendarFor
}): ReadonlyMap<string, RowDaily> {
  const day = istDay(now)
  const wanted = useMemo(
    () => rows.flatMap((row) => (readFor(row, shown) ? [row] : [])),
    [rows, shown]
  )
  const order = wanted.map((row) => row.key).join(',')
  const shownKey = shown.join(',')
  const [version, setVersion] = useState(0)
  const [failed, setFailed] = useState<{ at: string; keys: ReadonlySet<string> }>({
    at: '',
    keys: new Set(),
  })
  const failedNow = failed.at === `${listKey}|${day}` ? failed.keys : NONE
  const [calendars, setCalendars] = useState<Record<string, SessionSource | null>>({})
  const pace = useRef({ budget: OPEN_READS, visible: new Set<string>(), at: '' })
  if (pace.current.at !== `${listKey}|${day}`)
    pace.current = { budget: OPEN_READS, visible: pace.current.visible, at: `${listKey}|${day}` }
  const poke = useRef(() => {})

  // Which rows are on screen, as the list scrolls (again when the rows read change); a row coming
  // into view is read next.
  useEffect(() => {
    if (!list || order === '' || typeof IntersectionObserver === 'undefined') return
    const visible = pace.current.visible
    visible.clear()
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        const key = (entry.target as HTMLElement).dataset.rowKey
        if (!key) continue
        if (entry.isIntersecting) visible.add(key)
        else visible.delete(key)
      }
      poke.current()
    })
    for (const item of list.querySelectorAll('[data-row-key]')) observer.observe(item)
    return () => observer.disconnect()
  }, [list, order])

  // The exchange calendars the open interest's session is read from, once each.
  const exchanges = [
    ...new Set(wanted.flatMap((row) => (readFor(row, shown) === 'oi' ? [row.exchange] : []))),
  ]
  const asked = exchanges.filter((each) => !(each in calendars)).join(',')
  const source = useRef(calendarFor)
  source.current = calendarFor
  useEffect(() => {
    if (!apiKey || asked === '') return
    for (const exchange of asked.split(','))
      void source
        .current(exchange, apiKey)
        .catch(() => null)
        .then((calendar) => setCalendars((before) => ({ ...before, [exchange]: calendar })))
  }, [apiKey, asked])

  // The reads, 4 a second while any is due: rows on screen first, the rest while the list's 60 last.
  // biome-ignore lint/correctness/useExhaustiveDependencies: `order` is the identity of the rows read
  useEffect(() => {
    if (!apiKey || wanted.length === 0) return
    let timer: ReturnType<typeof setInterval> | null = null
    const due = () => {
      const held = stored(day)
      const open = wanted.filter(
        (row) => !(row.key in held) && !inflight.has(`${day}|${row.key}`) && !failedNow.has(row.key)
      )
      return (
        open.find((row) => pace.current.visible.has(row.key)) ??
        (pace.current.budget > 0 ? open[0] : undefined)
      )
    }
    const step = () => {
      const row = due()
      if (!row) {
        if (timer !== null) clearInterval(timer)
        timer = null
        return
      }
      const what = readFor(row, shown)
      const id = `${day}|${row.key}`
      const at = `${listKey}|${day}`
      inflight.add(id)
      pace.current.budget -= 1
      const from = shiftDay(day, -(what === 'oi' ? OI_DAYS : YEAR_DAYS))
      void loadDailyBars(apiKey, row.symbol, row.exchange, from, shiftDay(day, -1)).then((bars) => {
        inflight.delete(id)
        if (bars === null) {
          setFailed((before) => ({
            at,
            keys: new Set(before.at === at ? before.keys : []).add(row.key),
          }))
          return
        }
        keep(
          day,
          row.key,
          what === 'oi'
            ? { oi: bars.slice(-6).map((bar): [string, number | null] => [bar.day, bar.oi]) }
            : { year: yearBefore(bars, day) }
        )
        setVersion((n) => n + 1)
      })
    }
    const start = () => {
      if (timer !== null) return
      step()
      if (due() !== undefined) timer = setInterval(step, 1000 / READS_PER_SECOND)
    }
    poke.current = start
    start()
    return () => {
      if (timer !== null) clearInterval(timer)
      poke.current = () => {}
    }
  }, [apiKey, order, shownKey, day, failedNow, listKey])

  const minute = Math.floor(now / 60_000)
  // biome-ignore lint/correctness/useExhaustiveDependencies: the session moves on by the minute at most
  const sessions = useMemo(() => {
    const found: Record<string, string | null> = {}
    for (const exchange of Object.keys(calendars))
      found[exchange] = oiSession(now, calendars[exchange])
    return found
  }, [calendars, minute])

  // Rebuilt only when a read lands, a list or a figure changes, or the session moves on; never per tick.
  // biome-ignore lint/correctness/useExhaustiveDependencies: `order` and `version` name what the map is built from
  return useMemo(() => {
    const held = stored(day)
    const result = new Map<string, RowDaily>()
    for (const row of wanted) {
      const entry = held[row.key]
      const session = sessions[row.exchange]
      if (!entry) result.set(row.key, { state: failedNow.has(row.key) ? 'failed' : 'reading' })
      else if (entry.year !== undefined) result.set(row.key, { state: 'ok', year: entry.year })
      else if (session === undefined) result.set(row.key, { state: 'reading' })
      else if (session === null) result.set(row.key, { state: 'failed' })
      else {
        const bars = (entry.oi ?? []).map(([d, oi]) => ({ ...EMPTY_BAR, day: d, oi }))
        result.set(row.key, {
          state: 'ok',
          prevOi: previousOi(bars, session),
          listed: listedBefore(bars, session),
        })
      }
    }
    return result
  }, [order, version, failedNow, sessions, day])
}

const NONE: ReadonlySet<string> = new Set()
const EMPTY_BAR = { open: null, high: null, low: null, close: null, volume: null }

/** Forget this visit's daily figures. For tests. */
export function resetDailyFigures(): void {
  memory.clear()
  inflight.clear()
}
