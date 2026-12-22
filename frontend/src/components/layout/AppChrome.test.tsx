/**
 * SUDARSHAN: the frame around a page that draws its own (the agent, Historify's charts) is the app
 * bar and the phone's bottom bar that every other page has, never upstream's side rail, top bar or
 * status strip (M0.2). The bar, the bottom bar and the menu sheet have their own tests.
 */
import { render, screen } from '@testing-library/react'
import type { ComponentProps } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { useThemeStore } from '@/stores/themeStore'
import { AppChrome } from './AppChrome'

vi.mock('./Navbar', () => ({
  Navbar: ({ fluid }: { fluid?: boolean }) => <header data-fluid={String(fluid)}>app bar</header>,
}))
vi.mock('./MobileBottomNav', () => ({
  MobileBottomNav: () => <nav aria-label="Bottom bar">tabs</nav>,
}))

function renderChrome(props: Partial<ComponentProps<typeof AppChrome>> = {}) {
  return render(
    <AppChrome {...props}>
      <p>page body</p>
    </AppChrome>
  )
}

afterEach(() => useThemeStore.setState({ nav: 'rail', railExpanded: null }))

describe('AppChrome', () => {
  it.each([
    'rail',
    'top',
  ] as const)("draws the app bar, the page and the bottom bar, whatever upstream's %s choice is", (nav) => {
    useThemeStore.setState({ nav })
    renderChrome({ railCollapsed: true })

    expect(screen.getByRole('banner')).toHaveAttribute('data-fluid', 'true')
    expect(screen.getByRole('main')).toHaveTextContent('page body')
    expect(screen.getAllByRole('navigation')).toEqual([
      screen.getByRole('navigation', { name: 'Bottom bar' }),
    ])
    expect(screen.queryByRole('contentinfo')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /navigation/ })).not.toBeInTheDocument()
  })

  it('leaves the bottom bar out for the chat, and the room kept for it', () => {
    renderChrome({ fill: true, bottomBar: false })

    expect(screen.queryByRole('navigation')).not.toBeInTheDocument()
    expect(screen.getByRole('main').className).not.toContain('4.75rem')
  })

  it('keeps the page clear of the bottom bar on a phone', () => {
    renderChrome({ fill: true })

    expect(screen.getByRole('main')).toHaveClass(
      'pb-[calc(4.75rem+env(safe-area-inset-bottom))]',
      'md:pb-0'
    )
  })

  it('gives a full-screen page the height between the bars, and any other its padding', () => {
    const { unmount } = renderChrome({ fill: true })
    expect(screen.getByRole('main')).toHaveClass('min-h-0', 'overflow-hidden')
    expect(screen.getByRole('main')).not.toHaveClass('p-3')
    unmount()

    renderChrome()
    expect(screen.getByRole('main')).toHaveClass('p-3')
    expect(screen.getByRole('main')).not.toHaveClass('overflow-hidden')
  })
})
