import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import {
  type InitialEntry,
  MemoryRouter,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from 'react-router'
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import type { ChartStateView } from '@/lib/trading/chartState'
import type { LiveStatus } from '@/lib/trading/liveStatus'
import { useAuthStore } from '@/stores/authStore'
import type { FeedLine } from '@/sudarshan/dashboard/live'
import { rememberProduct } from '@/sudarshan/ticket/productPref'
import { OPEN_GUARD } from '@/sudarshan/watchlist/openGuard'
import type { PhoneChartCallbacks, PhoneTick } from './phoneChart'
import { SIDEWAYS_QUERY } from './usePhoneLayout'

const fakes = vi.hoisted(() => ({
  charts: [] as Array<{
    opts: { callbacks: PhoneChartCallbacks; appMode: string; style?: string }
    load: ReturnType<typeof vi.fn>
    setAppMode: ReturnType<typeof vi.fn>
    setStyle: ReturnType<typeof vi.fn>
    setStudies: ReturnType<typeof vi.fn>
    setTick: ReturnType<typeof vi.fn>
    setDepthLevels: ReturnType<typeof vi.fn>
    legendRows: ReturnType<typeof vi.fn>
    destroy: ReturnType<typeof vi.fn>
    barAt: ReturnType<typeof vi.fn>
    barX: ReturnType<typeof vi.fn>
    priceAt: ReturnType<typeof vi.fn>
    setOverlays: ReturnType<typeof vi.fn>
    drawings: {
      setTool: ReturnType<typeof vi.fn>
      cancel: ReturnType<typeof vi.fn>
      undo: ReturnType<typeof vi.fn>
      setNote: ReturnType<typeof vi.fn>
      noteOf: ReturnType<typeof vi.fn>
      placed(): void
    }
    moveLines(ys: Array<{ id: string; y: number }>): void
  }>,
  /** The books the chart's lines are read from (C5). */
  positions: [] as unknown[],
  orders: [] as unknown[],
  alerts: [] as unknown[],
  config: { apiKey: 'test-key', wsUrl: 'ws://test.invalid' } as unknown,
  /** The master's answer for an instrument, or one per symbol (TD2: 'unlisted' when it has none). */
  instrument: { name: 'STATE BANK OF INDIA', lotSize: 1, tickSize: 0.05 } as unknown,
  /** TD2: the expiry days the master lists, per underlying, exchange and kind. */
  expiries: (() => null) as (symbol: string, exchange: string, kind: string) => string[] | null,
  /** TD2: every read the page made of the master (symbol) and of the expiry list. */
  reads: [] as string[],
  /** What the broker offers, as the terminal groups it (Upstox's set). */
  intervals: null as unknown,
  /** Every study on offer, and the owner's files that failed, as the host gives them (C4). */
  catalogue: [] as Array<{ id: string; name: string; category: string; mine: boolean }>,
  problems: [] as string[],
  /** A contract's open interest at the previous session's close (C9), and how often it was read. */
  prevOi: null as number | null,
  prevOiReads: 0,
  /** The price at a held finger's height, as the host gives it (C10). */
  heldPrice: 814.35 as number | null,
}))

const MONTHS = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']
/** A NIFTY contract expiring `days` from today in India, as OpenAlgo writes it: still trading. */
function niftyIn(days: number, tail: string): string {
  const day = new Date(Date.now() + 19_800_000 + days * 86_400_000)
  const dd = String(day.getUTCDate()).padStart(2, '0')
  return `NIFTY${dd}${MONTHS[day.getUTCMonth()]}${String(day.getUTCFullYear()).slice(2)}${tail}`
}
/** TD2: a call that trades whatever day the tests run on (a dated one expires under them). */
const LIVE_CALL = niftyIn(7, '25900CE')

const UPSTOX_INTERVALS = [
  { label: 'minutes', items: ['1m', '2m', '3m', '5m', '10m', '15m', '30m'] },
  { label: 'hours', items: ['1h', '2h', '3h', '4h'] },
  { label: 'days', items: ['D'] },
  { label: 'weeks', items: ['W'] },
  { label: 'months', items: ['M'] },
]

vi.mock('./phoneChart', () => ({
  isQuoteOnly: (exchange: string) => exchange.endsWith('_INDEX'),
  PhoneChart: class {
    opts: unknown
    load = vi.fn(async () => {})
    setAppMode = vi.fn()
    setStyle = vi.fn(async () => {})
    setStudies = vi.fn(async (_set: Array<{ id: string }>) => {})
    setTick = vi.fn()
    setDepthLevels = vi.fn()
    loadIndicatorTier = vi.fn(async () => true)
    loadMyScripts = vi.fn(async () => fakes.problems)
    catalogue = vi.fn(() => fakes.catalogue)
    /** EMA's form, its values over the defaults as the page last set them. */
    studyForm = vi.fn((index: number) => {
      const entry = this.setStudies.mock.lastCall?.[0]?.[index] as
        | { id: string; settings: Record<string, unknown> }
        | undefined
      if (!entry) return null
      return {
        name: 'EMA',
        fields: [
          { key: 'length', type: 'number', label: 'Length', min: 1, max: 500, step: 1 },
          {
            key: 'source',
            type: 'select',
            label: 'Source',
            options: [
              { label: 'Close', value: 'close' },
              { label: 'Open', value: 'open' },
            ],
          },
        ],
        values: { length: 9, source: 'close', ...entry.settings },
      }
    })
    studyFacts = vi.fn((id: string) =>
      id === 'rsi' || id === 'macd' || id === 'atr'
        ? { name: id.toUpperCase(), placement: 'pane' }
        : null
    )
    /** One line per study the page last set, as the host gives them. */
    legendRows = vi.fn(() =>
      (this.setStudies.mock.lastCall?.[0] ?? []).map((entry: { id: string }, i: number) => ({
        key: `${i}:${entry.id}`,
        title: entry.id.toUpperCase(),
        params: '',
        values: ['1.00'],
        pane: 0,
        top: 0,
      }))
    )
    destroy = vi.fn()
    barAt = vi.fn(() => ({
      time: Date.UTC(2026, 9, 20, 4, 45) / 1000,
      open: 812.5,
      high: 815.25,
      low: 811,
      close: 814.1,
      volume: 1_234_567,
    }))
    barX = vi.fn(() => 120)
    priceAt = vi.fn(() => fakes.heldPrice)
    /** A line shown at another price while its move is asked or sent (N7). */
    previewLine = vi.fn()
    /** The drawings host (C7), as the page drives it. */
    drawings = (() => {
      let state = {
        tool: null as string | null,
        count: 0,
        canUndo: false,
        failed: false,
        selected: null as null | { id: string; tool: string; label: string; ink: number | null },
        locked: 0,
      }
      const heard = new Set<() => void>()
      const set = (next: Partial<typeof state>) => {
        state = { ...state, ...next }
        for (const listener of heard) listener()
      }
      return {
        state: () => state,
        subscribe: (listener: () => void) => {
          heard.add(listener)
          return () => heard.delete(listener)
        },
        setTool: vi.fn(async (tool: string | null) => set({ tool })),
        cancel: vi.fn(() => set({ tool: null })),
        undo: vi.fn(() => set({ canUndo: false, count: 0 })),
        setNote: vi.fn(),
        noteOf: vi.fn(() => ''),
        placed: () => set({ tool: null, count: state.count + 1, canUndo: true }),
      }
    })()
    /** The lines the page laid over the chart (C5), and where the host says each stands. */
    setOverlays = vi.fn()
    private ys: Array<{ id: string; y: number }> = []
    private readonly heard = new Set<() => void>()
    overlayLayout = () => this.ys
    onOverlayLayout = (listener: () => void) => {
      this.heard.add(listener)
      return () => this.heard.delete(listener)
    }
    moveLines(ys: Array<{ id: string; y: number }>) {
      this.ys = ys
      for (const listener of this.heard) listener()
    }
    /** SUDARSHAN M14.8: what a trade opened from its sheet asks of the host. */
    onLoaded = vi.fn(() => () => {})
    barTimes = vi.fn(() => [] as number[])
    showBars = vi.fn()
    constructor(opts: unknown) {
      this.opts = opts
      fakes.charts.push(this as never)
    }
  },
}))
// SUDARSHAN M14.8: the journal's answer for a trade opened from its sheet.
const journal = vi.hoisted(() => ({ call: vi.fn() }))
vi.mock('@/sudarshan/journal/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/journal/api')>()),
  journalCall: (...args: unknown[]) => journal.call(...args),
}))
vi.mock('@/api/trading', () => ({
  tradingApi: {
    getPositions: vi.fn(async () => ({ status: 'success', data: fakes.positions })),
    getOrders: vi.fn(async () => ({
      status: 'success',
      data: { orders: fakes.orders, statistics: {} },
    })),
    modifyOrder: vi.fn(async () => ({ status: 'success' })),
  },
}))
vi.mock('./api', () => ({
  loadFeedConfig: async () => fakes.config,
  loadInstrument: async (_key: string, symbol: string, exchange: string) => {
    fakes.reads.push(`symbol ${exchange}:${symbol}`)
    return typeof fakes.instrument === 'function' ? fakes.instrument(symbol) : fakes.instrument
  },
  loadExpiries: async (_key: string, symbol: string, exchange: string, kind: string) => {
    fakes.reads.push(`expiry ${exchange}:${symbol} ${kind}`)
    return fakes.expiries(symbol, exchange, kind)
  },
  loadIntervals: async () => fakes.intervals,
  loadPreviousOi: async () => {
    fakes.prevOiReads += 1
    return fakes.prevOi
  },
  searchSymbols: async () => [],
}))
// Both close themselves the way the real dialogs do: the action's own
// callback first, then onOpenChange(false).
vi.mock('@/components/trading/PlaceOrderDialog', () => ({
  PlaceOrderDialog: (props: {
    open: boolean
    onOpenChange(open: boolean): void
    onSuccess?(orderId: string): void
    action: string
    product: string
    lotSize: number
    tickSize: number
    strategy: string
    symbol: string
    exchange: string
    priceType?: string
    price?: number
    heldNote?: string
  }) =>
    props.open ? (
      <div role="dialog" aria-label="Order ticket">
        {props.heldNote && <p data-testid="ticket-held-note">{props.heldNote}</p>}
        {[
          props.action,
          props.symbol,
          props.exchange,
          props.product,
          props.lotSize,
          props.strategy,
          props.priceType ?? 'MARKET',
          props.price ?? 'no price',
        ]
          .map(String)
          .join(' ')}
        <button
          type="button"
          className="h-12"
          onClick={() => {
            props.onSuccess?.('1')
            props.onOpenChange(false)
          }}
        >
          Place order
        </button>
      </div>
    ) : null,
}))
vi.mock('@/components/trading/SymbolSearchDialog', () => ({
  SymbolSearchDialog: (props: {
    open: boolean
    onOpenChange(open: boolean): void
    onPick(row: { symbol: string; exchange: string }): void
  }) =>
    props.open ? (
      <div role="dialog" aria-label="Symbol Search">
        <button
          type="button"
          className="h-12"
          onClick={() => {
            props.onPick({ symbol: 'RELIANCE', exchange: 'NSE' })
            props.onOpenChange(false)
          }}
        >
          RELIANCE
        </button>
      </div>
    ) : null,
}))

// SUDARSHAN M10.2: the market alert form the bell opens: its own price stream and its save.
vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
// SUDARSHAN M4.15 N13.2: the strip's two reads. None listed unless a test says otherwise, so the
// index charts of the tests above draw as they did.
const strip = vi.hoisted(() => ({
  listing: vi.fn(),
  chain: vi.fn(),
  /** v0.25.0: the options' own hours the page asks for (none unless a test says). */
  hours: vi.fn((_exchange: string | null): unknown => null),
}))
vi.mock('./useSessionCalendar', () => ({
  useSessionCalendar: (exchange: string | null) => strip.hours(exchange),
}))
vi.mock('@/sudarshan/options/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/options/api')>()),
  readListing: strip.listing,
  readChain: strip.chain,
}))
const alerting = vi.hoisted(() => ({
  create: vi.fn(),
  prefs: vi.fn(async () => ({ telegram: true, app: true })),
  toasts: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))
vi.mock('@/api/marketAlerts', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/marketAlerts')>()),
  marketAlertsApi: {
    create: alerting.create,
    prefs: alerting.prefs,
    state: async () => ({ enabled: true, alerts: fakes.alerts }),
  },
}))
vi.mock('@/utils/toast', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/utils/toast')>()),
  toast: alerting.toasts,
}))

import { QueryClientProvider } from '@tanstack/react-query'
import { createQueryClient } from '@/app/providers'
import MarketDataContext from '@/contexts/MarketDataContext'
import { MarketDataManager } from '@/lib/MarketDataManager'
import { feed } from '@/test/marketDataHarness'
import ChartPage from './ChartPage'

function Where() {
  const location = useLocation()
  return <output aria-label="Location">{location.pathname + location.search}</output>
}

/** The phone's own Back, which a page cannot see coming. */
function PhoneBack() {
  const navigate = useNavigate()
  return (
    <button type="button" className="h-12" onClick={() => navigate(-1)}>
      Phone back
    </button>
  )
}

/** A laptop browser's Forward (v0.26.0, F3); the installed phone app has none. */
function BrowserForward() {
  const navigate = useNavigate()
  return (
    <button type="button" className="h-12" onClick={() => navigate(1)}>
      Browser forward
    </button>
  )
}

function renderAt(path: InitialEntry, before: InitialEntry[] = []) {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[...before, path]}>
        <Routes>
          <Route path="/chart" element={<ChartPage />} />
          <Route path="/chart/:exchange/:symbol" element={<ChartPage />} />
          <Route path="*" element={<p>Elsewhere</p>} />
        </Routes>
        <Where />
        <PhoneBack />
        <BrowserForward />
      </MemoryRouter>
    </QueryClientProvider>
  )
}

const chart = () => {
  const latest = fakes.charts.at(-1)
  if (!latest) throw new Error('no chart was built')
  return latest
}

const status = (line: FeedLine, opensAt: number | null = null): LiveStatus => ({
  line,
  lastTickAt: null,
  lastUpdateAt: null,
  lastTickTime: null,
  staleAfterMs: 30_000,
  opensAt,
})

function emit(fn: (callbacks: PhoneChartCallbacks) => void) {
  act(() => fn(chart().opts.callbacks))
}

/** A finger held on the chart until the candle under it is read. */
async function hold() {
  const down = new MouseEvent('pointerdown', { bubbles: true, clientX: 120, clientY: 200 })
  Object.assign(down, { pointerId: 1, pointerType: 'touch' })
  fireEvent(screen.getByTestId('chart-surface'), down)
  const readout = await screen.findByTestId('chart-readout', {}, { timeout: 2000 })
  fireEvent(
    readout,
    Object.assign(new MouseEvent('pointerup', { bubbles: true }), {
      pointerId: 1,
      pointerType: 'touch',
    })
  )
  return readout
}

/** A finger's touch on a control, as a phone sends it before the tap. */
function touch(element: Element) {
  const down = new MouseEvent('pointerdown', { bubbles: true })
  Object.assign(down, { pointerId: 2, pointerType: 'touch' })
  fireEvent(element, down)
}

/** The phone, upright or on its side, as the page's media query hears it; turned on demand. */
function phoneHeld(initial: 'upright' | 'sideways') {
  let way = initial
  const listeners = new Set<() => void>()
  const spy = vi.spyOn(window, 'matchMedia').mockImplementation(
    (query: string) =>
      ({
        get matches() {
          return way === 'sideways' && query === SIDEWAYS_QUERY
        },
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: (_type: string, listener: () => void) => listeners.add(listener),
        removeEventListener: (_type: string, listener: () => void) => listeners.delete(listener),
        dispatchEvent: vi.fn(),
      }) as unknown as MediaQueryList
  )
  return {
    spy,
    turn(next: 'upright' | 'sideways') {
      way = next
      act(() => {
        for (const listener of [...listeners]) listener()
      })
    },
  }
}

async function opened(path: InitialEntry = '/chart/NSE/SBIN', before: InitialEntry[] = []) {
  const view = renderAt(path, before)
  await waitFor(() => expect(fakes.charts.length).toBeGreaterThan(0))
  await waitFor(() => expect(chart().load).toHaveBeenCalled())
  return view
}

/** N15.1: the chart's settings, in their sheet behind the tools row's last button. */
async function openSettings() {
  await userEvent.click(screen.getByRole('button', { name: 'Chart settings' }))
  return screen.findByRole('dialog', { name: 'Chart settings' })
}

beforeEach(() => {
  strip.listing.mockReset().mockResolvedValue({ state: 'none', words: null, listing: null })
  strip.chain.mockReset().mockResolvedValue({ state: 'none', words: null, chain: null })
  fakes.charts.length = 0
  fakes.config = { apiKey: 'test-key', wsUrl: 'ws://test.invalid' }
  useAuthStore.setState({ apiKey: 'test-key', sessionChecked: true, brokerSessionExpired: false })
  fakes.instrument = { name: 'STATE BANK OF INDIA', lotSize: 1, tickSize: 0.05 }
  fakes.expiries = () => null
  fakes.reads = []
  fakes.intervals = UPSTOX_INTERVALS
  fakes.catalogue = [
    { id: 'ichimoku', name: 'Ichimoku Cloud', category: 'Trend', mine: false },
    { id: 'stochastic', name: 'Stochastic', category: 'Momentum', mine: false },
  ]
  fakes.problems = []
  fakes.prevOi = null
  fakes.prevOiReads = 0
  fakes.heldPrice = 814.35
  fakes.positions = []
  fakes.orders = []
  fakes.alerts = []
  localStorage.clear()
  Object.defineProperty(window, 'innerWidth', { configurable: true, value: 390 })
  Object.defineProperty(window, 'innerHeight', { configurable: true, value: 844 })
})

afterEach(() => {
  Reflect.deleteProperty(navigator, 'wakeLock')
})

/** 09:05 on a trading day: Upstox sends INDIA VIX's last close as this morning's level. */
function preOpenClock() {
  vi.useFakeTimers({ toFake: ['Date'], shouldAdvanceTime: true })
  vi.setSystemTime(Date.parse('2026-12-30T09:05:00+05:30'))
  onTestFinished(() => void vi.useRealTimers())
}
async function idleThenWorkedOut() {
  const level = (ltp: number) =>
    emit((cb) => cb.onTick({ ltp, time: null, tradeTime: null, at: Date.now(), polled: false }))
  level(13.1)
  emit((cb) => cb.onPrevClose?.(13.1))
  expect(screen.getByTestId('chart-ltp')).toHaveTextContent('13.10')
  expect(screen.getByRole('region', { name: 'Price' })).not.toHaveTextContent('%')
  level(13.24)
  await waitFor(() =>
    expect(screen.getByTestId('chart-change')).toHaveTextContent('+0.14 points (+1.07%)')
  )
}

describe('the phone chart page at 390 px', () => {
  it('names the instrument and loads it at the timeframe last chosen', async () => {
    localStorage.setItem('sudarshan-chart-interval', '15m')
    await opened()
    expect(screen.getByRole('button', { name: 'SBIN on NSE. Change instrument' })).toBeVisible()
    await screen.findByText('NSE · STATE BANK OF INDIA')
    expect(chart().load).toHaveBeenCalledWith('SBIN', 'NSE', '15m')
    expect(screen.getByRole('button', { name: '15m' })).toHaveAttribute('aria-pressed', 'true')
    expect(localStorage.getItem('sudarshan-chart-last')).toBe('{"symbol":"SBIN","exchange":"NSE"}')
  })

  it('shows the price, its change with sign and arrow, and the last tick', async () => {
    await opened()
    expect(screen.getByTestId('chart-ltp')).toHaveTextContent('No price yet')
    const tick: PhoneTick = {
      ltp: 1234.5,
      time: Date.UTC(2026, 9, 20, 4, 45, 32) / 1000,
      tradeTime: null,
      at: Date.now(),
      polled: false,
    }
    emit((cb) => {
      cb.onTick(tick)
      cb.onPrevClose?.(1200)
      cb.onStatus(status({ kind: 'live' }))
    })
    expect(screen.getByTestId('chart-ltp')).toHaveTextContent('1,234.50')
    const change = screen.getByTestId('chart-change')
    expect(change).toHaveTextContent('+₹34.50 (+2.88%)')
    expect(change.querySelector('[data-direction="up"]')).not.toBeNull()
    expect(screen.getByTestId('chart-last-tick')).toHaveTextContent('Last tick 10:15:32')
    expect(screen.getByText('Real-time')).toBeVisible()
  })

  // v0.29.3: on 29 Dec the bar cut the contract's code short on the phone ("NIFTY05JAN27252..."),
  // so neither its strike nor its side could be read.
  it('names a contract by its words, with its expiry beside the exchange', async () => {
    fakes.instrument = { name: 'NIFTY 25900 CE', lotSize: 65, tickSize: 0.05 }
    await opened(`/chart/NFO/${LIVE_CALL}`)
    const [, day, month, year] = /^NIFTY(\d\d)([A-Z]{3})(\d\d)/.exec(LIVE_CALL) as RegExpExecArray
    const expiry = `${Number(day)} ${month[0]}${month.slice(1).toLowerCase()} 20${year}`
    const bar = screen.getByRole('button', {
      name: `NIFTY 25,900 CE, NFO · ${expiry}. Change instrument`,
    })
    expect(within(bar).getByText('NIFTY 25,900 CE')).toBeVisible()
    expect(within(bar).getByText(`NFO · ${expiry}`)).toBeVisible()
    expect(bar).not.toHaveTextContent(LIVE_CALL)
    cleanup()
    fakes.instrument = { name: 'NIFTY FUT', lotSize: 65, tickSize: 0.1 }
    await opened(`/chart/NFO/${niftyIn(7, 'FUT')}`)
    expect(
      screen.getByRole('button', { name: `NIFTY FUT, NFO · ${expiry}. Change instrument` })
    ).toBeVisible()
  })

  it("writes an index's change in points, never in rupees; a contract keeps rupees (v0.25.0)", async () => {
    await opened('/chart/NSE_INDEX/NIFTY')
    emit((cb) => {
      cb.onTick({ ltp: 25931.5, time: null, tradeTime: null, at: Date.now(), polled: false })
      cb.onPrevClose?.(25843.5)
    })
    const change = screen.getByTestId('chart-change')
    expect(change).toHaveTextContent('+88.00 points (+0.34%)')
    expect(change).not.toHaveTextContent('₹')
    // The word is for a screen reader; the eye reads a broker's "+88.00 (+0.34%)".
    expect(within(change).getByText('points')).toHaveClass('sr-only')
    emit((cb) =>
      cb.onTick({ ltp: 25800, time: null, tradeTime: null, at: Date.now(), polled: false })
    )
    await waitFor(() =>
      expect(screen.getByTestId('chart-change')).toHaveTextContent('−43.50 points (−0.17%)')
    )
    cleanup()
    fakes.instrument = { name: 'NIFTY 25900 CE', lotSize: 65, tickSize: 0.05 }
    await opened(`/chart/NFO/${LIVE_CALL}`)
    emit((cb) => {
      cb.onTick({ ltp: 102.5, time: null, tradeTime: null, at: Date.now(), polled: false })
      cb.onPrevClose?.(100)
    })
    expect(screen.getByTestId('chart-change')).toHaveTextContent('+₹2.50 (+2.50%)')
  })

  it('has no change for an index before it is worked out in the morning, never 0.00% (E43)', async () => {
    preOpenClock()
    await opened('/chart/NSE_INDEX/INDIAVIX')
    await idleThenWorkedOut()
  })

  it('writes a fall with a minus sign and a down arrow, not colour alone', async () => {
    await opened()
    emit((cb) => {
      cb.onTick({ ltp: 98, time: null, tradeTime: null, at: Date.now(), polled: false })
      cb.onPrevClose?.(100)
    })
    const change = screen.getByTestId('chart-change')
    expect(change).toHaveTextContent('−₹2.00 (−2.00%)')
    expect(change.querySelector('[data-direction="down"]')).not.toBeNull()
  })

  // Each line is made as its test runs: made as the file loads, a slow machine had it 12 s old by
  // then, and "updated 3s ago" had two digits (v0.26.0).
  it.each<[string, () => FeedLine, RegExp]>([
    ['Real-time', () => ({ kind: 'live' }), /^Real-time$/],
    [
      'Delayed',
      () => ({ kind: 'polling', at: Date.now() - 3000, stale: false }),
      /^Delayed · updated \ds ago$/,
    ],
    [
      'Stale',
      () => ({ kind: 'delayed', at: Date.now() - 40_000, stale: true }),
      /^Stale · updated \d+s ago$/,
    ],
    [
      'Reconnecting',
      () => ({ kind: 'connecting', at: Date.now() - 5000, stale: false, again: true }),
      /^Reconnecting · updated \ds ago$/,
    ],
    ['Market closed', () => ({ kind: 'closed' }), /^Market closed$/],
  ])('says %s with a word and a mark, never colour alone', async (_name, line, words) => {
    await opened()
    emit((cb) => cb.onStatus(status(line())))
    const chip = document.querySelector('[data-feed]')
    expect(chip?.textContent).toMatch(words)
    expect(chip?.querySelector('svg, [aria-hidden="true"]')).not.toBeNull()
  })

  it('greys the price while it is not real-time and should be', async () => {
    await opened()
    emit((cb) => {
      cb.onTick({ ltp: 100, time: null, tradeTime: null, at: Date.now(), polled: true })
      cb.onStatus(status({ kind: 'connecting', at: Date.now(), stale: false, again: true }))
    })
    expect(screen.getByTestId('chart-ltp')).toHaveClass('text-muted-foreground')
    emit((cb) => cb.onStatus(status({ kind: 'live' })))
    expect(screen.getByTestId('chart-ltp')).not.toHaveClass('text-muted-foreground')
  })

  it('says when a closed market opens', async () => {
    await opened()
    const opens = Date.UTC(2026, 9, 22, 3, 45) / 1000
    emit((cb) => cb.onStatus(status({ kind: 'closed' }, opens)))
    expect(screen.getByTestId('chart-last-tick')).toHaveTextContent(/^Opens (at 09:15|Thu 09:15)$/)
  })

  it('switches timeframe and remembers it on this phone', async () => {
    await opened()
    expect(screen.getByRole('button', { name: '5m' })).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(screen.getByRole('button', { name: '1h' }))
    expect(chart().load).toHaveBeenLastCalledWith('SBIN', 'NSE', '1h')
    expect(screen.getByRole('button', { name: '1h' })).toHaveAttribute('aria-pressed', 'true')
    expect(localStorage.getItem('sudarshan-chart-interval')).toBe('1h')
  })

  it('offers every timeframe the broker has from More, and a pick off the chips takes its place', async () => {
    await opened()
    await userEvent.click(screen.getByRole('button', { name: 'More timeframes' }))
    const sheet = await screen.findByRole('dialog', { name: 'Timeframe' })
    for (const heading of ['Minutes', 'Hours', 'Days', 'Weeks', 'Months'])
      expect(within(sheet).getByRole('heading', { name: heading })).toBeVisible()
    expect(within(sheet).getByRole('button', { name: '1M, 1 month' })).toBeVisible()
    await userEvent.click(within(sheet).getByRole('button', { name: '2h, 2 hours' }))
    expect(chart().load).toHaveBeenLastCalledWith('SBIN', 'NSE', '2h')
    expect(localStorage.getItem('sudarshan-chart-interval')).toBe('2h')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Timeframe' })).toBeNull())
    // Not pinned, so it shows in More's place, as the timeframe in use.
    const more = screen.getByRole('button', { name: '2h, more timeframes' })
    expect(more).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: '5m' })).toHaveAttribute('aria-pressed', 'false')
  })

  it('pins up to six chips, says why a seventh is refused, and keeps the pins on this phone', async () => {
    await opened()
    await userEvent.click(screen.getByRole('button', { name: 'More timeframes' }))
    const sheet = await screen.findByRole('dialog', { name: 'Timeframe' })
    const pin = (name: string) => within(sheet).getByRole('button', { name: `Pin ${name}` })
    expect(pin('3 minutes')).toHaveAttribute('aria-pressed', 'true')
    expect(pin('3 minutes')).toHaveTextContent('Pinned')
    await userEvent.click(pin('2 hours'))
    expect(within(sheet).getByRole('status')).toHaveTextContent(
      'Six timeframes are pinned. Unpin one to pin another.'
    )
    expect(pin('2 hours')).toHaveAttribute('aria-pressed', 'false')
    await userEvent.click(pin('3 minutes'))
    await userEvent.click(pin('2 hours'))
    expect(within(sheet).queryByRole('status')).toBeNull()
    await userEvent.click(within(sheet).getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Timeframe' })).toBeNull())
    expect(JSON.parse(localStorage.getItem('sudarshan-chart-pinned') ?? '[]')).toEqual([
      '1m',
      '5m',
      '15m',
      '1h',
      '2h',
      'D',
    ])
    const row = screen.getByRole('group', { name: 'Timeframe' })
    expect(
      within(row)
        .getAllByRole('button')
        .map((b) => b.textContent)
    ).toEqual(['1m', '5m', '15m', '1h', '2h', '1D', 'More'])
  })

  it('keeps one chip pinned, and shows only chips the broker offers', async () => {
    localStorage.setItem('sudarshan-chart-pinned', JSON.stringify(['5m', '45m']))
    fakes.intervals = [{ label: 'minutes', items: ['1m', '5m', '15m'] }]
    await opened()
    const row = screen.getByRole('group', { name: 'Timeframe' })
    await waitFor(() =>
      expect(
        within(row)
          .getAllByRole('button')
          .map((b) => b.textContent)
      ).toEqual(['5m', 'More'])
    )
    await userEvent.click(screen.getByRole('button', { name: 'More timeframes' }))
    const sheet = await screen.findByRole('dialog', { name: 'Timeframe' })
    await userEvent.click(within(sheet).getByRole('button', { name: 'Pin 5 minutes' }))
    expect(within(sheet).getByRole('status')).toHaveTextContent(
      'One timeframe stays pinned above the chart.'
    )
  })

  it('moves off a timeframe this broker does not offer, to one it does', async () => {
    localStorage.setItem('sudarshan-chart-interval', '45m')
    await opened()
    await waitFor(() => expect(chart().load).toHaveBeenLastCalledWith('SBIN', 'NSE', '5m'))
  })

  it('reads a day chart with its old saved name, and stamps its candles with the date', async () => {
    localStorage.setItem('sudarshan-chart-interval', '1D')
    await opened()
    expect(chart().load).toHaveBeenCalledWith('SBIN', 'NSE', 'D')
    expect(screen.getByRole('button', { name: '1D' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('changes the chart style from its sheet, for every instrument, and says which is in use', async () => {
    await opened()
    expect(chart().opts.style).toBe('candlestick')
    await userEvent.click(screen.getByRole('button', { name: 'Chart style: Candles' }))
    const sheet = await screen.findByRole('dialog', { name: 'Chart style' })
    expect(within(sheet).getByRole('button', { name: 'Candles' })).toHaveAttribute(
      'aria-pressed',
      'true'
    )
    await userEvent.click(within(sheet).getByRole('button', { name: 'Heikin Ashi' }))
    expect(chart().setStyle).toHaveBeenLastCalledWith('heikin-ashi')
    expect(localStorage.getItem('sudarshan-chart-style')).toBe('heikin-ashi')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Chart style' })).toBeNull())
    expect(screen.getByRole('button', { name: 'Chart style: Heikin Ashi' })).toBeVisible()
  })

  it('builds the chart in the style chosen before', async () => {
    localStorage.setItem('sudarshan-chart-style', 'bar')
    await opened()
    expect(chart().opts.style).toBe('bar')
    expect(screen.getByRole('button', { name: 'Chart style: Bars' })).toBeVisible()
  })

  it('adds indicators from the common list, for every instrument, and draws a legend line for each', async () => {
    await opened()
    expect(chart().setStudies).toHaveBeenLastCalledWith([])
    await userEvent.click(screen.getByRole('button', { name: 'Indicators' }))
    const sheet = await screen.findByRole('dialog', { name: 'Indicators' })
    expect(within(sheet).getByText('No indicators yet. Add one below.')).toBeVisible()
    // Open interest is a contract's; a share does not offer it.
    expect(within(sheet).queryByRole('button', { name: 'Add Open interest' })).toBeNull()
    await userEvent.click(within(sheet).getByRole('button', { name: 'Add EMA' }))
    await userEvent.click(within(sheet).getByRole('button', { name: 'Add RSI' }))
    expect(chart().setStudies).toHaveBeenLastCalledWith([
      { id: 'ema', settings: {} },
      { id: 'rsi', settings: {} },
    ])
    expect(JSON.parse(localStorage.getItem('sudarshan-chart-studies') ?? '[]')).toEqual([
      { id: 'ema', settings: {} },
      { id: 'rsi', settings: {} },
    ])
    expect(within(sheet).getByRole('button', { name: 'Remove EMA' })).toBeVisible()
    await userEvent.click(within(sheet).getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Indicators' })).toBeNull())
    expect(screen.getByRole('button', { name: 'Indicators 2 on the chart' })).toBeVisible()
    expect(screen.getByTestId('study-legend')).toHaveTextContent('EMA1.00')
  })

  it('refuses a fourth indicator and a third pane, each with a sentence, and removes one', async () => {
    localStorage.setItem(
      'sudarshan-chart-studies',
      JSON.stringify(['ema', 'rsi', 'macd'].map((id) => ({ id, settings: {} })))
    )
    await opened()
    await userEvent.click(screen.getByRole('button', { name: 'Indicators 3 on the chart' }))
    const sheet = await screen.findByRole('dialog', { name: 'Indicators' })
    expect(sheet).toHaveAccessibleDescription('For every instrument on this phone · 3 of 3')
    await userEvent.click(within(sheet).getByRole('button', { name: 'Add Supertrend' }))
    expect(within(sheet).getByRole('status')).toHaveTextContent(
      'Three indicators at most on the phone chart. Remove one, or open the full terminal.'
    )
    await userEvent.click(within(sheet).getByRole('button', { name: 'Remove EMA' }))
    expect(within(sheet).queryByRole('status')).toBeNull()
    await userEvent.click(within(sheet).getByRole('button', { name: 'Add ATR' }))
    expect(within(sheet).getByRole('status')).toHaveTextContent(
      'Two indicators with a pane of their own at most on the phone chart.'
    )
    expect(chart().setStudies).toHaveBeenLastCalledWith(
      ['rsi', 'macd'].map((id) => ({ id, settings: {} }))
    )
  })

  it('offers open interest on a contract, and gives the chart its tick', async () => {
    fakes.instrument = { name: 'NIFTY 27 OCT 25900 CE', lotSize: 65, tickSize: 0.05 }
    await opened(`/chart/NFO/${LIVE_CALL}`)
    await waitFor(() => expect(chart().setTick).toHaveBeenCalledWith(0.05))
    await userEvent.click(screen.getByRole('button', { name: 'Indicators' }))
    const sheet = await screen.findByRole('dialog', { name: 'Indicators' })
    await userEvent.click(within(sheet).getByRole('button', { name: 'Add Open interest' }))
    expect(chart().setStudies).toHaveBeenLastCalledWith([{ id: 'open-interest', settings: {} }])
  })

  it('changes a study in its own settings sheet, says what is wrong with a number, and Back returns to the list', async () => {
    localStorage.setItem(
      'sudarshan-chart-studies',
      JSON.stringify([{ id: 'ema', settings: { length: 21 } }])
    )
    await opened()
    await userEvent.click(screen.getByRole('button', { name: 'Indicators 1 on the chart' }))
    const list = await screen.findByRole('dialog', { name: 'Indicators' })
    await userEvent.click(within(list).getByRole('button', { name: 'Settings for EMA' }))
    const form = await screen.findByRole('dialog', { name: 'EMA' })
    const length = within(form).getByRole('textbox', { name: 'Length' })
    expect(length).toHaveValue('21')
    expect(length).toHaveAttribute('inputmode', 'decimal')
    await userEvent.clear(length)
    await userEvent.type(length, '0{Enter}')
    expect(within(form).getByText('The lowest allowed is 1')).toBeVisible()
    expect(chart().setStudies).toHaveBeenLastCalledWith([{ id: 'ema', settings: { length: 21 } }])
    await userEvent.clear(length)
    await userEvent.type(length, '50{Enter}')
    expect(chart().setStudies).toHaveBeenLastCalledWith([{ id: 'ema', settings: { length: 50 } }])
    expect(JSON.parse(localStorage.getItem('sudarshan-chart-studies') ?? '[]')).toEqual([
      { id: 'ema', settings: { length: 50 } },
    ])
    await userEvent.selectOptions(within(form).getByRole('combobox', { name: 'Source' }), 'open')
    expect(chart().setStudies).toHaveBeenLastCalledWith([
      { id: 'ema', settings: { length: 50, source: 'open' } },
    ])
    await userEvent.click(within(form).getByRole('button', { name: 'Back to defaults' }))
    expect(chart().setStudies).toHaveBeenLastCalledWith([{ id: 'ema', settings: {} }])
    // The phone's own Back, which reaches the page past the open sheet.
    fireEvent.click(screen.getByText('Phone back'))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'EMA' })).toBeNull())
    expect(await screen.findByRole('dialog', { name: 'Indicators' })).toBeVisible()
  })

  it("finds any built-in by name, and lists the owner's own scripts with what failed", async () => {
    fakes.catalogue = [
      ...fakes.catalogue,
      { id: 'my-band', name: 'My Band', category: 'Custom', mine: true },
    ]
    fakes.problems = ['broken.js: it does not register anything']
    await opened()
    await userEvent.click(screen.getByRole('button', { name: 'Indicators' }))
    const sheet = await screen.findByRole('dialog', { name: 'Indicators' })
    const mine = await within(sheet).findByRole('region', { name: 'My scripts' })
    expect(within(mine).getByText('broken.js: it does not register anything')).toBeVisible()
    await userEvent.click(within(mine).getByRole('button', { name: 'Add My Band' }))
    await userEvent.type(within(sheet).getByRole('searchbox'), 'ichi')
    await userEvent.click(within(sheet).getByRole('button', { name: 'Add Ichimoku Cloud' }))
    expect(chart().setStudies).toHaveBeenLastCalledWith([
      { id: 'my-band', settings: {} },
      { id: 'ichimoku', settings: {} },
    ])
    await userEvent.clear(within(sheet).getByRole('searchbox'))
    await userEvent.type(within(sheet).getByRole('searchbox'), 'zzz')
    expect(within(sheet).getByText('No indicator by that name.')).toBeVisible()
  })

  it('shows the best bid and ask with their quantities, tick by tick, and five levels on a tap', async () => {
    await opened()
    const book = (bid: number) => ({
      bids: [100, 99.95, 99.9, 99.85, 99.8].map((p, i) => ({
        price: p + bid - 100,
        qty: 650 * (i + 1),
      })),
      asks: [100.05, 100.1, 100.15, 100.2, 0].map((p) => ({
        price: p ? p + bid - 100 : 0,
        qty: p ? 1_300 : 0,
      })),
      ltp: bid,
    })
    emit((cb) => {
      cb.onDepth?.(book(100))
      cb.onStatus(status({ kind: 'live' }))
    })
    await waitFor(() =>
      expect(screen.getByTestId('depth-strip')).toHaveTextContent(
        'Bid100.00 × 650Ask100.05 × 1,300'
      )
    )
    await userEvent.click(
      screen.getByRole('button', {
        name: /^Market depth: bid 100\.00, ask 100\.05\. Show five levels$/,
      })
    )
    const sheet = await screen.findByRole('dialog', { name: 'Market depth' })
    const rows = within(sheet).getAllByRole('row')
    expect(rows).toHaveLength(6)
    expect(rows[1]).toHaveTextContent('650100.00100.051,300')
    // An empty level the proxy pads with zeros is a dash, not a price of nothing.
    expect(rows[5]).toHaveTextContent('3,25099.80——')

    // 30 levels are the chart's own stream asked for more, for as long as the sheet is open (D2).
    expect(chart().setDepthLevels).not.toHaveBeenCalled()
    await userEvent.click(within(sheet).getByRole('button', { name: '30 levels' }))
    expect(chart().setDepthLevels.mock.calls).toEqual([[30]])
    expect(within(sheet).getByText('Asking Upstox for 30 levels.')).toBeVisible()
    emit((cb) => cb.onDepthLevels?.(5)) // the proxy's answer: Upstox gives no more
    expect(await within(sheet).findByText('Upstox is sending 5 levels.')).toBeVisible()
    await userEvent.click(within(sheet).getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(chart().setDepthLevels.mock.calls).toEqual([[30], [5]]))
  })

  it('greys the book and says why while prices are not real-time', async () => {
    await opened()
    emit((cb) => {
      cb.onDepth?.({
        bids: [{ price: 100, qty: 650 }],
        asks: [{ price: 100.05, qty: 1_300 }],
        ltp: 100,
      })
      cb.onStatus(status({ kind: 'connecting', at: Date.now(), stale: false, again: true }))
    })
    const strip = await screen.findByRole('button', {
      name: /Reconnecting: the book is not current/,
    })
    expect(strip).toHaveClass('text-muted-foreground')
  })

  it("shows a contract's open interest and its change since the previous session, with a sign and an arrow", async () => {
    fakes.instrument = { name: 'NIFTY 27 OCT 25900 CE', lotSize: 65, tickSize: 0.05 }
    fakes.prevOi = 1_150_000
    await opened(`/chart/NFO/${LIVE_CALL}`)
    const line = screen.getByTestId('chart-oi')
    expect(line).toHaveTextContent('OIwaiting for the first tick')
    emit((cb) =>
      cb.onTick({
        ltp: 142.3,
        time: null,
        tradeTime: null,
        at: Date.now(),
        polled: false,
        oi: 1_206_500,
      })
    )
    await waitFor(() => expect(line).toHaveTextContent('OI12.07L+56.5Ksince the previous session'))
    expect(line.querySelector('[data-direction="up"]')).not.toBeNull()
  })

  it("says the change is not available where yesterday's open interest is not known, and shows none for a share", async () => {
    fakes.instrument = { name: 'NIFTY 27 OCT 25900 CE', lotSize: 65, tickSize: 0.05 }
    await opened(`/chart/NFO/${LIVE_CALL}`)
    emit((cb) =>
      cb.onTick({
        ltp: 142.3,
        time: null,
        tradeTime: null,
        at: Date.now(),
        polled: false,
        oi: 1_206_500,
      })
    )
    await waitFor(() =>
      expect(screen.getByTestId('chart-oi')).toHaveTextContent('OI12.07Lchange not available')
    )
  })

  it("reads the previous session's open interest again when the market opens or closes, and only then (N4.3)", async () => {
    fakes.instrument = { name: 'NIFTY 27 OCT 25900 CE', lotSize: 65, tickSize: 0.05 }
    await opened(`/chart/NFO/${LIVE_CALL}`)
    await waitFor(() => expect(fakes.prevOiReads).toBe(1))
    emit((cb) => cb.onStatus(status({ kind: 'closed' }, Date.now() / 1000 + 600)))
    emit((cb) => cb.onStatus(status({ kind: 'closed' }, Date.now() / 1000 + 590)))
    await act(async () => {})
    expect(fakes.prevOiReads).toBe(1) // the first word of the feed is not a turn of the market
    emit((cb) => cb.onStatus(status({ kind: 'live' })))
    await waitFor(() => expect(fakes.prevOiReads).toBe(2))
    emit((cb) => cb.onStatus(status({ kind: 'waiting' })))
    await act(async () => {})
    expect(fakes.prevOiReads).toBe(2)
    emit((cb) => cb.onStatus(status({ kind: 'closed' })))
    await waitFor(() => expect(fakes.prevOiReads).toBe(3))
  })

  it('has no book strip or open interest for an index', async () => {
    await opened('/chart/NSE_INDEX/NIFTY')
    expect(screen.queryByTestId('depth-strip')).toBeNull()
    expect(screen.queryByTestId('chart-oi')).toBeNull()
  })

  it("opens the app's own order ticket from Buy and Sell, on Delivery for a share until a pick", async () => {
    await opened()
    const buy = await screen.findByRole('button', { name: 'BUY' })
    await waitFor(() => expect(buy).toBeEnabled())
    await userEvent.click(buy)
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent(
      'BUY SBIN NSE CNC 1 chart-trading'
    )
  })

  it('opens the ticket on the product picked for the segment on this phone (M8.2)', async () => {
    rememberProduct('NSE', 'CNC')
    rememberProduct('NFO', 'NRML')
    await opened()
    const sell = await screen.findByRole('button', { name: 'SELL' })
    await waitFor(() => expect(sell).toBeEnabled())
    await userEvent.click(sell)
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent(
      'SELL SBIN NSE CNC 1 chart-trading'
    )
  })

  it("keeps another segment's pick out of the ticket", async () => {
    rememberProduct('NFO', 'NRML')
    await opened()
    const buy = await screen.findByRole('button', { name: 'BUY' })
    await waitFor(() => expect(buy).toBeEnabled())
    await userEvent.click(buy)
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent(
      'BUY SBIN NSE CNC 1 chart-trading'
    )
  })

  // N15.2: no dead Buy and Sell on an index: what can be traded instead.
  it('draws no Buy or Sell on an index: its option chain, and its future once the listing names it', async () => {
    await opened('/chart/NSE_INDEX/NIFTY')
    expect(screen.queryByRole('button', { name: 'BUY' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'SELL' })).toBeNull()
    const footer = document.querySelector('footer') as HTMLElement
    // The listing names no future here: the chain alone, the whole row.
    expect(
      within(footer)
        .getAllByRole('link')
        .map((each) => each.getAttribute('href'))
    ).toEqual(['/options/NFO/NIFTY'])
    expect(within(footer).getByRole('link', { name: 'NIFTY option chain' })).toHaveTextContent(
      'Option chain'
    )
    cleanup()
    const { LISTING } = await import('@/sudarshan/options/fixtures')
    strip.listing.mockResolvedValue({ state: 'ok', words: null, listing: LISTING })
    await opened('/chart/NSE_INDEX/NIFTY')
    const future = await screen.findByRole('link', { name: 'NIFTY future, 24 Nov: its chart' })
    expect(future).toHaveTextContent('Future · 24 Nov')
    expect(future).toHaveAttribute('href', '/chart/NFO/NIFTY24NOV26FUT')
    expect(within(document.querySelector('footer') as HTMLElement).queryByRole('button')).toBeNull()
  })

  it('says an index with no options here is not traded, with nothing to press', async () => {
    await opened('/chart/NSE_INDEX/INDIAVIX')
    const footer = document.querySelector('footer') as HTMLElement
    expect(within(footer).getByText('An index is not traded.')).toBeVisible()
    expect(within(footer).queryAllByRole('button')).toEqual([])
    expect(within(footer).queryAllByRole('link')).toEqual([])
    expect(strip.listing).not.toHaveBeenCalled()
  })

  it('links to the full terminal for the same instrument, from the settings sheet', async () => {
    await opened()
    const sheet = await openSettings()
    expect(within(sheet).getByRole('link', { name: 'Open in full terminal' })).toHaveAttribute(
      'href',
      '/trading?symbol=SBIN&exchange=NSE'
    )
  })

  it('offers to keep the screen on only where the phone can', async () => {
    await opened()
    const sheet = await openSettings()
    expect(within(sheet).queryByRole('switch', { name: 'Keep screen on' })).toBeNull()
  })

  it('offers to keep the screen on where it can', async () => {
    Object.defineProperty(navigator, 'wakeLock', {
      configurable: true,
      value: { request: vi.fn() },
    })
    await opened()
    const sheet = await openSettings()
    expect(within(sheet).getByRole('switch', { name: 'Keep screen on' })).toBeVisible()
  })

  // N15.1: the rows that sat under the chart (96 to 110 px of it) are in one sheet.
  it('keeps nothing under the chart but Buy and Sell; the settings are one tap away and Back closes them', async () => {
    Object.defineProperty(navigator, 'wakeLock', {
      configurable: true,
      value: { request: vi.fn() },
    })
    await opened()
    const footer = screen.getByRole('button', { name: 'BUY' }).closest('footer') as HTMLElement
    expect(within(footer).queryAllByRole('switch')).toEqual([])
    expect(within(footer).queryAllByRole('link')).toEqual([])
    expect(
      within(footer)
        .getAllByRole('button')
        .map((each) => each.textContent)
    ).toEqual(['BUY', 'SELL'])
    const settings = screen.getByRole('button', { name: 'Chart settings' })
    expect(settings).toHaveAttribute('aria-haspopup', 'dialog')
    expect(settings.closest('[data-testid="chart-tools"]')).not.toBeNull()
    const sheet = await openSettings()
    expect(
      within(sheet)
        .getAllByRole('switch')
        .map((each) => each.getAttribute('aria-checked'))
    ).toEqual(['false', 'false'])
    expect(within(sheet).getByRole('switch', { name: 'Keep screen on' })).toBeVisible()
    expect(within(sheet).getByRole('switch', { name: /Move orders by dragging/ })).toBeVisible()
    expect(within(sheet).getByRole('link', { name: 'Open in full terminal' })).toBeVisible()
    fireEvent.click(screen.getByText('Phone back'))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(screen.getByLabelText('Location')).toHaveTextContent('/chart/NSE/SBIN')
  })

  it('names the chart style by its glyph and words for a screen reader, and the style sheet holds styles only', async () => {
    await opened()
    const style = screen.getByRole('button', { name: 'Chart style: Candles' })
    expect(style.querySelector('span[aria-hidden="true"]')).toHaveTextContent('Candles')
    await userEvent.click(style)
    const sheet = await screen.findByRole('dialog', { name: 'Chart style' })
    expect(within(sheet).queryAllByRole('switch')).toEqual([])
    expect(within(sheet).queryByRole('link', { name: 'Open in full terminal' })).toBeNull()
  })

  describe('without prices', () => {
    beforeEach(() => {
      // A re-check that cannot reach the server leaves the stores as they are.
      vi.stubGlobal(
        'fetch',
        vi.fn(async () => Promise.reject(new Error('offline')))
      )
    })
    afterEach(() => {
      vi.unstubAllGlobals()
    })

    it('still checking: a quiet line, never the API key message', async () => {
      useAuthStore.setState({ apiKey: null, sessionChecked: false })
      renderAt('/chart/NSE/SBIN')
      expect(await screen.findByText('Checking your login')).toBeVisible()
      expect(screen.queryByText(/API key/)).toBeNull()
    })

    it('Upstox not logged in today: says so with the two links', async () => {
      useAuthStore.setState({ apiKey: null, sessionChecked: true, brokerSessionExpired: true })
      renderAt('/chart/NSE/SBIN')
      expect(await screen.findByText(/Upstox is not logged in today/)).toBeVisible()
      expect(screen.getByRole('link', { name: 'Auto login' })).toBeVisible()
      expect(screen.queryByText(/API key/)).toBeNull()
    })

    it('no API key: says what to do', async () => {
      useAuthStore.setState({ apiKey: null, sessionChecked: true, brokerSessionExpired: false })
      renderAt('/chart/NSE/SBIN')
      expect(await screen.findByText('Prices and search need an API key.')).toBeVisible()
      expect(screen.getByRole('link', { name: 'Create one under API Key' })).toHaveAttribute(
        'href',
        '/apikey'
      )
    })
  })

  it('ready but the stream settings did not come back: Try again, not an API key message', async () => {
    fakes.config = null
    renderAt('/chart/NSE/SBIN')
    expect(await screen.findByText('The chart could not start.')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeVisible()
    expect(screen.queryByText(/API key/)).toBeNull()
  })

  it('shows a failed load in words, with Try again and Dismiss', async () => {
    await opened()
    const failed: ChartStateView = {
      kind: 'error',
      symbol: 'SBIN',
      interval: '5m',
      message: 'The broker did not return bars',
    }
    emit((cb) => cb.onLoad(failed))
    const card = await screen.findByRole('alert')
    expect(card).toHaveTextContent('Could not load SBIN on 5m')
    expect(card).toHaveTextContent('The broker did not return bars. Try again in a moment.')
    chart().load.mockClear()
    await userEvent.click(within(card).getByRole('button', { name: 'Try again' }))
    expect(chart().load).toHaveBeenCalledWith('SBIN', 'NSE', '5m')
    emit((cb) => cb.onLoad(failed))
    await userEvent.click(
      within(await screen.findByRole('alert')).getByRole('button', { name: 'Dismiss' })
    )
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('switches instrument from search', async () => {
    await opened()
    await userEvent.click(screen.getByRole('button', { name: 'Search instruments' }))
    await userEvent.click(screen.getByRole('button', { name: 'RELIANCE' }))
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent(
      '/chart/NSE/RELIANCE'
    )
  })

  it('reads a candle under a held finger: when, O H L C and V', async () => {
    await opened()
    const surface = screen.getByTestId('chart-surface')
    const down = new MouseEvent('pointerdown', { bubbles: true, clientX: 120, clientY: 200 })
    Object.assign(down, { pointerId: 1, pointerType: 'touch' })
    fireEvent(surface, down)
    const readout = await screen.findByTestId('chart-readout', {}, { timeout: 2000 })
    expect(readout).toHaveTextContent('20 Oct, 10:15')
    for (const text of ['O812.50', 'H815.25', 'L811.00', 'C814.10', 'V12.35L']) {
      expect(readout.textContent?.replace(/\s/g, '')).toContain(text)
    }
    await userEvent.click(screen.getByRole('button', { name: 'Close the candle reading' }))
    expect(screen.queryByTestId('chart-readout')).toBeNull()
  })

  it('buys at a held price: the ticket opens with it as a limit, on the same product (C10)', async () => {
    rememberProduct('NSE', 'MIS')
    await opened('/chart/NSE/SBIN', ['/dashboard'])
    await waitFor(() => expect(screen.getByRole('button', { name: 'BUY' })).toBeEnabled())
    await hold()
    expect(chart().priceAt).toHaveBeenLastCalledWith(200)
    expect(screen.getByTestId('chart-held-price')).toHaveTextContent('814.35')
    const buy = screen.getByRole('button', { name: 'Buy at 814.35' })
    // The finger's touch on the reading's own button leaves the reading up, so the tap lands.
    touch(buy)
    await userEvent.click(buy)
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent(
      'BUY SBIN NSE MIS 1 chart-trading LIMIT 814.35'
    )
    expect(screen.queryByTestId('chart-readout')).toBeNull()
    // Back closes the ticket and stays on the chart; Buy from the footer is at the market again.
    await userEvent.click(screen.getByRole('button', { name: 'Phone back' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'BUY' }))
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent(
      'BUY SBIN NSE MIS 1 chart-trading MARKET no price'
    )
  })

  it('takes no tap on the reading in its first half second: the lift of the finger that held is not a press', async () => {
    OPEN_GUARD.ms = 500
    await opened()
    await waitFor(() => expect(screen.getByRole('button', { name: 'BUY' })).toBeEnabled())
    await hold()
    fireEvent.click(screen.getByRole('button', { name: 'Buy at 814.35' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    await act(() => new Promise((resolve) => setTimeout(resolve, 520)))
    fireEvent.click(screen.getByRole('button', { name: 'Buy at 814.35' }))
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent('LIMIT 814.35')
  })

  it("sells at a held price written in the instrument's decimals", async () => {
    fakes.heldPrice = 1234.5
    await opened()
    await waitFor(() => expect(screen.getByRole('button', { name: 'SELL' })).toBeEnabled())
    await hold()
    await userEvent.click(screen.getByRole('button', { name: 'Sell at 1,234.50' }))
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent(
      'SELL SBIN NSE CNC 1 chart-trading LIMIT 1234.5'
    )
  })

  it('offers no order at a held price over the volume or a study, where no price of it is drawn', async () => {
    fakes.heldPrice = null
    await opened()
    await waitFor(() => expect(screen.getByRole('button', { name: 'BUY' })).toBeEnabled())
    await hold()
    expect(screen.queryByRole('button', { name: /^(Buy|Sell) at/ })).toBeNull()
  })

  it('offers no order at a held price on an index, which is not traded', async () => {
    fakes.heldPrice = 25_912.35
    await opened('/chart/NSE_INDEX/NIFTY')
    await hold()
    expect(screen.queryByRole('button', { name: /^(Buy|Sell) at/ })).toBeNull()
  })

  it('moves the price on a tick alone, at the next frame', async () => {
    await opened()
    emit((cb) =>
      cb.onTick({ ltp: 812.35, time: null, tradeTime: null, at: Date.now(), polled: false })
    )
    await waitFor(() => expect(screen.getByTestId('chart-ltp')).toHaveTextContent('812.35'))
  })

  it('says when the session closes in place of a countdown that would run past it', async () => {
    await opened()
    emit((cb) => cb.onStatus(status({ kind: 'live' })))
    emit((cb) => cb.onSessionClose?.(Date.UTC(2026, 9, 20, 10, 0) / 1000))
    expect(screen.getByTestId('chart-closes')).toHaveTextContent('· Closes 15:30')
    emit((cb) => cb.onSessionClose?.(null))
    expect(screen.queryByTestId('chart-closes')).toBeNull()
  })

  it("closes the order ticket and the search with the phone's Back before leaving the chart", async () => {
    await opened('/chart/NSE/SBIN', ['/dashboard'])
    const buy = await screen.findByRole('button', { name: 'BUY' })
    await waitFor(() => expect(buy).toBeEnabled())
    await userEvent.click(buy)
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Phone back' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent('/chart/NSE/SBIN')
    await userEvent.click(screen.getByRole('button', { name: 'Search instruments' }))
    expect(screen.getByRole('dialog', { name: 'Symbol Search' })).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Phone back' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Phone back' }))
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent('/dashboard')
  })

  it('closes the ticket on an order placed, and stays on the chart', async () => {
    await opened('/chart/NSE/SBIN', ['/dashboard'])
    const sell = await screen.findByRole('button', { name: 'SELL' })
    await waitFor(() => expect(sell).toBeEnabled())
    await userEvent.click(sell)
    await userEvent.click(screen.getByRole('button', { name: 'Place order' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent('/chart/NSE/SBIN')
    await userEvent.click(screen.getByRole('button', { name: 'Phone back' }))
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent('/dashboard')
  })

  it("puts a new instrument in the chart's own place, so Back leaves the chart", async () => {
    await opened('/chart/NSE/SBIN', ['/dashboard'])
    await userEvent.click(screen.getByRole('button', { name: 'Search instruments' }))
    await userEvent.click(screen.getByRole('button', { name: 'RELIANCE' }))
    await waitFor(() =>
      expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent(
        '/chart/NSE/RELIANCE'
      )
    )
    expect(screen.queryByRole('dialog')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Phone back' }))
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent('/dashboard')
  })

  it('says why when the phone will not keep the screen on, and the switch goes off (C12)', async () => {
    let allow = false
    const request = vi.fn(async () => {
      if (!allow) throw new Error('battery saver is on')
      return { release: vi.fn(async () => {}), addEventListener() {} }
    })
    Object.defineProperty(navigator, 'wakeLock', { configurable: true, value: { request } })
    await opened()
    const sheet = await openSettings()
    const toggle = within(sheet).getByRole('switch', { name: 'Keep screen on' })
    await userEvent.click(toggle)
    await waitFor(() => expect(toggle).not.toBeChecked())
    const words =
      'The phone would not keep the screen on. If battery saver is on, turn it off, then switch this on again.'
    expect(screen.getByText(words)).toBeVisible()
    expect(toggle).toHaveAccessibleDescription(words)
    // Switched on again once the phone allows it: the lock is held and the sentence goes.
    allow = true
    await userEvent.click(toggle)
    await waitFor(() => expect(toggle).toBeChecked())
    expect(screen.queryByText(/would not keep the screen on/)).toBeNull()
    expect(request).toHaveBeenCalledTimes(2)
  })

  it('keeps the screen on across a switch of instrument', async () => {
    const release = vi.fn(async () => {})
    const request = vi.fn(async () => ({ release, addEventListener() {} }))
    Object.defineProperty(navigator, 'wakeLock', { configurable: true, value: { request } })
    await opened()
    await userEvent.click(
      within(await openSettings()).getByRole('switch', { name: 'Keep screen on' })
    )
    await waitFor(() => expect(request).toHaveBeenCalledOnce())
    fireEvent.click(screen.getByText('Phone back'))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    await userEvent.click(screen.getByRole('button', { name: 'Search instruments' }))
    await userEvent.click(screen.getByRole('button', { name: 'RELIANCE' }))
    await waitFor(() =>
      expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent(
        '/chart/NSE/RELIANCE'
      )
    )
    expect(
      within(await openSettings()).getByRole('switch', { name: 'Keep screen on' })
    ).toBeChecked()
    expect(release).not.toHaveBeenCalled()
  })

  it('gives every control a target a thumb can hit: 48 px at least', async () => {
    await opened()
    const buttons = screen.getAllByRole('button')
    expect(buttons.length).toBeGreaterThan(8)
    for (const button of buttons) {
      expect(button.className, button.textContent ?? '').toMatch(/\b(min-)?h-12\b|\bsize-12\b/)
    }
  })

  it('opens the last instrument for a bare /chart, or NIFTY on a new phone', async () => {
    renderAt('/chart')
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent(
      '/chart/NSE_INDEX/NIFTY'
    )
  })

  it('opens the instrument last opened on this phone for a bare /chart', async () => {
    localStorage.setItem('sudarshan-chart-last', '{"symbol":"BANKNIFTY","exchange":"NSE_INDEX"}')
    renderAt('/chart')
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent(
      '/chart/NSE_INDEX/BANKNIFTY'
    )
  })

  it("draws the screen again for what it shows, not for the app's market data clock (C14)", async () => {
    // The app's provider makes a new value every second around the same pages,
    // which only its readers hear; the screen, sheets and all, must not follow it.
    const value = () => ({ manager: MarketDataManager.getInstance() }) as never
    let tickClock: () => void = () => {}
    const pages = (
      <MemoryRouter initialEntries={['/chart/NSE/SBIN']}>
        <Routes>
          <Route path="/chart/:exchange/:symbol" element={<ChartPage />} />
        </Routes>
      </MemoryRouter>
    )
    function Provider() {
      const [context, setContext] = useState(value)
      tickClock = () => setContext(value())
      return <MarketDataContext.Provider value={context}>{pages}</MarketDataContext.Provider>
    }
    render(
      <QueryClientProvider client={createQueryClient()}>
        <Provider />
      </QueryClientProvider>
    )
    await waitFor(() => expect(chart().load).toHaveBeenCalled())
    await waitFor(() => expect(screen.getByRole('button', { name: 'BUY' })).toBeEnabled())
    // Each drawing of the screen reads the indicator rows once.
    const drawn = chart().legendRows.mock.calls.length
    for (let second = 0; second < 3; second++) act(() => tickClock())
    expect(chart().legendRows.mock.calls.length).toBe(drawn)
    // What it shows still draws it: a sheet opening.
    await userEvent.click(screen.getByRole('button', { name: 'Chart style: Candles' }))
    expect(chart().legendRows.mock.calls.length).toBeGreaterThan(drawn)
  })

  it('lets the chart go when the page closes', async () => {
    const { unmount } = await opened()
    unmount()
    expect(chart().destroy).toHaveBeenCalled()
  })
})

/**
 * Test day TD2: the chart reopened a contract that had expired on 17 Nov, with "No price yet",
 * "Try again" and "ordering is off here". An expired contract says it expired, on its day,
 * builds no chart, offers what trades in its place and is never the chart a bare /chart opens.
 */
describe('an expired contract (TD2)', () => {
  const EXPIRED = 'NIFTY17NOV2625000CE'
  const NEXT = 'NIFTY24NOV2625000CE'
  const listed = { name: 'NIFTY 24 NOV 25000 CE', lotSize: 65, tickSize: 0.05 }
  const gone = () => screen.getByTestId('chart-gone')

  beforeEach(() => {
    // The contracts above are dated, so these tests run on Friday 20 Nov 2026 at noon in India,
    // when 17 Nov has expired and 24 Nov is the nearest expiry, whatever day the suite runs on.
    // Run from 25 Nov on, 24 Nov had expired too and its offer opened an expired chart. The clock
    // runs on from there; the helpers below that pin noon read this day as today.
    vi.useFakeTimers({ toFake: ['Date'], shouldAdvanceTime: true })
    vi.setSystemTime(Date.parse('2026-11-20T06:30:00Z'))
    fakes.expiries = (symbol, exchange, kind) =>
      symbol === 'NIFTY' && exchange === 'NFO' && kind === 'options'
        ? ['24-NOV-26', '01-DEC-26']
        : []
    fakes.instrument = (symbol: string) => (symbol === NEXT ? listed : 'unlisted')
  })

  it('says it expired on its day, builds no chart and never offers to try again', async () => {
    renderAt(`/chart/NFO/${EXPIRED}`)
    expect(await screen.findByRole('heading', { name: 'Expired on 17 Nov 2026' })).toBeVisible()
    expect(gone()).toHaveTextContent(
      'NIFTY17NOV2625000CE has expired. An expired contract has no prices and takes no orders, so there is nothing to chart.'
    )
    await within(gone()).findByRole('button', { name: /NIFTY 24 NOV 25000 CE/ })
    expect(fakes.charts).toHaveLength(0)
    // Nothing is asked of the expired contract itself: no master read, no history.
    expect(fakes.reads).toEqual(['expiry NFO:NIFTY options', `symbol NFO:${NEXT}`])
    for (const words of [/Try again/, /No price yet/, /did not load/, /ordering is off/])
      expect(screen.queryByText(words)).toBeNull()
    expect(screen.queryByRole('button', { name: /Try again/ })).toBeNull()
    expect(screen.queryByRole('button', { name: 'BUY' })).toBeNull()
  })

  it('offers the same strike and side on the nearest expiry and the index, each opening its chart here', async () => {
    renderAt(`/chart/NFO/${EXPIRED}`, ['/dashboard'])
    const offers = within(await screen.findByRole('list', { name: 'Open instead' }))
    const next = await offers.findByRole('button', {
      name: 'NIFTY 24 NOV 25000 CE, Same strike and side, nearest expiry',
    })
    expect(offers.getByRole('button', { name: 'NIFTY, The index' })).toBeVisible()
    expect(next.className).toMatch(/\bmin-h-12\b/)
    await userEvent.click(next)
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent(`/chart/NFO/${NEXT}`)
    await waitFor(() => expect(chart().load).toHaveBeenCalledWith(NEXT, 'NFO', '5m'))
    // The new chart took the expired one's place: Back leaves the chart.
    await userEvent.click(screen.getByRole('button', { name: 'Phone back' }))
    expect(screen.getByText('Elsewhere')).toBeVisible()
  })

  it('opens the index from the offer', async () => {
    renderAt(`/chart/NFO/${EXPIRED}`)
    await userEvent.click(await screen.findByRole('button', { name: 'NIFTY, The index' }))
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent(
      '/chart/NSE_INDEX/NIFTY'
    )
  })

  it('says when the nearest expiry does not list the strike, and still offers the index', async () => {
    fakes.instrument = 'unlisted'
    renderAt(`/chart/NFO/${EXPIRED}`)
    expect(
      await within(await screen.findByTestId('chart-gone')).findByText(
        '25000 CE is not listed on the nearest expiry.'
      )
    ).toBeVisible()
    expect(screen.queryAllByRole('button', { name: /Same strike/ })).toHaveLength(0)
    expect(screen.getByRole('button', { name: 'NIFTY, The index' })).toBeVisible()
  })

  it("offers a stock option's share, and says when the expiry list cannot be read", async () => {
    fakes.expiries = () => null
    renderAt('/chart/NFO/RELIANCE17NOV261400PE')
    expect(await screen.findByRole('button', { name: 'RELIANCE, The share' })).toBeVisible()
    expect(await screen.findByText('The nearest expiry could not be read just now.')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'RELIANCE, The share' }))
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent(
      '/chart/NSE/RELIANCE'
    )
  })

  it("offers a commodity option's nearest future as its underlying", async () => {
    fakes.expiries = (symbol, exchange, kind) =>
      symbol === 'CRUDEOIL' && exchange === 'MCX'
        ? kind === 'options'
          ? ['16-DEC-26']
          : ['18-DEC-26']
        : null
    fakes.instrument = (symbol: string) =>
      symbol === 'CRUDEOIL18DEC26FUT' ? { name: 'CRUDEOIL', lotSize: 100, tickSize: 1 } : 'unlisted'
    renderAt('/chart/MCX/CRUDEOIL17NOV265000CE')
    expect(
      await screen.findByRole('button', {
        name: 'CRUDEOIL 18 DEC FUT, The underlying future, nearest expiry',
      })
    ).toBeVisible()
    expect(await screen.findByText('5000 CE is not listed on the nearest expiry.')).toBeVisible()
  })

  it('is never the chart a bare /chart opens, and one kept from before it expired says so', async () => {
    localStorage.setItem('sudarshan-chart-last', '{"symbol":"SBIN","exchange":"NSE"}')
    const { unmount } = renderAt(`/chart/NFO/${EXPIRED}`)
    await screen.findByRole('heading', { name: 'Expired on 17 Nov 2026' })
    expect(localStorage.getItem('sudarshan-chart-last')).toBe('{"symbol":"SBIN","exchange":"NSE"}')
    unmount()
    // Kept by a build before this one, the day it was opened: a bare /chart shows it expired.
    localStorage.setItem(
      'sudarshan-chart-last',
      JSON.stringify({ symbol: EXPIRED, exchange: 'NFO' })
    )
    renderAt('/chart')
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent(
      `/chart/NFO/${EXPIRED}`
    )
    expect(await screen.findByRole('heading', { name: 'Expired on 17 Nov 2026' })).toBeVisible()
    expect(fakes.charts).toHaveLength(0)
  })

  it('says it expired even before prices can be read, and looks nothing up', async () => {
    useAuthStore.setState({ apiKey: null, sessionChecked: true, brokerSessionExpired: true })
    renderAt(`/chart/NFO/${EXPIRED}`)
    expect(await screen.findByRole('heading', { name: 'Expired on 17 Nov 2026' })).toBeVisible()
    expect(screen.getByRole('button', { name: 'NIFTY, The index' })).toBeVisible()
    expect(fakes.reads).toEqual([])
    expect(screen.queryByText(/Looking for/)).toBeNull()
  })

  it('a contract the master no longer lists: says so, lets the chart go, and is not kept', async () => {
    const LATER = niftyIn(30, '99950CE')
    fakes.instrument = 'unlisted'
    localStorage.setItem('sudarshan-chart-last', '{"symbol":"SBIN","exchange":"NSE"}')
    renderAt(`/chart/NFO/${LATER}`)
    expect(
      await screen.findByRole('heading', { name: "Not in today's contract list" })
    ).toBeVisible()
    expect(gone()).toHaveTextContent(
      `Today's contract list does not have ${LATER}, so it cannot be charted or traded. Check its expiry and strike.`
    )
    // Built while the master was being asked, then let go.
    await waitFor(() => expect(fakes.charts.at(-1)?.destroy).toHaveBeenCalled())
    expect(screen.queryByRole('button', { name: /Try again/ })).toBeNull()
    expect(localStorage.getItem('sudarshan-chart-last')).toBe('{"symbol":"SBIN","exchange":"NSE"}')
  })

  it('a share the master does not list keeps the chart and its own words', async () => {
    fakes.instrument = 'unlisted'
    await opened('/chart/NSE/SBINX')
    expect(screen.queryByTestId('chart-gone')).toBeNull()
    expect(
      await screen.findByText(/The contract details did not load, so ordering is off here/)
    ).toBeVisible()
  })

  /** Noon in India today, the clock running on from there: no test about today straddles midnight. */
  function middayInIndia(): string {
    const day = new Date(Date.now() + 19_800_000).toISOString().slice(0, 10)
    vi.useFakeTimers({ toFake: ['Date'], shouldAdvanceTime: true })
    vi.setSystemTime(Date.parse(`${day}T06:30:00Z`))
    return day
  }
  afterEach(() => {
    vi.useRealTimers()
  })

  it('a contract on its expiry day is still charted', async () => {
    middayInIndia()
    const today = niftyIn(0, '25000CE')
    fakes.instrument = { name: 'NIFTY 25000 CE', lotSize: 65, tickSize: 0.05 }
    await opened(`/chart/NFO/${today}`)
    expect(screen.queryByTestId('chart-gone')).toBeNull()
    await waitFor(() =>
      expect(localStorage.getItem('sudarshan-chart-last')).toBe(
        JSON.stringify({ symbol: today, exchange: 'NFO' })
      )
    )
  })

  it('turns Buy and Sell off once the contract has stopped on its expiry day, with one line (v0.25.0)', async () => {
    const day = middayInIndia()
    const today = niftyIn(0, '25850CE')
    fakes.instrument = { name: 'NIFTY 25850 CE', lotSize: 65, tickSize: 0.05 }
    const held = phoneHeld('upright')
    onTestFinished(() => held.spy.mockRestore())
    await opened(`/chart/NFO/${today}`)
    await waitFor(() => expect(screen.getByRole('button', { name: 'BUY' })).toBeEnabled())
    // 15:30 in India: the chart's feed says the contract has stopped, as it did on 15 Dec.
    emit((cb) => cb.onStatus(status({ kind: 'closed', stoppedAt: Date.parse(`${day}T10:00:00Z`) })))
    expect(screen.getByText('Stopped trading at 15:30')).toBeVisible()
    expect(screen.getByRole('button', { name: 'BUY' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'SELL' })).toBeDisabled()
    expect(screen.getByTestId('chart-orders-off')).toHaveTextContent(
      'Stopped trading at 15:30 (expiry). Pick a later expiry.'
    )
    // Phone review L1: nothing waits for a tick it will not get.
    expect(screen.getByTestId('chart-last-tick')).toHaveTextContent('Last price before its stop')
    expect(screen.getByTestId('chart-oi')).toHaveTextContent(/^OI ?not available$/)
    expect(screen.queryByText(/waiting for the first tick/i)).toBeNull()
    // Nor from a held candle reading: no Buy or Sell at the held price.
    await hold()
    expect(screen.queryByRole('button', { name: /^Buy at/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /^Sell at/ })).toBeNull()
    // On its side the strip's marker says why, and its Buy and Sell are off too.
    held.turn('sideways')
    const strip = screen.getByTestId('chart-strip')
    expect(within(strip).getByText('Stopped trading at 15:30')).toBeVisible()
    expect(within(strip).getByRole('button', { name: 'BUY' })).toBeDisabled()
    expect(within(strip).getByRole('button', { name: 'SELL' })).toBeDisabled()
  })

  it('on its expiry day, once the master no longer lists it, it has expired that day (as a list says)', async () => {
    const day = middayInIndia()
    const today = niftyIn(0, '25000CE')
    fakes.instrument = 'unlisted'
    renderAt(`/chart/NFO/${today}`)
    const [year, month, date] = day.split('-').map(Number)
    const said = `Expired on ${date} ${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][month - 1]} ${year}`
    expect(await screen.findByRole('heading', { name: said })).toBeVisible()
    await waitFor(() => expect(fakes.charts.at(-1)?.destroy).toHaveBeenCalled())
    expect(screen.queryByRole('button', { name: /Try again/ })).toBeNull()
    // v0.17.0 review M2: taken as unlisted because NIFTY's expiries came back with dates.
    expect(fakes.reads.slice(0, 2)).toEqual([`symbol NFO:${today}`, 'expiry NFO:NIFTY options'])
  })

  /** Noon in India today, with timeouts the test moves on (real time moving them too). */
  function middayWithTimers(): string {
    const day = new Date(Date.now() + 19_800_000).toISOString().slice(0, 10)
    vi.useFakeTimers({ toFake: ['Date', 'setTimeout', 'clearTimeout'], shouldAdvanceTime: true })
    vi.setSystemTime(Date.parse(`${day}T06:30:00Z`))
    return day
  }
  const passOn = (ms: number) =>
    act(async () => {
      await vi.advanceTimersByTimeAsync(ms)
    })
  const symbolReads = (symbol: string) =>
    fakes.reads.filter((read) => read === `symbol NFO:${symbol}`).length

  it('on its expiry day, a 404 while no NIFTY expiry comes back is the contract list loading, never an expiry (review M2)', async () => {
    middayWithTimers()
    const today = niftyIn(0, '25000CE')
    fakes.instrument = 'unlisted'
    fakes.expiries = () => [] // the morning login has emptied the list and is loading it again
    renderAt(`/chart/NFO/${today}`)
    const notice = await screen.findByTestId('chart-list-loading')
    expect(
      within(notice).getByRole('heading', { name: "Today's contract list is not ready" })
    ).toBeVisible()
    expect(notice).toHaveTextContent(
      `The server does not list ${today} just now, and no NIFTY expiry came back either`
    )
    expect(screen.queryByText(/Expired on/)).toBeNull()
    expect(screen.queryByRole('button', { name: /Try again/ })).toBeNull()
    await waitFor(() => expect(fakes.charts.at(-1)?.destroy).toHaveBeenCalled())
    expect(localStorage.getItem('sudarshan-chart-last')).toBeNull()
    // The list is back: read again 30 s on, it is listed, and the chart opens.
    fakes.instrument = { name: 'NIFTY 25000 CE', lotSize: 65, tickSize: 0.05 }
    await passOn(29_000)
    expect(symbolReads(today)).toBe(1)
    await passOn(1_500)
    await waitFor(() => expect(screen.queryByTestId('chart-list-loading')).toBeNull())
    await waitFor(() => expect(chart().load).toHaveBeenCalledWith(today, 'NFO', '5m'))
    expect(chart().destroy).not.toHaveBeenCalled()
    expect(symbolReads(today)).toBe(2)
  })

  it('a failed expiry read is no proof either; after twenty reads it says only that the list does not have it (review M2)', async () => {
    middayWithTimers()
    const today = niftyIn(0, '25000CE')
    fakes.instrument = 'unlisted'
    fakes.expiries = () => null
    renderAt(`/chart/NFO/${today}`)
    await screen.findByTestId('chart-list-loading')
    for (let read = 1; read < 20; read += 1) await passOn(30_000)
    expect(
      await screen.findByRole('heading', { name: "Not in today's contract list" })
    ).toBeVisible()
    expect(screen.queryByText(/Expired on/)).toBeNull()
    expect(symbolReads(today)).toBe(20)
    await passOn(120_000)
    expect(symbolReads(today)).toBe(20)
  })
})

describe('a market alert from the phone chart (M10.2)', () => {
  const tick = (ltp: number) =>
    emit((cb) => cb.onTick({ ltp, time: null, tradeTime: null, at: Date.now(), polled: false }))

  it('opens the alert form from the bell, the last price its hint, and Back closes it first', async () => {
    await opened('/chart/NSE/SBIN', ['/dashboard'])
    tick(812.4)

    await userEvent.click(screen.getByRole('button', { name: 'Set alert' }))
    const form = screen.getByRole('dialog', { name: 'New alert' })
    // Decision O12: the level starts empty, from the chart as from the Alerts page.
    expect(within(form).getByLabelText('Price level')).toHaveValue('')
    expect(within(form).getByLabelText('Price level')).toHaveAttribute('placeholder', '812.40')

    // The open sheet hides the page around it, so the phone's Back is pressed as the phone would.
    fireEvent.click(screen.getByRole('button', { name: 'Phone back', hidden: true }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent('/chart/NSE/SBIN')
    await userEvent.click(screen.getByRole('button', { name: 'Phone back' }))
    expect(screen.getByText('Elsewhere')).toBeInTheDocument()
  })

  it('says the alert is set, with View to it, and closes the form', async () => {
    alerting.create.mockReset().mockResolvedValue({
      id: 77,
      symbol: 'SBIN',
      exchange: 'NSE',
      words: { condition: 'Crosses above ₹812.40', meta: 'Once', checks_at: null },
    })
    alerting.toasts.success.mockReset()
    await opened('/chart/NSE/SBIN', ['/dashboard'])
    tick(812.4)
    await userEvent.click(screen.getByRole('button', { name: 'Set alert' }))
    const form = within(screen.getByRole('dialog', { name: 'New alert' }))
    await userEvent.type(form.getByLabelText('Price level'), '812.40')
    await userEvent.click(form.getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(alerting.toasts.success).toHaveBeenCalledTimes(1))
    expect(alerting.create.mock.calls[0][0]).toMatchObject({
      symbol: 'SBIN',
      exchange: 'NSE',
      params: { op: 'crosses_above', level: '812.40', source: 'ltp' },
      price: 812.4,
    })
    expect(alerting.toasts.success.mock.calls[0][0]).toBe('Alert set: SBIN')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent('/chart/NSE/SBIN')

    act(() => alerting.toasts.success.mock.calls[0][1].action.onClick())
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent(
      '/market-alerts?alert=77'
    )
  })

  it('closes the form’s instrument search first on Back, and a pick goes back once', async () => {
    await opened('/chart/NSE/SBIN', ['/dashboard'])
    tick(812.4)
    await userEvent.click(screen.getByRole('button', { name: 'Set alert' }))
    const form = screen.getByRole('dialog', { name: 'New alert' })

    fireEvent.click(within(form).getByRole('button', { name: /Change/ }))
    expect(screen.getByRole('dialog', { name: 'Symbol Search' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Phone back', hidden: true }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Symbol Search' })).toBeNull())
    expect(screen.getByRole('dialog', { name: 'New alert' })).toBeInTheDocument()

    fireEvent.click(within(form).getByRole('button', { name: /Change/ }))
    fireEvent.click(screen.getByRole('button', { name: 'RELIANCE' }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Symbol Search' })).toBeNull())
    expect(within(form).getByRole('button', { name: /RELIANCE/ })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Phone back', hidden: true }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'New alert' })).toBeNull())
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent('/chart/NSE/SBIN')
  })

  it('does not reopen an alert form with the page: it opens only from a tap', async () => {
    await opened({ pathname: '/chart/NSE/SBIN', state: { sheet: 'alert' } }, ['/chart/NSE/SBIN'])

    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'New alert' })).toBeNull())
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent('/chart/NSE/SBIN')
  })

  it('does not reopen an order ticket with the page: a ticket opens only from a tap (review M1)', async () => {
    // What a reload, or the phone bringing the app back, finds in history: yesterday's "Buy at".
    await opened(
      { pathname: '/chart/NSE/SBIN', state: { sheet: 'ticket', side: 'BUY', price: 803 } },
      ['/chart/NSE/SBIN']
    )
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Order ticket' })).toBeNull())
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent('/chart/NSE/SBIN')
    // A tap still opens one, at the market, not at the price that was restored.
    const buy = screen.getByRole('button', { name: 'BUY' })
    await waitFor(() => expect(buy).toBeEnabled())
    await userEvent.click(buy)
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent(
      'MARKET no price'
    )
  })

  it('does not reopen a ticket that adds to a position either (its product may be gone)', async () => {
    await opened(
      { pathname: '/chart/NSE/SBIN', state: { sheet: 'ticket', side: 'SELL', product: 'NRML' } },
      ['/chart/NSE/SBIN']
    )
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Order ticket' })).toBeNull())
  })

  it('offers the bell on a contract of MCX as on NSE (D10)', async () => {
    await opened('/chart/MCX/GOLDM')
    expect(screen.getByRole('button', { name: 'Set alert' })).toBeInTheDocument()
  })

  it('offers no bell where market alerts do not reach', async () => {
    await opened('/chart/NCDEX/JEERAUNJHA')
    expect(screen.queryByRole('button', { name: 'Set alert' })).toBeNull()
  })
})

describe('the phone on its side (C10)', () => {
  let held: ReturnType<typeof phoneHeld>
  afterEach(() => held.spy.mockRestore())

  it('folds the chrome into one strip: back, the price and its state, timeframe, tools, Buy and Sell', async () => {
    held = phoneHeld('sideways')
    await opened()
    const strip = screen.getByTestId('chart-strip')
    emit((cb) => {
      cb.onTick({ ltp: 1234.5, time: null, tradeTime: null, at: Date.now(), polled: false })
      cb.onPrevClose?.(1200)
      cb.onStatus(status({ kind: 'live' }))
    })
    expect(within(strip).getByTestId('chart-ltp')).toHaveTextContent('1,234.50')
    const change = within(strip).getByTestId('chart-change')
    expect(change).toHaveTextContent('+₹34.50 (+2.88%)')
    expect(change.querySelector('[data-direction="up"]')).not.toBeNull()
    expect(within(strip).getByText('Real-time')).toBeVisible()
    expect(within(strip).getByRole('heading', { name: 'SBIN' })).toBeVisible()
    await waitFor(() => expect(within(strip).getByRole('button', { name: 'BUY' })).toBeEnabled())
    expect(within(strip).getByRole('button', { name: 'SELL' })).toBeEnabled()
    // The upright layout's rows are folded away; the chart takes the rest.
    for (const gone of ['Search instruments', 'More timeframes', 'Set alert'])
      expect(screen.queryByRole('button', { name: gone })).toBeNull()
    expect(screen.queryByTestId('depth-strip')).toBeNull()
    expect(screen.queryByRole('link', { name: 'Open in full terminal' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Chart settings' })).toBeNull()
    await userEvent.click(within(strip).getByRole('button', { name: 'Timeframe 5m, change' }))
    expect(screen.getByRole('dialog', { name: 'Timeframe' })).toBeVisible()
    fireEvent.click(screen.getByText('Phone back'))
    await userEvent.click(within(strip).getByRole('button', { name: 'Chart style: Candles' }))
    expect(screen.getByRole('dialog', { name: 'Chart style' })).toBeVisible()
    fireEvent.click(screen.getByText('Phone back'))
    await userEvent.click(within(strip).getByRole('button', { name: 'SELL' }))
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent(
      'SELL SBIN NSE CNC 1 chart-trading MARKET no price'
    )
  })

  it('keeps the chart it has when the phone is turned, either way', async () => {
    held = phoneHeld('upright')
    await opened()
    const surface = screen.getByTestId('chart-surface')
    expect(screen.queryByTestId('chart-strip')).toBeNull()
    held.turn('sideways')
    expect(screen.getByTestId('chart-strip')).toBeVisible()
    expect(screen.getByTestId('chart-surface')).toBe(surface)
    held.turn('upright')
    expect(screen.queryByTestId('chart-strip')).toBeNull()
    expect(screen.getByRole('button', { name: 'Search instruments' })).toBeVisible()
    expect(screen.getByTestId('chart-surface')).toBe(surface)
    expect(fakes.charts).toHaveLength(1)
    expect(chart().destroy).not.toHaveBeenCalled()
    expect(chart().load).toHaveBeenCalledOnce()
  })

  it('reads a candle and buys at a held price on its side too', async () => {
    held = phoneHeld('sideways')
    await opened()
    await waitFor(() => expect(screen.getByRole('button', { name: 'BUY' })).toBeEnabled())
    await hold()
    await userEvent.click(screen.getByRole('button', { name: 'Buy at 814.35' }))
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent(
      'BUY SBIN NSE CNC 1 chart-trading LIMIT 814.35'
    )
  })

  it('has no change on its side either for an index not worked out yet (E43)', async () => {
    preOpenClock()
    held = phoneHeld('sideways')
    await opened('/chart/NSE_INDEX/INDIAVIX')
    expect(screen.getByTestId('chart-strip')).toBeVisible()
    await idleThenWorkedOut()
  })

  it('has no Buy or Sell for an index on its side, and writes its change in points', async () => {
    held = phoneHeld('sideways')
    await opened('/chart/NSE_INDEX/NIFTY')
    const strip = screen.getByTestId('chart-strip')
    emit((cb) => {
      cb.onTick({ ltp: 25931.5, time: null, tradeTime: null, at: Date.now(), polled: false })
      cb.onPrevClose?.(25843.5)
    })
    expect(within(strip).getByTestId('chart-change')).toHaveTextContent('+88.00 points (+0.34%)')
    expect(within(strip).getByTestId('chart-change')).not.toHaveTextContent('₹')
    expect(within(strip).queryByRole('button', { name: 'BUY' })).toBeNull()
    expect(within(strip).queryByRole('button', { name: 'SELL' })).toBeNull()
  })

  it('gives every control on the strip a target a thumb can hit: 48 px at least', async () => {
    held = phoneHeld('sideways')
    await opened()
    const buttons = within(screen.getByTestId('chart-strip')).getAllByRole('button')
    expect(buttons).toHaveLength(7)
    for (const button of buttons)
      expect(button.className, button.textContent ?? '').toMatch(/\b(min-)?h-12\b|\bsize-12\b/)
  })
})

describe('the lines of the charted instrument (C5)', () => {
  const HELD = {
    symbol: 'SBIN',
    exchange: 'NSE',
    product: 'MIS',
    quantity: 10,
    average_price: 810,
    ltp: 812,
    pnl: 20,
    pnlpercent: 0.25,
  }
  const STOP = {
    symbol: 'SBIN',
    exchange: 'NSE',
    action: 'SELL',
    quantity: 10,
    price: 0,
    trigger_price: 800,
    pricetype: 'SL-M',
    product: 'MIS',
    orderid: 'A1',
    order_status: 'trigger pending',
    timestamp: '2026-11-16 10:41:51',
  }

  it('lays the position, its working order and its price alert over the chart, each with its words', async () => {
    fakes.positions = [HELD, { ...HELD, symbol: 'INFY' }]
    fakes.orders = [STOP, { ...STOP, orderid: 'A2', order_status: 'complete' }]
    fakes.alerts = [
      {
        id: 7,
        status: 'active',
        kind: 'price',
        symbol: 'SBIN',
        exchange: 'NSE',
        params: { op: 'at_or_above', level: '830' },
      },
    ]
    await opened()
    await waitFor(() =>
      expect(
        (chart().setOverlays.mock.lastCall?.[0] as { lines: Array<{ label: string }> }).lines.map(
          (line) => line.label
        )
      ).toEqual(['Buy 10 @ 810.00', 'SELL 10 SL-M 800.00', 'Alert ≥ 830.00'])
    )
    act(() =>
      chart().moveLines([
        { id: 'position:MIS', y: 200 },
        { id: 'order:A1:trigger', y: 300 },
        { id: 'alert:7', y: 80 },
      ])
    )
    const lines = within(screen.getByTestId('chart-lines'))
    expect(lines.getByText('Buy 10 @ 810.00')).toBeVisible()
    expect(lines.getByText('SELL 10 SL-M 800.00')).toBeVisible()
    expect(lines.getByText('Alert ≥ 830.00')).toBeVisible()
    // The position's P&L is the book's until a tick moves it, then moves with the tick.
    const label = lines.getByText('Buy 10 @ 810.00').closest('[data-line]') as HTMLElement
    expect(label).toHaveTextContent('+₹20.00')
    act(() =>
      chart().opts.callbacks.onTick({
        ltp: 815,
        time: null,
        tradeTime: null,
        at: Date.now() + 1000,
        polled: false,
      })
    )
    await waitFor(() => expect(label).toHaveTextContent('+₹50.00'))
  })

  async function withLines() {
    fakes.positions = [HELD]
    fakes.orders = [STOP]
    fakes.alerts = [
      {
        id: 7,
        version: 2,
        status: 'active',
        kind: 'price',
        symbol: 'SBIN',
        exchange: 'NSE',
        tick_size: '0.05',
        params: { op: 'at_or_above', level: '830' },
        frequency: 'once',
        cooldown_s: 0,
        ends_at: null,
        candle_min: null,
        note: '',
        channels: null,
        words: { condition: 'SBIN is at or above 830', meta: '', checks_at: null },
      },
    ]
    await opened('/chart/NSE/SBIN', ['/dashboard'])
    await waitFor(() => expect(chart().setOverlays.mock.lastCall?.[0].lines).toHaveLength(3))
    act(() =>
      chart().moveLines([
        { id: 'position:MIS', y: 200 },
        { id: 'order:A1:trigger', y: 300 },
        { id: 'alert:7', y: 80 },
      ])
    )
  }

  it("opens a line's sheet from its label, as an entry the phone's Back closes first (C6)", async () => {
    await withLines()
    await userEvent.click(
      screen.getByRole('button', { name: /Buy 10 @ 810\.00.*Open its actions/ })
    )
    const sheet = screen.getByRole('dialog', { name: 'SBIN' })
    expect(within(sheet).getByRole('button', { name: /^Exit(?! part)/ })).toHaveTextContent(
      'Sell 10 at market'
    )
    fireEvent.click(screen.getByText('Phone back'))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'SBIN' })).toBeNull())
    expect(screen.getByLabelText('Location')).toHaveTextContent('/chart/NSE/SBIN')
  })

  it("opens the app's order ticket from Add, on the position's side and in its product", async () => {
    await withLines()
    await userEvent.click(
      screen.getByRole('button', { name: /Buy 10 @ 810\.00.*Open its actions/ })
    )
    await userEvent.click(
      within(screen.getByRole('dialog', { name: 'SBIN' })).getByRole('button', { name: /^Add/ })
    )
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent(
      'BUY SBIN NSE MIS 1 chart-trading MARKET no price'
    )
    expect(screen.queryByRole('dialog', { name: 'SBIN' })).toBeNull()
    // The ticket took the sheet's entry: one Back is the chart again.
    fireEvent.click(screen.getByText('Phone back'))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(screen.getByLabelText('Location')).toHaveTextContent('/chart/NSE/SBIN')
  })

  it("offers Modify and Cancel on an order's line, and the alert's own form on an alert's", async () => {
    await withLines()
    await userEvent.click(
      screen.getByRole('button', { name: /SELL 10 SL-M 800\.00.*Open its actions/ })
    )
    const order = within(screen.getByRole('dialog', { name: 'SBIN' }))
    expect(order.getByRole('button', { name: 'Modify' })).toBeEnabled()
    expect(order.getByRole('button', { name: 'Cancel order' })).toBeEnabled()
    fireEvent.click(screen.getByText('Phone back'))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    await userEvent.click(screen.getByRole('button', { name: /Alert ≥ 830\.00.*Open its actions/ }))
    await userEvent.click(
      within(screen.getByRole('dialog', { name: 'SBIN' })).getByRole('button', { name: 'Edit' })
    )
    const form = await screen.findByRole('dialog', { name: /alert/i })
    expect(within(form).getByLabelText('Price level')).toHaveValue('830')
  })

  describe('moving an order by sliding its label (N7)', () => {
    /** jsdom has no PointerEvent; a MouseEvent carrying the pointer fields is enough here. */
    const pointer = (type: string, y: number) => {
      const event = new MouseEvent(type, { bubbles: true, cancelable: true, clientY: y })
      Object.assign(event, { pointerId: 7, pointerType: 'touch' })
      return event
    }
    const stopLabel = () => screen.getByRole('button', { name: /SELL 10 SL-M 800\.00/ })
    async function slideStop() {
      fakes.heldPrice = 804
      act(() => void stopLabel().dispatchEvent(pointer('pointerdown', 300)))
      await waitFor(() => expect(stopLabel()).toHaveAttribute('data-dragging'))
      act(() => void window.dispatchEvent(pointer('pointermove', 280)))
      act(() => void window.dispatchEvent(pointer('pointerup', 280)))
    }

    it('is off until this phone turns it on, and the setting is kept on this phone', async () => {
      await withLines()
      expect(stopLabel()).not.toHaveAttribute('data-movable')
      const toggle = within(await openSettings()).getByRole('switch', {
        name: /Move orders by dragging/,
      })
      expect(toggle).not.toBeChecked()
      await userEvent.click(toggle)
      expect(localStorage.getItem('sudarshan-chart-drag-orders')).toBe('on')
      expect(toggle).toHaveAccessibleName(/It asks before it changes anything/)
      fireEvent.click(screen.getByText('Phone back'))
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
      expect(stopLabel()).toHaveAttribute('data-movable')
      // Only a working order: the position's label and the alert's stay as they were.
      expect(screen.getByRole('button', { name: /Buy 10 @ 810\.00/ })).not.toHaveAttribute(
        'data-movable'
      )
      expect(screen.getByRole('button', { name: /Alert ≥ 830\.00/ })).not.toHaveAttribute(
        'data-movable'
      )
      await userEvent.click(
        within(await openSettings()).getByRole('switch', { name: /Move orders by dragging/ })
      )
      expect(localStorage.getItem('sudarshan-chart-drag-orders')).toBe('off')
      fireEvent.click(screen.getByText('Phone back'))
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
      expect(stopLabel()).not.toHaveAttribute('data-movable')
    })

    it('is not offered on an index, which has no orders', async () => {
      localStorage.setItem('sudarshan-chart-drag-orders', 'on')
      await opened('/chart/NSE_INDEX/NIFTY')
      const sheet = await openSettings()
      expect(within(sheet).queryByRole('switch', { name: /Move orders by dragging/ })).toBeNull()
      expect(within(sheet).getByRole('link', { name: 'Open in full terminal' })).toBeVisible()
    })

    it('asks in a sheet the phone Back closes, which puts the line back and sends nothing', async () => {
      const { tradingApi } = await import('@/api/trading')
      vi.mocked(tradingApi.modifyOrder).mockClear()
      localStorage.setItem('sudarshan-chart-drag-orders', 'on')
      await withLines()
      await slideStop()
      const sheet = await screen.findByRole('dialog', { name: 'SBIN' })
      expect(sheet).toHaveTextContent('Move SELL 10 SL-M from ₹800.00 to ₹804.00?')
      expect(chart().previewLine).toHaveBeenLastCalledWith('order:A1:trigger', 804)
      // The tap that lifting the finger would make is ignored for a moment (the test's Back is a click).
      await new Promise((resolve) => setTimeout(resolve, 400))
      fireEvent.click(screen.getByText('Phone back'))
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
      expect(chart().previewLine).toHaveBeenLastCalledWith('order:A1:trigger', null)
      expect(tradingApi.modifyOrder).not.toHaveBeenCalled()
      expect(screen.getByLabelText('Location')).toHaveTextContent('/chart/NSE/SBIN')
    })

    it("Modify order sends the Orders page's own modify once, and the sheet closes", async () => {
      const { tradingApi } = await import('@/api/trading')
      vi.mocked(tradingApi.modifyOrder).mockClear()
      localStorage.setItem('sudarshan-chart-drag-orders', 'on')
      await withLines()
      await slideStop()
      const sheet = await screen.findByRole('dialog', { name: 'SBIN' })
      // The tap that lifting the finger would make is ignored for a moment.
      await new Promise((resolve) => setTimeout(resolve, 400))
      const modify = within(sheet).getByRole('button', { name: 'Modify order' })
      fireEvent.click(modify)
      fireEvent.click(modify)
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
      expect(tradingApi.modifyOrder).toHaveBeenCalledTimes(1)
      expect(tradingApi.modifyOrder).toHaveBeenCalledWith('A1', {
        symbol: 'SBIN',
        exchange: 'NSE',
        action: 'SELL',
        product: 'MIS',
        pricetype: 'SL-M',
        quantity: 10,
        trigger_price: 804,
      })
      expect(stopLabel()).toHaveTextContent('Moving to ₹804.00 · sent')
      expect(stopLabel()).not.toHaveTextContent(/sent \d/) // no time: it ran past 320 px (M6)
    })
  })

  // v0.25.0: an order on something already held uses its product; the chart has no sheet before
  // its ticket, so the ticket says what is held.
  it('opens Buy and Sell on a held instrument in the product that holds it, saying so in the ticket', async () => {
    const { tradingApi } = await import('@/api/trading')
    fakes.positions = [HELD]
    await opened('/chart/NSE/SBIN')
    await waitFor(() => expect(tradingApi.getPositions).toHaveBeenCalled())
    const sell = await screen.findByRole('button', { name: 'SELL' })
    await waitFor(() => expect(sell).toBeEnabled())
    await waitFor(() => expect(screen.queryByTestId('chart-lines')).not.toBeNull())
    await userEvent.click(sell)
    const ticket = screen.getByRole('dialog', { name: 'Order ticket' })
    expect(ticket).toHaveTextContent('SELL SBIN NSE MIS 1 chart-trading MARKET no price')
    expect(within(ticket).getByTestId('ticket-held-note')).toHaveTextContent(
      'You hold +10 (MIS): its ticket opens in MIS.'
    )

    // A Place is read back into the books 2.5 s later, with no order event to do it. The reads
    // are timed, not counted: an earlier test's modify leaves its own confirm read behind, which
    // lands on this shared fake before 2.5 s.
    const reads: number[] = []
    let from = 0
    vi.mocked(tradingApi.getPositions).mockImplementation(async () => {
      reads.push(Date.now() - from)
      return { status: 'success', data: fakes.positions } as never
    })
    from = Date.now()
    await userEvent.click(within(ticket).getByRole('button', { name: 'Place order' }))
    await waitFor(() => expect(reads.some((at) => at >= 2400)).toBe(true), { timeout: 4000 })
    expect(reads.filter((at) => at >= 2400)).toHaveLength(1)
    vi.mocked(tradingApi.getPositions).mockImplementation(async () => ({
      status: 'success',
      data: fakes.positions as never,
    }))
  })

  // v0.26.0 (F3): the entry holds the product and the words of its own tap, however old.
  it('does not bring a closed ticket back with Forward: a new tap decides on what is held now', async () => {
    fakes.positions = []
    await opened('/chart/NSE/SBIN', ['/dashboard'])
    const sell = await screen.findByRole('button', { name: 'SELL' })
    await waitFor(() => expect(sell).toBeEnabled())
    await userEvent.click(sell)
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent('SELL SBIN')
    fireEvent.click(screen.getByText('Phone back'))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    fireEvent.click(screen.getByText('Browser forward'))
    expect(screen.queryByRole('dialog')).toBeNull()
    fireEvent.click(screen.getByText('Browser forward'))
    expect(screen.queryByRole('dialog')).toBeNull()
    // Still on the chart, one Back from where it was opened, and Sell opens a ticket as before.
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent('/chart/NSE/SBIN')
    await userEvent.click(screen.getByRole('button', { name: 'SELL' }))
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent('SELL SBIN')
    fireEvent.click(screen.getByText('Phone back'))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    fireEvent.click(screen.getByText('Phone back'))
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent('/dashboard')
  })

  it('opens an instrument not held exactly as before, with no word of holdings', async () => {
    fakes.positions = [{ ...HELD, symbol: 'INFY' }]
    await opened('/chart/NSE/SBIN')
    const buy = await screen.findByRole('button', { name: 'BUY' })
    await waitFor(() => expect(buy).toBeEnabled())
    await userEvent.click(buy)
    const ticket = screen.getByRole('dialog', { name: 'Order ticket' })
    expect(ticket).toHaveTextContent('BUY SBIN NSE CNC 1 chart-trading MARKET no price')
    expect(within(ticket).queryByTestId('ticket-held-note')).toBeNull()
  })

  it('reads no book for an index, and draws no line on it', async () => {
    const { tradingApi } = await import('@/api/trading')
    vi.mocked(tradingApi.getPositions).mockClear()
    fakes.positions = [{ ...HELD, symbol: 'NIFTY', exchange: 'NSE_INDEX' }]
    await opened('/chart/NSE_INDEX/NIFTY')
    expect(tradingApi.getPositions).not.toHaveBeenCalled()
    expect(screen.queryByTestId('chart-lines')).toBeNull()
  })
})

describe('drawing on the phone chart (C7)', () => {
  it('opens the tools over the chart from Draw, holds the one tapped and says how to place it', async () => {
    await opened()
    expect(screen.queryByTestId('draw-row')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Draw' }))
    const row = within(screen.getByTestId('draw-row'))
    expect(row.getAllByRole('button').map((button) => button.getAttribute('aria-label'))).toEqual([
      'Horizontal line',
      'Trend line',
      'Ray',
      'Rectangle',
      'Fib retracement',
      'Text note',
      'Measure',
    ])
    expect(row.getByRole('status')).toHaveTextContent('Pick a tool, then tap the chart.')
    await userEvent.click(row.getByRole('button', { name: 'Trend line' }))
    expect(chart().drawings.setTool).toHaveBeenLastCalledWith('trend-line')
    expect(row.getByRole('button', { name: 'Trend line' })).toHaveAttribute('aria-pressed', 'true')
    expect(row.getByRole('status')).toHaveTextContent(
      'Trend line: tap where it starts, then where it ends.'
    )
    await userEvent.click(row.getByRole('button', { name: 'Horizontal line' }))
    expect(row.getByRole('status')).toHaveTextContent('Horizontal line: tap the chart to place it.')
  })

  it('keeps Cancel and Undo by the thumb: Cancel lets the tool go, Undo takes back the last drawing', async () => {
    await opened()
    await userEvent.click(screen.getByRole('button', { name: 'Draw' }))
    expect(screen.getByRole('button', { name: 'Undo' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Ray' }))
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(chart().drawings.cancel).toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Ray' })).toHaveAttribute('aria-pressed', 'false')
    act(() => chart().drawings.placed())
    await userEvent.click(screen.getByRole('button', { name: 'Undo' }))
    expect(chart().drawings.undo).toHaveBeenCalledOnce()
    await userEvent.click(screen.getByRole('button', { name: 'Done' }))
    expect(screen.queryByTestId('draw-row')).toBeNull()
  })

  it('does not read a candle under a held finger while the tools are out', async () => {
    await opened()
    await userEvent.click(screen.getByRole('button', { name: 'Draw' }))
    const down = new MouseEvent('pointerdown', { bubbles: true, clientX: 120, clientY: 200 })
    Object.assign(down, { pointerId: 1, pointerType: 'touch' })
    fireEvent(screen.getByTestId('chart-surface'), down)
    await new Promise((resolve) => setTimeout(resolve, 700))
    expect(screen.queryByTestId('chart-readout')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Done' }))
    await hold()
    expect(screen.getByTestId('chart-readout')).toBeVisible()
  })

  it('asks for the words of a note as soon as it is placed, and removes one left empty', async () => {
    await opened('/chart/NSE/SBIN', ['/dashboard'])
    act(() => chart().opts.callbacks.onDrawNote?.('n1'))
    const sheet = await screen.findByRole('dialog', { name: 'Text note' })
    await userEvent.type(within(sheet).getByLabelText('Note'), 'Day high')
    await userEvent.click(within(sheet).getByRole('button', { name: 'Save note' }))
    expect(chart().drawings.setNote).toHaveBeenLastCalledWith('n1', 'Day high')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    act(() => chart().opts.callbacks.onDrawNote?.('n2'))
    await userEvent.click(
      within(await screen.findByRole('dialog', { name: 'Text note' })).getByRole('button', {
        name: 'Remove note',
      })
    )
    expect(chart().drawings.setNote).toHaveBeenLastCalledWith('n2', '')
  })

  it('offers Draw on the strip when the phone is on its side', async () => {
    const held = phoneHeld('sideways')
    try {
      await opened()
      await userEvent.click(
        within(screen.getByTestId('chart-strip')).getByRole('button', { name: 'Draw' })
      )
      expect(screen.getByTestId('draw-row')).toBeVisible()
    } finally {
      held.spy.mockRestore()
    }
  })
})

describe('a trade opened from its sheet (M14.8)', () => {
  beforeEach(() => {
    journal.call.mockReset()
  })
  const at = (h: number, m: number) => Date.UTC(2026, 9, 20, h, m) - 19_800_000
  const trade = {
    id: 7,
    symbol: 'SBIN',
    exchange: 'NSE',
    opened_ms: at(10, 2),
    closed_ms: at(10, 41),
    legs: [],
  }

  it("opens at the trade's interval, keeps the trade through a sheet, and saves no timeframe", async () => {
    journal.call.mockResolvedValue({ enabled: true, data: trade })
    await opened('/chart/NSE/SBIN?trip=7')
    await waitFor(() => expect(chart().load).toHaveBeenLastCalledWith('SBIN', 'NSE', '1m'))
    expect(journal.call).toHaveBeenCalledTimes(1)
    expect(journal.call.mock.calls[0].slice(0, 2)).toEqual(['trip_get', { id: 7 }])
    expect(chart().onLoaded).toHaveBeenCalled()
    expect(localStorage.getItem('sudarshan-chart-interval')).toBeNull()
    const buy = await screen.findByRole('button', { name: 'BUY' })
    await waitFor(() => expect(buy).toBeEnabled())
    await userEvent.click(buy)
    expect(screen.getByLabelText('Location')).toHaveTextContent('/chart/NSE/SBIN?trip=7')
    await userEvent.click(screen.getByRole('button', { name: 'Phone back' }))
    expect(screen.queryByRole('dialog', { name: 'Order ticket' })).toBeNull()
    expect(journal.call).toHaveBeenCalledTimes(1)
  })

  it('says why the trade is not marked, and the note goes on a tap', async () => {
    journal.call.mockResolvedValue({
      enabled: false,
      data: null,
      message: 'The journal is switched off on the server.',
    })
    await opened('/chart/NSE/SBIN?trip=7')
    const note = await screen.findByTestId('trip-notice')
    expect(note).toHaveTextContent(
      'The trade’s markers could not be shown. The journal is switched off on the server.'
    )
    expect(chart().load).toHaveBeenLastCalledWith('SBIN', 'NSE', '5m')
    const dismiss = screen.getByRole('button', { name: 'Dismiss this note' })
    expect(dismiss.className).toContain('size-12')
    await userEvent.click(dismiss)
    expect(screen.queryByTestId('trip-notice')).toBeNull()
  })

  it('reads no trade for a chart opened without one', async () => {
    await opened('/chart/NSE/SBIN')
    expect(journal.call).not.toHaveBeenCalled()
    expect(chart().onLoaded).not.toHaveBeenCalled()
  })
})

describe("the index's options under its chart (M4.15, N13.2)", () => {
  const listed = async () => {
    const { chainOf, LISTING } = await import('@/sudarshan/options/fixtures')
    // The fixtures' expiries are in November 2026: a clock-free listing that still trades.
    const expiries = [{ date: '2099-01-06', stops_at: Date.UTC(2099, 0, 6, 10, 0, 0) }]
    strip.listing.mockResolvedValue({ state: 'ok', words: null, listing: { ...LISTING, expiries } })
    strip.chain.mockResolvedValue({ state: 'ok', words: null, chain: chainOf() })
  }
  const legKeys = () => feed.live().filter((key) => /^NFO:NIFTY17NOV26\d+(CE|PE):LTP$/.test(key))

  it('a share or an option has no strip, no switch for it, and reads nothing', async () => {
    await listed()
    await opened('/chart/NSE/SBIN')
    expect(document.querySelector('[data-atm-strip]')).toBeNull()
    expect(
      within(await openSettings()).queryByRole('switch', { name: /Options under an index chart/ })
    ).toBeNull()
    cleanup()
    await opened(`/chart/NFO/${LIVE_CALL}`)
    expect(
      within(await openSettings()).queryByRole('switch', { name: /Options under an index chart/ })
    ).toBeNull()
    expect(strip.listing).not.toHaveBeenCalled()
    expect(strip.chain).not.toHaveBeenCalled()
  })

  it('an index chart shows the two legs under its header; turning it off lets them go and is kept', async () => {
    await listed()
    const before = feed.live().length
    const view = await opened('/chart/NSE_INDEX/NIFTY')
    await waitFor(() => expect(document.querySelectorAll('[data-atm-leg]')).toHaveLength(2))
    expect(strip.chain).toHaveBeenCalledTimes(1)
    expect(legKeys()).toHaveLength(2)
    const toggle = within(await openSettings()).getByRole('switch', {
      name: /Options under an index chart/,
    })
    expect(toggle).toBeChecked()

    await userEvent.click(toggle)
    expect(document.querySelector('[data-atm-strip]')).toBeNull()
    expect(legKeys()).toEqual([])
    expect(localStorage.getItem('sudarshan-chart-atm-strip')).toBe('off')

    // Opened again on this phone: still off, and nothing is read or followed for it. The listing
    // is still read once, by the footer, for the future's link (N15.2): names, not market data.
    view.unmount()
    expect(feed.live().length).toBe(before)
    strip.listing.mockClear()
    strip.chain.mockClear()
    await opened('/chart/NSE_INDEX/NIFTY')
    expect(
      within(await openSettings()).getByRole('switch', { name: /Options under an index chart/ })
    ).not.toBeChecked()
    expect(strip.listing).toHaveBeenCalledTimes(1)
    expect(strip.chain).not.toHaveBeenCalled()
    expect(legKeys()).toEqual([])
  })

  it("gives the strip its options' own hours: after the cash close they still trade, said so (v0.25.0)", async () => {
    await listed()
    // Always open: NFO's hours, as far as this test's clock goes.
    strip.hours.mockImplementation((exchange) =>
      exchange === 'NFO'
        ? { sessionAt: (t: number) => ({ open: t - 60, close: t + 600 }), sessionFrom: () => null }
        : null
    )
    try {
      await opened('/chart/NSE_INDEX/NIFTY')
      await waitFor(() => expect(document.querySelectorAll('[data-atm-leg]')).toHaveLength(2))
      // The index chart's market has closed; the options' has not.
      emit((cb) => cb.onStatus(status({ kind: 'closed' })))
      expect(strip.hours).toHaveBeenCalledWith('NFO')
      expect(screen.queryByText(/Market closed · last/)).toBeNull()
      for (const chip of document.querySelectorAll('[data-atm-leg]'))
        expect(chip).not.toHaveAttribute('data-atm-state', 'closed')
    } finally {
      strip.hours.mockReset()
      strip.hours.mockReturnValue(null)
    }
  })

  // N15.2: the call under the chart is two taps from its ticket, and the chart stays.
  it("a chip opens its strike's sheet over the chart; its Buy opens the app's ticket for that call; Back closes it", async () => {
    await listed()
    const { symbolOf } = await import('@/sudarshan/options/fixtures')
    const call = symbolOf(25_900, 'CE')
    await opened('/chart/NSE_INDEX/NIFTY')
    await waitFor(() => expect(document.querySelectorAll('[data-atm-leg]')).toHaveLength(2))
    await userEvent.click(document.querySelector(`[data-atm-leg="${call}"]`) as HTMLElement)
    const sheet = await screen.findByRole('dialog', { name: 'NIFTY 25,900' })
    expect(screen.getByLabelText('Location')).toHaveTextContent('/chart/NSE_INDEX/NIFTY')
    await userEvent.click(within(sheet).getByRole('button', { name: 'Buy CE' }))
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent(
      `BUY ${call} NFO MIS 65 chart-trading MARKET no price`
    )
    expect(screen.queryByRole('dialog', { name: 'NIFTY 25,900' })).toBeNull()
    expect(screen.getByLabelText('Location')).toHaveTextContent('/chart/NSE_INDEX/NIFTY')
    // The ticket took the sheet's place: the phone's Back leaves both, onto the chart.
    fireEvent.click(screen.getByText('Phone back'))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(screen.getByLabelText('Location')).toHaveTextContent('/chart/NSE_INDEX/NIFTY')
    expect(document.querySelectorAll('[data-atm-leg]')).toHaveLength(2)
  })

  // v0.25.0: the strip's sheet reads the positions while the strip shows its legs.
  it('opens a leg held in NRML in NRML from the strip’s sheet, says so, and reads the positions once', async () => {
    await listed()
    const { tradingApi } = await import('@/api/trading')
    const { symbolOf } = await import('@/sudarshan/options/fixtures')
    const call = symbolOf(25_900, 'CE')
    fakes.positions = [{ symbol: call, exchange: 'NFO', product: 'NRML', quantity: 65 }]
    vi.mocked(tradingApi.getPositions).mockClear()
    vi.mocked(tradingApi.getOrders).mockClear()
    await opened('/chart/NSE_INDEX/NIFTY')
    await waitFor(() => expect(document.querySelectorAll('[data-atm-leg]')).toHaveLength(2))
    await waitFor(() => expect(tradingApi.getPositions).toHaveBeenCalledTimes(1))
    expect(tradingApi.getOrders).not.toHaveBeenCalled()
    await userEvent.click(document.querySelector(`[data-atm-leg="${call}"]`) as HTMLElement)
    let sheet = await screen.findByRole('dialog', { name: 'NIFTY 25,900' })
    await waitFor(() =>
      expect(sheet).toHaveTextContent('You hold CE +65 (NRML): its ticket opens in NRML.')
    )
    await userEvent.click(within(sheet).getByRole('button', { name: 'Sell CE' }))
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent(
      `SELL ${call} NFO NRML 65 chart-trading MARKET no price`
    )
    fireEvent.click(screen.getByText('Phone back'))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())

    // The put is not held: the request it always opened.
    await userEvent.click(document.querySelector(`[data-atm-leg="${call}"]`) as HTMLElement)
    sheet = await screen.findByRole('dialog', { name: 'NIFTY 25,900' })
    await userEvent.click(within(sheet).getByRole('button', { name: 'Sell PE' }))
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent(
      `SELL ${symbolOf(25_900, 'PE')} NFO MIS 65 chart-trading MARKET no price`
    )
    expect(tradingApi.getPositions).toHaveBeenCalledTimes(1)
  })

  it('opens the ticket on the product picked for options on this phone', async () => {
    await listed()
    rememberProduct('NFO', 'NRML')
    const { symbolOf } = await import('@/sudarshan/options/fixtures')
    await opened('/chart/NSE_INDEX/NIFTY')
    await waitFor(() => expect(document.querySelectorAll('[data-atm-leg]')).toHaveLength(2))
    await userEvent.click(
      document.querySelector(`[data-atm-leg="${symbolOf(25_900, 'PE')}"]`) as HTMLElement
    )
    const sheet = await screen.findByRole('dialog', { name: 'NIFTY 25,900' })
    await userEvent.click(within(sheet).getByRole('button', { name: 'Sell PE' }))
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toHaveTextContent(
      `SELL ${symbolOf(25_900, 'PE')} NFO NRML 65 chart-trading`
    )
  })

  it("never brings a leg's ticket back with the page: it opens only from a tap", async () => {
    await listed()
    // What a reload, or the phone bringing the app back, finds in history: a leg's ticket.
    await opened(
      {
        pathname: '/chart/NSE_INDEX/NIFTY',
        state: {
          sheet: 'leg',
          order: {
            symbol: 'NIFTY17NOV2625900CE',
            exchange: 'NFO',
            action: 'BUY',
            lot: 65,
            tick: 0.05,
          },
        },
      },
      ['/chart/NSE_INDEX/NIFTY']
    )
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Order ticket' })).toBeNull())
    expect(screen.getByRole('status', { name: 'Location' })).toHaveTextContent(
      '/chart/NSE_INDEX/NIFTY'
    )
    await waitFor(() => expect(document.querySelectorAll('[data-atm-leg]')).toHaveLength(2))
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('on its side the two chips fold into the header strip', async () => {
    await listed()
    const held = phoneHeld('sideways')
    try {
      await opened('/chart/NSE_INDEX/NIFTY')
      const header = screen.getByTestId('chart-strip')
      await waitFor(() => expect(header.querySelectorAll('[data-atm-leg]')).toHaveLength(2))
      expect(document.querySelector('[data-atm-strip]')).toBeNull()
    } finally {
      held.spy.mockRestore()
    }
  })
})
