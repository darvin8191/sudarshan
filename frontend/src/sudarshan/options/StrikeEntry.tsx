/**
 * The strike sheet of a chain row (M11.1, O5): the existing sheet (`watchlist/StrikeSheet.tsx`), as
 * it is, opened on the strike that was tapped. Buy and Sell on a leg open the app's own order
 * ticket with the ticket's product rule, and a leg held in one product in that product, as the
 * sheet says (v0.24.0 phone review H1; the page sets it, `OptionsPage.tsx`): this file holds no
 * order code and is a new entry point, not an order-path change.
 *
 * A chain row is not a watchlist row, so the sheet is asked for what fits (its four optional props):
 * no "Edit row" or "Remove row"; the side that was tapped first; a button a leg to that leg's own
 * sheet (`LegSheets.tsx`); and the same strike's other expiries, which come from the watchlists' own
 * route. That route answers only while the watchlists switch is on: with it off the section is left
 * out, and any other failed read says so with Try again. Its link to the option chain is left out:
 * this is the chain.
 */
import { useEffect } from 'react'
import type { QuotesData } from '@/api/trading'
import type { SymbolData } from '@/lib/MarketDataManager'
import type { FeedState } from '@/sudarshan/live/useFrameLines'
import { ticketProduct } from '@/sudarshan/ticket/productPref'
import { rowStale, rowView, type Snapshot, type TickDirection } from '@/sudarshan/watchlist/rows'
import { type Legs, type OtherRow, StrikeSheet } from '@/sudarshan/watchlist/StrikeSheet'
import type { OrderRequest } from '@/sudarshan/watchlist/SymbolSheet'
import type { LiveRow } from '@/sudarshan/watchlist/useLiveRows'
import { useSameStrike } from '@/sudarshan/watchlist/useSameStrike'
import type { Contract } from '@/sudarshan/watchlist/v2/types'
import type { Listing } from './api'
import { heldFigure } from './ChainRow'
import type { ChainModel, LegView } from './model'
import { type HeldMark, heldProduct } from './useHeldRows'
import { expiryLabel, strikeWords } from './words'

/**
 * What the strike sheet says of its legs held (v0.24.0 phone review H1), and the product their
 * Buy and Sell open the ticket with. An order on something already held uses its product, so a
 * leg held in one product opens in it ("You hold CE +65 (NRML): its ticket opens in NRML."); a
 * leg held in two says both and opens as every ticket does (`ticketProduct`), saying so. When the
 * positions could not be read, what is held is not known: it says to check the product.
 */
export function heldSheetWords(
  legs: ReadonlyArray<{ side: 'CE' | 'PE'; exchange: string; marks?: readonly HeldMark[] }>,
  unread: boolean
): string | null {
  const said: string[] = []
  for (const { side, exchange, marks } of legs) {
    if (!marks || marks.length === 0) continue
    const each = marks.map((mark) => `${heldFigure(mark.quantity)} (${mark.product})`)
    const product = heldProduct(marks, exchange)
    said.push(
      product
        ? `You hold ${side} ${each.join(' and ')}: its ticket opens in ${product}.`
        : `You hold ${side} ${each.join(' and ')}: its ticket opens in ${ticketProduct(exchange) ?? 'the usual product'} as usual, so check the product.`
    )
  }
  if (unread)
    said.push('Your positions could not be read just now, so check the product in the ticket.')
  return said.length > 0 ? said.join(' ') : null
}

export const contractOf = (leg: LegView, expiry: string): Contract => ({
  exchange: leg.exchange,
  symbol: leg.symbol,
  key: leg.key,
  name: leg.symbol,
  lot: leg.lot,
  tick: leg.tick,
  expiry,
  isin: null,
})

export interface Feed {
  lines: ReadonlyMap<string, SymbolData>
  directions: ReadonlyMap<string, TickDirection>
  feed: FeedState
  now: number
  marketOpen: boolean | null
}

/**
 * One instrument as the sheet's figures read it: the chain's own figure until its tick comes. The
 * seed is any leg the chain read, a strike row's here or the strip's under an index chart (N15.2).
 */
export function liveRow(
  contract: Contract,
  seed: Pick<LegView, 'ltp' | 'close'> | null,
  at: number,
  feed: Feed
): LiveRow {
  const line = feed.lines.get(contract.key)
  const snapshot: Snapshot | undefined =
    seed?.ltp != null
      ? { quote: { ltp: seed.ltp, prev_close: seed.close ?? 0 } as QuotesData, at }
      : undefined
  const view = rowView(snapshot, line)
  return {
    item: { id: 0, symbol: contract.symbol, exchange: contract.exchange, position: 0 },
    key: contract.key,
    view,
    direction: feed.directions.get(contract.key) ?? null,
    stale: rowStale(view, feed.now, feed.marketOpen, feed.feed.connected),
    tickAt: line?.updateSource === 'websocket' ? (line.lastUpdate ?? null) : null,
  }
}

export function StrikeEntry({
  listing,
  expiry,
  model,
  asOf,
  strike,
  side,
  feed,
  onClose,
  onOrder,
  onLeg,
  onFollow,
  held,
  heldUnread = false,
}: {
  listing: Listing
  expiry: string
  model: ChainModel
  /** When the chain's own figures were read. */
  asOf: number
  strike: number
  /** The side that was tapped: it leads the sheet. */
  side: 'ce' | 'pe'
  feed: Feed
  onClose: () => void
  onOrder: (order: OrderRequest) => void
  /** Open a leg's own sheet. */
  onLeg: (side: 'ce' | 'pe') => void
  /** What the sheet needs followed while it is open (EXCHANGE:SYMBOL): its legs and the other expiries'. */
  onFollow: (keys: string[]) => void
  /** H1: the open positions by contract (EXCHANGE:SYMBOL): the sheet says what of it is held. */
  held?: ReadonlyMap<string, readonly HeldMark[]>
  /** H1: the last read of the positions failed: what is held is not known. */
  heldUnread?: boolean
}) {
  const row = model.rows.find((each) => each.strike === strike)
  const same = useSameStrike(
    row
      ? { underlying: listing.underlying, exchange: listing.spot.exchange, strike, after: expiry }
      : null
  )
  const wanted = [
    row?.ce?.key,
    row?.pe?.key,
    ...same.rows.flatMap((each) => [each.ce?.key, each.pe?.key]),
  ]
    .filter((key): key is string => key !== undefined)
    .join(',')
  useEffect(() => {
    onFollow(wanted === '' ? [] : wanted.split(','))
    return () => onFollow([])
  }, [wanted, onFollow])
  if (!row) return null
  const legs: Legs | null =
    row.ce && row.pe
      ? {
          ce: {
            contract: contractOf(row.ce, expiry),
            live: liveRow(contractOf(row.ce, expiry), row.ce, asOf, feed),
          },
          pe: {
            contract: contractOf(row.pe, expiry),
            live: liveRow(contractOf(row.pe, expiry), row.pe, asOf, feed),
          },
        }
      : null
  const others: OtherRow[] = same.rows.map((each) => ({
    expiry: each.expiry,
    ce: each.ce && feed.lines.has(each.ce.key) ? liveRow(each.ce, null, asOf, feed) : null,
    pe: each.pe && feed.lines.has(each.pe.key) ? liveRow(each.pe, null, asOf, feed) : null,
  }))
  const steps =
    model.atm === null ? null : model.rows.indexOf(row) - model.rows.findIndex((each) => each.atm)
  const chip =
    steps === null
      ? 'Strike'
      : steps === 0
        ? 'ATM'
        : `ATM ${steps > 0 ? '+' : '−'}${Math.abs(steps)}`
  // H1: the legs held, the tapped side first, as the sheet leads with it.
  const order: Array<'ce' | 'pe'> = side === 'pe' ? ['pe', 'ce'] : ['ce', 'pe']
  const heldWords = heldSheetWords(
    order.flatMap((each) => {
      const leg = row[each]
      if (!leg) return []
      const named = each === 'ce' ? ('CE' as const) : ('PE' as const)
      return [{ side: named, exchange: leg.exchange, marks: held?.get(leg.key) }]
    }),
    heldUnread
  )
  const far = row.live ? null : 'A far strike: its prices are followed while this sheet is open.'
  return (
    <StrikeSheet
      title={`${listing.underlying} ${strikeWords(strike)}`}
      detail={`${listing.exchange} · ${expiryLabel(expiry, feed.now)}`}
      chip={chip}
      help={[far, heldWords].filter(Boolean).join(' ') || null}
      words={legs ? null : 'This strike lists one side only, so there is no pair to show.'}
      moved={null}
      strike={strike}
      expiry={expiry}
      legs={legs}
      lines={feed.lines}
      others={same.off ? undefined : { state: same.state, rows: others, retry: same.retry }}
      chain={null}
      first={side}
      onLeg={onLeg}
      feed={feed.feed}
      now={feed.now}
      marketOpen={feed.marketOpen}
      onClose={onClose}
      onOrder={onOrder}
    />
  )
}
