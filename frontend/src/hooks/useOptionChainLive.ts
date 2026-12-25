import { useEffect, useMemo, useRef, useState } from 'react'
import type { SymbolData } from '@/lib/MarketDataManager'
import { chainGreeks, forwardFromParity, priceForGreeks, yearsToExpiry } from '@/lib/optionGreeks'
// SUDARSHAN: tick-borne counts and tick direction (src/sudarshan/books/prices.ts).
import { type TickDirection, TickDirections, tickCount } from '@/sudarshan/books/prices'
import type { ForwardSource, OptionChainResponse, OptionStrike } from '@/types/option-chain'
import { useMarketData } from './useMarketData'
import { useOptionChainPolling } from './useOptionChainPolling'
import { steadyChain } from '@/sudarshan/options/steadyChain' // SUDARSHAN M11.1 (v0.26.0)

// Round price to nearest tick size (e.g., 0.05 for options)
// Fixes broker WebSocket data that may not be aligned to tick size
function roundToTickSize(
  price: number | undefined,
  tickSize: number | undefined
): number | undefined {
  if (price === undefined || price === null) return undefined
  if (!tickSize || tickSize <= 0) return price
  // Round to nearest tick and fix floating point precision
  return Number((Math.round(price / tickSize) * tickSize).toFixed(2))
}

/**
 * Attach Greeks to a merged chain, recomputed from the prices it already holds.
 *
 * This runs on every tick batch rather than on the 30s poll, which is what makes
 * the Greeks stream: they cost no extra network traffic and no broker calls,
 * because every input is already on the client. A full 80-leg chain is well
 * under a millisecond.
 *
 * Both the forward price and the tenor are recomputed here too, so delta shifts
 * as the underlying moves and theta decays between polls.
 */
function withGreeks(
  chain: OptionStrike[],
  polledData: OptionChainResponse,
  underlyingLtp: number,
  clockOffsetMs: number,
  interestRate: number
): { chain: OptionStrike[]; forwardPrice: number | null; forwardSource: ForwardSource | null } {
  const polledForward = {
    forwardPrice: polledData.forward_price ?? null,
    forwardSource: polledData.forward_source ?? null,
  }
  const timeToExpiry = yearsToExpiry(polledData.expiry_ts, clockOffsetMs)
  if (timeToExpiry <= 0) {
    return { chain, ...polledForward }
  }

  const legs = chain.map((row) => ({
    strike: row.strike,
    cePrice: row.ce ? priceForGreeks(row.ce.ltp, row.ce.bid, row.ce.ask) : 0,
    pePrice: row.pe ? priceForGreeks(row.pe.ltp, row.pe.bid, row.pe.ask) : 0,
  }))

  // Black-76 prices off the forward. The ATM legs are already streaming, so
  // put-call parity gives a live forward for free, and it tracks the futures
  // premium that a spot LTP would miss.
  const forward = forwardFromParity(legs, polledData.atm_strike, underlyingLtp, timeToExpiry)

  if (!(forward.price > 0)) {
    return { chain, ...polledForward }
  }

  const greeks = chainGreeks(legs, forward.price, timeToExpiry, interestRate)

  return {
    forwardPrice: forward.price,
    forwardSource: forward.source,
    chain: chain.map((row, i) => {
      const { ce: ceGreeks, pe: peGreeks } = greeks[i]
      return {
        ...row,
        // Spread onto a fresh object: `row.ce` can still be the polled response's
        // own object when this leg had no tick, and mutating that would corrupt
        // the polling hook's state.
        ce: row.ce
          ? {
              ...row.ce,
              implied_volatility: ceGreeks?.iv ?? undefined,
              delta: ceGreeks?.delta,
              gamma: ceGreeks?.gamma,
              theta: ceGreeks?.theta,
              vega: ceGreeks?.vega,
            }
          : null,
        pe: row.pe
          ? {
              ...row.pe,
              implied_volatility: peGreeks?.iv ?? undefined,
              delta: peGreeks?.delta,
              gamma: peGreeks?.gamma,
              theta: peGreeks?.theta,
              vega: peGreeks?.vega,
            }
          : null,
      }
    }),
  }
}

/**
 * Merge exact contract ticks into a chain and recompute its complete Greek
 * vector from that chain's own expiry and ATM parity pair.
 */
export function mergeOptionChainMarketData(
  polledData: OptionChainResponse,
  optionExchange: string,
  marketData: Map<string, SymbolData>,
  clockOffsetMs: number,
  interestRate = 0,
  fallbackUnderlyingLtp = polledData.underlying_ltp,
  recomputeWithoutTicks = true
): OptionChainResponse {
  const underlyingKey = `${polledData.underlying_exchange}:${polledData.underlying_symbol}`
  const hasRelevantTicks =
    marketData.has(underlyingKey) ||
    polledData.chain.some(
      (row) =>
        (row.ce?.symbol && marketData.has(`${optionExchange}:${row.ce.symbol}`)) ||
        (row.pe?.symbol && marketData.has(`${optionExchange}:${row.pe.symbol}`))
    )
  if (!recomputeWithoutTicks && !hasRelevantTicks) return polledData

  const mergedChain = polledData.chain.map((strike) => {
    const mergeContract = (contract: typeof strike.ce) => {
      if (!contract?.symbol) return contract
      const tick = marketData.get(`${optionExchange}:${contract.symbol}`)?.data
      if (!tick) return contract

      const depthBuy = tick.depth?.buy?.[0]
      const depthSell = tick.depth?.sell?.[0]
      return {
        ...contract,
        // SUDARSHAN: open interest and volume from the tick when it carries them.
        oi: tickCount(tick, 'oi') ?? contract.oi,
        volume: tickCount(tick, 'volume') ?? contract.volume,
        ltp: roundToTickSize(tick.ltp, contract.tick_size) ?? contract.ltp,
        bid:
          roundToTickSize(depthBuy?.price ?? tick.bid_price, contract.tick_size) ?? contract.bid,
        ask:
          roundToTickSize(depthSell?.price ?? tick.ask_price, contract.tick_size) ?? contract.ask,
        bid_qty: depthBuy?.quantity ?? tick.bid_size ?? contract.bid_qty ?? 0,
        ask_qty: depthSell?.quantity ?? tick.ask_size ?? contract.ask_qty ?? 0,
      }
    }

    return {
      ...strike,
      ce: mergeContract(strike.ce),
      pe: mergeContract(strike.pe),
    }
  })

  const underlyingTick = marketData.get(underlyingKey)
  const underlyingLtp = underlyingTick?.data?.ltp ?? fallbackUnderlyingLtp
  const repriced = withGreeks(
    mergedChain,
    polledData,
    underlyingLtp,
    clockOffsetMs,
    interestRate
  )

  return {
    ...polledData,
    underlying_ltp: underlyingLtp,
    forward_price: hasRelevantTicks
      ? repriced.forwardPrice
      : (polledData.forward_price ?? repriced.forwardPrice),
    forward_source: hasRelevantTicks
      ? repriced.forwardSource
      : (polledData.forward_source ?? repriced.forwardSource),
    chain: repriced.chain,
  }
}

/** Exclude REST fallback values and cache entries from another WS session. */
export function currentWebSocketMarketData(
  marketData: Map<string, SymbolData>,
  isAuthenticated: boolean,
  connectionEpoch: number,
  relevantKeys?: ReadonlySet<string>
): Map<string, SymbolData> {
  if (!isAuthenticated) return new Map()
  return new Map(
    Array.from(marketData).filter(
      ([key, symbolData]) =>
        (relevantKeys === undefined || relevantKeys.has(key.toUpperCase())) &&
        symbolData.updateSource === 'websocket' && symbolData.connectionEpoch === connectionEpoch
    )
  )
}

interface UseOptionChainLiveOptions {
  enabled: boolean
  /** Polling interval for OI/Volume data in ms (default: 30000) */
  oiRefreshInterval?: number
  /** Pause WebSocket and polling when tab is hidden (default: true) */
  pauseWhenHidden?: boolean
  /**
   * Risk-free rate as an annualized percentage, used for Greeks.
   * Defaults to 0, matching the server's DEFAULT_INTEREST_RATES.
   */
  interestRate?: number
}

/**
 * Hook for real-time option chain data using hybrid approach:
 * - WebSocket for real-time LTP/Bid/Ask updates
 * - REST polling for OI/Volume data (less frequent)
 * - Greeks recomputed locally on every tick from the streaming prices
 *
 * @param apiKey - OpenAlgo API key
 * @param underlying - Underlying symbol (NIFTY, BANKNIFTY, etc.)
 * @param exchange - Exchange code for underlying (NSE_INDEX, BSE_INDEX)
 * @param optionExchange - Exchange code for options (NFO, BFO)
 * @param expiryDate - Expiry date in DDMMMYY format
 * @param strikeCount - Number of strikes to fetch
 * @param options - Live options
 */
/**
 * SUDARSHAN: whether the feed now carries open interest and volume for the
 * chain's legs: some leg's tick in the current session has each. Then the
 * REST poll, kept only for those fields, has nothing left to poll for.
 */
export function ticksCarryOiAndVolume(
  polledData: OptionChainResponse | null,
  optionExchange: string,
  marketData: Map<string, SymbolData>
): boolean {
  if (!polledData) return false
  let oi = false
  let volume = false
  for (const row of polledData.chain) {
    for (const leg of [row.ce, row.pe]) {
      if (!leg?.symbol) continue
      const tick = marketData.get(`${optionExchange}:${leg.symbol}`)?.data
      if (tickCount(tick, 'oi') !== null) oi = true
      if (tickCount(tick, 'volume') !== null) volume = true
      if (oi && volume) return true
    }
  }
  return false
}

/**
 * SUDARSHAN: the gap between two strikes of a chain, or null when it has
 * fewer than two.
 */
function strikeStep(chain: OptionStrike[]): number | null {
  let step: number | null = null
  for (let i = 1; i < chain.length; i++) {
    const gap = Math.abs(chain[i].strike - chain[i - 1].strike)
    if (gap > 0 && (step === null || gap < step)) step = gap
  }
  return step
}

/** SUDARSHAN: the chain is re-read to re-centre at most this often. */
const RECENTRE_MIN_MS = 15_000

export function useOptionChainLive(
  apiKey: string | null,
  underlying: string,
  exchange: string,
  optionExchange: string,
  expiryDate: string,
  strikeCount: number,
  options: UseOptionChainLiveOptions = {
    enabled: true,
    oiRefreshInterval: 30000,
    pauseWhenHidden: true,
  }
) {
  const { enabled, oiRefreshInterval = 30000, pauseWhenHidden = true, interestRate = 0 } = options

  // Track merged data with WebSocket updates
  const [mergedData, setMergedData] = useState<OptionChainResponse | null>(null)
  const [lastLtpUpdate, setLastLtpUpdate] = useState<Date | null>(null)

  // SUDARSHAN: the REST poll reads on its timer only while the ticks do not
  // carry open interest and volume yet (decided below from the chain's ticks).
  const countsFromTicksRef = useRef(false)

  // Polling for OI/Volume/Greeks (less frequent)
  const {
    data: polledData,
    isLoading,
    isConnected: isPollingConnected,
    isPaused: isPollingPaused,
    error,
    lastUpdate: lastPollUpdate,
    dataIdentity,
    refetch,
    resync,
  } = useOptionChainPolling(apiKey, underlying, exchange, expiryDate, strikeCount, {
    enabled,
    refreshInterval: oiRefreshInterval,
    pauseWhenHidden,
    derivativeExchange: optionExchange,
    pollWhen: () => !countsFromTicksRef.current,
  })

  // Build symbol list from the latest option-chain response for subscription.
  const wsSymbols = useMemo(() => {
    const symbols: Array<{ symbol: string; exchange: string }> = []

    // Add the canonical underlying reference for real-time price updates.
    // The backend, rather than this hook, resolves a perpetual or the expiry's own future when needed.
    // For CRYPTO: bare underlying (e.g. BTC) isn't tradeable — use perpetual (e.g. BTCUSDFUT)
    if (polledData) {
      symbols.push({
        symbol: polledData.underlying_symbol,
        exchange: polledData.underlying_exchange,
      })
    }

    // Add all option symbols
    if (polledData?.chain) {
      for (const strike of polledData.chain) {
        if (strike.ce?.symbol) {
          symbols.push({ symbol: strike.ce.symbol, exchange: optionExchange })
        }
        if (strike.pe?.symbol) {
          symbols.push({ symbol: strike.pe.symbol, exchange: optionExchange })
        }
      }
    }

    return symbols
  }, [polledData, optionExchange])

  // WebSocket for real-time LTP + Depth (Bid/Ask) updates
  const {
    data: wsData,
    isConnected: isWsConnected,
    isAuthenticated: isWsAuthenticated,
    isPaused: isWsPaused,
    connectionEpoch: wsConnectionEpoch,
  } = useMarketData({
    symbols: wsSymbols,
    mode: 'Depth', // Get LTP + Bid/Ask depth
    enabled: enabled && wsSymbols.length > 0,
    perFrame: true, // SUDARSHAN M11.1 (v0.26.0): one merge a frame, however many legs ticked
  })
  const currentWsData = useMemo(() => {
    const relevantKeys = new Set(
      wsSymbols.map(({ exchange: symbolExchange, symbol }) =>
        `${symbolExchange}:${symbol}`.toUpperCase()
      )
    )
    return currentWebSocketMarketData(
      wsData,
      isWsAuthenticated && enabled,
      wsConnectionEpoch,
      relevantKeys
    )
  }, [wsData, isWsAuthenticated, wsConnectionEpoch, wsSymbols, enabled])

  // SUDARSHAN: stop the timed reads once the ticks carry what they were kept for.
  const feedCarriesCounts = useMemo(
    () => ticksCarryOiAndVolume(polledData, optionExchange, currentWsData),
    [polledData, optionExchange, currentWsData]
  )
  countsFromTicksRef.current = feedCarriesCounts

  // SUDARSHAN: re-read the chain once when the market-data socket signs in
  // again (a reconnect, the phone waking), and when the underlying has moved
  // more than a strike away from the polled ATM, so the strike window stays
  // centred without a timer. Both are quiet re-reads: no loading state.
  const epochSeen = useRef<number | null>(null)
  const lastRecentreAt = useRef(0)
  useEffect(() => {
    if (!isWsAuthenticated) return
    const first = epochSeen.current === null
    const changed = epochSeen.current !== wsConnectionEpoch
    epochSeen.current = wsConnectionEpoch
    if (!first && changed && enabled) resync()
  }, [isWsAuthenticated, wsConnectionEpoch, enabled, resync])
  const underlyingTickLtp = polledData
    ? currentWsData.get(`${polledData.underlying_exchange}:${polledData.underlying_symbol}`)?.data
        ?.ltp
    : undefined
  useEffect(() => {
    if (!enabled || !polledData || typeof underlyingTickLtp !== 'number') return
    const step = strikeStep(polledData.chain)
    if (step === null || Math.abs(underlyingTickLtp - polledData.atm_strike) <= step) return
    if (Date.now() - lastRecentreAt.current < RECENTRE_MIN_MS) return
    lastRecentreAt.current = Date.now()
    resync()
  }, [enabled, polledData, underlyingTickLtp, resync])

  // SUDARSHAN: which way each leg's last tick moved, for a broker-style LTP.
  const directionsRef = useRef(new TickDirections())
  const [tickDirections, setTickDirections] = useState<Map<string, TickDirection | null>>(
    () => new Map()
  )

  // Track last LTP update time using ref to avoid triggering effect loops
  const lastLtpUpdateRef = useRef<number>(0)

  // A new request or stream session invalidates stream freshness. The shown
  // time is cleared in the render that sees the new identity, so no frame
  // claims freshness for the previous one; the ref is cleared after commit.
  const streamIdentity = JSON.stringify([
    apiKey,
    underlying,
    exchange,
    optionExchange,
    expiryDate,
    strikeCount,
    enabled,
    isWsAuthenticated,
    wsConnectionEpoch,
  ])
  const [ltpIdentity, setLtpIdentity] = useState(streamIdentity)
  if (ltpIdentity !== streamIdentity) {
    setLtpIdentity(streamIdentity)
    setLastLtpUpdate(null)
  }
  // biome-ignore lint/correctness/useExhaustiveDependencies: request/session identity changes must explicitly invalidate stream freshness even though the values are reset triggers rather than effect inputs
  useEffect(() => {
    lastLtpUpdateRef.current = 0
  }, [
    apiKey,
    underlying,
    exchange,
    optionExchange,
    expiryDate,
    strikeCount,
    enabled,
    isWsAuthenticated,
    wsConnectionEpoch,
  ])

  // Time to expiry is computed in the browser, so a skewed client clock would
  // bias every Greek on the page. Each poll carries the server's clock; the
  // difference corrects it. Network latency makes this off by roughly half an
  // RTT, which is irrelevant against a tenor measured in hours or days.
  const clockOffsetRef = useRef<number>(0)
  useEffect(() => {
    if (polledData?.server_ts) {
      clockOffsetRef.current = polledData.server_ts * 1000 - Date.now()
    }
  }, [polledData?.server_ts])

  // No poll, no chain: cleared in the same render rather than one after it.
  if (!polledData && mergedData !== null) setMergedData(null)

  // Merge WebSocket LTP data into polled option chain data
  useEffect(() => {
    if (!polledData) return

    // Only manager-tagged WebSocket updates prove stream freshness. Recent
    // REST fallback/cache updates remain valid prices but must not imply Live.
    let newestLtpUpdate = lastLtpUpdateRef.current
    for (const [, symbolData] of currentWsData) {
      if (symbolData.lastUpdate && symbolData.lastUpdate > newestLtpUpdate) {
        newestLtpUpdate = symbolData.lastUpdate
      }
    }

    if (newestLtpUpdate > lastLtpUpdateRef.current) {
      lastLtpUpdateRef.current = newestLtpUpdate
      setLastLtpUpdate(new Date(newestLtpUpdate))
    }

    // SUDARSHAN: each leg's tick direction, from current-session ticks only.
    const directions = new Map<string, TickDirection | null>()
    for (const row of polledData.chain) {
      for (const leg of [row.ce, row.pe]) {
        if (!leg?.symbol) continue
        const key = `${optionExchange}:${leg.symbol}`
        const ltp = currentWsData.get(key)?.data?.ltp
        directions.set(
          key,
          typeof ltp === 'number' && ltp > 0
            ? directionsRef.current.observe(key, ltp, leg.ltp)
            : directionsRef.current.get(key)
        )
      }
    }
    directionsRef.current.keep(new Set(directions.keys()))
    setTickDirections(directions)

    // SUDARSHAN M11.1 (v0.26.0): a strike whose figures stand keeps its row, and is not drawn again.
    const merged = mergeOptionChainMarketData(
      polledData,
      optionExchange,
      currentWsData,
      clockOffsetRef.current,
      interestRate
    )
    setMergedData((shown) => steadyChain(shown, merged))
  }, [
    polledData,
    currentWsData,
    optionExchange,
    interestRate,
  ])

  // Determine streaming status
  const isStreaming = enabled && isWsConnected && isWsAuthenticated && wsSymbols.length > 0
  const isPaused = isPollingPaused || isWsPaused

  // Combined last update (use LTP update if more recent)
  const lastUpdate = useMemo(() => {
    if (!lastPollUpdate && !lastLtpUpdate) return null
    if (!lastPollUpdate) return lastLtpUpdate
    if (!lastLtpUpdate) return lastPollUpdate
    return lastLtpUpdate > lastPollUpdate ? lastLtpUpdate : lastPollUpdate
  }, [lastPollUpdate, lastLtpUpdate])

  return {
    data: mergedData,
    isLoading,
    isConnected: isPollingConnected,
    isStreaming,
    isPaused,
    error,
    lastUpdate,
    lastStreamUpdate: lastLtpUpdate,
    dataIdentity,
    streamingSymbols: wsSymbols.length,
    clockOffsetMs: clockOffsetRef.current,
    forwardPrice: mergedData?.forward_price ?? null,
    refetch,
    // SUDARSHAN: the legs' tick directions, and where the chain stands for a status line.
    tickDirections,
    feed: {
      lastTickAt: lastLtpUpdate ? lastLtpUpdate.getTime() : null,
      lastUpdateAt: lastUpdate ? lastUpdate.getTime() : null,
      due: enabled ? wsSymbols.length : 0,
      connected: isWsAuthenticated && !isWsPaused,
    },
    /** SUDARSHAN: true once the ticks carry open interest and volume, so the poll has stopped. */
    countsFromTicks: feedCarriesCounts,
  }
}
