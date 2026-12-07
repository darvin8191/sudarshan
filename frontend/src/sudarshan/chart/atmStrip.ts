/**
 * Which strike an index chart shows under its header (M4.15, N13.1), free of React: the
 * at-the-money call and put of the nearest expiry. `atmStrip.vectors.json` pins every rule here.
 *
 * - First sight: the strike nearest the spot (the option chain's own `atmStrike`, a tie to the
 *   lower strike).
 * - After that the strike shown stays until the spot is past the middle between two strikes by a
 *   tenth of the step between them, so the strip does not flick back and forth while the index
 *   sits on a boundary. A plain nearest-strike rule would.
 * - A jump of several strikes moves at once, to the strike the spot has clearly reached.
 * - Only an index's chart, and its future's, has a strip: nothing is read for a share or an option.
 */
import { atmStrike } from '@/sudarshan/options/window'
import { strikeWords } from '@/sudarshan/options/words'
import { contractOf } from './combination'

/** How far past the middle, as a share of the step, the spot must be before the strip moves. */
export const PAST_MIDDLE = 0.1

/** The index underlyings whose charts get the strip, with the exchange their options trade on. */
export const STRIP_INDICES: Readonly<Record<string, 'NFO' | 'BFO'>> = {
  NIFTY: 'NFO',
  BANKNIFTY: 'NFO',
  FINNIFTY: 'NFO',
  MIDCPNIFTY: 'NFO',
  NIFTYNXT50: 'NFO',
  SENSEX: 'BFO',
  BANKEX: 'BFO',
}

/**
 * The chain a chart's strip is of: an index's own, or that of an index future's underlying.
 * Null for anything else (a share, an option, a stock future, an index with no options here).
 */
export function stripChain(
  symbol: string,
  exchange: string
): { exchange: 'NFO' | 'BFO'; underlying: string; future: boolean } | null {
  const venue = exchange.toUpperCase()
  const name = symbol.toUpperCase()
  if (venue === 'NSE_INDEX' || venue === 'BSE_INDEX') {
    const options = STRIP_INDICES[name]
    return options && options[0] === venue[0]
      ? { exchange: options, underlying: name, future: false }
      : null
  }
  const contract = contractOf(name)
  if (contract.right !== 'FUT' || STRIP_INDICES[contract.underlying] !== venue) return null
  return { exchange: venue as 'NFO' | 'BFO', underlying: contract.underlying, future: true }
}

/**
 * The strike to show: `current` until the spot is past the middle to a neighbour by a tenth of
 * the step. Null with no strikes, or with no spot and nothing shown yet.
 */
export function stripStrike(
  strikes: readonly number[],
  spot: number | null,
  current: number | null
): number | null {
  if (strikes.length === 0) return null
  const held = current !== null && strikes.includes(current) ? current : null
  const nearest = atmStrike(spot, strikes)
  if (nearest === null || spot === null) return held
  if (held === null || nearest === held) return nearest
  // The strike beside the nearest one, on the side the strip is coming from.
  const sorted = [...strikes].sort((a, b) => a - b)
  const at = sorted.indexOf(nearest)
  const beside = sorted[nearest > held ? at - 1 : at + 1]
  const middle = (beside + nearest) / 2
  const needed = Math.abs(nearest - beside) * PAST_MIDDLE
  const past = nearest > held ? spot - middle : middle - spot
  return past >= needed - 1e-9 ? nearest : beside
}

const IST_MINUTE = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

/** "ATM moved to 25,950 at 11:02". */
export function movedWords(strike: number, at: number): string {
  return `ATM moved to ${strikeWords(strike)} at ${IST_MINUTE.format(at)}`
}

/** The nearest expiry still trading at `now`; null when none is. */
export function stripExpiry<T extends { date: string; stops_at: number }>(
  expiries: readonly T[],
  now: number
): T | null {
  return (
    [...expiries].sort((a, b) => a.stops_at - b.stops_at).find((each) => each.stops_at > now) ??
    null
  )
}
