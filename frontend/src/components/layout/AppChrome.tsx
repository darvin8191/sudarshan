import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'
import { MobileBottomNav } from './MobileBottomNav'
import { Navbar } from './Navbar'

interface AppChromeProps {
  children: ReactNode
  /**
   * For a full-screen page under FullWidthLayout: the body fills the height
   * between the bars with no padding and the page scrolls inside itself.
   * Otherwise the document scrolls and the bars stay pinned.
   */
  fill?: boolean
  /** Upstream's side rail starts folded. SUDARSHAN draws no rail, so this says nothing here. */
  railCollapsed?: boolean
  /** The phone bottom bar; the chat goes without it to keep its height. */
  bottomBar?: boolean
}

/**
 * The frame around a page that draws its own (the agent, Historify's charts).
 *
 * SUDARSHAN: upstream's frame is a side rail or a top bar with a status strip. Here it is the
 * app's own app bar and the phone's bottom bar, the same two components `Layout` draws, so every
 * page has one navigation. The Analyze, kill switch and updates banners are FullWidthLayout's,
 * above this. Upstream's SideRail, TopBar, NavMenuSheet and StatusStrip are kept in the tree and
 * drawn nowhere.
 */
export function AppChrome({ children, fill = false, bottomBar = true }: AppChromeProps) {
  return (
    <div className={cn('flex flex-col bg-background', fill ? 'min-h-0 flex-1' : 'min-h-dvh')}>
      <Navbar fluid />
      <main
        className={cn(
          'flex-1 bg-surface',
          fill && 'flex min-h-0 flex-col overflow-hidden',
          !fill && 'p-3 xl:p-4',
          // Clear of the phone's 76px bottom bar and its gesture bar.
          bottomBar && 'pb-[calc(4.75rem+env(safe-area-inset-bottom))] md:pb-0'
        )}
      >
        {children}
      </main>
      {bottomBar && <MobileBottomNav />}
    </div>
  )
}
