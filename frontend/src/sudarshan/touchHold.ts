/**
 * A control that takes the finger with `touch-action: none` also takes that finger's touch moves
 * (v0.21.0 polish; small items report, left open 2). Every chart on openalgo-charts is such a
 * control: the engine sets `touch-action: none` on the element it draws into, and the phone
 * chart's surface carries it as well.
 *
 * Without this, Chromium reads the finger as a scroll that `touch-action: none` lets scroll
 * nothing, and a finger let go while still moving leaves a fling running: the next tap stops the
 * fling and clicks nothing. Measured on the phone chart in headless Chromium: a timeframe chip
 * tapped 60 ms after a brisk pan pressed nothing 17 times in 20; with the moves taken, 20 in 20.
 * The watchlist's drag handle had the same fault (v0.20.0 phone review L5, `useDragArrange.ts`).
 *
 * The listener sits on the control itself, so it hears only the moves of touches that began on
 * it, from the press to the release: every other touch of the page stays passive and scrolls as
 * ever. Pointer events, which the chart and the press-and-hold read, are not touched. A move the
 * browser will not let go of (`cancelable` false) is left alone. Returns the release.
 */
export function holdTouchMoves(el: HTMLElement): () => void {
  const take = (event: TouchEvent) => {
    if (event.cancelable) event.preventDefault()
  }
  el.addEventListener('touchmove', take, { passive: false })
  return () => el.removeEventListener('touchmove', take)
}
