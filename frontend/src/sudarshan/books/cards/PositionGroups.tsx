/**
 * Open positions under their underlying (M6.9, M11.7, N11.5): a header for each underlying that
 * holds more than one position ("NIFTY · 3 positions · +₹1,240.00"), with "Payoff" where one of
 * them is an option or a future. The underlyings holding a derivative come first; inside each the
 * positions keep the order the book gave them. One position alone has no header, so a day with
 * one trade looks as it always did.
 *
 * The subtotal is the cards' own live P&L added up, so it moves with them and can never disagree
 * with them; when a card has no figure the subtotal says none instead of a part sum. Its sign and
 * the word before it tell gain from loss; the colour only repeats them.
 *
 * Payoff is a link to the Options page's payoff view: no order code here.
 */
import { LineChart } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { cn } from '@/lib/utils'
import { contractOf } from '@/sudarshan/chart/combination'
import { directionOf, formatRupees } from '@/sudarshan/dashboard/format'
import { TREND_TEXT } from '@/sudarshan/dashboard/Trend'
import { groupsOf, payoffPath } from '@/sudarshan/options/payoff'

export interface GroupedRow {
  item: { symbol: string; exchange: string }
  /** The card's live P&L; null when it has none. */
  pnl: number | null
}

export function PositionGroups<T extends GroupedRow>({
  rows,
  children,
}: {
  rows: readonly T[]
  /** One position's card, a list item. */
  children: (row: T) => ReactNode
}) {
  const groups = groupsOf(
    rows.map((row) => ({ symbol: row.item.symbol, row })),
    (each) => each.row.pnl
  )
  return (
    <>
      {groups.map((group) => {
        const cards = group.rows.map((each) => children(each.row))
        if (group.rows.length < 2) return cards
        const derivative = group.rows.find(
          (each) => contractOf(each.row.item.symbol).right !== null
        )
        return [
          <li
            key={`group ${group.underlying}`}
            data-position-group={group.underlying}
            className="flex min-h-12 items-center justify-between gap-2 px-1 pt-1"
          >
            <h3 className="min-w-0 text-sm font-bold text-[color:var(--text-secondary)]">
              {group.underlying} · {group.rows.length} positions ·{' '}
              {group.pnl === null ? (
                <span className="font-semibold">P&amp;L not known</span>
              ) : (
                <span className={cn('whitespace-nowrap', TREND_TEXT[directionOf(group.pnl)])}>
                  {formatRupees(group.pnl, { signed: true })}
                </span>
              )}
            </h3>
            {derivative && (
              <Link
                to={payoffPath({
                  exchange: derivative.row.item.exchange,
                  underlying: group.underlying,
                })}
                aria-label={`Payoff of your ${group.underlying} positions`}
                className="inline-flex min-h-12 min-w-12 shrink-0 items-center gap-1.5 rounded-[0.875rem] border border-input bg-card px-3 text-sm font-semibold text-primary outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
              >
                <LineChart aria-hidden="true" className="size-4" />
                Payoff
              </Link>
            )}
          </li>,
          ...cards,
        ]
      })}
    </>
  )
}
