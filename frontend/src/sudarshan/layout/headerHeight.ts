/**
 * How tall the app's sticky header is now (v0.23.0 review H3): the app bar with whatever banners
 * stand over it (Analyze, the kill switch, order updates reconnecting). A bar that sticks inside
 * a page sticks below this, never at the very top, where the header would cover it.
 *
 * Measured, not assumed: the banners come and go, and Larger text keeps the app bar at its usual
 * size. Layout only; nothing is read from a server.
 */
import { useEffect, useState } from 'react'

/** The attribute `components/layout/Layout.tsx` puts on its one sticky header. */
export const HEADER_MARK = 'data-sd-header'

/** The app bar alone, for the first paint and wherever the header cannot be measured. */
export const APP_BAR_PX = 64

function measure(): number {
  const header = document.querySelector(`[${HEADER_MARK}]`)
  if (!header) return 0
  const height = header.getBoundingClientRect().height
  return height > 0 ? Math.round(height) : APP_BAR_PX
}

/** The sticky header's height in CSS pixels; 0 where the page has none (a page outside the app's layout). */
export function useHeaderHeight(): number {
  const [height, setHeight] = useState(() => (typeof document === 'undefined' ? 0 : measure()))
  useEffect(() => {
    const header = document.querySelector(`[${HEADER_MARK}]`)
    setHeight(measure())
    if (!header || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(() => setHeight(measure()))
    observer.observe(header)
    return () => observer.disconnect()
  }, [])
  return height
}
