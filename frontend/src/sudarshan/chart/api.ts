/**
 * The few requests the phone chart makes outside the chart itself: the key
 * and stream address every chart uses, an instrument's contract details, the
 * timeframes the broker offers, and symbol search. Each resolves to null or
 * an empty list on failure, and the page says what that means; none of them
 * throws.
 */
import { type IntervalData, type IntervalGroup, intervalGroups } from '@/lib/trading/intervals'
import type { SearchRow } from '@/lib/trading/terminal'
import { OI_DAYS, oiSession, previousOi, shiftDay } from '@/sudarshan/watchlist/dailyFigures'

export interface FeedConfig {
  apiKey: string
  wsUrl: string
}

/** The API key and stream address, as the /trading page reads them. */
export async function loadFeedConfig(): Promise<FeedConfig | null> {
  try {
    const [keyRes, cfgRes] = await Promise.all([
      fetch('/api/websocket/apikey', { credentials: 'same-origin' }).then((r) => r.json()),
      fetch('/api/websocket/config', { credentials: 'same-origin' }).then((r) => r.json()),
    ])
    if (keyRes?.status !== 'success' || typeof keyRes.api_key !== 'string' || !keyRes.api_key)
      return null
    const wsUrl =
      typeof cfgRes?.websocket_url === 'string' && cfgRes.websocket_url
        ? cfgRes.websocket_url
        : 'ws://127.0.0.1:8765'
    return { apiKey: keyRes.api_key, wsUrl }
  } catch {
    return null
  }
}

/** The answer's data; `missing` when the server said it has no such thing (404); null when not read. */
async function ask<T>(
  path: string,
  body: Record<string, unknown>
): Promise<{ data: T } | 'missing' | null> {
  try {
    const res = await fetch(`/api/v1/${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
    const json = (await res.json()) as { status?: string; data?: T }
    if (res.status === 404 && json.status === 'error') return 'missing'
    return res.ok && json.status !== 'error' && json.data !== undefined ? { data: json.data } : null
  } catch {
    return null
  }
}

async function post<T>(path: string, body: Record<string, unknown>): Promise<T | null> {
  const answer = await ask<T>(path, body)
  return answer && answer !== 'missing' ? answer.data : null
}

/** The contract facts an order ticket needs. */
export interface InstrumentInfo {
  name: string
  lotSize: number
  tickSize: number
}

/** The master's facts for an instrument; `unlisted` when the master does not list it (TD2). */
export async function loadInstrument(
  apiKey: string,
  symbol: string,
  exchange: string
): Promise<InstrumentInfo | 'unlisted' | null> {
  const answer = await ask<Record<string, unknown>>('symbol', { apikey: apiKey, symbol, exchange })
  if (answer === 'missing') return 'unlisted'
  const data = answer?.data
  if (!data) return null
  return {
    name: typeof data.name === 'string' ? data.name : '',
    lotSize: Number(data.lotsize) > 0 ? Number(data.lotsize) : 1,
    tickSize: Number(data.tick_size) > 0 ? Number(data.tick_size) : 0.05,
  }
}

/**
 * The expiry days the master lists for an underlying's futures or options, nearest first and
 * none already past ("24-NOV-26"; the server drops those); null when not read (TD2).
 */
export async function loadExpiries(
  apiKey: string,
  symbol: string,
  exchange: string,
  kind: 'futures' | 'options'
): Promise<string[] | null> {
  const data = await post<unknown>('expiry', {
    apikey: apiKey,
    symbol,
    exchange,
    instrumenttype: kind,
  })
  return Array.isArray(data) ? data.filter((day): day is string => typeof day === 'string') : null
}

/** The timeframes the broker offers, grouped as the terminal groups them; null when not read. */
export async function loadIntervals(apiKey: string): Promise<IntervalGroup[] | null> {
  const data = await post<IntervalData>('intervals', { apikey: apiKey })
  const groups = data ? intervalGroups(data) : []
  return groups.length ? groups : null
}

/** The date in India of an instant, YYYY-MM-DD. */
const indiaDay = (ms: number) => new Date(ms + 19_800_000).toISOString().slice(0, 10)

/** One daily candle: the date in India it belongs to, and each figure (null when not sent). */
export interface DailyBar {
  day: string
  open: number | null
  high: number | null
  low: number | null
  close: number | null
  volume: number | null
  oi: number | null
}

const figure = (value: unknown, zero = false): number | null => {
  const n = Number(value)
  return value !== null && value !== undefined && Number.isFinite(n) && (zero ? n >= 0 : n > 0)
    ? n
    : null
}

/**
 * Daily candles from `fromDay` to `toDay` (dates in India, both included), oldest first, from
 * `/api/v1/history`; null when they could not be read. A first snapshot, never read on a timer
 * (rule 7). Callers end at yesterday: a day that has not closed is not a daily candle (OpenAlgo
 * would make today's from a quote). Shared by the IV tab (N2.1) and the watchlist (N4.3).
 */
export async function loadDailyBars(
  apiKey: string,
  symbol: string,
  exchange: string,
  fromDay: string,
  toDay: string
): Promise<DailyBar[] | null> {
  const rows = await post<Array<Record<string, unknown>>>('history', {
    apikey: apiKey,
    symbol,
    exchange,
    interval: 'D',
    start_date: fromDay,
    end_date: toDay,
  })
  if (!Array.isArray(rows)) return null
  const bars = new Map<string, DailyBar>()
  for (const row of rows) {
    const stamp = Number(row.timestamp ?? row.time)
    if (!Number.isFinite(stamp) || stamp <= 0) continue
    const day = indiaDay(stamp > 1e12 ? stamp : stamp * 1000)
    if (day < fromDay || day > toDay) continue
    bars.set(day, {
      day,
      open: figure(row.open),
      high: figure(row.high),
      low: figure(row.low),
      close: figure(row.close),
      volume: figure(row.volume, true),
      oi: figure(row.oi, true),
    })
  }
  return [...bars.values()].sort((a, b) => (a.day < b.day ? -1 : a.day > b.day ? 1 : 0))
}

/**
 * A contract's open interest at the close of the session before the one its open interest now
 * belongs to (C9, N4.3): today's once today's session has opened, else the last session's, from
 * the exchange's calendar. So on a Saturday, a holiday or before the open the header shows the
 * last session's change, not 0 against that session's own close. Read when the chart opens and
 * again when the market opens or closes, never on a timer. Null when history carries none, or
 * the calendar cannot be read.
 */
export async function loadPreviousOi(
  apiKey: string,
  symbol: string,
  exchange: string,
  now = Date.now()
): Promise<number | null> {
  const today = indiaDay(now)
  const [bars, calendar] = await Promise.all([
    loadDailyBars(apiKey, symbol, exchange, shiftDay(today, -OI_DAYS), shiftDay(today, -1)),
    // Loaded here and not with the module: the watchlist and the options page read daily bars too.
    import('@/lib/trading/sessionHours').then(
      ({ sessionCalendarFor }) => sessionCalendarFor(exchange, apiKey),
      () => null
    ),
  ])
  const session = oiSession(now, calendar)
  return bars && session ? previousOi(bars, session) : null
}

/** Broker symbols matching what was typed, for the shared search dialog. */
export async function searchSymbols(
  apiKey: string,
  query: string,
  exchange?: string,
  limit = 30
): Promise<SearchRow[]> {
  const rows = await post<SearchRow[]>('search', {
    apikey: apiKey,
    query,
    ...(exchange ? { exchange } : {}),
  })
  return Array.isArray(rows) ? rows.slice(0, limit) : []
}
