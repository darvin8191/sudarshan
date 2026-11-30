/**
 * The daily closes behind the IV tab's context card (M11.10, N2.1): India VIX's and the
 * underlying's, 400 days to yesterday, through `/api/v1/history`.
 *
 * Each is read at most once per day in India on this phone, when the IV tab first opens, and kept
 * in `localStorage['sudarshan-vol-daily:<YYYY-MM-DD>']` (earlier days are dropped). Storage that
 * refuses keeps them in memory for the visit. A read that fails says so and is tried again only
 * when the tab is opened again, or on a new day. Nothing here runs on a timer: daily closes are a
 * first snapshot, and India VIX now comes from the page's own subscription (rule 7).
 */
import { useEffect, useMemo, useState } from 'react'
import { loadDailyBars } from '@/sudarshan/chart/api'
import { useIstDay } from '@/sudarshan/dashboard/MarketCalendar'
import type { DayClose } from './volContext'

export const STORE_PREFIX = 'sudarshan-vol-daily:'
/** How far back the year is read: 252 sessions and room for holidays. */
const SPAN_DAYS = 400

export type Closes =
  | { state: 'reading' }
  | { state: 'failed' }
  | { state: 'ok'; closes: DayClose[] }

type DayStore = Record<string, Array<[string, number]>>

/** What this visit holds, by day, whatever storage does. */
const memory = new Map<string, DayStore>()
/** One read per instrument per day, however many cards ask at once. */
const inflight = new Map<string, Promise<DayClose[] | null>>()

const shift = (day: string, days: number) =>
  new Date(Date.parse(`${day}T12:00:00Z`) + days * 86_400_000).toISOString().slice(0, 10)

function stored(day: string): DayStore {
  const held = memory.get(day)
  if (held) return held
  let found: DayStore = {}
  try {
    const text = window.localStorage.getItem(STORE_PREFIX + day)
    const parsed = text ? (JSON.parse(text) as unknown) : null
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) found = parsed as DayStore
  } catch {
    // storage refused: this visit's memory is all there is
  }
  memory.set(day, found)
  return found
}

function keep(day: string, key: string, closes: DayClose[]): void {
  const next = {
    ...stored(day),
    [key]: closes.map((each): [string, number] => [each.day, each.close]),
  }
  memory.set(day, next)
  for (const other of memory.keys()) if (other !== day) memory.delete(other)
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

function held(day: string, key: string): DayClose[] | null {
  const rows = stored(day)[key]
  if (!Array.isArray(rows)) return null
  return rows
    .filter((row) => Array.isArray(row) && typeof row[0] === 'string' && Number(row[1]) > 0)
    .map(([d, close]) => ({ day: d, close: Number(close) }))
}

function read(apiKey: string, symbol: string, exchange: string, day: string) {
  const key = `${exchange}:${symbol}`
  const id = `${day}|${key}`
  let pending = inflight.get(id)
  if (!pending) {
    pending = loadDailyBars(apiKey, symbol, exchange, shift(day, -SPAN_DAYS), shift(day, -1))
      .then((bars) => {
        if (bars === null) return null
        const closes = bars.flatMap((bar) =>
          bar.close !== null ? [{ day: bar.day, close: bar.close }] : []
        )
        keep(day, key, closes)
        return closes
      })
      .finally(() => inflight.delete(id))
    inflight.set(id, pending)
  }
  return pending
}

/**
 * The daily closes of each instrument (EXCHANGE:SYMBOL), read as said above while `enabled`.
 * The map names every instrument asked for.
 */
export function useDailyCloses(
  apiKey: string | null,
  instruments: readonly { symbol: string; exchange: string }[],
  enabled = true
): ReadonlyMap<string, Closes> {
  const day = useIstDay()
  const wanted = instruments.map((each) => `${each.exchange}:${each.symbol}`).join(',')
  const [found, setFound] = useState<{ day: string; byKey: Record<string, Closes> }>({
    day,
    byKey: {},
  })
  useEffect(() => {
    if (!enabled || !apiKey || wanted === '') return
    let alive = true
    const now: Record<string, Closes> = {}
    for (const key of wanted.split(',')) {
      const closes = held(day, key)
      now[key] = closes ? { state: 'ok', closes } : { state: 'reading' }
    }
    setFound({ day, byKey: now })
    for (const key of wanted.split(',')) {
      if (now[key].state === 'ok') continue
      const at = key.indexOf(':')
      void read(apiKey, key.slice(at + 1), key.slice(0, at), day).then((closes) => {
        if (!alive) return
        const answer: Closes = closes ? { state: 'ok', closes } : { state: 'failed' }
        setFound((before) =>
          before.day === day ? { day, byKey: { ...before.byKey, [key]: answer } } : before
        )
      })
    }
    return () => {
      alive = false
    }
  }, [apiKey, day, wanted, enabled])
  return useMemo(() => {
    const map = new Map<string, Closes>()
    for (const key of wanted === '' ? [] : wanted.split(','))
      map.set(key, (found.day === day ? found.byKey[key] : undefined) ?? { state: 'reading' })
    return map
  }, [found, day, wanted])
}

/** Forget this visit's closes. For tests. */
export function resetDailyCloses(): void {
  memory.clear()
  inflight.clear()
}
