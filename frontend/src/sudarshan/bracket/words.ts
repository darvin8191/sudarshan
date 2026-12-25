/** The server watch's own sentences on the position's sheet (M5.20). Plain words, no codes. */

import { units } from '@/sudarshan/books/cards/format'
import { price } from '@/sudarshan/books/cards/parts'
import { followedStop, trailPlan } from './levels'
import type { LevelsAsked, Side } from './types'

export const TITLE = 'Server watch'

/** Which kind of stop this is, said wherever one is set or shown. */
export const KIND =
  'Kept by this server, not at Upstox. It works only while the server, its internet, the price feed and the Upstox login work.'
export const SAFER =
  "A stop order resting at Upstox is safer. Use the position's own Stop button for the loss you must not exceed, and the server for a target or a trail."
/** In the sandbox both kinds are kept by this server: nothing rests at Upstox. */
export const SAFER_IN_SANDBOX =
  'In the sandbox this server keeps both kinds. With a Live position a stop order resting at Upstox is safer.'

const rupee = (value: number, exchange: string): string => `₹${price(value, exchange)}`

/** "Sells all 65 at market": what the server does when a level is reached. */
export const closes = (side: Side, quantity: number): string =>
  `${side === 'long' ? 'Sells' : 'Buys back'} all ${units(quantity)} at market`

export interface Shown {
  side: Side
  quantity: number
  average: number
  tick: number
  exchange: string
  /** The last price; null when there is none. */
  last: number | null
}

export function trailLine(shown: Shown, trail: NonNullable<LevelsAsked['trail']>): string {
  const { side, average, tick, exchange, last } = shown
  const plan = trailPlan(side, average, tick, trail)
  const behind = `follows ${rupee(plan.gap, exchange)} behind the best price`
  if (plan.startsAt === null) return `The stop ${behind}.`
  const already = last !== null && (side === 'long' ? last >= plan.startsAt : last <= plan.startsAt)
  const from = already && last !== null ? last : plan.startsAt
  const first = rupee(followedStop(side, from, plan.gap, tick), exchange)
  return already
    ? `The stop ${behind} from now: first at ${first}.`
    : `From ${rupee(plan.startsAt, exchange)} the stop ${behind}: first at ${first}.`
}

/** What the levels do, one sentence each: the form's preview and its question say the same. */
export function whatItDoes(shown: Shown, levels: LevelsAsked): string[] {
  const { side, quantity, exchange } = shown
  const said: string[] = []
  const act = closes(side, quantity)
  if (levels.stop !== null) {
    const way = side === 'long' ? 'falls' : 'rises'
    said.push(`${act} if the price ${way} to ${rupee(levels.stop, exchange)}.`)
  }
  if (levels.trail !== null) said.push(trailLine(shown, levels.trail))
  if (levels.target !== null) {
    const way = side === 'long' ? 'rises' : 'falls'
    said.push(`${act} if the price ${way} to ${rupee(levels.target, exchange)}.`)
  }
  return said
}

/** "14:05": when, on the server's clock and the owner's (IST). */
export const clock = (at: number): string =>
  new Date(at).toLocaleTimeString('en-IN', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone: 'Asia/Kolkata',
  })
