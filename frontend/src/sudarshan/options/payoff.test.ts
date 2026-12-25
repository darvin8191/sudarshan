/** The payoff rule (M11.7, N11.1) against its golden vectors and against upstream's own arithmetic. */
import { describe, expect, it } from 'vitest'
import { black76Price } from '@/lib/optionGreeks'
import { computePayoff, type StrategyLeg } from '@/lib/strategyMath'
import {
  derivativeOf,
  groupsOf,
  type HeldRow,
  ivOfPrice,
  legsOfPicks,
  legsOfPositions,
  legWords,
  limitWords,
  payoffPath,
  type PayoffSummary,
  picksText,
  rangeFor,
  readPicks,
  summary,
} from './payoff'
import vectors from './payoff.vectors.json'

const NOW = Date.parse(vectors.now)
const LOT = vectors.lot
const facts = () => ({ lot: LOT })
const limit = (value: number | string) => (value === 'not limited' ? null : (value as number))

/** What a vector says of a figure that may have no limit, against what the rule gave. */
function expectLimit(got: number, want: number | string, sign: 1 | -1) {
  if (limit(want) === null) expect(got).toBe(sign * Number.POSITIVE_INFINITY)
  else expect(got).toBeCloseTo(want as number, 2)
}

const C = 'NIFTY17NOV2625900CE'
const P = 'NIFTY17NOV2625900PE'
const SOLD = 'NIFTY17NOV2626000CE'

describe('the golden vectors', () => {
  for (const each of vectors.cases) {
    it(each.name, () => {
      const { legs, leftOut } = legsOfPositions(each.rows as HeldRow[], 'NIFTY', facts)
      expect(leftOut.map((out) => out.words)).toEqual(each.leftOut ?? [])
      const got = summary(legs, each.spot, NOW) as PayoffSummary
      expect(got.expiry).toBe(each.expect.expiry)
      expect(got.expiries).toBe(each.expect.expiries)
      expect(got.breakevens).toHaveLength(each.expect.breakevens.length)
      got.breakevens.forEach((value, i) => {
        expect(value).toBeCloseTo(each.expect.breakevens[i], 2)
      })
      expectLimit(got.maxProfit, each.expect.maxProfit, 1)
      expectLimit(got.maxLoss, each.expect.maxLoss, -1)
      expect(got.atSpot).toBeCloseTo(each.expect.atSpot, 2)
    })

    it(`${each.name}: upstream's own computePayoff agrees, from legs written out by hand`, () => {
      const whole = (each.rows as HeldRow[]).filter((row) => Number(row.quantity) % LOT === 0)
      const mine: StrategyLeg[] = whole.map((row, i) => {
        const future = row.symbol.endsWith('FUT')
        const quantity = Number(row.quantity)
        return {
          id: String(i),
          segment: future ? 'FUTURE' : 'OPTION',
          side: quantity > 0 ? 'BUY' : 'SELL',
          lots: Math.abs(quantity) / LOT,
          lotSize: LOT,
          expiry: future ? '24NOV26' : '17NOV26',
          strike: future ? undefined : Number(row.symbol.slice(12, -2)),
          optionType: future ? undefined : (row.symbol.slice(-2) as 'CE' | 'PE'),
          price: Number(row.average_price),
          iv: 0,
          active: true,
          symbol: row.symbol,
        }
      })
      // 15:30 in India on 17 Nov 2026, in days from the vectors' clock.
      const days = (Date.UTC(2026, 10, 17, 10, 0, 0) - NOW) / 86_400_000
      const got = computePayoff(
        mine,
        each.spot,
        days,
        0,
        [25_000, 27_000],
        240,
        0,
        0,
        new Date(NOW)
      )
      expectLimit(got.maxProfit, each.expect.maxProfit, 1)
      expectLimit(got.maxLoss, each.expect.maxLoss, -1)
      expect(got.breakevens.map((value) => Math.round(value * 100) / 100)).toEqual(
        each.expect.breakevens
      )
    })
  }

  it('would fail if a sold leg were read as bought: the spread is capped at 3,627.00', () => {
    const spread = vectors.cases.find((each) => each.name === 'a bull call spread')
    const rows = spread?.rows as HeldRow[]
    const right = summary(legsOfPositions(rows, 'NIFTY', facts).legs, 25_912.4, NOW)
    expect(right?.maxProfit).toBe(3627)
    const wrong = rows.map((row) => ({ ...row, quantity: Math.abs(Number(row.quantity)) }))
    const misread = summary(legsOfPositions(wrong, 'NIFTY', facts).legs, 25_912.4, NOW)
    expect(misread?.maxProfit).toBe(Number.POSITIVE_INFINITY)
    expect(misread?.maxLoss).not.toBe(right?.maxLoss)
  })
})

describe('legs from positions', () => {
  const rows: HeldRow[] = [
    { symbol: C, exchange: 'NFO', quantity: '130', average_price: '102.40', ltp: '110.00' },
    { symbol: 'BANKNIFTY24NOV2658000PE', exchange: 'NFO', quantity: 30, average_price: 200 },
    { symbol: 'NIFTY24NOV26FUT', exchange: 'NFO', quantity: -65, average_price: 25_950 },
    { symbol: 'NIFTY17NOV2626000PE', exchange: 'NFO', quantity: 0, average_price: 0 },
    { symbol: 'RELIANCE', exchange: 'NSE', quantity: 10, average_price: 1400 },
  ]

  it('takes the open F&O rows of the underlying asked for, every expiry, side from the sign', () => {
    const { legs, leftOut } = legsOfPositions(rows, 'nifty', facts)
    expect(leftOut).toEqual([])
    expect(legs.map((leg) => [leg.symbol, leg.side, leg.lots, leg.price, leg.last])).toEqual([
      [C, 1, 2, 102.4, 110],
      ['NIFTY24NOV26FUT', -1, 1, 25_950, null],
    ])
  })

  it('leaves out a row whose lot size is not known, in words, and never guesses one', () => {
    const { legs, leftOut } = legsOfPositions(rows, 'NIFTY', () => null)
    expect(legs).toEqual([])
    expect(leftOut[0].words).toBe('NIFTY 25,900 CE is left out: its lot size is not read yet.')
  })

  it("the chain's last price and IV win over the row's", () => {
    const { legs } = legsOfPositions(rows, 'NIFTY', (key) =>
      key === `NFO:${C}` ? { lot: 65, last: 111.5, iv: 11.2, stopsAt: 5 } : { lot: 65 }
    )
    expect(legs[0]).toMatchObject({ last: 111.5, iv: 11.2, stopsAt: 5 })
    expect(legs[1].iv).toBeNull()
  })
})

describe('legs from picks', () => {
  const priced = (key: string) => ({ lot: 65, last: key.endsWith('PE') ? 96.1 : 102.4, iv: 11 })

  it('each is taken at its last price, so the legs open at nothing made or lost', () => {
    const { legs } = legsOfPicks(
      [
        { exchange: 'NFO', symbol: C, side: 1, lots: 1 },
        { exchange: 'NFO', symbol: P, side: -1, lots: 2 },
      ],
      priced
    )
    expect(legs.map((leg) => [leg.side, leg.lots, leg.price])).toEqual([
      [1, 1, 102.4],
      [-1, 2, 96.1],
    ])
    expect(summary(legs, 25_912.4, NOW)?.marked).toBe(0)
  })

  it('a pick with no price yet is left out and said', () => {
    const { legs, leftOut } = legsOfPicks(
      [{ exchange: 'NFO', symbol: C, side: 1, lots: 1 }],
      () => ({
        lot: 65,
      })
    )
    expect(legs).toEqual([])
    expect(leftOut[0].words).toBe('NIFTY 25,900 CE is left out: its price is not read yet.')
  })

  it('reads and writes the address, minus for sold, and keeps to one underlying and four legs', () => {
    const text = `NFO:${C}*1,NFO:${SOLD}*-2`
    const picks = readPicks(text)
    expect(picks).toEqual([
      { exchange: 'NFO', symbol: C, side: 1, lots: 1 },
      { exchange: 'NFO', symbol: SOLD, side: -1, lots: 2 },
    ])
    expect(picksText(picks ?? [])).toBe(text)
    expect(payoffPath({ picks: picks ?? [] })).toBe(
      `/options?view=payoff&legs=${encodeURIComponent(text)}`
    )
    expect(payoffPath({ exchange: 'NFO', underlying: 'NIFTY' })).toBe(
      '/options?view=payoff&x=NFO&u=NIFTY&from=positions'
    )
    expect(
      readPicks(`NFO:${C},NFO:BANKNIFTY24NOV2658000PE*1,NFO:${C}*2,junk,NFO:${SOLD}*9`)
    ).toEqual([{ exchange: 'NFO', symbol: C, side: 1, lots: 1 }])
    expect(readPicks('')).toBeNull()
    expect(readPicks('NSE:RELIANCE*1')).toBeNull()
    expect(legWords({ exchange: 'NFO', symbol: SOLD, side: -1, lots: 2 })).toBe(
      'Sell 2 x 26,000 CE'
    )
  })
})

describe('the line for today', () => {
  const rows: HeldRow[] = [
    { symbol: C, exchange: 'NFO', quantity: 65, average_price: 102.4 },
    { symbol: SOLD, exchange: 'NFO', quantity: -65, average_price: 58.2 },
  ]

  it('is drawn when every option has an IV, and lies above the expiry line at a bought strike', () => {
    const { legs } = legsOfPositions(rows.slice(0, 1), 'NIFTY', () => ({ lot: 65, iv: 12 }))
    const got = summary(legs, 25_912.4, NOW) as PayoffSummary
    expect(got.today).toBe(true)
    expect(got.todayWhy).toBeNull()
    const at = got.points.find((point) => point.price === 25_900)
    expect(at?.expiry).toBe(-6656)
    expect(at?.today as number).toBeGreaterThan(-6656 + 1000)
  })

  it('is absent when one option has no IV, and the reason names that option', () => {
    const { legs } = legsOfPositions(rows, 'NIFTY', (key) =>
      key.endsWith('25900CE') ? { lot: 65, iv: 12 } : { lot: 65 }
    )
    const got = summary(legs, 25_912.4, NOW) as PayoffSummary
    expect(got.today).toBe(false)
    expect(got.points.every((point) => point.today === null)).toBe(true)
    expect(got.todayWhy).toBe(
      "The line for today needs every option's IV. NIFTY 26,000 CE has none yet, so only the expiry line is drawn."
    )
    // The expiry line needs no IV: the spread's figures stand.
    expect(got.maxProfit).toBe(3627)
  })

  it('is absent once the contracts have stopped', () => {
    const { legs } = legsOfPositions(rows, 'NIFTY', () => ({ lot: 65, iv: 12 }))
    const got = summary(legs, 25_912.4, Date.UTC(2026, 10, 17, 11, 0, 0)) as PayoffSummary
    expect(got.today).toBe(false)
    expect(got.todayWhy).toMatch(/stopped trading/)
  })

  it('is the expiry line from 15:30 on a stock’s expiry day, which trades on to 15:45', () => {
    // OpenAlgo 2.0.4.2 (#2766): what a stock's contracts settle at is fixed at 15:30.
    const at = (clock: string) => Date.parse(`2026-12-29T${clock}+05:30`)
    const held: HeldRow[] = [
      { symbol: 'RELIANCE29DEC261300CE', exchange: 'NFO', quantity: 500, average_price: 10 },
    ]
    const { legs } = legsOfPositions(held, 'RELIANCE', () => ({
      lot: 500,
      iv: 40,
      stopsAt: at('15:45:00'),
    }))
    const before = summary(legs, 1300, at('15:20:00')) as PayoffSummary
    expect(before.today).toBe(true)
    // Ten minutes at 40 percent are worth 0.91 at the money, not the 1.43 of twenty-five.
    const worth = before.points.find((point) => point.price === 1300)?.today as number
    expect(worth / 500 + 10).toBeCloseTo(0.905, 2)
    const settled = summary(legs, 1300, at('15:35:00')) as PayoffSummary
    expect(settled.today).toBe(false)
    expect(settled.todayWhy).toBe(
      'What these contracts settle at was fixed at 15:30, so the expiry line is the result.'
    )
    const stopped = summary(legs, 1300, at('15:46:00')) as PayoffSummary
    expect(stopped.todayWhy).toMatch(/stopped trading/)
  })
})

describe('two expiries', () => {
  const rows: HeldRow[] = [
    { symbol: C, exchange: 'NFO', quantity: -65, average_price: 102.4 },
    { symbol: 'NIFTY24NOV2625900CE', exchange: 'NFO', quantity: 65, average_price: 180 },
  ]

  it('is valued when the nearer stops, the later leg at its own IV and not at intrinsic value', () => {
    const { legs } = legsOfPositions(rows, 'NIFTY', () => ({ lot: 65, iv: 12 }))
    const got = summary(legs, 25_900, NOW) as PayoffSummary
    expect(got.expiry).toBe('2026-11-17')
    expect(got.expiries).toBe(2)
    expect(got.laterWhy).toBeNull()
    // At intrinsic value both legs are worth nothing at 25,900: 102.40 less 180.00, 65 times.
    const intrinsic = (102.4 - 180) * 65
    expect(got.atSpot).toBeGreaterThan(intrinsic + 5000)
    expect(Number.isFinite(got.maxLoss)).toBe(true)
  })

  it('says so when the later leg has no IV and is taken at intrinsic value', () => {
    const { legs } = legsOfPositions(rows, 'NIFTY', () => ({ lot: 65 }))
    const got = summary(legs, 25_900, NOW) as PayoffSummary
    expect(got.laterWhy).toBe(
      'NIFTY 25,900 CE expires later and has no IV yet: it is taken at its intrinsic value.'
    )
    expect(got.atSpot).toBeCloseTo((102.4 - 180) * 65, 2)
  })
})

describe('the rest', () => {
  it('nothing to draw with no leg or no spot', () => {
    expect(summary([], 25_900, NOW)).toBeNull()
    const { legs } = legsOfPositions(
      [{ symbol: C, exchange: 'NFO', quantity: 65, average_price: 102.4 }],
      'NIFTY',
      facts
    )
    expect(summary(legs, null, NOW)).toBeNull()
  })

  it('what is made or lost at the last prices needs every leg to have one', () => {
    const rows: HeldRow[] = [
      { symbol: C, exchange: 'NFO', quantity: 65, average_price: 102.4, ltp: 110 },
      { symbol: SOLD, exchange: 'NFO', quantity: -65, average_price: 58.2 },
    ]
    expect(summary(legsOfPositions(rows, 'NIFTY', facts).legs, 25_912.4, NOW)?.marked).toBeNull()
    const both = legsOfPositions(rows, 'NIFTY', (key) => ({
      lot: 65,
      last: key.endsWith('26000CE') ? 60.2 : null,
    })).legs
    // 7.60 made on the bought leg, 2.00 lost on the sold one, 65 each.
    expect(summary(both, 25_912.4, NOW)?.marked).toBe(364)
  })

  it('the span holds every strike, break-even and the spot, and stays put while they fit', () => {
    const first = rangeFor([25_900, 26_000, 25_944.2], 25_912.4)
    expect(first[0]).toBeLessThan(25_900)
    expect(first[1]).toBeGreaterThan(26_000)
    expect(rangeFor([25_900, 26_000, 25_944.2], 25_930, first)).toEqual(first)
    const moved = rangeFor([25_900, 26_000, 25_944.2], 26_600, first)
    expect(moved).not.toEqual(first)
    expect(moved[1]).toBeGreaterThan(26_600)
  })

  it('an IV from a price, and none from a price below intrinsic value', () => {
    const at = {
      right: 'CE' as const,
      strike: 25_900,
      forward: 25_920,
      stopsAt: NOW + 86_400_000 * 7,
      now: NOW,
    }
    const iv = ivOfPrice({ ...at, price: 180 }) as number
    expect(iv).toBeGreaterThan(5)
    expect(iv).toBeLessThan(40)
    expect(ivOfPrice({ ...at, price: 10 })).toBeNull()
    expect(ivOfPrice({ ...at, price: null })).toBeNull()
    expect(ivOfPrice({ ...at, price: 180, forward: null })).toBeNull()
  })

  it('an IV counts the time to 15:30, not to a stock’s stop at 15:45', () => {
    const now = Date.parse('2026-12-29T15:00:00+05:30')
    const price = black76Price('c', 1310, 1310, 30 / (365 * 24 * 60), 0, 0.4)
    const iv = ivOfPrice({
      price,
      right: 'CE',
      strike: 1310,
      forward: 1310,
      stopsAt: Date.parse('2026-12-29T15:45:00+05:30'),
      now,
    })
    expect(iv).toBeCloseTo(40, 4)
  })

  it('words: a limit, and a contract that is one', () => {
    expect(limitWords(-12_902.5)).toBe('₹12,902.50')
    expect(limitWords(Number.NEGATIVE_INFINITY)).toBe('not limited')
    expect(derivativeOf('RELIANCE')).toBeNull()
    expect(derivativeOf(C)).toMatchObject({
      underlying: 'NIFTY',
      expiry: '2026-11-17',
      right: 'CE',
    })
  })

  it('positions by underlying: those with derivatives first, rows in their own order', () => {
    const rows = [
      { symbol: 'RELIANCE', pnl: 10 },
      { symbol: C, pnl: 100 },
      { symbol: 'BANKNIFTY24NOV26FUT', pnl: null },
      { symbol: P, pnl: -40 },
      { symbol: 'RELIANCE24NOV26FUT', pnl: 5 },
    ]
    const groups = groupsOf(rows, (row) => row.pnl)
    expect(groups.map((group) => [group.underlying, group.rows.length, group.pnl])).toEqual([
      ['RELIANCE', 2, 15],
      ['NIFTY', 2, 60],
      ['BANKNIFTY', 1, null],
    ])
    expect(groupsOf([{ symbol: 'INFY', pnl: 1 }], (row) => row.pnl)[0].derivatives).toBe(false)
  })
})
