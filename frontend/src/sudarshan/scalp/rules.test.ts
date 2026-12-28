import { describe, expect, it } from 'vitest'
import type { SymbolData } from '@/lib/MarketDataManager'
import { STALE_MS } from '@/sudarshan/dashboard/live'
import {
  type AskFacts,
  askOf,
  askReasons,
  clampLots,
  INDICES,
  indexOf,
  JUST_CLOSED_MS,
  JUST_MOVED_MS,
  kindFor,
  limitFor,
  lotCap,
  marketOffered,
  mayBuy,
  nextAtm,
  priceState,
  slippageRupees,
} from './rules'

const STRIKES = Array.from({ length: 21 }, (_, i) => 25_400 + i * 50)
/** Mon 16 Nov 2026, 10:42:05 in India. */
const NOW = Date.UTC(2026, 10, 16, 5, 12, 5)
const OPENED = Date.UTC(2026, 10, 16, 3, 45, 0)
const CLOSES = Date.UTC(2026, 10, 17, 10, 10, 0)

describe('the indices offered', () => {
  it('names NIFTY, BANKNIFTY and SENSEX, each on its own F&O exchange, and nothing else', () => {
    expect(INDICES.map((each) => `${each.exchange}:${each.underlying}`)).toEqual([
      'NFO:NIFTY',
      'NFO:BANKNIFTY',
      'BFO:SENSEX',
    ])
    expect(indexOf('banknifty')?.exchange).toBe('NFO')
    expect(indexOf('RELIANCE')).toBeNull()
    expect(indexOf(null)).toBeNull()
  })
})

describe('the at-the-money strike', () => {
  it('starts on the strike nearest the index', () => {
    expect(nextAtm(STRIKES, 25_912.35, null)).toBe(25_900)
    expect(nextAtm(STRIKES, 25_930, null)).toBe(25_950)
  })

  it('stays until the index is a tenth of a strike past the middle, both ways', () => {
    // The middle of 25,900 and 25,950 is 25,925; a tenth of the gap is 5 points.
    expect(nextAtm(STRIKES, 25_926, 25_900)).toBe(25_900)
    expect(nextAtm(STRIKES, 25_930, 25_900)).toBe(25_900)
    expect(nextAtm(STRIKES, 25_930.05, 25_900)).toBe(25_950)
    expect(nextAtm(STRIKES, 25_924, 25_950)).toBe(25_950)
    expect(nextAtm(STRIKES, 25_919.95, 25_950)).toBe(25_900)
  })

  it('does not flip while the index crosses the middle and back', () => {
    let shown: number | null = 25_900
    const seen = new Set<number | null>()
    for (const spot of [25_924.9, 25_925.1, 25_924.8, 25_926.4, 25_923.7, 25_928, 25_922]) {
      shown = nextAtm(STRIKES, spot, shown)
      seen.add(shown)
    }
    expect([...seen]).toEqual([25_900])
  })

  it('follows a jump of several strikes at once', () => {
    expect(nextAtm(STRIKES, 26_110, 25_900)).toBe(26_100)
    expect(nextAtm(STRIKES, 25_530, 25_900)).toBe(25_550)
  })

  it('keeps what it has with no index, and lets go of a strike the ladder lacks', () => {
    expect(nextAtm(STRIKES, null, 25_900)).toBe(25_900)
    expect(nextAtm(STRIKES, null, null)).toBeNull()
    expect(nextAtm(STRIKES, 25_912, 58_000)).toBe(25_900)
    expect(nextAtm([], 25_912, 25_900)).toBeNull()
  })
})

describe('the limit of a buy', () => {
  it('is the ask and the step, up to the next tick, never under it', () => {
    expect(limitFor(102.4, 0.5, 0.05)).toBe(102.9)
    expect(limitFor(102.4, 0, 0.05)).toBe(102.4)
    expect(limitFor(102.4, 0.02, 0.05)).toBe(102.45)
    expect(limitFor(0.05, 0.25, 0.05)).toBe(0.3)
    expect(limitFor(94.4625, 0.001, 0.0025)).toBe(94.465)
  })

  it('takes a five-paise tick when the contract names none, and no negative step', () => {
    expect(limitFor(10.01, 0, null)).toBe(10.05)
    expect(limitFor(10, -5, 0.05)).toBe(10)
  })

  it('says what it allows over the ask in rupees, for the whole quantity', () => {
    expect(slippageRupees(102.4, 102.9, 65)).toBe(32.5)
    expect(slippageRupees(102.4, 102.9, 130)).toBe(65)
    expect(slippageRupees(102.4, 102.4, 65)).toBe(0)
    expect(slippageRupees(102.9, 102.4, 65)).toBe(0)
  })
})

describe('the lots of one order', () => {
  it('is held to the freeze quantity in whole lots, and to the terminal’s 20', () => {
    expect(lotCap(65, 1800)).toBe(20) // 27 lots by the exchange, 20 by the terminal
    expect(lotCap(30, 600)).toBe(20)
    expect(lotCap(65, 900)).toBe(13) // 845, never 13.8 lots
  })

  it('keeps the terminal’s cap with no freeze quantity, and orders nothing with no lot size', () => {
    expect(lotCap(65, 0)).toBe(20)
    expect(lotCap(65, 1)).toBe(20)
    expect(lotCap(65, null)).toBe(20)
    expect(lotCap(null, 1800)).toBe(0)
    expect(lotCap(0, 1800)).toBe(0)
  })

  it('holds a figure inside it', () => {
    expect(clampLots(3, 20)).toBe(3)
    expect(clampLots(0, 20)).toBe(1)
    expect(clampLots(99, 13)).toBe(13)
    expect(clampLots(Number.NaN, 13)).toBe(1)
    expect(clampLots(3, 0)).toBe(0)
  })
})

describe('a market order', () => {
  it('is offered on the coming month’s expiries, and a farther one goes as a limit', () => {
    expect(marketOffered('2026-11-17', NOW)).toBe(true)
    expect(marketOffered('2026-12-21', NOW)).toBe(true) // 35 days
    expect(marketOffered('2026-12-22', NOW)).toBe(false)
    expect(kindFor('MARKET', '2026-12-29', NOW)).toBe('LIMIT')
    expect(kindFor('MARKET', '2026-11-24', NOW)).toBe('MARKET')
    expect(kindFor('LIMIT', '2026-11-24', NOW)).toBe('LIMIT')
  })
})

describe('whose word the ask is', () => {
  const READ = NOW - 40_000
  const feed = { epoch: 3, since: NOW - 600_000 }
  const chain = { asOf: READ, askedAt: READ - 300 }
  const line = (over: Partial<SymbolData> = {}): SymbolData => ({
    symbol: 'TESTCE',
    exchange: 'NFO',
    data: {},
    updateSource: 'websocket',
    connectionEpoch: 3,
    lastUpdate: NOW - 100,
    bookAt: NOW - 200,
    ...over,
  })
  const [TICKED, AS_READ, BOTH] = [
    { ask: 102.4, askTicked: true, askRead: false },
    { ask: 102.4, askTicked: false, askRead: true },
    { ask: 102.4, askTicked: true, askRead: true },
  ]
  const of = (leg: typeof TICKED, held?: SymbolData, over: Partial<typeof chain> = {}) => {
    const { askAt, current } = askOf(leg, held, { ...chain, ...over }, feed, NOW)
    return [askAt, current]
  }

  it('a tick’s, until the next one, however long the contract is quiet', () => {
    expect(of(TICKED, line())).toEqual([NOW - 200, true])
    const quiet = { lastUpdate: NOW - 300_000, bookAt: NOW - 300_000 }
    expect(of(TICKED, line(quiet))).toEqual([NOW - 300_000, true])
  })

  it('a tick’s no more once a change can have been missed', () => {
    const doubted = (over: Partial<SymbolData>) => expect(of(TICKED, line(over))[1]).toBe(false)
    doubted({ connectionEpoch: 2 }) // another connection
    doubted({ updateSource: 'rest', connectionEpoch: undefined }) // a poll
    doubted({ bookAt: NOW - 100 - STALE_MS - 1 }) // its later ticks came without an ask
    doubted({ bookAt: undefined })
    doubted({ lastUpdate: feed.since - 1, bookAt: feed.since - 1 }) // the feed paused since
    doubted({ behind: STALE_MS + 1 }) // it came late, as every tick on a weak link does
    expect(of(TICKED)).toEqual([null, false])
  })

  it('the chain’s, for as long as its read is fresh, and never by a tick’s time', () => {
    expect(of(AS_READ, line())).toEqual([READ, false])
    expect(of(AS_READ, line(), { askedAt: NOW - 4_000 })).toEqual([READ, true])
    expect(of(TICKED, line({ connectionEpoch: 2 }), { askedAt: NOW - 100 })[1]).toBe(false)
  })

  it('both’s: a read since says what the last tick said, so it stands as a tick’s', () => {
    const quiet = { lastUpdate: READ - 90_000, bookAt: READ - 90_000 }
    expect(of(BOTH, line(quiet))).toEqual([READ, true])
  })
})

const LIVE: AskFacts = {
  ask: 102.4,
  askAt: NOW - 200,
  current: true,
  feedTickAt: NOW - 100,
  connected: true,
  marketOpen: true,
  openedAt: OPENED,
  stopsAt: CLOSES,
}

describe('whether a price can be bought at', () => {
  it('is current while its ticks arrive', () => {
    expect(priceState(LIVE, NOW)).toEqual({ kind: 'ok' })
  })

  it('is current for a quiet contract on a feed that ticks: its book has not changed', () => {
    expect(priceState({ ...LIVE, askAt: NOW - 50_000 }, NOW)).toEqual({ kind: 'ok' })
  })

  it('is old when the whole feed has gone silent, when the socket is down, and says from when', () => {
    const silent = { ...LIVE, askAt: NOW - 12_000, feedTickAt: NOW - STALE_MS - 1 }
    expect(priceState(silent, NOW)).toEqual({ kind: 'old', at: NOW - 12_000 })
    expect(priceState({ ...LIVE, connected: false }, NOW)).toEqual({ kind: 'old', at: NOW - 200 })
    expect(priceState({ ...LIVE, feedTickAt: null }, NOW).kind).toBe('old')
  })

  it('is old when whoever says it can not be believed now, and when its time is not known', () => {
    const doubted = { ...LIVE, askAt: NOW - 40_000, current: false }
    expect(priceState(doubted, NOW)).toEqual({ kind: 'old', at: NOW - 40_000 })
    expect(priceState({ ...LIVE, askAt: null }, NOW)).toEqual({ kind: 'old', at: null })
  })

  it('is old for a price from before today’s open, however lively the feed', () => {
    const at = OPENED + 1_000
    const before = { ...LIVE, askAt: OPENED - 2_000, feedTickAt: at - 100 }
    expect(priceState(before, at)).toEqual({ kind: 'old', at: OPENED - 2_000 })
    expect(priceState({ ...before, askAt: OPENED + 500 }, at)).toEqual({ kind: 'ok' })
  })

  it('sells nothing with the market shut, the contract stopped or no ask', () => {
    const shut = priceState({ ...LIVE, marketOpen: false }, NOW)
    expect(shut).toEqual({ kind: 'closed' })
    const stopped = priceState(LIVE, CLOSES)
    expect(stopped).toEqual({ kind: 'stopped', at: CLOSES })
    const none = priceState({ ...LIVE, ask: null }, NOW)
    expect(none).toEqual({ kind: 'none' })
    expect(priceState({ ...LIVE, ask: 0 }, NOW)).toEqual({ kind: 'none' })
    expect([shut, stopped, none].map(mayBuy)).toEqual([false, false, false])
  })

  it('may be bought at, once said, when it is old or the hours are not read', () => {
    const hours = priceState({ ...LIVE, marketOpen: null }, NOW)
    expect(hours).toEqual({ kind: 'hours' })
    expect(mayBuy(hours)).toBe(true)
    expect(mayBuy({ kind: 'old', at: null })).toBe(true)
    // Not read, and not current either: that it is old is what matters.
    expect(priceState({ ...LIVE, marketOpen: null, connected: false }, NOW).kind).toBe('old')
  })
})

describe('when a press asks first', () => {
  const press = { asks: false, earlier: false, changedAt: null, pressedAt: NOW }

  it('sends at once only with the switch off and nothing to say', () => {
    expect(askReasons({ ...press, price: { kind: 'ok' } })).toEqual([])
    expect(askReasons({ ...press, asks: true, price: { kind: 'ok' } })).toEqual(['switch'])
  })

  it('asks with the switch off when the price is not current or the hours are not known', () => {
    expect(askReasons({ ...press, price: { kind: 'old', at: NOW - 20_000 } })).toEqual(['old'])
    expect(askReasons({ ...press, price: { kind: 'hours' } })).toEqual(['hours'])
  })

  it('asks after an earlier order that was never confirmed', () => {
    expect(askReasons({ ...press, earlier: true, price: { kind: 'ok' } })).toEqual(['earlier'])
  })

  it('asks when the button changed by itself just before the finger came down', () => {
    const moved = (ago: number) => askReasons({ ...press, changedAt: NOW - ago })
    expect(moved(0)).toEqual(['moved'])
    expect(moved(JUST_MOVED_MS - 1)).toEqual(['moved'])
    expect(moved(JUST_MOVED_MS)).toEqual([])
    // It changed after the touch and before the page handled it (a slow phone): what the page
    // then took for the button's is not what the finger saw.
    expect(moved(-30)).toEqual(['moved'])
    expect(moved(-450)).toEqual(['moved'])
  })

  it('asks for longer after something over the button has closed', () => {
    const closed = (ago: number) => askReasons({ ...press, closedAt: NOW - ago })
    expect(closed(JUST_MOVED_MS)).toEqual(['moved'])
    expect(closed(JUST_CLOSED_MS - 1)).toEqual(['moved'])
    expect(closed(JUST_CLOSED_MS)).toEqual([])
  })
})
