/** A synthetic household for the Net worth view's tests: invented names and round figures. */
import type { NetWorthPart, NetWorthReport, NetWorthRow } from '../types'

const DAY = 20261207
export const READ_AT = Date.parse('2026-12-07T10:29:56+05:30')

export function row(
  id: number,
  name: string,
  shares: number,
  rupees: number | null,
  more: { kind?: string; day?: number; prev?: number; known?: boolean; class?: string } = {}
): NetWorthRow {
  const kind = more.kind ?? 'listed'
  const basis = { listed: 'last', mf: 'nav', manual: 'manual' }[kind]
  return {
    asset: {
      id, kind, name, exchange: kind === 'listed' ? 'NSE' : null,
      symbol: kind === 'listed' ? name.toUpperCase().replace(/ /g, '') : null, isin: null,
      asset_class: more.class ?? 'equity', sector: null, mcap: null, tags: [],
    },
    known_class: more.known ?? true,
    today_mode: kind === 'listed' ? 'ok' : kind === 'mf' ? 'pending' : 'none',
    price: {
      price_u: rupees === null ? null : rupees * 10_000,
      prev_close_u: (more.prev ?? rupees ?? 0) * 10_000,
      day: more.day ?? DAY, at: READ_AT, source: 'quote', basis, late: false,
    },
    fresh: { state: 'fresh', words: null },
    cas: false, auction_from: null, auction_until: null, auction_close: null,
    lines: [
      { account_id: 1, qty_u: shares * 1_000_000, open_qty_u: shares * 1_000_000,
        cost_paise: shares * 100 * 100, in_today_paise: 0, out_today_paise: 0, over_year_qty_u: 0 },
    ],
  } as unknown as NetWorthRow
} // biome-ignore format: rows of figures

export function part(more: Partial<NetWorthPart>): NetWorthPart {
  return {
    key: 'tab', tab_id: 4, name: 'Long term', member_id: 1, state: 'ok', read_at: READ_AT, note: null,
    rows: [], cash_paise: null, cash: null, closed_today_paise: 0, closed_today_base_paise: 0,
    loans: [], ...more,
  } // biome-ignore format: one part
}

const loan = (id: number, name: string, rupees: number, day: number) => ({
  asset_id: id, name, outstanding_paise: rupees * 100, day, state: 'owing' as const, words: null,
  fresh: { state: 'fresh' as const, words: `Balance from ${day % 100} Nov · 6 days old` },
}) // biome-ignore format: one loan

/** The family: 35,000 + 1,02,500 + (50,00,000 less 30,00,000) + 12,000 is 21,49,500 rupees. */
export const REPORT: NetWorthReport = {
  read_at: READ_AT,
  today: DAY,
  owner_id: 1,
  members: [
    { id: 1, name: 'Account owner' },
    { id: 2, name: 'Member B' },
  ],
  parts: [
    part({
      key: 'shares', tab_id: null, name: 'Upstox shares',
      rows: [row(-1, 'Synth A', 10, 3_500, { prev: 3_450, known: false })],
    }),
    part({
      key: 'cash', tab_id: null, name: 'Cash at Upstox', cash_paise: 10_250_000,
      cash: { free_paise: 6_000_000, held_paise: 4_000_000, unsettled_paise: 250_000 },
    }),
    part({
      name: 'Home', tab_id: 5,
      rows: [row(5, 'Flat', 1, 5_000_000, { kind: 'manual', day: 20261101, class: 'real_estate' })],
      loans: [loan(9, 'Home loan', 3_000_000, 20261101)],
    }),
    part({
      name: 'Funds', tab_id: 6, member_id: 2,
      rows: [row(6, 'Index fund', 100, 120, { kind: 'mf', day: 20261204, class: 'mf_equity' })],
    }),
  ],
  figures: {} as NetWorthReport['figures'],
  lines: [
    {
      member_id: null,
      points: [
        [20261201, 210_000_000], [20261202, 211_500_000], [20261203, null], [20261204, 213_000_000],
      ],
    },
    { member_id: 1, points: [[20261204, 212_000_000]] },
    { member_id: 2, points: [] },
  ],
  shared: [
    {
      tab_id: 5, names: ['Synth A'], once: false,
      words: 'Synth A is in your Upstox account and in Home. Both are counted.',
    },
  ],
  same_tabs: [],
  settings_version: 3,
  not_counted: ['Old demat is archived, so ₹12,000.00 in it is not counted.'],
} // biome-ignore format: one household
