/**
 * India VIX's rank and percentile in its own last year on the form (M10.2, D9): what it holds, what it
 * sends and what it says. The rules are the alert service's (sudarshan/alerts/market/kinds/
 * vix_rank.py), whose figures are the IV tab's own (options/volContext.ts).
 */
import type { VixRankParams } from '@/api/marketAlerts'
import { VIX } from '@/sudarshan/options/volContext'
import type { KindPart } from './kinds'

export interface VixRankForm {
  what: VixRankParams['what']
  direction: VixRankParams['direction']
  /** As typed. */
  level: string
}

export const NOT_VIX =
  "This is India VIX's own rank. Pick INDIAVIX, or NIFTY or BANKNIFTY for theirs."
export const PLACE_WORDS = 'Enter a whole number from 1 to 99.'

export const isVix = (symbol: string, exchange: string): boolean =>
  symbol.toUpperCase() === VIX.symbol && exchange.toUpperCase() === VIX.exchange

/** The typed level, or null when the service would not take it. */
export function placeOf(text: string): number | null {
  const typed = text.trim()
  const level = /^\d{1,3}$/.test(typed) ? Number(typed) : 0
  return level >= 1 && level <= 99 ? level : null
}

const LOOKS = { above: 'crosses_above', below: 'crosses_below', either: 'crosses' } as const
const MEANS = {
  rank: 'Rank: where India VIX sits between the lowest and the highest close of its last 252 sessions, 0 to 100.',
  percentile:
    'Percentile: the share of its last 252 closes that were below India VIX now, in percent.',
} as const

export const VIX_RANK: KindPart<VixRankForm> = {
  label: 'VIX rank', // E77: beside NIFTY's own "IV rank" before an instrument is picked
  start: { frequency: 'once', candle: 'day', cooldown: 0 },
  blank: { what: 'rank', direction: 'above', level: '' },
  from: (params) => {
    const { what, direction, level } = params as VixRankParams
    return { what, direction, level: String(level) }
  },
  params: ({ what, direction, level }) => ({ what, direction, level: placeOf(level) ?? 0 }),
  problem: ({ level }) => (placeOf(level) === null ? { field: 'level', text: PLACE_WORDS } : null),
  shown: () => ['what', 'direction', 'level'],
  rare: true,
  off: (symbol, exchange) => (isVix(symbol, exchange) ? undefined : NOT_VIX),
  note: ({ what }) =>
    `${MEANS[what]} An open past the level alerts at once; if it is past it as you set this, it alerts when it comes back and crosses again.`,
  looks: (params) => LOOKS[(params as VixRankParams).direction],
}
