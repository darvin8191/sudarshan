import { useEffect } from 'react'
import { profileMenuItems } from '@/config/navigation'
import { useBrokerStore } from '@/stores/brokerStore'
import { namedAsOff } from '@/sudarshan/scalp/menu' // SUDARSHAN M5.22
import { useQuickSettings } from '@/sudarshan/scalp/setting' // SUDARSHAN M5.22

/**
 * Profile dropdown items filtered by broker capabilities.
 *
 * Single source of truth for menu gating, used by the shared Navbar AND the
 * standalone full-screen layouts (Playground, Historify, Historify Charts,
 * Flow Editor) so crypto-only items (Leverage) and equity-only items
 * (Holdings) never leak into the wrong broker's menus (GitHub issue #1480).
 */
export function useProfileMenuItems() {
  const { capabilities, isLoaded, fetchCapabilities } = useBrokerStore()

  // Standalone layouts can mount without the main app shell having fetched
  // capabilities yet — fetch on demand so gating never runs on stale null.
  useEffect(() => {
    if (!isLoaded) {
      fetchCapabilities()
    }
  }, [isLoaded, fetchCapabilities])

  const quickOff = useQuickSettings().reach === 'off' // SUDARSHAN M5.22
  return profileMenuItems
    .filter((item) => {
      if (item.href === '/leverage') return capabilities?.leverage_config === true
      if (item.href === '/holdings') return capabilities?.broker_type !== 'crypto'
      return true
    })
    .map((item) => namedAsOff(item, quickOff)) // SUDARSHAN M5.22: "Quick order (off)" while it is off
}
