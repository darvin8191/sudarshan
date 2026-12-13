/**
 * A strike's sheet over an index chart (M4.15, M11.1, N15.2): the sheet the option chain opens for
 * a strike (`watchlist/StrikeSheet.tsx`, both legs' price, change, open interest, IV and Greeks,
 * the straddle, Buy and Sell on each leg, the chain), opened from a chip of the strip under the
 * chart. So the call or the put under the chart is two taps from its order ticket, and the chart
 * stays where it is: the chip, then Buy or Sell, which opens the app's own ticket on the page
 * (`PlaceOrderDialog`). No order code here: an entry point.
 *
 * Its figures. The strip's one chain read gives the contracts (names, lots, ticks) and the
 * chain's own prices until a tick comes. While the sheet is open its two legs are followed in
 * Quote mode as well (open interest, bid and ask for the Greeks) and let go when it closes; the
 * strip's own LTP ticks stand in until the first Quote tick. It stays on the strike it opened
 * with: when the strip has moved to another strike it says so, with Show.
 */
import { useMemo } from 'react'
import type { SymbolData } from '@/lib/MarketDataManager'
import { keyOf } from '@/sudarshan/dashboard/live'
import { useFrameLines } from '@/sudarshan/live/useFrameLines'
import type { SnapLeg, SnapStrike } from '@/sudarshan/options/model'
import { liveRow } from '@/sudarshan/options/StrikeEntry'
import { expiryLabel, strikeWords } from '@/sudarshan/options/words'
import { type Legs, StrikeSheet } from '@/sudarshan/watchlist/StrikeSheet'
import type { OrderRequest } from '@/sudarshan/watchlist/SymbolSheet'
import type { Contract } from '@/sudarshan/watchlist/v2/types'

const contractOf = (leg: SnapLeg, expiry: string): Contract => ({
  exchange: leg.exchange,
  symbol: leg.symbol,
  key: keyOf(leg.symbol, leg.exchange),
  name: leg.symbol,
  lot: leg.lot,
  tick: leg.tick,
  expiry,
  isin: null,
})

export function StripSheet({
  underlying,
  exchange,
  expiry,
  rows,
  strike,
  side,
  atm,
  asOf,
  strip,
  now,
  marketOpen,
  onShow,
  onClose,
  onOrder,
}: {
  underlying: string
  exchange: string
  /** ISO: the strip's expiry. */
  expiry: string
  /** The strip's strikes that list both legs, ascending. */
  rows: readonly SnapStrike[]
  strike: number
  /** The side whose chip was tapped: it leads the sheet. */
  side: 'ce' | 'pe'
  /** The strike the strip shows now. */
  atm: number | null
  /** When the chain's own figures were read. */
  asOf: number
  /** The strip's own lines (LTP mode), for the first figures. */
  strip: ReadonlyMap<string, SymbolData>
  now: number
  marketOpen: boolean | null
  /** Open the sheet of another strike in this one's place. */
  onShow: (strike: number) => void
  onClose: () => void
  onOrder: (order: OrderRequest) => void
}) {
  const row = rows.find((each) => each.strike === strike) ?? null
  const instruments = useMemo(
    () =>
      [row?.ce, row?.pe].flatMap((leg) =>
        leg ? [{ symbol: leg.symbol, exchange: leg.exchange }] : []
      ),
    [row]
  )
  const quote = useFrameLines({ instruments, mode: 'Quote' })
  const lines = useMemo(() => {
    const merged = new Map<string, SymbolData>()
    for (const { symbol, exchange: venue } of instruments) {
      const key = keyOf(symbol, venue)
      const line = quote.lines.get(key) ?? strip.get(key)
      if (line) merged.set(key, line)
    }
    return merged
  }, [instruments, quote.lines, strip])
  if (!row?.ce || !row.pe) return null
  const feed = { lines, directions: quote.directions, feed: quote.feed, now, marketOpen }
  const leg = (each: SnapLeg) => {
    const contract = contractOf(each, expiry)
    const seed = { ltp: each.ltp ?? null, close: each.close ?? null }
    return { contract, live: liveRow(contract, seed, asOf, feed) }
  }
  const legs: Legs = { ce: leg(row.ce), pe: leg(row.pe) }
  const at = rows.findIndex((each) => each.strike === atm)
  const steps = atm === null || at < 0 ? null : rows.indexOf(row) - at
  return (
    <StrikeSheet
      title={`${underlying} ${strikeWords(strike)}`}
      detail={`${exchange} · ${expiryLabel(expiry, now)}`}
      chip={
        steps === null
          ? 'Strike'
          : steps === 0
            ? 'ATM'
            : `ATM ${steps > 0 ? '+' : '−'}${Math.abs(steps)}`
      }
      help={null}
      words={null}
      moved={
        atm !== null && atm !== strike
          ? { words: `ATM moved to ${strikeWords(atm)}`, onShow: () => onShow(atm) }
          : null
      }
      strike={strike}
      expiry={expiry}
      legs={legs}
      lines={lines}
      chain={{ exchange, underlying, expiry, strike }}
      first={side}
      feed={quote.feed}
      now={now}
      marketOpen={marketOpen}
      onClose={onClose}
      onOrder={onOrder}
    />
  )
}
