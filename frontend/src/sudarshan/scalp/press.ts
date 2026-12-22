/**
 * Nothing changes under a finger (D22). While a finger is on the quick-order screen, the strikes
 * and the buttons it shows stand still; the strike and the price a press sends are the ones that
 * were on the button when the finger went down, whatever the market did before it came up.
 *
 * - `usePressLock` knows that a finger is down, from the first touch until just after it lifts:
 *   the browser sends the tap itself a moment after the finger has gone, and the label must not
 *   change in that moment either.
 * - `useFrozen` keeps what was last drawn while the finger is down.
 * - `take` gives a tap what its button held when the finger landed on it. A key or a screen reader
 *   has no finger: it takes what is drawn now.
 *
 * A finger the browser took for scrolling, or that lifted elsewhere, presses nothing. One whose
 * end was never told (a tab put away mid-press) lets go by itself.
 */
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'

/** How long after a finger lifts the screen still stands: the tap it made arrives within this. */
export const RELEASE_MS = 80
/** On a busy phone the tap can come later: what the finger landed on is kept for it this long. */
export const LATE_TAP_MS = 1_000
/** A finger down longer than this is taken as gone. */
export const STUCK_MS = 10_000

export interface Pressed<T> {
  value: T
  /** When the finger went down; for a key, now. */
  at: number
}

export interface PressLock {
  /** A finger is on the screen, or has just left it. */
  down: boolean
  /** For the screen's root element, so a finger anywhere on it, or on a sheet it opened, counts. */
  onPointerDownCapture: () => void
  /** For a button's `onPointerDown`: what it holds as the finger lands. */
  land: (button: string, value: unknown) => void
  /** For the same button's `onClick`: what it held then, or `now` when no finger landed on it. */
  take: <T>(button: string, now: T) => Pressed<T>
}

export function usePressLock(): PressLock {
  const [down, setDown] = useState(false)
  const landed = useRef<{ button: string; value: unknown; at: number } | null>(null)
  /** When the finger lifted; null while it is down, or was never told to have gone. */
  const liftedAt = useRef<number | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)

  const releaseIn = useCallback((ms: number) => {
    if (timer.current !== null) clearTimeout(timer.current)
    timer.current = setTimeout(() => {
      timer.current = null
      if (liftedAt.current === null) landed.current = null
      setDown(false)
    }, ms)
  }, [])

  useEffect(() => {
    const lifted = () => {
      if (timer.current === null) return
      liftedAt.current = Date.now()
      releaseIn(RELEASE_MS)
    }
    /** The browser took the touch (a scroll), or the page went away: no tap will come of it. */
    const gone = () => {
      landed.current = null
      lifted()
    }
    const hidden = () => {
      if (document.visibilityState === 'hidden') gone()
    }
    window.addEventListener('pointerup', lifted)
    window.addEventListener('pointercancel', gone)
    window.addEventListener('blur', gone)
    document.addEventListener('visibilitychange', hidden)
    return () => {
      window.removeEventListener('pointerup', lifted)
      window.removeEventListener('pointercancel', gone)
      window.removeEventListener('blur', gone)
      document.removeEventListener('visibilitychange', hidden)
      if (timer.current !== null) clearTimeout(timer.current)
      timer.current = null
    }
  }, [releaseIn])

  const onPointerDownCapture = useCallback(() => {
    landed.current = null
    liftedAt.current = null
    setDown(true)
    releaseIn(STUCK_MS)
  }, [releaseIn])

  const land = useCallback((button: string, value: unknown) => {
    landed.current = { button, value, at: Date.now() }
  }, [])

  const take = useCallback(<T>(button: string, now: T): Pressed<T> => {
    const held = landed.current
    landed.current = null
    const late = liftedAt.current !== null && Date.now() - liftedAt.current > LATE_TAP_MS
    return held !== null && held.button === button && !late
      ? { value: held.value as T, at: held.at }
      : { value: now, at: Date.now() }
  }, [])

  return { down, onPointerDownCapture, land, take }
}

/** `value` as it moves, or as it was last drawn while `frozen`. */
export function useFrozen<T>(value: T, frozen: boolean): T {
  const drawn = useRef(value)
  const shown = frozen ? drawn.current : value
  useLayoutEffect(() => {
    drawn.current = shown
  })
  return shown
}

/**
 * When what a button names last changed without the trader's doing, for `askReasons`: a strike
 * that rolled with the index, a chain that has just arrived. `mine` is told what a tap of the
 * trader's own is about to put there, and that change does not count.
 */
export function useChangedAt(name: string | null): {
  at: () => number | null
  mine: (next: string | null) => void
} {
  const drawn = useRef<string | null>(null)
  const own = useRef<{ next: string | null } | null>(null)
  const changedAt = useRef<number | null>(null)
  useLayoutEffect(() => {
    if (drawn.current === name) return
    drawn.current = name
    changedAt.current = own.current !== null && own.current.next === name ? null : Date.now()
    own.current = null
  }, [name])
  return {
    at: useCallback(() => changedAt.current, []),
    mine: useCallback((next: string | null) => {
      own.current = { next }
    }, []),
  }
}
