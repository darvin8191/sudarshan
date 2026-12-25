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
 * - A press is timed by the touch itself (`touchedAt`), not by when the page came to handle it: a
 *   busy phone handles a touch late, and what changed in between changed under the finger.
 *
 * A finger the browser took for scrolling, or that lifted elsewhere, presses nothing. One whose
 * end was never told (a tab put away mid-press) lets go by itself. Two thumbs are two fingers: the
 * screen stands until both have gone, and each button keeps what its own finger landed on.
 */
import { type RefObject, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'

/** How long after a finger lifts the screen still stands: the tap it made arrives within this. */
export const RELEASE_MS = 80
/** On a busy phone the tap can come later: what the finger landed on is kept for it this long. */
export const LATE_TAP_MS = 1_000
/** A finger down longer than this is taken as gone. */
export const STUCK_MS = 10_000

/** What a touch tells of its own time: the browser's event, or React's. */
export interface Touched {
  timeStamp?: number
}

/**
 * When the finger touched the glass, by this phone's clock. The browser stamps a touch as it
 * happens, and the page may handle it much later. Browsers count that stamp from the page's start;
 * older ones, and the test's, from 1970. A stamp that makes no sense is not trusted: now.
 */
export function touchedAt(event?: Touched): number {
  const now = Date.now()
  const stamp = event?.timeStamp
  if (typeof stamp !== 'number' || !(stamp > 0)) return now
  const late = stamp > 1e12 ? now - stamp : performance.now() - stamp
  return late > 0 && late < STUCK_MS ? now - late : now
}

export interface Pressed<T> {
  value: T
  /** When the finger went down; for a key, now. */
  at: number
}

export interface PressLock {
  /** A finger is on the screen, or has just left it. */
  down: boolean
  /** For the screen's root element, so a finger anywhere on it, or on a sheet it opened, counts. */
  onPointerDownCapture: (event: { pointerId?: number }) => void
  /** For a button's `onPointerDown`: what it holds as the finger lands, and the touch itself. */
  land: (button: string, value: unknown, event?: Touched) => void
  /** For the same button's `onClick`: what it held then, or `now` when no finger landed on it. */
  take: <T>(button: string, now: T) => Pressed<T>
}

/** What a button held when a finger landed on it, which finger, and when that one lifted. */
interface Landed {
  value: unknown
  at: number
  finger: number
  liftedAt: number | null
}

export function usePressLock(): PressLock {
  const [down, setDown] = useState(false)
  const landed = useRef(new Map<string, Landed>())
  /** The fingers down now, by the browser's own number: two thumbs press two buttons. */
  const fingers = useRef(new Set<number>())
  const finger = useRef(0)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)

  const releaseIn = useCallback((ms: number) => {
    if (timer.current !== null) clearTimeout(timer.current)
    timer.current = setTimeout(() => {
      timer.current = null
      if (fingers.current.size > 0) {
        // Never told that it had gone: whatever it landed on is not what a later tap means.
        fingers.current.clear()
        landed.current.clear()
      }
      setDown(false)
    }, ms)
  }, [])

  useEffect(() => {
    const numberOf = (event: Event): number => (event as PointerEvent).pointerId ?? 0
    const lift = (id: number) => {
      if (!fingers.current.delete(id)) return
      for (const each of landed.current.values()) if (each.finger === id) each.liftedAt = Date.now()
      if (fingers.current.size === 0) releaseIn(RELEASE_MS)
    }
    const lifted = (event: Event) => lift(numberOf(event))
    /** The browser took the touch for a scroll: no tap will come of it. */
    const taken = (event: Event) => {
      const id = numberOf(event)
      for (const [button, each] of landed.current)
        if (each.finger === id) landed.current.delete(button)
      lift(id)
    }
    /** The page was put away: no finger on it means anything any more. */
    const away = () => {
      landed.current.clear()
      if (fingers.current.size === 0) return
      fingers.current.clear()
      releaseIn(RELEASE_MS)
    }
    const hidden = () => {
      if (document.visibilityState === 'hidden') away()
    }
    window.addEventListener('pointerup', lifted)
    window.addEventListener('pointercancel', taken)
    window.addEventListener('blur', away)
    document.addEventListener('visibilitychange', hidden)
    return () => {
      window.removeEventListener('pointerup', lifted)
      window.removeEventListener('pointercancel', taken)
      window.removeEventListener('blur', away)
      document.removeEventListener('visibilitychange', hidden)
      if (timer.current !== null) clearTimeout(timer.current)
      timer.current = null
    }
  }, [releaseIn])

  const onPointerDownCapture = useCallback(
    (event: { pointerId?: number }) => {
      if (fingers.current.size === 0) landed.current.clear()
      finger.current = event.pointerId ?? 0
      fingers.current.add(finger.current)
      setDown(true)
      releaseIn(STUCK_MS)
    },
    [releaseIn]
  )

  const land = useCallback((button: string, value: unknown, event?: Touched) => {
    landed.current.set(button, {
      value,
      at: touchedAt(event),
      finger: finger.current,
      liftedAt: null,
    })
  }, [])

  const take = useCallback(<T>(button: string, now: T): Pressed<T> => {
    const held = landed.current.get(button)
    landed.current.delete(button)
    const late = held?.liftedAt != null && Date.now() - held.liftedAt > LATE_TAP_MS
    return held !== undefined && !late
      ? { value: held.value as T, at: held.at }
      : { value: now, at: Date.now() }
  }, [])

  return { down, onPointerDownCapture, land, take }
}

/**
 * When a finger last came down on something that is not the screen itself: a question or a sheet
 * over it, the app's menu, a message. Those close on the first tap, and a second one lands on what
 * lay beneath. 0 when none has.
 */
export function useTouchedElsewhere(screen: RefObject<HTMLElement | null>): () => number {
  const at = useRef(0)
  useEffect(() => {
    const down = (event: Event) => {
      if (!screen.current?.contains(event.target as Node | null)) at.current = Date.now()
    }
    window.addEventListener('pointerdown', down, true)
    return () => window.removeEventListener('pointerdown', down, true)
  }, [screen])
  return useCallback(() => at.current, [])
}

/**
 * `value` as it moves, or as it was last drawn while `frozen`. `own` names what the trader chose
 * himself: when that changes the new value is drawn at once, finger or not, because it is the
 * market that must not change a button, not the trader.
 */
export function useFrozen<T>(value: T, frozen: boolean, own = ''): T {
  const drawn = useRef({ value, own })
  const shown = frozen && drawn.current.own === own ? drawn.current.value : value
  useLayoutEffect(() => {
    drawn.current = { value: shown, own }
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
