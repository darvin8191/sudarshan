// SUDARSHAN M4.19 (D17): the way to an instrument's order flow from another screen. Apart from the page's
// own files, so a screen that only links to it loads none of them.
export const PAGE = '/order-flow'
/** The indices whose near future is always followed (`contract.NEAR`, held to it by a test). */
export const LINKED_INDICES = ['NIFTY', 'BANKNIFTY'] as const

const INDEX_EXCHANGES = new Set(['NSE_INDEX', 'BSE_INDEX'])
const FOLLOWED = new Set(['NSE', 'BSE', 'NFO', 'BFO'])

/** The page opened on this instrument; null for one that order flow does not follow. */
export function flowPath(symbol: string, exchange: string): string | null {
  if (INDEX_EXCHANGES.has(exchange)) {
    return (LINKED_INDICES as readonly string[]).includes(symbol) ? `${PAGE}?i=${symbol}` : null
  }
  if (!FOLLOWED.has(exchange)) return null
  return `${PAGE}?${new URLSearchParams({ symbol, exchange })}`
}
