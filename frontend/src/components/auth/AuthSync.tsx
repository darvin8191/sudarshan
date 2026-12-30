import { useEffect, useState } from 'react'
import { useAuthStore } from '@/stores/authStore'
import { useBrokerStore } from '@/stores/brokerStore'
import { useSessionStore } from '@/stores/sessionStore'
import { useThemeStore } from '@/stores/themeStore'
import { noteOrderFeatures } from '@/sudarshan/books/orderFeatures' // SUDARSHAN M11.7, M6.9
import { noteProtectStage } from '@/sudarshan/books/protect/stage'
import { noteWatchStage } from '@/sudarshan/bracket/stage' // SUDARSHAN M5.20
import { keepPageForLogin } from '@/sudarshan/openAfterLogin' // SUDARSHAN D25
import { inFamilyScope } from '@/sudarshan/pwa/register' // SUDARSHAN P6 D2

/**
 * Re-reads the session after a broker login that completes inside the app
 * (the TOTP and Samco pages). AuthSync only runs on a full page load, and
 * those logins move on without one, so without this the API key, capabilities
 * and app mode stay unset until the trader reloads the page. Returns whether
 * the server reported a broker session.
 *
 * SUDARSHAN M8.2: syncSession below makes this check for every caller (with
 * today's broker login, the Protect switch, and answers a later check has
 * overtaken); upstream's name is kept for upstream's callers and runs it,
 * leaving the stores as they are when the server cannot be read.
 */
export async function syncBrokerSession(): Promise<boolean> {
  await syncSession({ keepOnFailure: true })
  const { user } = useAuthStore.getState()
  return !!user?.isLoggedIn && !!user.broker
}

interface AuthSyncProps {
  children: React.ReactNode
}

export interface SyncOptions {
  /**
   * Leave the stores as they are when the server cannot be read (no answer,
   * or one that is not OK), instead of logging out as the check on page load
   * does. For a check right after a login, and for the screens' re-checks: a
   * server restarting for a deploy must not log anyone out.
   */
  keepOnFailure?: boolean
  /** SUDARSHAN E53: the page has only just come, or a login has ended (`syncAppMode`). */
  opening?: boolean
}

/** The last check sent, and the last whose answer reached the stores. */
let sent = 0
let applied = 0

/**
 * SUDARSHAN: the session check AuthSync makes on page load, as one function
 * every caller shares: AuthSync, the login page after a login inside the app,
 * and the screens waiting for a broker login (src/sudarshan/access.ts). It
 * brings the user, the API key, today's broker login, the broker's
 * capabilities, the app mode and the session count from the server into the
 * stores. Upstream ran it on page load only, so a login inside the app left
 * the API key unset until a reload. An answer that a later check's answer has
 * already overtaken is dropped. Never throws.
 */
export async function syncSession({
  keepOnFailure = false,
  opening = false,
}: SyncOptions = {}): Promise<void> {
  const ticket = ++sent
  // A logout while this check is in flight outdates its answer.
  const startedAt = useAuthStore.getState().logoutEpoch
  const signedOutSince = () => useAuthStore.getState().logoutEpoch !== startedAt
  try {
    const response = await fetch('/auth/session-status', {
      credentials: 'include',
    })
    const data = response.ok ? await response.json() : null
    if (ticket < applied || (!response.ok && keepOnFailure) || signedOutSince()) return
    applied = ticket
    const { setUser, setApiKey, setBrokerSession, logout } = useAuthStore.getState()
    const { fetchCapabilities, clearCapabilities } = useBrokerStore.getState()

    if (data?.status === 'success' && data.logged_in && data.broker) {
      // Flask session is authenticated with broker - sync to Zustand
      setUser({
        username: data.user,
        broker: data.broker,
        isLoggedIn: true,
        loginTime: new Date().toISOString(),
      })
      // Store the API key for trading API calls
      // An answer with no key clears the saved one too: it is gone on the server.
      setApiKey(data.api_key ? data.api_key : null)
      // SUDARSHAN: whether today's broker login is still good. After the key,
      // so a screen never sees "logged in, no key" on its way to ready.
      setBrokerSession(data.broker_session_expired === true)
      noteProtectStage(data.gtt_protect) // SUDARSHAN G1 (M5.6): the Protect switch
      noteOrderFeatures(data.order_features) // SUDARSHAN M11.7, M6.9: legs together, Convert
      noteWatchStage(data.server_watch) // SUDARSHAN M5.20: the server watch's switch
      // Fetch broker capabilities (exchanges, type, features)
      await fetchCapabilities()
      if (signedOutSince()) {
        clearCapabilities()
        return
      }
      // Also sync app mode from backend
      await useThemeStore.getState().syncAppMode({ opening })
      // Sync active session count
      if (data.active_sessions !== undefined) {
        useSessionStore.getState().setActiveSessionCount(data.active_sessions)
      }
    } else if (data?.status === 'success' && data.authenticated && !data.logged_in) {
      // User is logged in but hasn't connected broker yet
      setUser({
        username: data.user,
        broker: null,
        isLoggedIn: false,
        loginTime: null,
      })
      setBrokerSession(false)
      clearCapabilities()
    } else {
      // Not authenticated, status is not success, or any non-OK response
      // (401, 500, etc.) - clear Zustand store
      logout()
      clearCapabilities()
    }
  } catch (_error) {
    // On error, don't change auth state - let existing state persist
  }
}

/**
 * AuthSync component that synchronizes Flask session with Zustand store.
 * This ensures the React app knows about authentication state from OAuth callbacks.
 * Also syncs app mode (live/analyzer) from the backend.
 */
export function AuthSync({ children }: AuthSyncProps) {
  // SUDARSHAN P6 D2: no owner session check on /family/*; a viewer has no owner session, and the
  // viewer phone's nginx would refuse the call anyway (the family shell reads its own `me`).
  const onFamily = inFamilyScope(window.location.pathname)
  const [isChecking, setIsChecking] = useState(!onFamily)

  // react-doctor-disable-next-line react-doctor/no-fetch-in-effect -- runs once when the app mounts (no dependencies, so no stale reply can land) and syncs the session into the stores rather than caching server data
  useEffect(() => {
    if (onFamily) return // SUDARSHAN P6 D2
    void syncSession({ opening: true }).finally(() => {
      keepPageForLogin() // SUDARSHAN D25: a link opened signed out opens after the login
      setIsChecking(false)
    })
  }, [onFamily])

  // Show nothing while checking - prevents flash of wrong content
  if (isChecking) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary"></div>
      </div>
    )
  }

  return <>{children}</>
}
