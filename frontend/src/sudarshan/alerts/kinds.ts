/**
 * The kinds of market alert that are a module each on the phone too (M10.2, v0.26.0 on), as the
 * alert service has them (sudarshan/alerts/market/kinds/): what the form and the cards ask of a
 * kind, and the one line that registers it.
 *
 * To add a kind: its name in `AlertKind` and its params in api/marketAlerts.ts, its part in a
 * module of its own and one line in `PARTS` here, and its fields in a component with one line in
 * KindFields.tsx. The type check fails until each is there.
 */
import type { AlertKind, Candle, Frequency, Params, PriceOp } from '@/api/marketAlerts'
import { MAX_PAIN, PCR } from './chain'
import { INDICATOR } from './indicator'
import { IV_RANK } from './ivRank'
import { POSITION } from './position'
import { PREV_DAY } from './prevDay'
import { VIX_RANK } from './vixRank'

/** One kind, `F` being what the form holds for it (typed text as typed). */
export interface KindPart<F> {
  /** Its name under "Alert when". */
  label: string
  /** How a new alert of it starts: how often, its candle and its wait (contract 1.3). */
  start: { frequency: Frequency; candle: Candle; cooldown: number }
  /** What the form holds for it as a new alert opens, and for an alert being edited. */
  blank: F
  from: (params: Params) => F
  /** The params as the service stores them. */
  params: (own: F) => Params
  /** What is refused before Save: the field, and the sentence under it. */
  problem: (own: F) => { field: string; text: string } | null
  /** Its fields on the screen now, by the service's names: a refusal marks one of them. */
  shown: (own: F) => string[]
  /** How often it can fire, when not every way. */
  frequencies?: Array<{ value: Frequency; label: string }>
  /** Sent once on a day, or once: no candle to pick and no wait. */
  onceADay?: boolean
  /** Its own candles, for a kind judged on candles however often it fires. */
  candles?: Array<{ value: Candle; label: string }>
  /**
   * Set on a few instruments only: for any other it is not among the choices (unless it is the one
   * picked), so the row and the reasons under it stay short. `elsewhere`: so on MCX and currency.
   */
  rare?: boolean | 'elsewhere'
  /** Why it is off for an instrument, in the service's words. */
  off?: (symbol: string, exchange: string) => string | undefined
  /** Why 'At candle close' is off for it, in the service's words. */
  noClose?: string
  /** Said under its fields. */
  note?: (own: F, candle: Candle) => string
  /** The price check its condition looks like, for the arrow on its card. */
  looks: (params: Params) => PriceOp
}

/** What the form holds for these kinds, by kind: only the kind's own module reads it. */
export type OwnFields = Partial<Record<AlertKind, unknown>>

/** The registry holds every part the same way; only its own module knows what `F` is. */
const held = <F>(part: KindPart<F>) => part as unknown as KindPart<unknown>

const PARTS = {
  indicator: held(INDICATOR),
  prev_day: held(PREV_DAY),
  position: held(POSITION),
  pcr: held(PCR),
  max_pain: held(MAX_PAIN),
  vix_rank: held(VIX_RANK),
  iv_rank: held(IV_RANK),
} satisfies Partial<Record<AlertKind, KindPart<unknown>>>

export type OwnKind = keyof typeof PARTS

export const OWN_KINDS = Object.keys(PARTS) as OwnKind[]

export const isOwnKind = (kind: AlertKind): kind is OwnKind => kind in PARTS

export function partOf(kind: OwnKind): KindPart<unknown>
export function partOf(kind: AlertKind): KindPart<unknown> | undefined
export function partOf(kind: AlertKind): KindPart<unknown> | undefined {
  return isOwnKind(kind) ? PARTS[kind] : undefined
}

/** Every kind's fields as a new form opens. */
export function blankOwn(): OwnFields {
  return Object.fromEntries(OWN_KINDS.map((kind) => [kind, PARTS[kind].blank]))
}
