/**
 * What earlier runs of the same picked legs placed, or may have placed, and when (v0.23.0 review
 * M3): kept for the visit, so trading them a second time says so first. Written by "Trade the
 * legs" (one ticket after another) and by the legs placed together, read by both.
 */
import { type PayoffLeg, tradeOrder } from './payoff'

export type Earlier = Record<string, { outcome: 'placed' | 'unconfirmed'; at: number }>
const remembered = new Map<string, Earlier>()

/** Tests only: forget what earlier runs placed. */
export function resetTradeMemoryForTests(): void {
  remembered.clear()
}

/** These legs, their sides, their lots and the book they go to: another of any is another set. */
export const setKeyOf = (legs: readonly PayoffLeg[], sandbox: boolean): string =>
  `${sandbox ? 'sandbox' : 'broker'}:${tradeOrder(legs)
    .map((leg) => `${leg.key}*${leg.side * leg.lots}`)
    .join(',')}`

export const earlierOf = (set: string): Earlier => remembered.get(set) ?? {}

export function rememberTraded(
  set: string,
  key: string,
  outcome: 'placed' | 'unconfirmed',
  at = Date.now()
): void {
  remembered.set(set, { ...(remembered.get(set) ?? {}), [key]: { outcome, at } })
}

const clock = (at: number): string =>
  new Date(at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: false })

export const earlierWords = (was: Earlier[string]): string =>
  was.outcome === 'placed'
    ? `placed at ${clock(was.at)} already`
    : `sent at ${clock(was.at)}, not confirmed`
