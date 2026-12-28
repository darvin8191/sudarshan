/**
 * M5.22, E29: the limit a buy goes at, from the ticks the Upstox adapter really sends.
 *
 * `sudarshan/proxy/tests/upstox_quote_ticks.json` is written and checked by the adapter's own test
 * from real protobuf frames. Here each tick goes through the real price store, the option chain's
 * model and this screen's rules, joined as `useQuickChain` joins them. The page's own tests push
 * ticks with an ask in them, which is why they passed while no tick of Upstox had one.
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MarketDataManager, type SymbolData } from '@/lib/MarketDataManager'
import { newestTickAt, tickingSince } from '@/sudarshan/books/feed'
import { type ChainSnapshot, chainModel } from '@/sudarshan/options/model'
import { askOf, limitFor, priceState } from './rules'

interface Tick {
  frame: string
  data: { symbol: string; exchange: string; ltp: number; timestamp: number }
}
const FILE = join(process.cwd(), '..', 'sudarshan', 'proxy', 'tests', 'upstox_quote_ticks.json')
const TICKS = JSON.parse(readFileSync(FILE, 'utf8')) as Tick[]
const { symbol, exchange, timestamp: AT } = TICKS[0].data
const STRIKE = 25_100

/** The chain as it was read a moment before the first tick: an ask of 89.20 (28 Dec 2026). */
const SNAPSHOT: ChainSnapshot = {
  as_of: AT - 200,
  exchange,
  underlying: 'NIFTY',
  expiry: '2026-10-27',
  expiry_ts: AT + 7 * 86_400_000,
  spot: STRIKE,
  strikes: [
    {
      strike: STRIKE,
      ce: { symbol, exchange, lot: 65, tick: 0.05, ltp: 89.1, bid: 89.05, ask: 89.2 },
    },
  ],
} as unknown as ChainSnapshot

describe('the ask on the Buy button, by Upstox’s own ticks', () => {
  let manager: MarketDataManager
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'], now: AT })
    manager = MarketDataManager.getInstance()
    manager.subscribe(symbol, exchange, 'Quote', () => {})
  })
  afterEach(() => {
    MarketDataManager.resetInstance()
    vi.useRealTimers()
  })

  const send = (data: object, instrument = { symbol, exchange }) => {
    // Signed in, as the store is before any tick comes.
    Object.assign(manager, { connectionState: 'authenticated' })
    const message = { type: 'market_data', ...instrument, mode: 2, data }
    const event = new MessageEvent('message', { data: JSON.stringify(message) })
    ;(manager as unknown as { handleMessage: (e: MessageEvent) => void }).handleMessage(event)
  }
  const index = () => send({ ltp: STRIKE }, { symbol: 'NIFTY', exchange: 'NSE_INDEX' })
  /** What the button says and whether its price is current, `now`, by a chain read at `asOf`. */
  const button = (now: number, asOf = SNAPSHOT.as_of) => {
    const line = manager.getCachedData(symbol, exchange) as SymbolData
    const epoch = manager.getState().connectionEpoch
    const lines = new Map([[`${exchange}:${symbol}`, line]])
    const snapshot = { ...SNAPSHOT, as_of: asOf }
    const { ce } = chainModel({ snapshot, lines, epoch, followed: null, now }).rows[0]
    if (!ce) throw new Error('the chain has a call')
    const ticking = { epoch, since: tickingSince() }
    const state = priceState(
      {
        ...askOf(ce, line, { asOf, askedAt: asOf }, ticking, now),
        feedTickAt: newestTickAt(),
        connected: true,
        marketOpen: true,
        openedAt: AT - 3_600_000,
        stopsAt: SNAPSHOT.expiry_ts,
      },
      now
    )
    return { limit: ce.ask === null ? null : limitFor(ce.ask, 0.5, 0.05), state: state.kind }
  }

  it('has an ask in every tick but an index’s, so the limit moves with it', () => {
    const seen = TICKS.map(({ frame, data }) => {
      send(data)
      return [frame, button(AT)]
    })
    expect(seen).toEqual([
      ['a trade and the book', { limit: 102.05, state: 'ok' }],
      ['the book alone, moved', { limit: 96.4, state: 'ok' }],
      ['a trade alone', { limit: 96.4, state: 'ok' }],
      ['nobody sells', { limit: null, state: 'none' }],
      ['nobody quotes', { limit: null, state: 'none' }],
      ['the book again', { limit: 96.4, state: 'ok' }],
    ])
  })

  it('says a price is old when ticks move the last price and bring no ask', () => {
    // As Upstox's ticks were until v0.29.0: the last price of this second, the ask of the chain.
    const { ltp } = TICKS[0].data
    vi.setSystemTime(AT + 40_000)
    send({ ltp, timestamp: AT + 40_000 })
    expect(button(AT + 40_000)).toEqual({ limit: 89.7, state: 'old' })
    // Within seconds of a read the chain's own ask is as good as a tick's.
    expect(button(AT + 40_000, AT + 38_000)).toEqual({ limit: 89.7, state: 'ok' })
  })

  it('says so too when ticks that had an ask stop bringing one', () => {
    send(TICKS[0].data)
    expect(button(AT)).toEqual({ limit: 102.05, state: 'ok' })
    for (let s = 1; s <= 50; s += 1) {
      vi.setSystemTime(AT + s * 1_000)
      send({ ltp: 101.5 + s, timestamp: AT + s * 1_000 })
    }
    expect(button(AT + 50_000)).toEqual({ limit: 102.05, state: 'old' })
  })

  it('says so after Upstox was away, until the contract itself ticks again', () => {
    send(TICKS[0].data)
    vi.setSystemTime(AT + 45_000)
    index()
    expect(button(AT + 45_000)).toEqual({ limit: 102.05, state: 'old' })
    vi.setSystemTime(AT + 45_300)
    send({ ...TICKS[1].data, timestamp: AT + 45_300 })
    expect(button(AT + 45_300)).toEqual({ limit: 96.4, state: 'ok' })
  })

  it('says so of ticks that a weak link brings later and later, and names their own time', () => {
    // Each tick two seconds later than the one before it, and none of them missing.
    const states = []
    for (let s = 0; s <= 10; s += 1) {
      const [own, here] = [AT + s * 1_000, AT + 80 + s * 3_000]
      vi.setSystemTime(here)
      send({ ...TICKS[s % 2].data, timestamp: own })
      states.push(button(here).state)
    }
    expect(states).toEqual([...Array(6).fill('ok'), ...Array(5).fill('old')])
  })

  it('stands for a quiet contract while the feed ticks, however long ago its own tick was', () => {
    send(TICKS[0].data)
    for (let s = 5; s <= 300; s += 5) {
      vi.setSystemTime(AT + s * 1_000)
      index()
    }
    expect(button(AT + 300_000)).toEqual({ limit: 102.05, state: 'ok' })
  })
})
