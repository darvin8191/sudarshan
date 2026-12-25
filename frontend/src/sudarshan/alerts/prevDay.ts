/**
 * Breaks of the previous day's high and low, and crossings of its close (M10.2 type 2b), on the
 * form: what it holds, what it sends and what it says. The rules are the alert service's
 * (sudarshan/alerts/market/kinds/prev_day.py): nothing here is typed, so nothing is refused.
 */
import type { PrevDayParams } from '@/api/marketAlerts'
import type { KindPart } from './kinds'

export interface PrevDayForm {
  what: PrevDayParams['what']
  /** For the close only: a high breaks upward and a low downward. */
  direction: 'above' | 'below' | 'either'
}

export function prevDayParams({ what, direction }: PrevDayForm): PrevDayParams {
  return what === 'close' ? { what, direction } : { what }
}

const NOTES = {
  high: 'The high is read from the day’s candle each trading day at 09:05; on a Monday it is Friday’s. An open above it alerts at once. If the price is already above it when you set this, it waits for the price to come back under it and break it again.',
  low: 'The low is read from the day’s candle each trading day at 09:05; on a Monday it is Friday’s. An open below it alerts at once. If the price is already below it when you set this, it waits for the price to come back over it and break it again.',
  close:
    'The day’s first trade only says which side the price starts on; it alerts when the price then crosses the previous close.',
} as const

const LOOKS = { above: 'crosses_above', below: 'crosses_below', either: 'crosses' } as const

export const PREV_DAY: KindPart<PrevDayForm> = {
  label: 'Previous day',
  start: { frequency: 'per_candle', candle: 'day', cooldown: 0 },
  blank: { what: 'high', direction: 'above' },
  from: (params) => {
    const { what, direction = 'above' } = params as PrevDayParams
    return { what, direction }
  },
  params: prevDayParams,
  problem: () => null,
  shown: (own) => (own.what === 'close' ? ['what', 'direction'] : ['what']),
  note: (own) => NOTES[own.what],
  looks: (params) => {
    const { what, direction = 'either' } = params as PrevDayParams
    if (what === 'close') return LOOKS[direction]
    return what === 'high' ? 'at_or_above' : 'at_or_below'
  },
}
