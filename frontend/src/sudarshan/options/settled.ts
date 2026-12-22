/**
 * When an option has no time value left, and what its Greeks are from then on (M11.5), free of React
 * and of any clock.
 *
 * From 7 December 2026 a stock's contracts trade to 15:45 on their expiry day, but what they settle
 * at is fixed by 15:30: the average price of the last half hour of continuous trading in the cash
 * market (SEBI circular HO/47/11/11(3)2025-MRD-POD2/I/23843/2026, paras 4.2.5 and 4.9.1). Counting
 * those last 15 minutes as time left read every stock option's IV low on its expiry day: 7 percent at
 * 14:00, 18 percent at 15:00. An index's contracts stop at 15:30 itself. OpenAlgo prices the same way
 * since 2.0.4.2 (#2766, `services/option_greeks_service.py`).
 */
import type { Greeks, OptionFlag } from '@/lib/optionGreeks'

const DAY_MS = 86_400_000
const IST_MS = 19_800_000
/** 15:30 in India, from midnight there. */
const FIXED_AT_MS = 55_800_000

/** When a contract's time value ends, from when it stops trading (epoch ms). */
export function timeValueEnds(stopsAt: number): number {
  const midnight = Math.floor((stopsAt + IST_MS) / DAY_MS) * DAY_MS - IST_MS
  return Math.min(stopsAt, midnight + FIXED_AT_MS)
}

/**
 * An option's Greeks while it still trades with its settlement price fixed. Only a stock's does, and a
 * stock's is settled by delivery: in the money it is the shares (delta 1 for a call, -1 for a put),
 * else nothing. There is no time value to work an IV out from.
 */
export function settledLeg(flag: OptionFlag, forward: number, strike: number): Greeks {
  const inTheMoney = flag === 'c' ? forward > strike : forward < strike
  return {
    iv: null,
    delta: inTheMoney ? (flag === 'c' ? 1 : -1) : 0,
    gamma: 0,
    theta: 0,
    vega: 0,
  }
}
