/**
 * A computed chart's arithmetic (M4.13, C11, N1.2): the fold of two to four signed legs' candles
 * through the engine's own evaluator, and the frame stamps that set the server's clock.
 */
import type { Bar, DataFeed } from 'openalgo-charts'
import { beforeAll, describe, expect, it } from 'vitest'
import type { SymbolData } from '@/lib/MarketDataManager'
import { ServerClock } from '@/lib/trading/liveTicks'
import {
  ComputedFeed,
  type ComputedSpec,
  computedKey,
  type Evaluator,
  foldBars as fold,
  noteFrame,
  specProblem,
  transformTier,
} from './computed'

const bar = (time: number, open: number, high: number, low: number, close: number): Bar => ({
  time,
  open,
  high,
  low,
  close,
  volume: 100,
})
const leg = (symbol: string, side: 1 | -1 = 1, ratio = 1) => ({
  symbol,
  exchange: 'NFO',
  side,
  ratio,
})
const CE = leg('NIFTY17NOV2625900CE')
const PE = leg('NIFTY17NOV2625900PE')
const spec: ComputedSpec = { legs: [CE, PE] }

let engine: Evaluator
beforeAll(async () => {
  engine = await transformTier()
})
const foldBars = (legs: ReadonlyArray<readonly Bar[]>, of: ComputedSpec = spec) =>
  fold(legs, of, engine)

describe('foldBars', () => {
  it('starts once both legs have traded, carries a quiet leg within the session, sums the rest', () => {
    const folded = foldBars([
      [bar(60, 100, 110, 95, 104), bar(120, 104, 106, 101, 102), bar(240, 90, 91, 89, 90)],
      [bar(120, 80, 90, 78, 85), bar(180, 85, 86, 84, 85), bar(240, 70, 72, 69, 71)],
    ])
    expect(folded.map((each) => each.time)).toEqual([120, 180, 240])
    expect(folded[0]).toMatchObject({ open: 184, close: 187 })
    // The call has no 180 candle: its 102 close is carried into it.
    expect(folded[1]).toMatchObject({ open: 187, close: 187 })
    expect(folded[2]).toMatchObject({ open: 160, close: 161 })
  })

  it("never claims a range from the legs' own highs and lows, which need not have met", () => {
    const [only] = foldBars([[bar(60, 100, 150, 50, 104)], [bar(60, 80, 130, 30, 85)]])
    expect(only.high).toBe(189)
    expect(only.low).toBe(180)
  })

  it('carries no volume: a sum of two contracts trades nothing', () => {
    const [only] = foldBars([[bar(60, 1, 1, 1, 1)], [bar(60, 2, 2, 2, 2)]])
    expect(only.volume).toBeUndefined()
  })

  it('folds three legs at their ratios through the real transform tier: 2 x A - B + C', () => {
    const three: ComputedSpec = {
      legs: [
        leg('NIFTY17NOV2625900CE', 1, 2),
        leg('NIFTY17NOV2626000CE', -1),
        leg('NIFTY17NOV2625800PE'),
      ],
    }
    const folded = foldBars(
      [[bar(60, 100, 101, 99, 100)], [bar(60, 70, 71, 69, 70)], [bar(60, 40, 41, 39, 45)]],
      three
    )
    expect(folded).toEqual([{ time: 60, open: 170, high: 175, low: 170, close: 175 }])
  })

  it('folds an iron fly of four legs, sold legs minus: A + B - C - D', () => {
    const fly: ComputedSpec = {
      legs: [
        leg('NIFTY17NOV2625700PE'),
        leg('NIFTY17NOV2626100CE'),
        leg('NIFTY17NOV2625900CE', -1),
        leg('NIFTY17NOV2625900PE', -1),
      ],
    }
    const folded = foldBars(
      [
        [bar(60, 20, 20, 20, 20), bar(120, 19, 19, 19, 18)],
        [bar(60, 25, 25, 25, 25), bar(120, 26, 26, 26, 27)],
        [bar(60, 110, 110, 110, 110), bar(120, 112, 112, 112, 115)],
        [bar(60, 100, 100, 100, 100), bar(120, 98, 98, 98, 96)],
      ],
      fly
    )
    expect(folded.map((each) => [each.open, each.close])).toEqual([
      [-165, -165],
      [-165, -166],
    ])
  })

  it('draws a spread below 0 as it is: never clipped, never flipped', () => {
    const spread: ComputedSpec = {
      legs: [leg('NIFTY17NOV2626000CE'), leg('NIFTY17NOV2625900CE', -1)],
    }
    const [only] = foldBars([[bar(60, 40, 41, 39, 42)], [bar(60, 90, 91, 89, 93)]], spread)
    expect(only).toMatchObject({ open: -50, close: -51, high: -50, low: -51 })
  })

  it('folds nothing from legs the combination refuses, or legs it was not given', () => {
    const one = [bar(60, 1, 1, 1, 1)]
    expect(foldBars([one], { legs: [CE] })).toEqual([])
    expect(foldBars([one], spec)).toEqual([])
    const five = { legs: ['A', 'B', 'C', 'D', 'E'].map((x) => leg(`NIFTY17NOV2625${x}00CE`)) }
    expect(foldBars([one, one, one, one, one], five)).toEqual([])
  })
})

describe('specProblem', () => {
  it("says the combination's own refusals", () => {
    expect(specProblem(spec)).toBeNull()
    expect(specProblem({ legs: [CE] })).toBe('A combination has two legs at least.')
    expect(specProblem({ legs: [CE, CE] })).toBe('Each leg once.')
    expect(specProblem({ legs: [CE, leg('BANKNIFTY17NOV2652000PE')] })).toBe(
      "A combination is of one underlying's contracts."
    )
    expect(specProblem({ legs: [CE, { ...PE, symbol: '' }] })).toBe(
      'Each leg names a contract and its exchange.'
    )
  })

  it('names the sides and ratios in the key, so the same legs at another ratio are another read', () => {
    expect(computedKey(spec)).toBe('1*NFO:NIFTY17NOV2625900CE,1*NFO:NIFTY17NOV2625900PE')
    expect(computedKey({ legs: [leg(CE.symbol, 1, 2), leg(PE.symbol, -1)] })).toBe(
      '2*NFO:NIFTY17NOV2625900CE,-1*NFO:NIFTY17NOV2625900PE'
    )
  })
})

describe('noteFrame', () => {
  /** The phone's clock, epoch milliseconds, on 1 Dec 2026. */
  const PHONE = Date.UTC(2026, 11, 1, 5, 0, 0)
  const line = (over: Partial<SymbolData>): SymbolData => ({
    symbol: 'NIFTY17NOV2625900CE',
    exchange: 'NFO',
    data: { ltp: 100, timestamp: String(PHONE + 90_000) },
    lastUpdate: PHONE,
    updateSource: 'websocket',
    ...over,
  })

  it("reads the server's lead off a stream frame's stamp and the moment it arrived", () => {
    const clock = new ServerClock(() => PHONE)
    noteFrame(clock, line({}))
    expect(clock.offsetMs()).toBe(90_000)
  })

  it('takes a stamp in seconds as well as milliseconds', () => {
    const clock = new ServerClock(() => PHONE)
    noteFrame(clock, line({ data: { ltp: 100, timestamp: String(PHONE / 1000 + 30) } }))
    expect(clock.offsetMs()).toBe(30_000)
  })

  it('learns nothing from a quote read, a frame with no stamp, or no line at all', () => {
    const clock = new ServerClock(() => PHONE)
    noteFrame(clock, line({ updateSource: 'rest' }))
    noteFrame(clock, line({ data: { ltp: 100 } }))
    noteFrame(clock, undefined)
    expect(clock.offsetMs()).toBe(0)
  })
})

describe('ComputedFeed', () => {
  const inner = (answers: Record<string, Bar[]>): DataFeed & { asked: string[] } => {
    const asked: string[] = []
    return {
      asked,
      getBars: async (req) => {
        asked.push(`${req.exchange}:${req.symbol}:${req.interval}`)
        return answers[req.symbol] ?? []
      },
    }
  }

  it('reads each leg as an instrument, once, and folds them', async () => {
    const source = inner({
      [CE.symbol]: [bar(60, 100, 101, 99, 100), bar(120, 100, 103, 100, 102)],
      [PE.symbol]: [bar(60, 80, 81, 79, 80), bar(120, 80, 80, 77, 78)],
    })
    const feed = new ComputedFeed(source)
    feed.setSpec(spec)
    const bars = await feed.getBars({ symbol: computedKey(spec), exchange: '', interval: '5m' })
    expect(source.asked).toEqual([`NFO:${CE.symbol}:5m`, `NFO:${PE.symbol}:5m`])
    expect(bars.map((each) => each.close)).toEqual([180, 180])
    expect(feed.lastCloses).toEqual([102, 78])
  })

  it('fails the read when a side has no candles: a straddle missing a leg is no chart', async () => {
    const feed = new ComputedFeed(inner({ [CE.symbol]: [bar(60, 1, 1, 1, 1)] }))
    feed.setSpec(spec)
    await expect(
      feed.getBars({ symbol: computedKey(spec), exchange: '', interval: '5m' })
    ).rejects.toThrow(/No candles were returned for NIFTY17NOV2625900PE/)
  })

  it('answers nothing for a pair it was not given', async () => {
    const source = inner({})
    const feed = new ComputedFeed(source)
    feed.setSpec(spec)
    expect(await feed.getBars({ symbol: '1*NFO:X,1*NFO:Y', exchange: '', interval: '5m' })).toEqual(
      []
    )
    expect(source.asked).toEqual([])
  })

  it('never parses a symbol: a hyphen or an ampersand in a name is not arithmetic', async () => {
    const odd: ComputedSpec = {
      legs: [leg('BAJAJ-AUTO24NOV269000CE'), leg('BAJAJ-AUTO24NOV269000PE')],
    }
    const feed = new ComputedFeed(
      inner({
        'BAJAJ-AUTO24NOV269000CE': [bar(60, 10, 10, 10, 10)],
        'BAJAJ-AUTO24NOV269000PE': [bar(60, 5, 5, 5, 5)],
      })
    )
    feed.setSpec(odd)
    const bars = await feed.getBars({ symbol: computedKey(odd), exchange: '', interval: '1m' })
    expect(bars).toEqual([{ time: 60, open: 15, high: 15, low: 15, close: 15 }])
  })
})
