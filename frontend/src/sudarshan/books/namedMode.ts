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
 */
import { type AppMode, useThemeStore } from '@/stores/themeStore'
import { answerBody } from './sendOutcome'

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

/** Take the server's mode when `body` is its refusal of an order decided in the other one. */
export function takeServerMode(body: unknown): boolean {
  const said = body as { mode_changed?: unknown; platform_mode?: unknown } | null | undefined
  if (said?.mode_changed !== true) return false
  const { platform_mode: now } = said
  if (now !== 'analyze' && now !== 'live') return false
  useThemeStore.getState().setAppMode(now === 'analyze' ? 'analyzer' : 'live')
  return true
}

/** Whether a send that threw was refused because the app is in the other mode. */
export function modeChanged(error: unknown): boolean {
  return (answerBody(error) as { mode_changed?: unknown } | null | undefined)?.mode_changed === true
}

/**
 * Whether the sandbox's own event says a failure (`analyzer_update`, hooks/useSocket.ts), so a screen
 * in Analyze mode stays silent about it: any the server answered, except one refused because the
 * app is Live now, which never reached the sandbox to be told.
 */
export function saidBySandbox(appMode: AppMode, error: unknown): boolean {
  return appMode === 'analyzer' && answerBody(error) !== undefined && !modeChanged(error)
}

/** Send one named request; whatever it answers, this screen ends in the server's mode. */
export async function inThisMode<T extends { data: unknown }>(send: () => Promise<T>): Promise<T> {
  try {
    const answer = await send()
    takeServerMode(answer?.data)
    return answer
  } catch (error) {
    takeServerMode(answerBody(error))
    throw error
  }
}
