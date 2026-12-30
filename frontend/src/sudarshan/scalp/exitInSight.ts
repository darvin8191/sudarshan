/**
 * E51: what is held, and its Exit, stand clear of the buy bar as the screen opens and as a buy
 * fills. On a phone with the browser's own bars in sight (384 x 636) a position's buttons were
 * under the buy bar until the page was scrolled.
 *
 * The page is moved by what the row lacks and no more, in the same moment as the row opens, so an
 * exit pressed right after that asks first (`moved`, QuickOrderPage.tsx, for JUST_MOVED_MS). Buy
 * stands on the bar, which does not move. Once the trader has scrolled the page himself, only a
 * position that is new moves it.
 */
import { useLayoutEffect, useRef } from 'react'

/** Room left between the row and the bar. */
const CLEAR_PX = 8

/**
 * @param held the open positions' places in the book (`positionId`), as they are listed
 * @param above what stands over the list and comes later than it: the strikes' rows
 */
export function useExitInSight(held: readonly string[], above: number): void {
  const known = useRef<readonly string[]>([])
  const left = useRef(0)
  const now = held.join(' ')
  // biome-ignore lint/correctness/useExhaustiveDependencies: `above` is why it looks again
  useLayoutEffect(() => {
    const rows = now === '' ? [] : now.split(' ')
    const fresh = rows.find((id) => !known.current.includes(id))
    known.current = rows
    const untouched = Math.abs(window.scrollY - left.current) < 2
    const id = fresh ?? (untouched ? rows[0] : undefined)
    const row = [...document.querySelectorAll('[data-held]')].find(
      (each) => each.getAttribute('data-held') === id
    )
    const bar = document.querySelector('[data-testid="quick-buy-bar"]')?.getBoundingClientRect()
    if (row && bar && bar.height > 0) {
      const under = row.getBoundingClientRect().bottom + CLEAR_PX - bar.top
      if (under > 0) window.scrollBy(0, Math.ceil(under))
    }
    if (untouched || fresh) left.current = window.scrollY
  }, [now, above])
}
