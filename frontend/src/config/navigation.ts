import {
  Activity,
  ArrowUpDown,
  BarChart3,
  Bell,
  BellDot,
  BellRing,
  Bookmark,
  BookOpen,
  Bot,
  Boxes,
  Briefcase,
  CandlestickChart,
  ChartCandlestick,
  ClipboardList,
  Code2,
  Database,
  Eye,
  FileBarChart,
  FileBarChart2,
  FileStack,
  FileText,
  FlaskConical,
  Gauge,
  Info,
  Key,
  KeyRound,
  Layers,
  Layers3,
  LayoutDashboard,
  type LucideIcon,
  MessageCircle,
  MessageSquare,
  MonitorSmartphone,
  NotebookPen,
  Pointer,
  ScanSearch,
  Search,
  ServerCog,
  Settings,
  ShieldAlert,
  Smartphone,
  ToggleRight,
  TrendingUp,
  User,
  Users,
  Workflow,
  Wrench,
  Zap,
} from 'lucide-react'

/**
 * SUDARSHAN M1.11 (T1): the phone menu's sections, in this order. Every entry
 * names one; an entry without one is listed under System.
 */
export type MenuSection = 'Trade' | 'Analyse' | 'Automate' | 'System'
export const NAV_GROUPS: readonly MenuSection[] = ['Trade', 'Analyse', 'Automate', 'System']

export interface NavItem {
  href: string
  label: string
  icon: LucideIcon
  /** Served by Flask (not a React route): render as a full-page link. */
  external?: boolean
  /**
   * Desktop navbar only: below this Tailwind breakpoint the item leaves the
   * bar and is listed under More instead. Items without it always stay.
   */
  collapseBelow?: 'lg' | 'xl'
  /** The phone menu's section for it (SUDARSHAN T1). */
  group?: MenuSection
  /**
   * SUDARSHAN M5.22: the name while the feature is switched off on this phone, so the menu does
   * not promise what the page will not do yet (`hooks/useProfileMenuItems.ts` puts it in).
   */
  offLabel?: string
}

// Main navigation items shown in desktop navbar
export const navItems: NavItem[] = [
  { href: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, group: 'System' },
  // SUDARSHAN M1.11: Orders and Trades, the one name of each page in every menu, title and message.
  { href: '/orderbook', label: 'Orders', icon: ClipboardList, group: 'Trade' },
  { href: '/tradebook', label: 'Trades', icon: FileText, collapseBelow: 'lg', group: 'Trade' },
  { href: '/positions', label: 'Positions', icon: TrendingUp, group: 'Trade' },
  {
    href: '/trading',
    label: 'Trading',
    icon: CandlestickChart,
    collapseBelow: 'lg',
    group: 'Trade',
  },
  { href: '/platforms', label: 'Platforms', icon: Layers, collapseBelow: 'xl', group: 'Automate' },
  { href: '/strategy', label: 'Strategies', icon: Boxes, collapseBelow: 'xl', group: 'Trade' },
  { href: '/logs', label: 'Logs', icon: FileBarChart, collapseBelow: 'xl', group: 'System' },
  { href: '/tools', label: 'Tools', icon: Wrench, collapseBelow: 'xl', group: 'Analyse' },
]

// Items shown in mobile bottom navigation
// SUDARSHAN M8.2: led by the watchlist, as a broker's app is; Trades moves to the menu.
export const bottomNavItems: NavItem[] = [
  { href: '/watchlist', label: 'Watchlist', icon: Bookmark },
  { href: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { href: '/orderbook', label: 'Orders', icon: ClipboardList },
  { href: '/positions', label: 'Positions', icon: TrendingUp },
]

// Paths in bottom nav (for filtering mobile sheet items)
const bottomNavPaths = bottomNavItems.map((item) => item.href)

// Secondary items for mobile sheet (items not in bottom nav)
export const mobileSheetItems = navItems.filter((item) => !bottomNavPaths.includes(item.href))

// Profile dropdown menu items
export const profileMenuItems: NavItem[] = [
  { href: '/profile', label: 'Profile', icon: User, group: 'System' },
  { href: '/apikey', label: 'API Key', icon: Key, group: 'System' },
  // Action Center stays immediately after API Key. It was moved here out of the
  // main navbar on that understanding and a test pins the adjacency, so a new
  // entry goes after it rather than between the two.
  { href: '/action-center', label: 'Action Center', icon: Bell, group: 'System' },
  // SUDARSHAN M4.15: the phone chart, one instrument real-time; /chart opens the last one.
  { href: '/chart', label: 'Chart', icon: ChartCandlestick, group: 'Trade' },
  // SUDARSHAN M10.3: market alerts, at /market-alerts (upstream owns /alerts, "Order alerts"
  // below, and /trading has its own Alerts panel: this entry says which alerts it opens).
  { href: '/market-alerts', label: 'Market alerts', icon: BellRing, group: 'Analyse' },
  // SUDARSHAN M11.1: the option chain on the phone. Under Trade it follows Chart; it sits after
  // Market alerts here because Market alerts is pinned right after Chart.
  { href: '/options', label: 'Options', icon: Layers3, group: 'Trade' },
  // SUDARSHAN M5.22: buying index options with one hand. Shown whether it is on or not: off, the
  // page says what it is and how to turn it on, and every menu names it as off (`offLabel`).
  {
    href: '/quick-order',
    label: 'Quick order',
    offLabel: 'Quick order (off)',
    icon: Pointer,
    group: 'Trade',
  },
  // SUDARSHAN D24: FII and DII, what moves NIFTY, and how many of its shares are up.
  { href: '/market', label: 'Market today', icon: Activity, group: 'Analyse' },
  // SUDARSHAN M4.19: who bought at the ask and who sold at the bid, bar by bar. Shown whether it is
  // on or not: off, the page says so and where it is turned on.
  { href: '/order-flow', label: 'Order flow', icon: ArrowUpDown, group: 'Analyse' },
  // SUDARSHAN: upstream's bar has the Agent; here it stays in this menu, since it is left as it
  // ships, not set up. Its settings are reached from its own page.
  { href: '/agent', label: 'Agent', icon: Bot, group: 'System' },
  // Phones and TVs signed in with a code; opens before a broker login.
  { href: '/devices', label: 'Connected devices', icon: MonitorSmartphone, group: 'System' },
  { href: '/master-contract', label: 'Master Contract', icon: FileStack, group: 'System' },
  // SUDARSHAN M2.20: Upstox auto-login (TOTP + PIN), shown unfiltered like the bots below.
  { href: '/autologin', label: 'Auto login', icon: KeyRound, group: 'System' },
  // SUDARSHAN M20.7: the kill switch and the risk guard.
  { href: '/risk', label: 'Risk', icon: ShieldAlert, group: 'System' },
  // SUDARSHAN P6 D2 (M2.7): the owner's Family page, right after Risk. The viewer's own pages are
  // not listed here: their menu is sudarshan/family/navigation.ts (cross-design Y35, Y36).
  { href: '/family-members', label: 'Family', icon: Users, group: 'System' },
  // SUDARSHAN M12.1: the TradingView strategies whose alerts become orders.
  { href: '/automation', label: 'Automation', icon: Workflow, group: 'Automate' },
  { href: '/telegram', label: 'Telegram Bot', icon: MessageSquare, group: 'System' },
  { href: '/whatsapp', label: 'WhatsApp Bot', icon: MessageCircle, group: 'System' },
  // SUDARSHAN: upstream's one page for every order-alert channel (Telegram, WhatsApp, Slack,
  // Discord: which orders each hears). Named Order alerts, apart from Market alerts above.
  { href: '/alerts', label: 'Order alerts', icon: BellDot, group: 'System' },
  // SUDARSHAN M10.6 (D13): the same messages on the owner's own phone, beside Telegram.
  {
    href: '/phone-notifications',
    label: 'Phone notifications',
    icon: Smartphone,
    group: 'System',
  },
  // SUDARSHAN (cross-design Y36): Watchlist, Screener, Portfolio, Journal, Reports, then Holdings.
  // M8.2: the watchlist, for a wide screen where the bottom bar is hidden.
  { href: '/watchlist', label: 'Watchlist', icon: Bookmark, group: 'Trade' },
  // SUDARSHAN M9: the screener, right after the watchlist.
  { href: '/screener', label: 'Screener', icon: ScanSearch, group: 'Analyse' },
  // SUDARSHAN M7.18: the portfolio, right after the screener (never between API Key and Action Center).
  { href: '/portfolio', label: 'Portfolio', icon: Briefcase, group: 'Analyse' },
  // SUDARSHAN M14: the trade journal, right after the portfolio (before Reports and Holdings).
  { href: '/journal', label: 'Journal', icon: NotebookPen, group: 'Analyse' },
  // SUDARSHAN M15.10: the reports archive, right after the journal.
  { href: '/reports', label: 'Reports', icon: FileBarChart2, group: 'Analyse' },
  { href: '/holdings', label: 'Holdings', icon: ClipboardList, group: 'Trade' },
  // SUDARSHAN M13.7: the TRINETRA view, under Analyse after Reports (Holdings keeps its pin after
  // Reports in the profile list, so it goes here).
  { href: '/trinetra', label: 'TRINETRA', icon: Eye, group: 'Analyse' },
  { href: '/flow', label: 'Flow Editor', icon: Workflow, group: 'Automate' },
  { href: '/scalping', label: 'Scalping', icon: Zap, group: 'Trade' },
  { href: '/python', label: 'Python Strategies', icon: Code2, group: 'Automate' },
  { href: '/pnl-tracker', label: 'PnL Tracker', icon: BarChart3, group: 'System' },
  { href: '/historify', label: 'Historify', icon: Database, group: 'System' },
  { href: '/search/token', label: 'Search', icon: Search, group: 'System' },
  { href: '/sandbox', label: 'Sandbox', icon: FlaskConical, group: 'System' },
  { href: '/leverage', label: 'Leverage', icon: Gauge, group: 'System' },
  // SUDARSHAN M20.8 D25: features on and off from the phone (System stays right after Admin).
  { href: '/system/switches', label: 'Features', icon: ToggleRight, group: 'System' },
  { href: '/admin', label: 'Admin', icon: Settings, group: 'System' },
  // SUDARSHAN M20.8: what the server's watch last saw, and Disconnect the assistant.
  { href: '/system', label: 'System', icon: ServerCog, group: 'System' },
  // SUDARSHAN: version, build and licences (M1.16).
  { href: '/about', label: 'About', icon: Info, group: 'System' },
]

// External links
export const externalLinks = {
  docs: { href: 'https://docs.openalgo.in', label: 'Docs', icon: BookOpen },
}

/**
 * SUDARSHAN T1: where an entry goes on a phone, when not where it goes on a
 * wide screen. The charting terminal is laid out for a wide screen, so on a
 * phone the menu's Trading opens the phone chart; a phone on its side is wide
 * and reaches the terminal (as does the phone chart's "Open in full terminal").
 */
const PHONE_HREF: Readonly<Record<string, string>> = { '/trading': '/chart' }

export interface MenuGroup {
  group: MenuSection
  items: NavItem[]
}

/**
 * The phone menu's sections (SUDARSHAN M1.11, T1): every entry under its
 * group's heading, the groups in NAV_GROUPS' order and the entries in the
 * order given. Nothing is left out: an entry is dropped only when an earlier
 * one goes to the same page, which on a phone is the terminal folding into
 * the phone chart's own entry.
 */
export function menuGroups(items: NavItem[], { phone }: { phone: boolean }): MenuGroup[] {
  const seen = new Set<string>()
  const byGroup = new Map<MenuSection, NavItem[]>()
  for (const item of items) {
    const href = (phone && PHONE_HREF[item.href]) || item.href
    if (seen.has(href)) continue
    seen.add(href)
    const group = item.group ?? 'System'
    const held = byGroup.get(group) ?? []
    held.push(href === item.href ? item : { ...item, href })
    byGroup.set(group, held)
  }
  return NAV_GROUPS.flatMap((group) => {
    const held = byGroup.get(group)
    return held ? [{ group, items: held }] : []
  })
}

/**
 * SUDARSHAN: entries whose page owns addresses under its own (`/options/NFO/NIFTY`,
 * `/chart/NSE/INFY`). Only these match by prefix; every other entry is a leaf and matches exactly.
 */
export const NAV_WITH_CHILDREN: ReadonlySet<string> = new Set(['/options', '/chart'])

const owns = (pathname: string, href: string): boolean =>
  pathname === href || (NAV_WITH_CHILDREN.has(href) && pathname.startsWith(`${href}/`))

/**
 * Whether an entry is the one the address belongs to. An exact match, or for an entry that owns
 * child addresses a match on whole path segments (`/optionsx` is not `/options`). Where two
 * entries would both own an address, the longer one alone does, so one address never lights two
 * entries.
 */
export function isActiveRoute(
  pathname: string,
  href: string,
  /** Every entry's address; the app's own lists unless a test says. */
  known: readonly string[] = [...navItems, ...bottomNavItems, ...profileMenuItems].map(
    (item) => item.href
  )
): boolean {
  if (!owns(pathname, href)) return false
  return !known.some((other) => other.length > href.length && owns(pathname, other))
}

export interface NavGroup {
  label: string
  items: NavItem[]
}

/**
 * Every destination of the navbar and the profile menu, grouped, for what upstream draws or
 * works out from groups (`navSection`, the page headings). SUDARSHAN: the groups are the phone
 * menu's own sections (`menuGroups` above), so no second list can drift from it, and Docs is not
 * among them; upstream's side rail, which reads this too, is never drawn (AppChrome).
 */
export const navGroups: NavGroup[] = menuGroups([...profileMenuItems, ...navItems], {
  phone: false,
}).map(({ group, items }) => ({ label: group, items }))

/** A link that leaves OpenAlgo for another site, opened in a new tab. */
export function isOffsite(item: NavItem): boolean {
  return /^https?:\/\//.test(item.href)
}

/**
 * The entry a page belongs to, for drawing it as the current place: its own
 * entry, else the one whose path is the longest prefix of the page's (Live
 * Logs under Logs), else Tools for a page the Tools hub lists. Only an exact
 * match is the current page for assistive technology (`isActiveRoute`); this
 * is the look alone.
 */
export function navSection(
  pathname: string,
  items: NavItem[],
  toolHrefs: readonly string[] = []
): NavItem | undefined {
  let best: NavItem | undefined
  for (const item of items) {
    if (isOffsite(item)) continue
    const inside = pathname === item.href || pathname.startsWith(`${item.href}/`)
    if (inside && (!best || item.href.length > best.href.length)) best = item
  }
  if (best) return best
  const inTools = toolHrefs.some((href) => pathname === href || pathname.startsWith(`${href}/`))
  return inTools ? items.find((item) => item.href === '/tools') : undefined
}
