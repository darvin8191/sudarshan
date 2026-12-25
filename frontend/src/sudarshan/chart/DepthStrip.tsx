/**
 * The book on the phone chart (M4.15, C9): a strip with the best bid and ask
 * and their quantities, moving tick by tick, and, on a tap, five levels or 30
 * in a sheet. Both read the chart's own depth stream, the one subscription it
 * already holds; the sheet asks that one for 30 levels while the trader wants
 * them, and back for five when it closes. Bid and ask are named in words and
 * placed apart; their colours only repeat what the words say.
 *
 * While prices are not real-time (reconnecting, delayed, or the market shut)
 * the book is drawn grey with the reason, never as current.
 */
import { ChevronRight } from 'lucide-react'
import type { DepthLevel } from 'openalgo-charts'
import { useEffect, useMemo, useState, useSyncExternalStore } from 'react'
import { cn } from '@/lib/utils'
import { formatPrice, groupedNumber } from '@/sudarshan/dashboard/format'
import type { Levels } from '@/sudarshan/depth/book'
import { DepthLadder } from '@/sudarshan/depth/DepthLadder'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import type { PriceStore } from './prices'

const quantity = groupedNumber()

/** A level that holds an order: the proxy pads an empty one with zeros. */
const real = (level: DepthLevel | undefined): level is DepthLevel =>
  !!level && level.price > 0 && level.qty > 0

export function DepthStrip({
  prices,
  decimals,
  quiet,
  onOpen,
}: {
  prices: PriceStore
  decimals: number
  /** Why the book is not current, or null while it is. */
  quiet: string | null
  onOpen(): void
}) {
  const { depth } = useSyncExternalStore(prices.subscribe, prices.get)
  const bid = depth?.bids[0]
  const ask = depth?.asks[0]
  const side = (label: string, level: DepthLevel | undefined, align: string) => (
    <span className={cn('flex min-w-0 flex-col leading-tight', align)}>
      <span className="text-[0.6875rem] font-semibold text-[color:var(--text-tertiary)]">
        {label}
      </span>
      <span className="truncate text-sm font-bold tabular-nums">
        {real(level) ? (
          <>
            {formatPrice(level.price, decimals)}
            <span className="font-medium text-[color:var(--text-secondary)]">
              {' '}
              × {quantity.format(level.qty)}
            </span>
          </>
        ) : (
          '—'
        )}
      </span>
    </span>
  )
  return (
    <button
      type="button"
      onClick={onOpen}
      aria-label={`Market depth: bid ${real(bid) ? formatPrice(bid.price, decimals) : 'none'}, ask ${real(ask) ? formatPrice(ask.price, decimals) : 'none'}${quiet ? `, ${quiet}` : ''}. Show five levels`}
      data-testid="depth-strip"
      className={cn(
        'flex h-12 w-full shrink-0 items-center gap-3 border-b bg-card px-4 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
        quiet && 'text-muted-foreground'
      )}
    >
      {side('Bid', bid, 'flex-1 items-start')}
      {side('Ask', ask, 'flex-1 items-end text-right')}
      <ChevronRight aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
    </button>
  )
}

export function DepthSheet({
  open,
  onOpenChange,
  prices,
  exchange,
  decimals,
  quiet,
  onLevels,
}: {
  open: boolean
  onOpenChange(open: boolean): void
  prices: PriceStore
  exchange: string
  decimals: number
  quiet: string | null
  /** Asks the chart's stream for 30 levels, or for five again. */
  onLevels: (levels: Levels) => void
}) {
  return (
    <BottomSheet
      open={open}
      onOpenChange={onOpenChange}
      title="Market depth"
      description="The best price first"
    >
      {quiet && (
        <p className="pb-2 text-sm font-medium text-[color:var(--warning-text)]">{quiet}</p>
      )}
      <LiveLevels
        prices={prices}
        exchange={exchange}
        decimals={decimals}
        quiet={quiet !== null}
        onLevels={onLevels}
      />
    </BottomSheet>
  )
}

/**
 * The levels as each tick leaves them: mounted with the open sheet, so a closed one hears no tick
 * and asks for no more than five levels.
 */
function LiveLevels({
  prices,
  exchange,
  decimals,
  quiet,
  onLevels,
}: {
  prices: PriceStore
  exchange: string
  decimals: number
  quiet: boolean
  onLevels: (levels: Levels) => void
}) {
  const { depth, granted } = useSyncExternalStore(prices.subscribe, prices.get)
  const [levels, setLevels] = useState<Levels>(5)
  const book = useMemo(
    () => (depth ? { bids: depth.bids.map(level), asks: depth.asks.map(level) } : null),
    [depth]
  )
  useEffect(() => {
    if (levels !== 30) return
    onLevels(30)
    return () => onLevels(5)
  }, [levels, onLevels])
  return (
    <DepthLadder
      book={book}
      exchange={exchange}
      decimals={decimals}
      grey={quiet}
      current={!quiet}
      levels={levels}
      granted={granted}
      onLevels={setLevels}
      empty="The book shows with the next tick."
    />
  )
}

/** The chart library's level, as the ladder reads it. */
const level = ({ price, qty }: DepthLevel) => ({ price, quantity: qty })
