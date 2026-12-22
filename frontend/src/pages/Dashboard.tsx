<<<<<<< ours
import { AlertTriangle } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
||||||| base
import { BarChart3, BookOpen, FileText, GraduationCap, Search, Zap } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
=======
import {
  ArrowRight,
  BarChart3,
  BookOpen,
  ChevronRight,
  CircleAlert,
  ExternalLink,
  FileText,
  GraduationCap,
  Search,
  Zap,
} from 'lucide-react'
import { type ReactNode, useCallback, useEffect, useInsertionEffect, useRef, useState } from 'react'
>>>>>>> theirs
import { Link } from 'react-router'
<<<<<<< ours
import { tradingApi } from '@/api/trading'
import { onModeChange, useThemeStore } from '@/stores/themeStore'
import { AccessNotice } from '@/sudarshan/AccessNotice'
import { usePriceAccess } from '@/sudarshan/access'
import { useBookSync } from '@/sudarshan/books/useBookSync'
import { AlertsCard } from '@/sudarshan/dashboard/AlertsCard' // SUDARSHAN D5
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
import { type DashboardFunds, PnlCard } from '@/sudarshan/dashboard/PnlCard'
import { PortfolioCard } from '@/sudarshan/dashboard/PortfolioCard'
import { usePortfolioCard } from '@/sudarshan/dashboard/portfolioCard'
import { ScreenerCard } from '@/sudarshan/dashboard/ScreenerCard'
import { Shortcuts } from '@/sudarshan/dashboard/Shortcuts' // SUDARSHAN D7
import { StatusRow, useDayFactsShared } from '@/sudarshan/dashboard/StatusRow' // SUDARSHAN D2
import { SystemList } from '@/sudarshan/dashboard/SystemList' // SUDARSHAN D7
import { GapBiasCard, SwingCard } from '@/sudarshan/signals' // SUDARSHAN M13.5, M13.6
||||||| base
import { Badge } from '@/components/ui/badge'
import { Card, CardContent } from '@/components/ui/card'
import { useOrderEventRefresh } from '@/hooks/useOrderEventRefresh'
import { cn } from '@/lib/utils'
import { onModeChange } from '@/stores/themeStore'

interface MarginData {
  availablecash: string
  collateral: string
  m2munrealized: string
  m2mrealized: string
  utiliseddebits: string
}
=======
import { BookBand, StatCell, StatStrip } from '@/components/books-a/BookParts'
import { MISSING, RULE } from '@/components/books-a/bookStyles'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import { useOrderEventRefresh } from '@/hooks/useOrderEventRefresh'
import { LG_UP_QUERY } from '@/lib/breakpoints'
import { cn } from '@/lib/utils'
import { onModeChange } from '@/stores/themeStore'

interface MarginData {
  availablecash: string
  collateral: string
  m2munrealized: string
  m2mrealized: string
  utiliseddebits: string
}
>>>>>>> theirs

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
<<<<<<< ours
||||||| base

  return isNegative ? `-${formatted}` : formatted
}

// Get color class based on P&L value
function getPnLColor(value: string | number): string {
  const num = typeof value === 'string' ? parseFloat(value) : value
  if (num > 0) return 'text-green-600 dark:text-green-400'
  if (num < 0) return 'text-red-600 dark:text-red-400'
  return 'text-foreground'
}

function getPnLBadgeVariant(value: string | number): 'default' | 'destructive' | 'secondary' {
  const num = typeof value === 'string' ? parseFloat(value) : value
  if (num > 0) return 'default'
  if (num < 0) return 'destructive'
  return 'secondary'
=======

  return isNegative ? `-${formatted}` : formatted
}

// The tone of a P&L figure: profit above zero, loss below, ink at zero.
function getPnLColor(value: string | number): string {
  const num = typeof value === 'string' ? parseFloat(value) : value
  if (num > 0) return 'text-profit'
  if (num < 0) return 'text-loss'
  return 'text-foreground'
}

// From 1024 the funds sit in one row.
const WIDE = LG_UP_QUERY

/** A Quick Access tile: a grid cell from 768 up, a 56-high row on a phone. */
function QuickAccessTile({
  card,
}: {
  card: {
    href: string
    label: string
    description: string
    icon: typeof Search
    external?: boolean
  }
}) {
  const className = cn(
    'group relative flex min-h-14 items-center gap-3 border-b border-line px-3 py-2 transition-colors duration-120 hover:bg-raised focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring motion-reduce:transition-none',
    'md:min-h-34 md:flex-col md:items-start md:justify-start md:border-r md:p-3 xl:p-4',
    // The tile grid's lines dash in Analyzer from 768; on a phone the tiles
    // are list rows, whose lines stay solid.
    'md:[--tw-border-style:var(--rule-style)]'
  )
  const content = (
    <>
      <span className="bg-raised flex size-10 shrink-0 items-center justify-center rounded-md border border-line md:size-9">
        <card.icon aria-hidden="true" className="text-text-2 size-5 md:size-4" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-0.5 md:mt-1">
        <h3 className="text-foreground text-sm leading-5 font-medium md:font-semibold">
          {card.label}
        </h3>
        <p className="text-text-2 text-xs leading-4 md:text-sm md:leading-5">{card.description}</p>
      </div>
      {card.external ? (
        <ExternalLink
          aria-hidden="true"
          className="text-text-3 size-4 shrink-0 md:absolute md:top-3 md:right-3 xl:top-4 xl:right-4"
        />
      ) : (
        <>
          <ChevronRight aria-hidden="true" className="text-text-3 size-4 shrink-0 md:hidden" />
          <ArrowRight
            aria-hidden="true"
            className="text-text-3 absolute top-3 right-3 hidden size-4 md:block xl:top-4 xl:right-4"
          />
        </>
      )}
    </>
  )

  if (card.external) {
    return (
      <a href={card.href} target="_blank" rel="noopener noreferrer" className={className}>
        {content}
      </a>
    )
  }
  return (
    <Link to={card.href} className={className}>
      {content}
    </Link>
  )
}

/** The expired states replace the page: a centred title, one sentence and the way back. */
function ExpiredNotice({
  title,
  message,
  action,
}: {
  title: string
  message: string
  action: ReactNode
}) {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center gap-3 px-3 text-center">
      <h1 className="text-foreground text-lg leading-7 font-semibold md:text-xl">{title}</h1>
      <p className="text-text-2 max-w-md text-sm leading-5">{message}</p>
      <div className="mt-1 flex w-full justify-center max-md:[&>*]:w-full">{action}</div>
    </div>
  )
>>>>>>> theirs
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
<<<<<<< ours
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
||||||| base
=======
  const wide = useMediaQuery(WIDE)
>>>>>>> theirs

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

      if (data.status === 'success' && data.data) {
        setBrokerExpired(false) // SUDARSHAN D3: logged in again
        setMarginData(data.data)
        setPositions(book)
        setSyncedAt(Date.now())
        setError(null)
      } else {
        setError(data.message || 'Failed to fetch margin data')
      }
    } catch (_err) {
      if (read === readCount.current) setError('Failed to fetch margin data')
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
  useBookSync(fetchFundsData, { marketOpen: marketOpenNow, enabled: access.state === 'ready' })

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

<<<<<<< ours
||||||| base
  // Master Contract LED color
  const getMasterContractLedColor = () => {
    switch (masterContract.status) {
      case 'success':
        return 'bg-green-500'
      case 'downloading':
        return 'bg-yellow-500 animate-pulse'
      case 'error':
        return 'bg-red-500'
      default:
        return 'bg-gray-400 animate-pulse'
    }
  }

  const getMasterContractStatusText = () => {
    switch (masterContract.status) {
      case 'success':
        return masterContract.total_symbols
          ? `Ready (${masterContract.total_symbols} symbols)`
          : 'Ready'
      case 'downloading':
        return 'Downloading...'
      case 'error':
        return 'Error'
      default:
        return 'Checking...'
    }
  }

  const getMasterContractTextColor = () => {
    switch (masterContract.status) {
      case 'success':
        return 'text-green-600 dark:text-green-400'
      case 'downloading':
        return 'text-yellow-600 dark:text-yellow-400'
      case 'error':
        return 'text-red-600 dark:text-red-400'
      default:
        return 'text-muted-foreground'
    }
  }

  const quickAccessCards = [
    {
      href: '/search',
      label: 'OpenAlgo Symbols',
      description: 'Universal symbology across brokers',
      icon: Search,
      gradient: 'from-primary/10 to-primary/5 hover:from-primary/20 hover:to-primary/10',
      iconBg: 'bg-primary/20',
      iconColor: 'text-primary',
      borderColor: 'border-primary/20 hover:border-primary/40',
    },
    {
      href: '/logs',
      label: 'Live Logs',
      description: 'Real-time trading activity logs',
      icon: FileText,
      gradient:
        'from-violet-500/10 to-violet-500/5 hover:from-violet-500/20 hover:to-violet-500/10',
      iconBg: 'bg-violet-500/20',
      iconColor: 'text-violet-500',
      borderColor: 'border-violet-500/20 hover:border-violet-500/40',
    },
    {
      href: 'https://docs.openalgo.in',
      label: 'Documentation',
      description: 'Tutorials, API docs & features',
      icon: BookOpen,
      gradient: 'from-cyan-500/10 to-cyan-500/5 hover:from-cyan-500/20 hover:to-cyan-500/10',
      iconBg: 'bg-cyan-500/20',
      iconColor: 'text-cyan-500',
      borderColor: 'border-cyan-500/20 hover:border-cyan-500/40',
      external: true,
    },
    {
      href: '/pnl-tracker',
      label: 'P&L Tracker',
      description: 'Live intraday MTM tracker',
      icon: BarChart3,
      gradient: 'from-green-500/10 to-green-500/5 hover:from-green-500/20 hover:to-green-500/10',
      iconBg: 'bg-green-500/20',
      iconColor: 'text-green-500',
      borderColor: 'border-green-500/20 hover:border-green-500/40',
    },
    {
      href: 'https://www.openalgo.in/learn',
      label: 'OpenVarsity',
      description: 'Learn algo trading with OpenAlgo',
      icon: GraduationCap,
      gradient: 'from-blue-500/10 to-blue-500/5 hover:from-blue-500/20 hover:to-blue-500/10',
      iconBg: 'bg-blue-500/20',
      iconColor: 'text-blue-500',
      borderColor: 'border-blue-500/20 hover:border-blue-500/40',
      external: true,
    },
    {
      href: '/logs/latency',
      label: 'Latency Monitor',
      description: 'Monitor order & API latency',
      icon: Zap,
      gradient:
        'from-orange-500/10 to-orange-500/5 hover:from-orange-500/20 hover:to-orange-500/10',
      iconBg: 'bg-orange-500/20',
      iconColor: 'text-orange-500',
      borderColor: 'border-orange-500/20 hover:border-orange-500/40',
    },
  ]

  // Broker token expired but the app session is fine: send the user to the
  // broker reconnect flow, not /login (which would bounce back) — #1400.
  if (brokerExpired) {
    return (
      <div className="flex flex-col items-center justify-center min-h-[50vh] space-y-4">
        <h1 className="text-2xl font-bold">Broker Session Expired</h1>
        <p className="text-muted-foreground">
          Your broker token has expired (brokers roll tokens daily). Reconnect to continue trading.
        </p>
        <Link
          to="/broker"
          className="inline-flex items-center rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:bg-primary/90"
        >
          Reconnect Broker
        </Link>
      </div>
    )
  }

=======
  // Master Contract LED: the dot carries the state's tone, the word stays in ink.
  const getMasterContractLedColor = () => {
    switch (masterContract.status) {
      case 'success':
        return 'bg-profit'
      case 'downloading':
        return 'bg-warning motion-safe:animate-pulse'
      case 'error':
        return 'bg-loss'
      default:
        return 'bg-text-3 motion-safe:animate-pulse'
    }
  }

  const getMasterContractStatusText = () => {
    switch (masterContract.status) {
      case 'success':
        return masterContract.total_symbols
          ? `Ready (${masterContract.total_symbols} symbols)`
          : 'Ready'
      case 'downloading':
        return 'Downloading...'
      case 'error':
        return 'Error'
      default:
        return 'Checking...'
    }
  }

  const quickAccessCards = [
    {
      href: '/search',
      label: 'OpenAlgo Symbols',
      description: 'Universal symbology across brokers',
      icon: Search,
    },
    {
      href: '/logs',
      label: 'Live Logs',
      description: 'Real-time trading activity logs',
      icon: FileText,
    },
    {
      href: 'https://docs.openalgo.in',
      label: 'Documentation',
      description: 'Tutorials, API docs & features',
      icon: BookOpen,
      external: true,
    },
    {
      href: '/pnl-tracker',
      label: 'P&L Tracker',
      description: 'Live intraday MTM tracker',
      icon: BarChart3,
    },
    {
      href: 'https://www.openalgo.in/learn',
      label: 'OpenVarsity',
      description: 'Learn algo trading with OpenAlgo',
      icon: GraduationCap,
      external: true,
    },
    {
      href: '/logs/latency',
      label: 'Latency Monitor',
      description: 'Monitor order & API latency',
      icon: Zap,
    },
  ]

  // Broker token expired but the app session is fine: send the user to the
  // broker reconnect flow, not /login (which would bounce back) — #1400.
  if (brokerExpired) {
    return (
      <ExpiredNotice
        title="Broker Session Expired"
        message="Your broker token has expired (brokers roll tokens daily). Reconnect to continue trading."
        action={
          <Button asChild className="max-md:h-11">
            <Link to="/broker">Reconnect Broker</Link>
          </Button>
        }
      />
    )
  }

>>>>>>> theirs
  // If not authenticated, show login prompt
  if (!isAuthenticated) {
    return (
<<<<<<< ours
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
||||||| base
      <div className="flex flex-col items-center justify-center min-h-[50vh] space-y-4">
        <h1 className="text-2xl font-bold">Session Expired</h1>
        <p className="text-muted-foreground">Please log in to access the dashboard.</p>
        <Link to="/login" className="text-primary hover:underline">
          Go to Login
        </Link>
      </div>
=======
      <ExpiredNotice
        title="Session Expired"
        message="Please log in to access the dashboard."
        action={
          <Button asChild variant="link" className="w-auto max-md:h-11">
            <Link to="/login">Go to Login</Link>
          </Button>
        }
      />
>>>>>>> theirs
    )
  }

  // A skeleton while the funds load, the missing dash for a figure that did not
  // arrive (formatIndianNumber would read it as 0.00), or the figure as sent.
  const fund = (value: string | undefined): ReactNode => {
    if (isLoading) return <Skeleton aria-hidden="true" className="my-1.5 h-6 w-24" />
    if (!marginData || value == null || value === '') return MISSING
    return formatIndianNumber(value)
  }

  const balance = (
    <StatCell
      key="balance"
      label="Available Balance"
      value={fund(marginData?.availablecash)}
      caption="Cash Balance"
      size="hero"
      className="col-span-2 lg:col-span-1"
    />
  )
  const collateral = (
    <StatCell
      key="collateral"
      label="Collateral"
      value={fund(marginData?.collateral)}
      caption="Total Collateral"
      size="pair-lead"
      className="md:col-span-3 lg:col-span-1"
    />
  )
  const unrealized = (
    <StatCell
      key="unrealized"
      label="Unrealized P&L"
      value={fund(marginData?.m2munrealized)}
      caption="Mark to Market"
      size="pair-lead"
      tone={marginData ? getPnLColor(marginData.m2munrealized) : undefined}
      className="md:col-span-2 lg:col-span-1"
    />
  )
  const realized = (
    <StatCell
      key="realized"
      label="Realized P&L"
      value={fund(marginData?.m2mrealized)}
      caption="Booked P&L"
      size="pair-lead"
      tone={marginData ? getPnLColor(marginData.m2mrealized) : undefined}
      className="md:col-span-2 lg:col-span-1"
    />
  )
  const utilised = (
    <StatCell
      key="utilised"
      label="Utilised Margin"
      value={fund(marginData?.utiliseddebits)}
      caption="Used Margin"
      size="pair-lead"
      className="md:col-span-3 lg:col-span-1"
    />
  )
  // From 1024 the five figures sit in one row, balance first. Below
  // that the money P&L reads first: Available Balance across the top, then
  // the P&L pair, then Collateral and Utilised Margin. The order is the
  // document's, not a CSS reorder, so a screen reader and the keyboard follow
  // what is drawn.
  const funds = wide
    ? [balance, collateral, unrealized, realized, utilised]
    : [balance, unrealized, realized, collateral, utilised]

  return (
<<<<<<< ours
    <div className="flex flex-col gap-2.5 md:gap-4">
      <h1 className="sd-display text-[1.75rem] leading-none font-bold md:text-[2rem]">Dashboard</h1>
      {/* SUDARSHAN M3.5, M3.6, M3.2 (D2): the market and expiry chips, and the master contract
          only while it is not ready. */}
      <StatusRow day={day} contract={masterContract} noPrices={noPrices} />

      <MarketCalendarSource key={day} onChange={setMarket} />
      {noPrices ? (
        <Lapsed reason={noPrices} />
      ) : (
        <>
          <AccessNotice access={access} />
          <IndexStrip apiKey={apiKey} marketOpen={marketOpen} dayFacts={dayFacts} />
        </>
||||||| base
    <div className="space-y-6 md:space-y-12">
      {/* Dashboard Header */}
      <div className="flex flex-col lg:flex-row lg:items-start gap-4">
        <div className="flex-1">
          <h1 className="text-2xl md:text-3xl font-bold">Trading Dashboard</h1>
          <p className="text-muted-foreground mt-1 md:mt-2 text-sm md:text-base">
            Overview of your trading account and market positions
          </p>
        </div>
        {/* Master Contract Status Indicator */}
        <div className="flex items-center gap-2 md:gap-3 bg-muted rounded-lg px-3 md:px-4 py-2 md:py-3 w-fit lg:ml-auto lg:self-start">
          <span className="text-xs md:text-sm font-medium whitespace-nowrap">Master Contract:</span>
          <div className="flex items-center gap-2">
            <div
              className={cn('w-2.5 h-2.5 md:w-3 md:h-3 rounded-full', getMasterContractLedColor())}
            />
            <span
              className={cn('text-xs md:text-sm', getMasterContractTextColor())}
              title={masterContract.message}
            >
              {getMasterContractStatusText()}
            </span>
          </div>
        </div>
      </div>

      {/* Stats Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-3 lg:grid-cols-5 gap-4 md:gap-6">
        {/* Available Balance */}
        <Card>
          <CardContent className="pt-6">
            <div className="space-y-1">
              <p className="text-sm text-muted-foreground">Available Balance</p>
              <p className="text-2xl font-bold text-primary">
                {isLoading
                  ? '...'
                  : marginData
                    ? formatIndianNumber(marginData.availablecash)
                    : '0.00'}
              </p>
              <Badge variant="secondary" className="mt-2">
                Cash Balance
              </Badge>
            </div>
          </CardContent>
        </Card>

        {/* Collateral */}
        <Card>
          <CardContent className="pt-6">
            <div className="space-y-1">
              <p className="text-sm text-muted-foreground">Collateral</p>
              <p className="text-2xl font-bold text-violet-500 dark:text-violet-400">
                {isLoading
                  ? '...'
                  : marginData
                    ? formatIndianNumber(marginData.collateral)
                    : '0.00'}
              </p>
              <Badge variant="secondary" className="mt-2">
                Total Collateral
              </Badge>
            </div>
          </CardContent>
        </Card>

        {/* Unrealized P&L */}
        <Card>
          <CardContent className="pt-6">
            <div className="space-y-1">
              <p className="text-sm text-muted-foreground">Unrealized P&L</p>
              <p
                className={cn(
                  'text-2xl font-bold',
                  marginData ? getPnLColor(marginData.m2munrealized) : ''
                )}
              >
                {isLoading
                  ? '...'
                  : marginData
                    ? formatIndianNumber(marginData.m2munrealized)
                    : '0.00'}
              </p>
              <Badge
                variant={marginData ? getPnLBadgeVariant(marginData.m2munrealized) : 'secondary'}
                className="mt-2"
              >
                Mark to Market
              </Badge>
            </div>
          </CardContent>
        </Card>

        {/* Realized P&L */}
        <Card>
          <CardContent className="pt-6">
            <div className="space-y-1">
              <p className="text-sm text-muted-foreground">Realized P&L</p>
              <p
                className={cn(
                  'text-2xl font-bold',
                  marginData ? getPnLColor(marginData.m2mrealized) : ''
                )}
              >
                {isLoading
                  ? '...'
                  : marginData
                    ? formatIndianNumber(marginData.m2mrealized)
                    : '0.00'}
              </p>
              <Badge
                variant={marginData ? getPnLBadgeVariant(marginData.m2mrealized) : 'secondary'}
                className="mt-2"
              >
                Booked P&L
              </Badge>
            </div>
          </CardContent>
        </Card>

        {/* Utilised Margin */}
        <Card>
          <CardContent className="pt-6">
            <div className="space-y-1">
              <p className="text-sm text-muted-foreground">Utilised Margin</p>
              <p className="text-2xl font-bold text-cyan-500 dark:text-cyan-400">
                {isLoading
                  ? '...'
                  : marginData
                    ? formatIndianNumber(marginData.utiliseddebits)
                    : '0.00'}
              </p>
              <Badge
                variant="outline"
                className="mt-2 border-cyan-500/50 text-cyan-600 dark:text-cyan-400"
              >
                Used Margin
              </Badge>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Error Alert */}
      {error && (
        <Card className="border-destructive bg-destructive/5">
          <CardContent className="pt-6">
            <p className="text-destructive text-sm">{error}</p>
          </CardContent>
        </Card>
=======
    <div data-page-flush className="flex min-w-0 flex-col">
      <BookBand
        title="Trading Dashboard"
        description="Overview of your trading account and market positions"
        actionsClassName="max-md:ml-0 max-md:shrink"
        actions={
          // Master Contract readiness: the gate for the whole session.
          <div className="bg-raised flex h-9 min-w-0 items-center gap-2 rounded-md border border-line px-3 text-sm leading-5 md:h-8">
            <span className="text-text-2 whitespace-nowrap">Master Contract:</span>
            <span
              aria-hidden="true"
              className={cn('size-2 shrink-0 rounded-full', getMasterContractLedColor())}
            />
            <span className="text-foreground truncate" title={masterContract.message}>
              {getMasterContractStatusText()}
            </span>
          </div>
        }
      />

      {/* Funds: one strip on hairlines. */}
      <StatStrip className="grid-cols-2 md:grid-cols-6 lg:grid-cols-5">{funds}</StatStrip>

      {/* Error Alert */}
      {error && (
        <div className={cn('bg-surface border-b border-line px-3 py-3 xl:px-4', RULE)}>
          <Alert variant="destructive">
            <CircleAlert />
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        </div>
>>>>>>> theirs
      )}
<<<<<<< ours
      {/* SUDARSHAN M13.5: TRINETRA's gap bias, 08:45 until its first change after the open. */}
      <GapBiasCard />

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
            />
          )}
          {/* SUDARSHAN M3.11: the Portfolio card, beside the Holdings card while the owner's
              switch (Display settings) is on; it replaces it a release after his check (P5). */}
          {portfolioCard && <PortfolioCard marketOpen={marketOpen} />}
          <HoldingsCard apiKey={apiKey} marketOpen={marketOpen} />
          {/* SUDARSHAN M3.8 (D5): the market alerts fired today, live from the alerts push. */}
          <AlertsCard />
        </div>

        {/* SUDARSHAN D7: the right-hand column on a wide screen (design 3.1): the screener's
            day, the shortcuts and the System pages, in place of upstream's Quick Access. */}
        <div className="flex min-w-0 flex-col gap-2.5 md:gap-4">
          {/* SUDARSHAN M13.6: TRINETRA's swing readings (nothing while the view is off). */}
          <SwingCard />
          {/* SUDARSHAN M9 UI8: the screener's day, live from its run pushes. */}
          <ScreenerCard marketOpen={marketOpen} />
          <Shortcuts />
          <SystemList contract={masterContract} />
||||||| base

      {/* Quick Access Tools */}
      <div>
        <h2 className="text-xl md:text-2xl font-semibold mb-4 md:mb-6">Quick Access</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 md:gap-5">
          {quickAccessCards.map((card) => {
            const cardClasses = cn(
              'block rounded-lg border transition-all duration-300 hover:shadow-lg',
              `bg-gradient-to-br ${card.gradient}`,
              card.borderColor
            )

            const cardContent = (
              <div className="p-4 md:p-5">
                <div className="flex items-start gap-3 md:gap-4">
                  <div className={cn('p-2.5 md:p-3 rounded-lg flex-shrink-0', card.iconBg)}>
                    <card.icon className={cn('h-5 w-5 md:h-6 md:w-6', card.iconColor)} />
                  </div>
                  <div className="flex-1 min-w-0">
                    <h3 className="font-semibold mb-1 text-base md:text-lg">{card.label}</h3>
                    <p className="text-sm text-muted-foreground">{card.description}</p>
                  </div>
                </div>
              </div>
            )

            if (card.external) {
              return (
                <a
                  key={card.href}
                  href={card.href}
                  target="_blank"
                  rel="noopener noreferrer"
                  className={cardClasses}
                >
                  {cardContent}
                </a>
              )
            }

            return (
              <Link key={card.href} to={card.href} className={cardClasses}>
                {cardContent}
              </Link>
            )
          })}
=======

      {/* Quick Access Tools */}
      <section aria-labelledby="quick-access-heading" className="bg-surface">
        <h2
          id="quick-access-heading"
          className={cn(
            'text-foreground flex min-h-10 items-center border-b border-line px-3 text-sm leading-5 font-semibold max-md:min-h-11 max-md:text-base xl:px-4',
            RULE
          )}
        >
          Quick Access
        </h2>
        <div className="overflow-hidden">
          <div className="-mr-px grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3">
            {quickAccessCards.map((card) => (
              <QuickAccessTile key={card.href} card={card} />
            ))}
          </div>
>>>>>>> theirs
        </div>
      </section>
    </div>
  )
}
