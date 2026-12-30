/**
 * SUDARSHAN M4.15 M4.1 (v0.26.0): the one rule for a session's closing value, on the vectors the
 * server's own test runs (`sudarshan/tests/closing_value_vectors.json`), with the real live-bar
 * builder and the real marker; then what the vectors cannot say: history read again, a computed
 * chart's legs, and a value handed over once.
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { type Bar, SessionCalendar } from 'openalgo-charts'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { feedWords } from '@/sudarshan/dashboard/LiveLine'
import type { FeedLine } from '@/sudarshan/dashboard/live'
import {
  type ClosingFacts,
  ClosingValue,
  combinationSession,
  isIndexVenue,
  sharedClosing,
  withoutIndexCount,
} from './closingValue'
import { resetInstrumentSessions } from './instrumentSession'
import { insertLiveBar, LiveBarBuilder, upsertLiveBar } from './liveBars'
import { LiveStatusTracker } from './liveStatus'

interface WindowText {
  from: string
  until: string
  day?: string
  holds_until?: string | null
}
interface Case {
  name: string
  at: string
  symbol: string
  exchange: string
  facts: { closing: WindowText | null; last_closing: WindowText | null }
  /** A price an open chart had from the stream before (v0.30.1). */
  seen?: { value: number; time: string }
  price: { value: number; time?: string; previous_close?: number }
  closes: { day: string; value: number } | null
  marker: string | null
}
const VECTORS = JSON.parse(
  readFileSync(
    join(process.cwd(), '..', 'sudarshan', 'tests', 'closing_value_vectors.json'),
    'utf8'
  )
) as { cases: Case[] }

/** UTC seconds of a time in India written as 2026-12-10T15:44:49. */
const sec = (text: string) =>
  Date.parse(`${text.length === 16 ? `${text}:00` : text}Z`) / 1000 - 19_800
const windowOf = (text: WindowText | null) =>
  text && { from: sec(text.from), until: sec(text.until) }
const factsOf = (facts: Case['facts']): ClosingFacts => ({
  closing: windowOf(facts.closing),
  lastClosing: facts.last_closing && {
    from: sec(facts.last_closing.from),
    until: sec(facts.last_closing.until),
    day: String(facts.last_closing.day),
    holdsUntil: facts.last_closing.holds_until ? sec(facts.last_closing.holds_until) : null,
  },
})

const VALUE_1529 = 25_885.85
const SESSIONS = [
  '2026-12-04',
  '2026-12-07',
  '2026-12-08',
  '2026-12-09',
  '2026-12-10',
  '2026-12-11',
]
const nse = () => new SessionCalendar({ timezone: 'Asia/Kolkata', sessions: ['0915-1530:23456'] })

/** Five-minute history as Upstox gives it: each session ends at its 15:29 value. */
function historyUntil(now: number): Bar[] {
  const bars: Bar[] = []
  for (const day of SESSIONS)
    for (let t = sec(`${day}T09:15`); t < sec(`${day}T15:30`) && t <= now; t += 300)
      bars.push({ time: t, open: 25_880, high: 25_890, low: 25_870, close: VALUE_1529 })
  return bars
}

/** A chart of the case's instrument as its host opens it: history drawn, the live bar seeded. */
function chartAt(now: number, facts: ClosingFacts, exchange: string, interval = '5m') {
  const bars = historyUntil(now)
  const builder = new LiveBarBuilder({ interval, session: nse() })
  builder.seed(bars[bars.length - 1], now)
  const closing = new ClosingValue()
  const status = new LiveStatusTracker({
    exchange,
    onChange: () => {},
    now: () => now * 1000,
    setTimer: () => 1,
    clearTimer: () => {},
  })
  status.reset(exchange)
  status.setCalendar(nse())
  status.setTransport('live')
  closing.setFacts(facts, isIndexVenue(exchange), builder, status)
  const apply = () => {
    const update = closing.close(builder, bars)
    if (update?.previous) insertLiveBar(bars, update.previous)
    if (update) upsertLiveBar(bars, update.bar)
    return update
  }
  return { bars, builder, closing, status, apply }
}

const words = (line: FeedLine, now: number) =>
  line.kind === 'live' ? 'Real-time' : line.kind === 'idle' ? '' : feedWords(line, now * 1000)

afterEach(() => {
  vi.unstubAllGlobals()
  resetInstrumentSessions()
})

describe("a session's closing value (vectors shared with the server)", () => {
  it.each(VECTORS.cases.map((each) => [each.name, each] as const))('%s', (_name, each) => {
    const now = sec(each.at)
    const { bars, closing, status, apply } = chartAt(now, factsOf(each.facts), each.exchange)
    const before = bars.map((bar) => ({ ...bar }))
    const own = each.price.time === undefined ? null : sec(each.price.time)
    if (each.seen) {
      const seen = sec(each.seen.time)
      status.noteTick(seen, true, seen, each.seen.value)
    }
    status.noteTick(own ?? now, own !== null, own, each.price.value)
    closing.note(
      each.price.value,
      own ?? now,
      own === null ? undefined : { prevClose: each.price.previous_close, prevCloseTime: own }
    )
    apply()
    const target = each.closes ? sec(`${each.closes.day}T15:25`) : null
    expect(bars.map((bar) => bar.time)).toEqual(before.map((bar) => bar.time))
    for (const [i, bar] of bars.entries())
      expect(bar.close, new Date(bar.time * 1000).toISOString()).toBe(
        bar.time === target ? each.closes?.value : before[i].close
      )
    if (each.marker !== null) expect(words(status.status().line, now)).toBe(each.marker)
    status.destroy()
  })
})

describe('the closing value of the day before, once a new session has begun (v0.26.0)', () => {
  const MORNING = VECTORS.cases.find((each) => each.name.startsWith('Fri 10:00')) as Case
  const thursday = sec('2026-12-10T15:25')

  it('stays on the candle when history is read again, whichever bars the read brings', () => {
    const now = sec(MORNING.at)
    const { bars, builder, closing, apply } = chartAt(now, factsOf(MORNING.facts), 'NSE_INDEX')
    closing.note(26_010, now, { prevClose: 25_931.5, prevCloseTime: now })
    expect(apply()?.previous).toMatchObject({ time: thursday, close: 25_931.5, high: 25_931.5 })
    // The day goes on: two more candles, then the whole of history once more, ending at 15:29.
    builder.onTick({ time: sec('2026-12-11T10:05:01'), price: 26_020 })
    builder.onTick({ time: sec('2026-12-11T10:10:01'), price: 26_030 })
    const again = builder.mergeSnapshot(historyUntil(sec('2026-12-11T10:10:30')))
    expect(again.find((bar) => bar.time === thursday)).toMatchObject({ close: 25_931.5 })
    expect(again.filter((bar) => bar.close === 25_931.5)).toHaveLength(1)
    // Only the tail read again, or nothing of Thursday in it: nothing else moves.
    const tail = historyUntil(sec('2026-12-11T10:10:30')).slice(-3)
    expect(builder.mergeSnapshot(tail).some((bar) => bar.close === 25_931.5)).toBe(false)
    expect(bars.at(-1)?.time).toBe(sec('2026-12-11T10:00'))
  })

  it('a chart open since before the pre-open keeps it through the session too', () => {
    const at = VECTORS.cases.find((each) => each.name.startsWith('Fri 08:45, the next')) as Case
    const now = sec(at.at)
    const { builder, closing, apply } = chartAt(now, factsOf(at.facts), 'NSE_INDEX')
    closing.note(25_931.5, sec('2026-12-10T15:44:49'))
    expect(apply()?.bar).toMatchObject({ time: thursday, close: 25_931.5 })
    for (const [time, price] of [
      ['09:15:01', 26_000],
      ['09:20:01', 26_005],
      ['09:25:01', 26_010],
    ] as const)
      builder.onTick({ time: sec(`2026-12-11T${time}`), price })
    const again = builder.mergeSnapshot(historyUntil(sec('2026-12-11T09:25:30')))
    expect(again.find((bar) => bar.time === thursday)).toMatchObject({ close: 25_931.5 })
  })

  it.each([
    ['1m', '2026-12-10T15:29', '2026-12-11T10:00'],
    ['15m', '2026-12-10T15:15', '2026-12-11T10:00'],
    ['1h', '2026-12-10T15:15', '2026-12-11T09:15'],
    ['D', '2026-12-10T00:00', '2026-12-11T00:00'],
    ['W', '2026-11-30T00:00', '2026-12-07T00:00'],
  ])("%s: the last session's own candle, and never today's price", (interval, last, today) => {
    const now = sec(MORNING.at)
    const candle = (time: string): Bar => ({
      time: sec(time),
      open: 25_880,
      high: 25_890,
      low: 25_870,
      close: VALUE_1529,
    })
    const bars = [candle(last), candle(today)]
    const builder = new LiveBarBuilder({ interval, session: nse() })
    builder.seed(bars[1], now)
    const closing = new ClosingValue()
    closing.setFacts(factsOf(MORNING.facts), true, builder)
    closing.note(26_010, now, { prevClose: 25_931.5, prevCloseTime: now })
    const update = closing.close(builder, bars)
    if (interval === 'W') {
      // History's week ends with Thursday until a price of today is laid on it.
      expect(update?.bar).toMatchObject({ time: sec(today), close: 25_931.5 })
      builder.onTick({ time: now, price: 26_010 })
      expect(builder.current()).toMatchObject({ time: sec(today), close: 26_010 })
      expect(closing.close(builder, bars)).toBeNull()
    } else {
      expect(update?.previous).toMatchObject({ time: sec(last), close: 25_931.5 })
      expect(update?.bar).toMatchObject({ time: sec(today), close: VALUE_1529 })
    }
  })

  it('is handed to a chart once, and again to one built anew for another timeframe', () => {
    const now = sec(MORNING.at)
    const { builder, closing, apply } = chartAt(now, factsOf(MORNING.facts), 'NSE_INDEX')
    const frame = { prevClose: 25_931.5, prevCloseTime: now }
    expect(closing.note(26_010, now, frame)).toBe(true)
    expect(apply()).not.toBeNull()
    expect(closing.note(26_011, now + 1, { ...frame, prevCloseTime: now + 1 })).toBe(false)
    expect(closing.close(builder, historyUntil(now))).toBeNull()
    const bars = historyUntil(now)
    const next = new LiveBarBuilder({ interval: '5m', session: nse() })
    next.seed(bars[bars.length - 1], now)
    next.setClosing(null, factsOf(MORNING.facts).lastClosing)
    expect(closing.close(next, bars)?.previous).toMatchObject({ time: thursday, close: 25_931.5 })
  })

  it("never lends a previous close another frame's time", () => {
    const now = sec('2026-12-11T09:05:00')
    const { closing, apply } = chartAt(now, factsOf(MORNING.facts), 'NSE_INDEX')
    // The value of Thursday beside Wednesday's close; then a pre-open price with no close of its own.
    closing.note(25_931.5, sec('2026-12-10T15:44:49'), {
      prevClose: 25_840,
      prevCloseTime: sec('2026-12-10T15:44:49'),
    })
    expect(
      closing.note(26_002.55, now, {
        prevClose: 25_840,
        prevCloseTime: sec('2026-12-10T15:44:49'),
      })
    ).toBe(false)
    expect(apply()).toBeNull()
  })

  it('forgets the last instrument, and keeps the price of the same one', () => {
    const now = sec('2026-12-11T08:45:00')
    const { closing } = chartAt(now, factsOf(MORNING.facts), 'NSE_INDEX')
    closing.begin('NSE_INDEX:NIFTY')
    closing.setFacts(factsOf(MORNING.facts), true, null)
    expect(closing.wanted(now)).toBe(true) // no price yet: a quote is worth asking for
    closing.note(25_931.5, now)
    expect(closing.wanted(now)).toBe(false)
    closing.begin('NSE_INDEX:NIFTY')
    expect(closing.wanted(now)).toBe(false)
    closing.begin('NSE_INDEX:BANKNIFTY')
    expect(closing.wanted(now)).toBe(false) // the new one's facts are not here yet
    closing.setFacts(factsOf(MORNING.facts), true, null)
    expect(closing.wanted(now)).toBe(true)
    expect(closing.wanted(sec('2026-12-11T10:00:00'))).toBe(false) // market hours: never asked
  })
})

describe("a share's previous close, against the candle it would close (v0.28.0)", () => {
  const PREOPEN = VECTORS.cases.find((each) => each.name.startsWith('Fri 09:05, a share')) as Case
  const now = sec(PREOPEN.at)
  const frame = (prevClose: number) => ({ prevClose, prevCloseTime: now })

  it('waits for history, and is asked again with the next price', () => {
    const { bars, builder, closing } = chartAt(now, factsOf(PREOPEN.facts), 'NSE')
    expect(closing.note(26_002, now, frame(25_931.5))).toBe(true)
    expect(closing.close(builder, [])).toBeNull()
    expect(closing.note(26_003, now + 1, frame(25_931.5))).toBe(true)
    expect(closing.close(builder, bars)?.bar).toMatchObject({ close: 25_931.5 })
    expect(closing.note(26_004, now + 2, frame(25_931.5))).toBe(false)
  })

  it('is taken up to 2% away on either side, and one refused is not asked about on every tick', () => {
    for (const [previous, taken] of [
      [VALUE_1529 / 1.0199, true],
      [VALUE_1529 / 1.021, false],
      [VALUE_1529 * 1.0199, true],
      [VALUE_1529 * 1.021, false],
    ] as const) {
      const { closing, apply } = chartAt(now, factsOf(PREOPEN.facts), 'NSE')
      closing.note(26_002, now, frame(previous))
      expect(apply() !== null, `${previous}`).toBe(taken)
      expect(closing.note(26_003, now + 1, frame(previous))).toBe(false)
    }
  })
})

describe('what an index and a combination of legs give the rule', () => {
  it('takes the counts off an index alone', () => {
    expect(withoutIndexCount(true, { ltp: 1, dayVolume: 0, ltq: 0 })).toEqual({
      ltp: 1,
      dayVolume: undefined,
      ltq: undefined,
    })
    expect(withoutIndexCount(false, { ltp: 1, dayVolume: 0, ltq: 5 })).toEqual({
      ltp: 1,
      dayVolume: 0,
      ltq: 5,
    })
  })

  it('shares a window every leg has, and none when one differs or has none', () => {
    const facts = factsOf(VECTORS.cases[4].facts)
    expect(sharedClosing([facts, facts])).toEqual(facts)
    expect(sharedClosing([facts, { closing: null, lastClosing: null }])).toEqual({
      closing: null,
      lastClosing: null,
    })
    expect(sharedClosing([facts, null])).toEqual({ closing: null, lastClosing: null })
    expect(sharedClosing([])).toEqual({ closing: null, lastClosing: null })
  })

  it('asks each leg of the cash market once, and nothing for legs that have no closing value', async () => {
    const asked: string[] = []
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        asked.push(String(new URL(url, 'http://test.invalid').searchParams.get('symbol')))
        return {
          ok: true,
          json: async () => ({
            status: 'success',
            data: {
              day: '2026-12-11',
              stops_at: null,
              closing: {
                from: sec('2026-12-11T15:30') * 1000,
                until: sec('2026-12-11T15:45') * 1000,
              },
            },
          }),
        }
      })
    )
    const indices = [
      { symbol: 'NIFTY', exchange: 'NSE_INDEX' },
      { symbol: 'BANKNIFTY', exchange: 'NSE_INDEX' },
    ]
    const both = await combinationSession(indices)
    expect(both?.closing).toEqual({ from: sec('2026-12-11T15:30'), until: sec('2026-12-11T15:45') })
    await combinationSession(indices)
    expect(asked).toEqual(['NIFTY', 'BANKNIFTY'])
    expect(
      await combinationSession([
        { symbol: 'NIFTY', exchange: 'NSE_INDEX' },
        { symbol: 'NIFTY29DEC26FUT', exchange: 'NFO' },
      ])
    ).toBeNull()
    expect(await combinationSession([])).toBeNull()
    expect(asked).toEqual(['NIFTY', 'BANKNIFTY'])
  })
})
