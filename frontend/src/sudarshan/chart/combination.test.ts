import { describe, expect, it } from 'vitest'
import {
  alignLegs,
  type ComboBar,
  type ComboLeg,
  ComboPrices,
  comboName,
  contractOf,
  expressionOf,
  factors,
  foldCombination,
  LETTERS,
  lineWords,
  problem,
} from './combination'
import { transformTier } from './computed'
import vectors from './combination.vectors.json'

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
