/**
 * What an index chart offers where a traded instrument has Buy and Sell (M4.15, M11.1, N15.2). An
 * index is quoted, not traded, so no dead Buy or Sell is drawn: an index with options here gets
 * its option chain and the chart of its nearest future, each a 48 dp link, and the strip's chips
 * above open a strike's own sheet with Buy and Sell. Any other index says it is not traded.
 *
 * The future comes from the listing the strip and the option chain read (expiries and names, not
 * market data; one read, shared with them). Until it answers, or where it names no future, the
 * option chain is offered alone.
 */
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { cn } from '@/lib/utils'
import { useIstDay } from '@/sudarshan/dashboard/MarketCalendar'
import { readListing } from '@/sudarshan/options/api'
import { expiryDay, optionsPath } from '@/sudarshan/options/words'
import { stripChain } from './atmStrip'
import { chartPath } from './prefs'

const LINK =
  'inline-flex min-h-12 items-center justify-center rounded-xl border border-[color:var(--border-strong)] bg-card px-2 text-center text-sm leading-tight font-semibold text-primary hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring'

export function IndexActions({
  symbol,
  exchange,
  enabled,
}: {
  symbol: string
  exchange: string
  /** Prices can be read (the login is good). */
  enabled: boolean
}) {
  const chain = stripChain(symbol, exchange)
  const day = useIstDay()
  const listed = useQuery({
    queryKey: ['sd-options-listing', chain?.exchange, chain?.underlying, day],
    queryFn: ({ signal }) => readListing(chain?.exchange ?? '', chain?.underlying ?? '', signal),
    enabled: enabled && chain !== null,
    staleTime: 60_000,
    retry: false,
  })
  if (chain === null)
    return (
      <p
        data-index-actions="none"
        className="flex min-h-12 items-center justify-center text-sm font-medium text-muted-foreground"
      >
        An index is not traded.
      </p>
    )
  const future = listed.data?.listing?.future ?? null
  return (
    <nav
      aria-label={`Trade ${chain.underlying} through`}
      data-index-actions="links"
      className="grid grid-cols-2 gap-2"
    >
      <Link
        to={optionsPath(chain.exchange, chain.underlying)}
        aria-label={`${chain.underlying} option chain`}
        className={cn(LINK, !future && 'col-span-2')}
      >
        Option chain
      </Link>
      {future && (
        <Link
          to={chartPath(future.symbol, future.exchange)}
          aria-label={`${chain.underlying} future, ${expiryDay(future.expiry)}: its chart`}
          className={LINK}
        >
          Future · {expiryDay(future.expiry)}
        </Link>
      )}
    </nav>
  )
}
