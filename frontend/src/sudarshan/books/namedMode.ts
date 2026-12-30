/**
 * The mode an order was decided in (D22, v0.28.0): every order, cancel and change the app's own pages
 * send names the mode on this screen, Live or Analyze, and the server sends nothing when it is in
 * the other one (`sudarshan/books/expected_mode.py`). The two can part because the mode is the
 * app's, not this tab's: it can be switched on another phone while this screen still shows the old
 * one. An exit then went to the sandbox and read as sent, or a practice order went to Upstox.
 *
 * It is named in one place, where the request is built (`api/trading.ts`, `api/scalping.ts`, and the
 * two senders with a request of their own, Protect's and the Action Center's), so a page cannot
 * forget it. On the server's refusal this screen takes the server's mode at once: its banner, its
 * accent and the other book's rows, so the next press is made on what is really there. The page says
 * the refusal in the server's sentence, and lets its "sent" mark go, as for any refusal.
 *
 * The next press, not the second tap of the same finger: that one lands on a button which means the
 * other book by now, and sent the practice order just refused to Upstox. So nothing goes for
 * `TURNED_HOLD_MS` after a press turned the screen (`turnScreen`): `inThisMode` answers with the
 * same refusal, without a request. One clock, here, for every order button of the app.
 */
import { type AppMode, useThemeStore } from '@/stores/themeStore'
import { forgetTurn, noteSwitch, turnWhenFree } from '@/sudarshan/mode/turn'
import { answerBody, asThrown, fromSandbox } from './sendOutcome'

/** The two words the server knows. */
export type ModeWord = 'analyze' | 'live'

/** The mode on this screen now. */
export function modeOnScreen(): ModeWord {
  return useThemeStore.getState().appMode === 'analyzer' ? 'analyze' : 'live'
}

/** `body` with the mode it was decided in: the screen's, unless the caller decided it earlier. */
export function named<T extends object>(
  body: T,
  mode: ModeWord = modeOnScreen()
): T & { expected_mode: ModeWord } {
  return { ...body, expected_mode: mode }
}

/** How long nothing goes after a press that was refused for the mode turned this screen. */
export const TURNED_HOLD_MS = 1_500

/** The refusal that last turned this screen, and until when it answers every other press. */
let turned: { until: number; said: string; mode: ModeWord } | null = null

/**
 * Turn this screen to the server's mode because of a press decided in the other one; `said` is why
 * nothing went. Every order button of the app rests from now for `TURNED_HOLD_MS`. `pressedIn` is
 * the mode the press was made in: the app's own look on waking (`access.ts`) can have turned the
 * screen before the refusal came, and the finger's second tap is no decision then either.
 */
export function turnScreen(
  mode: ModeWord,
  said: string,
  pressedIn: ModeWord = modeOnScreen()
): void {
  if (pressedIn === mode) return
  useThemeStore.getState().setAppMode(mode === 'analyze' ? 'analyzer' : 'live')
  turned = { until: performance.now() + TURNED_HOLD_MS, said, mode }
}

/** The server's refusal of an order decided in the other mode, as its send would have thrown it. */
function refusal(mode: ModeWord, said: string): Error {
  const data = { status: 'error', message: said, mode_changed: true, platform_mode: mode }
  return asThrown(said, { status: 412, data })
}

/** The refusal a press meets while the screen has just been turned; null when it may go. */
function justTurned(): Error | null {
  if (turned === null || performance.now() >= turned.until) return null
  return refusal(turned.mode, turned.said)
}

/** What the server says then (`sudarshan/books/expected_mode.py`), for a form that asks itself. */
const SWITCHED: Readonly<Record<ModeWord, string>> = {
  live: 'The app was switched to Live meanwhile. Nothing was sent.',
  analyze: 'The app was switched to Analyze mode meanwhile. Nothing was sent.',
}

/**
 * For a form the trader fills in (the order ticket, a basket, a spread): throws that refusal when the
 * screen is no longer in the mode the form was opened in. The app looks at the server's mode as the
 * phone wakes, so the screen can turn under an open form, and an order filled in as practice then
 * named Live. Nothing is asked of the server, and the form closes as for its refusal.
 */
export function stillIn(openedIn: ModeWord, now: ModeWord = modeOnScreen()): void {
  if (now === openedIn) return
  turnScreen(now, SWITCHED[now], openedIn)
  throw refusal(now, SWITCHED[now])
}

/**
 * E53: the server says which mode the app is in now (`app_mode_changed`), after every switch, also
 * one made on another device or in Telegram. This screen turns at once, or when what is open on it
 * has closed (`turnWhenFree`), and a press that was on its way meant the other book, so it goes
 * nowhere (`turnScreen`). The page whose own switch it is takes the answer to its request instead.
 * True when the app is in another mode than this screen.
 */
export function heardSwitch(body: unknown): boolean {
  const analyze = (body as { analyze_mode?: unknown } | null | undefined)?.analyze_mode
  if (typeof analyze !== 'boolean') return false
  const now: ModeWord = analyze ? 'analyze' : 'live'
  noteSwitch(analyze ? 'analyzer' : 'live')
  if (useThemeStore.getState().isTogglingMode) return false
  if (modeOnScreen() === now) {
    forgetTurn()
    return false
  }
  turnWhenFree(() => turnScreen(now, SWITCHED[now]))
  return true
}

/** A test starts with no screen turned a moment ago. */
export function forgetTurnForTests(): void {
  turned = null
  forgetTurn()
}

/** Take the server's mode when `body` is its refusal of an order decided in the other one. */
export function takeServerMode(body: unknown, pressedIn?: ModeWord): boolean {
  const answer = body as
    | { mode_changed?: unknown; platform_mode?: unknown; message?: unknown }
    | null
    | undefined
  if (answer?.mode_changed !== true) return false
  const { platform_mode: now, message } = answer
  if (now !== 'analyze' && now !== 'live') return false
  turnScreen(now, String(message ?? ''), pressedIn)
  return true
}

/** Whether a send that threw was refused because the app is in the other mode. */
export function modeChanged(error: unknown): boolean {
  return (answerBody(error) as { mode_changed?: unknown } | null | undefined)?.mode_changed === true
}

/**
 * Whether the sandbox's own event says a failure (`analyzer_update`, hooks/useSocket.ts), so a screen
 * in Analyze mode stays silent about it: one the sandbox answered. A refusal of the app's own, before
 * the sandbox was asked, has no event and was said by nobody: the app is Live now, another exit for
 * the position is on its way, the login has ended.
 */
export function saidBySandbox(appMode: AppMode, error: unknown): boolean {
  return appMode === 'analyzer' && fromSandbox(answerBody(error))
}

/**
 * Send one named request; whatever it answers, this screen ends in the server's mode. Nothing is sent
 * while the screen has just been turned (`turnScreen`).
 */
export async function inThisMode<T extends { data: unknown }>(send: () => Promise<T>): Promise<T> {
  const refused = justTurned()
  if (refused) throw refused
  const pressedIn = modeOnScreen()
  try {
    const answer = await send()
    takeServerMode(answer?.data, pressedIn)
    return answer
  } catch (error) {
    takeServerMode(answerBody(error), pressedIn)
    throw error
  }
}
