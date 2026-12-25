/**
 * One index's option chain as the quick-order screen reads it (D22): the option screen's own model
 * (`options/useChainModel`: one read, then ticks over the tab's one socket), the ATM with its
 * margin, and whether each contract's price is current. Nothing here polls a price.
 */
import { useQuery } from '@tanstack/react-query'
import { useCallback, useLayoutEffect, useMemo, useRef } from 'react'
import { newestTickAt } from '@/sudarshan/books/feed'
import type { MarketOpen } from '@/sudarshan/dashboard/live'
import { useIstDay } from '@/sudarshan/dashboard/MarketCalendar'
import { nextOpenAt } from '@/sudarshan/dashboard/marketPhase'
import { useDayFactsShared } from '@/sudarshan/dashboard/StatusRow'
import { type Listing, type ListingAnswer, readListing } from '@/sudarshan/options/api'
import type { LegView, StrikeView } from '@/sudarshan/options/model'
import { type LiveChain, useChainModel } from '@/sudarshan/options/useChainModel'
import { around } from '@/sudarshan/options/window'
import { type Index, nextAtm, type PriceState, priceState, type Side } from './rules'

/** Strikes followed either side of the money: more than are drawn, so a step of the ATM is live at once. */
const FOLLOW_SIDE = 6

/** A strike the trader picked for one side; null follows the ATM. */
export type Picks = Record<Side, number | null>
/** A strike whose price must keep coming, wherever the money goes. */
export type Pin = readonly [side: Side, strike: number | null]

export interface QuickChain {
  read: { listing: Listing | null; state: ListingAnswer['state'] | 'reading'; words: string | null }
  again: () => void
  expiry: string | null
  /** The expiry the address names was today's, and it is no longer listed. */
  dropped: boolean
  live: LiveChain
  atm: number | null
  strikes: readonly number[]
  /** The strikes the ladder shows, ascending. */
  shown: readonly number[]
  rowOf: (strike: number | null) => StrikeView | undefined
  priceOf: (leg: LegView) => PriceState
  marketOpen: boolean | null
  opensAt: number | null
  /** When the expiry on the screen stopped trading, once it has. */
  stoppedAt: number | null
}

/** The ATM shown, kept from one draw to the next for its margin; another chain starts afresh. */
function useAtm(chain: string | null, strikes: readonly number[], spot: number | null) {
  const last = useRef<{ chain: string | null; strike: number | null }>({ chain, strike: null })
  const before = last.current.chain === chain ? last.current.strike : null
  const atm = nextAtm(strikes, spot, before)
  useLayoutEffect(() => {
    last.current = { chain, strike: atm }
  })
  return atm
}

export function useQuickChain({
  index,
  asked,
  apiKey,
  enabled,
  isOpen,
  now,
  sides,
  pins,
}: {
  index: Index
  /** The expiry the address names. */
  asked: string | null
  apiKey: string | null
  enabled: boolean
  isOpen: MarketOpen
  now: number
  sides: number
  pins: readonly Pin[]
}): QuickChain {
  const day = useIstDay()
  const facts = useDayFactsShared(day)
  const query = useQuery({
    queryKey: ['sd-options-listing', index.exchange, index.underlying, day],
    queryFn: ({ signal }) => readListing(index.exchange, index.underlying, signal),
    enabled,
    staleTime: 60_000,
    retry: false,
  })
  // The nearest future is not on this screen, so it is not followed.
  const listing = useMemo(
    () => (query.data?.listing ? { ...query.data.listing, future: null } : null),
    [query.data]
  )
  const dates = listing?.expiries.map((each) => each.date) ?? []
  const dropped = listing !== null && asked === day && !dates.includes(asked)
  const expiry = dropped ? null : asked && dates.includes(asked) ? asked : (dates[0] ?? null)
  const marketOpen = isOpen(index.exchange)

  const legsOf = useRef<(strike: number | null) => StrikeView | undefined>(() => undefined)
  // A strike picked or asked about far from the money is followed too: its key comes from the
  // chain last drawn.
  const pinned = pins
    .map(([side, strike]) => legsOf.current(strike)?.[side]?.key)
    .filter((key): key is string => key !== undefined)
  const live = useChainModel({
    listing,
    expiry,
    apiKey,
    marketOpen,
    now,
    sheet: pinned,
    side: FOLLOW_SIDE,
    enabled,
  })

  const rows = live.model?.rows
  const strikes = useMemo(() => (rows ?? []).map((each) => each.strike), [rows])
  const byStrike = useMemo(() => new Map((rows ?? []).map((each) => [each.strike, each])), [rows])
  const rowOf = useCallback(
    (strike: number | null) => (strike === null ? undefined : byStrike.get(strike)),
    [byStrike]
  )
  legsOf.current = rowOf
  const chain = listing && expiry ? `${listing.underlying}:${expiry}` : null
  const atm = useAtm(chain, strikes, live.spot.ltp)
  const shown = useMemo(() => around(strikes, atm, sides), [strikes, atm, sides])

  // By this phone's own clock: when the chain now drawn first came to it.
  const asOf = live.model?.asOf ?? null
  // biome-ignore lint/correctness/useExhaustiveDependencies: the moment the chain changed is the point
  const readAt = useMemo(() => (asOf === null ? null : Date.now()), [asOf, chain])
  const hours = facts?.tradingDay ? facts.exchanges[index.exchange] : undefined
  const stopsAt = listing?.expiries.find((each) => each.date === expiry)?.stops_at ?? null

  const { feed, lines } = live
  // Any instrument's tick on this connection shows that the feed is alive.
  const feedTickAt = newestTickAt()
  const priceOf = (leg: LegView): PriceState => {
    const line = lines.get(leg.key)
    const ticked = line?.updateSource === 'websocket' && line.connectionEpoch === feed.epoch
    return priceState(
      {
        ask: leg.ask,
        tickAt: ticked ? (line.lastUpdate ?? null) : null,
        readAt,
        feedTickAt,
        connected: feed.connected,
        marketOpen,
        openedAt: hours?.open ?? null,
        stopsAt,
      },
      now
    )
  }

  return {
    read: {
      listing,
      state: query.data?.state ?? (query.isError ? 'unavailable' : 'reading'),
      words: query.data?.words ?? null,
    },
    again: () => {
      if (listing === null) void query.refetch()
      else live.refresh()
    },
    expiry,
    dropped,
    live,
    atm,
    strikes,
    shown,
    rowOf,
    priceOf,
    marketOpen,
    opensAt: facts ? nextOpenAt(facts, now) : null,
    stoppedAt: stopsAt !== null && now >= stopsAt ? stopsAt : null,
  }
}
