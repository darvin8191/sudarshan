import { describe, expect, it } from 'vitest'
import type { UpstoxFund } from '../types'
import { fundNow, fundTotals, navWords } from './fundMath'

const fund = (extra: Partial<UpstoxFund> = {}): UpstoxFund => ({
  isin: 'INF000A01011',
  name: 'Alpha Bluechip Fund - Direct Plan - Growth',
  folio: 'FOLIO-1',
  qty_u: 100_123_400, // 100.1234 units
  avg_price_u: 1_000_000, // 100
  last_price_u: 1_234_568, // 123.4568
  nav_day: 20261023,
  pnl_paise: 234_568,
  pledged_qty_u: null,
  ...extra,
})

describe('the mutual funds at Upstox', () => {
  it('values units at the NAV and shows Upstox own gain', () => {
    // 100.1234 x 123.4568 = 12,360.914..., 100.1234 x 100 = 10,012.34
    expect(fundNow(fund())).toEqual({
      valuePaise: 1_236_091,
      costPaise: 1_001_234,
      gainPaise: 234_568,
      gainPct: '23.4279',
    })
  })

  it('takes the value less the cost when Upstox gives no gain', () => {
    expect(fundNow(fund({ pnl_paise: null })).gainPaise).toBe(1_236_091 - 1_001_234)
  })

  it('never makes a figure Upstox did not give into 0', () => {
    const none = { valuePaise: null, costPaise: 1_001_234, gainPaise: null, gainPct: null }
    expect(fundNow(fund({ last_price_u: null, nav_day: null, pnl_paise: null }))).toEqual(none)
    const free = fundNow(fund({ avg_price_u: null }))
    expect([free.costPaise, free.gainPaise, free.gainPct]).toEqual([null, null, null])
    const totals = fundTotals([fundNow(fund()), free, fundNow(fund({ last_price_u: null }))])
    expect(totals.valuePaise).toBe(2 * 1_236_091)
    expect([totals.noNav, totals.noCost]).toEqual([1, 1])
    expect(fundTotals([fundNow(fund({ last_price_u: null }))]).valuePaise).toBeNull()
    expect(fundTotals([]).valuePaise).toBeNull()
  })

  it('names the day of the NAV, or the days, or says that Upstox gave none', () => {
    expect(navWords([fund()])).toBe('NAV of 23 Oct 2026')
    expect(navWords([fund(), fund({ nav_day: 20261021 })])).toBe(
      'NAVs of 21 Oct 2026 to 23 Oct 2026'
    )
    expect(navWords([fund({ nav_day: null })])).toBe('the latest NAV Upstox has')
  })
})
