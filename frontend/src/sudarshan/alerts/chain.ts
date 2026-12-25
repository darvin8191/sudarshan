/**
 * An index's option chain on the form (M10.2, D9): its put-call ratio against a level, and its max
 * pain moving to another strike. The rules are the alert service's (sudarshan/alerts/market/chain.py
 * and its two kinds): both are of the 21 strikes nearest the money of the nearest expiry, and follow
 * 42 options beside the index, which count against the instruments alerts can follow at once.
 */
import type { AlertRow, Limits, MaxPainParams, PcrParams } from '@/api/marketAlerts'
import { snap } from './figures'
import type { KindPart } from './kinds'

/** The indices whose chain the app offers (options/UnderlyingSheet.tsx), as chain.py lists them. */
const OFFERED = new Set(['NIFTY', 'BANKNIFTY', 'FINNIFTY', 'MIDCPNIFTY', 'SENSEX', 'BANKEX'])
/** The calls and puts of 21 strikes. */
export const OPTIONS_FOLLOWED = 42

export const NOT_OFFERED =
  'Put-call ratio and max pain alerts are set on an index: NIFTY, BANKNIFTY, FINNIFTY, MIDCPNIFTY, SENSEX or BANKEX.'
export const RATIO_WORDS = 'Enter the put-call ratio, from 0.10 to 10.'

const off = (symbol: string, exchange: string): string | undefined =>
  exchange.toUpperCase().endsWith('_INDEX') && OFFERED.has(symbol.toUpperCase())
    ? undefined
    : NOT_OFFERED

/** The typed ratio as the service stores it ("1.2" is "1.20"), or null when it takes none such. */
export function ratioOf(text: string): string | null {
  const snapped = snap('ratio', text)
  return snapped !== null && Number(snapped) >= 0.1 && Number(snapped) <= 10 ? snapped : null
}

export interface PcrForm {
  direction: PcrParams['direction']
  /** As typed. */
  level: string
}

const LOOKS = { above: 'crosses_above', below: 'crosses_below', either: 'crosses' } as const

export const PCR: KindPart<PcrForm> = {
  label: 'Put-call ratio',
  start: { frequency: 'once', candle: 15, cooldown: 0 },
  blank: { direction: 'above', level: '' },
  from: (params) => {
    const { direction, level } = params as PcrParams
    return { direction, level }
  },
  params: ({ direction, level }) => ({ direction, level: ratioOf(level) ?? level.trim() }),
  problem: ({ level }) => (ratioOf(level) === null ? { field: 'level', text: RATIO_WORDS } : null),
  shown: () => ['direction', 'level'],
  rare: true,
  off,
  note: () =>
    'Of the 21 strikes nearest the money, nearest expiry: puts’ open interest over calls’, every second from 09:15 to 15:30. The option chain page counts every strike, so its PCR can differ. A level it is past already when the alert is set, at the open, or when the strikes are placed again around the index, is not told: it alerts when the ratio comes back and crosses it.',
  looks: (params) => LOOKS[(params as PcrParams).direction],
}

export const MAX_PAIN: KindPart<MaxPainParams> = {
  label: 'Max pain',
  start: { frequency: 'every_time', candle: 'day', cooldown: 60 },
  blank: {},
  from: () => ({}),
  params: () => ({}),
  problem: () => null,
  shown: () => [],
  rare: true,
  off,
  noClose:
    'Max pain is told once it has stood at another strike for 3 minutes, so ‘At candle close’ is not available for it.',
  note: () =>
    'Of the 21 strikes nearest the money, nearest expiry: the strike at which their writers would pay out least. You are told once it has stood at another strike for 3 minutes. The option chain page counts every strike, so its max pain can differ.',
  looks: () => 'crosses',
}

/** What one of these alerts would add to the instruments followed, and whether there is room. */
export function chainRoom(
  symbol: string,
  exchange: string,
  alerts: ReadonlyArray<Pick<AlertRow, 'status' | 'kind' | 'symbol' | 'exchange'>>,
  limits: Limits
): { adds: number; fits: boolean } {
  const here = alerts.filter(
    (each) => each.status === 'active' && each.symbol === symbol && each.exchange === exchange
  )
  const followed = here.some(({ kind }) => kind === 'pcr' || kind === 'max_pain')
  const adds = followed ? 0 : OPTIONS_FOLLOWED + (here.length > 0 ? 0 : 1)
  return { adds, fits: adds === 0 || limits.instruments_used + adds <= limits.instruments }
}
