// SUDARSHAN P6 D2 (M2.7, M4.17): the family view on a member's phone: the session check against the
// viewer API's `me` on mount, on coming back to the page and on any "signed out" answer, the family
// market manager through `MarketDataContext`, and the shell every screen stands in
// (`FamilyShell.tsx`: the app bar, the badge, the title and the bottom bar).
//
// What it never mounts: the owner's `Layout`, the Analyze banner, the kill-switch chip, the
// order ticket, Socket.IO. The owner's session checks stay out too (AuthSync skips /family/*).
//
// Review M5: a session that ended, here or on the server, forgets every member figure the page
// holds before the sign-in page shows; and no screen renders while the cache holds another
// member's figures (a session changed in another tab), so a shared phone never shows one member
// what was read for the one before.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { WifiOff } from 'lucide-react'
import { useEffect, useLayoutEffect, useState } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router'
import { PageLoader } from '@/components/ui/page-loader'
import { MarketDataProvider } from '@/contexts/MarketDataContext'
import { usePushResync } from '@/sudarshan/pwa/push'
import { registerFamilyWorker } from '@/sudarshan/pwa/register'
import { FamilyError, familyApi, onNotShared, onSignedOut } from './api'
import { FamilyShell } from './FamilyShell'
import { getFamilyManager } from './familyManager'
import { bare, FAMILY_HOME } from './navigation'
import {
  claimForMember,
  filledForMember,
  forgetMember,
  type LoginState,
  ME_KEY,
  markSignedIn,
  wasSignedIn,
} from './session'

const LOGIN = '/family/login'

/** The phone can not reach the service and there is no earlier answer to keep showing. */
function Unreachable({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="flex min-h-[60vh] items-center justify-center px-4">
      <section
        role="alert"
        className="flex max-w-sm flex-col items-center gap-3 rounded-[1.125rem] border bg-card px-6 py-8 text-center shadow-[var(--shadow-card)]"
      >
        <WifiOff aria-hidden="true" className="size-6 text-[color:var(--warning-text)]" />
        <p className="text-base font-bold">{message}</p>
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex min-h-12 items-center justify-center rounded-[0.875rem] bg-primary px-5 text-[0.9375rem] font-semibold text-primary-foreground"
        >
          Try again
        </button>
      </section>
    </div>
  )
}

export function FamilyLayout() {
  const location = useLocation()
  const client = useQueryClient()

  // The worker is registered from here and nowhere else (Y26).
  useEffect(() => {
    void registerFamilyWorker()
  }, [])

  const session = useQuery({
    queryKey: ME_KEY,
    queryFn: ({ signal }) => familyApi.me(signal),
    retry: false,
    staleTime: 60_000,
    // The checks that matter are made below, on every return to the page, stale or not.
    refetchOnWindowFocus: false,
    refetchOnReconnect: true,
  })

  // SUDARSHAN P6 D8: on every open, a granted permission re-posts the subscription the browser
  // holds (Chrome does not always say when it changes).
  usePushResync(session.data != null, session.data?.member.id)

  // Coming back to the page (the phone woke, the app was switched back to) checks the session.
  useEffect(() => {
    const visible = () => {
      if (document.visibilityState === 'visible') {
        void client.invalidateQueries({ queryKey: ME_KEY })
      }
    }
    document.addEventListener('visibilitychange', visible)
    return () => document.removeEventListener('visibilitychange', visible)
  }, [client])

  // Any "signed out" answer, or a socket closed for it, checks the session again at once.
  useEffect(() => onSignedOut(() => void client.invalidateQueries({ queryKey: ME_KEY })), [client])

  // v0.27.0: a part the owner has switched off since is off the menu after its first refusal.
  useEffect(() => onNotShared(() => void client.invalidateQueries({ queryKey: ME_KEY })), [client])

  const error = session.error instanceof FamilyError ? session.error : null
  const signedOut = error?.code === 'signed_out' || error?.code === 'signin_failed'
  useEffect(() => {
    if (!signedOut) return
    getFamilyManager().disconnect()
    forgetMember(client, true) // the session's own query is the sign-in page's to clear
  }, [signedOut, client])

  // The cache is this member's before any screen of theirs renders (review M5).
  const me = session.data ?? null
  const memberId = signedOut ? null : (me?.member.id ?? null)
  const [, claimed] = useState(0)
  useLayoutEffect(() => {
    if (memberId === null || filledForMember(client, memberId)) return
    claimForMember(client, memberId)
    claimed((n) => n + 1)
  }, [client, memberId])

  // A session is open here: remembered, so that when the server ends it the member is told why.
  useEffect(() => {
    if (memberId !== null) markSignedIn()
  }, [memberId])

  // Review M7: `/family` is outside the installed app's scope; the Dashboard lives at `/family/`.
  if (location.pathname === bare(FAMILY_HOME)) {
    return (
      <Navigate
        to={{ pathname: FAMILY_HOME, search: location.search, hash: location.hash }}
        replace
        state={location.state}
      />
    )
  }

  if (signedOut) {
    // Review M1: the service's own sentence (paused, removed, expired, signed out elsewhere) goes
    // to the sign-in page. A phone with no session to end gets the bare form.
    const state: LoginState | undefined =
      error?.code === 'signed_out' && wasSignedIn() ? { reason: error.message } : undefined
    return <Navigate to={LOGIN} replace state={state} />
  }
  if (!me) {
    if (session.isPending) return <PageLoader />
    if (error?.code === 'off') {
      return <Unreachable message={error.message} onRetry={() => void session.refetch()} />
    }
    return (
      <Unreachable
        message={error?.message ?? 'The family view cannot be reached right now.'}
        onRetry={() => void session.refetch()}
      />
    )
  }

  if (!filledForMember(client, me.member.id)) return <PageLoader />

  return (
    <MarketDataProvider manager={getFamilyManager()}>
      <FamilyShell me={me} who={`Signed in as ${me.member.handle}`}>
        <Outlet />
      </FamilyShell>
    </MarketDataProvider>
  )
}
