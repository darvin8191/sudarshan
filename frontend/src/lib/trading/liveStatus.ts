/**
 * Whether a chart's prices are arriving in real time, and what its marker
 * says when they are not.
 *
 * The rules and the words are the app's own (`sudarshan/dashboard/live.ts`,
 * `feedLine`): "Real-time" only while the stream is delivering ticks;
 * "Delayed" with the age of the figures while the stream is down and a quote
 * request every few seconds fills in; "Reconnecting" while it is down with
 * nothing filling in; "Stale" when nothing has come for a while in market
 * hours; "Market closed" outside them. This file only follows one chart's
 * inputs over time and asks those rules again when the answer can change.
 *
 * The calendar says when the market is open, and trades say so too: stream
 * ticks whose trade times keep advancing are a market trading, so the chart
 * says "Real-time" while they flow even when the calendar says closed (a
 * special session the holiday list does not carry), and never "Market
 * closed" over prices that are moving.
 *
 * Event driven: a tick, a change of transport or a new calendar re-evaluates
 * it, plus one timer aimed at the next moment the answer can change by itself
 * (prices growing old, or the session opening or closing). Nothing here polls.
 */
import { type FeedLine, feedLine, firstConnectDue, sameFeedState } from '@/sudarshan/dashboard/live'
import { istDay } from './dayWatch'
import type { LastClosingWindow } from './instrumentSession'
import { type ClosingWindow, FLOW_GAP_SEC, type SessionHours } from './liveBars'

/** How prices are reaching the chart. */
export type LiveTransport =
  /** The stream is not up yet, or is down with nothing filling in. */
  | 'connecting'
  /** The stream is up and subscribed. */
  | 'live'
  /** The stream is down; prices come from a quote request every few seconds. */
  | 'polling'

/** What a marker shows, read from a tracker. */
export interface LiveStatus {
  /** What the feed is doing, in the words the whole app uses. */
  line: FeedLine
  /** Wall clock, in milliseconds, of the last price the stream delivered. */
  lastTickAt: number | null
  /** Wall clock, in milliseconds, of the last price from anywhere: the stream, a quote or history. */
  lastUpdateAt: number | null
  /** The exchange's time of the last price, in UTC seconds, when the feed sent one. */
  lastTickTime: number | null
  /** How long without a tick, in market hours, makes the chart's prices stale. */
  staleAfterMs: number
  /** The next session's open, in UTC seconds, while the market is closed and it is known. */
  opensAt: number | null
}

/**
 * How long a chart may go without a tick in market hours before its prices
 * are called stale.
 *
 * - **Indices, 10 seconds.** An index is recomputed and sent about once a
 *   second through the session, so ten seconds without one is a stopped feed,
 *   not a quiet market. The dashboard uses the same figure for its indices.
 * - **Futures and options, 15 seconds.** Liquid contracts change many times a
 *   second and the book moves between trades, so this is several updates
 *   missed. A far strike can sit still for longer, and on a contract somebody
 *   is trading that is worth seeing rather than hiding.
 * - **Everything else, 30 seconds.** Cash equities, commodities and currencies
 *   include thinly traded names that can go half a minute without a trade.
 */
export function staleAfterMs(exchange: string): number {
  if (exchange.endsWith('_INDEX')) return 10_000
  if (exchange === 'NFO' || exchange === 'BFO' || exchange === 'CRYPTO') return 15_000
  return 30_000
}

/**
 * SUDARSHAN (v0.25.0 phone review L2): the cash market's pre-open, in the 15 minutes before its
 * open, for a share or an index of NSE or BSE, as the server's day facts have it
 * (`CASH_DAY` and `PRE_OPEN_MIN` in sudarshan/instrument_session.py), so a chart says it as the
 * dashboard does. F&O has none: its contracts stay closed until they open.
 */
const PRE_OPEN_SEC = 15 * 60
const PRE_OPEN_EXCHANGES = new Set(['NSE', 'BSE', 'NSE_INDEX', 'BSE_INDEX'])

/**
 * SUDARSHAN (v0.30.1): after the cash close NSE goes on sending an index's last value, and the
 * closing value only once its auction is over: on Wed 30 Dec 2026 a chart named 25,148.00 "Closing
 * value" at 15:31 and at 15:38, and the closing value, 25,078.65, came after that. So a value is
 * the closing value when it came as another one than the last, this long after the close or later
 * (the last second's trades still reach the index before), or when it stands this long after its
 * window is over: it can then only be that.
 */
const LAST_TRADES_SEC = 2 * 60
const LATE_VALUE_SEC = 5 * 60

/** Whether a line is worth a marker on a chart that is otherwise quiet about its feed. */
export function needsMarker(line: FeedLine): boolean {
  switch (line.kind) {
    case 'live':
    case 'waiting':
    case 'idle':
      return false
    case 'delayed':
      // Fresh from history and waiting for the first tick is the normal half
      // second after every load; only an old figure is worth saying.
      return line.stale
    default:
      return true
  }
}

const clock = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})
const clockSeconds = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hourCycle: 'h23',
})
const dayAndClock = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  weekday: 'short',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})
const weekdayAndDate = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  weekday: 'short',
  day: 'numeric',
  month: 'short',
})

/** "at 15:44:49" of the same day, "on Mon, 14 Dec at 15:44:49" of an earlier one (v0.26.0). */
function sentWords(at: number, now: number): string {
  const time = `at ${clockSeconds.format(new Date(at))}`
  return istDay(at) === istDay(now) ? time : `on ${weekdayAndDate.format(new Date(at))} ${time}`
}

/**
 * One sentence on what the marker means and what happens next, for its
 * tooltip and for a screen reader. Times rather than ages, so it stays true
 * however long it is shown.
 */
export function liveDetail(status: LiveStatus, now = Date.now()): string {
  const line = status.line
  switch (line.kind) {
    case 'live':
      return 'Prices are arriving in real time.'
    case 'waiting':
      return 'Waiting for the first price.'
    case 'idle':
      return 'Nothing here is priced.'
    case 'polling':
      return line.stale
        ? `No price since ${clockSeconds.format(new Date(line.at))}. The real-time feed is reconnecting and the quotes standing in for it have stopped too.`
        : 'The real-time feed is reconnecting. Prices come from a quote every few seconds until it is back.'
    case 'connecting':
      // SUDARSHAN N16.1: a first connect that has not come in 10 s is said as that.
      if (line.unreached)
        return line.at === null
          ? 'Not connected to real-time prices yet.'
          : `Not connected to real-time prices yet. Prices shown are from ${clockSeconds.format(new Date(line.at))}.`
      if (!line.again) return 'Connecting to real-time prices.'
      return line.at === null
        ? 'The real-time feed dropped and is reconnecting.'
        : `The real-time feed dropped and is reconnecting. Prices shown are from ${clockSeconds.format(new Date(line.at))}.`
    case 'delayed':
      return line.stale
        ? `No price update since ${clockSeconds.format(new Date(line.at))}. The last price shown may be out of date.`
        : `Prices shown are from ${clockSeconds.format(new Date(line.at))}.`
    case 'closed':
      if (line.stoppedAt !== undefined)
        return `This contract stopped trading at ${clock.format(new Date(line.stoppedAt))}, its expiry day's stop. The last price shown is its last trade.`
      if (line.closingAt !== undefined)
        return `The market has closed. The price is the closing value, sent ${sentWords(line.closingAt, now)}.${
          status.opensAt === null ? '' : ` Opens ${opensAtWords(status.opensAt, now)}.`
        }`
      if (line.closingOf !== undefined)
        return `The market has closed. The price is the closing value${
          istDay(line.closingOf) === istDay(now)
            ? ''
            : ` of ${weekdayAndDate.format(new Date(line.closingOf))}`
        }.${status.opensAt === null ? '' : ` Opens ${opensAtWords(status.opensAt, now)}.`}`
      if (line.preOpenUntil !== undefined)
        return `The pre-open is under way. Opens ${opensAtWords(line.preOpenUntil / 1000, now)}.`
      return status.opensAt === null
        ? 'Prices are from the last session.'
        : `Opens ${opensAtWords(status.opensAt, now)}. Prices are from the last session.`
  }
}

/**
 * When a closed market opens next, after the word "Opens": "at 09:15" later
 * the same day, "Thu 09:15" on another. India time, whatever the phone's zone.
 */
export function opensAtWords(opensAt: number, now = Date.now()): string {
  const opens = new Date(opensAt * 1000)
  const sameDay =
    new Date(now).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata' }) ===
    opens.toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata' })
  return sameDay ? `at ${clock.format(opens)}` : dayAndClock.format(opens).replace(', ', ' ')
}

/** A calendar the tracker can ask about the market's phase. */
export interface StatusCalendar extends SessionHours {
  marketStatusAt?(utcSeconds: number): { changesAt: number | null }
}

export interface LiveStatusTrackerOptions {
  exchange: string
  onChange(status: LiveStatus): void
  /** Milliseconds. */
  now?(): number
  setTimer?(run: () => void, ms: number): unknown
  clearTimer?(handle: unknown): void
}

/** When the figures behind a line were last updated, for the lines that say so. */
const ageOf = (line: FeedLine): number | null => ('at' in line ? line.at : null)

/** Longest single wait, so a sleeping machine is caught up within this. */
const MAX_WAIT_MS = 30 * 60_000

/** Follows one chart's prices and says when what its feed line says changes. */
export class LiveStatusTracker {
  private readonly opts: LiveStatusTrackerOptions
  private exchange: string
  private calendar: StatusCalendar | null = null
  private transport: LiveTransport = 'connecting'
  private lastTickAt: number | null = null
  private lastUpdateAt: number | null = null
  private lastTickTime: number | null = null
  /** The newest trade time a stream tick carried, in UTC seconds. */
  private lastTradeTime: number | null = null
  /** Wall clock, in milliseconds, of the last stream tick whose trade time moved on: trades flowing. */
  private flowAt: number | null = null
  private timer: unknown = null
  private shown: FeedLine | null = null
  private destroyed = false
  /** SUDARSHAN (review M3): when this contract stops trading on its expiry day, UTC seconds. */
  private stopsAt: number | null = null
  /** SUDARSHAN (v0.25.0): an index's closing window today, UTC seconds, from the server. */
  private closing: ClosingWindow | null = null
  /** SUDARSHAN (v0.26.0): the last session's, whose value stands until the next pre-open. */
  private earlier: LastClosingWindow | null = null
  /** The exchange's time of the last closing value the stream sent, UTC seconds. */
  private closingAt: number | null = null
  /** The exchange's time of the last price the stream sent, UTC seconds. */
  private lastStreamTime: number | null = null
  /** SUDARSHAN (v0.30.1): the last price, and when it came as another one than that before it. */
  private price: number | null = null
  private changedAt: number | null = null
  /** The instrument they are of, when it was named (`reset`). */
  private instrument: string | null = null
  /** A price has come since this instrument was loaded, from the stream or a quote. */
  private priced = false

  constructor(options: LiveStatusTrackerOptions) {
    this.opts = options
    this.exchange = options.exchange
  }

  private now(): number {
    return this.opts.now ? this.opts.now() : Date.now()
  }

  /**
   * A new instrument, just loaded from history: nothing has ticked for it yet. SUDARSHAN
   * (v0.30.1): with its `symbol`, another timeframe of the one shown keeps its last price and when
   * that came, so a closing value already named stays named.
   */
  reset(exchange: string, symbol = ''): void {
    const instrument = symbol === '' ? null : `${exchange}:${symbol}`
    if (instrument === null || instrument !== this.instrument) this.price = this.changedAt = null
    this.instrument = instrument
    this.exchange = exchange
    this.stopsAt = null
    this.closing = null
    this.earlier = null
    this.closingAt = null
    this.lastStreamTime = null
    this.priced = false
    this.lastTickAt = null
    this.lastTickTime = null
    this.lastTradeTime = null
    this.flowAt = null
    this.lastUpdateAt = this.now()
    this.update()
  }

  setCalendar(calendar: StatusCalendar | null): void {
    this.calendar = calendar
    this.update()
  }

  /**
   * SUDARSHAN (review M3): the contract's own stop on its expiry day, in UTC
   * seconds, from the server. From then on the marker says it has stopped
   * trading, never "Stale", and no next open is promised.
   */
  setStop(stopsAt: number | null): void {
    this.stopsAt = stopsAt
    this.update()
  }

  /**
   * SUDARSHAN (v0.25.0): an index's closing window today, from the server: from the cash close
   * its values are its closing value. They never make the market open (NSE sends them a few
   * seconds apart, which reads as trading), and the line says when the last one came. `earlier`
   * (v0.26.0) is the last session's window: after midnight, the next morning, a weekend or a
   * holiday its value still stands, and the line says so with its day.
   */
  setClosing(window: ClosingWindow | null, earlier: LastClosingWindow | null = null): void {
    this.closing = window
    this.earlier = earlier
    if (this.closingAt === null || this.windowOf(this.closingAt) === null) {
      const last = this.lastStreamTime
      this.closingAt = last !== null && this.closes(last) ? last : null
    }
    this.update()
  }

  /** SUDARSHAN (v0.26.0): the closing window an instant lies in, today's or the last session's. */
  private windowOf(at: number): ClosingWindow | null {
    for (const window of [this.closing, this.earlier])
      if (window !== null && at >= window.from && at <= window.until) return window
    return null
  }

  /** SUDARSHAN (v0.30.1): whether the closing value of a window has come, as the price tells it. */
  private valueCame(window: ClosingWindow): boolean {
    return (
      (this.changedAt !== null && this.changedAt >= window.from + LAST_TRADES_SEC) ||
      this.now() / 1000 > window.until + LATE_VALUE_SEC
    )
  }

  /** SUDARSHAN (v0.30.1): whether a price of that time is a closing value, not the last repeated. */
  private closes(at: number): boolean {
    const window = this.windowOf(at)
    return window !== null && this.valueCame(window)
  }

  /** On a closing window's own day, from the cash close on: the index's market has closed. */
  private afterClose(at: number): boolean {
    return [this.closing, this.earlier].some(
      (window) =>
        window !== null && at >= window.from && istDay(at * 1000) === istDay(window.from * 1000)
    )
  }

  /** SUDARSHAN (v0.26.0): the last session's closing value stands: no later session has begun. */
  private stands(at: number): boolean {
    const earlier = this.earlier
    if (earlier === null || earlier.holdsUntil === null) return false
    return at >= earlier.from && at < earlier.holdsUntil
  }

  setTransport(transport: LiveTransport): void {
    if (transport === this.transport) return
    // While quotes are answering, another failed attempt to reconnect the
    // stream changes nothing a trader can see: still delayed. Only the stream
    // coming back ends the fallback.
    if (transport === 'connecting' && this.transport === 'polling') return
    this.transport = transport
    this.update()
  }

  /**
   * A price arrived. `time` is the exchange's time for it, in UTC seconds,
   * when known; `fromStream` is false for a quote request standing in for the
   * stream, which updates the figures but is never real-time. `tradeTime` is
   * the time of the last trade where the frame carried one: a newer trade
   * within a minute of the one before is the market trading. `price` tells an
   * index's closing value from its last value sent again after the close; without
   * it every price counts as another one.
   */
  noteTick(time?: number, fromStream = true, tradeTime?: number | null, price?: number): void {
    const now = this.now()
    this.lastUpdateAt = now
    this.priced = true
    if (price === undefined || (this.price !== null && price !== this.price))
      this.changedAt = typeof time === 'number' && Number.isFinite(time) ? time : now / 1000
    if (price !== undefined) this.price = price
    if (fromStream) this.lastTickAt = now
    if (typeof time === 'number' && Number.isFinite(time)) {
      this.lastTickTime = time
      if (fromStream) {
        this.lastStreamTime = time
        if (this.closes(time)) this.closingAt = time
      }
    }
    if (fromStream && typeof tradeTime === 'number' && Number.isFinite(tradeTime)) {
      const last = this.lastTradeTime
      if (
        last !== null &&
        tradeTime > last &&
        tradeTime - last <= FLOW_GAP_SEC &&
        !this.afterClose(tradeTime)
      )
        this.flowAt = now
      if (last === null || tradeTime > last) this.lastTradeTime = tradeTime
    }
    // Ticks arrive several times a second; while real-time, the timer already
    // aimed at the moment they would be too old is re-aimed when it fires.
    if (this.shown?.kind !== 'live' || this.timer === null) this.update()
  }

  /** Trades have been flowing within the stale window: the market is open, whatever the calendar says. */
  private flowing(now: number, staleMs: number): boolean {
    return this.flowAt !== null && now - this.flowAt <= staleMs
  }

  status(): LiveStatus {
    const now = this.now()
    const staleMs = staleAfterMs(this.exchange)
    const calendarOpen = this.calendar ? this.calendar.sessionAt(now / 1000) !== null : null
    // SUDARSHAN (v0.25.0): after an index's cash close the server's window says it has closed,
    // unless the calendar lists a session in force now (a special session later that day).
    const closed = this.afterClose(now / 1000) && calendarOpen !== true
    // SUDARSHAN (v0.26.0): so does its last session's, until the next session's pre-open.
    const stands = !closed && this.stands(now / 1000) && calendarOpen !== true
    const marketOpen = closed
      ? false
      : this.flowing(now, staleMs)
        ? true
        : stands
          ? false
          : calendarOpen
    const stopped = this.stopsAt !== null && now >= this.stopsAt * 1000
    let line: FeedLine = stopped
      ? { kind: 'closed', stoppedAt: (this.stopsAt as number) * 1000 }
      : feedLine({
          now,
          marketOpen,
          lastTickAt: this.lastTickAt,
          lastUpdateAt: this.lastUpdateAt,
          connected: this.transport === 'live',
          polling: this.transport === 'polling',
          staleMs,
        })
    const valueAt = this.closingAt
    const window = closed ? this.closing : stands ? this.earlier : null
    if (line.kind === 'closed' && !stopped && window !== null) {
      if (valueAt !== null && valueAt >= window.from && valueAt <= window.until)
        line = { kind: 'closed', closingAt: valueAt * 1000 }
      // SUDARSHAN (v0.29.3): once the window is over, any price is that value. A chart opened then
      // is sent it in a frame stamped later (NSE's last of a day says 16:00), not by its own time.
      else if (this.priced && now / 1000 > window.until && this.valueCame(window))
        line = { kind: 'closed', closingOf: window.from * 1000 }
    }
    let opensAt: number | null = null
    if (line.kind === 'closed' && !stopped && this.calendar) {
      const next = this.calendar.sessionFrom?.(now / 1000)
      opensAt = next ? next.open : null
    }
    // SUDARSHAN (v0.25.0 phone review L2): the 15 minutes before a cash market opens.
    const preOpen =
      line.kind === 'closed' && (line.closingAt ?? line.closingOf) === undefined
        ? this.preOpenFrom(opensAt)
        : null
    if (preOpen !== null && opensAt !== null && now >= preOpen * 1000)
      line = { kind: 'closed', preOpenUntil: opensAt * 1000 }
    return {
      line,
      lastTickAt: this.lastTickAt,
      lastUpdateAt: this.lastUpdateAt,
      lastTickTime: this.lastTickTime,
      staleAfterMs: staleMs,
      opensAt,
    }
  }

  /** When the pre-open before an open starts, UTC seconds; null where this market has none. */
  private preOpenFrom(opensAt: number | null): number | null {
    return opensAt !== null && PRE_OPEN_EXCHANGES.has(this.exchange) ? opensAt - PRE_OPEN_SEC : null
  }

  destroy(): void {
    this.destroyed = true
    this.clearTimer()
  }

  private clearTimer(): void {
    if (this.timer === null) return
    if (this.opts.clearTimer) this.opts.clearTimer(this.timer)
    else clearTimeout(this.timer as ReturnType<typeof setTimeout>)
    this.timer = null
  }

  private update(): void {
    if (this.destroyed) return
    const status = this.status()
    // A new state, or new figures behind the same one: a quote answering
    // every few seconds while the stream is down moves the age a marker shows
    // ("Delayed · updated 2s ago") without changing what it says.
    if (
      !this.shown ||
      !sameFeedState(this.shown, status.line) ||
      ageOf(this.shown) !== ageOf(status.line)
    ) {
      this.shown = status.line
      this.opts.onChange(status)
    }
    this.aim(status)
  }

  /** One timer, at the next instant the line can change without an event. */
  private aim(status: LiveStatus): void {
    this.clearTimer()
    const now = this.now()
    const waits: number[] = []
    if (status.line.kind !== 'closed') {
      // Real-time ends when the last tick is too old; a figure turns stale
      // when the last update is; trades stop counting as a market open once
      // they stop flowing.
      for (const at of [this.lastTickAt, this.lastUpdateAt, this.flowAt])
        if (at !== null) waits.push(at + status.staleAfterMs - now + 1)
    }
    const changesAt = this.calendar?.marketStatusAt?.(now / 1000)?.changesAt
    if (typeof changesAt === 'number' && Number.isFinite(changesAt))
      waits.push(changesAt * 1000 - now + 1)
    if (this.stopsAt !== null) waits.push(this.stopsAt * 1000 - now + 1)
    // SUDARSHAN (v0.26.0): the last session's closing value stands until the next pre-open.
    if (this.earlier?.holdsUntil) waits.push(this.earlier.holdsUntil * 1000 - now + 1)
    if (this.closing)
      for (const late of [0, LATE_VALUE_SEC])
        waits.push((this.closing.until + late) * 1000 - now + 1000)
    // The pre-open starts on its own clock (phone review L2), not at a calendar edge.
    const preOpen = this.preOpenFrom(status.opensAt)
    if (preOpen !== null) waits.push(preOpen * 1000 - now + 1)
    // SUDARSHAN N16.1: "Connecting" turns into "not connected" when the tab's first connect has
    // waited 10 s, which a stock's 30 s stale timer would otherwise say late.
    const due = firstConnectDue()
    const line = status.line
    if (line.kind === 'connecting' && !line.again && !line.unreached && due !== null)
      waits.push(due - now + 1)
    const pending = waits.filter((ms) => ms > 0)
    if (!pending.length) return
    const wait = Math.min(MAX_WAIT_MS, ...pending)
    const run = () => {
      this.timer = null
      this.update()
    }
    this.timer = this.opts.setTimer ? this.opts.setTimer(run, wait) : setTimeout(run, wait)
  }
}
