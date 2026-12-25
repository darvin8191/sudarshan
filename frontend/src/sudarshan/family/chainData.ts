// SUDARSHAN v0.27.0 (M11.12): the numbers of the family phone's read-only option chain, free of
// React. The service sends the strikes with what it knew when it answered; ticks replace a leg's
// price and open interest as they come.
import type { ChainLeg, ChainRow } from './types'

/** What a leg's own ticks say now. */
export interface LegTick {
  ltp?: number
  close?: number | null
  oi?: number
  /** When it came, on this phone's clock. */
  at: number
}

export interface LegNow {
  symbol: string
  ltp: number | null
  /** Today's change of the price, in percent; null while the close is not known. */
  percent: number | null
  oi: number | null
  /** The change in open interest since what it is counted from. */
  change: number | null
}

/** A leg as it stands: its ticks over what the service answered. `seen` is the first open interest
 *  this phone had for a leg the service had none for. */
export function legNow(leg: ChainLeg, tick: LegTick | undefined, seen: number | undefined): LegNow {
  const ltp = tick?.ltp ?? leg.ltp
  const close = tick?.close ?? leg.close
  const oi = tick?.oi ?? leg.oi
  const before = leg.before ?? seen ?? null
  return {
    symbol: leg.symbol,
    ltp,
    percent: ltp !== null && close !== null && close > 0 ? ((ltp - close) / close) * 100 : null,
    oi,
    change: oi !== null && before !== null ? oi - before : null,
  }
}

export interface RowNow {
  strike: number
  call: LegNow | null
  put: LegNow | null
}

/** Put open interest over call open interest of the strikes on the screen, where both sides are
 *  known; null while either is not. It is these strikes' ratio, never the whole expiry's. */
export function pcrOf(rows: readonly RowNow[]): { ratio: number; strikes: number } | null {
  let calls = 0
  let puts = 0
  let strikes = 0
  for (const row of rows) {
    const call = row.call?.oi ?? null
    const put = row.put?.oi ?? null
    if (call === null || put === null) continue
    calls += call
    puts += put
    strikes += 1
  }
  return calls > 0 && strikes > 0 ? { ratio: puts / calls, strikes } : null
}

/** The most open interest of any leg on the screen, for the bars under the figures. */
export function mostOi(rows: readonly RowNow[]): number {
  return rows.reduce((most, row) => Math.max(most, row.call?.oi ?? 0, row.put?.oi ?? 0), 0)
}

/** The strike nearest the index. */
export function nearestStrike(rows: readonly { strike: number }[], spot: number | null) {
  if (spot === null || rows.length === 0) return null
  return rows.reduce((best, row) =>
    Math.abs(row.strike - spot) < Math.abs(best.strike - spot) ? row : best
  ).strike
}

/** How many strikes the index may move from the middle before the screen asks for others. */
export const DRIFT = 4

/** Whether the index has left the middle of the strikes shown, so the ones around it are others. */
export function drifted(rows: readonly ChainRow[], spot: number | null, listed: number): boolean {
  if (spot === null || rows.length < 2 || listed <= rows.length) return false
  const at = rows.findIndex((row) => row.strike === nearestStrike(rows, spot))
  return Math.abs(at - (rows.length - 1) / 2) > DRIFT
}
