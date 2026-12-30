/**
 * E53: when the screen takes a mode it did not choose. The app was switched on another device, in
 * Telegram or by a script, and this page hears of it (`heardSwitch`, books/namedMode.ts), or asks as
 * the phone wakes and as its socket comes back (`syncAppMode`, stores/themeStore.ts).
 *
 * - It says so (`hearMode`): the banner and the colours alone are easily missed. The words go when
 *   they are no longer true (`agreed`).
 * - It turns when nothing that asks is open. A question, a ticket or a sheet was opened in the mode
 *   before, and its button means that mode's book; so what is pressed in it still names the mode it
 *   was asked in, and the server, which is in the other one, sends nothing and says so (D22). Turned
 *   under it, "Close all positions?" asked about the sandbox squared off the real ones (review of
 *   30 Dec 2026, H1). "Switch to Live?" alone does not hold the turn: it goes away with it.
 * - Every order button rests a moment: a press on its way meant the other book.
 */
import { toast } from 'sonner'
import type { AppMode } from '@/stores/themeStore'

/** What the server says to an order decided in the other mode (`sudarshan/books/expected_mode.py`). */
export const SWITCHED: Readonly<Record<AppMode, string>> = {
  live: 'The app was switched to Live meanwhile. Nothing was sent.',
  analyzer: 'The app was switched to Analyze mode meanwhile. Nothing was sent.',
}

/** How long nothing goes after the screen turned by anything but its own switch. */
export const TURNED_HOLD_MS = 1_500

interface Rest {
  mode: AppMode
  /** Why nothing goes, for the press that meets it. */
  said: string
}
let rest: (Rest & { until: number }) | null = null

export function restOrders(mode: AppMode, said: string): void {
  rest = { mode, said, until: performance.now() + TURNED_HOLD_MS }
}

/** The rest a press meets now, or null when it may go. */
export const resting = (): Rest | null =>
  rest !== null && performance.now() < rest.until ? rest : null

const OPEN = ['dialog', 'alertdialog']
  .map((role) => `[role="${role}"]:not([data-state="closed"]):not([data-mode-question])`)
  .join(',')

/** How often a turn that waits looks whether it may go. */
export const LOOK_MS = 200

let waiting: ReturnType<typeof setInterval> | undefined

function forgetTurn(): void {
  clearInterval(waiting)
  waiting = undefined
}

/** Run `turn` now, or as soon as nothing that asks is open. A newer turn takes an older one's place. */
export function turnWhenFree(turn: () => void): void {
  forgetTurn()
  // One that is kept in the page but not shown asks nothing.
  const shown = (box: Element) => box.checkVisibility?.() ?? true
  const asks = () => [...document.querySelectorAll(OPEN)].some(shown)
  if (!asks()) {
    turn()
    return
  }
  waiting = setInterval(() => {
    if (asks()) return
    forgetTurn()
    turn()
  }, LOOK_MS)
}

/**
 * The mode the words on the screen name, and their id. Each telling has an id of its own: the toast
 * library takes words away a frame or two later, and on a page in the background not before it is
 * looked at again, so newer words under the same id would go with the old ones.
 */
let told: { mode: AppMode; id: string } | null = null
let tellings = 0

/** The screen is in `mode`, and so is the app: no turn waits, and words on the other mode go. */
export function agreed(mode: AppMode): void {
  forgetTurn()
  if (told === null || told.mode === mode) return
  toast.dismiss(told.id)
  told = null
}

/** The app is in `mode` and this screen is not, by no doing of its own; `set` puts it there. */
export function hearMode(mode: AppMode, set: () => void): void {
  const live = mode === 'live'
  if (told?.mode !== mode) {
    if (told) toast.dismiss(told.id)
    told = { mode, id: `sd-mode-heard-${++tellings}` }
  }
  toast[live ? 'warning' : 'info'](`The app is in ${live ? 'Live' : 'Analyze'} mode now`, {
    id: told.id,
    description: `Switched on another device or in Telegram.${live ? ' Orders go to your broker.' : ''}`,
    duration: 15_000,
  })
  turnWhenFree(() => {
    set()
    restOrders(mode, SWITCHED[mode])
  })
}

/**
 * The switches the server told of. They come in the order in which they were made, so one is newer
 * than any answer that was asked for before it was heard.
 */
let heard: { count: number; last: AppMode | null } = { count: 0, last: null }

export function noteSwitch(mode: AppMode): void {
  heard = { count: heard.count + 1, last: mode }
}

export const switchesHeard = (): Readonly<typeof heard> => heard

/** A test starts with no turn made or waiting. */
export function forgetTurnForTests(): void {
  forgetTurn()
  rest = null
  told = null
}
