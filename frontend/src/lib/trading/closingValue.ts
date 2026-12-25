/**
 * SUDARSHAN M4.15 M4.1 (v0.26.0): the closing value of a chart's last session, by one rule for
 * every host: the phone chart, and each /trading pane, a computed chart of indices or shares
 * included. (The phone's option combinations have none: their legs' last trade is their close.)
 *
 * After the cash close NSE sends an index's closing value, and a stock that closes by auction
 * prints then; history's last candle can end at the 15:29 trade. The server says when such a
 * value may come today (`closing`) and when the last session's came (`lastClosing`, until today's
 * cash close). What closes that session's last candle:
 *
 * 1. **A value of the window, from the stream.** It carries its own time, so the live-bar builder
 *    takes it as it comes. It is handed over once more when the window becomes known after it, and
 *    when the chart is built anew (another timeframe).
 * 2. **The price shown after it, while no later session has begun.** A quote carries no time, and
 *    until the next pre-open the price it gives is still that value.
 * 3. **The previous close the stream sends with an index's price of the next session**, from its
 *    pre-open to its cash close: it is then the last session's closing value, and the price
 *    shown, the new session's, never is. Taken from the stream alone: a quote does not say which
 *    session its price is of, so in the first seconds of the pre-open its previous close can still
 *    be the day before's. Taken for an index alone: a share's previous close is adjusted on the
 *    day of a bonus or a split, and the candles of the day before are not.
 *
 * The class keeps the last price and the facts, nothing else: no timer, no request, no page.
 */
import type { Bar } from 'openalgo-charts'
import {
  type InstrumentSession,
  instrumentSessionFor,
  type LastClosingWindow,
} from './instrumentSession'
import type { ClosingWindow, LiveBarBuilder, LiveBarUpdate } from './liveBars'
import type { LiveStatusTracker } from './liveStatus'
import type { FrameExtras } from './liveTicks'

/** The two windows a chart closes a session's last candle by, as the server sends them. */
export type ClosingFacts = Pick<InstrumentSession, 'closing' | 'lastClosing'>

/** An index is quoted, never traded: no book, no volume, no count. */
export function isIndexVenue(exchange: string): boolean {
  return exchange.toUpperCase().endsWith('_INDEX')
}

/** The cash markets, whose sessions end with a closing value (instrument_session.py `CASH_DAY`). */
const CASH_VENUES = new Set(['NSE', 'BSE', 'NSE_INDEX', 'BSE_INDEX'])

/**
 * A tick without the counts an index cannot have. The proxy hands an index's LTP subscription the
 * frames of a Quote one too, whose day count is 0 and never rises; taken as a count, it reads every
 * value after 15:30 as a closing auction's book, and the day's last candle keeps the 15:29 value.
 */
export function withoutIndexCount<T extends { dayVolume?: number; ltq?: number }>(
  index: boolean,
  tick: T
): T {
  return index ? { ...tick, dayVolume: undefined, ltq: undefined } : tick
}

const sameWindow = (a: ClosingWindow | null, b: ClosingWindow | null) =>
  a === b || (a !== null && b !== null && a.from === b.from && a.until === b.until)

/**
 * The windows a computed chart closes by: its legs' own, when every leg has the same ones (two
 * indices, say); none when a leg has none or another one, since the line is then no closing value.
 */
export function sharedClosing(legs: ReadonlyArray<ClosingFacts | null>): ClosingFacts {
  const [first] = legs
  if (!first || legs.some((leg) => leg === null)) return { closing: null, lastClosing: null }
  const closing = legs.every((leg) => sameWindow(leg?.closing ?? null, first.closing))
  const last = legs.every((leg) => sameWindow(leg?.lastClosing ?? null, first.lastClosing))
  return { closing: closing ? first.closing : null, lastClosing: last ? first.lastClosing : null }
}

/**
 * The day's facts for a computed chart: its first leg's, with the closing windows its legs share;
 * null when they cannot be had, and for legs that have none: an F&O, commodity or currency
 * contract trades to its session's end, and its last trade is its close. Asked once a day a leg.
 */
export async function combinationSession(
  legs: ReadonlyArray<{ symbol: string; exchange: string }>
): Promise<InstrumentSession | null> {
  if (!legs.length || legs.some((leg) => !CASH_VENUES.has(leg.exchange))) return null
  const found = await Promise.all(legs.map((leg) => instrumentSessionFor(leg.symbol, leg.exchange)))
  const [first] = found
  return first ? { ...first, ...sharedClosing(found) } : null
}

interface Priced {
  price: number
  /** UTC seconds: the price's own time where the feed sent one, else when it was read. */
  time: number
}

export class ClosingValue {
  private closing: ClosingWindow | null = null
  private last: LastClosingWindow | null = null
  private index = false
  /** The newest price shown, stream or quote. */
  private shown: Priced | null = null
  /** The previous close the stream sent last, and the trade time of the frame that carried it. */
  private previous: Priced | null = null
  /** The previous close the chart's builder has already taken. */
  private taken: { builder: LiveBarBuilder; price: number } | null = null
  private of: string | null = null

  /** What is charted now: another timeframe of the same instrument keeps its price and facts. */
  begin(instrument: string): void {
    if (instrument !== this.of) this.reset()
    this.of = instrument
  }

  /** Another instrument: nothing of the last one's stands. */
  reset(): void {
    this.closing = null
    this.last = null
    this.index = false
    this.shown = null
    this.previous = null
    this.taken = null
  }

  /**
   * The day's facts, once the server has answered: kept here, and handed to the live bar and to
   * the marker, which names the closing value of an index alone.
   */
  setFacts(
    facts: ClosingFacts,
    index: boolean,
    builder: LiveBarBuilder | null,
    status?: LiveStatusTracker
  ): void {
    this.closing = facts.closing
    this.last = facts.lastClosing
    this.index = index
    builder?.setClosing(facts.closing, facts.lastClosing)
    status?.setClosing(index ? facts.closing : null, index ? facts.lastClosing : null)
  }

  /**
   * A price as it is shown, with what its frame carried beside it when it came off the stream.
   * True when the previous close among those has a candle to close that it has not closed yet: the
   * host then calls `close`.
   */
  note(
    price: number,
    time: number,
    frame?: Pick<FrameExtras, 'prevClose' | 'prevCloseTime'>
  ): boolean {
    this.shown = { price, time }
    if (frame?.prevClose !== undefined && frame.prevCloseTime !== undefined)
      this.previous = { price: frame.prevClose, time: frame.prevCloseTime }
    const value = this.fromPrevious()
    return value !== null && value.price !== this.taken?.price
  }

  /** Whether a chart with no price yet has a closing value to ask a quote for, at `now` (UTC seconds). */
  wanted(now: number): boolean {
    return this.shown === null && this.windowShowing(now) !== null
  }

  /**
   * The change that closes the session's last candle at its closing value, or null when there is
   * none to make. `held` is the list the host draws, for a candle already behind the forming one.
   */
  close(builder: LiveBarBuilder | null, held: readonly Bar[]): LiveBarUpdate | null {
    const shown = this.shown
    if (!builder || !shown) return null
    const window = this.windowShowing(shown.time)
    if (window)
      return builder.closeSession(window, shown.price, Math.min(shown.time, window.until), held)
    const value = this.fromPrevious()
    if (!value) return null
    if (this.taken?.builder === builder && this.taken.price === value.price) return null
    this.taken = { builder, price: value.price }
    return builder.closeSession(value.window, value.price, value.window.until, held)
  }

  /** The window whose closing value a price shown at `time` (UTC seconds) is, or null. */
  private windowShowing(time: number): ClosingWindow | null {
    if (this.closing && time >= this.closing.from) return this.closing
    const last = this.last
    if (!last || last.holdsUntil === null || time < last.from) return null
    return time < last.holdsUntil ? last : null
  }

  /** The last session's closing value as the stream's previous close gives it, or null. */
  private fromPrevious(): { window: ClosingWindow; price: number } | null {
    const { last, closing } = this
    const previous = this.previous
    if (!this.index || !last || last.holdsUntil === null || !previous) return null
    if (previous.time < last.holdsUntil || (closing && previous.time >= closing.from)) return null
    return { window: last, price: previous.price }
  }
}
