import { CandlestickChart } from 'lucide-react'
import { describe, expect, it } from 'vitest'
import {
  bottomNavItems,
  isActiveRoute,
  menuGroups,
  mobileSheetItems,
  NAV_GROUPS,
  NAV_WITH_CHILDREN,
  navGroups,
  navItems,
  navSection,
  profileMenuItems,
} from './navigation'

// SUDARSHAN M1.11 (T1): the phone menu under four headings.
describe('menu groups', () => {
  const every = [...navItems, ...profileMenuItems]
  const groupOf = (href: string) => every.find((item) => item.href === href)?.group
  const sheet = (phone: boolean) =>
    menuGroups([...profileMenuItems, ...mobileSheetItems], { phone })

  it('names a group for every navbar and profile entry', () => {
    for (const item of every) expect(NAV_GROUPS).toContain(item.group)
  })

  it('puts the trading, analysis and automation pages under their headings, the rest under System', () => {
    const trade = ['/watchlist', '/chart', '/positions', '/orderbook', '/holdings', '/scalping']
    expect([...trade, '/strategy', '/trading', '/tradebook'].map(groupOf)).toEqual(
      Array(9).fill('Trade')
    )
    const analyse = ['/screener', '/market-alerts', '/tools', '/portfolio', '/journal', '/reports']
    expect(analyse.map(groupOf)).toEqual(Array(6).fill('Analyse'))
    expect(['/flow', '/python', '/platforms'].map(groupOf)).toEqual(Array(3).fill('Automate'))
    const system = ['/profile', '/apikey', '/action-center', '/master-contract', '/logs', '/about']
    expect(system.map(groupOf)).toEqual(Array(6).fill('System'))
  })

  it('lists the groups in order and every entry once, in the order given', () => {
    const groups = sheet(false)
    expect(groups.map(({ group }) => group)).toEqual(['Trade', 'Analyse', 'Automate', 'System'])
    const listed = groups.flatMap(({ items }) => items.map((item) => item.href))
    const given = [...new Set([...profileMenuItems, ...mobileSheetItems].map((item) => item.href))]
    expect([...listed].sort()).toEqual([...given].sort()) // nothing hidden, nothing twice
    expect(groups[1].items.map((item) => item.label)).toEqual([
      'Market alerts',
      'Market today', // SUDARSHAN D24
      'Order flow', // SUDARSHAN M4.19
      'Screener',
      'Portfolio',
      'Journal',
      'Reports',
      'TRINETRA',
      'Tools',
    ])
    // API Key and Action Center stay side by side, as the profile menu pins them.
    const system = groups[3].items.map((item) => item.href)
    expect(system.indexOf('/action-center')).toBe(system.indexOf('/apikey') + 1)
  })

  it('opens the phone chart for Trading on a phone, folded into the Chart entry', () => {
    const phone = sheet(true).find(({ group }) => group === 'Trade')?.items ?? []
    expect(phone.map((item) => item.href)).not.toContain('/trading')
    expect(phone.filter((item) => item.href === '/chart').map((item) => item.label)).toEqual([
      'Chart',
    ])
    const wide = sheet(false).find(({ group }) => group === 'Trade')?.items ?? []
    expect(wide.find((item) => item.label === 'Trading')?.href).toBe('/trading')
  })

  it('sends Trading itself to the phone chart when the menu has no Chart, and an entry with no group to System', () => {
    const trading = {
      href: '/trading',
      label: 'Trading',
      icon: CandlestickChart,
      group: 'Trade' as const,
    }
    const loose = { href: '/somewhere', label: 'Somewhere', icon: CandlestickChart }
    const groups = menuGroups([trading, loose], { phone: true })
    expect(groups).toEqual([
      { group: 'Trade', items: [{ ...trading, href: '/chart' }] },
      { group: 'System', items: [loose] },
    ])
    expect(trading.href).toBe('/trading') // the list itself is left as it was
  })
})

describe('Navigation Config', () => {
  describe('navItems', () => {
    it('contains the expected main navigation items', () => {
      expect(navItems).toHaveLength(9) // SUDARSHAN: the Agent is in the profile menu

      const labels = navItems.map((item) => item.label)
      expect(labels).toContain('Dashboard')
      expect(labels).toContain('Tools')
      expect(labels).toContain('Orders')
      expect(labels).toContain('Positions')
      expect(labels).toContain('Platforms')
      expect(labels).toContain('Trading')
      expect(labels).toContain('Strategies')

      // Strategies sits directly after Platforms. Asserting the position, not
      // just its presence, is the point: it is where the user expects to find
      // it, and a later insertion that pushed it elsewhere should fail here.
      expect(labels.indexOf('Strategies')).toBe(labels.indexOf('Platforms') + 1)
    })

    it('all items have required properties', () => {
      navItems.forEach((item) => {
        expect(item).toHaveProperty('href')
        expect(item).toHaveProperty('label')
        expect(item).toHaveProperty('icon')
        expect(item.href).toMatch(/^\//)
        expect(item.label.length).toBeGreaterThan(0)
      })
    })
  })

  describe('bottomNavItems', () => {
    it('contains exactly 4 items for mobile bottom nav', () => {
      expect(bottomNavItems).toHaveLength(4)
    })

    // SUDARSHAN M8.2: led by the watchlist, as the owner's broker apps are.
    it('has the correct order: Watchlist, Dashboard, Orders, Positions', () => {
      const items = bottomNavItems.map((item) => [item.label, item.href])
      expect(items).toEqual([
        ['Watchlist', '/watchlist'],
        ['Dashboard', '/dashboard'],
        ['Orders', '/orderbook'],
        ['Positions', '/positions'],
      ])
    })

    it('leaves Trades to the menu, which lists every page the bar does not', () => {
      expect(bottomNavItems.map((item) => item.href)).not.toContain('/tradebook')
      expect(mobileSheetItems.map((item) => item.href)).toContain('/tradebook')
    })
  })

  describe('mobileSheetItems', () => {
    it('excludes items already in bottomNavItems', () => {
      const bottomPaths = bottomNavItems.map((item) => item.href)
      const sheetPaths = mobileSheetItems.map((item) => item.href)

      sheetPaths.forEach((path) => {
        expect(bottomPaths).not.toContain(path)
      })
    })

    it('contains remaining nav items', () => {
      const sheetLabels = mobileSheetItems.map((item) => item.label)
      expect(sheetLabels).toContain('Trading')
      expect(sheetLabels).toContain('Platforms')
      expect(sheetLabels).toContain('Logs')
    })
  })

  describe('profileMenuItems', () => {
    it('contains profile-related menu items', () => {
      const labels = profileMenuItems.map((item) => item.label)
      expect(labels).toContain('Profile')
      expect(labels).toContain('API Key')
      expect(labels).toContain('Holdings')
      // Action Center moved from the main navbar into the profile dropdown,
      // positioned right after API Key.
      expect(labels).toContain('Action Center')
      expect(labels.indexOf('Action Center')).toBe(labels.indexOf('API Key') + 1)
    })

    it('lists the SUDARSHAN Auto login page (M2.20)', () => {
      const entry = profileMenuItems.find((item) => item.href === '/autologin')
      expect(entry?.label).toBe('Auto login')
    })

    it('lists the SUDARSHAN phone chart (M4.15)', () => {
      const entry = profileMenuItems.find((item) => item.href === '/chart')
      expect(entry?.label).toBe('Chart')
    })

    it('lists the watchlist for a wide screen, where the bottom bar is hidden (M8.2)', () => {
      const entry = profileMenuItems.find((item) => item.href === '/watchlist')
      expect(entry?.label).toBe('Watchlist')
    })
  })

  describe('isActiveRoute', () => {
    it('returns true for exact matches', () => {
      expect(isActiveRoute('/dashboard', '/dashboard')).toBe(true)
      expect(isActiveRoute('/orderbook', '/orderbook')).toBe(true)
      expect(isActiveRoute('/positions', '/positions')).toBe(true)
    })

    it('returns false for non-matching routes', () => {
      expect(isActiveRoute('/dashboard', '/orderbook')).toBe(false)
      expect(isActiveRoute('/positions', '/holdings')).toBe(false)
    })

    it('does not prefix match for a leaf entry', () => {
      // Only the entries named in NAV_WITH_CHILDREN own nested pages: for every other, neither a
      // child path nor a longer name that merely starts with the href may light the tab up.
      expect(isActiveRoute('/dashboard/sub', '/dashboard')).toBe(false)
      expect(isActiveRoute('/orderbookextra', '/orderbook')).toBe(false)
      expect(isActiveRoute('/trading/NSE/INFY', '/trading')).toBe(false)
    })

    it('lights Chart on an instrument’s own address (SUDARSHAN M4.15)', () => {
      expect(isActiveRoute('/chart', '/chart')).toBe(true)
      expect(isActiveRoute('/chart/NSE/INFY', '/chart')).toBe(true)
      expect(isActiveRoute('/chart/NFO/NIFTY17NOV2625900CE', '/chart')).toBe(true)
      // Whole segments only: a longer name is another page.
      expect(isActiveRoute('/chartink', '/chart')).toBe(false)
      expect(isActiveRoute('/charts/NSE/INFY', '/chart')).toBe(false)
      expect(NAV_WITH_CHILDREN.has('/chart')).toBe(true)
    })

    it('lights Options on a chain’s own address (SUDARSHAN M11.1)', () => {
      expect(isActiveRoute('/options', '/options')).toBe(true)
      expect(isActiveRoute('/options/NFO/NIFTY', '/options')).toBe(true)
      expect(isActiveRoute('/options/BFO/SENSEX', '/options')).toBe(true)
      // Whole segments only: a longer name is another page.
      expect(isActiveRoute('/optionsx', '/options')).toBe(false)
      expect(isActiveRoute('/optionchain', '/options')).toBe(false)
      expect(isActiveRoute('/options-old/NFO/NIFTY', '/options')).toBe(false)
    })

    it('never lights two entries for one address', () => {
      const hrefs = [
        ...new Set([...navItems, ...bottomNavItems, ...profileMenuItems].map((item) => item.href)),
      ]
      const addresses = [
        ...hrefs,
        ...hrefs.map((href) => `${href}/NFO/NIFTY`),
        ...hrefs.map((href) => `${href}x`),
        '/options/NFO/NIFTY',
        '/chart/NSE/INFY',
        '/chartink',
        '/search/token',
        '/search',
      ]
      for (const address of addresses) {
        const lit = hrefs.filter((href) => isActiveRoute(address, href))
        expect(lit.length, `${address} lights ${lit.join(', ')}`).toBeLessThanOrEqual(1)
      }
      expect(hrefs.filter((href) => isActiveRoute('/options/NFO/NIFTY', href))).toEqual([
        '/options',
      ])
      expect(hrefs.filter((href) => isActiveRoute('/chart/NSE/INFY', href))).toEqual(['/chart'])
    })

    it('gives an address to the longer entry when two would own it', () => {
      // No two entries nest today. Were a page under /options listed on its own, it alone is lit.
      const known = ['/options', '/options/saved', '/dashboard']
      expect(isActiveRoute('/options/saved', '/options/saved', known)).toBe(true)
      expect(isActiveRoute('/options/saved', '/options', known)).toBe(false)
      expect(isActiveRoute('/options/NFO/NIFTY', '/options', known)).toBe(true)
    })
  })

  // SUDARSHAN: upstream groups its side rail by hand; here the groups are the phone menu's own
  // sections, so one list serves both and nothing can be left out of one of them.
  describe('navGroups', () => {
    const grouped = navGroups.flatMap((group) => group.items)

    it("holds the phone menu's four sections, in its order", () => {
      expect(navGroups.map((group) => group.label)).toEqual([
        'Trade',
        'Analyse',
        'Automate',
        'System',
      ])
    })

    it('lists every navbar and profile menu entry exactly once, and no Docs', () => {
      const expected = [...navItems, ...profileMenuItems].map((item) => item.href)
      const hrefs = grouped.map((item) => item.href)

      expect(new Set(hrefs).size).toBe(hrefs.length)
      expect([...hrefs].sort()).toEqual([...new Set(expected)].sort())
    })

    it("keeps each entry's label and icon from the menu it came from", () => {
      for (const item of [...navItems, ...profileMenuItems]) {
        const regrouped = grouped.find((candidate) => candidate.href === item.href)
        expect(regrouped?.label).toBe(item.label)
        expect(regrouped?.icon).toBe(item.icon)
      }
    })
  })

  describe('navSection', () => {
    const entries = navGroups.flatMap((group) => group.items)

    it('is the page itself when it has an entry', () => {
      expect(navSection('/logs', entries)?.href).toBe('/logs')
    })

    it('is the entry whose path is the longest prefix of a sub-page', () => {
      expect(navSection('/logs/live', entries)?.href).toBe('/logs')
      expect(navSection('/python/42/edit', entries)?.href).toBe('/python')
    })

    it('does not match a longer name that merely starts with an entry', () => {
      expect(navSection('/orderbookextra', entries)).toBeUndefined()
    })

    it('puts a page the Tools hub lists under Tools', () => {
      expect(navSection('/optionchain', entries, ['/optionchain'])?.href).toBe('/tools')
      expect(navSection('/optionchain', entries)).toBeUndefined()
    })
  })
})
