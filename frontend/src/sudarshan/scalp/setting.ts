/**
 * The quick-order screen's own settings (D22), kept on this phone like the display settings are
 * (`display.ts`): storage missing or blocked, a choice lasts for the visit.
 *
 * Two of them guard the owner, and both fall back to the safe side: whatever cannot be read is off,
 * or asks.
 *
 * - `reach`: where the screen may buy. `off` as it ships, because it is a new way to press Buy;
 *   `analyze` for Analyze mode only; `on` for Live too.
 * - "Ask before each order" is on. Turning it off lasts for that day in India and for the mode it
 *   was turned off in: one-press buying practised in the sandbox never carries over to Live, and
 *   never to the next morning.
 */
import { useSyncExternalStore } from 'react'
import type { AppMode } from '@/stores/themeStore'
import { istDay } from '@/sudarshan/dashboard/live'
import { DEFAULT_STEP, INDICES, indexOf, type OrderKind, STEPS } from './rules'

export type Reach = 'off' | 'analyze' | 'on'

export interface QuickSettings {
  reach: Reach
  /** The day in India on which one press sends, per mode; any other day asks. */
  onePress: Partial<Record<AppMode, string>>
  kind: OrderKind
  /** Over the ask, in rupees. */
  step: number
  /** Strikes shown either side of the ATM. */
  sides: 1 | 2
  /** The index last opened. */
  index: string
}

export const DEFAULTS: QuickSettings = {
  reach: 'off',
  onePress: {},
  kind: 'LIMIT',
  step: DEFAULT_STEP,
  sides: 1,
  index: INDICES[0].underlying,
}

export const STORAGE_KEY = 'sudarshan-quick-order'

const DAY = /^\d{4}-\d{2}-\d{2}$/

/** What was stored, each part taken only when it is one of its own values. */
export function parseSettings(raw: string | null): QuickSettings {
  let kept: Record<string, unknown> = {}
  try {
    const parsed: unknown = JSON.parse(raw ?? '{}')
    if (typeof parsed === 'object' && parsed !== null) kept = parsed as Record<string, unknown>
  } catch {
    // Unreadable: the defaults, which are off and ask.
  }
  const days = (typeof kept.onePress === 'object' && kept.onePress) || {}
  const onePress: QuickSettings['onePress'] = {}
  for (const mode of ['live', 'analyzer'] as const) {
    const day = (days as Record<string, unknown>)[mode]
    if (typeof day === 'string' && DAY.test(day)) onePress[mode] = day
  }
  return {
    reach: kept.reach === 'analyze' || kept.reach === 'on' ? kept.reach : 'off',
    onePress,
    kind: kept.kind === 'MARKET' ? 'MARKET' : 'LIMIT',
    step: (STEPS as readonly unknown[]).includes(kept.step) ? (kept.step as number) : DEFAULT_STEP,
    sides: kept.sides === 2 ? 2 : 1,
    index:
      indexOf(typeof kept.index === 'string' ? kept.index : null)?.underlying ?? DEFAULTS.index,
  }
}

/** Whether the screen may buy in this mode. */
export function reaches(settings: Pick<QuickSettings, 'reach'>, mode: AppMode): boolean {
  return settings.reach === 'on' || (settings.reach === 'analyze' && mode === 'analyzer')
}

/** Whether each order asks first in this mode, on this day in India. */
export function asksFirst(
  settings: Pick<QuickSettings, 'onePress'>,
  mode: AppMode,
  now: number
): boolean {
  return settings.onePress[mode] !== istDay(now)
}

function read(): QuickSettings {
  try {
    return parseSettings(localStorage.getItem(STORAGE_KEY))
  } catch {
    return DEFAULTS
  }
}

let current = read()
const listeners = new Set<() => void>()

function publish(next: QuickSettings): void {
  current = next
  for (const listener of [...listeners]) listener()
}

export function settingsNow(): QuickSettings {
  return current
}

export function changeSettings(change: Partial<QuickSettings>): void {
  const next = { ...current, ...change }
  // Switched off, it asks again when it is switched on.
  if (next.reach === 'off') next.onePress = {}
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
  } catch {
    // Storage refused: the choice holds until the page is closed.
  }
  publish(next)
}

/** Turn "Ask before each order" on, or off for the rest of the day, in one mode. */
export function setAsksFirst(mode: AppMode, asks: boolean, now = Date.now()): void {
  const { [mode]: _was, ...others } = current.onePress
  changeSettings({ onePress: asks ? others : { ...others, [mode]: istDay(now) } })
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function useQuickSettings(): QuickSettings {
  return useSyncExternalStore(subscribe, settingsNow, settingsNow)
}

/** Tests only: read the storage again, as a new page load does. */
export function reloadSettingsForTests(): void {
  publish(read())
}

// Another tab of the app changed it: follow, so two tabs never disagree on what a press does.
if (typeof window !== 'undefined') {
  window.addEventListener('storage', (event) => {
    if (event.key === STORAGE_KEY || event.key === null) publish(read())
  })
}
