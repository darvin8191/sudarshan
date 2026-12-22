/**
 * M3.3 (v0.26.0): a position's row on the dashboard opens that position's own sheet, the one the
 * Positions page opens (Stop, Target, Exit, Exit part, Add, its chart), where it opened only the
 * chart. The sheet, Exit's question, the close-position call and the hold after it are the
 * Positions page's own; these check what the dashboard hands them, that Back closes the sheet
 * before it leaves the page, and that the dashboard reads nothing more while no sheet is open.
 * The order ticket is a stand-in that prints the props it was opened with.
 */
import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))

const api = vi.hoisted(() => ({
  getPositions: vi.fn(),
  getOrders: vi.fn(),
  closePosition: vi.fn(),
  contractOf: vi.fn(),
}))
vi.mock('@/api/trading', () => ({
  tradingApi: {
    getMultiQuotes: vi.fn().mockResolvedValue({ status: 'success', results: [] }),
    getHoldings: vi.fn().mockResolvedValue({ status: 'success', data: { holdings: [] } }),
    getPositions: (...args: unknown[]) => api.getPositions(...args),
    getOrders: (...args: unknown[]) => api.getOrders(...args),
    closePosition: (...args: unknown[]) => api.closePosition(...args),
  },
}))
vi.mock('@/sudarshan/watchlist/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/watchlist/api')>()),
  contractOf: (...args: unknown[]) => api.contractOf(...args),
}))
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
    clear: () => handlers.clear(),
  }
})
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket }),
}))
vi.mock('@/hooks/useMarketStatus', () => {
  const open = {
    isMarketOpen: () => true,
    isAnyMarketOpen: () => true,
    isLoading: false,
    error: null,
  }
  return { useMarketStatus: () => open }
})
vi.mock('@/sudarshan/journal/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/journal/api')>()),
  journalCall: vi.fn(async () => ({ enabled: false, data: null, message: 'off' })),
}))
vi.mock('@/utils/toast', () => ({
  showToast: { success: vi.fn(), error: vi.fn(), info: vi.fn(), warning: vi.fn() },
}))
vi.mock('@/components/trading/PlaceOrderDialog', async () => {
  const { createElement } = await import('react')
  return {
    PlaceOrderDialog: (props: Record<string, unknown>) =>
      props.open
        ? createElement(
            'section',
            { 'aria-label': 'Order ticket' },
            [
              props.action,
              props.symbol,
              props.exchange,
              `lot ${props.lotSize}`,
              `product ${props.product ?? 'default'}`,
              `${props.priceType ?? 'MARKET'} qty ${props.quantity ?? '-'} trigger ${props.triggerPrice ?? '-'}`,
              props.strategy,
            ].join(' ')
          )
        : null,
  }
})

import { useAuthStore } from '@/stores/authStore'
import { useThemeStore } from '@/stores/themeStore'
import { resetSentForTests } from '@/sudarshan/books/sent'
import { back, openDialog, renderBook, settle, where } from '@/test/bookPages'
import { serverFacts } from '@/test/dayFacts'
import { fakeClock, frames } from '@/test/frames'
import { feed } from '@/test/marketDataHarness'
import { fakeScreen } from '@/test/screenWidth'
import { showToast } from '@/utils/toast'
import Dashboard from './Dashboard'

vi.setConfig({ testTimeout: 15_000 })

const CALL = 'NIFTY17NOV2625900CE'
const ID = `NFO:${CALL}:NRML`
const HELD = {
  symbol: CALL,
  exchange: 'NFO',
  product: 'NRML',
  quantity: 65,
  average_price: 110,
  ltp: 118,
  pnl: 520,
  pnlpercent: 7.27,
  day_buy_quantity: 65,
  day_sell_quantity: 0,
}
const BOUGHT = {
  symbol: CALL,
  exchange: 'NFO',
  action: 'BUY',
  quantity: 65,
  price: 0,
  trigger_price: 0,
  pricetype: 'MARKET',
  product: 'NRML',
  orderid: 'B1',
  order_status: 'complete',
  timestamp: '2026-11-17 09:20:00',
}
const STOP = {
  ...BOUGHT,
  action: 'SELL',
  pricetype: 'SL',
  price: 87.1,
  trigger_price: 88,
  orderid: 'S1',
  order_status: 'trigger pending',
  timestamp: '2026-11-17 09:21:00',
}
const FUNDS = {
  availablecash: '48320.50',
  collateral: '0.00',
  m2munrealized: '520.00',
  m2mrealized: '0.00',
  utiliseddebits: '12400.00',
}

const book = (...rows: unknown[]) => ({ status: 'success', data: rows })
const orders = (...rows: unknown[]) => ({ status: 'success', data: { orders: rows } })

const user = () => userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
const row = () => screen.getByRole('button', { name: /^NIFTY 25,900 CE/ })
const sheet = () => openDialog('NIFTY 25,900 CE') as HTMLElement
const inSheet = (name: string | RegExp) => within(sheet()).getByRole('button', { name })
const ticket = () => screen.queryByRole('region', { name: 'Order ticket' })

async function pass(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
  await settle()
}

async function renderDashboard(path = '/dashboard') {
  renderBook('/dashboard', <Dashboard />, ['/watchlist', path])
  await pass(1)
}

beforeEach(() => {
  fakeClock()
  vi.setSystemTime(Date.UTC(2026, 10, 17, 5, 30)) // Tue 17 Nov 2026, 11:00 in India
  frames.install()
  fakeScreen('phone')
  resetSentForTests()
  feed.reset()
  socket.clear()
  useAuthStore.setState({ apiKey: 'key' })
  useThemeStore.setState({ appMode: 'live' })
  api.getPositions.mockReset().mockResolvedValue(book(HELD))
  api.getOrders.mockReset().mockResolvedValue(orders(BOUGHT, STOP))
  api.closePosition.mockReset().mockResolvedValue({ status: 'success', orderid: 'X1' })
  api.contractOf.mockReset().mockResolvedValue({ lotSize: 65, tickSize: 0.05 })
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      const body: Record<string, unknown> = {
        '/auth/dashboard-data': { status: 'success', data: FUNDS },
        '/api/master-contract/status': { status: 'success', total_symbols: 118432 },
        '/sudarshan/session/today': { status: 'success', data: serverFacts('2026-11-17') },
      }
      return url in body
        ? { ok: true, status: 200, json: async () => body[url] }
        : { ok: false, status: 404, json: async () => ({}) }
    })
  )
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.clearAllMocks()
  useAuthStore.setState({ apiKey: null })
  useThemeStore.setState({ appMode: 'live' })
})

describe("a position's row on the dashboard opens that position's own sheet", () => {
  it('with Exit, Add, its working stop, Target, Exit part and its chart one tap away', async () => {
    await renderDashboard()
    // Nothing is read for a sheet nobody opened.
    expect(api.getOrders).not.toHaveBeenCalled()
    expect(api.contractOf).not.toHaveBeenCalled()
    await user().click(row())
    await settle()
    expect(where()).toBe(`/dashboard?row=${encodeURIComponent(ID)}`)
    expect(sheet()).toHaveTextContent('+65LONG')
    expect(inSheet(/^Exit(?! part)/)).toHaveTextContent('Sell 65 at market')
    expect(inSheet(/^Add/)).toBeEnabled()
    expect(inSheet('Modify stop')).toBeEnabled()
    expect(sheet()).toHaveTextContent('Stop: sell 65 if it falls to ₹88.00')
    expect(inSheet('Target')).toBeEnabled()
    expect(inSheet('Exit part')).toBeEnabled()
    expect(
      within(sheet()).getByRole('link', { name: `Open the chart for ${CALL} on NFO` })
    ).toHaveAttribute('href', `/chart/NFO/${CALL}`)
    expect(api.getOrders).toHaveBeenCalledTimes(1)
    // Nothing was sent by opening it.
    expect(api.closePosition).not.toHaveBeenCalled()
  })

  it('on a wide screen too, with the chart in the terminal, as its rows had it', async () => {
    fakeScreen('wide')
    await renderDashboard()
    await user().click(row())
    await settle()
    expect(inSheet('Exit part')).toBeEnabled()
    expect(
      within(sheet()).getByRole('link', { name: `Open the chart for ${CALL} on NFO` })
    ).toHaveAttribute('href', `/trading?symbol=${CALL}&exchange=NFO`)
  })

  it('Back closes the sheet, then leaves the dashboard; so does Back from a step of it', async () => {
    const tap = user()
    await renderDashboard()
    await tap.click(row())
    await settle()
    back()
    await settle()
    expect(openDialog('NIFTY 25,900 CE')).toBeNull()
    expect(where()).toBe('/dashboard')

    await tap.click(row())
    await settle()
    await tap.click(inSheet(/^Exit(?! part)/))
    await settle()
    expect(openDialog('Exit NIFTY 25,900 CE?')).not.toBeNull()
    back()
    await settle()
    expect(openDialog('Exit NIFTY 25,900 CE?')).toBeNull()
    expect(where()).toBe('/dashboard')
    back()
    await settle()
    expect(where()).toBe('/watchlist')
    expect(api.closePosition).not.toHaveBeenCalled()
  })

  it('Exit asks first, sends the page’s own exit once, and the row says it went until the book shows it', async () => {
    const tap = user()
    await renderDashboard()
    await tap.click(row())
    await settle()
    await tap.click(inSheet(/^Exit(?! part)/))
    await settle()
    const asks = openDialog('Exit NIFTY 25,900 CE?') as HTMLElement
    expect(asks).toHaveTextContent('Sells 65 (NRML) at market price to close this position.')
    expect(asks).toHaveTextContent(
      'Your stop for 65 (trigger ₹88.00) stays working. Cancel it in Orders after.'
    )
    expect(api.closePosition).not.toHaveBeenCalled()
    const reads = api.getPositions.mock.calls.length
    await tap.dblClick(within(asks).getByRole('button', { name: 'Exit' }))
    await settle()
    expect(api.closePosition.mock.calls).toEqual([[CALL, 'NFO', 'NRML']])
    expect(where()).toBe('/dashboard')
    // The dashboard reads the broker again, whose book still shows the position: held as sent.
    expect(api.getPositions.mock.calls.length).toBeGreaterThan(reads)
    expect(row()).toHaveTextContent('Exit sent')
    await tap.click(row())
    await settle()
    expect(inSheet(/^Exit(?! part)/)).toBeDisabled()
    expect(inSheet(/^Exit(?! part)/)).toHaveTextContent('Exit sent')
    // The next read shows it closed: the row goes, and the sheet over it closes itself.
    api.getPositions.mockResolvedValue(book({ ...HELD, quantity: 0, pnl: 480 }))
    await pass(45_000)
    expect(screen.queryByRole('button', { name: /^NIFTY 25,900 CE/ })).toBeNull()
    expect(api.closePosition).toHaveBeenCalledTimes(1)
  })

  it('an exit held when it is opened on the dashboard is let go by the dashboard’s own read', async () => {
    const tap = user()
    await renderDashboard()
    await tap.click(row())
    await settle()
    await tap.click(inSheet(/^Exit(?! part)/))
    await settle()
    await tap.click(
      within(openDialog('Exit NIFTY 25,900 CE?') as HTMLElement).getByRole('button', {
        name: 'Exit',
      })
    )
    await settle()
    expect(row()).toHaveTextContent('Exit sent')
    // Closed, then bought again: the hold of the first exit does not stand on the new position.
    api.getPositions.mockResolvedValue(book())
    await pass(45_000)
    api.getPositions.mockResolvedValue(book(HELD))
    await pass(45_000)
    expect(row()).not.toHaveTextContent('Exit sent')
  })

  it('Add and Target open the app’s own ticket in the position’s product; nothing is sent', async () => {
    const tap = user()
    await renderDashboard()
    await tap.click(row())
    await settle()
    await tap.click(inSheet('Target'))
    expect(ticket()).toHaveTextContent(`SELL ${CALL} NFO lot 65 product NRML LIMIT qty 65`)
    expect(ticket()).toHaveTextContent('Positions')
    back()
    await settle()
    await tap.click(row())
    await settle()
    await tap.click(inSheet(/^Add/))
    await settle()
    expect(ticket()).toHaveTextContent(`BUY ${CALL} NFO lot 65 product NRML`)
    expect(where()).toContain('act=add')
    expect(api.closePosition).not.toHaveBeenCalled()
  })

  it('reads the order book afresh each time the sheet opens, never trusting the opening before', async () => {
    const tap = user()
    await renderDashboard()
    await tap.click(row())
    await settle()
    expect(inSheet('Modify stop')).toBeEnabled()
    back()
    await settle()
    let answer: (value: unknown) => void = () => {}
    api.getOrders.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    await tap.click(row())
    await settle()
    expect(sheet()).toHaveTextContent('Reading your orders: Stop and Target wait for them.')
    expect(inSheet('Stop')).toBeDisabled()
    await act(async () => answer(orders(BOUGHT)))
    await settle()
    expect(inSheet('Stop')).toBeEnabled()
    expect(api.getOrders).toHaveBeenCalledTimes(2)
  })

  it('moves with the position’s ticks', async () => {
    await renderDashboard()
    await user().click(row())
    await settle()
    act(() => {
      feed.push(CALL, 'NFO', { ltp: 125 })
      frames.flush()
    })
    expect(sheet()).toHaveTextContent('+₹975.00')
    // The row behind the open sheet too.
    expect(
      screen.getByRole('button', { name: /^NIFTY 25,900 CE/, hidden: true })
    ).toHaveTextContent('+₹975.00')
  })

  it('stays open over a read of the book that failed, and closes when the position is gone', async () => {
    await renderDashboard()
    await user().click(row())
    await settle()
    api.getPositions.mockResolvedValue({ status: 'error', message: 'no' })
    await pass(45_000)
    expect(sheet()).toHaveTextContent('+65LONG')
    api.getPositions.mockResolvedValue(book())
    await pass(45_000)
    expect(openDialog('NIFTY 25,900 CE')).toBeNull()
    expect(where()).toBe('/dashboard')
  })

  it('a reload with the row in the address opens it once the book is read', async () => {
    await renderDashboard(`/dashboard?row=${encodeURIComponent(ID)}`)
    expect(sheet()).toHaveTextContent('+65LONG')
  })

  it('a row in the address the book does not have is taken out of it, with nothing open', async () => {
    api.getPositions.mockResolvedValue(book())
    await renderDashboard(`/dashboard?row=${encodeURIComponent(ID)}`)
    await settle()
    expect(openDialog('NIFTY 25,900 CE')).toBeNull()
    expect(where()).toBe('/dashboard')
  })

  it('in Analyze mode says its exit goes to the sandbox', async () => {
    useThemeStore.setState({ appMode: 'analyzer' })
    const tap = user()
    await renderDashboard()
    await tap.click(row())
    await settle()
    expect(inSheet(/^Exit(?! part)/)).toHaveTextContent('Sell 65 in the sandbox')
    await tap.click(inSheet(/^Exit(?! part)/))
    await settle()
    expect(openDialog('Exit NIFTY 25,900 CE?')).toHaveTextContent(
      'Analyze mode is on, so nothing goes to Upstox.'
    )
  })

  it('an exit refused by the server says why once and lets the row go', async () => {
    api.closePosition.mockResolvedValue({ status: 'error', message: 'No position to exit.' })
    const tap = user()
    await renderDashboard()
    await tap.click(row())
    await settle()
    await tap.click(inSheet(/^Exit(?! part)/))
    await settle()
    await tap.click(
      within(openDialog('Exit NIFTY 25,900 CE?') as HTMLElement).getByRole('button', {
        name: 'Exit',
      })
    )
    await settle()
    expect(vi.mocked(showToast.error).mock.calls).toEqual([['No position to exit.', 'positions']])
    expect(row()).not.toHaveTextContent('Exit sent')
  })
})
