/**
 * The build-up board's data (M11.11, N6.3) on the shared market-data manager's test harness: real
 * subscriptions, ticks pushed by hand, frames run by hand. The list and the record are made up
 * here; no server is reached.
 */
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
vi.mock('./api', async (original) => ({
  ...(await original<typeof import('./api')>()),
  readFutures: vi.fn(),
  readOiRecord: vi.fn(),
}))

import { fakeClock, frames } from '@/test/frames'
import { feed } from '@/test/marketDataHarness'
import { type BoardFuture, type OiRecordRead, readFutures, readOiRecord } from './api'
import {
  BOARD_CAP,
  boardRows,
  type RecordReader,
  recordOf,
  useBuildupBoard,
} from './useBuildupBoard'

const fut = (underlying: string, index = false): BoardFuture => ({
  symbol: `${underlying}29DEC26FUT`,
  exchange: 'NFO',
  underlying,
  expiry: '2026-12-29',
  index,
})
const LIST = [fut('NIFTY', true), fut('ACME'), fut('ZEDCO')]
const T0 = Date.parse('2026-12-07T05:00:00Z') // 10:30 in India

const listOf = (futures: BoardFuture[], leftOut = 0) => ({
  state: 'ok' as const,
  words: null,
  futures,
  left_out: leftOut,
  now: T0,
})

const recorded = (
  session: number,
  expected: number,
  rows: Array<[string, number]>
): OiRecordRead => ({
  state: 'ok',
  record: {
    session,
    expected,
    rows: rows.map(([underlying, oi]) => ({
      symbol: `${underlying}29DEC26FUT`,
      exchange: 'NFO',
      oi,
      at: T0 - 20 * 3_600_000,
    })),
    words: 'made up',
  },
})

async function mount(record?: RecordReader, marketOpen: boolean | null = true) {
  const view = renderHook(
    ({ now }: { now: number }) => useBuildupBoard({ marketOpen, now, record }),
    { initialProps: { now: Date.now() } }
  )
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0)
  })
  act(() => frames.flush())
  return view
}

const tick = (underlying: string, data: Record<string, number>) =>
  feed.push(`${underlying}29DEC26FUT`, 'NFO', data)

beforeEach(() => {
  feed.reset()
  frames.install()
  fakeClock()
  vi.setSystemTime(T0)
  vi.mocked(readFutures).mockReset().mockResolvedValue(listOf(LIST))
  vi.mocked(readOiRecord).mockReset().mockResolvedValue({ state: 'off' })
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('what the board reads, and when', () => {
  it('reads the list once and the record once, and neither again on a timer', async () => {
    const record = vi.fn<RecordReader>().mockResolvedValue({ state: 'off' })
    const { result, rerender } = await mount(record)
    expect(result.current.list.state).toBe('ok')
    for (let minute = 1; minute <= 30; minute += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(60_000)
      })
      rerender({ now: Date.now() })
    }
    expect(readFutures).toHaveBeenCalledTimes(1)
    expect(record).toHaveBeenCalledTimes(1)
  })

  it('reads the record again after a reconnect, and the list not at all', async () => {
    const record = vi.fn<RecordReader>().mockResolvedValue({ state: 'off' })
    await mount(record)
    await act(async () => {
      feed.setState({ connectionEpoch: 2 })
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(record).toHaveBeenCalledTimes(2)
    expect(readFutures).toHaveBeenCalledTimes(1)
  })

  it('reads both again on Try again', async () => {
    const record = vi.fn<RecordReader>().mockResolvedValue({ state: 'off' })
    const { result } = await mount(record)
    await act(async () => {
      result.current.refresh()
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(readFutures).toHaveBeenCalledTimes(2)
    expect(record).toHaveBeenCalledTimes(2)
  })

  it("reads the screener's record of open interest unless a reader is given", async () => {
    vi.mocked(readOiRecord).mockResolvedValue(recorded(20261204, 20261204, [['ACME', 500_000]]))
    const { result } = await mount()
    expect(readOiRecord).toHaveBeenCalledTimes(1)
    expect(result.current.record).toMatchObject({ kind: 'ok', session: 20261204 })
    vi.mocked(readOiRecord).mockClear()
    await mount(async () => ({ state: 'off' }))
    expect(readOiRecord).not.toHaveBeenCalled()
  })

  it('follows every future in Quote mode and lets them all go on leaving', async () => {
    const { unmount } = await mount()
    expect(feed.live().sort()).toEqual([
      'NFO:ACME29DEC26FUT:Quote',
      'NFO:NIFTY29DEC26FUT:Quote',
      'NFO:ZEDCO29DEC26FUT:Quote',
    ])
    unmount()
    expect(feed.live()).toEqual([])
  })

  it('never follows more than the cap, and counts what it left out', async () => {
    const many = Array.from({ length: BOARD_CAP + 7 }, (_, i) => fut(`CO${i}`))
    vi.mocked(readFutures).mockResolvedValue(listOf(many, 4))
    const { result } = await mount()
    expect(feed.live()).toHaveLength(BOARD_CAP)
    expect(result.current.rows).toHaveLength(BOARD_CAP)
    expect(result.current.list.leftOut).toBe(11)
  })

  it("passes the server's sentence on when the list cannot be read", async () => {
    vi.mocked(readFutures).mockResolvedValue({
      state: 'unavailable',
      words: 'The list of futures could not be read. Try again in a moment.',
      futures: [],
      left_out: 0,
      now: 0,
    })
    const { result } = await mount()
    expect(result.current.list).toEqual({
      state: 'unavailable',
      words: 'The list of futures could not be read. Try again in a moment.',
      leftOut: 0,
      rolled: 0,
    })
    expect(feed.live()).toEqual([])
  })
})

describe('the rows', () => {
  it('names a state from the tick and yesterday’s record, and moves with the next tick', async () => {
    const record: RecordReader = async () =>
      recorded(20261204, 20261204, [
        ['NIFTY', 1_000_000],
        ['ACME', 500_000],
      ])
    const { result } = await mount(record)
    expect(result.current.record).toEqual({
      kind: 'ok',
      session: 20261204,
      at: T0 - 20 * 3_600_000,
      yesterday: false, // Monday's session before is Friday's
    })
    act(() => {
      tick('NIFTY', { ltp: 26_130, prev_close: 26_000, oi: 1_050_000 })
      tick('ACME', { ltp: 990, prev_close: 1000, oi: 480_000 })
      tick('ZEDCO', { ltp: 101, prev_close: 100, oi: 70_000 })
      frames.flush()
    })
    const by = () => Object.fromEntries(result.current.rows.map((row) => [row.underlying, row]))
    expect(by().NIFTY.state).toBe('long_buildup')
    expect(by().NIFTY.changePct).toBeCloseTo(0.5)
    expect(by().NIFTY.oiChangePct).toBeCloseTo(5)
    expect(by().ACME.state).toBe('long_unwinding')
    // No figure in the record for a contract it does not list: unknown, and said so.
    expect(by().ZEDCO).toMatchObject({ state: 'unknown', prevOi: null, noFigure: true })
    expect(by().ZEDCO.oi).toBe(70_000)
    act(() => {
      tick('NIFTY', { ltp: 25_900, oi: 1_050_000 })
      frames.flush()
    })
    expect(by().NIFTY.state).toBe('short_buildup')
  })

  it('shows prices and open interest with no state at all while the record is not kept', async () => {
    const { result } = await mount()
    act(() => {
      tick('ACME', { ltp: 1010, prev_close: 1000, oi: 480_000 })
      frames.flush()
    })
    const acme = result.current.rows.find((row) => row.underlying === 'ACME')
    expect(acme).toMatchObject({ ltp: 1010, oi: 480_000, prevOi: null, state: 'unknown' })
    expect(acme?.oiChangePct).toBeNull()
    expect(acme?.noFigure).toBe(false)
    expect(acme?.changePct).toBeCloseTo(1)
  })

  it('measures nothing from a record that is not the session before today', () => {
    const old = recordOf(recorded(20261203, 20261204, [['ACME', 500_000]]), '2026-12-07')
    expect(old.state).toEqual({ kind: 'missed', expected: 20261204, yesterday: false })
    expect(old.prevOi.size).toBe(0)
    const rows = boardRows(
      [fut('ACME')],
      new Map([
        [
          'NFO:ACME29DEC26FUT',
          {
            symbol: 'ACME29DEC26FUT',
            exchange: 'NFO',
            data: { ltp: 1010, prev_close: 1000, oi: 480_000 },
            lastUpdate: T0,
          },
        ],
      ]),
      old.prevOi,
      false
    )
    expect(rows[0]).toMatchObject({ state: 'unknown', prevOi: null, oiChangePct: null })
  })

  it('reads every other answer of the record as what it is', () => {
    const monday = '2026-12-07'
    expect(recordOf(null, monday).state).toEqual({ kind: 'reading' })
    expect(recordOf({ state: 'off' }, monday).state).toEqual({
      kind: 'off',
      expected: null,
      yesterday: false,
    })
    expect(recordOf({ state: 'failed' }, monday).state).toEqual({ kind: 'failed' })
    // Kept, but nothing recorded yet: the session before today is named.
    const nothing = { session: null, expected: 20261204, rows: [], words: 'made up' }
    expect(recordOf({ state: 'ok', record: nothing }, monday).state).toEqual({
      kind: 'off',
      expected: 20261204,
      yesterday: false,
    })
    // The session before today, with no figure for any of these futures: in use, every row unknown.
    expect(recordOf(recorded(20261204, 20261204, []), monday).state).toEqual({
      kind: 'ok',
      session: 20261204,
      at: null,
      yesterday: false,
    })
  })

  it('calls a session yesterday only when it was the calendar day before today', () => {
    // Tuesday measures from Monday: yesterday. Monday measures from Friday: never yesterday.
    expect(recordOf(recorded(20261207, 20261207, [['ACME', 1]]), '2026-12-08').state).toMatchObject(
      { kind: 'ok', yesterday: true }
    )
    expect(recordOf(recorded(20261204, 20261204, [['ACME', 1]]), '2026-12-07').state).toMatchObject(
      { kind: 'ok', yesterday: false }
    )
    // Saturday's session before is Friday, the day before: yesterday is true there.
    expect(recordOf(recorded(20261204, 20261204, [['ACME', 1]]), '2026-12-05').state).toMatchObject(
      { kind: 'ok', yesterday: true }
    )
    // A month's turn: 1 Dec measures from 30 Nov.
    expect(recordOf(recorded(20261130, 20261130, [['ACME', 1]]), '2026-12-01').state).toMatchObject(
      { kind: 'ok', yesterday: true }
    )
    expect(recordOf(recorded(20261204, 20261207, []), '2026-12-08').state).toEqual({
      kind: 'missed',
      expected: 20261207,
      yesterday: true,
    })
  })

  it('takes a failed read of the record as a failure, never as figures', async () => {
    const { result } = await mount(async () => {
      throw new Error('gone')
    })
    expect(result.current.record).toEqual({ kind: 'failed' })
  })
})

describe('how fresh it says it is', () => {
  it('says Real-time only while ticks arrive', async () => {
    const { result, rerender } = await mount()
    expect(result.current.line.kind).not.toBe('live')
    act(() => {
      tick('ACME', { ltp: 1010, prev_close: 1000, oi: 480_000 })
      frames.flush()
    })
    rerender({ now: Date.now() })
    expect(result.current.line).toEqual({ kind: 'live' })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(11_000)
    })
    rerender({ now: Date.now() })
    expect(result.current.line.kind).toBe('delayed')
  })

  it('says it is reconnecting, with the age of the figures, when the socket drops', async () => {
    const { result, rerender } = await mount()
    act(() => {
      tick('ACME', { ltp: 1010, prev_close: 1000, oi: 480_000 })
      frames.flush()
    })
    await act(async () => {
      feed.setState({ isAuthenticated: false, isConnected: false })
      await vi.advanceTimersByTimeAsync(14_000)
    })
    rerender({ now: Date.now() })
    expect(result.current.line).toMatchObject({ kind: 'connecting', again: true, stale: true })
  })

  it('says the market is closed and keeps the last figures', async () => {
    const { result } = await mount(undefined, false)
    act(() => {
      tick('ACME', { ltp: 1010, prev_close: 1000, oi: 480_000 })
      frames.flush()
    })
    expect(result.current.line).toEqual({ kind: 'closed' })
    expect(result.current.rows.find((row) => row.underlying === 'ACME')?.ltp).toBe(1010)
  })
})
