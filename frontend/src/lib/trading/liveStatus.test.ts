import { SessionCalendar } from 'openalgo-charts'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { type FeedLine, socketWait } from '@/sudarshan/dashboard/live'
import {
  type LiveStatus,
  LiveStatusTracker,
  liveDetail,
  needsMarker,
  opensAtWords,
  staleAfterMs,
} from './liveStatus'

const ist = (y: number, mo: number, d: number, h: number, mi: number, s = 0) =>
  Date.UTC(y, mo - 1, d, h, mi, s) - 19_800_000

const nse = () =>
  new SessionCalendar({
    timezone: 'Asia/Kolkata',
    sessions: ['0915-1530:23456'],
    exceptions: { '2026-10-21': [] },
  })

afterEach(() => {
  vi.useRealTimers()
})

describe('staleAfterMs', () => {
  it('is shortest for an index, then derivatives, then everything else', () => {
    expect(staleAfterMs('NSE_INDEX')).toBe(10_000)
    expect(staleAfterMs('BSE_INDEX')).toBe(10_000)
    expect(staleAfterMs('NFO')).toBe(15_000)
    expect(staleAfterMs('BFO')).toBe(15_000)
    expect(staleAfterMs('NSE')).toBe(30_000)
    expect(staleAfterMs('MCX')).toBe(30_000)
    expect(staleAfterMs('CDS')).toBe(30_000)
  })
})

describe('needsMarker', () => {
  it('marks every state but real-time, a first price awaited, and a fresh figure from history', () => {
    const at = 1_000
    const lines: Array<[FeedLine, boolean]> = [
      [{ kind: 'live' }, false],
      [{ kind: 'waiting' }, false],
      [{ kind: 'delayed', at, stale: false }, false],
      [{ kind: 'delayed', at, stale: true }, true],
      [{ kind: 'polling', at, stale: false }, true],
      [{ kind: 'connecting', at, stale: false, again: true }, true],
      [{ kind: 'connecting', at: null, stale: false, again: false }, true],
      [{ kind: 'closed' }, true],
    ]
    for (const [line, marked] of lines) expect(needsMarker(line)).toBe(marked)
  })
})

describe('LiveStatusTracker', () => {
  function track(exchange = 'NFO') {
    const seen: LiveStatus[] = []
    const tracker = new LiveStatusTracker({ exchange, onChange: (s) => seen.push(s) })
    const kinds = () =>
      seen.map(({ line }) =>
        line.kind === 'live' || line.kind === 'closed' || line.kind === 'waiting'
          ? line.kind
          : `${line.kind}${line.stale ? '-stale' : ''}`
      )
    return { tracker, seen, kinds }
  }

  it('is real-time while ticks arrive, stale on silence, and real-time again on the next tick', () => {
    vi.useFakeTimers()
    vi.setSystemTime(ist(2026, 10, 20, 10, 0))
    const { tracker, kinds } = track('NFO')
    // The order the terminal goes in: history loads, the hours arrive, the
    // stream signs in, the first tick lands.
    tracker.reset('NFO')
    tracker.setCalendar(nse())
    tracker.setTransport('live')
    tracker.noteTick()
    vi.advanceTimersByTime(5_000)
    tracker.noteTick()
    vi.advanceTimersByTime(14_000)
    expect(kinds()).toEqual(['connecting', 'delayed', 'live'])
    vi.advanceTimersByTime(2_000)
    expect(kinds()).toEqual(['connecting', 'delayed', 'live', 'delayed-stale'])
    tracker.noteTick()
    expect(kinds()).toEqual(['connecting', 'delayed', 'live', 'delayed-stale', 'live'])
    tracker.destroy()
    expect(vi.getTimerCount()).toBe(0)
  })

  it('says delayed on the quote fallback, never real-time, and real-time when the stream returns', () => {
    vi.useFakeTimers()
    vi.setSystemTime(ist(2026, 10, 20, 10, 0))
    const { tracker, kinds } = track('NSE')
    tracker.setCalendar(nse())
    tracker.setTransport('live')
    tracker.noteTick()
    tracker.setTransport('connecting')
    expect(kinds().at(-1)).toBe('connecting')
    tracker.setTransport('polling')
    tracker.noteTick(undefined, false)
    // Another reconnect attempt fails while the quotes keep answering.
    tracker.setTransport('connecting')
    vi.advanceTimersByTime(4_000)
    tracker.noteTick(undefined, false)
    expect(kinds().at(-1)).toBe('polling')
    expect(tracker.status().line).toEqual({ kind: 'polling', at: Date.now(), stale: false })
    tracker.setTransport('live')
    tracker.noteTick()
    expect(kinds().at(-1)).toBe('live')
    tracker.destroy()
  })

  it('passes on the age of each quote while delayed, so the marker never ages past an answer', () => {
    vi.useFakeTimers()
    vi.setSystemTime(ist(2026, 10, 20, 10, 0))
    const { tracker, seen } = track('NFO')
    tracker.setCalendar(nse())
    tracker.setTransport('live')
    tracker.noteTick()
    vi.advanceTimersByTime(1_000)
    tracker.setTransport('connecting')
    vi.advanceTimersByTime(4_000)
    tracker.setTransport('polling')
    tracker.noteTick(undefined, false)
    expect(seen.at(-1)?.line).toEqual({ kind: 'polling', at: Date.now(), stale: false })
    vi.advanceTimersByTime(4_000)
    tracker.noteTick(undefined, false)
    expect(seen.at(-1)?.line).toEqual({ kind: 'polling', at: Date.now(), stale: false })
    tracker.destroy()
  })

  // SUDARSHAN N16.1: a stock's chart is stale only after 30 s, but a first connect that has not come
  // in 10 s is said at 10 s, by a timer of its own, as on every other screen.
  it('says it is not connected once a first connect has not come in 10 s, at 10 s', () => {
    vi.useFakeTimers()
    vi.setSystemTime(ist(2026, 10, 20, 10, 0))
    socketWait(true)
    const { tracker, seen } = track('NSE')
    tracker.setCalendar(nse())
    tracker.reset('NSE')
    expect(seen.at(-1)?.line).toEqual({
      kind: 'connecting',
      at: Date.now(),
      stale: false,
      again: false,
    })
    vi.advanceTimersByTime(10_000)
    expect(seen.at(-1)?.line).toMatchObject({ kind: 'connecting', again: false })
    expect(seen.at(-1)?.line).not.toHaveProperty('unreached')
    vi.advanceTimersByTime(2)
    const last = seen.at(-1) as LiveStatus
    expect(last.line).toEqual({
      kind: 'connecting',
      at: ist(2026, 10, 20, 10, 0),
      stale: true,
      again: false,
      unreached: true,
    })
    expect(liveDetail(last, Date.now())).toBe(
      'Not connected to real-time prices yet. Prices shown are from 10:00:00.'
    )
    tracker.setTransport('live')
    tracker.noteTick()
    expect(seen.at(-1)?.line).toEqual({ kind: 'live' })
    tracker.destroy()
  })

  it('turns stale when the quotes stop answering too', () => {
    vi.useFakeTimers()
    vi.setSystemTime(ist(2026, 10, 20, 10, 0))
    const { tracker, kinds } = track('NFO')
    tracker.setCalendar(nse())
    tracker.setTransport('polling')
    tracker.noteTick(undefined, false)
    vi.advanceTimersByTime(16_000)
    expect(kinds().at(-1)).toBe('polling-stale')
    tracker.destroy()
  })

  it('turns to closed at the session close and gives the next open', () => {
    vi.useFakeTimers()
    vi.setSystemTime(ist(2026, 10, 20, 15, 29, 55))
    const { tracker, seen } = track('NSE_INDEX')
    tracker.setCalendar(nse())
    tracker.setTransport('live')
    tracker.noteTick()
    vi.advanceTimersByTime(6_000)
    const last = seen.at(-1) as LiveStatus
    expect(last.line).toEqual({ kind: 'closed' })
    // Wednesday is a holiday, so the next open is Thursday's.
    expect(last.opensAt).toBe(ist(2026, 10, 22, 9, 15) / 1000)
    expect(liveDetail(last, Date.now())).toBe('Opens Thu 09:15. Prices are from the last session.')
    tracker.destroy()
  })

  it('opens again on time without a tick, and goes real-time on the first one', () => {
    vi.useFakeTimers()
    vi.setSystemTime(ist(2026, 10, 22, 9, 14, 50))
    const { tracker, kinds } = track('NFO')
    tracker.setCalendar(nse())
    tracker.setTransport('live')
    tracker.reset('NFO')
    expect(kinds()).toEqual(['closed'])
    vi.advanceTimersByTime(11_000)
    expect(kinds()).toEqual(['closed', 'delayed'])
    tracker.noteTick()
    expect(kinds()).toEqual(['closed', 'delayed', 'live'])
    tracker.destroy()
  })

  it('says Real-time while trades keep flowing though the calendar says shut, and closed once they stop', () => {
    vi.useFakeTimers()
    // 18:00 on Tuesday: a special session the holiday list does not carry.
    vi.setSystemTime(ist(2026, 10, 20, 18, 0))
    const { tracker, kinds } = track('NSE')
    tracker.setCalendar(nse())
    tracker.setTransport('live')
    tracker.reset('NSE')
    expect(kinds()).toEqual(['closed'])
    const trade = (s: number) => {
      vi.setSystemTime(ist(2026, 10, 20, 18, 0, s))
      tracker.noteTick(ist(2026, 10, 20, 18, 0, s) / 1000, true, ist(2026, 10, 20, 18, 0, s) / 1000)
    }
    // One trade is not a flow; the next newer one is.
    trade(1)
    expect(kinds()).toEqual(['closed'])
    trade(4)
    expect(kinds()).toEqual(['closed', 'live'])
    // A book moving on its frames' own stamps, with the same last trade, is not trading.
    vi.advanceTimersByTime(5_000)
    tracker.noteTick(Date.now() / 1000, true, ist(2026, 10, 20, 18, 0, 4) / 1000)
    expect(kinds()).toEqual(['closed', 'live'])
    vi.advanceTimersByTime(30_000)
    expect(kinds()).toEqual(['closed', 'live', 'closed'])
    // A quote standing in for the stream never says the market is open.
    tracker.noteTick(Date.now() / 1000, false, Date.now() / 1000)
    tracker.noteTick(Date.now() / 1000 + 1, false, Date.now() / 1000 + 1)
    expect(kinds().at(-1)).toBe('closed')
    tracker.destroy()
  })

  it('starts over for a new instrument, with its own threshold', () => {
    vi.useFakeTimers()
    vi.setSystemTime(ist(2026, 10, 20, 10, 0))
    const { tracker } = track('NFO')
    tracker.setTransport('live')
    tracker.noteTick(1_792_470_000)
    expect(tracker.status().lastTickTime).toBe(1_792_470_000)
    tracker.reset('NSE_INDEX')
    expect(tracker.status()).toMatchObject({
      line: { kind: 'delayed', at: Date.now(), stale: false },
      lastTickAt: null,
      lastTickTime: null,
      staleAfterMs: 10_000,
    })
    tracker.destroy()
  })
})

describe('the sentence behind a marker', () => {
  const now = ist(2026, 10, 20, 10, 0)
  const status = (line: FeedLine): LiveStatus => ({
    line,
    lastTickAt: null,
    lastUpdateAt: null,
    lastTickTime: null,
    staleAfterMs: 15_000,
    opensAt: null,
  })

  it('names a time rather than an age, so it stays true while it is shown', () => {
    expect(liveDetail(status({ kind: 'delayed', at: now - 25_000, stale: true }), now)).toBe(
      'No price update since 09:59:35. The last price shown may be out of date.'
    )
    expect(
      liveDetail(status({ kind: 'connecting', at: now - 6_000, stale: false, again: true }), now)
    ).toBe('The real-time feed dropped and is reconnecting. Prices shown are from 09:59:54.')
    // SUDARSHAN N16.1: a first connect that has not come in 10 s, said as that, not "Connecting".
    expect(
      liveDetail(
        status({ kind: 'connecting', at: now - 6_000, stale: true, again: false, unreached: true }),
        now
      )
    ).toBe('Not connected to real-time prices yet. Prices shown are from 09:59:54.')
    expect(
      liveDetail(
        status({ kind: 'connecting', at: null, stale: true, again: false, unreached: true }),
        now
      )
    ).toBe('Not connected to real-time prices yet.')
  })

  it('says when a closed market opens: a time later today, a day and time otherwise', () => {
    const at = (h: number, mi: number, day = 20) => ist(2026, 10, day, h, mi) / 1000
    expect(opensAtWords(at(9, 15), ist(2026, 10, 20, 8, 30))).toBe('at 09:15')
    expect(opensAtWords(at(9, 15, 22), ist(2026, 10, 20, 16, 0))).toBe('Thu 09:15')
    expect(liveDetail({ ...status({ kind: 'closed' }), opensAt: at(9, 15, 22) }, now)).toBe(
      'Opens Thu 09:15. Prices are from the last session.'
    )
  })

  it('never says Live for the feed, nor a protocol word, nor a retired one', () => {
    const lines: FeedLine[] = [
      { kind: 'live' },
      { kind: 'waiting' },
      { kind: 'delayed', at: now, stale: false },
      { kind: 'delayed', at: now, stale: true },
      { kind: 'polling', at: now, stale: false },
      { kind: 'polling', at: now, stale: true },
      { kind: 'connecting', at: null, stale: false, again: false },
      { kind: 'connecting', at: now, stale: true, again: true },
      { kind: 'connecting', at: now, stale: true, again: false, unreached: true },
      { kind: 'closed' },
    ]
    const words = lines.map((line) => liveDetail(status(line), now)).join(' ')
    expect(words).not.toMatch(/\blive\b/i)
    expect(words).not.toMatch(/\b(websocket|socket|http|api|paper|arm|armed|arming)\b/i)
  })
})

/**
 * SUDARSHAN review M3: on Tue 8 Dec 2026 NIFTY08DEC2625900CE stops trading at
 * 15:30 while F&O runs to 15:45. Its marker said "Stale" from 15:30:15 to
 * 15:45; with the stop the server sends it says the contract has stopped.
 */
describe("an expiring contract's own stop (review M3)", () => {
  const nfo = () =>
    new SessionCalendar({ timezone: 'Asia/Kolkata', sessions: ['0915-1545:23456'], exceptions: {} })

  it('says it stopped trading at 15:30, never Stale, and promises no next open', () => {
    vi.useFakeTimers()
    vi.setSystemTime(ist(2026, 12, 8, 15, 29, 50))
    const seen: LiveStatus[] = []
    const tracker = new LiveStatusTracker({ exchange: 'NFO', onChange: (s) => seen.push(s) })
    tracker.reset('NFO')
    tracker.setCalendar(nfo())
    tracker.setTransport('live')
    tracker.setStop(ist(2026, 12, 8, 15, 30) / 1000)
    tracker.noteTick()
    expect(tracker.status().line.kind).toBe('live')
    vi.advanceTimersByTime(9_000) // 15:29:59, the last trade
    tracker.noteTick()
    vi.advanceTimersByTime(60_000) // 15:30:59: no tick, the exchange still open
    const line = tracker.status().line
    expect(line).toEqual({ kind: 'closed', stoppedAt: ist(2026, 12, 8, 15, 30) })
    // Never "Stale": the figures stopped because the contract did.
    expect(seen.some(({ line: seenLine }) => 'stale' in seenLine && seenLine.stale)).toBe(false)
    const status = tracker.status()
    expect(status.opensAt).toBeNull()
    expect(liveDetail(status)).toBe(
      "This contract stopped trading at 15:30, its expiry day's stop. The last price shown is its last trade."
    )
    expect(needsMarker(line)).toBe(true)
    // The timer that turned it was aimed at the stop itself.
    expect(seen.at(-1)?.line).toEqual({ kind: 'closed', stoppedAt: ist(2026, 12, 8, 15, 30) })
    tracker.destroy()
  })

  it('without a stop the same silence is Stale until the exchange closes, as before', () => {
    vi.useFakeTimers()
    vi.setSystemTime(ist(2026, 12, 8, 15, 29, 59))
    const tracker = new LiveStatusTracker({ exchange: 'NFO', onChange: () => {} })
    tracker.reset('NFO')
    tracker.setCalendar(nfo())
    tracker.setTransport('live')
    tracker.noteTick()
    vi.advanceTimersByTime(61_000)
    expect(tracker.status().line).toMatchObject({ kind: 'delayed', stale: true })
    tracker.destroy()
  })

  it('a new instrument forgets the stop of the last one', () => {
    vi.useFakeTimers()
    vi.setSystemTime(ist(2026, 12, 8, 15, 35))
    const tracker = new LiveStatusTracker({ exchange: 'NFO', onChange: () => {} })
    tracker.setCalendar(nfo())
    tracker.setStop(ist(2026, 12, 8, 15, 30) / 1000)
    expect(tracker.status().line.kind).toBe('closed')
    tracker.reset('NFO')
    expect(tracker.status().line.kind).not.toBe('closed')
    tracker.destroy()
  })
})

/**
 * SUDARSHAN (v0.25.0): on Mon 14 Dec NSE sent NIFTY 50's closing value after the cash close, at
 * 15:43 and 15:44:49, values a few seconds apart, and the chart's marker flipped between "Market
 * closed" and "Real-time" as they came. With the index's closing window from the server, those
 * values are its closing value: never Real-time, and nothing to flip back from.
 */
describe("an index's closing value after the cash close (v0.25.0)", () => {
  const at = (h: number, mi: number, s = 0) => ist(2026, 12, 14, h, mi, s)
  const closing = { from: at(15, 30) / 1000, until: at(15, 45) / 1000 }

  function open() {
    vi.useFakeTimers()
    vi.setSystemTime(at(15, 29, 50))
    const seen: LiveStatus[] = []
    const tracker = new LiveStatusTracker({ exchange: 'NSE_INDEX', onChange: (s) => seen.push(s) })
    tracker.reset('NSE_INDEX')
    tracker.setCalendar(nse())
    tracker.setTransport('live')
    tracker.setClosing(closing)
    /** A value sent at that moment and received then, its own time its trade time. */
    const value = (h: number, mi: number, s = 0) => {
      vi.advanceTimersByTime(at(h, mi, s) - Date.now())
      tracker.noteTick(at(h, mi, s) / 1000, true, at(h, mi, s) / 1000)
    }
    return { tracker, seen, value }
  }

  it('says Closing value with its time, never Real-time, and never flips back', () => {
    const { tracker, seen, value } = open()
    value(15, 29, 55)
    value(15, 29, 59)
    expect(tracker.status().line).toEqual({ kind: 'live' })
    vi.advanceTimersByTime(at(15, 30, 1) - Date.now())
    expect(seen.at(-1)?.line).toEqual({ kind: 'closed' })
    const closedFrom = seen.length - 1
    for (const [mi, s] of [
      [43, 0],
      [43, 20],
      [43, 40],
      [44, 30],
      [44, 49],
    ])
      value(15, mi, s)
    expect(tracker.status().line).toEqual({ kind: 'closed', closingAt: at(15, 44, 49) })
    vi.advanceTimersByTime(30_000)
    const after = seen.slice(closedFrom).map(({ line }) => line)
    expect(after.every((line) => line.kind === 'closed')).toBe(true)
    expect(after.map((line) => (line.kind === 'closed' ? line.closingAt : null))).toEqual([
      undefined,
      at(15, 43),
      at(15, 43, 20),
      at(15, 43, 40),
      at(15, 44, 30),
      at(15, 44, 49),
    ])
    const status = tracker.status()
    expect(status.opensAt).toBe(ist(2026, 12, 15, 9, 15) / 1000)
    expect(liveDetail(status, at(15, 46))).toBe(
      'The market has closed. The price is the closing value, sent at 15:44:49. Opens Tue 09:15.'
    )
    tracker.destroy()
  })

  it('keeps the closing value named when another timeframe is picked (v0.30.1)', () => {
    vi.useFakeTimers()
    vi.setSystemTime(at(15, 29, 50))
    const tracker = new LiveStatusTracker({ exchange: 'NSE_INDEX', onChange: () => {} })
    const load = (symbol: string) => {
      tracker.reset('NSE_INDEX', symbol)
      tracker.setCalendar(nse())
      tracker.setTransport('live')
      tracker.setClosing(closing)
    }
    const value = (price: number, h: number, mi: number, s = 0) => {
      vi.advanceTimersByTime(Math.max(at(h, mi, s) - Date.now(), 0))
      tracker.noteTick(at(h, mi, s) / 1000, true, at(h, mi, s) / 1000, price)
    }
    load('NIFTY')
    value(25_148, 15, 30, 4)
    value(25_078.65, 15, 44, 20)
    expect(tracker.status().line).toEqual({ kind: 'closed', closingAt: at(15, 44, 20) })
    vi.advanceTimersByTime(at(15, 46) - Date.now())
    load('NIFTY') // another timeframe, and the stream sends the value again
    value(25_078.65, 15, 44, 20)
    expect(tracker.status().line).toEqual({ kind: 'closed', closingAt: at(15, 44, 20) })
    load('BANKNIFTY') // another instrument: one value, repeated, says nothing yet
    value(62_719.95, 15, 44, 20)
    expect(tracker.status().line).toEqual({ kind: 'closed' })
    tracker.destroy()
  })

  it('says Real-time in a session the calendar lists later that day, as trades flow', () => {
    vi.useFakeTimers()
    vi.setSystemTime(at(18, 30))
    const tracker = new LiveStatusTracker({ exchange: 'NSE_INDEX', onChange: () => {} })
    tracker.reset('NSE_INDEX')
    tracker.setCalendar(
      new SessionCalendar({
        timezone: 'Asia/Kolkata',
        sessions: ['0915-1530:23456'],
        exceptions: { '2026-12-14': ['0915-1530', '1800-1900'] },
      })
    )
    tracker.setTransport('live')
    tracker.setClosing(closing)
    tracker.noteTick(at(18, 30) / 1000, true, at(18, 30) / 1000)
    expect(tracker.status().line).toEqual({ kind: 'live' })
    tracker.destroy()
  })

  it('takes a value come before the window was known, and none after 15:45', () => {
    vi.useFakeTimers()
    vi.setSystemTime(at(15, 42, 59))
    const tracker = new LiveStatusTracker({ exchange: 'NSE_INDEX', onChange: () => {} })
    tracker.reset('NSE_INDEX')
    tracker.setCalendar(nse())
    tracker.setTransport('live')
    const value = (h: number, mi: number, s = 0) => {
      vi.advanceTimersByTime(at(h, mi, s) - Date.now())
      tracker.noteTick(at(h, mi, s) / 1000, true, at(h, mi, s) / 1000)
    }
    value(15, 43)
    tracker.setClosing(closing)
    expect(tracker.status().line).toEqual({ kind: 'closed', closingAt: at(15, 43) })
    value(15, 45, 20)
    value(15, 45, 30)
    expect(tracker.status().line).toEqual({ kind: 'closed', closingAt: at(15, 43) })
    // A new instrument forgets the window of the last one.
    tracker.reset('NSE_INDEX')
    value(15, 45, 40)
    value(15, 45, 50)
    expect(tracker.status().line).toEqual({ kind: 'live' })
    tracker.destroy()
  })
})

/**
 * SUDARSHAN (v0.26.0): the next morning, a weekend or a holiday the price shown is still the last
 * session's closing value, and the marker said only "Market closed". It names the value, with the
 * day and the time it was sent, until the next session's pre-open.
 */
describe("the last session's closing value until the next pre-open (v0.26.0)", () => {
  const at = (day: number, h: number, mi: number, s = 0) => ist(2026, 12, day, h, mi, s)
  const windowOn = (day: number) => ({
    from: at(day, 15, 30) / 1000,
    until: at(day, 15, 45) / 1000,
  })
  const monday = { ...windowOn(14), day: '2026-12-14', holdsUntil: at(15, 9, 0) / 1000 }

  function open(from: number, exchange = 'NSE_INDEX') {
    vi.useFakeTimers()
    vi.setSystemTime(from)
    const seen: LiveStatus[] = []
    const tracker = new LiveStatusTracker({ exchange, onChange: (s) => seen.push(s) })
    tracker.reset(exchange)
    tracker.setCalendar(nse())
    tracker.setTransport('live')
    return { tracker, seen }
  }

  it('Tue 08:45: named with its day, then the pre-open from 09:00 on its own clock', () => {
    const { tracker, seen } = open(at(15, 8, 45))
    // The stream's first frame carries Monday's value with its own time; the facts come after it.
    tracker.noteTick(at(14, 15, 44, 49) / 1000, true, at(14, 15, 44, 49) / 1000)
    expect(tracker.status().line).toEqual({ kind: 'closed' })
    tracker.setClosing(windowOn(15), monday)
    const status = tracker.status()
    expect(status.line).toEqual({ kind: 'closed', closingAt: at(14, 15, 44, 49) })
    expect(liveDetail(status, Date.now())).toBe(
      'The market has closed. The price is the closing value, sent on Mon, 14 Dec at 15:44:49. Opens at 09:15.'
    )
    vi.advanceTimersByTime(at(15, 9, 0, 1) - Date.now())
    expect(seen.at(-1)?.line).toEqual({ kind: 'closed', preOpenUntil: at(15, 9, 15) })
    // After the close that day, yesterday's value is not named while today's has not come.
    vi.advanceTimersByTime(at(15, 15, 30, 2) - Date.now())
    expect(tracker.status().line).toEqual({ kind: 'closed' })
    tracker.noteTick(at(15, 15, 40) / 1000, true, at(15, 15, 40) / 1000)
    expect(tracker.status().line).toEqual({ kind: 'closed', closingAt: at(15, 15, 40) })
    tracker.destroy()
  })

  it('says it with no calendar too, and never over prices of a session nobody listed', () => {
    const { tracker } = open(at(15, 8, 45))
    tracker.setCalendar(null)
    tracker.setClosing(windowOn(15), monday)
    tracker.noteTick(at(14, 15, 44, 49) / 1000, true, at(14, 15, 44, 49) / 1000)
    expect(tracker.status().line).toEqual({ kind: 'closed', closingAt: at(14, 15, 44, 49) })
    tracker.setCalendar(nse())
    tracker.noteTick(at(15, 8, 45, 1) / 1000, true, at(15, 8, 45, 1) / 1000)
    tracker.noteTick(at(15, 8, 45, 3) / 1000, true, at(15, 8, 45, 3) / 1000)
    expect(tracker.status().line).toEqual({ kind: 'live' })
    tracker.destroy()
  })

  it('a page left open from the evening keeps naming it once the date changes; a quote names it with no time', () => {
    const { tracker } = open(at(14, 15, 44, 40))
    tracker.setClosing(windowOn(14))
    tracker.noteTick(at(14, 15, 44, 49) / 1000, true, at(14, 15, 44, 49) / 1000)
    tracker.noteTick(at(14, 15, 50) / 1000, true, at(14, 15, 50) / 1000) // a value after the window
    vi.setSystemTime(at(15, 0, 0, 1))
    tracker.setClosing(windowOn(15), monday)
    expect(tracker.status().line).toEqual({ kind: 'closed', closingAt: at(14, 15, 44, 49) })
    // Another instrument: a quote alone, which carries no time of its own.
    tracker.reset('NSE_INDEX')
    tracker.setClosing(windowOn(15), monday)
    expect(tracker.status().line).toEqual({ kind: 'closed' })
    tracker.noteTick(undefined, false)
    expect(tracker.status().line).toEqual({ kind: 'closed', closingOf: at(14, 15, 30) })
    expect(liveDetail(tracker.status(), Date.now())).toBe(
      'The market has closed. The price is the closing value of Mon, 14 Dec. Opens at 09:15.'
    )
    tracker.destroy()
  })
})

/**
 * SUDARSHAN (v0.29.3): on Tue 29 Dec a chart of NIFTY opened at 20:20 said "Market closed" over
 * the day's closing value, because NSE's last index frame of a day is stamped 16:00:00, past the
 * window. Once the window is over any price of the index is that value, whatever its frame says.
 */
describe('a chart opened after the closing window is over (v0.29.3)', () => {
  const at = (h: number, mi: number, s = 0) => ist(2026, 12, 29, h, mi, s)
  const closing = { from: at(15, 30) / 1000, until: at(15, 45) / 1000 }

  function open(from: number, exchange = 'NSE_INDEX') {
    vi.useFakeTimers()
    vi.setSystemTime(from)
    const seen: LiveStatus[] = []
    const tracker = new LiveStatusTracker({ exchange, onChange: (s) => seen.push(s) })
    tracker.reset(exchange)
    tracker.setCalendar(nse())
    tracker.setTransport('live')
    return { tracker, seen }
  }

  it('names the closing value once a price is there, though its frame is stamped 16:00', () => {
    const { tracker, seen } = open(at(20, 20))
    tracker.setClosing(closing)
    expect(tracker.status().line).toEqual({ kind: 'closed' }) // no price from anywhere yet
    tracker.noteTick(at(16, 0) / 1000, true, at(16, 0) / 1000)
    expect(seen.at(-1)?.line).toEqual({ kind: 'closed', closingOf: at(15, 30) })
    expect(liveDetail(tracker.status(), Date.now())).toBe(
      'The market has closed. The price is the closing value. Opens Wed 09:15.'
    )
    tracker.destroy()
  })

  it('names none while the window is still open: the value has yet to come', () => {
    const { tracker, seen } = open(at(15, 38))
    tracker.setClosing(closing)
    tracker.noteTick(at(15, 29, 59) / 1000, true, at(15, 29, 59) / 1000)
    expect(tracker.status().line).toEqual({ kind: 'closed' })
    // The window ends by itself, and the value is given five more minutes to come (v0.30.1): the
    // price that stands then is the closing value.
    vi.advanceTimersByTime(at(15, 45, 2) - Date.now())
    expect(tracker.status().line).toEqual({ kind: 'closed' })
    vi.advanceTimersByTime(at(15, 50, 2) - Date.now())
    expect(seen.at(-1)?.line).toEqual({ kind: 'closed', closingOf: at(15, 30) })
    tracker.destroy()
  })

  it('a share or a contract has no window, so nothing is named', () => {
    const { tracker } = open(at(20, 20), 'NFO')
    tracker.noteTick(at(15, 44, 59) / 1000, true, at(15, 44, 59) / 1000)
    expect(tracker.status().line).toEqual({ kind: 'closed' })
    tracker.destroy()
  })
})

// v0.25.0 phone review L2: at 09:05 NIFTY's chart said "Market closed" while the dashboard said
// "Pre-open · opens 09:15". The cash market (a share, or an index of NSE or BSE) has a pre-open
// in the 15 minutes before its open, as the server's day facts say; F&O has none.
describe('the cash market’s pre-open (v0.25.0 phone review L2)', () => {
  const at = (h: number, mi: number, s = 0) => ist(2026, 10, 20, h, mi, s)

  function open(exchange: string, from: number) {
    vi.useFakeTimers()
    vi.setSystemTime(from)
    const seen: LiveStatus[] = []
    const tracker = new LiveStatusTracker({ exchange, onChange: (s) => seen.push(s) })
    tracker.reset(exchange)
    tracker.setCalendar(nse())
    tracker.setTransport('live')
    return { tracker, seen }
  }

  for (const exchange of ['NSE_INDEX', 'BSE_INDEX', 'NSE', 'BSE'])
    it(`${exchange}: closed before 09:00, the pre-open from 09:00 on its own, open at 09:15`, () => {
      const { tracker, seen } = open(exchange, at(8, 59, 50))
      expect(tracker.status().line).toEqual({ kind: 'closed' })
      vi.advanceTimersByTime(at(9, 0, 1) - Date.now())
      const pre = seen.at(-1) as LiveStatus
      expect(pre.line).toEqual({ kind: 'closed', preOpenUntil: at(9, 15) })
      expect(pre.opensAt).toBe(at(9, 15) / 1000)
      expect(liveDetail(pre, Date.now())).toBe('The pre-open is under way. Opens at 09:15.')
      vi.advanceTimersByTime(at(9, 15, 1) - Date.now())
      expect(seen.at(-1)?.line.kind).not.toBe('closed')
      tracker.destroy()
    })

  for (const exchange of ['NFO', 'BFO', 'MCX'])
    it(`${exchange}: no pre-open, closed until the open`, () => {
      const { tracker } = open(exchange, at(9, 5))
      expect(tracker.status().line).toEqual({ kind: 'closed' })
      tracker.destroy()
    })

  it('an evening before a trading day is closed, not the pre-open', () => {
    const { tracker } = open('NSE_INDEX', at(18, 0))
    expect(tracker.status().line).toEqual({ kind: 'closed' })
    tracker.destroy()
  })
})

/**
 * SUDARSHAN (v0.30.1): NSE goes on sending an index's last value after the cash close, and the
 * closing value comes out of the auction, a quarter of an hour later. On Wed 30 Dec 2026 a chart
 * said "Closing value · 15:31" over 25,148.00, and NIFTY closed at 25,078.65.
 */
describe('the last value sent again after the close is not the closing value (v0.30.1)', () => {
  const at = (h: number, mi: number, s = 0) => ist(2026, 12, 30, h, mi, s)
  const closing = { from: at(15, 30) / 1000, until: at(15, 45) / 1000 }

  function open(from: number) {
    vi.useFakeTimers()
    vi.setSystemTime(from)
    const seen: LiveStatus[] = []
    const tracker = new LiveStatusTracker({ exchange: 'NSE_INDEX', onChange: (s) => seen.push(s) })
    tracker.reset('NSE_INDEX')
    tracker.setCalendar(nse())
    tracker.setTransport('live')
    tracker.setClosing(closing)
    const value = (price: number, h: number, mi: number, s = 0, polled = false) => {
      vi.advanceTimersByTime(Math.max(0, at(h, mi, s) - Date.now()))
      const time = polled ? undefined : at(h, mi, s) / 1000
      tracker.noteTick(time, !polled, time, price)
      return tracker.status().line
    }
    return { tracker, seen, value }
  }
  const CLOSED = { kind: 'closed' }

  it('says Market closed until another value comes, and then names it with its time', () => {
    const { tracker, seen, value } = open(at(15, 29, 40))
    value(25_147.6, 15, 29, 50)
    value(25_148.4, 15, 29, 59)
    // The trades of the last second reach the index a moment after the close.
    expect(value(25_148, 15, 30, 4)).toEqual(CLOSED)
    expect(value(25_148, 15, 31, 0)).toEqual(CLOSED)
    expect(value(25_148, 15, 38, 0)).toEqual(CLOSED)
    expect(value(25_078.65, 15, 43, 20)).toEqual({ kind: 'closed', closingAt: at(15, 43, 20) })
    expect(value(25_078.65, 15, 44, 49)).toEqual({ kind: 'closed', closingAt: at(15, 44, 49) })
    expect(seen.map(({ line }) => line.kind).slice(-3)).toEqual(['closed', 'closed', 'closed'])
    tracker.destroy()
  })

  it('a chart opened between the two values waits for the second', () => {
    const { tracker, value } = open(at(15, 38))
    expect(value(25_148, 15, 38, 5)).toEqual(CLOSED)
    expect(value(25_078.65, 15, 44, 0)).toEqual({ kind: 'closed', closingAt: at(15, 44) })
    tracker.destroy()
  })

  it('a value that comes a little after its window is named without a time', () => {
    const { tracker, value } = open(at(15, 38))
    value(25_148, 15, 38, 5)
    vi.advanceTimersByTime(at(15, 45, 20) - Date.now())
    expect(tracker.status().line).toEqual(CLOSED) // the old value still stands
    expect(value(25_078.65, 15, 45, 40)).toEqual({ kind: 'closed', closingOf: at(15, 30) })
    tracker.destroy()
  })

  it('a day that closes at its last value, and a chart opened on the value, say it at 15:50', () => {
    const { tracker, seen, value } = open(at(15, 44, 55))
    expect(value(25_078.65, 15, 44, 58)).toEqual(CLOSED) // one value cannot tell which it is
    vi.advanceTimersByTime(at(15, 50, 2) - Date.now())
    expect(seen.at(-1)?.line).toEqual({ kind: 'closed', closingOf: at(15, 30) })
    tracker.destroy()
  })

  it('with the stream down, the quotes that stand in for it tell the change as well', () => {
    const { tracker, value } = open(at(15, 44))
    tracker.setTransport('polling')
    value(25_148, 15, 44, 10, true)
    expect(value(25_148, 15, 45, 10, true)).toEqual(CLOSED)
    expect(value(25_078.65, 15, 45, 30, true)).toEqual({ kind: 'closed', closingOf: at(15, 30) })
    tracker.destroy()
  })
})
