/**
 * The part that runs with the app (D13): a tapped notification moves this window inside the app,
 * only to one of the owner's pages, and never in the family view; and opening the app puts this
 * phone's address right only where the owner turned notifications on.
 */
import { act, render, screen } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { useAuthStore } from '@/stores/authStore'

const phone = vi.hoisted(() => ({
  resync: vi.fn(async () => 'none'),
  wantedHere: vi.fn(() => true),
  listener: null as null | ((data: Record<string, unknown>) => void),
}))
vi.mock('./phone', () => ({
  resync: phone.resync,
  wantedHere: phone.wantedHere,
  onWorkerMessage: (handler: (data: Record<string, unknown>) => void) => {
    phone.listener = handler
    return () => {
      phone.listener = null
    }
  },
}))

import { AppPhone, pageOf } from './AppPhone'

function Where() {
  const { pathname, search } = useLocation()
  return <p data-testid="where">{pathname + search}</p>
}
const show = (at: string) =>
  render(
    <MemoryRouter initialEntries={[at]}>
      <AppPhone />
      <Where />
    </MemoryRouter>
  )
const say = (data: Record<string, unknown>) => act(() => phone.listener?.(data))

beforeEach(() => {
  phone.resync.mockClear()
  phone.wantedHere.mockReturnValue(true)
  useAuthStore.setState({ isAuthenticated: true })
})
afterEach(() => useAuthStore.setState({ isAuthenticated: false }))

it('goes to the page of a tapped notification, inside the app', () => {
  show('/trading')
  say({ type: 'sd-phone-open', url: '/orderbook?row=251117000000001' })
  expect(screen.getByTestId('where')).toHaveTextContent('/orderbook?row=251117000000001')
})

it('follows nothing else', () => {
  show('/trading')
  for (const data of [
    { type: 'sd-phone-open', url: 'https://x.example/a' },
    { type: 'sd-phone-open', url: '//x.example/a' },
    { type: 'sd-phone-open', url: '/family/positions' },
    { type: 'another', url: '/orderbook' },
  ])
    say(data)
  expect(screen.getByTestId('where')).toHaveTextContent('/trading')
  expect(pageOf('/system')).toBe('/system')
  expect(pageOf(null)).toBeNull()
})

it('puts the address right once, only when signed in and only where they are on', () => {
  show('/dashboard').unmount()
  expect(phone.resync).toHaveBeenCalledOnce()
  phone.wantedHere.mockReturnValue(false)
  show('/dashboard').unmount()
  phone.wantedHere.mockReturnValue(true)
  useAuthStore.setState({ isAuthenticated: false })
  show('/login').unmount()
  expect(phone.resync).toHaveBeenCalledOnce()
  expect(phone.listener).toBeNull()
})

it('does nothing at all in the family view', () => {
  for (const at of ['/family', '/family/positions']) {
    show(at).unmount()
    expect(phone.resync).not.toHaveBeenCalled()
  }
  show('/family/positions')
  expect(phone.listener).toBeNull()
})
