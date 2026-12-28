/**
 * What moment a price line is of (M4.15, E29): its last tick, and the bid and ask in it.
 *
 * A line's `lastUpdate` is when its last tick reached this phone, whatever that tick said. Upstox's
 * ticks said the last price and not the ask, so an ask from a minute before stood beside a price of
 * this second as if both were current, and Quick order made its limit from it. A bid or an ask is as
 * old as the tick that brought it (`bookAt`).
 *
 * A tick says its own time by the broker's clock. That is the time to set against what the server
 * read, which has the server's: a phone set a minute slow would take every tick for the older one.
 */
import type { MarketData, SymbolData } from '@/lib/MarketDataManager'

/** After 2001 in milliseconds: anything else is not a moment (some brokers send words, or 0). */
const EPOCH_MS = 1e12

/** A tick's own time, or its arrival here when it says none. */
function timeOf(tick: MarketData, arrived: number): number {
  const own = Number(tick.timestamp)
  return Number.isFinite(own) && own > EPOCH_MS ? own : arrived
}

/** The time of a line's last tick; of a polled one, when the poll was answered. */
export function tickAtOf(line: SymbolData | undefined): number | null {
  if (line?.lastUpdate === undefined) return null
  return line.updateSource === 'websocket' ? timeOf(line.data, line.lastUpdate) : line.lastUpdate
}

/**
 * The time of a line's bid and ask once `tick` is in it: the tick's when it brings them (a 0 is one:
 * nobody quotes that side), else the time they had, on the same connection only. `epoch` is the
 * connection's, undefined for a poll. Levels of depth alone do not renew them.
 */
export function bookAtOf(
  tick: MarketData,
  arrived: number,
  held: SymbolData | undefined,
  epoch: number | undefined
): number | undefined {
  if (tick.bid_price !== undefined || tick.ask_price !== undefined) return timeOf(tick, arrived)
  return held?.connectionEpoch === epoch ? held?.bookAt : undefined
}
