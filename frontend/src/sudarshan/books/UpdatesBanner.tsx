import { LogIn } from 'lucide-react'
import { useEffect, useReducer, useState, useSyncExternalStore } from 'react'
import type { Socket } from 'socket.io-client'
import { useSocketContext } from '@/components/socket/SocketProvider'
import { LiveLine } from '@/sudarshan/dashboard/LiveLine'
import {
  connectionCount,
  type Drop,
  dropOf,
  goToLogin,
  signInNeededNow,
  subscribeSignInNeeded,
} from './sharedSocket'

/** How long a page's first connect may take before the line says "Connecting". */
export const FIRST_CONNECT_GRACE_MS = 3_000

/**
 * How long a drop may last before the line says "Reconnecting" (E79). A phone that wakes is
 * connected again in a second or two, and its books are read as it wakes; a line that came for that
 * second moved the whole page down and up again under the owner's thumb.
 */
export const RECONNECT_GRACE_MS = 3_000

/** What the connection brought is older than this: the line takes the attention colour. */
export const STALE_AFTER_MS = 20_000

/** Where the tab's Socket.IO connection stands, and the drop it is in. */
interface Standing {
  connected: boolean
  /** It has been up in this tab, on this page or on one before it. */
  everConnected: boolean
  drop: Drop | null
  openedAt: number
}

const noticedNow = (): Drop => ({ since: Date.now(), heardAt: Date.now() })

/** How the connection stands as the line comes on the screen, or is given another connection. */
function standingOf(socket: Socket | null): Omit<Standing, 'openedAt'> {
  const connected = socket?.connected === true
  const everConnected = connected || (socket !== null && (connectionCount(socket) ?? 0) > 0)
  const down = socket !== null && !connected && everConnected
  return { connected, everConnected, drop: down ? (dropOf(socket) ?? noticedNow()) : null }
}

/**
 * Whether the tab's connection to the server is up. Order events, fills and rejections, Exit all's
 * result, market alerts and the kill switch all arrive on it, so while it is down the screens'
 * order figures are as old as the drop (rule 7). Ticks one second at a time while it is down, for
 * the age; nothing while it is up.
 */
export function useUpdatesStanding(socket: Socket | null): Standing & { now: number } {
  const [standing, setStanding] = useState<Standing>(() => ({
    ...standingOf(socket),
    openedAt: Date.now(),
  }))
  const [now, tick] = useReducer(() => Date.now(), Date.now())

  useEffect(() => {
    if (!socket) return
    setStanding({ ...standingOf(socket), openedAt: Date.now() })
    const up = () =>
      setStanding((was) => ({ ...was, connected: true, everConnected: true, drop: null }))
    const down = () =>
      setStanding((was) => ({
        ...was,
        connected: false,
        drop: was.drop ?? (was.everConnected ? (dropOf(socket) ?? noticedNow()) : null),
      }))
    socket.on('connect', up)
    socket.on('disconnect', down)
    return () => {
      socket.off('connect', up)
      socket.off('disconnect', down)
    }
  }, [socket])

  const down = socket !== null && !standing.connected
  useEffect(() => {
    if (!down) return
    tick()
    const timer = setInterval(tick, 1_000)
    return () => clearInterval(timer)
  }, [down])

  return { ...standing, now }
}

/**
 * The line every page shows while the tab's connection is down: "Order updates", then the app's
 * own "Reconnecting · updated 12s ago" (or "Connecting" on a first connect), in words and an icon,
 * never a colour alone. Nothing while it is up, nor for the first seconds of either.
 *
 * The age is that of the last word from the server, not of the moment the tab learned of the drop:
 * a phone that slept ten minutes and wakes with no signal says ten minutes (E79).
 *
 * When the session has ended and the tab may not go to the login page by itself just now (it went
 * less than a minute ago, `trips.ts`), the line says "Sign in again to get them" with a button that
 * takes the owner there.
 */
export function UpdatesLine({ socket }: { socket: Socket | null }) {
  const { connected, everConnected, drop, openedAt, now } = useUpdatesStanding(socket)
  const signIn = useSyncExternalStore(subscribeSignInNeeded, signInNeededNow, signInNeededNow)
  if (socket === null || connected) return null
  if (signIn) {
    return (
      <div
        data-testid="updates-banner"
        className="flex items-center justify-center gap-3 border-b border-[color:var(--divider)] bg-[color:var(--surface-card)] px-4 py-1"
      >
        <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[color:var(--text-secondary)]">
          <LogIn aria-hidden="true" className="size-3.5 shrink-0" />
          Order updates · Sign in again to get them
        </span>
        <button
          type="button"
          onClick={goToLogin}
          className="min-h-12 rounded-lg bg-[color:var(--brand)] px-4 text-sm font-semibold text-white hover:bg-[color:var(--brand-hover)]"
        >
          Sign in
        </button>
      </div>
    )
  }
  if (drop ? now - drop.since < RECONNECT_GRACE_MS : now - openedAt < FIRST_CONNECT_GRACE_MS) {
    return null
  }
  const stale = drop !== null && now - drop.heardAt > STALE_AFTER_MS
  return (
    <div
      data-testid="updates-banner"
      className="flex items-center justify-center gap-2 border-b border-[color:var(--divider)] bg-[color:var(--surface-card)] px-4 py-1.5"
    >
      <span className="text-xs font-semibold text-[color:var(--text-secondary)]">
        Order updates
      </span>
      <LiveLine
        line={{ kind: 'connecting', at: drop?.heardAt ?? null, stale, again: everConnected }}
        now={now}
      />
    </div>
  )
}

/** UpdatesLine on the tab's shared connection, in both shells beside the Analyze banner. */
export function UpdatesBanner() {
  const { socket } = useSocketContext()
  return <UpdatesLine socket={socket} />
}
