/**
 * What the form shows of the levels before they are set (M5.20). The server decides
 * (sudarshan/bracket/rules.py over services/risk); nothing here judges a price. These few sums
 * are the same ones, held together by one file of worked cases both sides read
 * (sudarshan/bracket/tests/vectors/levels.json).
 */
import type { Side, TrailAsked, Unit } from './types'

/** Python's round(): a half goes to the even neighbour, so both sides land on the same step. */
function nearest(value: number): number {
  const floor = Math.floor(value)
  const part = value - floor
  if (part !== 0.5) return Math.round(value)
  return floor % 2 === 0 ? floor : floor + 1
}

/** `value` on the nearest price step. */
export function snap(value: number, tick: number): number {
  return Number((tick > 0 ? nearest(value / tick) * tick : value).toFixed(4))
}

/** A distance typed in points or percent of the average, in points on the price step. */
export function inPoints(value: number, unit: Unit, average: number, tick: number): number {
  return snap(unit === 'percent' ? (value * average) / 100 : value, tick)
}

/** Where a trail that follows stands behind the best price. */
export function followedStop(side: Side, best: number, gap: number, tick: number): number {
  return snap(side === 'long' ? best - gap : best + gap, tick)
}

export interface TrailPlan {
  gap: number
  start: number
  /** The price from which it follows; null when there is none above zero. */
  startsAt: number | null
}

export function trailPlan(side: Side, average: number, tick: number, asked: TrailAsked): TrailPlan {
  const gap = inPoints(asked.gap_value, asked.gap_unit, average, tick)
  const start = inPoints(asked.start_value, asked.start_unit, average, tick)
  const ahead = Math.max(start, tick) // a start of 0 is "as soon as in profit"
  const price = side === 'long' ? average + ahead : average - ahead
  return { gap, start, startsAt: price > 0 ? snap(price, tick) : null }
}

/** What the position would have made or lost at a level, before the market order's own slip. */
export const resultAt = (side: Side, average: number, quantity: number, level: number): number =>
  (side === 'long' ? level - average : average - level) * quantity
