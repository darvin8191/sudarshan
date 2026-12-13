/**
 * N16.1 on the screens (decision O3): a price socket whose first connect has not come in 10 s.
 * The dashboard's P&L card, a book (its line and its rows, `useBookFeed`) and the watchlist's line
 * (`statusLine`) say "Not connected to prices" with the time the figures were read and grey the
 * figures; "Connecting" only inside the first 10 s, measured once for the whole tab. The
 * market-data manager is the shared harness, here a socket that never signs in.
 */
import { act, renderHook, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))

import { type FeedRow, type FeedSummary, useBookFeed } from '@/sudarshan/books/feed'
import { statusLine } from '@/sudarshan/watchlist/rows'
import { feed } from '@/test/marketDataHarness'
import { render } from '@/test/test-utils'
import type { Position } from '@/types/trading'
import { feedLine, socketWait } from './live'
import { PnlCard } from './PnlCard'

const OPEN = () => true
/** 10:30:05 on Mon 7 Dec 2026 in India: the page opens and reads its figures. */
const READ = 1_796_619_605_000
const CALL = 'NIFTY08DEC2625900CE'

const pass = (ms: number) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })

function setHidden(hidden: boolean) {
  Object.defineProperty(document, 'visibilityState', {
    configurable: true,
    get: () => (hidden ? 'hidden' : 'visible'),
  })
}

beforeEach(() => {
  feed.reset()
  // A socket that has not signed in, from before the page drew anything.
  feed.setState({ connectionState: 'connecting', isConnected: false, isAuthenticated: false })
  vi.useFakeTimers()
  vi.setSystemTime(READ)
  // No wait left over from another test.
  socketWait(true)
})

afterEach(() => {
  vi.useRealTimers()
  setHidden(false)
})

describe('a first connect that does not come', () => {
  it('the P&L card: Connecting for 10 s, then not connected with the read time, the total greyed', async () => {
    const position: Position = {
      symbol: CALL,
      exchange: 'NFO',
      product: 'MIS',
      quantity: 65,
      average_price: 120,
      ltp: 130,
      pnl: 650,
      pnlpercent: 8.33,
    }
    const { container } = render(
      <PnlCard
        funds={{
          availablecash: '48320.50',
          collateral: '0.00',
          m2munrealized: '650.00',
          m2mrealized: '1800.00',
          utiliseddebits: '12400.00',
        }}
        loading={false}
        positions={{ positions: [position], at: READ }}
        syncedAt={READ}
        marketOpen={OPEN}
      />
    )
    const line = () => container.querySelector('[data-feed]')
    const total = () => screen.getByTestId('pnl-total')
    expect(line()).toHaveTextContent(/^Connecting$/)
    expect(total()).toHaveClass('text-[color:var(--up)]')

    await pass(10_000)
    expect(line()).toHaveTextContent(/^Connecting$/)

    await pass(1_000)
    expect(line()).toHaveAttribute('data-feed', 'not-connected')
    expect(line()).toHaveTextContent(/^Not connected to prices · figures read 10:30:05$/)
    // Greyed, and still signed and pointing the right way.
    expect(total()).toHaveClass('text-muted-foreground')
    expect(total()).toHaveTextContent('+₹2,450.00')
    expect(screen.getByTestId('pnl-unrealised')).toHaveClass('text-muted-foreground')

    // The socket signs in and a tick comes: real-time, in colour.
    act(() =>
      feed.setState({ connectionState: 'authenticated', isConnected: true, isAuthenticated: true })
    )
    act(() => feed.push(CALL, 'NFO', { ltp: 131 }))
    expect(line()).toHaveTextContent('Real-time')
    expect(total()).toHaveClass('text-[color:var(--up)]')
  })

  it('a book: the same line, and every row that should move greyed however fresh its read', async () => {
    const held: FeedRow = { exchange: 'NFO', ltp: 118, quantity: 65, _at: READ, _live: false }
    const closed: FeedRow = { exchange: 'NFO', ltp: 40, quantity: 0, _at: READ, _live: false }
    const summary: FeedSummary = { lastTickAt: null, lastUpdateAt: READ, due: 1, connected: false }
    const { result, rerender } = renderHook(
      ({ rows }: { rows: FeedRow[] }) => useBookFeed(rows, summary, OPEN),
      { initialProps: { rows: [held, closed] } }
    )
    expect(result.current.line).toEqual({
      kind: 'connecting',
      at: READ,
      stale: false,
      again: false,
    })

    await pass(11_000)
    // The book read again a second ago: its rows are still not current without a connection.
    const reread = { ...held, _at: READ + 10_000 }
    rerender({ rows: [reread, closed] })
    expect(result.current.line).toEqual({
      kind: 'connecting',
      at: READ,
      stale: true,
      again: false,
      unreached: true,
    })
    expect(result.current.stale(reread)).toBe(true)
    expect(result.current.stale(closed)).toBe(false)
  })

  it('the watchlist line: the same words at the same moment', () => {
    const line = () =>
      statusLine({
        now: Date.now(),
        marketOpen: true,
        lastTickAt: null,
        lastUpdateAt: READ,
        connected: false,
        fallback: false,
      })
    expect(line()).toEqual({ kind: 'connecting', at: READ, stale: false, again: false })
    vi.setSystemTime(READ + 10_001)
    expect(line()).toEqual({
      kind: 'connecting',
      at: READ,
      stale: true,
      again: false,
      unreached: true,
    })
  })
})

describe("the tab's wait for its socket", () => {
  it('starts with the first line made while it is down, and ends when it is up', () => {
    expect(socketWait(false, READ)).toBe(READ)
    expect(socketWait(false, READ + 5_000)).toBe(READ)
    expect(socketWait(true, READ + 6_000)).toBeNull()
    expect(socketWait(false, READ + 7_000)).toBe(READ + 7_000)
  })

  it('waits for nothing while the page is hidden, and starts again when it wakes', () => {
    expect(socketWait(false, READ)).toBe(READ)
    setHidden(true)
    expect(socketWait(false, READ + 60_000)).toBeNull()
    setHidden(false)
    expect(socketWait(false, READ + 600_000)).toBe(READ + 600_000)
  })

  it('a line that does not say whether the socket is up leaves the wait alone', () => {
    socketWait(false, READ)
    expect(
      feedLine({ now: READ + 20_000, marketOpen: true, lastTickAt: null, lastUpdateAt: READ })
    ).toEqual({ kind: 'delayed', at: READ, stale: true })
    expect(socketWait(false, READ + 20_000)).toBe(READ)
  })
})
