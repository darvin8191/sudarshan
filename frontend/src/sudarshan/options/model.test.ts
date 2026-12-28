import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import type { SymbolData } from '@/lib/MarketDataManager'
import { black76Price } from '@/lib/optionGreeks'
import {
  BUILD_UP_WORDS,
  buildUpOf,
  type ChainModel,
  type ChainSnapshot,
  chainModel,
  maxPain,
  STREAM_LEAD_MS,
} from './model'
import vectors from './vectors.json'
import { atmStrike } from './window'

interface Case {
  name: string
  now: number
  snapshot: ChainSnapshot
  ticks: Record<string, { at: number; data: SymbolData['data'] }>
  followed?: number[]
  spot: number | null
  future: number | null
  expect: Record<string, unknown>
}

const CASES = vectors.cases as unknown as Case[]

function run(c: Case): ChainModel {
  const lines = new Map<string, SymbolData>()
  for (const [key, tick] of Object.entries(c.ticks)) {
    const [exchange, symbol] = key.split(':')
    lines.set(key, { symbol, exchange, data: tick.data, lastUpdate: tick.at })
  }
  return chainModel({
    snapshot: c.snapshot,
    lines,
    followed: c.followed ? new Set(c.followed) : null,
    spot: c.spot,
    future: c.future,
    now: c.now,
  })
}

/** Every key the vector names must match; a number to nine places. */
function holds(got: unknown, want: unknown, path: string) {
  if (typeof want === 'number') {
    expect(got, path).toBeTypeOf('number')
    expect(got as number, path).toBeCloseTo(want, 9)
  } else if (want === null || typeof want !== 'object') {
    expect(got, path).toBe(want)
  } else {
    expect(got, path).not.toBeNull()
    for (const [key, value] of Object.entries(want))
      holds((got as Record<string, unknown>)[key], value, `${path}.${key}`)
  }
}

describe('the chain model against its vectors', () => {
  it.each(CASES.map((c) => [c.name, c] as const))('%s', (_name, c) => {
    const model = run(c)
    const { rows, greeks, ...figures } = c.expect as {
      rows?: Record<string, unknown>
      greeks?: boolean
    } & Record<string, unknown>
    holds(model, figures, 'model')
    for (const [strike, want] of Object.entries(rows ?? {})) {
      const row = model.rows.find((each) => each.strike === Number(strike))
      holds(row, want, `row ${strike}`)
    }
    if (greeks !== undefined) {
      const worked = model.rows.flatMap((row) => [row.ce?.greeks, row.pe?.greeks])
      if (greeks) for (const each of worked) expect(Number.isFinite(each?.delta)).toBe(true)
      else for (const each of worked) expect(each).toBeNull()
    }
  })

  it('agrees with the wide page on max pain (cases from its own function)', () => {
    expect(vectors.maxPain.length).toBeGreaterThanOrEqual(3)
    for (const golden of vectors.maxPain) {
      const rows = golden.chain.map((row) => ({
        strike: row.strike,
        ceOi: row.ce_oi,
        peOi: row.pe_oi,
      }))
      expect(maxPain(rows, null)).toBe(golden.max_pain)
      expect(maxPain(rows, rows[0].strike)).toBe(golden.max_pain)
    }
  })
})

describe('the chain model', () => {
  const plain = CASES[0]

  it('never reads a missing previous open interest as 0', () => {
    const snapshot = structuredClone(plain.snapshot)
    delete snapshot.strikes[0].ce?.prev_oi
    const ce = run({ ...plain, snapshot }).rows[0].ce
    expect(ce?.oi).toBe(100)
    expect(ce?.oiChange).toBeNull()
    expect(ce?.oiChangePct).toBeNull()
    expect(ce?.buildUp).toBeNull()
  })

  it('works out IV and the Greeks for the followed strikes only, from the forward', () => {
    const model = run({ ...plain, followed: [110, 120, 130] })
    const by = new Map(model.rows.map((row) => [row.strike, row]))
    expect(by.get(100)?.ce?.greeks).toBeNull()
    expect(by.get(140)?.pe?.greeks).toBeNull()
    const atm = by.get(120)
    expect(atm?.ce?.greeks?.iv).toBeGreaterThan(0)
    expect(atm?.ce?.greeks?.delta).toBeGreaterThan(0)
    expect(atm?.pe?.greeks?.delta).toBeLessThan(0)
    expect(model.atmIv).toBeGreaterThan(0)
    // 110 and 130 are one strike from the money: two away is outside what is followed here.
    expect(model.skew).toBeNull()
    const whole = run(plain)
    expect(whole.skew).toBeCloseTo(
      (whole.rows[0].pe?.greeks?.iv ?? 0) - (whole.rows[4].ce?.greeks?.iv ?? 0),
      9
    )
  })

  it('keeps the broker IV beside its own and shows a price of 0 as no price', () => {
    const snapshot = structuredClone(plain.snapshot)
    const ce = snapshot.strikes[2].ce
    if (ce) Object.assign(ce, { iv: 11.8, ltp: 0, bid: 0, ask: 0 })
    const model = run({ ...plain, snapshot })
    const leg = model.rows[2].ce
    expect(leg?.brokerIv).toBe(11.8)
    expect(leg?.ltp).toBeNull()
    expect(leg?.greeks).toBeNull()
    expect(model.expectedMove).toBeNull()
    // The strikes beside the money agree, so they stand in for its pair (OpenAlgo's rule).
    expect(model.forwardFrom).toBe('parity')
  })

  it('has no spot, forward, walls or at-the-money strike when nobody sent a price', () => {
    const model = run({ ...plain, snapshot: { ...plain.snapshot, spot: null } })
    expect(model.spot).toBeNull()
    expect(model.atm).toBeNull()
    expect(model.forward).toBeNull()
    expect(model.callWall).toBeNull()
    expect(model.maxPain).toBe(120)
    expect(model.rows.every((row) => !row.atm)).toBe(true)
  })

  it('names the four build-ups and nothing for a figure that did not move', () => {
    expect(buildUpOf(1, 1)).toBe('long_buildup')
    expect(buildUpOf(-1, 1)).toBe('short_buildup')
    expect(buildUpOf(1, -1)).toBe('short_covering')
    expect(buildUpOf(-1, -1)).toBe('long_unwinding')
    for (const pair of [
      [0, 1],
      [1, 0],
      [null, 1],
      [1, null],
    ] as const)
      expect(buildUpOf(pair[0], pair[1])).toBeNull()
    expect(BUILD_UP_WORDS.short_covering).toBe('Short covering')
  })

  it('says when no followed leg has had its open interest from a tick', () => {
    expect(run(plain).oiFromSnapshot).toBe(true)
    const ticking = run({
      ...plain,
      ticks: { 'NFO:TEST120CE': { at: plain.now, data: { oi: 310 } } },
    })
    expect(ticking.oiFromSnapshot).toBe(false)
    const priceOnly = run({
      ...plain,
      ticks: { 'NFO:TEST120CE': { at: plain.now, data: { ltp: 6.5 } } },
    })
    expect(priceOnly.oiFromSnapshot).toBe(true)
  })

  it('has no max pain without any open interest', () => {
    expect(maxPain([{ strike: 100, ceOi: null, peOi: 0 }], 100)).toBeNull()
  })
})

/**
 * M11.3, E29: a tick against the snapshot, which is read once a minute. The bid and ask go by the
 * tick that brought them, a read never takes a price back in time, and this phone's clock has no
 * say in either.
 */
describe('the newer of a tick and the snapshot', () => {
  const READ = at('2026-12-28T14:20:00')
  const [EPOCH, KEY] = [4, 'NFO:TEST120CE']
  const snapshot = pairs([[120, 89.1, 60]], 120, at('2026-12-29T15:30'))
  Object.assign(snapshot, { as_of: READ })
  Object.assign(snapshot.strikes[0].ce ?? {}, { bid: 89.05, ask: 89.2 })

  const leg = (over: Partial<SymbolData>) => {
    const line = { symbol: 'TEST120CE', exchange: 'NFO', data: {}, ...over }
    const lines = new Map([[KEY, { updateSource: 'websocket', connectionEpoch: EPOCH, ...line }]])
    const model = chainModel({
      snapshot,
      lines: lines as ReadonlyMap<string, SymbolData>,
      epoch: EPOCH,
      followed: null,
      now: READ + 40_000,
    })
    const { ltp, bid, ask } = model.rows[0].ce ?? {}
    return { ltp, bid, ask }
  }
  const moved = { ltp: 95.9, bid_price: 95.85, ask_price: 95.95 }
  const TICKED = { ltp: 95.9, bid: 95.85, ask: 95.95 }
  const AS_READ = { ltp: 89.1, bid: 89.05, ask: 89.2 }

  it('takes the bid and ask of a tick, and never one that an earlier tick brought', () => {
    const late = READ + 40_000
    expect(leg({ data: moved, lastUpdate: late, bookAt: late })).toEqual(TICKED)
    // The last price ticked now; its bid and ask are of long before the read.
    const stale = leg({ data: moved, lastUpdate: late, bookAt: READ - 60_000 })
    expect(stale).toEqual({ ...AS_READ, ltp: 95.9 })
    expect(leg({ data: { ltp: 95.9 }, lastUpdate: late })).toEqual({ ...AS_READ, ltp: 95.9 })
  })

  it('shows a side nobody quotes as none, not as the snapshot had it', () => {
    const late = READ + 5_000
    const data = { ...moved, ask_price: 0 }
    expect(leg({ data, lastUpdate: late, bookAt: late })).toEqual({ ...TICKED, ask: null })
  })

  it('keeps the tick of a second ago when the chain is read again', () => {
    const earlier = (ms: number, over: Partial<SymbolData> = {}) =>
      leg({ data: moved, lastUpdate: READ - ms, bookAt: READ - ms, ...over })
    expect(earlier(1_000)).toEqual(TICKED)
    expect(earlier(STREAM_LEAD_MS)).toEqual(AS_READ) // its ticks stopped: the read puts it right
    // After a reconnect ticks were missed, and a poll is only as new as its own time.
    expect(earlier(1_000, { connectionEpoch: EPOCH - 1 })).toEqual(AS_READ)
    const polled = { updateSource: 'rest', connectionEpoch: undefined } as const
    expect(earlier(1_000, polled)).toEqual(AS_READ)
  })

  it('says who the ask is from, so that one’s time is never taken for the other’s', () => {
    const says = (at: number, ask_price?: number, read = 89.2) => {
      const of = structuredClone(snapshot)
      Object.assign(of.strikes[0].ce ?? {}, { ask: read })
      const line = { symbol: 'TEST120CE', exchange: 'NFO', data: { ask_price }, lastUpdate: at }
      const held = { ...line, updateSource: 'websocket', connectionEpoch: EPOCH, bookAt: at }
      const lines = new Map([[KEY, held as SymbolData]])
      const { rows } = chainModel({ snapshot: of, lines, epoch: EPOCH, followed: null, now: READ })
      const { ask, askTicked, askRead } = rows[0].ce ?? {}
      return { ask, askTicked, askRead }
    }
    expect(says(READ + 5_000, 95.95)).toEqual({ ask: 95.95, askTicked: true, askRead: false })
    expect(says(READ - 60_000, 95.95)).toEqual({ ask: 89.2, askTicked: false, askRead: true })
    // Quiet for longer than the lead, and the read says the same: the tick's word stands.
    expect(says(READ - 60_000, 89.2)).toEqual({ ask: 89.2, askTicked: true, askRead: true })
    expect(says(READ + 5_000, 0)).toEqual({ ask: null, askTicked: false, askRead: false })
    expect(says(READ + 5_000, undefined, 0)).toMatchObject({ ask: null, askRead: false })
  })

  it('goes by the tick’s own time on a phone whose clock is three minutes slow', () => {
    const own = READ + 20_000
    const here = own - 180_000
    const data = { ...moved, timestamp: own as unknown as string }
    expect(leg({ data, lastUpdate: here, bookAt: own })).toEqual(TICKED)
  })
})

const YEAR_MS = 365 * 86_400_000
const at = (iso: string) => Date.parse(`${iso}+05:30`)

/** A made-up chain with one price a leg, 0 for a leg with none. */
function pairs(
  rows: ReadonlyArray<readonly [strike: number, ce: number, pe: number]>,
  spot: number,
  stopsAt: number
): ChainSnapshot {
  const leg = (strike: number, side: string, ltp: number) => ({
    symbol: `TEST${strike}${side}`,
    exchange: 'NFO',
    lot: 1,
    tick: 0.05,
    ltp,
  })
  return {
    as_of: stopsAt - YEAR_MS,
    spot,
    expiry: '2026-12-29',
    expiry_ts: stopsAt,
    strikes: rows.map(([strike, ce, pe]) => ({
      strike,
      ce: leg(strike, 'CE', ce),
      pe: leg(strike, 'PE', pe),
    })),
  }
}

/**
 * OpenAlgo 2.0.4.2 (#2765): one stale price at the money set the forward, and with it every Greek on
 * the page. The server and the wide page answer these cases alike; so does the phone.
 */
describe('the forward against the cases the server and the wide page share', () => {
  interface Shared {
    name: string
    atm_strike: number | null
    underlying_ltp: number
    years_to_expiry: number
    pairs: Array<[number, number, number]>
    forward: number | null
    source: string
  }
  const file = resolve(__dirname, '../../../../test/fixtures/parity_forward/vectors.json')
  const shared = (JSON.parse(readFileSync(file, 'utf8')) as { vectors: Shared[] }).vectors
  // The phone takes the strike nearest the spot; a case that names another is not one it meets.
  const mine = shared.filter(
    (each) =>
      each.atm_strike !== null &&
      each.years_to_expiry > 0 &&
      atmStrike(
        each.underlying_ltp,
        each.pairs.map(([strike]) => strike)
      ) === each.atm_strike
  )

  it('meets most of them', () => {
    expect(mine.length).toBeGreaterThan(20)
    expect(new Set(mine.map((each) => each.source)).size).toBe(4)
  })

  it.each(mine.map((each) => [each.name, each] as const))('%s', (_name, each) => {
    const stopsAt = at('2026-12-29T15:30:00')
    const model = chainModel({
      snapshot: pairs(each.pairs, each.underlying_ltp, stopsAt),
      lines: new Map(),
      followed: null,
      now: stopsAt - each.years_to_expiry * YEAR_MS,
    })
    const none = each.source === 'underlying'
    expect(model.forwardFrom).toBe(none ? 'spot' : 'parity')
    expect(model.forward).toBeCloseTo(none ? each.underlying_ltp : (each.forward as number), 6)
  })
})

/** OpenAlgo 2.0.4.2 (#2766): the settlement price of a stock's contracts is fixed at 15:30. */
describe('a stock chain on its expiry day', () => {
  const STOPS = at('2026-12-29T15:45:00')
  const FORWARD = 1310
  const strikes = [1280, 1290, 1300, 1310, 1320, 1330, 1340]
  const chainAt = (clock: string, sigma: number) => {
    const now = at(`2026-12-29T${clock}`)
    const years = Math.max(0, at('2026-12-29T15:30:00') - now) / YEAR_MS
    const price = (flag: 'c' | 'p', strike: number) =>
      years > 0
        ? black76Price(flag, FORWARD, strike, years, 0, sigma)
        : Math.max(flag === 'c' ? FORWARD - strike : strike - FORWARD, 0)
    return chainModel({
      snapshot: pairs(
        strikes.map((strike) => [strike, price('c', strike), price('p', strike)] as const),
        FORWARD,
        STOPS
      ),
      lines: new Map(),
      followed: null,
      now,
    })
  }

  it.each([
    '09:15:00',
    '14:00:00',
    '15:00:00',
    '15:20:00',
  ])('reads 40 percent as 40 at %s, not as if 15 minutes more were left', (clock) => {
    const model = chainAt(clock, 0.4)
    expect(model.atmIv).toBeCloseTo(40, 4)
    expect(model.settled).toBe(false)
  })

  it('shows what each leg has become from 15:30 to its stop, and nothing after it', () => {
    const model = chainAt('15:35:00', 0.4)
    expect([model.years, model.settled, model.atmIv]).toEqual([0, true, null])
    const by = new Map(model.rows.map((row) => [row.strike, row]))
    expect(by.get(1300)?.ce?.greeks).toMatchObject({ delta: 1, iv: null, theta: 0 })
    expect(by.get(1300)?.pe?.greeks).toMatchObject({ delta: 0, iv: null })
    expect(by.get(1320)?.ce?.greeks?.delta).toBe(0)
    expect(by.get(1320)?.pe?.greeks?.delta).toBe(-1)
    const after = chainAt('15:45:00', 0.4)
    expect(after.settled).toBe(false)
    for (const row of after.rows) expect([row.ce?.greeks, row.pe?.greeks]).toEqual([null, null])
  })

  it('shows an IV above 500 percent as it is more than a day out, and none inside the day', () => {
    // OpenAlgo 2.0.4.2 (#2773): it read 500 for both.
    const stopsAt = at('2026-12-29T15:30:00')
    const priced = (days: number) => {
      const years = days / 365
      const pair = (strike: number) =>
        [
          strike,
          black76Price('c', 100, strike, years, 0, 8),
          black76Price('p', 100, strike, years, 0, 8),
        ] as const
      return chainModel({
        snapshot: pairs([pair(90), pair(100), pair(110)], 100, stopsAt),
        lines: new Map(),
        followed: null,
        now: stopsAt - years * YEAR_MS,
      })
    }
    expect(priced(3).atmIv).toBeCloseTo(800, 3)
    const inside = priced(0.2)
    expect(inside.atmIv).toBeNull()
    expect(inside.rows[1].ce?.greeks?.iv).toBeNull()
  })

  it('has no put-call ratio with no call open interest, never 0', () => {
    // OpenAlgo 2.0.4.2 (#2772).
    const snapshot = pairs([[1310, 5, 5]], FORWARD, STOPS)
    Object.assign(snapshot.strikes[0].ce ?? {}, { oi: 0 })
    Object.assign(snapshot.strikes[0].pe ?? {}, { oi: 500 })
    const model = chainModel({
      snapshot,
      lines: new Map(),
      followed: null,
      now: at('2026-12-29T12:00:00'),
    })
    expect([model.pcr, model.rows[0].pcr]).toEqual([null, null])
  })
})
