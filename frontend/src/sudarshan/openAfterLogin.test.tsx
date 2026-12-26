/**
 * A page opened while signed out opens again after the login (M16.1, D25): kept by the check on
 * page load, used once by the dashboard every login ends on, and never anywhere but in this app.
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { act, render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthSync } from '@/components/auth/AuthSync'
import { useAuthStore } from '@/stores/authStore'
import {
  hasKeptPage,
  KEPT_PAGE_KEY,
  keepPageForLogin,
  mayOpen,
  OpenKeptPage,
  takeKeptPage,
} from './openAfterLogin'

const signedIn = (broker: string | null) =>
  useAuthStore.getState().setUser({
    username: 'owner',
    broker,
    isLoggedIn: broker !== null,
    loginTime: null,
  })

beforeEach(() => {
  sessionStorage.clear()
  useAuthStore.getState().logout()
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  window.history.replaceState({}, '', '/')
})

describe('which pages a login may go on to', () => {
  it.each([
    '/orderbook',
    '/system/switches',
    '/orderbook?row=2412230000123',
    '/market-alerts?tab=history',
    '/chart/NSE_INDEX/NIFTY%2050',
    '/options/NFO/NIFTY?expiry=30-DEC-26&strikes=10',
    '/reports?report=412',
  ])('%s', (page) => expect(mayOpen(page)).toBe(true))

  it.each([
    'https://other.example.com/',
    '//other.example.com',
    '/\\other.example.com',
    '/%5C%5Cother.example.com/../x y',
    'javascript:alert(1)',
    '/a//b',
    '/../orderbook',
    '/orderbook/../../x',
    '/orderbook#x',
    '/orderbook?next=<script>',
    '/orderbook\n',
    ` /orderbook`,
    `/${'x'.repeat(500)}`,
    '/',
    '',
    null,
    7,
    ['/orderbook'],
  ])('not %j', (page) => expect(mayOpen(page)).toBe(false))

  it('none of the login, the broker login, the family or the server', () => {
    for (const page of [
      '/login',
      '/broker',
      '/broker/config',
      '/broker?error=form_expired',
      '/angel/auth',
      '/broker/angel/totp',
      '/reset-password?token=abc',
      '/setup',
      '/device?user_code=BDKF-QRTW',
      '/family',
      '/family/login',
      '/auth/logout',
      '/api/v1/orderbook',
      '/dashboard',
    ]) {
      expect(mayOpen(page), page).toBe(false)
    }
    expect(mayOpen('/family-members')).toBe(true)
    expect(mayOpen('/platforms')).toBe(true)
  })
})

describe('a drafted screen in the address (D35)', () => {
  const DRAFT = `/screener?new=1#draft=${'eNplj8Fq'.repeat(40)}`

  it('is kept with its draft over the login, though it is long', () => {
    window.history.replaceState({}, '', DRAFT)
    keepPageForLogin()
    expect(takeKeptPage()).toBe(DRAFT)
  })

  it.each([
    `/orderbook?new=1#draft=${'a'.repeat(20)}`,
    `/screener?new=1#draft=<script>`,
    `/screener?new=1#draft=${'a'.repeat(6001)}`,
    `/screener?new=1&x=1#draft=${'a'.repeat(20)}`,
    `/screener?new=1#other=${'a'.repeat(20)}`,
  ])('and nothing else after a #: %s', (page) => expect(mayOpen(page)).toBe(false))

  it('a page with another # is kept without it, as before', () => {
    window.history.replaceState({}, '', '/orderbook#x')
    keepPageForLogin()
    expect(takeKeptPage()).toBe('/orderbook')
  })
})

describe('keeping and taking it', () => {
  it('keeps the page of a visit nobody is signed in for, and gives it once', () => {
    window.history.replaceState({}, '', '/orderbook?row=12')
    keepPageForLogin()
    expect(takeKeptPage()).toBe('/orderbook?row=12')
    expect(takeKeptPage()).toBeNull()
  })

  it('keeps it through the broker login too, and nothing when both are done', () => {
    window.history.replaceState({}, '', '/positions')
    signedIn(null)
    keepPageForLogin()
    expect(takeKeptPage()).toBe('/positions')
    signedIn('upstox')
    keepPageForLogin()
    expect(sessionStorage.getItem(KEPT_PAGE_KEY)).toBeNull()
  })

  it('forgets it after a quarter of an hour', () => {
    vi.useFakeTimers()
    window.history.replaceState({}, '', '/orderbook')
    keepPageForLogin()
    vi.advanceTimersByTime(15 * 60 * 1000 + 1)
    expect(takeKeptPage()).toBeNull()
  })

  it.each([
    '',
    '{',
    '[]',
    '{"page":"//x.example.com","at":1}',
    '"x"',
    'null',
  ])('takes nothing from a damaged record: %j', (text) => {
    sessionStorage.setItem(KEPT_PAGE_KEY, text)
    expect(takeKeptPage()).toBeNull()
    const at = Date.now()
    sessionStorage.setItem(KEPT_PAGE_KEY, JSON.stringify({ page: '//x.example.com', at }))
    expect(takeKeptPage()).toBeNull()
  })
})

/** The dashboard as the frame draws it. */
const Dashboard = () => (hasKeptPage() ? <OpenKeptPage /> : <p>dashboard</p>)

describe('the way through the app', () => {
  it('a signed-out visit is kept by the check on page load', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('{"status":"error"}', { status: 401 }))
    )
    window.history.replaceState({}, '', '/market-alerts')
    render(<AuthSync>ready</AuthSync>)
    expect(await screen.findByText('ready')).toBeInTheDocument()
    expect(takeKeptPage()).toBe('/market-alerts')
  })

  it('the dashboard goes on to it, once, and Back does not return to the dashboard', async () => {
    sessionStorage.setItem(KEPT_PAGE_KEY, JSON.stringify({ page: '/orderbook', at: Date.now() }))
    const router = createMemoryRouter(
      [
        { path: '/login', element: <p>login</p> },
        {
          path: '/dashboard',
          element: <Dashboard />,
        },
        { path: '/orderbook', element: <p>orders</p> },
      ],
      { initialEntries: ['/login', '/dashboard'], initialIndex: 1 }
    )
    render(<RouterProvider router={router} />)
    expect(await screen.findByText('orders')).toBeInTheDocument()
    await act(() => router.navigate(-1))
    expect(screen.getByText('login')).toBeInTheDocument()
    await act(() => router.navigate('/dashboard'))
    await waitFor(() => expect(screen.getByText('dashboard')).toBeInTheDocument())
  })

  it('the frame does so before it loads the dashboard, and on no other page', () => {
    const layout = join(process.cwd(), 'src', 'components', 'layout', 'Layout.tsx')
    expect(readFileSync(layout, 'utf8')).toContain(
      "if (pathname === '/dashboard' && hasKeptPage()) return <OpenKeptPage />"
    )
  })
})
