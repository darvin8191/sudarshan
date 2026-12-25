// SUDARSHAN M10.6 (D13): the part of phone notifications that runs with the app, on every screen
// of the owner's: a tapped notification moves the window that is open already, and this phone's
// address is kept right when the app is opened. It draws nothing. In the family view it does
// nothing at all: that has its own worker and its own code.
import { useEffect } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { useAuthStore } from '@/stores/authStore'
import { onWorkerMessage, resync, wantedHere } from './phone'

/** One of the owner's own pages, as the worker names it; anything else is not followed. */
export function pageOf(value: unknown): string | null {
  if (typeof value !== 'string' || !/^\/[a-z]/.test(value)) return null
  return value === '/family' || value.startsWith('/family/') ? null : value
}

export function AppPhone() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const signedIn = useAuthStore((state) => state.isAuthenticated)
  const family = pathname === '/family' || pathname.startsWith('/family/')

  useEffect(() => {
    if (family) return
    return onWorkerMessage((data) => {
      const page = data.type === 'sd-phone-open' ? pageOf(data.url) : null
      if (page) navigate(page)
    })
  }, [family, navigate])

  useEffect(() => {
    // Only on a phone where the owner turned them on: nobody else's opening asks the server.
    if (signedIn && !family && wantedHere()) void resync()
  }, [signedIn, family])

  return null
}
