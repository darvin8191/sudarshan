import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { type Bar, SessionCalendar } from 'openalgo-charts'
import { describe, expect, it } from 'vitest'
import { type ClosingWindow, LiveBarBuilder } from './liveBars'
import { calendarSpec, type TimingRow } from './sessionHours'

/**
 * SUDARSHAN review M1 and M2: from 7 Dec 2026 a stock with derivatives closes
 * by auction after the cash close (its print at a random moment 15:38-15:40,
 * taken until 15:45), and an index's closing value may come then too. Such a
 * print belongs to the day's last intraday candle on the cash grid, as the
 * alerts and the screener take it; it never opens a candle and is never
 * dropped. Before 7 Dec the print comes inside the session and the server
 * sends no window, so nothing changes. The windows are the server's
 * (regimes_vectors.json `closing`, sessions.closing_window).
 */
interface RegimeDay {
  date: string
  closing: [string, string] | null
}
const VECTORS = JSON.parse(
  readFileSync(join(process.cwd(), '..', 'sudarshan', 'tests', 'regimes_vectors.json'), 'utf8')
) as { timings: TimingRow[]; days: RegimeDay[] }

/** UTC seconds of a wall-clock time in India on an ISO date. */
const at = (date: string, hhmmss: string) => {
  const [y, m, d] = date.split('-').map(Number)
  const [hh, mm, ss = 0] = hhmmss.split(':').map(Number)
  return Date.UTC(y, m - 1, d, hh, mm, ss) / 1000 - 19_800
}
const day = (date: string) => VECTORS.days.find((d) => d.date === date) as RegimeDay
const windowOf = (date: string): ClosingWindow | null => {
  const closing = day(date).closing
  return closing ? { from: at(date, closing[0]), until: at(date, closing[1]) } : null
}
const nse = (date: string) => new SessionCalendar(calendarSpec('NSE', VECTORS.timings, [], date))

/** The last candle of the cash session on each interval, and where history's bar starts. */
const LAST: Array<[string, string]> = [
  ['1m', '15:29'],
  ['5m', '15:25'],
  ['15m', '15:15'],
  ['1h', '15:15'],
]

function builder(date: string, interval: string, closing: ClosingWindow | null) {
  const b = new LiveBarBuilder({ interval, session: nse(date), closing })
  const start = LAST.find(([i]) => i === interval)?.[1] as string
  const seeded: Bar = {
    time: at(date, start),
    open: 100,
    high: 100.75,
    low: 99.5,
    close: 100.25,
    volume: 5000,
  }
  b.seed(seeded, at(date, '15:29:30'))
  // The last continuous trade, with the day's count.
  b.onTick({ time: at(date, '15:29:59'), price: 100.5, dayVolume: 1_000_000 })
  return { b, start: at(date, start) }
}

describe('the closing print after the cash close (review M1, M2)', () => {
  it('pins the windows on both sides of 7 Dec 2026', () => {
    expect(day('2026-12-04').closing).toBeNull()
    expect(day('2026-12-10').closing).toEqual(['15:30', '15:45'])
  })

  it.each(
    LAST
  )('Thu 10 Dec, %s: a stock with derivatives takes its auction print into the %s candle', (interval, last) => {
    const date = '2026-12-10'
    const { b, start } = builder(date, interval, windowOf(date))
    const u = b.onTick({ time: at(date, '15:39:40'), price: 103.25, dayVolume: 1_250_000 })
    expect(u?.bar.time, `the print goes to ${last}`).toBe(start)
    expect(u?.isNew).toBe(false)
    expect(u?.bar.close).toBe(103.25)
    expect(u?.bar.high).toBe(103.25)
    expect(b.current()?.time).toBe(start)
    // The auction's own volume joins the candle.
    expect(u?.bar.volume).toBeGreaterThanOrEqual(250_000)
    // The book after the print (the same count, the last continuous price) moves nothing.
    expect(b.onTick({ time: at(date, '15:40:00'), price: 100.5, dayVolume: 1_250_000 })).toBeNull()
    expect(b.current()?.close).toBe(103.25)
    // Nothing opens after the close on the clock either.
    expect(b.onClock(at(date, '15:41:00'))).toBeNull()
  })

  it("Thu 10 Dec: the auction's book before the print moves no bar and opens none", () => {
    const date = '2026-12-10'
    const { b, start } = builder(date, '1m', windowOf(date))
    // Upstox sends the auction's book once a minute, its trade time on the minute.
    for (const minute of ['15:31:00', '15:32:00', '15:33:00'])
      expect(b.onTick({ time: at(date, minute), price: 100.5, dayVolume: 1_000_000 })).toBeNull()
    expect(b.current()?.time).toBe(start)
    expect(b.current()?.close).toBe(100.5)
  })

  it('Thu 10 Dec: a print stamped just after 15:40 still counts; one past 15:45 does not', () => {
    const date = '2026-12-10'
    const late = builder(date, '5m', windowOf(date))
    expect(
      late.b.onTick({ time: at(date, '15:40:01'), price: 103.25, dayVolume: 1_250_000 })?.bar.close
    ).toBe(103.25)
    const after = builder(date, '5m', windowOf(date))
    expect(
      after.b.onTick({ time: at(date, '15:45:01'), price: 103.25, dayVolume: 1_250_000 })
    ).toBeNull()
  })

  it('Thu 10 Dec: the 15:29 minute nobody traded takes the print in its own place', () => {
    const date = '2026-12-10'
    const b = new LiveBarBuilder({ interval: '1m', session: nse(date), closing: windowOf(date) })
    b.seed(
      { time: at(date, '15:27'), open: 100, high: 100.5, low: 100, close: 100.5, volume: 900 },
      at(date, '15:27:30')
    )
    b.onTick({ time: at(date, '15:27:40'), price: 100.5, dayVolume: 1_000_000 })
    const u = b.onTick({ time: at(date, '15:39:40'), price: 103.25, dayVolume: 1_250_000 })
    expect(u?.bar.time).toBe(at(date, '15:29'))
    expect(u?.bar.close).toBe(103.25)
    expect(u?.bar.volume).toBe(250_000)
  })

  it('Thu 10 Dec: a stock without derivatives has no window; its trade after 15:30 moves no bar', () => {
    const date = '2026-12-10'
    // An hourly candle from 15:15 spans the close and keeps taking a later trade, as before 7 Dec.
    for (const [interval] of LAST.filter(([i]) => i !== '1h')) {
      const { b, start } = builder(date, interval, null)
      expect(
        b.onTick({ time: at(date, '15:39:40'), price: 103.25, dayVolume: 1_250_000 })
      ).toBeNull()
      expect(b.current()?.time).toBe(start)
      expect(b.current()?.close).toBe(100.5)
    }
  })

  it('Thu 10 Dec: an index has no count; a value in the window is its closing value', () => {
    const date = '2026-12-10'
    const index = new LiveBarBuilder({
      interval: '5m',
      session: nse(date),
      closing: windowOf(date),
    })
    index.seed(
      { time: at(date, '15:25'), open: 26000, high: 26010, low: 25990, close: 26005 },
      at(date, '15:29:30')
    )
    index.onTick({ time: at(date, '15:29:59'), price: 26004 })
    const u = index.onTick({ time: at(date, '15:39:41'), price: 26031.5 })
    expect(u?.bar.time).toBe(at(date, '15:25'))
    expect(u?.bar.close).toBe(26031.5)
    expect(u?.bar.high).toBe(26031.5)
    // Without a window (no such value is sent, or before 7 Dec) nothing changes.
    const plain = new LiveBarBuilder({ interval: '5m', session: nse(date) })
    plain.seed({ time: at(date, '15:25'), open: 26000, high: 26010, low: 25990, close: 26005 })
    expect(plain.onTick({ time: at(date, '15:39:41'), price: 26031.5 })).toBeNull()
  })

  it.each([
    ...LAST,
    ['D', '00:00'],
  ])('Thu 10 Dec, %s: after 15:45 an index value changes no candle and opens none, however many come (v0.25.0)', (interval, last) => {
    const date = '2026-12-10'
    const index = new LiveBarBuilder({ interval, session: nse(date), closing: windowOf(date) })
    index.seed(
      { time: at(date, last), open: 26000, high: 26010, low: 25990, close: 26005 },
      at(date, '15:29:30')
    )
    index.onTick({ time: at(date, '15:29:59'), price: 26004, tradeTime: at(date, '15:29:59') })
    // The closing value, sent twice in the window as NSE sends it.
    index.onTick({ time: at(date, '15:43:00'), price: 26031, tradeTime: at(date, '15:43:00') })
    index.onTick({ time: at(date, '15:44:49'), price: 26031.5, tradeTime: at(date, '15:44:49') })
    const closed = index.current()
    expect(closed).toMatchObject({ time: at(date, last), close: 26031.5, high: 26031.5 })
    // Values after the window, a few seconds apart, would read as a market trading: not today.
    for (const [moment, price] of [
      ['15:45:10', 26090],
      ['15:45:40', 25950],
      ['15:46:05', 26100],
    ] as const)
      expect(
        index.onTick({ time: at(date, moment), price, tradeTime: at(date, moment) }),
        `${moment} moves nothing`
      ).toBeNull()
    expect(index.current()).toEqual(closed)
    expect(index.onClock(at(date, '15:50:00'))).toBeNull()
  })

  it.each(
    LAST
  )('Fri 4 Dec, %s: no window, and the print inside the session is a trade as before', (interval) => {
    const date = '2026-12-04'
    expect(windowOf(date)).toBeNull()
    const b = new LiveBarBuilder({ interval, session: nse(date), closing: windowOf(date) })
    b.seed(
      { time: at(date, '15:15'), open: 100, high: 100.75, low: 99.5, close: 100.25, volume: 5000 },
      at(date, '15:20:00')
    )
    b.onTick({ time: at(date, '15:14:59'), price: 100.5, dayVolume: 1_000_000 })
    const u = b.onTick({ time: at(date, '15:28:09'), price: 103.25, dayVolume: 1_250_000 })
    const expected = interval === '1m' ? '15:28' : interval === '5m' ? '15:25' : '15:15'
    expect(u?.bar.time).toBe(at(date, expected))
    expect(u?.bar.close).toBe(103.25)
    // After the close nothing opens a bar, as before; an hourly candle from 15:15 spans the close.
    const after = b.onTick({ time: at(date, '15:31:00'), price: 104, dayVolume: 1_300_000 })
    if (interval === '1h') expect(after?.bar.time).toBe(at(date, '15:15'))
    else expect(after).toBeNull()
  })

  it('a day bar takes the print on both sides of 7 Dec, as it always did', () => {
    for (const date of ['2026-12-04', '2026-12-10']) {
      const b = new LiveBarBuilder({ interval: 'D', session: nse(date), closing: windowOf(date) })
      b.seed({ time: at(date, '00:00'), open: 99, high: 101, low: 98, close: 100.5, volume: 9e5 })
      const u = b.onTick({ time: at(date, '15:39:40'), price: 103.25, dayVolume: 1_250_000 })
      expect(u?.bar.close).toBe(103.25)
    }
  })
})

/**
 * SUDARSHAN (v0.25.0): the last session's closing window, which the server gives until the next
 * session's pre-open begins. A chart opened after midnight, the next morning, on a weekend or a
 * holiday holds history whose last candle may end at the 15:29 value; the closing value it shows
 * then (a quote, stamped by the clock and put at the window's end, as the phone chart does, or the
 * stream's own frame, stamped inside it) closes that candle, on every timeframe. From the next
 * pre-open on nothing changes it.
 */
describe("the last session's closing window (v0.25.0)", () => {
  const thu = '2026-12-10'
  const fri = '2026-12-11'
  const earlier = (): ClosingWindow => ({ from: at(thu, '15:30'), until: at(thu, '15:45') })
  const today = (): ClosingWindow => ({ from: at(fri, '15:30'), until: at(fri, '15:45') })
  /**
   * The minute, five and fifteen minute candles end before 15:30, so the closing value needs the
   * window to reach them; an hourly candle from 15:15 and a day bar already hold 15:45, and the
   * phone chart's own tests cover them (they never had the value handed to them).
   */
  const BEFORE_CLOSE = LAST.filter(([interval]) => interval !== '1h')

  function nextMorning(interval: string, last: string) {
    const b = new LiveBarBuilder({ interval, session: nse(fri) })
    b.seed(
      { time: at(thu, last), open: 26000, high: 26010, low: 25990, close: 26004 },
      at(fri, '08:45:00')
    )
    b.setClosing(today(), earlier())
    return b
  }

  it.each(
    BEFORE_CLOSE
  )("Fri 11 Dec 08:45, %s: the closing value shown closes Thursday's %s candle, and opens none", (interval, last) => {
    const b = nextMorning(interval, last)
    const u = b.onTick({ time: earlier().until, price: 26031.5, polled: true })
    expect(u?.bar).toMatchObject({ time: at(thu, last), close: 26031.5, high: 26031.5 })
    expect(u?.isNew).toBe(false)
    expect(b.current()?.time).toBe(at(thu, last))
  })

  it('the same value once more changes nothing, and the old builder had no such window', () => {
    const b = nextMorning('5m', '15:25')
    b.onTick({ time: at(thu, '15:44:49'), price: 26031.5 }) // the stream's own frame
    const closed = b.current()
    b.onTick({ time: earlier().until, price: 26031.5, polled: true })
    expect(b.current()).toEqual(closed)
    expect(closed?.close).toBe(26031.5)
    // Today's window alone (the old answer) leaves Thursday's candle at the 15:29 value.
    const plain = new LiveBarBuilder({ interval: '5m', session: nse(fri), closing: today() })
    plain.seed({ time: at(thu, '15:25'), open: 26000, high: 26010, low: 25990, close: 26004 })
    expect(plain.onTick({ time: earlier().until, price: 26031.5, polled: true })).toBeNull()
  })

  it('a frame of the closing value noted before the window was known: the window still closes the candle', () => {
    const b = new LiveBarBuilder({ interval: '5m', session: nse(fri) })
    b.seed({ time: at(thu, '15:25'), open: 26000, high: 26010, low: 25990, close: 26004 })
    expect(b.onTick({ time: at(thu, '15:44:49'), price: 26031.5 })).toBeNull() // a shut market
    b.setClosing(today(), earlier())
    const u = b.onTick({ time: at(thu, '15:44:49'), price: 26031.5, polled: true })
    expect(u?.bar).toMatchObject({ time: at(thu, '15:25'), close: 26031.5 })
  })

  it("after Thursday's window, and in Friday's pre-open, a value changes none of Thursday's candles", () => {
    const b = nextMorning('5m', '15:25')
    b.onTick({ time: earlier().until, price: 26031.5, polled: true })
    const closed = b.current()
    for (const [moment, price] of [
      ['15:45:20', 26090],
      ['15:46:05', 26100],
    ] as const)
      expect(b.onTick({ time: at(thu, moment), price, tradeTime: at(thu, moment) })).toBeNull()
    expect(
      b.onTick({ time: at(fri, '09:05:00'), price: 26080, tradeTime: at(fri, '09:05:00') })
    ).toBeNull()
    expect(b.current()).toEqual(closed)
  })

  it.each([
    ['W', '2026-12-07'],
    ['M', '2026-12-01'],
  ])("%s: the period's close is Thursday's closing value, kept when history is read again", (interval, start) => {
    const b = new LiveBarBuilder({ interval, session: nse(fri) })
    const period = { time: at(start, '00:00'), open: 25500, high: 26010, low: 25400, close: 26004 }
    b.seed(period, at(fri, '08:45:00'))
    b.setClosing(today(), earlier())
    const u = b.onTick({ time: earlier().until, price: 26031.5, polled: true })
    expect(u?.bar).toMatchObject({ time: period.time, open: 25500, close: 26031.5, high: 26031.5 })
    // History read again a minute later (a reconnect) still ends at the 15:29 value.
    const merged = b.mergeSnapshot([{ ...period }], at(fri, '08:46:00'))
    expect(merged.at(-1)).toMatchObject({ close: 26031.5, high: 26031.5, low: 25400 })
    // Without the last session's window a day history holds is history's alone, as before.
    const plain = new LiveBarBuilder({ interval, session: nse(fri), closing: today() })
    plain.seed(period, at(fri, '08:45:00'))
    expect(plain.onTick({ time: earlier().until, price: 26031.5, polled: true })).toBeNull()
  })
})
