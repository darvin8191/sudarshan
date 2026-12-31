/**
 * The previous close of an option chain's underlying, for the figure under its spot price
 * (v0.31.2).
 *
 * The chain carries the quote's own previous close, and Upstox sends none with an index's quote:
 * the wide chain page then read "Prev Close: 0.00" for NIFTY, a figure that was never the
 * market's. A previous close the quote does not carry (the rule every other screen uses,
 * `needsPreviousClose`) is read from the day's history instead, the way the watchlist and the
 * chart read it: one request an instrument a day, kept for the day. Until it is known, and when
 * the history cannot say it, the answer is null and the page shows the missing mark, never 0.
 */
import { useEffect, useState } from 'react'
import { needsPreviousClose, previousClose } from '@/lib/trading/previousClose'

export interface UnderlyingQuote {
  underlying_symbol?: string
  underlying_exchange?: string
  underlying_ltp?: number
  underlying_prev_close?: number
}

export function useUnderlyingPrevClose(
  apiKey: string | null | undefined,
  chain: UnderlyingQuote | null | undefined,
  /** Whether the underlying's exchange is trading now (`previousClose` needs it to pick the bar). */
  marketOpen: boolean
): number | null {
  const symbol = chain?.underlying_symbol
  const exchange = chain?.underlying_exchange
  const quoted = chain?.underlying_prev_close
  const ltp = chain?.underlying_ltp
  // Decided once the chain has a price: every tick moves `ltp`, and the answer must not flap.
  const missing = typeof ltp === 'number' && needsPreviousClose(quoted, ltp)
  const key = symbol && exchange ? `${exchange}:${symbol}` : ''
  const [found, setFound] = useState<{ key: string; value: number | null } | null>(null)

  useEffect(() => {
    if (!missing || !apiKey || !symbol || !exchange) return
    let wanted = true
    void previousClose(apiKey, symbol, exchange, marketOpen).then((value) => {
      if (wanted) setFound({ key: `${exchange}:${symbol}`, value })
    })
    return () => {
      wanted = false
    }
  }, [missing, apiKey, symbol, exchange, marketOpen])

  if (typeof ltp !== 'number') return null
  if (!missing) return quoted as number
  return found !== null && found.key === key ? found.value : null
}
