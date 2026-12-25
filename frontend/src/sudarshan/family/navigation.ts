// SUDARSHAN P6 D2: the viewer's menu. Viewer pages have no entry in the owner's
// config/navigation.ts by design (cross-design Y35): a viewer never sees the owner's menu, and
// the owner's menu never lists a page a viewer owns. Its own bottom bar is this list.
import {
  Bookmark,
  Briefcase,
  ChartLine,
  ClipboardList,
  Layers,
  LayoutDashboard,
  ListFilter,
  type LucideIcon,
  NotebookPen,
  Receipt,
  Settings,
  Target,
  TrendingUp,
  Wallet,
} from 'lucide-react'
import { type WordKey, wording } from './lang'
import { showsOf } from './session'
import type { Category, Language, Me, Shows } from './types'

export interface FamilyNavItem {
  href: string
  /** In English; `familyMenu` puts it in the member's language (`word`). */
  label: string
  word: WordKey
  icon: LucideIcon
  /** The page is absent (not greyed) for a member whose mask hides this category. */
  needs?: Category
  /** v0.27.0: the page exists only while the owner has switched this part on for the member. */
  part?: keyof Shows
}

/**
 * The Dashboard's address, with its slash. Review M7 (v0.12.0): the installed app's scope and
 * start address are `/family/`, and Chrome treats `/family` as outside it: the app can show its
 * address bar there, and a reload there is not behind the service worker (no offline page). Every
 * link and redirect to the Dashboard uses this.
 */
export const FAMILY_HOME = '/family/'

/** A family address without its last slash, for comparing two of them. */
export const bare = (path: string) => path.replace(/\/+$/, '') || '/'

/** The four on the bar itself. */
export const familyBarItems: FamilyNavItem[] = [
  { href: FAMILY_HOME, label: 'Dashboard', word: 'menuDashboard', icon: LayoutDashboard },
  { href: '/family/positions', label: 'Positions', word: 'menuPositions', icon: TrendingUp },
  { href: '/family/holdings', label: 'Holdings', word: 'menuHoldings', icon: Wallet },
  { href: '/family/watchlist', label: 'Watchlist', word: 'menuWatchlist', icon: Bookmark },
]

/** The rest, in the sheet behind More. */
export const familyMoreItems: FamilyNavItem[] = [
  {
    href: '/family/orders',
    label: 'Orders',
    word: 'menuOrders',
    icon: ClipboardList,
    needs: 'orders',
  },
  { href: '/family/trades', label: 'Trades', word: 'menuTrades', icon: Receipt, needs: 'orders' },
  { href: '/family/portfolio', label: 'Portfolio', word: 'menuPortfolio', icon: Briefcase },
  { href: '/family/chart', label: 'Chart', word: 'menuChart', icon: ChartLine, part: 'chart' },
  { href: '/family/chain', label: 'Option chain', word: 'menuChain', icon: Layers, part: 'chain' },
  { href: '/family/scans', label: 'Scans', word: 'menuScans', icon: ListFilter, part: 'scans' },
  {
    href: '/family/journal',
    label: 'Journal',
    word: 'menuJournal',
    icon: NotebookPen,
    part: 'journal',
  },
  { href: '/family/goals', label: 'Goals', word: 'menuGoals', icon: Target, part: 'goals' },
  { href: '/family/settings', label: 'Settings', word: 'menuSettings', icon: Settings },
]

/** Whether a part is switched on for the member: a yes, a list with something on it, or a level. */
function given(me: Me | null, part: keyof Shows): boolean {
  const on = showsOf(me)[part]
  if (Array.isArray(on)) return on.length > 0
  return on === true || (typeof on === 'string' && on !== 'none')
}

/** Whether the member has the page: not one their mask hides, nor a part not switched on. */
function allowed(item: FamilyNavItem, me: Me | null): boolean {
  if (item.part && !given(me, item.part)) return false
  if (!item.needs) return true
  if (!me) return false
  return !me.hidden.includes(item.needs) && me.privacy[item.needs]
}

/** The bar and the More sheet for a member, in their language: pages the mask hides are left out. */
export function familyMenu(me: Me | null): { bar: FamilyNavItem[]; more: FamilyNavItem[] } {
  const say = wording(me?.member.language)
  const shown = (items: FamilyNavItem[]) =>
    items.filter((item) => allowed(item, me)).map((item) => ({ ...item, label: say(item.word) }))
  return { bar: shown(familyBarItems), more: shown(familyMoreItems) }
}

/** The view-only chart of a symbol (M4.17), for a member it is switched on for. */
export const chartPath = (row: { symbol: string; exchange: string }): string =>
  `/family/chart?${new URLSearchParams({ symbol: row.symbol, exchange: row.exchange })}`

/** The screen title for a path (the app bar carries it), in the member's language. */
export function familyTitle(pathname: string, language?: Language): string {
  const all = [...familyBarItems, ...familyMoreItems]
  const hit = all.find((item) => bare(item.href) === bare(pathname))
  return hit ? wording(language)(hit.word) : 'Family'
}
