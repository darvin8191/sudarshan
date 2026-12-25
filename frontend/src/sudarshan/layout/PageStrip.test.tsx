import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it } from 'vitest'
import { bottomNavItems, mobileSheetItems, navItems } from '@/config/navigation'
import { getPageTitle } from '@/hooks/usePageTitle'
import { hasOwnHeading, PageStrip } from './PageStrip'

function at(pathname: string) {
  return render(
    <MemoryRouter initialEntries={[pathname]}>
      <PageStrip />
    </MemoryRouter>
  )
}

describe('the title strip over an OpenAlgo page', () => {
  it('names the page, which keeps only a hidden heading of its own', () => {
    const { container } = at('/maxpain')
    expect(screen.getByText('Max Pain')).toBeInTheDocument()
    // The page's own heading is the one a screen reader reads.
    expect(container.querySelector('h1, h2, h3')).toBeNull()
  })

  it('says where a sub-page belongs', () => {
    at('/telegram/config')
    expect(screen.getByText('Bot Configuration')).toBeInTheDocument()
    expect(screen.getByText('Order alerts / Telegram Bot')).toBeInTheDocument()
  })

  it("draws nothing over SUDARSHAN's own pages, which write their title", () => {
    for (const path of ['/dashboard', '/watchlist', '/journal', '/options', '/options/NFO/NIFTY']) {
      const { container, unmount } = at(path)
      expect(container, path).toBeEmptyDOMElement()
      unmount()
    }
  })

  // The phone review of v0.26.0: "Tradebook" in the menu over a page headed "Trades", and "Order
  // Book" over a tab "Orders". Their messages say Orders and Trades, so that is the name.
  it.each([
    ['/orderbook', 'Orders'],
    ['/tradebook', 'Trades'],
  ])('%s is %s in every menu, on the browser tab and as its title', (path, name) => {
    const listed = [...navItems, ...bottomNavItems, ...mobileSheetItems]
      .filter((item) => item.href === path)
      .map((item) => item.label)
    expect(new Set(listed)).toEqual(new Set([name]))
    expect(getPageTitle(path)).toBe(name)
    at(path)
    expect(screen.getByText(name)).toBeInTheDocument()
  })

  it('leaves a strategy its name, and names the list and the wizard', () => {
    expect(hasOwnHeading('/strategy/12')).toBe(true)
    expect(hasOwnHeading('/strategy')).toBe(false)
    expect(hasOwnHeading('/strategy/new')).toBe(false)
    expect(hasOwnHeading('/strategy/12/edit')).toBe(false)
  })

  it('does not take a longer name for one of its own', () => {
    expect(hasOwnHeading('/optionchain')).toBe(false)
    expect(hasOwnHeading('/portfolio-backtester')).toBe(false)
  })
})
