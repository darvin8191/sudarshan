/**
 * The mutual funds held at Upstox (D27), free of React: what each is worth at the NAV Upstox gave,
 * the section's sums and the day of the NAV in words. No tick moves a fund; a NAV is published once
 * a day, so every figure here says of which day it is. What Upstox did not say is null, never 0.
 */
import { pct, valuePaise } from '../money'
import { dayText } from '../tab/format'
import type { Day, Paise, Pct, UpstoxFund } from '../types'

export interface FundNow {
  /** Units at the NAV; null without one. */
  valuePaise: Paise | null
  /** null: Upstox gave no buying price. */
  costPaise: Paise | null
  /** Upstox's own P&L, else the value less the cost. */
  gainPaise: Paise | null
  gainPct: Pct | null
}

export function fundNow(row: UpstoxFund): FundNow {
  const value = row.last_price_u ? valuePaise(row.qty_u, row.last_price_u) : null
  const cost = row.avg_price_u ? valuePaise(row.qty_u, row.avg_price_u) : null
  const gain = cost === null ? null : (row.pnl_paise ?? (value === null ? null : value - cost))
  return {
    valuePaise: value,
    costPaise: cost,
    gainPaise: gain,
    gainPct: gain === null || cost === null ? null : pct(gain, cost),
  }
}

export interface FundTotals {
  /** The funds with a NAV; null when none has one. */
  valuePaise: Paise | null
  costPaise: Paise | null
  gainPaise: Paise | null
  gainPct: Pct | null
  /** Funds left out of the value (no NAV) and of cost and gain (no buying price or no gain). */
  noNav: number
  noCost: number
}

export function fundTotals(rows: readonly FundNow[]): FundTotals {
  const priced = rows.filter((row) => row.valuePaise !== null)
  const costed = rows.filter((row) => row.costPaise !== null && row.gainPaise !== null)
  const sum = (from: readonly FundNow[], key: 'valuePaise' | 'costPaise' | 'gainPaise') =>
    from.length === 0 ? null : from.reduce((all, row) => all + (row[key] ?? 0), 0)
  const cost = sum(costed, 'costPaise')
  const gain = sum(costed, 'gainPaise')
  return {
    valuePaise: sum(priced, 'valuePaise'),
    costPaise: cost,
    gainPaise: gain,
    gainPct: cost === null || gain === null ? null : pct(gain, cost),
    noNav: rows.length - priced.length,
    noCost: rows.length - costed.length,
  }
}

/** "NAV of 23 Oct 2026", "NAVs of 22 Oct 2026 to 23 Oct 2026"; Upstox may give a NAV and no day. */
export function navWords(rows: readonly UpstoxFund[]): string {
  const days = rows
    .filter((row) => row.last_price_u !== null)
    .map((row) => row.nav_day)
    .filter((day): day is Day => day !== null)
  if (days.length === 0) return 'the latest NAV Upstox has'
  const [from, to] = [Math.min(...days), Math.max(...days)]
  return from === to ? `NAV of ${dayText(from)}` : `NAVs of ${dayText(from)} to ${dayText(to)}`
}
