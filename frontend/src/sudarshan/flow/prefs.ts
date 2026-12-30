// SUDARSHAN M4.19 (D17): what the Order flow page opens with on this phone: the instrument, the view,
// the timeframe and the rows picked last. Kept in this browser; blocked storage only forgets them.
import { TIMEFRAMES, type Timeframe, WIDTHS } from './bars'
import type { FlowView } from './flowChart'

const KEY = 'sudarshan-order-flow'

export interface FlowPrefs {
  id: string
  view: FlowView
  minutes: Timeframe
  /** How many of the service's rows make one drawn row; null: as fits the screen. */
  width: number | null
}

export const DEFAULTS: FlowPrefs = { id: 'NIFTY', view: 'delta', minutes: 3, width: null }

export const asView = (value: unknown): FlowView | null =>
  value === 'delta' || value === 'footprint' ? value : null
export const asMinutes = (value: unknown): Timeframe | null =>
  TIMEFRAMES.find((each) => each === Number(value)) ?? null
const asWidth = (value: unknown): number | null =>
  typeof value === 'number' && (WIDTHS as readonly number[]).includes(value) ? value : null

export function readPrefs(): FlowPrefs {
  try {
    const kept = JSON.parse(localStorage.getItem(KEY) ?? '{}') as Partial<
      Record<keyof FlowPrefs, unknown>
    > | null
    return {
      id: typeof kept?.id === 'string' && kept.id !== '' ? kept.id : DEFAULTS.id,
      view: asView(kept?.view) ?? DEFAULTS.view,
      minutes: asMinutes(kept?.minutes) ?? DEFAULTS.minutes,
      width: asWidth(kept?.width),
    }
  } catch {
    return DEFAULTS
  }
}

export function savePrefs(next: FlowPrefs): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(next))
  } catch {
    /* the choice lasts for this visit */
  }
}
