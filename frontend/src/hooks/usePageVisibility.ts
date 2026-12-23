import { useCallback, useEffect, useRef, useState } from 'react'

/**
 * Hook to detect page visibility state using the Page Visibility API.
 *
 * This hook helps optimize resource usage by detecting when the browser tab
 * is hidden (user switched tabs, minimized window, etc.) so that WebSocket
 * connections and polling can be paused.
 *
 * @example
 * ```tsx
 * const { isVisible, wasHidden, timeSinceVisible } = usePageVisibility()
 *
 * // Pause WebSocket when hidden
 * const { data } = useLivePrice(items, {
 *   enabled: items.length > 0 && isVisible,
 * })
 *
 * // Refresh data when tab becomes visible after being hidden
 * useEffect(() => {
 *   if (isVisible && wasHidden && timeSinceVisible > 30000) {
 *     refreshData()
 *   }
 * }, [isVisible, wasHidden, timeSinceVisible])
 * ```
 */
export interface UsePageVisibilityReturn {
  /** Whether the page is currently visible */
  isVisible: boolean
  /** Whether the page was previously hidden (useful for detecting tab return) */
  wasHidden: boolean
  /** Time in ms since the page became visible (0 if currently hidden) */
  timeSinceVisible: number
  /** Time in ms since the page became hidden (0 if currently visible) */
  timeSinceHidden: number
  /** Timestamp when visibility last changed */
  lastVisibilityChange: number
}

/**
 * SUDARSHAN (SCR-F): `clock: false` leaves out the once-a-second count of
 * `timeSinceVisible` and `timeSinceHidden`, so a reader of `isVisible` alone
 * renders again only when the page is hidden or shown. The two counts are then
 * as of the last change.
 */
export interface UsePageVisibilityOptions {
  clock?: boolean
}

export function usePageVisibility(options: UsePageVisibilityOptions = {}): UsePageVisibilityReturn {
  const clock = options.clock ?? true // SUDARSHAN (SCR-F)
  // Initialize based on current document state (SSR-safe)
  const [isVisible, setIsVisible] = useState<boolean>(() =>
    typeof document !== 'undefined' ? document.visibilityState === 'visible' : true
  )

  const [wasHidden, setWasHidden] = useState<boolean>(false)
  const [lastVisibilityChange, setLastVisibilityChange] = useState<number>(Date.now())
  const [timeSinceVisible, setTimeSinceVisible] = useState<number>(0)
  const [timeSinceHidden, setTimeSinceHidden] = useState<number>(0)

  // Track previous visibility state
  const previousVisibleRef = useRef<boolean>(isVisible)
  const hiddenTimestampRef = useRef<number | null>(null)
  const visibleTimestampRef = useRef<number>(Date.now())
  // Use ref to track visibility for timer updates (avoids callback recreation)
  const isVisibleRef = useRef<boolean>(isVisible)

  // Keep ref in sync with state
  useEffect(() => {
    isVisibleRef.current = isVisible
  }, [isVisible])

  // Update time counters - uses ref to avoid effect re-runs on visibility change
  const updateTimers = useCallback(() => {
    const now = Date.now()
    if (isVisibleRef.current) {
      setTimeSinceVisible(now - visibleTimestampRef.current)
      setTimeSinceHidden(0)
    } else {
      setTimeSinceHidden(hiddenTimestampRef.current ? now - hiddenTimestampRef.current : 0)
      setTimeSinceVisible(0)
    }
  }, []) // No dependencies - uses refs instead

  // react-doctor-disable-next-line react-doctor/effect-needs-cleanup -- the returned cleanup clears the pending timers and the interval and removes every listener
  useEffect(() => {
    // SSR guard
    if (typeof document === 'undefined') return

    let active = true
    const pending = new Set<ReturnType<typeof setTimeout>>()
    const applyVisibilityChange = (nowVisible: boolean, now: number) => {
      if (!active) return

      // Detect if returning from hidden state
      const returning = nowVisible && !previousVisibleRef.current
      if (returning) {
        setWasHidden(true)
        visibleTimestampRef.current = now
      } else if (!nowVisible) {
        hiddenTimestampRef.current = now
        setWasHidden(false)
      }

      previousVisibleRef.current = nowVisible
      isVisibleRef.current = nowVisible
      setIsVisible(nowVisible)
      setLastVisibilityChange(now)
      updateTimers()

      // Calculate how long the tab was hidden
      // SUDARSHAN: after updateTimers, which zeroes it for a visible page and so
      // left every return reading 0; it now holds the time away on that render.
      if (returning && hiddenTimestampRef.current) {
        setTimeSinceHidden(now - hiddenTimestampRef.current)
      }
    }

    const handleVisibilityChange = () => {
      const visible = document.visibilityState === 'visible'
      const time = Date.now()
      // A browser navigation can deliver this while React is rendering the
      // outgoing page. A microtask can still run at a nested browser checkpoint;
      // use the next task and retain the event's time and visibility snapshot.
      const task = setTimeout(() => {
        pending.delete(task)
        applyVisibilityChange(visible, time)
      }, 0)
      pending.add(task)
    }

    // Listen for visibility changes
    document.addEventListener('visibilitychange', handleVisibilityChange)

    // Also listen for focus/blur as backup (some browsers)
    const handleFocus = () => {
      if (!previousVisibleRef.current) {
        handleVisibilityChange()
      }
    }

    const handleBlur = () => {
      // Only update if we haven't already detected hidden via visibilitychange
      if (previousVisibleRef.current && document.visibilityState === 'hidden') {
        handleVisibilityChange()
      }
    }

    window.addEventListener('focus', handleFocus)
    window.addEventListener('blur', handleBlur)

    // Update timers periodically when visible (for timeSinceVisible accuracy)
    // SUDARSHAN (SCR-F): only for a reader that asked for the counts.
    const timerInterval = clock ? setInterval(updateTimers, 1000) : null

    return () => {
      active = false
      for (const task of pending) clearTimeout(task)
      pending.clear()
      document.removeEventListener('visibilitychange', handleVisibilityChange)
      window.removeEventListener('focus', handleFocus)
      window.removeEventListener('blur', handleBlur)
      if (timerInterval !== null) clearInterval(timerInterval)
    }
  }, [updateTimers, clock])

  // Reset wasHidden after a short delay (so consumers can react to it)
  useEffect(() => {
    if (wasHidden) {
      const timeout = setTimeout(() => setWasHidden(false), 100)
      return () => clearTimeout(timeout)
    }
  }, [wasHidden])

  return {
    isVisible,
    wasHidden,
    timeSinceVisible,
    timeSinceHidden,
    lastVisibilityChange,
  }
}

/**
 * Simplified hook that just returns visibility boolean.
 * Use this when you don't need the additional metadata.
 *
 * @example
 * ```tsx
 * const isVisible = useIsPageVisible()
 *
 * useEffect(() => {
 *   if (!isVisible) return // Skip when hidden
 *   // ... your effect
 * }, [isVisible])
 * ```
 */
export function useIsPageVisible(): boolean {
  // SUDARSHAN (SCR-F): no clock, so this changes only when the page is hidden or shown.
  const { isVisible } = usePageVisibility({ clock: false })
  return isVisible
}
