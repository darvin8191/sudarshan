/** M5.22, E29: what moment a line's bid and ask are of, by the real price store. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MarketDataManager, type SubscriptionMode } from '@/lib/MarketDataManager'
import { bookAtOf, bookKept, PAUSE_MS, TickPace, tickAtOf } from './tickTime'

const CALL = 'NIFTY29DEC2625300CE'
/** Mon 28 Dec 2026, 14:20:05 in India. */
const NOW = Date.UTC(2026, 11, 28, 8, 50, 5)

describe('the time of a price line', () => {
  it('is the tick’s own, by the broker’s clock, whatever this phone’s says', () => {
    const line = (data: object, updateSource: 'websocket' | 'rest' = 'websocket') =>
      tickAtOf({ symbol: CALL, exchange: 'NFO', data, lastUpdate: NOW, updateSource })
    expect(line({ timestamp: NOW + 180_000 })).toBe(NOW + 180_000)
    expect(line({})).toBe(NOW)
    for (const timestamp of ['2026-12-28 14:20:05', 0, 91_205])
      expect(line({ timestamp })).toBe(NOW)
    // A poll has no tick's time of its own: the line still holds the last tick's.
    expect(line({ timestamp: NOW - 60_000 }, 'rest')).toBe(NOW)
    expect(tickAtOf(undefined)).toBeNull()
    expect(tickAtOf({ symbol: CALL, exchange: 'NFO', data: {} })).toBeNull()
  })

  it('takes a side nobody quotes for a word of the book, and depth alone for none', () => {
    expect(bookAtOf({ ask_price: 0 }, NOW, undefined, 1)).toBe(NOW)
    expect(bookAtOf({ depth: { buy: [], sell: [] } }, NOW, undefined, 1)).toBeUndefined()
  })
})

describe('the pace of a socket’s ticks', () => {
  /** How late a tick is said to be that left at `own` and came at `here`, on this phone's clock. */
  const of = (pace: TickPace, own: number | null, here: number, epoch = 1) =>
    pace.note(own === null ? {} : ({ timestamp: own } as object), here, epoch)

  it.each([0, 180_000, -180_000])('says how late a tick comes on a phone %d ms off', (off) => {
    const pace = new TickPace()
    const late = [120, 80, 900, 80 + 34_000].map((way) => of(pace, NOW, NOW + way + off))
    expect(late).toEqual([0, 0, 820, 34_000])
  })

  it('starts afresh with a connection, and says nothing of a tick without a time of its own', () => {
    const pace = new TickPace()
    expect(of(pace, NOW, NOW + 100)).toBe(0)
    expect(of(pace, null, NOW + 60_000)).toBe(0)
    expect(of(pace, NOW, NOW + 30_100)).toBe(30_000)
    expect(of(pace, NOW, NOW + 30_100, 2)).toBe(0)
  })
})

describe('the bid and ask of the shared price store', () => {
  interface Inside {
    connectionEpoch: number
    fallbackMode: boolean
    apiKey: string | null
    fallbackPollingInterval: ReturnType<typeof setInterval> | null
    fetchMarketDataViaRest: () => Promise<void>
    handleMessage: (event: MessageEvent) => void
  }
  let manager: MarketDataManager
  let inside: Inside

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'], now: NOW })
    manager = MarketDataManager.getInstance()
    inside = manager as unknown as Inside
  })
  afterEach(() => {
    MarketDataManager.resetInstance()
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })

  const follow = (mode: SubscriptionMode) => manager.subscribe(CALL, 'NFO', mode, () => {})
  const held = () => manager.getCachedData(CALL, 'NFO')
  const tick = (at: number, data: object, symbol = CALL, exchange = 'NFO') => {
    vi.setSystemTime(at)
    const message = { type: 'market_data', symbol, exchange, data }
    inside.handleMessage(new MessageEvent('message', { data: JSON.stringify(message) }))
  }
  const index = (at: number) => tick(at, { ltp: 25_300 }, 'NIFTY', 'NSE_INDEX')
  /** Whether the call's bid and ask are still its book, as a screen asks after the last message. */
  const kept = () => bookKept(held(), inside.connectionEpoch, manager.getTickingSince())

  it('keep the time they came while the last price ticks on without them', () => {
    follow('Quote')
    tick(NOW, { ltp: 90, bid_price: 88.6, ask_price: 88.7 })
    expect(held()).toMatchObject({ bookAt: NOW, lastUpdate: NOW })
    tick(NOW + 40_000, { ltp: 95.9 })
    expect(held()).toMatchObject({
      bookAt: NOW,
      lastUpdate: NOW + 40_000,
      data: { ltp: 95.9, ask_price: 88.7 },
    })
    tick(NOW + 41_000, { ltp: 95.9, bid_price: 95.8, ask_price: 95.95 })
    expect(held()?.bookAt).toBe(NOW + 41_000)
  })

  it('lose it with the connection they came on: ticks were missed in between', () => {
    follow('Quote')
    tick(NOW, { ltp: 90, ask_price: 88.7 })
    inside.connectionEpoch += 1
    tick(NOW + 5_000, { ltp: 95.9 })
    expect(held()?.bookAt).toBeUndefined()
  })

  it('lose it once only the last price is followed, and keep it while anyone reads quotes', () => {
    const stops = [follow('LTP'), follow('Quote'), follow('Quote')]
    tick(NOW, { ltp: 90, ask_price: 88.7 })
    stops[1]()
    expect(held()?.bookAt).toBe(NOW)
    stops[2]()
    expect(held()).toMatchObject({ data: { ltp: 90 }, bookAt: undefined })
  })

  it('are its book for as long as the feed ticks, though the contract itself is quiet', () => {
    follow('Quote')
    expect([manager.getTickingSince(), kept()]).toEqual([null, false])
    tick(NOW, { ltp: 90, ask_price: 88.7 })
    expect(kept()).toBe(true)
    for (let ms = PAUSE_MS; ms <= 60_000; ms += PAUSE_MS) index(NOW + ms)
    expect([manager.getTickingSince(), kept()]).toEqual([NOW, true])
  })

  it('are not after the whole feed has paused, until the contract’s own next book', () => {
    follow('Quote')
    tick(NOW, { ltp: 90, ask_price: 88.7 })
    const back = NOW + 45_000
    index(back) // another instrument is the first to tick again
    expect([manager.getTickingSince(), kept()]).toEqual([back, false])
    tick(back + 100, { ltp: 95.9 }) // its last price first
    expect(kept()).toBe(false)
    tick(back + 200, { ltp: 95.9, ask_price: 95.95 })
    expect(kept()).toBe(true)
  })

  it('are again with the contract’s own first tick after a pause, though the clock ticks on', () => {
    follow('Quote')
    tick(NOW, { ltp: 90, ask_price: 88.7 })
    // A millisecond passes at every look at the clock, within one message too.
    let now = NOW + 45_000
    vi.spyOn(Date, 'now').mockImplementation(() => now++)
    const message = {
      type: 'market_data',
      symbol: CALL,
      exchange: 'NFO',
      data: { ask_price: 95.95 },
    }
    inside.handleMessage(new MessageEvent('message', { data: JSON.stringify(message) }))
    vi.mocked(Date.now).mockRestore()
    expect(kept()).toBe(true)
  })

  it('are not once its ticks have come without them for ten seconds, nor on a new connection', () => {
    follow('Quote')
    tick(NOW, { ltp: 90, ask_price: 88.7 })
    tick(NOW + PAUSE_MS, { ltp: 91 })
    expect(kept()).toBe(true)
    tick(NOW + PAUSE_MS + 1, { ltp: 91.5 })
    expect(kept()).toBe(false)
    tick(NOW + PAUSE_MS + 2, { ltp: 91.5, ask_price: 91.6 })
    expect(kept()).toBe(true)
    inside.connectionEpoch += 1
    expect(kept()).toBe(false)
  })

  it('take a poll’s time when it answers a bid and an ask', async () => {
    const data = { ltp: 96, bid: 95.9, ask: 96.05 }
    const results = [{ symbol: CALL, exchange: 'NFO', data }]
    const answers: Record<string, object> = {
      '/auth/csrf-token': { csrf_token: 'csrf' },
      '/api/v1/multiquotes': { status: 'success', results },
    }
    const answer = async (url: string) => new Response(JSON.stringify(answers[url]))
    vi.stubGlobal('fetch', vi.fn(answer))
    follow('Quote')
    tick(NOW, { ltp: 90, ask_price: 88.7 })
    Object.assign(inside, { fallbackMode: true, apiKey: 'test-only' })
    vi.setSystemTime(NOW + 9_000)
    await inside.fetchMarketDataViaRest()
    expect(held()).toMatchObject({
      bookAt: NOW + 9_000,
      updateSource: 'rest',
      data: { ask_price: 96.05 },
    })
    expect(kept()).toBe(false) // a poll says nothing of what changes after it
  })
})
