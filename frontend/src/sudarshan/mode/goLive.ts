/**
 * E50: the app goes from Analyze to Live only on a yes. One tap on the switch beside the avatar
 * did it before, and the next order went out with real money.
 *
 * `askGoLive` is awaited by the one function that switches the mode (`stores/themeStore.ts`), so
 * the switch of every page asks. The question is drawn once, at the app's root
 * (`GoLiveQuestion.tsx`). Where nothing draws it nobody can answer, and the switch goes as
 * upstream's does. Going back to Analyze asks nothing.
 */
import { create } from 'zustand'

export const useGoLive = create<{ asked: boolean }>(() => ({ asked: false }))

let tell: ((yes: boolean) => void) | null = null
let drawn = 0

/** Ask, and wait for the answer. A second press while it is asked is no yes. */
export function askGoLive(): Promise<boolean> {
  if (drawn === 0) return Promise.resolve(true)
  if (tell) return Promise.resolve(false)
  return new Promise((resolve) => {
    tell = resolve
    useGoLive.setState({ asked: true })
  })
}

/** The first answer counts: the box closing after "Switch to Live" says no more. */
export function answerGoLive(yes: boolean): void {
  const told = tell
  tell = null
  useGoLive.setState({ asked: false })
  told?.(yes)
}

/** The box is on the page; the cleanup of its effect. A question it takes with it is a no. */
export function drawsGoLive(): () => void {
  drawn += 1
  return () => {
    drawn -= 1
    if (drawn === 0) answerGoLive(false)
  }
}
