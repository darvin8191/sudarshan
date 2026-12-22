// components/trading/MarketDepthPanel.tsx
// Collapsible market depth display for PlaceOrderDialog

import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { MICRO, RULE_LINE as RULE } from '@/lib/classes'
import { ChromeIcon } from '@/lib/trading/glyphs'
import { cn } from '@/lib/utils'
import { groupedNumber } from '@/sudarshan/dashboard/format'

// M20.3 (v0.16.0 phone review L3): the ticket's sizes are grouped the way Display settings ask.
const SIZES = groupedNumber()

export interface DepthLevel {
  price: number
  quantity: number
  orders?: number
}

export interface MarketDepthPanelProps {
  depth?: {
    buy: DepthLevel[]
    sell: DepthLevel[]
  }
  isExpanded: boolean
  onToggle: () => void
  maxLevels?: number
}

/**
 * One price level.
 *
 * The quantity bar belongs to the quantity column alone: it has its own track
 * between the quantity and the price, anchored at the price side and growing
 * outward from the centre of the ladder. Laid under the whole row it would run
 * beneath the price as well, and a price half on the bar and half off it reads
 * as two numbers.
 */
function DepthRow({
  price,
  quantity,
  maxQty,
  side,
}: {
  price: number
  quantity: number
  maxQty: number
  side: 'buy' | 'sell'
}) {
  const pct = maxQty > 0 ? Math.min((quantity / maxQty) * 100, 100) : 0
  const bid = side === 'buy'

<<<<<<< ours
  return (
    <div className="relative flex items-center gap-2 py-1 px-2">
      <div className="absolute inset-0 overflow-hidden">
        <div
          className={cn(
            'absolute top-0 bottom-0 transition-all duration-300',
            side === 'buy'
              ? 'left-0 bg-[color:var(--buy-solid)] opacity-15'
              : 'right-0 bg-[color:var(--sell-solid)] opacity-15'
          )}
          style={{ width: `${pct}%` }}
        />
      </div>
||||||| base
  return (
    <div className="relative flex items-center gap-2 py-1 px-2">
      <div className="absolute inset-0 overflow-hidden">
        <div
          className={cn(
            'absolute top-0 bottom-0 transition-all duration-300',
            side === 'buy'
              ? 'left-0 bg-gradient-to-r from-emerald-500/20 to-transparent'
              : 'right-0 bg-gradient-to-l from-rose-500/20 to-transparent'
          )}
          style={{ width: `${pct}%` }}
        />
      </div>
=======
  const qty = (
    <span className={cn('min-w-11 shrink-0 text-text-2', bid ? 'text-left' : 'text-right')}>
      {quantity.toLocaleString()}
    </span>
  )
  const track = (
    <span className={cn('flex h-4 min-w-0 flex-1', bid ? 'justify-end' : 'justify-start')}>
>>>>>>> theirs
      <span
        className={cn(
<<<<<<< ours
          'relative z-10 flex-1 font-mono text-xs',
          side === 'buy' ? 'text-[color:var(--buy-solid)]' : 'text-[color:var(--sell-solid)]'
||||||| base
          'relative z-10 flex-1 font-mono text-xs',
          side === 'buy' ? 'text-emerald-400' : 'text-rose-400'
=======
          'h-4 transition-[width] duration-300 motion-reduce:transition-none',
          bid ? 'bg-buy-soft' : 'bg-sell-soft'
>>>>>>> theirs
        )}
<<<<<<< ours
      >
        {price.toFixed(2)}
      </span>
      <span className="relative z-10 font-mono text-xs text-muted-foreground">
        {SIZES.format(quantity)}
      </span>
||||||| base
      >
        {price.toFixed(2)}
      </span>
      <span className="relative z-10 font-mono text-xs text-muted-foreground">
        {quantity.toLocaleString()}
      </span>
=======
        style={{ width: `${pct}%` }}
      />
    </span>
  )
  const figure = (
    <span className={cn('shrink-0 font-medium', bid ? 'text-buy' : 'text-sell')}>
      {price.toFixed(2)}
    </span>
  )

  return (
    <div className="flex h-6 items-center gap-2 px-2 font-mono text-xs leading-4">
      {bid ? (
        <>
          <span className="flex min-w-0 flex-1 items-center gap-2">
            {qty}
            {track}
          </span>
          {figure}
        </>
      ) : (
        <>
          {figure}
          <span className="flex min-w-0 flex-1 items-center gap-2">
            {track}
            {qty}
          </span>
        </>
      )}
>>>>>>> theirs
    </div>
  )
}

export function MarketDepthPanel({
  depth,
  isExpanded,
  onToggle,
  maxLevels = 5,
}: MarketDepthPanelProps) {
  const buyLevels = depth?.buy?.slice(0, maxLevels) ?? []
  const sellLevels = depth?.sell?.slice(0, maxLevels) ?? []

  // Calculate max quantity for the bar scaling
  const maxBuyQty = Math.max(...buyLevels.map((l) => l.quantity), 1)
  const maxSellQty = Math.max(...sellLevels.map((l) => l.quantity), 1)
  const maxQty = Math.max(maxBuyQty, maxSellQty)

  const hasDepth = buyLevels.length > 0 || sellLevels.length > 0

  return (
<<<<<<< ours
    <Collapsible open={isExpanded} onOpenChange={onToggle}>
      <CollapsibleTrigger
        // SUDARSHAN (v0.13.0 review M2): 48 dp, and the D tokens below.
        className="flex min-h-12 items-center justify-between w-full py-2 px-3 bg-muted/20 rounded hover:bg-muted/30 transition-colors"
      >
        <span className="text-sm text-muted-foreground">
||||||| base
    <Collapsible open={isExpanded} onOpenChange={onToggle}>
      <CollapsibleTrigger className="flex items-center justify-between w-full py-2 px-3 bg-muted/20 rounded hover:bg-muted/30 transition-colors">
        <span className="text-sm text-muted-foreground">
=======
    <Collapsible open={isExpanded} onOpenChange={onToggle} className="flex flex-col gap-2">
      {/* A full row of 44 on a phone, where a finger opens it; 28 on the desk. */}
      <CollapsibleTrigger className="flex h-7 w-full items-center justify-between gap-2 rounded-md bg-raised px-2 text-text-2 transition-colors duration-120 hover:bg-pressed hover:text-foreground focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring motion-reduce:transition-none max-md:h-11 max-md:px-3">
        <span className="text-xs leading-4 font-medium max-md:text-sm max-md:leading-5">
>>>>>>> theirs
          {isExpanded ? 'Hide' : 'Show'} Market Depth
        </span>
        {/* The bracket marks stay in the accessible name; the chevron is
            what the eye reads. */}
        <span className="sr-only">{isExpanded ? '[-]' : '[+]'}</span>
        <ChromeIcon id={isExpanded ? 'chevron-up' : 'chevron-down'} size={16} />
      </CollapsibleTrigger>

      <CollapsibleContent>
        {!hasDepth ? (
          <div className="py-4 text-center text-sm text-text-2">No depth data available</div>
        ) : (
          <div className={cn('overflow-hidden rounded-md border', RULE)}>
            {/* Header */}
<<<<<<< ours
            <div className="grid grid-cols-2 bg-muted/30">
              <div className="px-2 py-1.5 text-xs font-medium text-[color:var(--buy-solid)] border-r">
                Bids
              </div>
              <div className="px-2 py-1.5 text-xs font-medium text-[color:var(--sell-solid)]">
                Asks
              </div>
||||||| base
            <div className="grid grid-cols-2 bg-muted/30">
              <div className="px-2 py-1.5 text-xs font-medium text-emerald-500 border-r">Bids</div>
              <div className="px-2 py-1.5 text-xs font-medium text-rose-500">Asks</div>
=======
            <div className={cn('grid grid-cols-2 border-b', RULE)}>
              <div className="flex h-6 items-center justify-end px-2">
                <span className={MICRO}>Bids</span>
              </div>
              <div className={cn('flex h-6 items-center border-l px-2', RULE)}>
                <span className={MICRO}>Asks</span>
              </div>
>>>>>>> theirs
            </div>

            {/* Depth rows */}
            <div className="grid grid-cols-2">
              {/* Buy side (bids) */}
              <div className="divide-y divide-grid">
                {buyLevels.length > 0 ? (
                  buyLevels.map((level, idx) => (
                    // react-doctor-disable-next-line react-doctor/no-array-index-as-key -- a depth row is a price level by rank (best, second best, ...), so its position is its identity; keying by price would remount every row on each tick
                    <DepthRow
                      key={`buy-${idx}`}
                      price={level.price}
                      quantity={level.quantity}
                      maxQty={maxQty}
                      side="buy"
                    />
                  ))
                ) : (
                  <div className="flex h-6 items-center justify-center text-xs text-text-3">--</div>
                )}
              </div>

              {/* Sell side (asks) */}
              <div className={cn('divide-y divide-grid border-l', RULE)}>
                {sellLevels.length > 0 ? (
                  sellLevels.map((level, idx) => (
                    // react-doctor-disable-next-line react-doctor/no-array-index-as-key -- a depth row is a price level by rank (best, second best, ...), so its position is its identity; keying by price would remount every row on each tick
                    <DepthRow
                      key={`sell-${idx}`}
                      price={level.price}
                      quantity={level.quantity}
                      maxQty={maxQty}
                      side="sell"
                    />
                  ))
                ) : (
                  <div className="flex h-6 items-center justify-center text-xs text-text-3">--</div>
                )}
              </div>
            </div>

            {/* Total row */}
<<<<<<< ours
            <div className="grid grid-cols-2 bg-muted/30 border-t divide-x">
              <div className="px-2 py-1.5 text-xs text-muted-foreground flex justify-between">
                <span>Total</span>
                <span className="font-mono text-[color:var(--buy-solid)]">
                  {SIZES.format(buyLevels.reduce((sum, l) => sum + l.quantity, 0))}
||||||| base
            <div className="grid grid-cols-2 bg-muted/30 border-t divide-x">
              <div className="px-2 py-1.5 text-xs text-muted-foreground flex justify-between">
                <span>Total</span>
                <span className="font-mono text-emerald-400">
                  {buyLevels.reduce((sum, l) => sum + l.quantity, 0).toLocaleString()}
=======
            <div className={cn('grid grid-cols-2 border-t bg-raised', RULE)}>
              <div className="flex h-6 items-center justify-between gap-2 px-2 text-xs leading-4">
                <span className="font-mono font-medium text-buy">
                  {buyLevels.reduce((sum, l) => sum + l.quantity, 0).toLocaleString()}
>>>>>>> theirs
                </span>
                <span className="text-text-3">Total</span>
              </div>
<<<<<<< ours
              <div className="px-2 py-1.5 text-xs text-muted-foreground flex justify-between">
                <span className="font-mono text-[color:var(--sell-solid)]">
                  {SIZES.format(sellLevels.reduce((sum, l) => sum + l.quantity, 0))}
||||||| base
              <div className="px-2 py-1.5 text-xs text-muted-foreground flex justify-between">
                <span className="font-mono text-rose-400">
                  {sellLevels.reduce((sum, l) => sum + l.quantity, 0).toLocaleString()}
=======
              <div
                className={cn(
                  'flex h-6 items-center justify-between gap-2 border-l px-2 text-xs leading-4',
                  RULE
                )}
              >
                <span className="text-text-3">Total</span>
                <span className="font-mono font-medium text-sell">
                  {sellLevels.reduce((sum, l) => sum + l.quantity, 0).toLocaleString()}
>>>>>>> theirs
                </span>
              </div>
            </div>
          </div>
        )}
      </CollapsibleContent>
    </Collapsible>
  )
}
