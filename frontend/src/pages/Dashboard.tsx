import { AlertTriangle } from 'lucide-react'
import { useCallback, useEffect, useInsertionEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { tradingApi } from '@/api/trading'
import { onModeChange, useThemeStore } from '@/stores/themeStore'
import { AccessNotice } from '@/sudarshan/AccessNotice'
import { usePriceAccess } from '@/sudarshan/access'
import { useBookSync } from '@/sudarshan/books/useBookSync'
import { AlertsCard } from '@/sudarshan/dashboard/AlertsCard' // SUDARSHAN D5
import { CardGuard, SENT_FIRST } from '@/sudarshan/dashboard/CardGuard' // SUDARSHAN M1.11
import { FUNDS_CLOSED, fundsNoAnswer, fundsUnread } from '@/sudarshan/dashboard/fundsWords' // SUDARSHAN M3.1
import { HoldingsCard } from '@/sudarshan/dashboard/HoldingsCard'
import { useMarketOpen } from '@/sudarshan/dashboard/hooks'
import { IndexStrip } from '@/sudarshan/dashboard/IndexStrip'
import { Lapsed, type NoPrices } from '@/sudarshan/dashboard/Lapsed' // SUDARSHAN D3
import type { PositionsSnapshot } from '@/sudarshan/dashboard/live'
import {
  CALENDAR_LOADING,
  type MarketCalendar,
  MarketCalendarSource,
  useIstDay,
} from '@/sudarshan/dashboard/MarketCalendar'
import { MarketCard } from '@/sudarshan/dashboard/MarketCard' // SUDARSHAN D24
import { type DashboardFunds, PnlCard } from '@/sudarshan/dashboard/PnlCard'
import { PortfolioCard } from '@/sudarshan/dashboard/PortfolioCard'
import { usePortfolioCard } from '@/sudarshan/dashboard/portfolioCard'
import { ScreenerCard } from '@/sudarshan/dashboard/ScreenerCard'
import { Shortcuts } from '@/sudarshan/dashboard/Shortcuts' // SUDARSHAN D7
import { StatusRow, useDayFactsShared } from '@/sudarshan/dashboard/StatusRow' // SUDARSHAN D2
import { SystemList } from '@/sudarshan/dashboard/SystemList' // SUDARSHAN D7
import { GapBiasCard, SwingCard } from '@/sudarshan/signals' // SUDARSHAN M13.5, M13.6

interface MasterContractStatus {
  status: 'pending' | 'downloading' | 'success' | 'error'
  message?: string
  total_symbols?: number
}

// SUDARSHAN: the D home, live. The funds call and its error handling are
// upstream's. Added: the position book, read with the funds so the P&L can move
// tick by tick between reads (src/sudarshan/dashboard/live.ts); a re-read every
// 45 seconds while a market is open, on top of upstream's order-event refresh;
// and the index strip and holdings summary. Existing APIs only.

/**
 * The position book, stamped with when it was asked for, so that only ticks
 * newer than it move the P&L. Null when there is no API key to ask with or the
 * read fails: the P&L then holds the broker's figures until the next read.
 */
async function readPositions(apiKey: string | null): Promise<PositionsSnapshot | null> {
  if (!apiKey) return null
  const at = Date.now()
  try {
    const response = await tradingApi.getPositions(apiKey)
    return response.status === 'success' && Array.isArray(response.data)
      ? { positions: response.data, at }
      : null
  } catch {
    return null
  }
}

export default function Dashboard() {
  const [marginData, setMarginData] = useState<DashboardFunds | null>(null)
  // SUDARSHAN: the key once prices can be read (the API key and today's Upstox
  // login, src/sudarshan/access.ts). Until then the index strip and the
  // holdings card stay hidden, and the notice above them says why.
  const access = usePriceAccess()
  const { apiKey } = access
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [masterContract, setMasterContract] = useState<MasterContractStatus>({
    status: 'pending',
  })
  const [isAuthenticated, setIsAuthenticated] = useState(true) // Assume authenticated initially
  // Broker token revoked/expired while the app session is still valid
  // (daily token rollover). Routes the user to /broker, not /login (#1400).
  const [brokerExpired, setBrokerExpired] = useState(false)
  // SUDARSHAN: the position book read with the funds, and when that was.
  const [positions, setPositions] = useState<PositionsSnapshot | null>(null)
  const [syncedAt, setSyncedAt] = useState<number | null>(null)
  const readCount = useRef(0)
  // SUDARSHAN: the market calendar, read again each day (MarketCalendarSource).
  const [market, setMarket] = useState<MarketCalendar>(CALENDAR_LOADING)
  const day = useIstDay()
  const { isOpen: marketOpen, anyOpen } = useMarketOpen(market)
  // SUDARSHAN (v0.25.0): the status row's day facts, so the live lines say the pre-open too.
  const dayFacts = useDayFactsShared(day)
  const appMode = useThemeStore((state) => state.appMode) // SUDARSHAN N12.4
  const portfolioCard = usePortfolioCard() // SUDARSHAN M3.11
  const anyMarketOpen = useRef(anyOpen)
  useEffect(() => {
    anyMarketOpen.current = anyOpen
  }, [anyOpen])
  // SUDARSHAN M3.4 (D3, decision 3): no dead end while prices cannot be read. Today's Upstox
  // login has lapsed (the server's session check, or the funds read refused for it) or there
  // is no API key: the status row says so first, one card stands where the indices and the
  // P&L are, and the rest of the page stays. Upstream's broker-expired page is gone (#1400's
  // reconnect is the card's Reconnect).
  const noPrices: NoPrices | null =
    brokerExpired || access.state === 'upstox-logged-out'
      ? 'upstox-logged-out'
      : access.state === 'no-api-key'
        ? 'no-api-key'
        : null

  // Fetch dashboard funds data
  const fetchFundsData = useCallback(async () => {
    // SUDARSHAN: a read that a newer one overtakes is dropped, so an old answer
    // arriving late never replaces a newer one.
    const read = ++readCount.current
    try {
      setIsLoading(true)
      // SUDARSHAN: the position book first, then the funds. Analyze mode marks
      // its positions to market when the book is read and its funds carry that
      // figure, so in this order the funds and the book agree on prices.
      const book = await readPositions(apiKey)
      const response = await fetch('/auth/dashboard-data', {
        credentials: 'include',
      })
      if (read !== readCount.current) return

      if (response.status === 401) {
        const body = await response.json().catch(() => null)
        if (body?.code === 'BROKER_SESSION_EXPIRED') {
          setBrokerExpired(true)
        } else {
          setIsAuthenticated(false)
        }
        setIsLoading(false)
        return
      }

      const data = await response.json()
      if (read !== readCount.current) return

      // SUDARSHAN M3.1: why no figure was read, in a trader's words, never the server's own
      const analyzer = useThemeStore.getState().appMode === 'analyzer'
      const unread = fundsUnread(data, response.status, analyzer)
      if (unread === null) {
        setBrokerExpired(false) // SUDARSHAN D3: logged in again
        setMarginData(data.data)
        setPositions(book)
        setSyncedAt(Date.now())
        setError(null)
      } else {
        if (unread === FUNDS_CLOSED) setMarginData(null) // SUDARSHAN M3.1: it stands alone
        setError(unread)
      }
    } catch (err) {
      if (read === readCount.current) setError(fundsNoAnswer(err)) // SUDARSHAN M3.1
    } finally {
      if (read === readCount.current) setIsLoading(false)
    }
  }, [apiKey])

  useEffect(() => {
    fetchFundsData()
  }, [fetchFundsData])

  // SUDARSHAN: every reason to read the broker's figures again goes through
  // one place (src/sudarshan/books/useBookSync.ts): each order event, the
  // broker's fills, rejections and square-offs (order_update) included, one
  // read per burst and one more once the broker's books have caught up; a
  // Socket.IO reconnect; coming back after 15 s; and every 45 s while a market
  // is open (or not known to be shut), so the base the ticks move from never
  // drifts far. One read at a time, and none while the page is hidden. Three
  // broker reads each time.
  const marketOpenNow = useCallback(() => anyMarketOpen.current(), [])
  // SUDARSHAN D3: not while the session check says prices cannot be read. A login made elsewhere
  // (auto-login, another phone) brings the key back, and the read above runs again for it; a
  // lapse only the funds read noticed is read again here, so the figures come back by themselves.
  useBookSync(fetchFundsData, {
    marketOpen: marketOpenNow,
    books: ['positions'], // SUDARSHAN D27: and when Upstox says that the positions changed
    enabled: access.state === 'ready',
  })

  // Listen for mode changes and refresh data
  useEffect(() => {
    const unsubscribe = onModeChange(() => {
      // Refresh funds data when mode changes
      fetchFundsData()
    })
    return () => unsubscribe()
  }, [fetchFundsData])

  // Check master contract status
  const checkMasterContractStatus = useCallback(async () => {
    try {
      const response = await fetch('/api/master-contract/status', {
        credentials: 'include',
        headers: { Accept: 'application/json' },
      })

      if (response.status === 401) {
        return
      }

      const data = await response.json()
      setMasterContract(data)
    } catch (_err) {
      setMasterContract({ status: 'error', message: 'Failed to check status' })
    }
  }, [])

  const masterContractRef = useRef(masterContract)
  // Updated after each commit, ahead of every effect, rather than during render,
  // which React may throw away before it reaches the screen.
  useInsertionEffect(() => {
    masterContractRef.current = masterContract
  })
  useEffect(() => {
    checkMasterContractStatus()

    // Poll every 5 seconds until successful
    const interval = setInterval(() => {
      if (masterContractRef.current.status === 'success') return // Don't check again
      checkMasterContractStatus()
    }, 5000)

    return () => clearInterval(interval)
  }, [checkMasterContractStatus])

  // If not authenticated, show login prompt
  if (!isAuthenticated) {
    return (
      <div className="mx-auto flex min-h-[50vh] max-w-md flex-col items-center justify-center gap-4 text-center">
        <h1 className="sd-display text-[1.75rem] leading-tight font-bold">Session Expired</h1>
        <p className="text-muted-foreground">Please log in to access the dashboard.</p>
        <Link
          to="/login"
          className="inline-flex min-h-12 items-center justify-center rounded-[0.875rem] bg-primary px-6 text-base font-semibold text-primary-foreground outline-none hover:bg-primary/90 focus-visible:ring-[3px] focus-visible:ring-ring/50"
        >
          Go to Login
        </Link>
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-2.5 md:gap-4">
      <h1 className="sd-display text-[1.75rem] leading-none font-bold md:text-[2rem]">Dashboard</h1>
      {/* SUDARSHAN M3.5, M3.6, M3.2 (D2): the market and expiry chips, and the master contract
          only while it is not ready. M1.11: from here on every card has a guard of its own
          (CardGuard), so that one that breaks takes only itself down. */}
      <CardGuard name="The market's status">
        <StatusRow day={day} contract={masterContract} noPrices={noPrices} />
      </CardGuard>

      <CardGuard key={day} name="The market calendar">
        <MarketCalendarSource onChange={setMarket} />
      </CardGuard>
      {noPrices ? (
        <Lapsed reason={noPrices} />
      ) : (
        <CardGuard name="The index prices">
          <AccessNotice access={access} />
          <IndexStrip apiKey={apiKey} marketOpen={marketOpen} dayFacts={dayFacts} />
        </CardGuard>
      )}
      {/* SUDARSHAN M13.5: TRINETRA's gap bias, 08:45 until its first change after the open. */}
      <CardGuard name="TRINETRA's gap reading">
        <GapBiasCard />
      </CardGuard>

      <div className="grid items-start gap-2.5 md:gap-4 lg:grid-cols-2">
        <div className="flex min-w-0 flex-col gap-2.5 md:gap-4">
          {noPrices ? null : error && !marginData ? (
            <section
              role="alert"
              className="flex flex-col items-start gap-3 rounded-[1.125rem] border border-[color:var(--down)] bg-card px-4 py-3.5 shadow-[var(--shadow-card)]"
            >
              <div className="flex items-start gap-2.5">
                <AlertTriangle
                  aria-hidden="true"
                  className="mt-0.5 size-5 shrink-0 text-[color:var(--down)]"
                />
                <div className="flex flex-col gap-0.5">
                  <h2 className="text-[0.9375rem] font-bold">
                    Funds and P&amp;L could not be loaded
                  </h2>
                  <p className="text-sm text-muted-foreground">{error}</p>
                </div>
              </div>
              <button
                type="button"
                onClick={fetchFundsData}
                className="inline-flex min-h-12 items-center rounded-[0.875rem] border border-input bg-card px-4 text-sm font-semibold outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50"
              >
                Try again
              </button>
            </section>
          ) : (
            <CardGuard name="Your P&L and funds" note={SENT_FIRST} onRetry={fetchFundsData}>
              <PnlCard
                funds={marginData}
                loading={isLoading && !marginData}
                positions={positions}
                syncedAt={syncedAt}
                syncFailed={error !== null}
                onRetry={fetchFundsData}
                marketOpen={marketOpen}
                dayFacts={dayFacts}
                // SUDARSHAN N12.4: the journal's day record is Live only
                dayLine={appMode === 'live'}
                // SUDARSHAN M3.3 (v0.26.0): a position row opens that position's own sheet
                apiKey={apiKey}
              />
            </CardGuard>
          )}
          {/* SUDARSHAN M3.11: the Portfolio card, beside the Holdings card while the owner's
              switch (Display settings) is on; it replaces it a release after his check (P5). */}
          {portfolioCard && (
            <CardGuard name="Portfolio">
              <PortfolioCard marketOpen={marketOpen} />
            </CardGuard>
          )}
          <CardGuard name="Holdings">
            <HoldingsCard apiKey={apiKey} marketOpen={marketOpen} />
          </CardGuard>
          {/* SUDARSHAN M3.8 (D5): the market alerts fired today, live from the alerts push. */}
          <CardGuard name="Today's alerts">
            <AlertsCard />
          </CardGuard>
        </div>

        {/* SUDARSHAN D7: the right-hand column on a wide screen (design 3.1): the screener's
            day, the shortcuts and the System pages, in place of upstream's Quick Access. */}
        <div className="flex min-w-0 flex-col gap-2.5 md:gap-4">
          {/* SUDARSHAN M13.6: TRINETRA's swing readings (nothing while the view is off). */}
          <CardGuard name="TRINETRA's swing reading">
            <SwingCard />
          </CardGuard>
          {/* SUDARSHAN D24: what FIIs and DIIs did, and the way to what moves NIFTY. */}
          <CardGuard name="Market today">
            <MarketCard ready={access.state === 'ready'} />
          </CardGuard>
          {/* SUDARSHAN M9 UI8: the screener's day, live from its run pushes. */}
          <CardGuard name="Screener">
            <ScreenerCard marketOpen={marketOpen} />
          </CardGuard>
          <CardGuard name="Shortcuts">
            <Shortcuts />
          </CardGuard>
          <CardGuard name="System">
            <SystemList contract={masterContract} />
          </CardGuard>
        </div>
      </div>
    </div>
  )
}
