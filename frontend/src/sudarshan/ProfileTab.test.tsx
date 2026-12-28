/**
 * SUDARSHAN M10.14: the alert settings lead to /profile?tab=theme, so Profile opens on Display,
 * where this device's alert sounds are; /profile on its own still opens on Account.
 */
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/client')>()),
  webClient: { get: vi.fn(async () => ({ data: { status: 'error' } })), post: vi.fn() },
}))

import ProfilePage from '@/pages/Profile'

function renderAt(path: string) {
  // Upstream's initialProfileTab (2.0.3.3) reads the browser's address, which BrowserRouter
  // keeps in step with the route; a MemoryRouter does not, so the address is set here.
  window.history.pushState({}, '', path)
  render(
    <MemoryRouter initialEntries={[path]}>
      <ProfilePage />
    </MemoryRouter>
  )
}

afterEach(() => window.history.pushState({}, '', '/'))

describe('Profile, opened from the alert settings', () => {
  it('opens on Display, with the market alert sound switch', async () => {
    renderAt('/profile?tab=theme')

    expect(await screen.findByRole('switch', { name: 'Market alert sound' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Display' })).toHaveAttribute('aria-selected', 'true')
  })

  it('has the key of the login codes on TOTP, asked for and not shown (M2.1)', async () => {
    renderAt('/profile?tab=totp')

    expect(await screen.findByText('Key of your login codes')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Make a new key' })).toBeInTheDocument()
    expect(screen.queryByRole('img', { name: /QR/ })).toBeNull()
  })

  it('opens on Account when the address names no tab', async () => {
    renderAt('/profile')

    expect(await screen.findByRole('tab', { name: 'Account' })).toHaveAttribute(
      'aria-selected',
      'true'
    )
    expect(screen.queryByRole('switch', { name: 'Market alert sound' })).toBeNull()
  })
})
