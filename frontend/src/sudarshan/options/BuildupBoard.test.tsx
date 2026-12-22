/**
 * The build-up board (M11.11, N6.4) on the market-data harness: the list and the record answered
 * by the test, real subscriptions, ticks pushed by hand. Every name and figure is made up.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
vi.mock('./api', async (original) => ({
  ...(await original<typeof import('./api')>()),
  readFutures: vi.fn(),
  readListing: vi.fn(),
  readChain: vi.fn(),
  readFallback: vi.fn(),
  readOiRecord: vi.fn(),
}))
const calendar = vi.hoisted(() => {
  const state = { open: true as boolean }
  return {
    state,
    value: {
      isLoading: false,
      error: null,
      isMarketOpen: () => state.open,
      isAnyMarketOpen: () => state.open,
    },
  }
})
vi.mock('@/hooks/useMarketStatus', () => ({ useMarketStatus: () => calendar.value }))
const ticket = vi.hoisted(() => ({ props: [] as Array<Record<string, unknown>> }))
vi.mock('@/components/trading/PlaceOrderDialog', () => ({
  PlaceOrderDialog: (props: Record<string, unknown> & { open: boolean }) => {
    if (!props.open) return null
    ticket.props.push(props)
    return <div role="dialog" aria-label="Order ticket" />
  },
}))
vi.mock('@/components/auth/AuthSync', () => ({ syncSession: vi.fn(async () => {}) }))
// v0.25.0: the positions a future's sheet reads for its ticket's product, and its lot size.
const book = vi.hoisted(() => ({ getPositions: vi.fn() }))
vi.mock('@/api/trading', async (original) => {
  const actual = await original<typeof import('@/api/trading')>()
  return { ...actual, tradingApi: { ...actual.tradingApi, getPositions: book.getPositions } }
})
vi.mock('@/sudarshan/watchlist/api', async (original) => ({
  ...(await original<typeof import('@/sudarshan/watchlist/api')>()),
  contractOf: async () => ({ lotSize: 250, tickSize: 0.05 }),
}))
vi.mock('@/api/oi-profile', () => ({
  oiProfileApi: { getUnderlyings: async () => ({ status: 'success', underlyings: [] }) },
}))

import { useAuthStore } from '@/stores/authStore'
import { frames } from '@/test/frames'
import { feed } from '@/test/marketDataHarness'
import {
  type BoardFuture,
  type OiRecordRead,
  readChain,
  readFutures,
  readListing,
  readOiRecord,
} from './api'
import { BuildupBoard } from './BuildupBoard'
import { noFigureWords, recordWords, sessionDay } from './buildupWords'
import { chainOf, LISTING } from './fixtures'
import OptionsPage from './OptionsPage'
import type { RecordReader } from './useBuildupBoard'

const NOW = Date.parse('2026-12-07T05:00:00Z') // Mon 7 Dec, 10:30 in India
const fut = (underlying: string, index = false): BoardFuture => ({
  symbol: `${underlying}29DEC26FUT`,
  exchange: 'NFO',
  underlying,
  expiry: '2026-12-29',
  index,
})
const NAMES = ['NIFTY', 'ACME', 'BOLT', 'CRANE', 'DELTA', 'EMBER']
const LIST = NAMES.map((name) => fut(name, name === 'NIFTY'))
const YESTERDAY: OiRecordRead = {
  state: 'ok',
  record: {
    session: 20261204,
    expected: 20261204,
    rows: ['NIFTY', 'ACME', 'BOLT', 'CRANE', 'DELTA'].map((name) => ({
      symbol: `${name}29DEC26FUT`,
      exchange: 'NFO',
      oi: 1_000_000,
      at: Date.parse('2026-12-04T10:20:00Z'), // 15:50 in India
    })),
    words: 'Open interest at the close of Fri 4 Dec, the session before today.',
  },
}
const kept: RecordReader = async () => YESTERDAY

function Where() {
  const location = useLocation()
  return <output data-testid="where">{location.pathname + location.search}</output>
}

async function settle() {
  for (let turn = 0; turn < 5; turn += 1) {
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
  }
  act(() => frames.flush())
}

async function open(record?: RecordReader, path = '/options?view=buildup') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route
            path="/options"
            element={record ? <BuildupBoard record={record} /> : <OptionsPage />}
          />
          <Route path="/options/:exchange/:underlying" element={<OptionsPage />} />
          <Route path="*" element={<p>another page</p>} />
        </Routes>
        <Where />
      </MemoryRouter>
    </QueryClientProvider>
  )
  await settle()
  return view
}

const tick = (name: string, ltp: number, oi: number) =>
  feed.push(`${name}29DEC26FUT`, 'NFO', { ltp, prev_close: 1000, oi }, 'websocket', NOW)

/** One of each state, one with no clear build-up and one the record does not list. */
function ticks() {
  act(() => {
    tick('NIFTY', 1012, 1_054_000) // long build-up
    tick('ACME', 992, 1_030_000) // short build-up
    tick('BOLT', 1005, 880_000) // short covering
    tick('CRANE', 995, 970_000) // long unwinding
    tick('DELTA', 1000.5, 1_200_000) // price +0.05%: no clear build-up
    tick('EMBER', 1010, 50_000) // not in the record
    frames.flush()
  })
}

/** `ms` on, with the screen's clock, which moves by the second, moved at once. */
function later(ms: number) {
  vi.mocked(Date.now).mockReturnValue(Date.now() + ms)
  act(() => void document.dispatchEvent(new Event('visibilitychange')))
}

const rowOf = (name: string) =>
  document.querySelector(`[data-board-row="NFO:${name}29DEC26FUT"]`) as HTMLElement
const order = () =>
  [...document.querySelectorAll('[data-board-row]')].map((each) =>
    (each.getAttribute('data-board-row') ?? '').replace('NFO:', '').replace('29DEC26FUT', '')
  )

vi.setConfig({ testTimeout: 30_000 })

beforeEach(() => {
  localStorage.clear()
  feed.reset()
  frames.install()
  ticket.props = []
  vi.spyOn(Date, 'now').mockReturnValue(NOW + 2000)
  calendar.state.open = true
  useAuthStore.setState({ apiKey: 'test-key', sessionChecked: true, brokerSessionExpired: false })
  vi.mocked(readFutures)
    .mockReset()
    .mockResolvedValue({ state: 'ok', words: null, futures: LIST, left_out: 0, now: NOW })
  vi.mocked(readListing)
    .mockReset()
    .mockResolvedValue({ state: 'ok', words: null, listing: LISTING })
  vi.mocked(readChain).mockReset().mockResolvedValue({ state: 'ok', words: null, chain: chainOf() })
  vi.mocked(readOiRecord).mockReset().mockResolvedValue({ state: 'off' })
  book.getPositions.mockReset().mockResolvedValue({ status: 'success', data: [] })
})

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('the build-up board', () => {
  it('is a view of the options page: /options?view=buildup, with the chain one tap away', async () => {
    await open()
    expect(screen.getByRole('heading', { level: 1, name: 'Build-up' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Option chain' })).toHaveAttribute('href', '/options')
    expect(readListing).not.toHaveBeenCalled()
    expect(readChain).not.toHaveBeenCalled()
  })

  it('has a Build-up chip on the chain’s header that opens it', async () => {
    await open(undefined, '/options/NFO/NIFTY')
    expect(screen.getByRole('link', { name: 'Build-up' })).toHaveAttribute(
      'href',
      '/options?view=buildup'
    )
  })

  it('says honestly that the last session’s open interest is not recorded, and names no state', async () => {
    await open()
    ticks()
    expect(readOiRecord).toHaveBeenCalledTimes(1)
    const note = document.querySelector('[data-buildup-record]') as HTMLElement
    expect(note).toHaveAttribute('data-buildup-record', 'off')
    expect(note).toHaveTextContent(
      "The last session's open interest was not recorded, so the board shows prices and open interest only. SUDARSHAN keeps it from the first close after the daily record is turned on."
    )
    expect(document.querySelectorAll('[data-board-row]')).toHaveLength(6)
    expect(document.querySelector('[data-buildup]')).toBeNull()
    for (const words of ['Long build-up', 'Short covering', 'No clear build-up'])
      expect(within(screen.getByRole('list', { name: 'Futures' })).queryByText(words)).toBeNull()
    // Prices and open interest are there, the price change with its sign and arrow.
    expect(rowOf('NIFTY')).toHaveTextContent('NIFTY Dec FUT')
    expect(rowOf('NIFTY')).toHaveTextContent('₹1,012.00')
    expect(rowOf('NIFTY')).toHaveTextContent('+1.20%')
    expect(rowOf('NIFTY')).toHaveTextContent('OI 10.5 L')
    expect(rowOf('NIFTY').querySelector('[data-direction="up"]')).not.toBeNull()
    // The chips carry no counts, since nothing was measured.
    expect(screen.getByRole('button', { name: 'Long build-up' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'All 6' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('writes each state in words with its two arrows, so it reads without colour', async () => {
    await open(kept)
    ticks()
    const tag = (name: string) => rowOf(name).querySelector('[data-buildup]') as HTMLElement
    const arrows = (name: string) =>
      [...tag(name).querySelectorAll('[data-direction]')].map((each) =>
        each.getAttribute('data-direction')
      )
    expect(tag('NIFTY')).toHaveTextContent('Long build-up: price up, open interest up')
    expect(arrows('NIFTY')).toEqual(['up', 'up'])
    expect(tag('ACME')).toHaveTextContent('Short build-up: price down, open interest up')
    expect(arrows('ACME')).toEqual(['down', 'up'])
    expect(tag('BOLT')).toHaveTextContent('Short covering: price up, open interest down')
    expect(arrows('BOLT')).toEqual(['up', 'down'])
    expect(tag('CRANE')).toHaveTextContent('Long unwinding: price down, open interest down')
    expect(arrows('CRANE')).toEqual(['down', 'down'])
    expect(tag('DELTA')).toHaveTextContent('No clear build-up')
    expect(tag('EMBER')).toHaveTextContent('no figure from Fri 4 Dec')
    expect(tag('EMBER')).not.toHaveTextContent(/new today|yesterday/)
    // The open-interest change carries its sign too.
    expect(rowOf('BOLT')).toHaveTextContent('−12.0%')
    expect(rowOf('NIFTY')).toHaveTextContent('+5.4%')
    expect(document.querySelector('[data-buildup-record]')).toHaveTextContent(
      /^OI change since Fri 4 Dec, 15:50$/
    )
  })

  it('names states from the screener’s record when the page reads it, and says which session', async () => {
    vi.mocked(readOiRecord).mockResolvedValue(YESTERDAY)
    await open() // the page's own board, with its own reader
    ticks()
    expect(readOiRecord).toHaveBeenCalledTimes(1)
    expect(rowOf('NIFTY').querySelector('[data-buildup="long_buildup"]')).not.toBeNull()
    expect(rowOf('BOLT').querySelector('[data-buildup="short_covering"]')).not.toBeNull()
    expect(screen.getByRole('button', { name: 'Long build-up 1' })).toBeInTheDocument()
    // Monday measures from Friday: the session is named, never called yesterday.
    const note = document.querySelector('[data-buildup-record]') as HTMLElement
    expect(note).toHaveTextContent('OI change since Fri 4 Dec, 15:50')
    expect(note).not.toHaveTextContent(/yesterday/i)
  })

  it('names the day it measures from, and says yesterday beside a row with no figure', async () => {
    const tuesday = Date.parse('2026-12-08T05:00:00Z') // Tue 8 Dec, 10:30 in India
    vi.spyOn(Date, 'now').mockReturnValue(tuesday)
    const monday = (YESTERDAY as Extract<OiRecordRead, { state: 'ok' }>).record
    vi.mocked(readOiRecord).mockResolvedValue({
      state: 'ok',
      record: {
        ...monday,
        session: 20261207,
        expected: 20261207,
        rows: monday.rows.map((row) => ({ ...row, at: Date.parse('2026-12-07T10:20:00Z') })),
      },
    })
    await open()
    ticks()
    expect(document.querySelector('[data-buildup-record]')).toHaveTextContent(
      'OI change since Mon 7 Dec, 15:50'
    )
    expect(rowOf('EMBER').querySelector('[data-buildup]')).toHaveTextContent(
      'no figure from yesterday'
    )
  })

  it('names a missed session and measures nothing from the older record it has', async () => {
    const friday = (YESTERDAY as Extract<OiRecordRead, { state: 'ok' }>).record
    vi.mocked(readOiRecord).mockResolvedValue({
      state: 'ok',
      record: { ...friday, session: 20261203, rows: [], words: 'made up' },
    })
    await open()
    ticks()
    const note = document.querySelector('[data-buildup-record]') as HTMLElement
    expect(note).toHaveAttribute('data-buildup-record', 'missed')
    expect(note).toHaveTextContent(
      "Fri 4 Dec's record is missing, so the board shows prices and open interest only."
    )
    expect(document.querySelector('[data-buildup]')).toBeNull()
  })

  it('counts the states in its chips and sorts by the size of the open-interest change', async () => {
    await open(kept)
    ticks()
    expect(screen.getByRole('button', { name: 'All 6' })).toBeInTheDocument()
    for (const words of ['Long build-up', 'Short build-up', 'Short covering', 'Long unwinding'])
      expect(screen.getByRole('button', { name: `${words} 1` })).toBeInTheDocument()
    // DELTA +20%, BOLT -12%, NIFTY +5.4%, ACME +3%, CRANE -3%, then EMBER with no figure.
    later(1000)
    expect(order()).toEqual(['DELTA', 'BOLT', 'NIFTY', 'ACME', 'CRANE', 'EMBER'])
    fireEvent.click(screen.getByRole('button', { name: 'Short covering 1' }))
    expect(order()).toEqual(['BOLT'])
    expect(screen.getByTestId('where')).toHaveTextContent(
      '/options?view=buildup&state=short_covering'
    )
    expect(screen.getByRole('button', { name: 'Short covering 1' })).toHaveAttribute(
      'aria-pressed',
      'true'
    )
    // A tick moves a row from one state to another: counted at once, listed at the next ranking.
    act(() => {
      tick('ACME', 1008, 900_000)
      frames.flush()
    })
    expect(screen.getByRole('button', { name: 'Short covering 2' })).toBeInTheDocument()
    later(1000)
    expect(order()).toEqual(['BOLT', 'ACME'])
  })

  // v0.26.0: ranked on every frame, a row moved from under the finger about to tap it.
  it('keeps every row in its place while a finger is down, its figures still moving', async () => {
    await open(kept)
    ticks()
    later(10_000)
    const placed = ['DELTA', 'BOLT', 'NIFTY', 'ACME', 'CRANE', 'EMBER']
    expect(order()).toEqual(placed)
    const finger = (name: string, count: number) =>
      act(() => {
        const event = new Event(name, { bubbles: true })
        Object.defineProperty(event, 'touches', { value: Array.from({ length: count }) })
        rowOf('CRANE').dispatchEvent(event)
      })
    finger('touchstart', 1)
    act(() => {
      tick('CRANE', 980, 1_500_000) // +50%: the largest change of all
      frames.flush()
    })
    later(30_000)
    expect(order()).toEqual(placed)
    expect(rowOf('CRANE')).toHaveTextContent('+50.0%')
    expect(rowOf('CRANE').querySelector('[data-buildup="short_buildup"]')).not.toBeNull()
    finger('touchend', 0)
    later(1000)
    expect(order()).toEqual(placed)
    later(1000) // two seconds after the finger left
    expect(order()).toEqual(['CRANE', 'DELTA', 'BOLT', 'NIFTY', 'ACME', 'EMBER'])
  })

  it('tells what the states mean, and how the list is sorted, from the info button', async () => {
    await open(kept)
    const info = screen.getByRole('button', { name: 'What the states mean' })
    expect(info).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('list', { name: 'What the states mean' })).toBeNull()
    fireEvent.click(info)
    const help = screen.getByRole('list', { name: 'What the states mean' })
    expect(info).toHaveAttribute('aria-expanded', 'true')
    expect(info).toHaveAttribute('aria-controls', help.id)
    expect(help).toHaveTextContent('Long build-up: price up and open interest up.')
    expect(help).toHaveTextContent('Upstox sends OI in steps, not with every trade.')
    expect(help).toHaveTextContent('never while a finger is on it')
    fireEvent.click(info)
    expect(screen.queryByRole('list', { name: 'What the states mean' })).toBeNull()
  })

  it('counts nothing until something is measured, and says prices come with the next session', async () => {
    // Review M5: market closed, the record kept, no frame from the feed: every row is a dash.
    calendar.state.open = false
    await open(kept)
    expect(screen.getByRole('button', { name: 'Long build-up' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Long build-up 0' })).toBeNull()
    expect(document.querySelector('[data-buildup-nothing-yet]')).toHaveTextContent(
      'No price or open interest has come yet, so nothing is counted. They come with the next session.'
    )
    act(() => {
      tick('NIFTY', 1012, 1_054_000)
      frames.flush()
    })
    expect(screen.getByRole('button', { name: 'Long build-up 1' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Short build-up 0' })).toBeInTheDocument()
    expect(document.querySelector('[data-buildup-nothing-yet]')).toBeNull()
  })

  it('says why futures that moved to the next contract at today’s expiry have no figure', async () => {
    // Server review L5: the record holds the contract that stopped, not the one now listed.
    vi.mocked(readFutures).mockResolvedValue({
      state: 'ok',
      words: null,
      futures: LIST.map((each) => (each.underlying === 'EMBER' ? { ...each, rolled: true } : each)),
      left_out: 0,
      now: NOW,
    })
    await open(kept)
    expect(document.querySelector('[data-buildup-rolled]')).toHaveTextContent(
      "1 future has moved to the next contract after today's expiry. The record has no figure for a new contract until the next close, so no OI change shows for it till then."
    )
  })

  it('opens the contract’s chart on a tap, and the row’s own sheet from More or a long press', async () => {
    const view = await open(kept)
    ticks()
    expect(within(rowOf('ACME')).getByRole('link')).toHaveAttribute(
      'href',
      '/chart/NFO/ACME29DEC26FUT'
    )
    fireEvent.click(screen.getByRole('button', { name: 'More for ACME Dec FUT' }))
    await settle()
    expect(screen.getByRole('dialog')).toHaveTextContent('ACME')
    expect(ticket.props).toEqual([]) // no ticket until Buy or Sell is tapped in the sheet
    view.unmount()
    await open(kept)
    ticks()
    fireEvent.contextMenu(within(rowOf('BOLT')).getByRole('link'))
    await settle()
    expect(screen.getByRole('dialog')).toHaveTextContent('BOLT')
  })

  // v0.25.0: an order on something already held uses its product, from this sheet too.
  it('opens a future held in NRML in NRML and says so; one not held opens as before', async () => {
    book.getPositions.mockResolvedValue({
      status: 'success',
      data: [{ symbol: 'ACME29DEC26FUT', exchange: 'NFO', product: 'NRML', quantity: -250 }],
    })
    await open(kept)
    ticks()
    expect(book.getPositions).not.toHaveBeenCalled() // read only for a sheet
    const tapIn = async (name: string, action: 'BUY' | 'SELL') => {
      vi.mocked(Date.now).mockReturnValue(NOW + 2000)
      fireEvent.click(screen.getByRole('button', { name: `More for ${name} Dec FUT` }))
      await settle()
      const sheet = screen.getByRole('dialog')
      const button = within(sheet).getByRole('button', { name: action })
      await waitFor(() => expect(button).toBeEnabled())
      vi.mocked(Date.now).mockReturnValue(NOW + 5000) // past the 500 ms guard
      return { sheet, button }
    }
    const acme = await tapIn('ACME', 'BUY')
    await waitFor(() =>
      expect(acme.sheet).toHaveTextContent('You hold −250 (NRML): its ticket opens in NRML.')
    )
    fireEvent.click(acme.button)
    await settle()
    expect(ticket.props.at(-1)).toMatchObject({
      symbol: 'ACME29DEC26FUT',
      exchange: 'NFO',
      action: 'BUY',
      lotSize: 250,
      product: 'NRML',
      strategy: 'Build-up',
    })
    expect(book.getPositions).toHaveBeenCalledTimes(1)
  })

  it('opens a future not held exactly as before', async () => {
    await open(kept)
    ticks()
    fireEvent.click(screen.getByRole('button', { name: 'More for BOLT Dec FUT' }))
    await settle()
    const sheet = screen.getByRole('dialog')
    const sell = within(sheet).getByRole('button', { name: 'SELL' })
    await waitFor(() => expect(sell).toBeEnabled())
    expect(sheet).not.toHaveTextContent('You hold')
    vi.mocked(Date.now).mockReturnValue(NOW + 5000)
    fireEvent.click(sell)
    await settle()
    const { symbol, exchange, action, lotSize, tickSize, product, strategy } = ticket.props.at(
      -1
    ) as Record<string, unknown>
    expect({ symbol, exchange, action, lotSize, tickSize, product, strategy }).toEqual({
      symbol: 'BOLT29DEC26FUT',
      exchange: 'NFO',
      action: 'SELL',
      lotSize: 250,
      tickSize: 0.05,
      product: 'MIS',
      strategy: 'Build-up',
    })
  })

  it('says Real-time only while ticks arrive, and Market closed when it is', async () => {
    const view = await open(kept)
    expect(screen.queryByText('Real-time')).toBeNull()
    ticks()
    expect(screen.getByText('Real-time')).toBeInTheDocument()
    view.unmount()
    calendar.state.open = false
    await open(kept)
    ticks()
    expect(screen.queryByText('Real-time')).toBeNull()
    expect(screen.getByText('Market closed')).toBeInTheDocument()
    expect(rowOf('NIFTY')).toHaveTextContent('₹1,012.00')
  })

  it('lets every subscription go on leaving', async () => {
    const view = await open(kept)
    expect(feed.live()).toHaveLength(6)
    view.unmount()
    expect(feed.live()).toEqual([])
  })

  it('says what could not be read, with Try again, and how many it does not follow', async () => {
    vi.mocked(readFutures).mockResolvedValue({
      state: 'unavailable',
      words: 'The list of futures could not be read. Try again in a moment.',
      futures: [],
      left_out: 0,
      now: 0,
    })
    const view = await open(kept)
    expect(screen.getByText(/could not be read\. Try again in a moment/)).toBeInTheDocument()
    vi.mocked(readFutures).mockResolvedValue({
      state: 'ok',
      words: null,
      futures: LIST,
      left_out: 3,
      now: NOW,
    })
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await settle()
    expect(document.querySelectorAll('[data-board-row]')).toHaveLength(6)
    expect(document.querySelector('[data-buildup-left-out]')).toHaveTextContent(
      '3 more futures are listed and not followed here: the board follows 6 at a time.'
    )
    view.unmount()
  })

  it('reads nothing and follows nothing while the Upstox login is missing', async () => {
    useAuthStore.setState({ apiKey: 'test-key', sessionChecked: true, brokerSessionExpired: true })
    await open(kept)
    expect(readFutures).not.toHaveBeenCalled()
    expect(feed.live()).toEqual([])
    expect(document.querySelector('[data-board-row]')).toBeNull()
  })
})

describe('the board’s sentences', () => {
  it('names the session it measures from, and the one that is missing', () => {
    expect(sessionDay(20261204)).toBe('Fri 4 Dec')
    const friday = { session: 20261204, at: null, yesterday: false }
    expect(recordWords({ kind: 'ok', ...friday })).toBe('OI change since Fri 4 Dec')
    expect(recordWords({ kind: 'ok', session: 20261207, at: null, yesterday: true })).toBe(
      'OI change since Mon 7 Dec'
    )
    expect(recordWords({ kind: 'missed', expected: 20261204, yesterday: false })).toBe(
      "Fri 4 Dec's record is missing, so the board shows prices and open interest only. OI change returns after the next recorded close."
    )
    expect(recordWords({ kind: 'missed', expected: 20261207, yesterday: true })).toMatch(
      /^Yesterday's record is missing,/
    )
    expect(recordWords({ kind: 'missed', expected: null, yesterday: false })).toMatch(
      /^The last session's record/
    )
    expect(recordWords({ kind: 'off', expected: 20261204, yesterday: false })).toBe(
      "Fri 4 Dec's open interest was not recorded, so the board shows prices and open interest only. SUDARSHAN keeps it from the first close after the daily record is turned on."
    )
    expect(recordWords({ kind: 'failed' })).toMatch(/could not be read just now/)
    expect(recordWords({ kind: 'reading' })).toBe("Reading the last session's open interest.")
    expect(noFigureWords({ kind: 'ok', ...friday })).toBe('no figure from Fri 4 Dec')
    expect(noFigureWords({ kind: 'ok', session: 20261207, at: null, yesterday: true })).toBe(
      'no figure from yesterday'
    )
    expect(noFigureWords({ kind: 'off', expected: null, yesterday: false })).toBeNull()
  })

  it('never says yesterday of an older session, and never guesses why one is missing', () => {
    const older = [
      recordWords({ kind: 'ok', session: 20261204, at: 0, yesterday: false }),
      recordWords({ kind: 'missed', expected: 20261204, yesterday: false }),
      recordWords({ kind: 'off', expected: 20261204, yesterday: false }),
      recordWords({ kind: 'off', expected: null, yesterday: false }),
      recordWords({ kind: 'failed' }),
      recordWords({ kind: 'reading' }),
      noFigureWords({ kind: 'ok', session: 20261204, at: 0, yesterday: false }),
    ].join(' ')
    expect(older).not.toMatch(/yesterday/i)
    expect(recordWords({ kind: 'missed', expected: 20261204, yesterday: false })).not.toMatch(
      /server|not running|15:50/
    )
  })

  it('never tells the trader what to do or what comes next', () => {
    const said = [
      recordWords({ kind: 'off', expected: null, yesterday: false }),
      recordWords({ kind: 'missed', expected: 20261204, yesterday: false }),
      recordWords({ kind: 'failed' }),
      recordWords({ kind: 'ok', session: 20261204, at: 0, yesterday: false }),
    ].join(' ')
    expect(said).not.toMatch(/\b(buy|sell|bullish|bearish|will)\b/i)
  })
})
