// SUDARSHAN v0.28.0 (D33, M20.6): "See what they see". The owner opens the family view as one member
// has it: the member's own screens in the member's own shell, each read answered for that member by
// the server (`look.ts`), under a band that says whose view it is and the way back.
//
// It is the owner's page: his session, his bridge. It has no session of the member's and never makes
// one, opens no member's socket (`useFamilyScreen`), registers no worker and no notification.
// Everything it reads is kept in a memory of its own, made for this one member and thrown away on
// leaving, so nothing of one member is on the screen of another, nor on the screen of whoever is
// signed in to the family view on this browser.
//
// It follows no price either (`stillManager`). The owner's own feed is another one than the
// family's, with its own state: on it the look would say "Real-time" while the member's phone has
// closing prices. So prices are as they were read, and the line says it is not connected to them.
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from '@tanstack/react-query'
import { Eye } from 'lucide-react'
import { lazy, Suspense, useEffect, useLayoutEffect, useState } from 'react'
import { Link, Navigate, Route, Routes, useParams } from 'react-router'
import { PageLoader } from '@/components/ui/page-loader'
import { MarketDataProvider } from '@/contexts/MarketDataContext'
import { MarketDataManager } from '@/lib/MarketDataManager'
import { FamilyError, familyApi, lookThrough, NO_ANSWER, onNotShared } from '../api'
import { FamilyBaseContext } from '../base'
import { FamilyShell } from '../FamilyShell'
import { showFeed } from '../familyManager'
import { MARKET_KEY } from '../keys'
import { ME_KEY } from '../session'
import type { Me } from '../types'
import { lookAt, SEE } from './look'

const FamilyDashboard = lazy(() => import('../pages/FamilyDashboard'))
const FamilyPositions = lazy(() => import('../pages/FamilyPositions'))
const FamilyHoldings = lazy(() => import('../pages/FamilyHoldings'))
const FamilyOrders = lazy(() => import('../pages/FamilyOrders'))
const FamilyTrades = lazy(() => import('../pages/FamilyTrades'))
const FamilyWatchlist = lazy(() => import('../pages/FamilyWatchlist'))
const FamilyPortfolio = lazy(() => import('../pages/FamilyPortfolio'))
const FamilyChart = lazy(() => import('../pages/FamilyChart'))
const FamilyScans = lazy(() => import('../pages/FamilyScans'))
const FamilyJournal = lazy(() => import('../pages/FamilyJournal'))
const FamilyGoals = lazy(() => import('../pages/FamilyGoals'))

const OWNER_PAGE = '/family-members'
const FEED_EVERY_MS = 60_000

export const THEIRS_ALONE =
  'Their settings are theirs alone: the phones they are signed in on, their password, language and notifications. They are not shown here.'
export const CHAIN_LEFT_OUT =
  'Their option chain is not shown here. Its prices come only while their own phone has it open.'
export const LOOKING = 'You are only looking. Nothing can be changed, and prices are as last read.'

/** The market manager of the look: it keeps what a screen wants to follow and connects nowhere. */
function stillManager(): MarketDataManager {
  const manager = MarketDataManager.create({
    url: () => '',
    authenticate: () => undefined,
    mode: () => 1,
  })
  manager.connect = async () => undefined
  return manager
}

function Back() {
  return (
    <Link
      to={OWNER_PAGE}
      className="inline-flex min-h-12 shrink-0 items-center rounded-lg border border-white/70 px-4 text-sm font-bold text-white outline-none focus-visible:ring-2 focus-visible:ring-white"
    >
      Back
    </Link>
  )
}

function Band({ name }: { name: string | null }) {
  return (
    <div data-testid="see-band" className="bg-[color:var(--family)] text-white">
      <div className="mx-auto flex max-w-3xl items-center gap-3 px-4 py-2">
        <Eye aria-hidden="true" className="size-5 shrink-0" />
        <p className="flex min-w-0 flex-1 flex-col text-xs font-medium">
          <span className="text-sm leading-tight font-bold break-words">
            {name === null ? 'What a member sees' : `What ${name} sees`}
          </span>
          <span>{LOOKING}</span>
        </p>
        <Back />
      </div>
    </div>
  )
}

function Said({ children }: { children: string }) {
  return (
    <p
      data-testid="see-left-out"
      className="rounded-[1.125rem] border bg-card px-4 py-3.5 text-sm font-medium text-[color:var(--text-secondary)] shadow-[var(--shadow-card)]"
    >
      {children}
    </p>
  )
}

/** What the server's feed says, asked with the Dashboard's own read: a member's phone hears it on
 *  its socket, and there is none here. */
function useFeedOfTheirs() {
  const market = useQuery({
    queryKey: MARKET_KEY,
    queryFn: ({ signal }) => familyApi.market(signal),
    refetchInterval: FEED_EVERY_MS,
  }).data
  useEffect(() => {
    if (market) showFeed({ state: market.feed, since: market.since })
  }, [market])
  useEffect(() => () => showFeed(null), [])
}

function Screens({ me }: { me: Me }) {
  useFeedOfTheirs()
  const name = me.member.display_name
  return (
    <FamilyShell me={me} who={`The view of ${name}`} band={<Band name={name} />}>
      <Suspense fallback={<PageLoader />}>
        <Routes>
          <Route index element={<FamilyDashboard />} />
          <Route path="positions" element={<FamilyPositions />} />
          <Route path="holdings" element={<FamilyHoldings />} />
          <Route path="orders" element={<FamilyOrders />} />
          <Route path="trades" element={<FamilyTrades />} />
          <Route path="watchlist" element={<FamilyWatchlist />} />
          <Route path="portfolio" element={<FamilyPortfolio />} />
          <Route path="chart" element={<FamilyChart />} />
          <Route path="chain" element={<Said>{CHAIN_LEFT_OUT}</Said>} />
          <Route path="scans" element={<FamilyScans />} />
          <Route path="journal" element={<FamilyJournal />} />
          <Route path="goals" element={<FamilyGoals />} />
          <Route path="settings" element={<Said>{THEIRS_ALONE}</Said>} />
          <Route path="*" element={<Navigate to={`${SEE}/${me.member.id}/`} replace />} />
        </Routes>
      </Suspense>
    </FamilyShell>
  )
}

/** The member as the server has them now, read again when a part answers "not shared". */
function Opened() {
  const client = useQueryClient()
  const session = useQuery({
    queryKey: ME_KEY,
    queryFn: ({ signal }) => familyApi.me(signal),
    staleTime: 60_000,
  })
  useEffect(() => onNotShared(() => void client.invalidateQueries({ queryKey: ME_KEY })), [client])
  if (session.data) return <Screens me={session.data} />
  if (session.isPending) return <PageLoader />
  const message = session.error instanceof FamilyError ? session.error.message : NO_ANSWER
  return (
    <>
      <Band name={null} />
      <section role="alert" className="mx-auto flex max-w-sm flex-col gap-3 px-4 py-8 text-center">
        <p className="text-base font-bold">{message}</p>
        <button
          type="button"
          onClick={() => void session.refetch()}
          className="inline-flex min-h-12 items-center justify-center rounded-[0.875rem] bg-primary px-5 text-[0.9375rem] font-semibold text-primary-foreground"
        >
          Try again
        </button>
      </section>
    </>
  )
}

function SeeOne({ memberId }: { memberId: number }) {
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: false } } })
  )
  const [still] = useState(stillManager)
  const [ready, setReady] = useState(false)
  // Before any screen is there to ask: from here every read of theirs is this member's look.
  useLayoutEffect(() => {
    const end = lookThrough(lookAt(memberId))
    setReady(true)
    return () => {
      end()
      client.clear()
    }
  }, [memberId, client])
  if (!ready) return <PageLoader />
  return (
    <QueryClientProvider client={client}>
      <MarketDataProvider manager={still}>
        <FamilyBaseContext.Provider value={`${SEE}/${memberId}`}>
          <Opened />
        </FamilyBaseContext.Provider>
      </MarketDataProvider>
    </QueryClientProvider>
  )
}

export default function SeeAsMember() {
  const named = useParams().memberId ?? ''
  if (!/^[1-9][0-9]{0,8}$/.test(named)) return <Navigate to={OWNER_PAGE} replace />
  return <SeeOne key={named} memberId={Number(named)} />
}
