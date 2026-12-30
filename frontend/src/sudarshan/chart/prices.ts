/**
 * The phone chart's price header, outside React: the latest price, held where
 * a tick can change it without re-rendering the page around it, and the line
 * under it that says when the last tick came.
 */
import type { MarketDepth } from 'openalgo-charts'
import { type LiveStatus, opensAtWords } from '@/lib/trading/liveStatus'
import { type Direction, directionOf } from '@/sudarshan/dashboard/format'
import { notWorkedOut } from '@/sudarshan/live/sessionBase'
import type { PhoneTick } from './phoneChart'

/** The latest price, and the latest one the stream delivered. */
export interface Prices {
  tick: PhoneTick | null
  streamed: PhoneTick | null
  /** The five-level book (C9), and the open interest last carried, on a contract. */
  depth: MarketDepth | null
  oi: number | null
  /** The server's answer to 30 levels of the book (D2): 30 or 5, null until it has come. */
  granted: number | null
}

/** Runs a callback before the next paint, or soon where a page has no paints. */
export type FrameScheduler = (run: () => void) => void

const nextFrame: FrameScheduler = (run) => {
  if (typeof requestAnimationFrame === 'function') requestAnimationFrame(() => run())
  else setTimeout(run, 16)
}

/**
 * Holds the price for `useSyncExternalStore`, so a tick re-renders only what
 * reads it. The value is current at once; its readers hear once per frame, so
 * a burst of ticks between two paints renders the header once, at the last.
 */
export class PriceStore {
  private value: Prices = { tick: null, streamed: null, depth: null, oi: null, granted: null }
  private readonly listeners = new Set<() => void>()
  private readonly schedule: FrameScheduler
  private pending = false

  constructor(schedule: FrameScheduler = nextFrame) {
    this.schedule = schedule
  }

  readonly get = (): Prices => this.value

  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener)
    return () => {
      this.listeners.delete(listener)
    }
  }

  set(tick: PhoneTick): void {
    this.value = {
      ...this.value,
      tick,
      streamed: tick.polled ? this.value.streamed : tick,
      // A frame that only moved the book says nothing new of open interest.
      oi: tick.oi ?? this.value.oi,
    }
    this.notify()
  }

  /** The book, on each depth frame: drawn at the next frame with the price. */
  setDepth(depth: MarketDepth): void {
    this.value = { ...this.value, depth }
    this.notify()
  }

  /** What the server granted a sheet that asked for 30 levels; null as it asks, or lets go. */
  setGranted(granted: number | null): void {
    this.value = { ...this.value, granted }
    this.notify()
  }

  private notify(): void {
    if (this.pending) return
    this.pending = true
    this.schedule(() => {
      this.pending = false
      for (const listener of [...this.listeners]) listener()
    })
  }
}

const clockSeconds = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hourCycle: 'h23',
})

/**
 * The line under the price. In a closed market, when it opens: a snapshot
 * the feed sends after hours is not news. Otherwise the time of the last
 * trade where the feed says when it was, so a book that moves while nothing
 * trades does not pass for trading; else when the last tick came (the
 * exchange's time for it where the feed sent one). An index is computed, not
 * traded, so its line is always the last tick. In India time either way.
 */
export function tickLine(
  streamed: PhoneTick | null,
  status: LiveStatus | null,
  now = Date.now(),
  traded = true
): string {
  // A contract that stopped on its expiry day opens no more: its last trade stays named (M3).
  if (status?.line.kind === 'closed' && status.line.stoppedAt === undefined)
    return status.opensAt === null
      ? 'Prices from the last session'
      : `Opens ${opensAtWords(status.opensAt, now)}`
  if (traded && streamed?.tradeTime != null)
    return `Last trade ${clockSeconds.format(new Date(streamed.tradeTime * 1000))}`
  if (streamed) {
    const at = streamed.time !== null ? streamed.time * 1000 : streamed.at
    return `Last tick ${clockSeconds.format(new Date(at))}`
  }
  // v0.25.0 phone review L1: opened after the stop, nothing will ever tick: the price shown is the
  // last one before it.
  if (status?.line.kind === 'closed' && status.line.stoppedAt !== undefined)
    return 'Last price before its stop'
  return 'Waiting for the first tick'
}

/**
 * Whether the price should be drawn grey: it is not real-time and should be
 * (reconnecting, delayed, stale), so it must not pass for current.
 */
export function priceQuiet(status: LiveStatus | null): boolean {
  const line = status?.line
  return (
    line?.kind === 'polling' ||
    line?.kind === 'connecting' ||
    (line?.kind === 'delayed' && line.stale)
  )
}

/**
 * E43: the previous close an index's change is measured from; null until it is worked out in the
 * morning. Upstox sends its last close as this morning's level until then, and the header read a
 * confident 0.00% beside a tile that did not (`notWorkedOut`, the tiles' own rule).
 */
export function closeToMeasure(
  index: boolean,
  ltp: number | null,
  prevClose: number | null,
  now: number
): number | null {
  const idle = notWorkedOut({ level: ltp, prevClose, tradedAt: null, at: now, open: null, index })
  return idle ? null : prevClose
}

/** The change on the previous close, as a sum and a percentage, and which way; null until both are known. */
export function changeOn(
  ltp: number | null,
  prevClose: number | null,
  decimals: number
): { change: number | null; percent: number | null; direction: Direction } {
  const change = ltp !== null && prevClose !== null ? ltp - prevClose : null
  const percent = change !== null && prevClose ? (change / prevClose) * 100 : null
  return { change, percent, direction: change === null ? 'flat' : directionOf(change, decimals) }
}
