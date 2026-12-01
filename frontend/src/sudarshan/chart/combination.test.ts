import { describe, expect, it } from 'vitest'
import {
  alignLegs,
  type ComboBar,
  type ComboLeg,
  ComboPrices,
  comboName,
  contractOf,
  emaOf,
  expressionOf,
  factors,
  foldCombination,
  LETTERS,
  legSums,
  lineWords,
  problem,
  vwapNow,
  vwapPoints,
} from './combination'
import vectors from './combination.vectors.json'
import { transformTier } from './computed'

type Row = [string, string, number, number]

const legsOf = (rows: unknown[]): ComboLeg[] =>
  (rows as Row[]).map(([exchange, symbol, side, ratio]) => ({
    exchange,
    symbol,
    side: side as 1 | -1,
    ratio,
  }))

/** UTC seconds of a time in India: "2026-12-01 09:15". */
const at = (text: string) => Date.parse(`${text.replace(' ', 'T')}:00+05:30`) / 1000

const barsOf = (rows: unknown[]): ComboBar[] =>
  (rows as Array<[string, number, number]>).map(([time, open, close]) => ({
    time: at(time),
    open,
    high: Math.max(open, close) + 1,
    low: Math.min(open, close) - 1,
    close,
  }))

describe('what a combination may hold (C1)', () => {
  for (const each of vectors.problems)
    it(each.name, () => {
      expect(problem({ legs: legsOf(each.legs) })).toBe(each.expect)
    })
})

describe('the expression its legs fold by', () => {
  for (const each of vectors.expressions)
    it(each.name, () => {
      const combination = { legs: legsOf(each.legs) }
      expect(expressionOf(combination)).toBe(each.expect.text)
      expect(factors(combination)).toEqual(each.expect.factors)
      expect(lineWords(combination)).toBe(each.expect.words)
    })
})

describe('its name, by shape', () => {
  for (const each of vectors.names)
    it(each.expect, () => {
      expect(comboName({ legs: legsOf(each.legs) })).toBe(each.expect)
    })

  it('reads a contract from its symbol as contractWords does, a share as its own underlying', () => {
    expect(contractOf('NIFTY02DEC2625900CE')).toEqual({
      underlying: 'NIFTY',
      expiry: '2026-12-02',
      strike: 25_900,
      right: 'CE',
    })
    expect(contractOf('NIFTY26JAN27FUT')).toMatchObject({ expiry: '2027-01-26', right: 'FUT' })
    expect(contractOf('RELIANCE')).toEqual({
      underlying: 'RELIANCE',
      expiry: null,
      strike: null,
      right: null,
    })
  })
})

describe('the candles on one clock, and the line folded from them', () => {
  for (const each of vectors.fold)
    it(each.name, () => {
      const aligned = alignLegs(each.legs.map(barsOf))
      for (const leg of aligned)
        expect(leg.map((bar) => bar.time)).toEqual(aligned[0].map((b) => b.time))
      const line = foldCombination(aligned, each.factors)
      expect(line).toEqual(
        (each.expect as Array<[string, number, number, number, number]>).map(
          ([time, open, high, low, close]) => ({ time: at(time), open, high, low, close })
        )
      )
    })

  it("gives what the engine's own evaluator gives for the same expression (the fold N1.2 runs)", async () => {
    const engine = await transformTier()
    for (const each of vectors.fold) {
      const aligned = alignLegs(each.legs.map(barsOf))
      const legs = each.factors.map((f, i) => ({
        exchange: 'NFO',
        symbol: `LEG${i}`,
        side: (f > 0 ? 1 : -1) as 1 | -1,
        ratio: Math.abs(f),
      }))
      const named: Record<string, ComboBar[]> = {}
      aligned.forEach((bars, i) => {
        named[LETTERS[i]] = bars
      })
      const theirs = engine.evaluateExpression(
        engine.parseExpression(expressionOf({ legs })),
        named
      )
      const ours = foldCombination(aligned, factors({ legs }))
      expect(theirs.map((bar) => [bar.time, bar.open, bar.high, bar.low, bar.close])).toEqual(
        ours.map((bar) => [bar.time, bar.open, bar.high, bar.low, bar.close])
      )
    }
  })

  it('carries a close with no volume, so a carried candle adds nothing to a day volume', () => {
    const [, second] = alignLegs(vectors.fold[1].legs.map(barsOf))
    expect(second[1]).toMatchObject({ open: 88, high: 88, low: 88, close: 88, volume: 0 })
  })
})

describe('the live price (ComboPrices)', () => {
  for (const each of vectors.prices)
    it(each.name, () => {
      const prices = new ComboPrices(each.factors)
      for (const step of each.steps) {
        const answer = prices.set(
          step.leg,
          step.price,
          step.time,
          'volume' in step ? (step.volume as number) : undefined
        )
        if (step.expect === null) expect(answer).toBeNull()
        else expect(answer).toMatchObject(step.expect)
      }
    })

  it('folds a leg seeded from its history with the other leg’s first tick, never twice', () => {
    const prices = new ComboPrices([1, 1])
    prices.seed(1, 80)
    prices.seed(1, 70) // a second seed does not move a price already held
    expect(prices.set(0, 100, 1000)).toMatchObject({ price: 180, time: 1000 })
    prices.seed(0, 5)
    expect(prices.combined()).toMatchObject({ price: 180 })
  })
})

describe('the studies on a combination (N1.4, C2)', () => {
  const t0 = at('2026-12-01 09:15')
  const t1 = at('2026-12-01 09:20')
  const candle = (time: number, high: number, low: number, close: number, volume: number) => ({
    time,
    open: close,
    high,
    low,
    close,
    volume,
  })

  it('seeds the EMA with the mean of the first 20 closes, then 2 / 21 of each new close', () => {
    const closes = Array.from({ length: 25 }, (_, i) => i + 1)
    const ema = emaOf(closes)
    expect(ema.slice(0, 19).every((value) => value === null)).toBe(true)
    expect(ema.slice(19)).toEqual([10.5, 11.5, 12.5, 13.5, 14.5, 15.5])
    expect(emaOf(closes.slice(0, 19)).every((value) => value === null)).toBe(true)
  })

  it("adds each leg's own VWAP since the open by side and ratio; a carried candle adds no volume", () => {
    const a = [candle(t0, 104, 100, 102, 100), candle(t1, 106, 102, 104, 300)]
    const b = [candle(t0, 91, 87, 89, 200), candle(t1, 89, 89, 89, 0)]
    expect(vwapPoints([a, b], [1, 1])).toEqual([
      { time: t0, value: 191 },
      { time: t1, value: 192.5 },
    ])
    expect(vwapPoints([a, b], [2, -1]).map((point) => point.value)).toEqual([115, 118])
  })

  it('draws no point until every leg has traded in the session', () => {
    const a = [candle(t0, 104, 100, 102, 100), candle(t1, 106, 102, 104, 300)]
    const b = [candle(t0, 89, 89, 89, 0), candle(t1, 91, 87, 89, 200)]
    expect(vwapPoints([a, b], [1, 1])).toEqual([{ time: t1, value: 103.5 + 89 }])
  })

  it('counts the forming candle from the running volume less the candles read, at the last price', () => {
    const a = [candle(t0, 104, 100, 102, 100), candle(t1, 106, 102, 104, 300)]
    const b = [candle(t0, 91, 87, 89, 200)]
    const sums = legSums([a, b])
    expect(sums).toEqual([
      { pv: 41_400, v: 400 },
      { pv: 17_800, v: 200 },
    ])
    expect(
      vwapNow(
        sums,
        [
          { price: 106, volume: 500 },
          { price: 90, volume: null },
        ],
        [1, 1]
      )
    ).toBe(193)
    expect(
      vwapNow(
        sums,
        [
          { price: 106, volume: 500 },
          { price: 90, volume: 260 },
        ],
        [1, -1]
      )
    ).toBeCloseTo(104 - 23_200 / 260, 5)
    // A running volume below what the candles hold adds nothing; a leg never traded gives no point.
    expect(
      vwapNow(
        sums,
        [
          { price: 106, volume: 10 },
          { price: 90, volume: 0 },
        ],
        [1, 1]
      )
    ).toBe(103.5 + 89)
    expect(
      vwapNow(
        [sums[0], { pv: 0, v: 0 }],
        [
          { price: 1, volume: null },
          { price: 2, volume: null },
        ],
        [1, 1]
      )
    ).toBeNull()
  })
})
