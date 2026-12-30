import { describe, expect, it, vi } from 'vitest'
import type { LiveStatus } from '@/lib/trading/liveStatus'
import type { PhoneTick } from './phoneChart'
import { closeToMeasure, PriceStore, tickLine } from './prices'

/** UTC seconds for a time of day in India on Tuesday 20 October 2026. */
const ist = (h: number, mi: number, s = 0) => Date.UTC(2026, 9, 20, h, mi, s) / 1000 - 19_800

const tick = (
  ltp: number,
  polled: boolean,
  time: number | null = null,
  tradeTime: number | null = null
): PhoneTick => ({
  ltp,
  time,
  tradeTime,
  at: (time ?? ist(10, 0)) * 1000,
  polled,
})

const status = (line: LiveStatus['line'], opensAt: number | null = null): LiveStatus => ({
  line,
  lastTickAt: null,
  lastUpdateAt: null,
  lastTickTime: null,
  staleAfterMs: 15_000,
  opensAt,
})

describe('PriceStore', () => {
  /** A frame clock a test turns by hand. */
  function frames() {
    const queued: Array<() => void> = []
    return {
      schedule: (run: () => void) => {
        queued.push(run)
      },
      paint: () => {
        for (const run of queued.splice(0)) run()
      },
      waiting: () => queued.length,
    }
  }

  it('tells its readers about every price, and keeps the last one the stream sent', () => {
    const frame = frames()
    const store = new PriceStore(frame.schedule)
    const heard = vi.fn()
    const off = store.subscribe(heard)
    expect(store.get()).toEqual({ tick: null, streamed: null, depth: null, oi: null, granted: null })

    const first = tick(100, false, ist(10, 0, 1))
    store.set(first)
    frame.paint()
    // A quote standing in for the stream changes the price, not the last tick.
    const quote = tick(100.5, true)
    store.set(quote)
    frame.paint()
    expect(store.get()).toMatchObject({ tick: quote, streamed: first })
    expect(heard).toHaveBeenCalledTimes(2)

    off()
    store.set(tick(101, false))
    frame.paint()
    expect(heard).toHaveBeenCalledTimes(2)
  })

  it('renders a burst of ticks between two paints once, at the last price', () => {
    const frame = frames()
    const store = new PriceStore(frame.schedule)
    const seen: number[] = []
    store.subscribe(() => seen.push(store.get().tick?.ltp ?? 0))
    for (const ltp of [100, 100.05, 100.1, 100.15]) store.set(tick(ltp, false))
    // The value is current at once; the readers hear at the next paint.
    expect(store.get().tick?.ltp).toBe(100.15)
    expect(seen).toEqual([])
    expect(frame.waiting()).toBe(1)
    frame.paint()
    expect(seen).toEqual([100.15])
    store.set(tick(100.2, false))
    frame.paint()
    expect(seen).toEqual([100.15, 100.2])
  })

  it('hands back the same object until something changes, as a store for React must', () => {
    const store = new PriceStore()
    store.set(tick(100, false))
    expect(store.get()).toBe(store.get())
  })
})

describe('tickLine', () => {
  it("gives the exchange's time of the last tick, in India time", () => {
    expect(tickLine(tick(100, false, ist(10, 15, 32)), status({ kind: 'live' }))).toBe(
      'Last tick 10:15:32'
    )
  })

  it('falls back to when the tick arrived when the feed sent no time', () => {
    const arrived: PhoneTick = {
      ltp: 100,
      time: null,
      tradeTime: null,
      at: ist(11, 2, 3) * 1000,
      polled: false,
    }
    expect(tickLine(arrived, null)).toBe('Last tick 11:02:03')
  })

  it('names the last trade where the feed says when it was, so a moving book is not taken for trading', () => {
    const book = tick(100, false, ist(10, 42, 20), ist(10, 31, 2))
    expect(tickLine(book, status({ kind: 'live' }))).toBe('Last trade 10:31:02')
    // An index is computed, not traded: its line is the last tick.
    const index = tick(25_000, false, ist(10, 42, 20), ist(10, 42, 20))
    expect(tickLine(index, status({ kind: 'live' }), Date.now(), false)).toBe('Last tick 10:42:20')
  })

  it('says when a closed market opens, or that the prices are from the last session', () => {
    const now = ist(18, 0) * 1000
    expect(tickLine(null, status({ kind: 'closed' }, ist(9, 15) + 86_400), now)).toBe(
      'Opens Wed 09:15'
    )
    expect(tickLine(null, status({ kind: 'closed' }, ist(9, 15)), ist(8, 0) * 1000)).toBe(
      'Opens at 09:15'
    )
    expect(tickLine(null, status({ kind: 'closed' }))).toBe('Prices from the last session')
    // A snapshot the feed sends after hours does not displace when it opens.
    const evening = tick(100, false, ist(19, 30, 3))
    expect(tickLine(evening, status({ kind: 'closed' }, ist(9, 15) + 86_400), now)).toBe(
      'Opens Wed 09:15'
    )
  })

  it('waits for the first tick in an open market', () => {
    expect(
      tickLine(null, status({ kind: 'connecting', at: null, stale: false, again: false }))
    ).toBe('Waiting for the first tick')
  })

  // v0.25.0 phone review L1: a contract stopped on its expiry day will never tick again.
  it('never waits for a tick on a contract stopped on its expiry day', () => {
    const stopped = status({ kind: 'closed', stoppedAt: ist(15, 30) * 1000 })
    expect(tickLine(null, stopped, ist(15, 35) * 1000)).toBe('Last price before its stop')
    // A trade streamed before the stop stays named, as before.
    const last = tick(21.5, false, ist(15, 29, 58), ist(15, 29, 58))
    expect(tickLine(last, stopped, ist(15, 35) * 1000)).toBe('Last trade 15:29:58')
  })
})

describe('the book and open interest in the price store (C9)', () => {
  const book = (bid: number) => ({
    bids: [{ price: bid, qty: 650 }],
    asks: [{ price: bid + 0.05, qty: 1_300 }],
    ltp: bid,
  })

  it('draws a burst of book frames and ticks once, at the next frame, with the newest of each', () => {
    const queued: Array<() => void> = []
    const store = new PriceStore((run) => queued.push(run))
    const heard = vi.fn()
    store.subscribe(heard)
    store.setDepth(book(100))
    store.set(tick(100.05, false))
    store.setDepth(book(100.1))
    expect(queued).toHaveLength(1)
    for (const run of queued.splice(0)) run()
    expect(heard).toHaveBeenCalledTimes(1)
    expect(store.get().depth?.bids[0].price).toBe(100.1)
    expect(store.get().tick?.ltp).toBe(100.05)
  })

  it('keeps the last open interest through a frame that only moved the book', () => {
    const store = new PriceStore(() => {})
    store.set({ ...tick(140, false), oi: 1_200_000 })
    store.set(tick(140.05, false))
    expect(store.get().oi).toBe(1_200_000)
    store.set({ ...tick(140.1, false), oi: 1_200_650 })
    expect(store.get().oi).toBe(1_200_650)
  })
})

describe('what the change of a chart is measured from (E43)', () => {
  it.each([
    ['an index not worked out yet, in the pre-open', true, 13.1, 9, 5, null],
    ['the same just after the open', true, 13.1, 9, 17, null],
    ['an index back on its close later in the day', true, 13.1, 9, 20, 13.1],
    ['an index worked out already', true, 13.24, 9, 5, 13.1],
    ['a share that stands on its close', false, 13.1, 9, 5, 13.1],
  ])('%s', (_what, index, ltp, hour, minute, from) => {
    expect(closeToMeasure(index, ltp, 13.1, ist(hour, minute) * 1000)).toBe(from)
  })
})
