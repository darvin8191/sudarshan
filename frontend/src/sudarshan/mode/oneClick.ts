/**
 * E55: One-Click, on the charting terminal and on the scalping page, is on in Live only when it was
 * turned on in Live. Both pages keep the switch in the browser: left on from practice, the first
 * press after the app had gone Live was a real order, days later too. So it goes off as the app
 * goes Live, and one last on in Analyze mode is off on a page opened in Live. Quick order's "Ask
 * before each order" has kept to its own mode from the start (scalp/setting.ts).
 */
import { useEffect, useState } from 'react'
import { useThemeStore } from '@/stores/themeStore'

/** Beside the page's own key: `live` when its switch was last on in Live, and not there otherwise. */
const inKey = (key: string) => `${key}.in`

/** Whether a switch that the page finds kept as on may be on in the mode the app is in. */
export function oneClickHolds(key: string): boolean {
  if (useThemeStore.getState().appMode !== 'live') return true
  try {
    return localStorage.getItem(inKey(key)) === 'live'
  } catch {
    return false
  }
}

/** `turnOff` is the page's own setter: it is called as the page renders in Live for the first time. */
export function useOneClickInMode(key: string, on: boolean, turnOff: () => void): void {
  const appMode = useThemeStore((state) => state.appMode)
  const [drawn, setDrawn] = useState(appMode)
  if (drawn !== appMode) {
    setDrawn(appMode)
    if (appMode === 'live') turnOff()
  }
  useEffect(() => {
    if (!on) return
    try {
      // Taking a key away is never refused, however full the browser's storage is.
      if (appMode === 'live') localStorage.setItem(inKey(key), 'live')
      else localStorage.removeItem(inKey(key))
    } catch {
      // Storage refused: it is then off on the next page opened in Live.
    }
  }, [key, on, appMode])
}
