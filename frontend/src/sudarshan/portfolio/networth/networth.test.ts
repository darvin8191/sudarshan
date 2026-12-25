import { describe, expect, it } from 'vitest'
import vectors from '../../../../../sudarshan/portfolio/tests/vectors/networth.json'
import type { NetWorthPart, NetWorthRow, UpstoxHolding } from '../types'
import { holdingNow, holdingsTotals } from '../upstox/live'
import { agesOf, figures, inTwoTabs, listed, partsNow, rowsOf } from './networth'

const parts = (raw: unknown) => raw as NetWorthPart[]

describe('the household on the vectors the service runs too', () => {
  for (const one of vectors.figures) {
    it(`${one.id}: ${one.why.slice(0, 60)}`, () => {
      for (const asked of one.asked) {
        expect(figures(parts(one.parts), asked.member_id)).toEqual(asked.expect)
      }
    })
  }
})

describe('the Upstox shares against the Holdings view (T1 in the account)', () => {
  it('are the same rupee as the Upstox tab, whatever is still arriving', () => {
    const { holdings, part, value_paise, today_paise, why } = vectors.held
    const rows = holdings as unknown as UpstoxHolding[]
    expect(rows.some((row) => row.t1_qty_u > 0)).toBe(true)
    const view = holdingsTotals(rows.map((row) => holdingNow(row, undefined, null)))
    const mine = figures(parts([part]))
    expect([view.valuePaise, mine.assets_paise], why).toEqual([value_paise, value_paise])
    expect([view.todayPaise, mine.today.paise], why).toEqual([today_paise, today_paise])
  })
})

const row = (priceU: number | null, more: Partial<NetWorthRow['price']> = {}, id = 1): NetWorthRow =>
  ({
    asset: { id, kind: 'listed', name: 'A', exchange: 'NSE', symbol: 'A', asset_class: 'equity' },
    known_class: true,
    today_mode: 'ok',
    price: { price_u: priceU, prev_close_u: 1_000_000, day: 20261221, at: null, basis: 'last', ...more },
    fresh: { state: 'fresh', words: null },
    lines: [
      { account_id: 1, qty_u: 10_000_000, open_qty_u: 10_000_000, cost_paise: 90_000,
        in_today_paise: 0, out_today_paise: 0, over_year_qty_u: 0 },
    ],
  }) as unknown as NetWorthRow // biome-ignore format: one line of units

const part = (key: NetWorthPart['key'], rows: NetWorthRow[], more: Partial<NetWorthPart> = {}) =>
  ({
    key, tab_id: key === 'tab' ? 2 : null, name: 'T', member_id: 1, state: 'ok', read_at: 1_798_000_000_000,
    note: null, rows, cash_paise: null, cash: null, closed_today_paise: 0, closed_today_base_paise: 0,
    loans: [], ...more,
  }) as NetWorthPart // biome-ignore format: one part a call

describe('ticks and ages', () => {
  it('hands each part its own rows back, and keeps the close Upstox gave for its shares', () => {
    const before = [
      part('shares', [row(1_000_000)]),
      part('cash', []),
      part('tab', [row(1), row(2)]),
    ]
    const moved = rowsOf(before).map((each) => ({
      ...each,
      price: { ...each.price, price_u: 1_100_000, prev_close_u: 777 },
    }))
    const now = partsNow(before, moved)
    expect(now.map((p) => p.rows.length)).toEqual([1, 0, 2])
    expect(now[0].rows[0].price).toMatchObject({ price_u: 1_100_000, prev_close_u: 1_000_000 })
    expect(now[2].rows[0].price.prev_close_u).toBe(777)
    expect(figures(now).today.paise).not.toBeNull()
  })

  it('cuts a tab by how its prices come, each with its day, and the amounts add up to it', () => {
    const rows = [
      row(1_100_000),
      row(2_000_000, { basis: 'nav', day: 20261218 }, 2),
      row(3_000_000, { basis: 'manual', day: 20261001 }, 3),
      row(3_000_000, { basis: 'manual', day: 20261220 }, 4),
      row(null, {}, 5),
    ]
    const tab = part('tab', rows)
    const ages = agesOf(tab, false, rows)
    expect(ages.map((age) => age.words)).toEqual([
      'Shares at prices of 21 Dec 2026',
      'Funds at the NAV of 18 Dec 2026',
      'As entered between 1 Oct 2026 and 20 Dec 2026',
      '1 holding at cost: no price yet',
    ])
    const sum = ages.reduce((all, age) => all + age.paise, 0)
    expect(sum).toBe(figures([tab]).assets_paise)
  })

  it('says real-time only while ticks arrive and one has moved a share of the part', () => {
    const read = [row(1_000_000)]
    const moved = part('shares', [row(1_100_000)])
    expect(agesOf(moved, true, read)[0].words).toBe('Shares: real-time')
    const tick = Date.parse('2026-12-21T15:29:58+05:30')
    expect(agesOf(moved, false, read, tick)[0].words).toBe('Shares at prices of 15:29:58')
    expect(agesOf(part('shares', read), true, read)[0].words).toMatch(/^Read /)
    expect(agesOf(part('shares', [], { state: 'unavailable' }), true, [])).toEqual([])
  })

  it('names one, two and three parts in a sentence', () => {
    expect([listed(['A']), listed(['A', 'B']), listed(['A', 'B', 'C'])]).toEqual([
      'A',
      'A and B',
      'A, B and C',
    ])
  })
})

describe('what is in two own tabs', () => {
  it('is named once, and a share only sold out of one of them, or of two members in one tab, is not', () => {
    const held = (id: number, name: string, qty = 1_000_000) =>
      ({ asset: { id, kind: 'listed', name }, lines: [{ qty_u: qty }] }) as unknown as NetWorthRow
    const tab = (tab_id: number, rows: NetWorthRow[], member_id = 1) =>
      part('tab', rows, { tab_id, member_id })
    expect(
      inTwoTabs([
        part('shares', [held(1, 'Synth A')]),
        tab(2, [held(1, 'Synth A'), held(5, 'Gold'), held(6, 'Sold', 0)]),
        tab(3, [held(5, 'Gold'), held(6, 'Sold')]),
        tab(4, [held(7, 'Shared')]),
        tab(4, [held(7, 'Shared')], 2),
      ])
    ).toEqual(['Gold'])
  })
})
