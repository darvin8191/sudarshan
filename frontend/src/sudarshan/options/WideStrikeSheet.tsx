/**
 * The wide option chain on a screen with no hover: a phone or a tablet (v0.25.0 phone review L5).
 * Upstream's quick B and S beside the strike show only under a hovering pointer and are about
 * 17 x 19 px, yet a finger on that spot pressed them unseen. On such a screen they are not drawn:
 * a tap on a row opens this sheet instead, the strike's call and put each with a Buy and a Sell at
 * 48 dp. They open the page's own ticket (`PlaceOrderDialog`, with the ticket rule of every screen)
 * and send nothing themselves: an entry point, not an order path.
 */
import { cn } from '@/lib/utils'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import type { OptionData, OptionStrike } from '@/types/option-chain'

const SIDE =
  'inline-flex min-h-12 min-w-[5.5rem] items-center justify-center rounded-[0.875rem] px-4 text-[0.9375rem] font-bold tracking-wide text-white outline-none hover:opacity-90 focus-visible:ring-[3px] focus-visible:ring-ring/50'

export function WideStrikeSheet({
  strike,
  onClose,
  onOrder,
}: {
  /** The row tapped, as the page has it now; null while no sheet is open. */
  strike: OptionStrike | null
  onClose: () => void
  onOrder: (leg: OptionData, action: 'BUY' | 'SELL') => void
}) {
  const legs = strike
    ? ([
        ['Call (CE)', strike.ce],
        ['Put (PE)', strike.pe],
      ] as const)
    : []
  return (
    <BottomSheet
      open={strike !== null}
      onOpenChange={(open) => !open && onClose()}
      title={strike ? `Strike ${strike.strike}` : ''}
      description="Buy and Sell open the order ticket."
    >
      <ul className="flex flex-col gap-2">
        {legs.map(([name, leg]) =>
          leg ? (
            <li
              key={leg.symbol}
              data-wide-leg={leg.symbol}
              className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 rounded-[0.875rem] border px-3 py-2"
            >
              <span className="flex min-w-0 flex-col">
                <span className="text-[0.9375rem] font-semibold">{name}</span>
                <span className="text-xs font-medium [overflow-wrap:anywhere] text-[color:var(--text-tertiary)]">
                  {leg.symbol} · LTP {typeof leg.ltp === 'number' ? leg.ltp.toFixed(2) : '-'}
                </span>
              </span>
              <span className="flex gap-2">
                {(['BUY', 'SELL'] as const).map((action) => (
                  <button
                    key={action}
                    type="button"
                    aria-label={`${action === 'BUY' ? 'Buy' : 'Sell'} ${leg.symbol}`}
                    onClick={() => onOrder(leg, action)}
                    className={cn(
                      SIDE,
                      action === 'BUY'
                        ? 'bg-[color:var(--buy-solid)]'
                        : 'bg-[color:var(--sell-solid)]'
                    )}
                  >
                    {action === 'BUY' ? 'Buy' : 'Sell'}
                  </button>
                ))}
              </span>
            </li>
          ) : null
        )}
      </ul>
    </BottomSheet>
  )
}
