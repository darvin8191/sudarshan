/**
 * The scalping terminal's books, live (M6.3): a fill costs one reload of the
 * books for all its events (the app's order event and the broker's updates
 * together), and one more once the broker's books have caught up; nothing is
 * reloaded while the page is hidden; and the MultiQuotes snapshot is read
 * once per symbol set, never every 30 seconds. On an expiry day the page moves
 * to the next expiry at the stop and says so (v0.8.1 review N5). The underlying
 * is asked for nowhere until the chain has named its exchange (E94).
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
const charts = vi.hoisted(() => ({ seen: [] as Array<{ symbol: string; exchange: string }> }))
vi.mock('@/components/scalping/ScalpChart', () => ({
  ScalpChart: ({ symbol, exchange }: { symbol: string; exchange: string }) => {
    charts.seen.push({ symbol, exchange })
    return null
  },
}))
vi.mock('@/components/scalping/SetSLDialog', () => ({ SetSLDialog: () => null }))

const getPositions = vi.fn()
const getOrders = vi.fn()
const getTrades = vi.fn()
const getMultiQuotes = vi.fn()
vi.mock('@/api/trading', () => ({
  tradingApi: {
    getPositions: (...args: unknown[]) => getPositions(...args),
    getOrders: (...args: unknown[]) => getOrders(...args),
    getTrades: (...args: unknown[]) => getTrades(...args),
    getMultiQuotes: (...args: unknown[]) => getMultiQuotes(...args),
  },
}))
const getExpiry = vi.fn()
const getStrikes = vi.fn()
const cancelAll = vi.fn()
vi.mock('@/api/scalping', () => {
  const empty = () => Promise.resolve({ status: 'success', data: [] })
  return {
    scalpingApi: {
      search: empty,
      getAllUnderlyings: empty,
      getExpiry: (...args: unknown[]) => getExpiry(...args),
      getStrikes: (...args: unknown[]) => getStrikes(...args),
      futures: empty,
      getTracked: empty,
      getSLStates: empty,
      saveSL: empty,
      deleteSL: empty,
      placeOrder: empty,
      closeAll: empty,
      cancelAll: (...args: unknown[]) => cancelAll(...args),
      closeLeg: empty,
    },
  }
})
const toastInfo = vi.fn()
const toasts = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('@/utils/toast', async (importOriginal) => {
  const real = await importOriginal<typeof import('@/utils/toast')>()
  return {
    ...real,
    showToast: { ...real.showToast, ...toasts, info: (...args: unknown[]) => toastInfo(...args) },
  }
})
vi.mock('@/stores/authStore', () => ({
  useAuthStore: (pick?: (state: { apiKey: string }) => unknown) =>
    pick ? pick({ apiKey: 'test-api-key' }) : { apiKey: 'test-api-key' },
}))
vi.mock('@/stores/themeStore', () => ({
  useThemeStore: (pick: (state: { appMode: string }) => unknown) => pick({ appMode: 'live' }),
}))
const calendar = {
  isMarketOpen: () => true,
  isAnyMarketOpen: () => true,
  isLoading: false,
  error: null,
}
vi.mock('@/hooks/useMarketStatus', () => ({ useMarketStatus: () => calendar }))

const socket = vi.hoisted(() => {
  const handlers = new Map<string, Set<(...args: unknown[]) => void>>()
  return {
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
    clear: () => handlers.clear(),
  }
})
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket }),
}))

import { feed } from '@/test/marketDataHarness'
import { render } from '@/test/test-utils'
import Scalping from './Scalping'

const CALL = 'NIFTY28OCT2525900CE'
/** The chain's answer for NIFTY options: the index is on the index exchange, not the options'. */
const NIFTY_CHAIN = {
  status: 'success',
  chain: [],
  fo_exchange: 'NFO',
  underlying_symbol: 'NIFTY',
  underlying_exchange: 'NSE_INDEX',
}
const ONE_EXPIRY = { status: 'success', data: ['15DEC26'], rolls_at: null }

/** Every instrument a MultiQuotes read asked for, read by read. */
function asked(): string[][] {
  return getMultiQuotes.mock.calls.map((call) =>
    (call[1] as Array<{ symbol: string; exchange: string }>).map((s) => `${s.exchange}:${s.symbol}`)
  )
}

function inMs<T>(ms: number, value: T): Promise<T> {
  return new Promise((resolve) => setTimeout(() => resolve(value), ms))
}

async function pass(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

function setVisibility(state: 'visible' | 'hidden') {
  Object.defineProperty(document, 'visibilityState', { value: state, configurable: true })
  document.dispatchEvent(new Event('visibilitychange'))
}

function renderScalping() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  )
  return render(<Scalping />, { wrapper } as never)
}

/** One fill: the app's order event, then five broker updates over 400 ms. */
function fill() {
  act(() => socket.fire('order_event', { action: 'BUY', symbol: CALL, orderid: '1' }))
  for (let i = 0; i < 5; i++) {
    act(() => {
      vi.advanceTimersByTime(80)
      socket.fire('order_update', {
        mode: 'live',
        orderid: '1',
        order_status: i === 4 ? 'complete' : 'open',
      })
    })
  }
}

beforeEach(() => {
  vi.useFakeTimers()
  feed.reset()
  socket.clear()
  getPositions.mockReset().mockResolvedValue({
    status: 'success',
    data: [
      {
        symbol: CALL,
        exchange: 'NFO',
        product: 'NRML',
        quantity: 65,
        average_price: 120,
        ltp: 130,
        pnl: 650,
      },
    ],
  })
  getOrders.mockReset().mockResolvedValue({ status: 'success', data: { orders: [] } })
  getTrades.mockReset().mockResolvedValue({ status: 'success', data: [] })
  getMultiQuotes.mockReset().mockResolvedValue({ status: 'success', results: [] })
  getExpiry.mockReset().mockResolvedValue({ status: 'success', data: [] })
  getStrikes.mockReset().mockResolvedValue({ status: 'success', chain: [] })
  charts.seen.length = 0
  localStorage.removeItem('scalping.showCharts')
  toastInfo.mockReset()
})

afterEach(() => {
  Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true })
  vi.useRealTimers()
})

describe('Scalping books, live', () => {
  it('reloads the books once for a fill, and once more when the broker has caught up', async () => {
    renderScalping()
    await pass(0)
    expect(getPositions).toHaveBeenCalledTimes(1)

    fill()
    await pass(1_000)
    expect(getPositions).toHaveBeenCalledTimes(2)
    expect(getOrders).toHaveBeenCalledTimes(2)

    await pass(5_000)
    expect(getPositions).toHaveBeenCalledTimes(3)
    await pass(30_000)
    expect(getPositions).toHaveBeenCalledTimes(3)
  })

  it('reloads the books for an order placed from the app, before any broker update', async () => {
    renderScalping()
    await pass(0)
    act(() => socket.fire('order_event', { action: 'BUY', symbol: CALL, orderid: '2' }))
    await pass(1_000)
    expect(getOrders).toHaveBeenCalledTimes(2)
  })

  it('reloads nothing while the page is hidden', async () => {
    renderScalping()
    await pass(0)
    setVisibility('hidden')
    fill()
    fill()
    await pass(10_000)
    expect(getPositions).toHaveBeenCalledTimes(1)
  })

  it('reads the MultiQuotes snapshot for a new symbol set at most once in 5 s, never on a timer', async () => {
    getExpiry.mockResolvedValue(ONE_EXPIRY)
    getStrikes.mockImplementation(() => inMs(1_000, NIFTY_CHAIN))
    renderScalping()
    await pass(0)
    // The position book's instrument first; a second later the chain names the underlying, a
    // new set inside the gap: one more read, 5 s after the first.
    expect(asked()).toEqual([[`NFO:${CALL}`]])
    await pass(1_000)
    expect(getMultiQuotes).toHaveBeenCalledTimes(1)
    await pass(4_000)
    expect(asked()).toEqual([[`NFO:${CALL}`], ['NSE_INDEX:NIFTY', `NFO:${CALL}`]])
    await pass(5 * 60_000)
    expect(getMultiQuotes).toHaveBeenCalledTimes(2)
  })

  it('reads the MultiQuotes snapshot once on coming back after more than 15 s away', async () => {
    renderScalping()
    await pass(10_000)
    expect(getMultiQuotes).toHaveBeenCalledTimes(1)

    act(() => setVisibility('hidden'))
    await pass(10_000)
    act(() => setVisibility('visible'))
    await pass(10_000)
    expect(getMultiQuotes).toHaveBeenCalledTimes(1)

    act(() => setVisibility('hidden'))
    await pass(20_000)
    act(() => setVisibility('visible'))
    await pass(10_000)
    expect(getMultiQuotes).toHaveBeenCalledTimes(2)
  })
})

// SUDARSHAN E94: until the chain answers, the page knew the underlying only by the options'
// exchange, where no such symbol is listed, so its first read of prices was refused at every
// opening (and with the charts on, the underlying's chart asked for a history that is not there).
describe('the underlying on opening (E94)', () => {
  it('is asked for nowhere until the chain has named its exchange, then at once', async () => {
    getPositions.mockResolvedValue({ status: 'success', data: [] })
    getExpiry.mockResolvedValue(ONE_EXPIRY)
    getStrikes.mockImplementation(() => inMs(3_000, NIFTY_CHAIN))
    renderScalping()
    await pass(2_999)
    expect(getStrikes).toHaveBeenCalledTimes(1)
    expect(getMultiQuotes).not.toHaveBeenCalled()
    expect(feed.opened).toEqual([])

    await pass(1)
    // The first read is made as the chain arrives, not at the end of a gap an empty read began.
    expect(asked()).toEqual([['NSE_INDEX:NIFTY']])
    expect(feed.opened).toEqual(['NSE_INDEX:NIFTY:Quote'])
  })

  it('with the charts on, the chart of the underlying waits for the chain too', async () => {
    localStorage.setItem('scalping.showCharts', '1')
    getPositions.mockResolvedValue({ status: 'success', data: [] })
    getExpiry.mockResolvedValue(ONE_EXPIRY)
    getStrikes.mockImplementation(() => inMs(3_000, NIFTY_CHAIN))
    renderScalping()
    await vi.dynamicImportSettled()
    await pass(2_999)
    // Its chart is given no exchange, and a chart with none asks for nothing ("not selected").
    const given = () => charts.seen.filter((c) => c.symbol === 'NIFTY').map((c) => c.exchange)
    expect(given().length).toBeGreaterThan(0)
    expect(new Set(given())).toEqual(new Set(['']))

    await pass(1)
    expect(given().at(-1)).toBe('NSE_INDEX')
    expect(given()).not.toContain('NFO')
  })
})

describe('the expiry on an expiry day', () => {
  it('moves to the next expiry at the stop and says so once; the first load says nothing', async () => {
    // Tue 8 Dec 2026 at 15:29 in India; today's NIFTY expiry stops at 15:30.
    vi.setSystemTime(Date.UTC(2026, 11, 8, 9, 59))
    getExpiry
      .mockResolvedValueOnce({
        status: 'success',
        data: ['08DEC26', '15DEC26'],
        rolls_at: Date.UTC(2026, 11, 8, 10, 0),
      })
      .mockResolvedValue({ status: 'success', data: ['15DEC26'], rolls_at: null })
    renderScalping()
    await pass(0)
    expect(getExpiry).toHaveBeenCalledTimes(1)
    expect(toastInfo).not.toHaveBeenCalled()

    await pass(61_000)
    expect(getExpiry).toHaveBeenCalledTimes(2)
    expect(toastInfo).toHaveBeenCalledTimes(1)
    expect(toastInfo).toHaveBeenCalledWith(
      'The 08DEC26 expiry stopped trading at 15:30. Now showing 15DEC26.'
    )

    await pass(5 * 60_000)
    expect(toastInfo).toHaveBeenCalledTimes(1)
  })
})

describe('a page left open past midnight in India (review N3)', () => {
  it("asks for the new day's expiry list once at the date change and never on a poll", async () => {
    // Mon 7 Dec 2026, 23:59:50 in India: the list fetched now is Monday's, with no stop in it.
    vi.setSystemTime(Date.UTC(2026, 11, 7, 18, 29, 50))
    getExpiry
      .mockResolvedValueOnce({ status: 'success', data: ['08DEC26', '15DEC26'], rolls_at: null })
      .mockResolvedValue({
        status: 'success',
        data: ['08DEC26', '15DEC26'],
        rolls_at: Date.UTC(2026, 11, 8, 10, 0),
      })
    renderScalping()
    await pass(0)
    expect(getExpiry).toHaveBeenCalledTimes(1)
    await pass(10_000) // 00:00:00, a moment short of the timer
    expect(getExpiry).toHaveBeenCalledTimes(1)
    await pass(1_000)
    expect(getExpiry).toHaveBeenCalledTimes(2)
    // Tuesday's list carries today's stop; the page then waits for it, with no poll in between.
    await pass(60 * 60_000)
    expect(getExpiry).toHaveBeenCalledTimes(2)
  })
})

// SUDARSHAN v0.26.0: F7 said nothing in Live when it worked, so a trader could not tell a cancel
// that went from a key the terminal never heard.
describe('F7 in Live says what it did', () => {
  const press = async () => {
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'F7' }))
    })
    await pass(0)
  }

  it('when it cancelled, when nothing was working, and when it left one working', async () => {
    renderScalping()
    await pass(0)
    toastInfo.mockClear()
    cancelAll.mockResolvedValueOnce({
      status: 'success',
      canceled_orders: ['1', '2'],
      failed_cancellations: [],
    })
    await press()
    expect(cancelAll).toHaveBeenCalledTimes(1)
    expect(toasts.success.mock.calls).toEqual([
      ['2 orders cancelled.', 'orders', { id: 'sudarshan-cancel-all-result' }],
    ])
    cancelAll.mockResolvedValueOnce({
      status: 'success',
      canceled_orders: [],
      failed_cancellations: [],
    })
    await press()
    expect(toastInfo).toHaveBeenCalledWith('No working orders to cancel.', 'orders', {
      id: 'sudarshan-cancel-all-result',
    })
    cancelAll.mockResolvedValueOnce({
      status: 'success',
      canceled_orders: ['1'],
      failed_cancellations: [],
      skipped_orders: ['9'],
    })
    await press()
    expect(toasts.warning).toHaveBeenCalledWith(
      expect.stringContaining('1 working order was not included.'),
      'orders',
      { id: 'sudarshan-cancel-all-result', duration: 12_000 }
    )
    expect(cancelAll).toHaveBeenCalledTimes(3)
    expect(toasts.error).not.toHaveBeenCalled()
  })
})
