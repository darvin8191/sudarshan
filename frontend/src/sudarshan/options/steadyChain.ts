/**
 * The wide option chain's rows between two merges (M11.1, v0.26.0). `mergeOptionChainMarketData`
 * builds every strike anew for each tick, so a tick of one leg drew all 41 rows and more again, and
 * on a phone the table lagged behind the feed. A strike none of whose figures has changed keeps the
 * row it had, and the table's memoised rows then draw only the ones that moved.
 *
 * The greeks move for every strike with each tick at the money; they count as changed only where
 * the figure drawn would (IV, theta and vega to 2 decimals, delta and gamma to 4). Each new figure
 * is compared with the one the kept row holds, so a slow drift shows as soon as it reaches a digit.
 */
import type { OptionChainResponse, OptionStrike } from '@/types/option-chain'

const DRAWN_DECIMALS: Record<string, number> = {
  implied_volatility: 2,
  delta: 4,
  gamma: 4,
  theta: 2,
  vega: 2,
}

function sameLeg(before: OptionStrike['ce'], after: OptionStrike['ce']): boolean {
  if (before === after) return true
  if (!before || !after) return false
  const [a, b] = [before, after] as unknown as Array<Record<string, unknown>>
  for (const name of new Set([...Object.keys(a), ...Object.keys(b)])) {
    const [x, y] = [a[name], b[name]]
    if (x === y) continue
    const decimals = DRAWN_DECIMALS[name]
    if (decimals === undefined || typeof x !== 'number' || typeof y !== 'number') return false
    if (x.toFixed(decimals) !== y.toFixed(decimals)) return false
  }
  return true
}

export function steadyChain(
  before: OptionChainResponse | null,
  after: OptionChainResponse
): OptionChainResponse {
  if (!before) return after
  const held = new Map(before.chain.map((row) => [row.strike, row]))
  return {
    ...after,
    chain: after.chain.map((row) => {
      const kept = held.get(row.strike)
      return kept && sameLeg(kept.ce, row.ce) && sameLeg(kept.pe, row.pe) ? kept : row
    }),
  }
}
