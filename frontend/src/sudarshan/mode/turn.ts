/**
 * E53: when the screen takes a mode it did not choose. The app was switched on another device, in
 * Telegram or by a script, and this page hears of it (`heardSwitch`, books/namedMode.ts), or asks as
 * the phone wakes and as its socket comes back (`syncAppMode`, stores/themeStore.ts).
 *
 * A question, a ticket or a sheet that is open was opened in the mode before, and its button means
 * that mode's book. So the screen turns when it has closed, not under it: what is pressed in it still
 * names the mode it was asked in, and the server, which is in the other one, sends nothing and says so
 * (D22). Turned under it, "Close all positions?" asked about the sandbox squared off the real ones
 * (review of 30 Dec 2026, H1). "Switch to Live?" alone does not hold the turn: it goes away with it.
 */
import type { AppMode } from '@/stores/themeStore'

const OPEN = ['dialog', 'alertdialog']
  .map((role) => `[role="${role}"]:not([data-state="closed"]):not([data-mode-question])`)
  .join(',')

/** How often a turn that waits looks whether it may go. */
export const LOOK_MS = 200

let waiting: ReturnType<typeof setInterval> | undefined

/** The turn that waits is out of date: the screen has a newer word on the mode. */
export function forgetTurn(): void {
  clearInterval(waiting)
  waiting = undefined
}

/** Run `turn` now, or as soon as nothing that asks is open. A newer turn takes an older one's place. */
export function turnWhenFree(turn: () => void): void {
  forgetTurn()
  const asks = () => document.querySelector(OPEN) !== null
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
 * The switches the server told of. They come in the order in which they were made, so one is newer
 * than any answer that was asked for before it was heard.
 */
let heard: { count: number; last: AppMode | null } = { count: 0, last: null }

export function noteSwitch(mode: AppMode): void {
  heard = { count: heard.count + 1, last: mode }
}

export const switchesHeard = (): Readonly<typeof heard> => heard
