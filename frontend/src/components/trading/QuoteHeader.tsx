// components/trading/QuoteHeader.tsx
// Real-time quote header display for PlaceOrderDialog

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
}

<<<<<<< ours
// SUDARSHAN (v0.13.0 review M2): the D tokens, light only. The exchange is a word in a quiet
// outline (it was one of seven pale tints); the change takes --up / --down with its sign; the
// bid is on the buy side and the ask on the sell side, each beside its word.
const EXCHANGE_BADGE =
  'border-[color:var(--border-strong)] bg-transparent text-[color:var(--text-secondary)]'
// M20.3 (v0.16.0 phone review L3): the sizes are grouped the way Display settings ask, as the
// line beside Place is, not in the phone's own locale.
const SIZES = groupedNumber()
||||||| base
// Exchange badge colors
function getExchangeBadgeClass(exchange: string): string {
  switch (exchange) {
    case 'NFO':
      return 'bg-purple-500/20 text-purple-400 border-purple-500/30'
    case 'BFO':
      return 'bg-amber-500/20 text-amber-400 border-amber-500/30'
    case 'NSE':
      return 'bg-blue-500/20 text-blue-400 border-blue-500/30'
    case 'BSE':
      return 'bg-pink-500/20 text-pink-400 border-pink-500/30'
    case 'MCX':
      return 'bg-orange-500/20 text-orange-400 border-orange-500/30'
    case 'CDS':
      return 'bg-cyan-500/20 text-cyan-400 border-cyan-500/30'
    case 'BCD':
      return 'bg-rose-500/20 text-rose-400 border-rose-500/30'
    default:
      return 'bg-gray-500/20 text-gray-400 border-gray-500/30'
  }
}
=======
/** A field label in the dense terminal forms. */
const MICRO =
  'shrink-0 text-xs font-medium leading-4 tracking-[0.06em] whitespace-nowrap text-text-3 uppercase font-stretch-[90%]'

/** One side of the touch: its best price and the size resting there. */
function QuoteSide({
  label,
  price,
  size,
  tone,
  edge,
}: {
  label: string
  price?: number
  size?: number
  tone: string
  /** The side of the row this half stands against, which a phone packs it to. */
  edge: 'start' | 'end'
}) {
  // A side with no price yet reads quiet, not in the side's colour.
  const known = price !== undefined && price > 0
  return (
    <div
      className={cn(
        'flex h-9 min-w-0 flex-1 items-center justify-between gap-2 px-3 max-md:h-7 max-md:px-0',
        edge === 'start' ? 'max-md:justify-start' : 'max-md:justify-end'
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
            x{size.toLocaleString()}
          </span>
        )}
      </span>
    </div>
  )
}
>>>>>>> theirs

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
}: QuoteHeaderProps) {
  // Calculate change from prevClose if not provided
  const displayChange = change ?? (ltp && prevClose ? ltp - prevClose : undefined)
  const displayChangePercent =
    changePercent ?? (displayChange && prevClose ? (displayChange / prevClose) * 100 : undefined)

  const isPositive = displayChange !== undefined && displayChange >= 0

  if (isLoading) {
    return (
<<<<<<< ours
      // SUDARSHAN M1.21 (T4): a still placeholder while the quote loads, never a pulse.
      <div className="p-3 bg-muted/30 rounded-lg">
        <div className="h-4 bg-muted rounded w-24 mb-2" />
        <div className="h-6 bg-muted rounded w-32" />
||||||| base
      <div className="p-3 bg-muted/30 rounded-lg animate-pulse">
        <div className="h-4 bg-muted rounded w-24 mb-2" />
        <div className="h-6 bg-muted rounded w-32" />
=======
      <div
        className={cn(
          'flex h-[101px] animate-pulse flex-col justify-center gap-3 rounded-md border p-3 motion-reduce:animate-none max-md:h-[61px] max-md:gap-2 max-md:border-0 max-md:p-0',
          RULE
        )}
      >
        <div className="h-4 w-24 rounded-sm bg-raised" />
        <div className="h-6 w-32 rounded-sm bg-raised" />
>>>>>>> theirs
      </div>
    )
  }

<<<<<<< ours
  // M20.2 (v0.16.0 phone review H2): with Larger text both rows ran past the ticket's edge (the
  // ask read "803.8" at 320 px). The price row wraps its change under the price; never cut, and
  // no separator left hanging at a line's end. v0.17.0 phone review L5: each side keeps its label,
  // price and size together and the row wraps only between Bid and Ask, so it takes two lines at
  // most (a share above 1,000 broke each half into three at 320 px with Larger text).
||||||| base
=======
  // On a phone the quote is two bare rows under the sheet's title, which
  // already names the instrument: the exchange with the last price and its
  // change on one line, a hairline, then the bid and the ask. The desk keeps
  // the framed card with the instrument in it.
>>>>>>> theirs
  return (
<<<<<<< ours
    <div className="p-3 bg-muted/30 rounded-lg space-y-2">
      {/* Exchange Badge and LTP Row */}
      <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
        <Badge className={cn('text-[10px] px-1.5 py-0', EXCHANGE_BADGE)}>{exchange}</Badge>
        <div className="flex flex-wrap items-center justify-end gap-x-2">
          <span className="text-xl font-bold">{ltp !== undefined ? ltp.toFixed(2) : '-'}</span>
||||||| base
    <div className="p-3 bg-muted/30 rounded-lg space-y-2">
      {/* Exchange Badge and LTP Row */}
      <div className="flex items-center justify-between">
        <Badge className={cn('text-[10px] px-1.5 py-0', getExchangeBadgeClass(exchange))}>
          {exchange}
        </Badge>
        <div className="flex items-center gap-2">
          <span className="text-xl font-bold">{ltp !== undefined ? ltp.toFixed(2) : '-'}</span>
=======
    <div
      className={cn(
        'flex min-w-0 flex-col overflow-hidden rounded-md border max-md:rounded-none max-md:border-0',
        RULE
      )}
    >
      {/* Instrument and last price */}
      <div className="flex h-16 items-center justify-between gap-3 px-3 max-md:h-8 max-md:px-0">
        <div className="flex min-w-0 items-center gap-2">
          {symbol && (
            <span className="truncate font-mono text-sm font-medium text-foreground max-md:hidden">
              {symbol}
            </span>
          )}
          <Badge variant="secondary" className="font-mono">
            {exchange}
          </Badge>
        </div>
        <div className="flex shrink-0 flex-col items-end max-md:flex-row max-md:items-baseline max-md:gap-2">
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
>>>>>>> theirs
          {displayChange !== undefined && (
            <span
<<<<<<< ours
              className={cn(
                'text-sm font-medium',
                isPositive ? 'text-[color:var(--up)]' : 'text-[color:var(--down)]'
              )}
||||||| base
              className={cn('text-sm font-medium', isPositive ? 'text-green-500' : 'text-red-500')}
=======
              className={cn(
                'font-mono text-xs leading-4 font-medium whitespace-nowrap tabular-nums',
                isPositive ? 'text-profit' : 'text-loss'
              )}
>>>>>>> theirs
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

<<<<<<< ours
      {/* Bid/Ask Row */}
      {/* Two lines at most, no taller than the old halves were with a size under its price
          (tight leading, no gap between the lines), so the ticket's first screen keeps its fields. */}
      <div className="flex flex-wrap items-center justify-between gap-x-3 text-sm leading-tight border-t border-border/50 pt-2">
        <div data-quote-side="bid" className="flex items-center gap-x-2 whitespace-nowrap">
          <span className="text-muted-foreground">Bid:</span>
          <span className="text-[color:var(--buy-solid)] font-medium font-mono">
            {bidPrice !== undefined && bidPrice > 0 ? bidPrice.toFixed(2) : '-'}
          </span>
          {bidSize !== undefined && bidSize > 0 && (
            <span className="text-muted-foreground text-xs">x{SIZES.format(bidSize)}</span>
          )}
        </div>
        <div
          data-quote-side="ask"
          className="ml-auto flex items-center justify-end gap-x-2 whitespace-nowrap"
        >
          <span className="text-muted-foreground">Ask:</span>
          <span className="text-[color:var(--sell-solid)] font-medium font-mono">
            {askPrice !== undefined && askPrice > 0 ? askPrice.toFixed(2) : '-'}
          </span>
          {askSize !== undefined && askSize > 0 && (
            <span className="text-muted-foreground text-xs">x{SIZES.format(askSize)}</span>
          )}
        </div>
||||||| base
      {/* Bid/Ask Row */}
      <div className="flex items-center justify-between text-sm border-t border-border/50 pt-2">
        <div className="flex items-center gap-2">
          <span className="text-muted-foreground">Bid:</span>
          <span className="text-emerald-400 font-medium font-mono">
            {bidPrice !== undefined && bidPrice > 0 ? bidPrice.toFixed(2) : '-'}
          </span>
          {bidSize !== undefined && bidSize > 0 && (
            <span className="text-muted-foreground text-xs">x{bidSize.toLocaleString()}</span>
          )}
        </div>
        <div className="text-muted-foreground">|</div>
        <div className="flex items-center gap-2">
          <span className="text-muted-foreground">Ask:</span>
          <span className="text-rose-400 font-medium font-mono">
            {askPrice !== undefined && askPrice > 0 ? askPrice.toFixed(2) : '-'}
          </span>
          {askSize !== undefined && askSize > 0 && (
            <span className="text-muted-foreground text-xs">x{askSize.toLocaleString()}</span>
          )}
        </div>
=======
      {/* Bid and ask: the bid on the buy side's blue, the ask on the sell side's orange */}
      <div className={cn('flex border-t', RULE)}>
        <QuoteSide label="Bid:" price={bidPrice} size={bidSize} tone="text-buy" edge="start" />
        <div aria-hidden="true" className={cn('w-0 self-stretch border-l max-md:hidden', RULE)} />
        <QuoteSide label="Ask:" price={askPrice} size={askSize} tone="text-sell" edge="end" />
>>>>>>> theirs
      </div>
    </div>
  )
}
