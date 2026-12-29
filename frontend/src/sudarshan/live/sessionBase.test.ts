/**
 * The previous close a change is measured from (v0.26.0). `previous_close_vectors.json` is shared
 * with the Python side (`cp_close`): `frames` says what one frame's field names, `days` what a row
 * shows from it through a day, a night and the next pre-open.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { SymbolData } from '@/lib/MarketDataManager'
import vectors from '../../../../sudarshan/tests/previous_close_vectors.json'
import {
  baseShown,
  betterBase,
  closeBefore,
  MAX_KEPT,
  readBase,
  SessionBases,
  STORE_KEY,
  sessionBases,
  sessionOf,
  tradedAt,
} from './sessionBase'

const ist = (day: number, h: number, m: number, s = 0) =>
  Date.UTC(2026, 11, day, h, m, s) - 19_800_000

interface Frame {
  at: number
  traded_at: number | null
  level: number | null
  prev_close: number | null
  open: boolean | null
}
interface Step extends Frame {
  change_percent: number | null
  session: string | null
  ask: boolean
  quote?: { ltp: number; prev_close: number }
}
type Candles = { candles: Array<[string, number]> }

const line = (
  symbol: string,
  exchange: string,
  each: Frame,
  source: 'websocket' | 'rest' = 'websocket'
): SymbolData => ({
  symbol,
  exchange,
  data: {
    ltp: each.level ?? undefined,
    prev_close: each.prev_close ?? undefined,
    last_trade_time: each.traded_at ?? undefined,
  },
  lastUpdate: each.at,
  updateSource: source,
})
const quoteOf = (ltp: number, prev_close: number, at: number) => ({
  quote: { ltp, prev_close, open: 0, high: 0, low: 0, volume: 0, oi: 0, bid: 0, ask: 0 },
  at,
})

/** One close, before every session of these tests. */
const BARS = [{ day: '2026-12-11', close: 100 }]

beforeEach(() => sessionBases.reset())
afterEach(() => {
  vi.useRealTimers()
  sessionBases.reset()
})

describe('what one previous close names (vectors shared with cp_close)', () => {
  it.each(vectors.frames.map((each) => [each.name, each] as const))('%s', (_name, each) => {
    const base = readBase({
      level: each.level,
      prevClose: each.prev_close,
      tradedAt: each.traded_at,
      at: each.at,
      open: each.open,
      index: each.index === true,
    })
    expect(base?.session ?? null).toBe(each.session)
    if (each.session !== null) expect(base?.close).toBe(each.prev_close)
  })
})

describe('the change a row shows, step by step (vectors)', () => {
  it.each(vectors.days.map((each) => [each.name, each] as const))('%s', (_name, day) => {
    let last: string | null = null
    for (const step of day.steps as Array<Step | Candles>) {
      if ('candles' in step) {
        const bars = step.candles.map(([each, value]) => ({ day: each, close: value }))
        sessionBases.settle(`${day.exchange}:${day.symbol}`, last as string, bars)
        continue
      }
      const shown = baseShown({
        symbol: day.symbol,
        exchange: day.exchange,
        line: step.level === null ? undefined : line(day.symbol, day.exchange, step),
        snapshot: step.quote && quoteOf(step.quote.ltp, step.quote.prev_close, step.at),
        open: step.open,
        now: step.at,
      })
      const level = step.level ?? (step.quote?.ltp as number)
      const change = shown.close === null ? null : ((level - shown.close) / shown.close) * 100
      const at = new Date(step.at + 19_800_000).toISOString()
      if (step.change_percent === null) expect(change, at).toBeNull()
      else expect(change, at).toBeCloseTo(step.change_percent, 3)
      expect(shown.session, at).toBe(step.session)
      expect(shown.ask, at).toBe(step.ask)
      last = shown.session
    }
  })
})

describe('which base of a session stands', () => {
  const held = { session: '2026-12-17', close: 100, from: 'session' } as const

  it('the session itself, then the candles, then a field read while shut; the first of those', () => {
    const candles = { ...held, close: 99, from: 'candles' } as const
    const shut = { ...held, close: 98, from: 'shut' } as const
    expect(betterBase(shut, candles, 105)).toBe(candles)
    expect(betterBase(candles, held, 105)).toBe(held)
    expect(betterBase(held, candles, 105)).toBe(held)
    expect(betterBase(shut, { ...shut, close: 97 }, 105)).toBe(shut)
  })

  it('in the session the newest, but never one that has become the price itself', () => {
    expect(betterBase(held, { ...held, close: 101 }, 105)).toMatchObject({ close: 101 })
    expect(betterBase(held, { ...held, close: 105 }, 105)).toBe(held)
  })
})

describe('the session a price belongs to', () => {
  it('today while the exchange trades, whenever the price traded', () => {
    expect(sessionOf({ tradedAt: ist(15, 15, 0), now: ist(17, 11, 0), open: true })).toBe(
      '2026-12-17'
    )
  })

  it("the price's own day while it is shut, or the exchange's last session if that is newer", () => {
    const shut = { tradedAt: ist(16, 15, 19), now: ist(17, 20, 0), open: false }
    expect(sessionOf(shut)).toBe('2026-12-16')
    expect(sessionOf({ ...shut, ran: '2026-12-17' })).toBe('2026-12-17')
    expect(sessionOf({ ...shut, ran: '2026-12-15' })).toBe('2026-12-16')
  })

  it("a quote alone names no day but the day's facts: today's session, or the one before today", () => {
    const quote = { tradedAt: null, now: ist(17, 20, 0), open: false }
    expect(sessionOf(quote)).toBeNull()
    expect(sessionOf({ ...quote, openedToday: true })).toBe('2026-12-17')
    expect(sessionOf({ ...quote, openedToday: false })).toBe('before:2026-12-17')
  })
})

describe('the last daily close before a session', () => {
  const bars = [
    { day: '2026-12-16', close: 103 },
    { day: '2026-12-14', close: 101 },
    { day: '2026-12-15', close: null },
  ]

  it('skips a day without a close and never takes the session itself', () => {
    expect(closeBefore(bars, '2026-12-17')).toBe(103)
    expect(closeBefore(bars, '2026-12-16')).toBe(101)
    expect(closeBefore(bars, '2026-12-14')).toBeNull()
  })

  it('for the session before a day: the close before its own', () => {
    expect(closeBefore(bars, 'before:2026-12-17')).toBe(101)
    expect(closeBefore(bars.slice(0, 1), 'before:2026-12-17')).toBeNull()
  })
})

describe('the store', () => {
  const key = 'NSE:SBIN'
  const inSession = { at: ist(17, 11, 0), traded_at: ist(17, 10, 59), open: true }

  it('a frame is judged once, by the market as it was when it came', () => {
    const store = new SessionBases()
    // At 08:50 the field is still the close before Wednesday's session.
    const early = line('SBIN', 'NSE', {
      at: ist(17, 8, 50),
      traded_at: ist(16, 15, 29),
      level: 824,
      prev_close: 800,
      open: false,
    })
    store.noteLine(key, early, false, ist(17, 8, 50))
    // The market opens and no new frame has come: the same frame is not today's base.
    store.noteLine(key, early, true, ist(17, 9, 15, 1))
    expect(store.of(key, '2026-12-17')).toBeNull()
    expect(store.of(key, '2026-12-16')).toMatchObject({ close: 800, from: 'shut' })
  })

  it("an old frame of an earlier day's trade is not taken for one the open market sent", () => {
    const store = new SessionBases()
    const early = line('SBIN', 'NSE', {
      at: ist(17, 8, 50),
      traded_at: ist(16, 15, 29),
      level: 824,
      prev_close: 800,
      open: true,
    })
    store.noteLine(key, early, true, ist(17, 9, 20))
    expect(store.of(key, '2026-12-17')).toBeNull()
  })

  it('a frame that came before the hours were known is judged again once they are', () => {
    const store = new SessionBases()
    const flat = line('SBIN', 'NSE', { ...inSession, level: 800, prev_close: 800 })
    store.noteLine(key, flat, null, ist(17, 11, 0))
    expect(store.of(key, '2026-12-17')).toBeNull()
    store.noteLine(key, flat, true, ist(17, 11, 0, 1))
    expect(store.of(key, '2026-12-17')).toMatchObject({ close: 800, from: 'session' })
  })

  it('is kept on the phone, and read back after a reload', () => {
    vi.useFakeTimers()
    const store = new SessionBases()
    store.noteLine(
      key,
      line('SBIN', 'NSE', { ...inSession, level: 824, prev_close: 800 }),
      true,
      ist(17, 11, 0)
    )
    expect(localStorage.getItem(STORE_KEY)).toBeNull() // written once, a second later
    vi.advanceTimersByTime(1000)
    expect(new SessionBases().of(key, '2026-12-17')).toEqual({
      session: '2026-12-17',
      close: 800,
      from: 'session',
    })
  })

  it('an unreadable or foreign saved value is nothing known, never a fault', () => {
    for (const saved of ['{', '[]', '{"NSE:SBIN":[{"session":1}]}', '{"NSE:SBIN":7}', 'null']) {
      localStorage.setItem(STORE_KEY, saved)
      expect(new SessionBases().of(key, '2026-12-17')).toBeNull()
    }
  })

  it(`keeps ${MAX_KEPT} instruments and three sessions of each, the oldest going first`, () => {
    const store = new SessionBases()
    for (let i = 0; i < MAX_KEPT + 5; i += 1) store.settle(`NSE:S${i}`, '2026-12-17', BARS)
    expect(store.of('NSE:S4', '2026-12-17')).toBeNull()
    expect(store.of('NSE:S5', '2026-12-17')).not.toBeNull()
    for (const day of ['14', '15', '16', '17']) store.settle(key, `2026-12-${day}`, BARS)
    expect(store.of(key, '2026-12-14')).toBeNull()
    expect(store.of(key, '2026-12-15')).not.toBeNull()
  })
})

describe('when the daily candles are asked for', () => {
  const at = ist(17, 9, 15, 1)
  const row = { symbol: 'SBIN', exchange: 'NSE', now: at }
  const early = line('SBIN', 'NSE', {
    at: ist(17, 8, 50),
    traded_at: ist(16, 15, 29),
    level: 824,
    prev_close: 800,
    open: true,
  })

  it('never as the market opens on a list read before it: its own read is on the way', () => {
    const old = quoteOf(824, 800, ist(17, 8, 50))
    expect(baseShown({ ...row, line: early, snapshot: old, open: true }).ask).toBe(false)
    expect(baseShown({ ...row, line: early, snapshot: undefined, open: true }).ask).toBe(false)
  })

  it('once a quote read in the session has come without a previous close', () => {
    const none = quoteOf(824, 0, at - 500)
    expect(baseShown({ ...row, line: undefined, snapshot: none, open: true })).toEqual({
      close: null,
      session: '2026-12-17',
      ask: true,
    })
    const whole = quoteOf(824, 800, at - 400)
    expect(baseShown({ ...row, line: undefined, snapshot: whole, open: true })).toEqual({
      close: 800,
      session: '2026-12-17',
      ask: false,
    })
  })

  it('not while the hours are not known, nor for a quote alone whose day is not known', () => {
    expect(baseShown({ ...row, line: early, snapshot: undefined, open: null })).toEqual({
      close: 800,
      session: '2026-12-16',
      ask: false,
    })
    sessionBases.reset()
    const alone = quoteOf(824, 0, at)
    expect(baseShown({ ...row, line: undefined, snapshot: alone, open: null }).ask).toBe(false)
    expect(baseShown({ ...row, line: undefined, snapshot: alone, open: false }).ask).toBe(false)
  })
})

describe('when the price in a line traded', () => {
  const each = {
    at: ist(17, 11, 0),
    traded_at: ist(17, 10, 59),
    level: 824,
    prev_close: 800,
    open: true,
  }

  it('is the trade time, under either name; a quote written into the line keeps only its own day', () => {
    expect(tradedAt(line('SBIN', 'NSE', each))).toBe(each.traded_at)
    expect(tradedAt({ ...line('SBIN', 'NSE', each), data: { ltp: 1, ltt: 5_000 } })).toBe(5_000)
    expect(tradedAt(line('SBIN', 'NSE', each, 'rest'))).toBe(each.traded_at)
    expect(tradedAt(line('SBIN', 'NSE', { ...each, at: ist(18, 11, 0) }, 'rest'))).toBeNull()
    expect(tradedAt(undefined)).toBeNull()
  })
})
