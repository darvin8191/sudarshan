/**
 * E78: the day a contract ends on, read from its symbol (GOLDM05JAN27FUT, NIFTY05JAN2725300CE), as a
 * number that grows with time: 270105. 0 for whatever has none, a share or an index. A search puts
 * contracts in this order; by their letters April came before January.
 */
const CONTRACT = /(\d{2})([A-Z]{3})(\d{2})(?:FUT|\d+(?:\.\d+)?(?:CE|PE))$/
const MONTHS = 'JANFEBMARAPRMAYJUNJULAUGSEPOCTNOVDEC'

export function contractDay(symbol: string): number {
  const found = CONTRACT.exec(symbol.toUpperCase())
  if (!found) return 0
  const at = MONTHS.indexOf(found[2])
  if (at < 0 || at % 3 !== 0) return 0
  return Number(found[3]) * 10_000 + (at / 3 + 1) * 100 + Number(found[1])
}
