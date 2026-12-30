/**
 * Volume spike alerts on the form (M10.2 type 4): what the form shows for a typed multiple, as the
 * alert service will store it, its choices and its sentences. The arithmetic is the service's own
 * (sudarshan/alerts/market/volume.py) and is held to the same vectors
 * (sudarshan/alerts/tests/vectors/volume.json, group `snap`).
 */
import type { Frequency, VolumeParams, VolumeWindow } from '@/api/marketAlerts'
import { isOther } from './words'

export type VolumeWay = VolumeParams['way']

/**
 * A typed multiple as the service stores it: one decimal at most and no trailing zero ("2.50" is
 * "2.5", "2.55" is "2.6"). Half goes up. Null for anything but plain digits with one '.'.
 */
export function snapTimes(text: string): string | null {
  const typed = text.trim()
  if (!/^(\d+\.?\d*|\.\d+)$/.test(typed)) return null
  const [whole, frac = ''] = typed.split('.')
  let tenths = BigInt(`${whole || '0'}${frac.slice(0, 1).padEnd(1, '0')}`)
  if (Number(frac[1] ?? '0') >= 5) tenths += BigInt(1)
  const head = (tenths / BigInt(10)).toString()
  const last = (tenths % BigInt(10)).toString()
  return last === '0' ? head : `${head}.${last}`
}

/** Whether a snapped multiple is one the service takes: from 1.1 to 100 times. */
export function timesInRange(text: string): boolean {
  const shown = snapTimes(text)
  return shown !== null && Number(shown) >= 1.1 && Number(shown) <= 100
}

/** The least volume as the service takes it: a whole number, '' or 0 for none. Null: not one. */
export function floorOf(text: string): number | null {
  const typed = text.trim()
  if (typed === '') return 0
  if (!/^\d{1,11}$/.test(typed)) return null
  const value = Number(typed)
  return value <= 10_000_000_000 ? value : null
}

export const VOLUME_WAYS: Array<{ value: VolumeWay; label: string }> = [
  { value: 'window', label: 'Last minutes' },
  { value: 'day', label: 'Day’s volume' },
]

/** The usual is the mean of this many earlier windows, so a window needs one more behind it. */
export const EARLIER = 6
/** The longest day's session of NSE and BSE, in minutes (F&O, 09:15 to 15:45). */
const SESSION_MIN = 390
const TOO_LONG =
  'A 60-minute window needs 7 hours of trading before it can be checked, longer than a day’s session.'

/** The windows, with the one no session of NSE or BSE can warm up switched off and why. */
export const VOLUME_WINDOWS: Array<{ value: VolumeWindow; label: string; off?: string }> = (
  [1, 5, 15, 30, 60] as const
).map((value) => ({
  value,
  label: `${value} min`,
  off: (EARLIER + 1) * value > SESSION_MIN ? TOO_LONG : undefined,
}))
const EVERY_WINDOW = VOLUME_WINDOWS.map(({ value, label }) => ({ value, label }))

/** The windows for an instrument: MCX and currency trade for 8 hours and more, so for them all. */
export const windowsFor = (exchange: string | undefined): typeof VOLUME_WINDOWS =>
  exchange !== undefined && isOther(exchange) ? EVERY_WINDOW : VOLUME_WINDOWS

/** Why volume is off for an index, in the server's own sentence (spec.py). */
export const NO_VOLUME = 'An index has no traded volume. Use its future.'

/** What each way starts with: every time with 15 minutes between, or once a day. */
export const WAY_DEFAULTS: Record<VolumeWay, { frequency: Frequency; cooldown: number }> = {
  window: { frequency: 'every_time', cooldown: 900 },
  day: { frequency: 'per_candle', cooldown: 0 },
}

/** Said under the window way: how long it needs before it can check. */
export function warmUpWords(window: VolumeWindow): string {
  const minutes = (EARLIER + 1) * window
  const span = minutes % 60 === 0 ? `${minutes / 60} h` : `${minutes} minutes`
  return `It compares with the six ${window === 1 ? 'minutes' : `${window}-minute windows`} before, so it needs ${span} of today’s session first. Its card says until when, and again after a restart of the alert service.`
}

export const DAY_WORDS =
  'The average is the mean daily volume of the last 20 complete sessions, read each trading day at 09:05. Until it is read the card says it is waiting.'

/** The form's own sentences for text that is not what the field takes. */
export const VOLUME_NOT_PLAIN = {
  times:
    "Type how many times in plain digits, from 1.1 to 100, with one '.' before any decimal, like 3 or 2.5.",
  floor: 'Type the least volume as a whole number, or leave it empty for none.',
} as const

/** The params as the service stores them, from what the form holds. */
export function volumeParams(form: {
  volWay: VolumeWay
  volWindow: VolumeWindow
  volTimes: string
  volDayTimes: string
  volFloor: string
}): VolumeParams {
  if (form.volWay === 'day') {
    return { way: 'day', days: 20, times: snapTimes(form.volDayTimes) ?? form.volDayTimes.trim() }
  }
  return {
    way: 'window',
    window: form.volWindow,
    times: snapTimes(form.volTimes) ?? form.volTimes.trim(),
    floor: floorOf(form.volFloor) ?? 0,
  }
}
