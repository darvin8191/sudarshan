/**
 * Whether the phone chart's screen is too short to keep its settings rows under the chart
 * (v0.23.0 phone review M1). At 320 x 640 with Larger text the index's options strip and the
 * rows under the chart left the chart itself 82 px tall.
 *
 * The rows above and below the chart are sized in rem (48 dp targets, which Larger text grows),
 * so the screen is measured in rem too: under `SHORT_REM` of them the chart would fall under
 * about 160 px, and the settings rows move into the "Chart style" sheet instead. Decided from
 * the screen and the text size alone, never from the chart's own height, so it cannot flip back
 * and forth. Layout only.
 */
import { useEffect, useState } from 'react'

/** A screen shorter than this many root font sizes is short: 640 px always, 800 px with Larger text. */
export const SHORT_REM = 46

function measure(): boolean {
  if (typeof window === 'undefined') return false
  const root = Number.parseFloat(getComputedStyle(document.documentElement).fontSize)
  return root > 0 && window.innerHeight > 0 && window.innerHeight < SHORT_REM * root
}

export function useShortScreen(): boolean {
  const [short, setShort] = useState(measure)
  useEffect(() => {
    const update = () => setShort(measure())
    update()
    window.addEventListener('resize', update)
    // The text size is an attribute on <html> (displaySize.ts): Larger text can make a screen short.
    const seen = typeof MutationObserver === 'undefined' ? null : new MutationObserver(update)
    seen?.observe(document.documentElement, { attributes: true })
    return () => {
      window.removeEventListener('resize', update)
      seen?.disconnect()
    }
  }, [])
  return short
}
