import type { CSSProperties } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router'
import { AgentEvents } from '@/components/agent/AgentEvents'
import { SocketProvider } from '@/components/socket/SocketProvider'
import { isPreBrokerPath } from '@/lib/brokerProfiles'
import { cn } from '@/lib/utils'
import { useAuthStore } from '@/stores/authStore'
import { AnalyzeBanner } from '@/sudarshan/AnalyzeBanner'
import { UpdatesBanner } from '@/sudarshan/books/UpdatesBanner' // SUDARSHAN SIO1
import { useHeaderHeight } from '@/sudarshan/layout/headerHeight'
import { hasOwnHeading, PageStrip } from '@/sudarshan/layout/PageStrip' // SUDARSHAN: v3 pages
import { hasKeptPage, OpenKeptPage } from '@/sudarshan/openAfterLogin' // SUDARSHAN D25
import { RiskBanner } from '@/sudarshan/risk/RiskBanner' // SUDARSHAN M20.7
import { Footer } from './Footer'
import { MobileBottomNav } from './MobileBottomNav'
import { Navbar } from './Navbar'

/**
 * SUDARSHAN: the frame is the app's own (the sticky header with its banners, the container, the
 * footer or the phone's bottom bar), never upstream's side rail (AppChrome). An OpenAlgo page
 * (`data-page-flush` on its root) is drawn as one white card in it, edge to edge on a phone
 * (theme.css, "OpenAlgo's pages"), under a title the frame writes (PageStrip), since those pages
 * keep only a hidden one. The variables tell such a page how much of the screen the frame takes:
 * `--frame-h` for one that fills what is left, `--tape-h` for one that sticks a bar under the
 * header (upstream's own bar is 3rem; the rest of this header is the tape's).
 */
export function Layout() {
  const { isAuthenticated, user } = useAuthStore()
  const { pathname } = useLocation()
  const headerPx = useHeaderHeight()

  // AuthSync has already synced Flask session with Zustand store
  // So we just need to check the Zustand store state
  // A trader signed in with their password but not yet connected to a broker
  // (isAuthenticated is only true once a broker is connected) can open
  // Profile, to add the broker keys.
  const preBroker = Boolean(user?.username) && isPreBrokerPath(pathname)

  if (!isAuthenticated && !preBroker) {
    return <Navigate to="/login" replace />
  }

  // If logged in but no broker selected, redirect to broker selection.
  if (!user?.broker && !preBroker) {
    return <Navigate to="/broker" replace />
  }

  // SUDARSHAN D25: every login ends on the dashboard; a page opened signed out opens now.
  if (pathname === '/dashboard' && hasKeptPage()) return <OpenKeptPage />

  return (
    <SocketProvider>
      <AgentEvents />
      <div
        className="sd-frame min-h-screen bg-background flex flex-col"
        style={{ '--sd-header-h': `${headerPx || 64}px` } as CSSProperties}
      >
        {/* One sticky header, so the Analyze banner stays in view with the navbar. */}
        {/* SUDARSHAN (v0.23.0 review H3): marked, so a bar that sticks inside a page can stick below it. */}
        <div data-sd-header="true" className="sticky top-0 z-50">
          <AnalyzeBanner />
          {/* SUDARSHAN M20.7: the kill switch, when it is on */}
          <RiskBanner />
          {/* SUDARSHAN SIO1: order updates reconnecting, while the connection is down */}
          <UpdatesBanner />
          <Navbar />
        </div>
        {/* SUDARSHAN: on a phone the page starts closer to the bar (D), and
            ends clear of the 76px bottom bar and any gesture-bar inset. */}
        <PageStrip />
        <main
          className={cn(
            'sd-page container mx-auto flex-1 px-4 pt-4 pb-[calc(6rem+env(safe-area-inset-bottom))] md:py-6',
            // The title above has the top padding already.
            !hasOwnHeading(pathname) && 'pt-3 md:pt-3',
            // SUDARSHAN: an OpenAlgo page keeps its own insets, so a phone gives it the whole width.
            'max-md:has-[>[data-page-flush]]:px-0'
          )}
        >
          <Outlet />
        </main>
        <Footer className="hidden md:block" />
        <MobileBottomNav />
      </div>
    </SocketProvider>
  )
}

export function PublicLayout() {
  return (
    <div className="min-h-screen bg-background">
      <Outlet />
    </div>
  )
}
