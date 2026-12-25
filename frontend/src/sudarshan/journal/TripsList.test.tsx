/**
 * The Trades part in jsdom: the bridge is a stand-in answering as the contract says. Pinned: open
 * trades first with their P&L moving with ticks (sign, arrow and word), the live line under Open
 * and none under Closed, closed trades by day newest first, the empty sentences, the mode on every
 * read, and the re-read after an order update.
 */
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
const api = vi.hoisted(() => ({ data: vi.fn() }))
vi.mock('./api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./api')>()),
  journalData: api.data,
}))
const socket = vi.hoisted(() => {
  const handlers = new Map<string, Set<(...args: unknown[]) => void>>()
  return {
    connected: true,
    on(event: string, handler: (...args: unknown[]) => void) {
      handlers.set(event, (handlers.get(event) ?? new Set()).add(handler))
      return this
    },
    off(event: string, handler: (...args: unknown[]) => void) {
      handlers.get(event)?.delete(handler)
      return this
    },
    fire(event: string, ...args: unknown[]) {
      for (const handler of [...(handlers.get(event) ?? [])]) handler(...args)
    },
  }
})
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket }),
}))
vi.mock('@/sudarshan/dashboard/MarketCalendar', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/dashboard/MarketCalendar')>()),
  MarketCalendarSource: () => null,
}))
const access = vi.hoisted(() => ({ state: 'ready' as string }))
vi.mock('@/sudarshan/access', () => ({ usePriceAccess: () => ({ state: access.state }) }))

import { renderBook } from '@/test/bookPages'
import { fakeClock, frames } from '@/test/frames'
import { feed } from '@/test/marketDataHarness'
import { closedTrip, trip } from './fixtures'
import {
  ASIDE_ALL,
  ASIDE_CUT_WORDS,
  ASIDE_NEWEST_WORDS,
  ASIDE_PAGE,
  ASIDE_WORDS,
  asideCount,
  EMPTY_WORDS,
  NO_TOKEN_WORDS,
  TripsList,
} from './TripsList'
import type { Tag, Trip } from './types'

const TAGS: Tag[] = [
  { id: 1, kind: 'mistake', name: 'Chased entry', colour: 'gold', archived: false, version: 1 },
]

function serve(open: Trip[], closed: Array<Trip & { mistakes?: number[] }>, aside: Trip[] = []) {
  api.data.mockImplementation(async (op: string, args?: { status?: string; limit?: number }) => {
    if (op === 'tags_list') return TAGS
    if (op !== 'trips') throw new Error(`unexpected op ${op}`)
    if (args?.status === 'open') return open
    if (args?.status === 'unmatched' || args?.status === 'expired')
      // the service's order (newest first) and its limit
      return aside
        .filter((t) => t.status === args.status)
        .sort((a, b) => b.id - a.id)
        .slice(0, args.limit ?? 100)
    return closed
  })
}

/** The trades the stand-in service holds, for the tests that page. */
let store: Trip[] = []
const DAY2 = Date.UTC(2026, 10, 13, 5, 0) // 13 Nov
const DAY1 = Date.UTC(2026, 10, 12, 5, 0) // 12 Nov

/**
 * The service as it pages closed trades (trip_ops, store.trips_page): newest first by close and
 * then id, `before` strictly before an instant, `from` and `to` on the close day, `limit`.
 */
function servePaged() {
  api.data.mockImplementation(async (op: string, args: Record<string, unknown> = {}) => {
    if (op === 'tags_list') return TAGS
    if (op !== 'trips') throw new Error(`unexpected op ${op}`)
    if (args.status !== 'closed') return []
    const day = (t: Trip) => t.close_day ?? t.open_day
    return [...store]
      .filter((t) => args.before === undefined || (t.closed_ms ?? 0) < Number(args.before))
      .filter((t) => args.from === undefined || day(t) >= Number(args.from))
      .filter((t) => args.to === undefined || day(t) <= Number(args.to))
      .sort((a, b) => (b.closed_ms ?? 0) - (a.closed_ms ?? 0) || b.id - a.id)
      .slice(0, Number(args.limit ?? 100))
  })
}
const closedReads = () =>
  api.data.mock.calls
    .filter(([op, a]) => op === 'trips' && a?.status === 'closed')
    .map(([, a]) => a as Record<string, unknown>)

vi.setConfig({ testTimeout: 30_000 })

const flush = () => act(() => frames.flush())
const show = (mode: 'live' | 'sandbox' = 'live', onOpen = vi.fn()) =>
  renderBook('/journal', <TripsList mode={mode} onOpen={onOpen} />)

beforeEach(() => {
  fakeClock()
  frames.install()
  feed.reset()
  api.data.mockReset()
  access.state = 'ready'
  store = []
})

describe('TripsList', () => {
  it('lists open trades first, each with its side, quantity, entry average, hold and strategy', async () => {
    serve(
      [
        trip({
          id: 1,
          symbol: 'SBIN',
          strategy: 'Flow: gap',
          opened_ms: Date.now() - 134 * 60_000,
        }),
        trip({ id: 2, symbol: 'INFY', side: 'short', entry_avg_u: 1_040_000, entry_qty: 40 }),
      ],
      [closedTrip({ id: 3, net_paise: 81250, close_day: 20261112 })]
    )
    show()
    const open = await screen.findAllByTestId('open-trip')
    expect(open).toHaveLength(2)
    expect(within(open[0]).getByText('LONG')).toBeTruthy()
    expect(within(open[0]).getByText('65 qty at 100.00')).toBeTruthy()
    expect(within(open[0]).getByText(/Held 2 h 14 min/)).toBeTruthy()
    expect(within(open[0]).getByText('Flow: gap')).toBeTruthy()
    expect(within(open[1]).getByText('SHORT')).toBeTruthy()
    expect(within(open[1]).getByText('40 qty at 104.00')).toBeTruthy()
    const order = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)
    expect(order).toEqual(['Open', 'Closed'])
  })

  it('lists positions not in the figures apart, in words, never as LONG or SHORT for one not seen opened, with no figure and no price', async () => {
    serve(
      [trip({ id: 1, symbol: 'SBIN' })],
      [closedTrip({ id: 3, net_paise: 81250, close_day: 20261112 })],
      [
        trip({
          id: 7,
          symbol: 'ACME',
          product: 'CNC',
          product_class: 'carry',
          status: 'unmatched',
          side: 'long',
          qty_max: 10,
          entry_qty: 0,
          entry_avg_u: 0,
          exit_qty: 10,
          exit_avg_u: 13_000_000,
          open_day: 20261110,
          close_day: 20261110,
          closed_ms: Date.UTC(2026, 10, 10, 5, 0),
        }),
        trip({
          id: 8,
          symbol: 'NIFTY18NOV2625000CE',
          status: 'expired',
          side: 'long',
          close_day: 20261118,
        }),
      ]
    )
    show()
    fireEvent.click(await screen.findByTestId('aside-fold'))
    const aside = await screen.findAllByTestId('aside-trip')
    expect(aside).toHaveLength(2)
    expect(screen.getByText(ASIDE_WORDS)).toBeTruthy()
    const [expired, unseen] = aside // newest first: 18 Nov, then 10 Nov
    expect(within(unseen).getByText('Opened before the journal')).toBeTruthy()
    expect(within(unseen).queryByText('LONG')).toBeNull()
    expect(within(unseen).queryByText(/₹/)).toBeNull()
    expect(within(unseen).getByText(/Sold 10 qty/)).toBeTruthy()
    expect(within(expired).getByText('Ended at expiry')).toBeTruthy()
    expect(within(expired).getByText('LONG')).toBeTruthy()
    expect(within(expired).queryByTestId('live-pnl')).toBeNull()
    const order = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)
    expect(order).toEqual(['Open', 'Not in the figures2 positions', 'Closed'])
    // Never priced: the live feed is asked about the open trade only.
    act(() => feed.push('NIFTY18NOV2625000CE', 'NFO', { ltp: 50 }))
    flush()
    expect(within(expired).queryByText(/Profit|Loss/)).toBeNull()
  })

  it('lists a contract held to expiry among the closed trades once its result is known, and says so', async () => {
    serve(
      [],
      [
        closedTrip({
          id: 3,
          symbol: 'NIFTY18NOV2625000CE',
          exchange: 'NFO',
          net_paise: 81250,
          close_day: 20261118,
          status: 'expired',
          expired_day: 20261118,
          settle_estimated: true,
        }),
        closedTrip({ id: 4, net_paise: 5000, close_day: 20261118, status: 'unmatched' }),
        closedTrip({ id: 5, net_paise: 6000, close_day: 20261118 }),
      ]
    )
    show()
    const ended = await screen.findAllByTestId('trip-ended')
    expect(ended.map((n) => n.textContent).sort()).toEqual([
      'Held to expiry, value estimated',
      'Opening price from you',
    ])
    expect(screen.queryByTestId('aside-fold')).toBeNull()
  })

  const expiredTrips = (count: number) =>
    Array.from({ length: count }, (_, i) =>
      trip({
        id: 100 + i,
        symbol: 'NIFTY18NOV2625000CE',
        status: 'expired',
        side: 'short',
        close_day: 20260101 + i,
      })
    )

  it('folds the positions not in the figures to one line with their count, so Closed stands directly under Open (verification N3)', async () => {
    serve(
      [trip({ id: 1, symbol: 'SBIN' })],
      [closedTrip({ id: 3, net_paise: 81250, close_day: 20261112 })],
      expiredTrips(60)
    )
    show()
    const fold = await screen.findByTestId('aside-fold')
    expect(fold.getAttribute('aria-expanded')).toBe('false')
    expect(within(fold).getByTestId('aside-count').textContent).toBe('More than 50 positions')
    // folded: no card, no explanation, and nothing between the open trade and the closed ones
    expect(screen.queryAllByTestId('aside-trip')).toHaveLength(0)
    expect(screen.queryByText(ASIDE_WORDS)).toBeNull()
    const marks = [...document.querySelectorAll('[data-testid]')].map((n) =>
      n.getAttribute('data-testid')
    )
    const between = marks.slice(marks.indexOf('aside-fold') + 1, marks.indexOf('closed-day'))
    expect(between).toEqual(['aside-count'])
    // the first read asked for one more than it shows, never the whole list
    const asked = api.data.mock.calls.filter(([, a]) => a?.status === 'expired').map(([, a]) => a)
    expect(asked.every((a) => a.limit === ASIDE_PAGE + 1)).toBe(true)
  })

  it('opens the fold on the newest of each kind, says so, and reads the rest on Show all', async () => {
    serve([], [closedTrip({ id: 3, net_paise: 81250, close_day: 20261112 })], expiredTrips(60))
    show()
    fireEvent.click(await screen.findByTestId('aside-fold'))
    expect(screen.getByTestId('aside-fold').getAttribute('aria-expanded')).toBe('true')
    expect(screen.getAllByTestId('aside-trip')).toHaveLength(ASIDE_PAGE)
    expect(screen.getByText(ASIDE_NEWEST_WORDS)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Show all' }))
    await waitFor(() => expect(screen.getAllByTestId('aside-trip')).toHaveLength(60))
    expect(screen.getByTestId('aside-count').textContent).toBe('60 positions')
    expect(screen.queryByRole('button', { name: 'Show all' })).toBeNull()
    expect(screen.queryByText(ASIDE_NEWEST_WORDS)).toBeNull()
    expect(screen.queryByText(ASIDE_CUT_WORDS)).toBeNull()
    const last = api.data.mock.calls.filter(([, a]) => a?.status === 'expired').at(-1)
    expect(last?.[1].limit).toBe(ASIDE_ALL)
    // folded again on tap
    fireEvent.click(screen.getByTestId('aside-fold'))
    expect(screen.queryAllByTestId('aside-trip')).toHaveLength(0)
  })

  it('says a trade whose closing the journal did not see is one, with its side and entry and no figure (verification N2)', async () => {
    serve(
      [],
      [closedTrip({ id: 3, net_paise: 81250, close_day: 20261112 })],
      [
        trip({
          id: 9,
          symbol: 'ACME',
          exchange: 'NSE',
          product: 'CNC',
          product_class: 'carry',
          status: 'unmatched',
          side: 'long',
          qty_max: 10,
          entry_qty: 10,
          entry_avg_u: 2_000_000,
          exit_qty: 0,
          exit_avg_u: null,
          open_day: 20261109,
          close_day: 20261120,
          closed_ms: Date.UTC(2026, 10, 19, 18, 30),
        }),
      ]
    )
    show()
    fireEvent.click(await screen.findByTestId('aside-fold'))
    const card = screen.getByTestId('aside-trip')
    expect(within(card).getByText('Closing not seen')).toBeTruthy()
    expect(within(card).queryByText('Opened before the journal')).toBeNull()
    expect(within(card).getByText('LONG')).toBeTruthy()
    expect(
      within(card).getByText('10 qty at 200.00; not all in your Upstox holdings on Fri 20 Nov 2026')
    ).toBeTruthy()
    expect(within(card).queryByText(/₹|Profit|Loss/)).toBeNull()
  })

  it('counts the positions not in the figures in words', () => {
    expect(asideCount(1, false)).toBe('1 position')
    expect(asideCount(12, false)).toBe('12 positions')
    expect(asideCount(53, true)).toBe('More than 53 positions')
    expect(ASIDE_NEWEST_WORDS).toContain('the newest 50 of each kind')
    expect(ASIDE_CUT_WORDS).toContain('the newest 500 of each kind')
  })

  it('moves an open trade’s P&L with every tick, signed, with its arrow and its word', async () => {
    serve([trip({ id: 1 })], [])
    show()
    const card = await screen.findByTestId('open-trip')
    expect(within(card).getByText('Waiting for a price')).toBeTruthy()
    act(() => feed.push('SBIN', 'NSE', { ltp: 101.5 }))
    flush()
    expect(within(card).getByTestId('live-pnl').textContent).toContain('+₹97.50')
    expect(within(card).getByText('Profit')).toBeTruthy()
    act(() => feed.push('SBIN', 'NSE', { ltp: 99 }))
    flush()
    const pnl = within(card).getByTestId('live-pnl')
    expect(pnl.textContent).toContain('−₹65.00')
    expect(within(pnl).getByText('Loss')).toBeTruthy()
    expect(pnl.querySelector('[data-direction="down"]')).toBeTruthy()
  })

  it('says Real-time under Open while ticks arrive, and shows no live line under Closed', async () => {
    serve([trip({ id: 1 })], [closedTrip({ id: 3, net_paise: 500, close_day: 20261112 })])
    show()
    await screen.findByTestId('open-trip')
    act(() => feed.push('SBIN', 'NSE', { ltp: 101 }))
    flush()
    const openGroup = screen.getByRole('region', { name: 'Open trades' })
    expect(within(openGroup).getByText('Real-time')).toBeTruthy()
    const closedGroup = screen.getByRole('region', { name: 'Closed trades' })
    expect(within(closedGroup).queryByText(/Real-time|Reconnecting|Stale|Market closed/)).toBeNull()
  })

  it('writes quantities in en-IN digits (review L1)', async () => {
    serve([trip({ id: 1, entry_qty: 1300, exit_qty: 650 })], [])
    show()
    const card = await screen.findByTestId('open-trip')
    expect(within(card).getByText('650 qty at 100.00')).toBeTruthy()
    expect(within(card).getByText('Part closed: 650 of 1,300 qty')).toBeTruthy()
  })

  it('says a trade past the journal’s share of the feed is not priced, never waiting for ever (review L5)', async () => {
    const many = Array.from({ length: 101 }, (_, n) =>
      trip({ id: n + 1, opened_ms: Date.UTC(2026, 10, 13, 4, 0) - n })
    )
    serve(many, [])
    show()
    const cards = await screen.findAllByTestId('open-trip')
    expect(cards).toHaveLength(101)
    expect(within(cards[100]).getByText('Not priced: more than 100 open trades')).toBeTruthy()
    expect(within(cards[0]).getByText('Waiting for a price')).toBeTruthy()
  })

  it('shows a part-closed trade’s open quantity, and that its figure is on that quantity', async () => {
    serve([trip({ id: 1, entry_qty: 65, exit_qty: 25 })], [])
    show()
    const card = await screen.findByTestId('open-trip')
    expect(within(card).getByText('40 qty at 100.00')).toBeTruthy()
    expect(within(card).getByText('Part closed: 25 of 65 qty')).toBeTruthy()
    act(() => feed.push('SBIN', 'NSE', { ltp: 101 }))
    flush()
    // review M7: what the closed part made is not in this figure
    expect(within(card).getByTestId('live-pnl').textContent).toContain('on 40 open')
  })

  it('says a day’s total rests on estimates and leaves out a trade with no net yet (review M7)', async () => {
    serve(
      [],
      [
        closedTrip({ id: 1, net_paise: 1000, close_day: 20261113, closed_ms: 300 }),
        {
          ...closedTrip({ id: 2, net_paise: 0, close_day: 20261113, closed_ms: 200 }),
          net_paise: null,
        },
        closedTrip({
          id: 3,
          net_paise: 500,
          close_day: 20261112,
          closed_ms: 100,
          charges_actual_paise: 4049,
        }),
      ]
    )
    show()
    const days = await screen.findAllByTestId('closed-day')
    const today = days[0].firstElementChild?.textContent ?? ''
    expect(today).toContain('2 trades')
    expect(today).toContain('+₹10.00')
    expect(today).toContain('est.')
    expect(today).toContain('1 not worked out yet')
    const before = days[1].firstElementChild?.textContent ?? ''
    expect(before).toContain('+₹5.00')
    expect(before).not.toContain('est.')
    expect(before).not.toContain('not worked out')
  })

  it('groups closed trades by day, newest first, each with net, sign, hold, strategy and tags', async () => {
    serve(
      [],
      [
        closedTrip({
          id: 1,
          net_paise: -32500,
          close_day: 20261113,
          closed_ms: 300,
          hold_s: 14 * 60,
          strategy: 'ORB',
          mae_paise: -50000,
          mfe_paise: 10000,
          charges_actual_paise: 4049,
        }),
        closedTrip({ id: 2, net_paise: 0, close_day: 20261113, closed_ms: 200 }),
        Object.assign(closedTrip({ id: 3, net_paise: 81250, close_day: 20261112 }), {
          mistakes: [1],
        }),
      ]
    )
    show()
    const days = await screen.findAllByTestId('closed-day')
    expect(days).toHaveLength(2)
    expect(within(days[0]).getByText('Fri 13 Nov 2026')).toBeTruthy()
    expect(within(days[0]).getByText(/2 trades/)).toBeTruthy()
    expect(within(days[1]).getByText('Thu 12 Nov 2026')).toBeTruthy()
    const [loss, flat] = within(days[0]).getAllByTestId('closed-trip')
    expect(loss.textContent).toContain('−₹325.00')
    expect(within(loss).getByText('Loss')).toBeTruthy()
    expect(within(loss).getByText(/Held 14 min/)).toBeTruthy()
    expect(within(loss).getByText('ORB')).toBeTruthy()
    expect(within(loss).getByTestId('excursion-bar').getAttribute('aria-label')).toBe(
      'Worst −₹500.00, best +₹100.00'
    )
    expect(within(loss).queryByText('est.')).toBeNull()
    expect(within(flat).getByText('Flat')).toBeTruthy()
    expect(within(flat).getByText('est.')).toBeTruthy()
    const [win] = within(days[1]).getAllByTestId('closed-trip')
    expect(win.textContent).toContain('+₹812.50')
    // one chip with the count, the names read out (review L8)
    const mistakes = within(win).getByTestId('trip-tags')
    expect(mistakes.textContent).toContain('1 mistake')
    expect(mistakes.getAttribute('title')).toBe('Chased entry')
    expect(within(mistakes).getByText(/Chased entry/)).toBeTruthy()
  })

  it('names the contract as the books do, whole, with its strike and CE or PE (review H5)', async () => {
    serve(
      [trip({ id: 1, exchange: 'NFO', symbol: 'BANKNIFTY24NOV2655000PE', side: 'short' })],
      [
        closedTrip({
          id: 2,
          exchange: 'NFO',
          symbol: 'NIFTY17NOV2625000CE',
          net_paise: 4_245_451,
          close_day: 20261113,
          closed_ms: DAY2 + 1000,
        }),
        closedTrip({
          id: 3,
          exchange: 'NSE',
          symbol: 'TATAMOTORS',
          net_paise: -100,
          close_day: 20261113,
        }),
      ]
    )
    show()
    const card = await screen.findAllByTestId('closed-trip')
    const name = within(card[0]).getByTestId('trip-name')
    expect(name.textContent).toBe('NIFTY 25,000 CE')
    expect(name.getAttribute('title')).toBe('NIFTY17NOV2625000CE')
    expect(name.className).not.toContain('truncate')
    expect(card[0].textContent).toContain('NFO · 17 Nov 2026')
    // the figure is not squeezed beside the name: it sits on the line under it
    const net = within(card[0]).getByTestId('trip-net')
    expect(name.parentElement?.contains(net)).toBe(false)
    expect(net.textContent).toContain('+₹42,454.51')
    expect(within(card[1]).getByTestId('trip-name').textContent).toBe('TATAMOTORS')
    const open = screen.getByTestId('open-trip')
    expect(within(open).getByTestId('trip-name').textContent).toBe('BANKNIFTY 55,000 PE')
    expect(open.textContent).toContain('NFO · 24 Nov 2026')
    expect(within(open).getByText('SHORT')).toBeTruthy()
  })

  it('says it in words when there are no trades, and when there is no Upstox sign-in', async () => {
    serve([], [])
    const first = show()
    expect(await screen.findByText(EMPTY_WORDS)).toBeTruthy()
    first.unmount()
    access.state = 'upstox-logged-out'
    show()
    expect(await screen.findByText(NO_TOKEN_WORDS)).toBeTruthy()
  })

  it('asks for the mode on every read, and never mixes the two', async () => {
    serve([], [])
    show('sandbox')
    await screen.findByText(/No Sandbox trades yet/)
    const trips = api.data.mock.calls.filter(([op]) => op === 'trips')
    expect(trips.length).toBeGreaterThan(0)
    for (const [, args] of trips) expect(args.mode).toBe('sandbox')
  })

  it('says why it could not read, with the next step, and tries again', async () => {
    const user = userEvent.setup()
    api.data.mockRejectedValue(
      new Error(
        'The journal service is not answering. Your trades are safe; try again in a minute.'
      )
    )
    show()
    await screen.findByRole('button', { name: /Try again/ })
    serve([trip({ id: 1 })], [])
    await user.click(screen.getByRole('button', { name: /Try again/ }))
    expect(await screen.findByTestId('open-trip')).toBeTruthy()
  })

  it('keeps the last list and says so when a re-sync fails', async () => {
    serve([trip({ id: 1 })], [])
    show()
    await screen.findByTestId('open-trip')
    const reads = api.data.mock.calls.length
    api.data.mockRejectedValue(new Error('x'))
    act(() => socket.fire('order_update', {}))
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3100)
    })
    expect(api.data.mock.calls.length).toBeGreaterThan(reads)
    expect(await screen.findByRole('alert')).toBeTruthy()
    expect(screen.getByTestId('open-trip')).toBeTruthy()
  })

  it('re-reads 3 s after an order update, once for a burst', async () => {
    serve([trip({ id: 1 })], [])
    show()
    await screen.findByTestId('open-trip')
    const reads = () =>
      api.data.mock.calls.filter(([op, a]) => op === 'trips' && a.status === 'open').length
    const before = reads()
    for (let n = 0; n < 5; n += 1) {
      act(() => socket.fire('order_update', {}))
      await act(async () => {
        await vi.advanceTimersByTimeAsync(200)
      })
    }
    expect(reads()).toBe(before)
    serve([trip({ id: 1 }), trip({ id: 9, symbol: 'INFY' })], [])
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3100)
    })
    await waitFor(() => expect(screen.getAllByTestId('open-trip')).toHaveLength(2))
    expect(reads()).toBe(before + 1)
  })

  it('opens a trade’s sheet from its card, by its number', async () => {
    const user = userEvent.setup()
    const onOpen = vi.fn()
    serve([trip({ id: 4 })], [closedTrip({ id: 5, net_paise: 100, close_day: 20261112 })])
    show('live', onOpen)
    await user.click(await screen.findByTestId('open-trip'))
    await user.click(screen.getByTestId('closed-trip'))
    expect(onOpen.mock.calls).toEqual([[4], [5]])
  })

  it('offers earlier trades after a full page, and adds them without repeating', async () => {
    store = [
      ...Array.from({ length: 100 }, (_, n) =>
        closedTrip({ id: 1000 - n, net_paise: 100, close_day: 20261112, closed_ms: 5000 - n })
      ),
      closedTrip({ id: 7, net_paise: -100, close_day: 20261110, closed_ms: 10 }),
    ]
    servePaged()
    show()
    await screen.findAllByTestId('closed-trip')
    expect(screen.getAllByTestId('closed-trip')).toHaveLength(100)
    fireEvent.click(screen.getByRole('button', { name: 'Show earlier trades' }))
    await screen.findByText('Tue 10 Nov 2026')
    expect(screen.getAllByTestId('closed-trip')).toHaveLength(101)
    // the days before the oldest one held, by the close day
    expect(closedReads().at(-1)).toMatchObject({ to: 20261111, limit: 100 })
    expect(screen.queryByRole('button', { name: 'Show earlier trades' })).toBeNull()
  })

  it('loses no trade that closed in the same second as the last one of a page', async () => {
    store = [
      ...Array.from({ length: 99 }, (_, n) =>
        closedTrip({ id: 1000 - n, net_paise: 100, close_day: 20261112, closed_ms: 5000 - n })
      ),
      closedTrip({ id: 801, net_paise: 100, close_day: 20261111, closed_ms: 4000 }),
      closedTrip({ id: 800, net_paise: -50, close_day: 20261111, closed_ms: 4000 }),
      closedTrip({ id: 7, net_paise: -100, close_day: 20261110, closed_ms: 10 }),
    ]
    servePaged()
    show()
    await screen.findAllByTestId('closed-trip')
    // the page ended at 801; its day is read whole, so 800 is there too
    expect(screen.getAllByTestId('closed-trip')).toHaveLength(101)
    fireEvent.click(screen.getByRole('button', { name: 'Show earlier trades' }))
    await screen.findByText('Tue 10 Nov 2026')
    expect(screen.getAllByTestId('closed-trip')).toHaveLength(102)
    expect(screen.queryByRole('button', { name: 'Show earlier trades' })).toBeNull()
  })

  it('never prints a total for part of a day: the page’s last day is read whole (review H1)', async () => {
    // 96 trades on 13 Nov, then 8 on 12 Nov: 4 of +₹1,000 and 4 of −₹1,500. A page of 100 ends
    // after the four winners; the day was 8 trades and −₹2,000.00.
    let id = 1000
    for (let n = 0; n < 96; n += 1)
      store.push(
        closedTrip({ id: id--, net_paise: 1000, close_day: 20261113, closed_ms: DAY2 - n * 1000 })
      )
    for (let n = 0; n < 4; n += 1)
      store.push(
        closedTrip({ id: id--, net_paise: 100000, close_day: 20261112, closed_ms: DAY1 - n * 1000 })
      )
    for (let n = 0; n < 4; n += 1)
      store.push(
        closedTrip({
          id: id--,
          net_paise: -150000,
          close_day: 20261112,
          closed_ms: DAY1 - 10_000 - n * 1000,
        })
      )
    servePaged()
    show()
    await waitFor(() => expect(screen.getAllByTestId('closed-trip')).toHaveLength(104))
    const days = screen.getAllByTestId('closed-day')
    const header = days.at(-1)?.firstElementChild?.textContent ?? ''
    expect(header).toContain('Thu 12 Nov 2026')
    expect(header).toContain('8 trades')
    expect(header).toContain('−₹2,000.00')
    expect(header).not.toContain('+₹4,000.00')
  })

  it('says "so far" and shows no total for a day it could not read whole', async () => {
    // A wall of trades in one millisecond: every read of the day gives the same page back.
    const wall = Array.from({ length: 500 }, (_, n) =>
      closedTrip({ id: 5000 - n, net_paise: 100, close_day: 20261112, closed_ms: DAY1 })
    )
    api.data.mockImplementation(async (op: string, args: Record<string, unknown>) => {
      if (op === 'tags_list') return TAGS
      if (args.status !== 'closed') return []
      return args.from === undefined ? wall.slice(0, 100) : wall
    })
    show()
    await waitFor(() => expect(screen.getAllByTestId('closed-trip')).toHaveLength(500))
    const header = screen.getByTestId('closed-day').firstElementChild?.textContent ?? ''
    expect(header).toContain('500 trades so far')
    expect(header).not.toContain('₹')
  })

  it('keeps every trade read when a new close re-reads the newest page (review M2)', async () => {
    // 99 trades on 13 Nov and 1 on 12 Nov fill the first page; 30 on 11 Nov are read with Show
    // earlier trades. A new close on 13 Nov pushes the 12 Nov trade off the newest page.
    store = [
      ...Array.from({ length: 99 }, (_, n) =>
        closedTrip({
          id: 1000 - n,
          net_paise: 1000,
          close_day: 20261113,
          closed_ms: DAY2 - n * 1000,
        })
      ),
      closedTrip({ id: 700, net_paise: 2500, close_day: 20261112, closed_ms: DAY1 }),
      ...Array.from({ length: 30 }, (_, n) =>
        closedTrip({
          id: 600 - n,
          net_paise: 1000,
          close_day: 20261111,
          closed_ms: DAY1 - 86_400_000 - n * 1000,
        })
      ),
    ]
    servePaged()
    show()
    await waitFor(() => expect(screen.getAllByTestId('closed-trip')).toHaveLength(100))
    fireEvent.click(screen.getByRole('button', { name: 'Show earlier trades' }))
    await waitFor(() => expect(screen.getAllByTestId('closed-trip')).toHaveLength(130))
    store.push(
      closedTrip({ id: 2000, net_paise: 5000, close_day: 20261113, closed_ms: DAY2 + 60_000 })
    )
    const before = closedReads().length
    await act(async () => {
      socket.fire('order_update', {})
      await vi.advanceTimersByTimeAsync(3_500)
    })
    await waitFor(() => expect(closedReads().length).toBeGreaterThan(before))
    await waitFor(() => expect(screen.getAllByTestId('closed-trip')).toHaveLength(131))
    expect(screen.getByText('Thu 12 Nov 2026')).toBeTruthy()
    const days = screen.getAllByTestId('closed-day').map((d) => d.firstElementChild?.textContent)
    expect(days[0]).toContain('100 trades')
    expect(days[1]).toContain('1 trade')
    expect(days[1]).toContain('+₹25.00')
    expect(days[2]).toContain('30 trades')
  })

  it('drops a trade the newest page no longer lists, and keeps the earlier days', async () => {
    store = [
      ...Array.from({ length: 100 }, (_, n) =>
        closedTrip({
          id: 1000 - n,
          net_paise: 1000,
          close_day: 20261113,
          closed_ms: DAY2 - n * 1000,
        })
      ),
      closedTrip({ id: 700, net_paise: 2500, close_day: 20261112, closed_ms: DAY1 }),
    ]
    servePaged()
    show()
    await waitFor(() => expect(screen.getAllByTestId('closed-trip')).toHaveLength(100))
    fireEvent.click(screen.getByRole('button', { name: 'Show earlier trades' }))
    await waitFor(() => expect(screen.getAllByTestId('closed-trip')).toHaveLength(101))
    // the close check takes one of 13 Nov's trades out (paired again, or withdrawn)
    store = store.filter((t) => t.id !== 1000)
    await act(async () => {
      socket.fire('order_update', {})
      await vi.advanceTimersByTimeAsync(3_500)
    })
    await waitFor(() => expect(screen.getAllByTestId('closed-trip')).toHaveLength(100))
    expect(screen.getByText('Thu 12 Nov 2026')).toBeTruthy()
  })

  it('still offers earlier trades when exactly a page came back, and then stops', async () => {
    store = Array.from({ length: 100 }, (_, n) =>
      closedTrip({ id: 1000 - n, net_paise: 1000, close_day: 20261113, closed_ms: DAY2 - n * 1000 })
    )
    servePaged()
    show()
    await waitFor(() => expect(screen.getAllByTestId('closed-trip')).toHaveLength(100))
    fireEvent.click(screen.getByRole('button', { name: 'Show earlier trades' }))
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: 'Show earlier trades' })).toBeNull()
    )
    expect(screen.getAllByTestId('closed-trip')).toHaveLength(100)
  })
})
