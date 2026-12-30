/**
 * SUDARSHAN: why a screen has no prices, in the same words on every screen
 * (the states are `usePriceAccess`'s, src/sudarshan/access.ts). Each says the
 * cause the server reported and where to act, with an icon beside the words,
 * never colour alone. Nothing is said once prices can be read.
 *
 * N16.2 (M3.4): with no Upstox login today the notice says what this screen
 * cannot read, picked from the route so no page has to say it, and carries the
 * dashboard card's own Reconnect, so the screen reconnects from where it is.
 */
import { Hourglass, KeyRound, Unplug } from 'lucide-react'
import { Link, useLocation } from 'react-router'
import { cn } from '@/lib/utils'
import type { PriceAccess } from './access'
import { ReconnectLink } from './dashboard/Lapsed'

export const ACCESS_WORDS = {
  checking: 'Checking your login',
  'upstox-logged-out': 'Upstox is not logged in today, so there are no prices.',
  'no-api-key': 'Prices and search need an API key.',
} as const

/**
 * N16.2: what a screen cannot read without today's Upstox login, by the path it owns. A screen
 * not named here reads prices and nothing else from Upstox, and says so in the general words.
 */
const CANNOT_READ: ReadonlyArray<readonly [path: string, words: string]> = [
  ['/positions', 'Upstox is not logged in today, so your positions cannot be read.'],
  ['/orderbook', 'Upstox is not logged in today, so your orders cannot be read.'],
  ['/tradebook', 'Upstox is not logged in today, so your trades cannot be read.'],
  ['/holdings', 'Upstox is not logged in today, so your holdings cannot be read.'],
  ['/watchlist', 'Upstox is not logged in today, so your watchlist has no prices.'],
  // SUDARSHAN M4.19: its prices come through the price feed, which needs no daily login.
  ['/order-flow', 'Upstox is not logged in today, so nothing can be added. Counting goes on.'],
]

/** The logged-out sentence for the screen at `pathname`. */
export function loggedOutWords(pathname: string): string {
  const own = CANNOT_READ.find(([path]) => pathname === path || pathname.startsWith(`${path}/`))
  return own ? own[1] : ACCESS_WORDS['upstox-logged-out']
}

/** A 48dp link in the brand's ink, as the notice's actions. */
const ACTION_LINK =
  'inline-flex min-h-12 items-center rounded-sm text-sm font-semibold text-[color:var(--brand)] underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring'

export function AccessNotice({ access, className }: { access: PriceAccess; className?: string }) {
  const { pathname } = useLocation()
  if (access.state === 'ready') return null

  // Still waiting for the server: a quiet line, and no claim about the cause.
  if (access.state === 'checking') {
    return (
      <output
        data-access="checking"
        className={cn(
          'flex min-h-5 items-center gap-1.5 px-1 text-xs font-medium text-muted-foreground',
          className
        )}
      >
        <Hourglass aria-hidden="true" className="size-3.5 shrink-0" />
        {ACCESS_WORDS.checking}
      </output>
    )
  }

  const loggedOut = access.state === 'upstox-logged-out'
  const Icon = loggedOut ? Unplug : KeyRound
  return (
    <div
      data-access={access.state}
      className={cn(
        'flex flex-col items-start rounded-[1.125rem] border border-[color:var(--gold)] bg-[color:var(--gold-tint)] px-4 pt-3',
        loggedOut ? 'gap-2 pb-3' : 'pb-0.5',
        className
      )}
    >
      <p className="flex items-start gap-2 text-sm font-semibold text-[color:var(--gold-ink)]">
        <Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
        {loggedOut ? loggedOutWords(pathname) : ACCESS_WORDS[access.state]}
      </p>
      {loggedOut ? (
        <div className="flex flex-wrap items-center gap-x-6 gap-y-1">
          <ReconnectLink />
          <Link to="/autologin" className={ACTION_LINK}>
            Auto login
          </Link>
          <Link to="/dashboard" className={ACTION_LINK}>
            Dashboard
          </Link>
        </div>
      ) : (
        <Link to="/apikey" className={ACTION_LINK}>
          Create one under API Key
        </Link>
      )}
    </div>
  )
}
