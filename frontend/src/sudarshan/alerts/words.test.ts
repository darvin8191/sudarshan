/**
 * The alert form's arithmetic (M10.3) against the engine's own golden vectors: the snap group of
 * sudarshan/alerts/tests/market_vectors.json, which test_market_vectors.py runs on the Python side.
 * A typed level's edges in paise, where a level off the tick is met, and a feed price in paise
 * (float noise, zero and NaN), then the words the form shows from them.
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { POSITION } from './position'
import {
  aheadToday,
  COVERED,
  checksAtWords,
  FOREIGN_PAIRS,
  foundWords,
  isOther,
  levelEdges,
  levelFrom,
  marketDayOf,
  paiseOf,
  paiseText,
  perRupee,
  plainNumber,
  priced,
  priceNote,
  tickEdges,
  tickOf,
  timePreview,
  unitsText,
  whyNotOn,
} from './words'

interface LevelCase {
  id: string
  tick: string
  level: string
  up: string
  down: string
  checks_at: [string, string] | null
}
interface PriceCase {
  id: string
  price: number | string
  paise: number | null
  shown?: string
}

const VECTORS = JSON.parse(
  readFileSync(
    join(process.cwd(), '..', 'sudarshan', 'alerts', 'tests', 'market_vectors.json'),
    'utf8'
  )
) as { snap: Array<LevelCase | PriceCase> }

const levels = VECTORS.snap.filter((each): each is LevelCase => 'level' in each)
const prices = VECTORS.snap.filter((each): each is PriceCase => 'price' in each)

/** JSON cannot carry NaN or Infinity, so the vectors write them as text. */
const number = (value: number | string) => (typeof value === 'string' ? Number(value) : value)

/** MCX and currency, on the service's own cases (test_market_evening.py runs them there). */
const EVENING = JSON.parse(
  readFileSync(
    join(process.cwd(), '..', 'sudarshan', 'alerts', 'tests', 'vectors', 'evening.json'),
    'utf-8'
  )
) as {
  refused: { exchanges: string[]; words: string }
  position: { exchanges: string[]; words: string }
  foreign: string[]
  snap: Array<{
    why: string
    exchange: string
    symbol: string
    tick: string
    level: string
    up: string
    down: string
    price: number
    units: number
    shown: string
    checks: string | null
  }>
}

describe('an exchange market alerts do not follow', () => {
  for (const exchange of EVENING.refused.exchanges) {
    it(`says why on ${exchange}, in the service’s own sentence`, () => {
      expect(whyNotOn(exchange)).toBe(EVENING.refused.words)
    })
  }

  it('has nothing to say where they are set', () => {
    for (const exchange of COVERED) expect(whyNotOn(exchange)).toBeNull()
  })
})

describe('MCX and currency', () => {
  it('are followed, for all but a position’s profit or loss, in the service’s sentence', () => {
    for (const exchange of EVENING.position.exchanges) {
      expect(COVERED.has(exchange) && isOther(exchange)).toBe(true)
      expect(POSITION.off?.('GOLD05FEB27FUT', exchange)).toBe(EVENING.position.words)
    }
    expect(POSITION.off?.('SBIN', 'NSE')).toBeUndefined()
    expect([...FOREIGN_PAIRS]).toEqual(EVENING.foreign)
  })

  it.each(EVENING.snap)('$why: $level on tick $tick', (vector) => {
    const { exchange, symbol, level, tick } = vector
    const per = perRupee(exchange)
    const edges = levelEdges(level, per)
    expect(edges ? unitsText(edges.up, per) : null).toBe(vector.up)
    expect(edges ? unitsText(edges.down, per) : null).toBe(vector.down)
    expect(paiseOf(vector.price, per)).toBe(vector.units)
    expect(priced(exchange, vector.units, symbol)).toBe(vector.shown)
    // On its tick the form still reads the level back.
    expect(checksAtWords(exchange, 'crosses', level, tick, symbol)).toBe(
      vector.checks ?? `Checks at ${vector.shown}`
    )
  })

  it('hint the live price as it is quoted there', () => {
    expect(levelFrom(84.2575, 'CDS')).toBe('84.2575')
    expect(levelFrom(131005, 'MCX')).toBe('131005.00')
    expect(
      priceNote('USDINR FUT', 'CDS', 'at_or_above', '84.2575', 84.2575, 'USDINR27JAN27FUT')?.text
    ).toBe('USDINR FUT is at or above ₹84.2575 now, so this fires at once.')
    // A step under the level is no longer the level's own price, as it was in paise.
    expect(
      priceNote('USDINR FUT', 'CDS', 'at_or_above', '84.2575', 84.255, 'USDINR27JAN27FUT')
    ).toBeNull()
  })

  it('say until when a contract trades: its exchange’s words, or its own', () => {
    const markets = {
      MCX: {
        words: 'MCX trades until 23:55.',
        open: true,
        calendar: '',
        own: [{ names: ['MENTHAOIL'], words: 'This contract trades until 17:00.', open: false }],
      },
    }
    expect(marketDayOf(markets, 'GOLD05FEB27FUT', 'MCX')).toEqual({
      words: 'MCX trades until 23:55.',
      open: true,
      calendar: '',
    })
    expect(marketDayOf(markets, 'MENTHAOIL29JAN27FUT', 'MCX')).toMatchObject({
      words: 'This contract trades until 17:00.',
      open: false,
    })
    expect(marketDayOf(markets, 'USDINR27JAN27FUT', 'CDS')).toBeNull()
    expect(marketDayOf(undefined, 'GOLD05FEB27FUT', 'MCX')).toBeNull()
    expect(marketDayOf(markets, 'SBIN', 'NSE')).toBeNull()
  })

  it('are found in words: a contract by its expiry, a share by its company', () => {
    expect(foundWords({ symbol: 'GOLDM05FEB27131000CE', exchange: 'MCX', name: 'GOLDM' })).toEqual({
      title: 'GOLDM 131000 CE',
      detail: 'MCX · 5 Feb 2027',
    })
    expect(foundWords({ symbol: 'USDINR27JAN2784.5CE', exchange: 'CDS', name: 'USDINR' })).toEqual({
      title: 'USDINR 84.5 CE',
      detail: 'CDS · 27 Jan 2027',
    })
    expect(foundWords({ symbol: 'SBIN', exchange: 'NSE', name: 'STATE BANK OF INDIA' })).toEqual({
      title: 'SBIN',
      detail: 'NSE · STATE BANK OF INDIA',
    })
    expect(foundWords({ symbol: 'NIFTY', exchange: 'NSE_INDEX', name: 'NIFTY' }).detail).toBe(
      'NSE INDEX'
    )
  })
})

describe('the snap vectors', () => {
  it('reads every case of the group', () => {
    expect(levels.length).toBeGreaterThanOrEqual(8)
    expect(prices.length).toBeGreaterThanOrEqual(6)
  })

  it.each(levels)('$id: level $level on tick $tick', (vector) => {
    const edges = levelEdges(vector.level)
    expect(edges ? paiseText(edges.up) : null).toBe(vector.up)
    expect(edges ? paiseText(edges.down) : null).toBe(vector.down)
    const snapped = tickEdges(vector.level, vector.tick)
    expect(snapped ? snapped.map(paiseText) : null).toEqual(vector.checks_at)
  })

  it.each(prices)('$id: price $price', (vector) => {
    const paise = paiseOf(number(vector.price))
    expect(paise).toBe(vector.paise)
    if (vector.shown) expect(levelFrom(number(vector.price))).toBe(vector.shown)
  })
})

describe('what the form says about a level', () => {
  it('says where a level off the tick is met, by the check’s direction', () => {
    expect(checksAtWords('NSE', 'crosses_above', '100.03', '0.05')).toBe(
      'Checks at ₹100.05 (nearest tick)'
    )
    expect(checksAtWords('NSE', 'at_or_below', '100.03', '0.05')).toBe(
      'Checks at ₹100.00 (nearest tick)'
    )
    expect(checksAtWords('NSE', 'crosses', '1420.797', '0.05')).toBe(
      'Checks at ₹1,420.80 going up and ₹1,420.75 going down (nearest ticks)'
    )
  })

  it('reads a level on the tick back as it will be read, in points for an index', () => {
    expect(checksAtWords('NSE', 'crosses_above', '1,399.8', '0.05')).toBe('Checks at ₹1,399.80')
    expect(checksAtWords('NSE_INDEX', 'crosses_above', '25900', tickOf('NSE_INDEX', null))).toBe(
      'Checks at 25,900.00'
    )
  })

  it('reads a level with the tick not known yet as it will be read, never "nearest tick"', () => {
    expect(checksAtWords('NSE', 'crosses_above', '100.005', null)).toBe('Checks at ₹100.01')
    expect(checksAtWords('NSE', 'crosses_below', '100.005', null)).toBe('Checks at ₹100.00')
  })

  it('takes plain digits only: commas and one point, nothing a parser might read differently', () => {
    for (const text of ['25900', '1,00,000.50', '100.', '.5', ' 812.40 ', '']) {
      expect(plainNumber(text)).toBe(true)
    }
    for (const text of [
      '1e3',
      '1E3',
      '1_000',
      '१२३',
      '૧૨૩',
      '٣',
      '1.2.3',
      '-5',
      '+5',
      '.',
      '0x10',
    ]) {
      expect(plainNumber(text)).toBe(false)
    }
  })

  it('says nothing for a level that is not a number above 0', () => {
    for (const level of ['', '0', 'abc', '1.2.3', '-5']) {
      expect(checksAtWords('NSE', 'crosses_above', level, '0.05')).toBeNull()
    }
  })

  it('warns when a crossing would wait for the price to come back first', () => {
    expect(priceNote('NIFTY', 'NSE_INDEX', 'crosses_above', '25900', 25903.15)).toEqual({
      warn: true,
      text: "NIFTY is already at or above 25,900.00. 'Crosses above' waits for it to fall below and come back; 'Is at or above' fires at once.",
    })
    expect(priceNote('SBIN', 'NSE', 'crosses_below', '100', 99.95)?.warn).toBe(true)
    expect(priceNote('SBIN', 'NSE', 'crosses_above', '100', 99.95)).toBeNull()
    // At the level itself a crossing waits too: the price must leave it first.
    expect(priceNote('SBIN', 'NSE', 'crosses_above', '100', 100)?.warn).toBe(true)
    expect(priceNote('SBIN', 'NSE', 'crosses_below', '100', 100)?.warn).toBe(true)
    expect(priceNote('SBIN', 'NSE', 'crosses_below', '100', 100.05)).toBeNull()
    expect(priceNote('SBIN', 'NSE', 'crosses', '100', 100.05)).toBeNull()
  })

  it('says a level check would fire at once', () => {
    expect(priceNote('SBIN', 'NSE', 'at_or_above', '100', 100.05)).toEqual({
      warn: false,
      text: 'SBIN is at or above ₹100.00 now, so this fires at once.',
    })
    expect(priceNote('SBIN', 'NSE', 'at_or_below', '100', 100.05)).toBeNull()
  })

  it('takes an index’s tick as hundredths and refuses a tick that is not a number', () => {
    expect(tickOf('NSE_INDEX', '0.05')).toBe('0.01')
    expect(tickOf('NFO', 0.05)).toBe('0.05')
    expect(tickOf('NSE', null)).toBeNull()
    expect(tickOf('NSE', 'x')).toBeNull()
  })
})

describe('a time alert’s preview (review L2)', () => {
  const at1442 = Date.UTC(2026, 9, 28, 9, 12, 31) // 14:42:31 in India
  const WHAT = 'last price, the change on the day and today’s high and low.'

  it('takes a time as ahead only while it is later today in India', () => {
    expect(aheadToday('14:45', at1442)).toBe(true)
    expect(aheadToday('14:42', at1442)).toBe(false) // saved now, the service waits a day
    expect(aheadToday('09:20', at1442)).toBe(false)
    expect(aheadToday('00:30', Date.UTC(2026, 9, 27, 18, 45))).toBe(true) // 00:15 in India
    expect(aheadToday('', at1442)).toBe(false)
  })

  it('says today for Once while the time is ahead, else the next day', () => {
    expect(timePreview('NIFTY', '14:45', 'trading', true, { ahead: true })).toBe(
      `Sends once, at 14:45 today, or on the next trading day if today is not one: NIFTY’s ${WHAT}`
    )
    expect(timePreview('NIFTY', '09:20', 'trading', true, { ahead: false })).toBe(
      `Sends once, at 09:20 on the next trading day: NIFTY’s ${WHAT}`
    )
    expect(timePreview('NIFTY', '14:45', 'expiry', true, { ahead: true })).toBe(
      `Sends once, at 14:45 on NIFTY’s next expiry day, today if it is one: its ${WHAT}`
    )
    expect(timePreview('NIFTY', '09:20', 'expiry', true)).toBe(
      `Sends once, at 09:20 on NIFTY’s next expiry day: its ${WHAT}`
    )
    expect(timePreview('NIFTY', '14:45', 'trading', false, { ahead: true })).toBe(
      `Sends at 14:45 on trading days: NIFTY’s ${WHAT}`
    )
  })

  it('gives a contract its one expiry day', () => {
    expect(timePreview('BANKNIFTY 58500 PE', '14:45', 'expiry', false, { contract: true })).toBe(
      `Sends at 14:45 on its expiry day: BANKNIFTY 58500 PE’s ${WHAT}`
    )
    expect(
      timePreview('BANKNIFTY 58500 PE', '14:45', 'expiry', true, { contract: true, ahead: true })
    ).toBe(`Sends once, at 14:45 on its expiry day: BANKNIFTY 58500 PE’s ${WHAT}`)
  })
})
