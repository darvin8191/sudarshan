import { vi } from 'vitest'
import { NO_HOVER_QUERY, PHONE_QUERY, SIDEWAYS_QUERY } from '@/sudarshan/chart/usePhoneLayout'

/**
 * A phone upright, a phone on its side, a tablet (touch, no hover, wide), or a wide screen with a
 * mouse. Touch screens answer no to hover (`NO_HOVER_QUERY`).
 */
type Width = 'phone' | 'wide' | 'sideways' | 'tablet'

/**
 * Answer the app's phone-layout media query as a phone or a wide screen
 * would, and let a test turn the screen. The setup's own `matchMedia` answers
 * no to every query, which is the wide layout. Undo with `vi.restoreAllMocks()`.
 */
export function fakeScreen(initial: Width): { turn(next: Width): void } {
  let width = initial
  const listeners = new Set<() => void>()
  vi.spyOn(window, 'matchMedia').mockImplementation(
    (query: string) =>
      ({
        get matches() {
          if (query === PHONE_QUERY) return width === 'phone'
          if (query === SIDEWAYS_QUERY) return width === 'sideways'
          if (query === NO_HOVER_QUERY) return width !== 'wide'
          return false
        },
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: (_type: string, listener: () => void) => listeners.add(listener),
        removeEventListener: (_type: string, listener: () => void) => listeners.delete(listener),
        dispatchEvent: vi.fn(),
      }) as unknown as MediaQueryList
  )
  return {
    turn(next: Width) {
      width = next
      for (const listener of [...listeners]) listener()
    },
  }
}
