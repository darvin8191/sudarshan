// components/trading/QuoteHeader.tsx
// Real-time quote header display for PlaceOrderDialog

import type { ReactNode } from 'react'
import { Badge } from '@/components/ui/badge'
import { RULE_LINE as RULE } from '@/lib/classes'
import { cn } from '@/lib/utils'
import { groupedNumber } from '@/sudarshan/dashboard/format'

export interface QuoteHeaderProps {
  /** The instrument, shown before its exchange tag when given. */
  symbol?: string
  exchange: string
  ltp?: number
  prevClose?: number
  change?: number
  changePercent?: number
  bidPrice?: number
  askPrice?: number
  bidSize?: number
  askSize?: number
  isLoading?: boolean
  /**
   * The sign of the currency the last price is quoted in. A phone prints it
   * quiet before the figure, as the dock prints money; the desk shows the
   * figure alone.
   */
  currency?: string
  /** SUDARSHAN (E47): how live the price is, beside the exchange: no row of its own. */
  status?: ReactNode
}

// M20.3 (v0.16.0 phone review L3): the sizes are grouped the way Display settings ask, as the
// line beside Place is, not in the phone's own locale.
const SIZES = groupedNumber()

/** A field label in the dense terminal forms. */
const MICRO =
  'shrink-0 text-xs font-medium leading-4 tracking-[0.06em] whitespace-nowrap text-text-3 uppercase font-stretch-[90%]'

/**
 * One side of the touch: its best price and the size resting there. SUDARSHAN (v0.17.0 phone
 * review L5): on a phone a side keeps its label, price and size together.
 */
function QuoteSide({
  side,
  label,
  price,
  size,
  tone,
}: {
  side: 'bid' | 'ask'
  label: string
  price?: number
  size?: number
  tone: string
}) {
  // A side with no price yet reads quiet, not in the side's colour.
  const known = price !== undefined && price > 0
  return (
    <div
      data-quote-side={side}
      className={cn(
        'flex min-h-9 min-w-0 flex-1 items-center justify-between gap-2 px-3 whitespace-nowrap max-md:min-h-6 max-md:flex-none max-md:px-0',
        side === 'ask' && 'max-md:ml-auto'
      )}
    >
      <span className={MICRO}>{label}</span>
      <span className="flex min-w-0 items-baseline gap-2">
        <span
          className={cn(
            'font-mono text-sm font-medium whitespace-nowrap tabular-nums',
            known ? tone : 'text-text-3'
          )}
        >
          {known ? price.toFixed(2) : '--'}
        </span>
        {size !== undefined && size > 0 && (
          <span className="font-mono text-xs whitespace-nowrap text-text-3 tabular-nums">
            x{SIZES.format(size)}
          </span>
        )}
      </span>
    </div>
  )
}

export function QuoteHeader({
  symbol,
  exchange,
  ltp,
  prevClose,
  change,
  changePercent,
  bidPrice,
  askPrice,
  bidSize,
  askSize,
  isLoading,
  currency,
  status,
}: QuoteHeaderProps) {
  // Calculate change from prevClose if not provided
  const displayChange = change ?? (ltp && prevClose ? ltp - prevClose : undefined)
  const displayChangePercent =
    changePercent ?? (displayChange && prevClose ? (displayChange / prevClose) * 100 : undefined)

  const isPositive = displayChange !== undefined && displayChange >= 0

  if (isLoading) {
    return (
      // SUDARSHAN M1.21 (T4): a still placeholder while the quote loads, never a pulse.
      <div
        className={cn(
          'flex h-[101px] flex-col justify-center gap-3 rounded-md border p-3 max-md:h-[61px] max-md:gap-2 max-md:border-0 max-md:p-0',
          RULE
        )}
      >
        <div className="h-4 w-24 rounded-sm bg-raised" />
        <div className="h-6 w-32 rounded-sm bg-raised" />
      </div>
    )
  }

  // On a phone the quote is two bare rows under the sheet's title, which
  // already names the instrument: the exchange with the last price and its
  // change on one line, a hairline, then the bid and the ask. The desk keeps
  // the framed card with the instrument in it.
  // SUDARSHAN M20.2 (v0.16.0 phone review H2): with Larger text both rows ran past the ticket's
  // edge at 320 px, so each wraps instead of being cut: the change under the price, and the ask
  // under the bid, two lines at most.
  return (
    <div
      className={cn(
        'flex min-w-0 flex-col overflow-hidden rounded-md border max-md:rounded-none max-md:border-0',
        RULE
      )}
    >
      {/* Instrument and last price */}
      <div className="flex min-h-16 items-center justify-between gap-3 px-3 max-md:min-h-8 max-md:flex-wrap max-md:gap-x-2 max-md:gap-y-1 max-md:px-0">
        <div className="flex min-w-0 items-center gap-2">
          {symbol && (
            <span className="truncate font-mono text-sm font-medium text-foreground max-md:hidden">
              {symbol}
            </span>
          )}
          <Badge variant="secondary" className="font-mono">
            {exchange}
          </Badge>
          {status}
        </div>
        <div className="flex shrink-0 flex-col items-end max-md:ml-auto max-md:shrink max-md:flex-row max-md:flex-wrap max-md:items-baseline max-md:justify-end max-md:gap-x-2">
          <span className="flex items-baseline gap-0.5">
            {currency && ltp !== undefined && (
              <span className="text-sm text-text-3 md:hidden">{currency}</span>
            )}
            <span
              className={cn(
                'font-mono text-2xl leading-8 font-medium whitespace-nowrap tabular-nums max-md:text-lg',
                ltp !== undefined ? 'text-foreground' : 'text-text-3'
              )}
            >
              {ltp !== undefined ? ltp.toFixed(2) : '--'}
            </span>
          </span>
          {displayChange !== undefined && (
            <span
              className={cn(
                'font-mono text-xs leading-4 font-medium whitespace-nowrap tabular-nums',
                isPositive ? 'text-profit' : 'text-loss'
              )}
            >
              {/* SUDARSHAN: a true minus sign, as every SUDARSHAN figure writes a fall. */}
              {isPositive ? '+' : '\u2212'}
              {Math.abs(displayChange).toFixed(2)}
              {displayChangePercent !== undefined && (
                <span className="ml-1">
                  ({isPositive ? '+' : '\u2212'}
                  {Math.abs(displayChangePercent).toFixed(2)}%)
                </span>
              )}
            </span>
          )}
        </div>
      </div>

      {/* Bid and ask: the bid on the buy side's blue, the ask on the sell side's orange */}
      <div className={cn('flex border-t max-md:flex-wrap max-md:gap-x-3 max-md:pt-1', RULE)}>
        <QuoteSide side="bid" label="Bid:" price={bidPrice} size={bidSize} tone="text-buy" />
        <div aria-hidden="true" className={cn('w-0 self-stretch border-l max-md:hidden', RULE)} />
        <QuoteSide side="ask" label="Ask:" price={askPrice} size={askSize} tone="text-sell" />
      </div>
    </div>
  )
}
