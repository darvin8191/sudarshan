/**
 * What the scalping terminal sends and says (SUDARSHAN v0.28.0, M6.9): in Semi-Auto its Buy, its
 * Close and its Close all wait for approval in the Action Center, and it said nothing at all; a Buy
 * that waited had its stop set, for a position that was not there. And a book it could not read is
 * said (M1.11), where it drew "No positions or trades today" over an open position.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
vi.mock('@/components/scalping/ScalpChart', () => ({ ScalpChart: () => null }))
vi.mock('@/components/scalping/SetSLDialog', () => ({ SetSLDialog: () => null }))

const { CALL, api } = vi.hoisted(() => {
  const CALL = 'NIFTY29DEC2625900CE'
  const leg = (symbol: string) => ({ symbol, label: 'ATM', lotsize: 65, tick_size: 0.05 })
  const none = async () => ({ status: 'success', data: [] as unknown[] })
  return {
    CALL,
    api: {
      search: none,
      getAllUnderlyings: none,
      getExpiry: async () => ({ status: 'success', data: ['29DEC26'] }),
      getStrikes: async () => ({
        status: 'success',
        fo_exchange: 'NFO',
        atm_strike: 25900,
        chain: [{ strike: 25900, ce: leg(CALL), pe: leg('NIFTY29DEC2625900PE') }],
      }),
      futures: none,
      getTracked: vi.fn(),
      getSLStates:
        vi.fn<() => Promise<{ status: string; data: unknown[]; closes_wait?: unknown }>>(none),
      saveSL: vi.fn<() => Promise<{ status: string; closes_wait?: string }>>(none),
      deleteSL: vi.fn(none),
      placeOrder: vi.fn(),
      closeAll: vi.fn(),
      cancelAll: vi.fn(),
      closeLeg: vi.fn(),
    },
  }
})
vi.mock('@/api/scalping', () => ({ scalpingApi: api }))
const books = vi.hoisted(() => ({
  getPositions: vi.fn(),
  getOrders: vi.fn(),
  getTrades: vi.fn(),
  getMultiQuotes: async () => ({ status: 'success', results: [] }),
}))
vi.mock('@/api/trading', () => ({ tradingApi: books }))
const toasts = vi.hoisted(() => ({
  success: vi.fn(),
  warning: vi.fn(),
  error: vi.fn(),
  info: vi.fn(),
}))
vi.mock('@/utils/toast', () => ({ showToast: toasts }))
vi.mock('@/stores/authStore', () => ({
  useAuthStore: (pick?: (state: { apiKey: string }) => unknown) =>
    pick ? pick({ apiKey: 'test-api-key' }) : { apiKey: 'test-api-key' },
}))
const theme = vi.hoisted(() => ({ appMode: 'live', setAppMode: vi.fn() }))
vi.mock('@/stores/themeStore', () => ({
  useThemeStore: Object.assign((pick: (state: typeof theme) => unknown) => pick(theme), {
    getState: () => theme,
  }),
}))
vi.mock('@/hooks/useMarketStatus', () => ({
  useMarketStatus: () => ({
    isMarketOpen: () => true,
    isAnyMarketOpen: () => true,
    isLoading: false,
    error: null,
  }),
}))
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket: null }),
}))

import { STOP_WAITS, WAITS } from '@/sudarshan/books/approvalWords'
import { forgetTurnForTests, inThisMode } from '@/sudarshan/books/namedMode'
import { asThrown } from '@/sudarshan/books/sendOutcome'
import { feed } from '@/test/marketDataHarness'
import { render } from '@/test/test-utils'
import Scalping from './Scalping'

const KEPT = {
  status: 'success',
  message: 'Order queued for approval in Action Center',
  mode: 'semi_auto',
  pending_order_id: 7,
}

/** Every book answers: 65 held, nothing ordered or traded. */
function allRead() {
  const contract = { symbol: CALL, exchange: 'NFO', product: 'MIS' }
  const held = { ...contract, quantity: 65, average_price: 100, ltp: 101, pnl: 65 }
  const answers = (data: unknown) => ({ status: 'success', data })
  api.getTracked.mockReset().mockResolvedValue(answers([contract]))
  books.getPositions.mockReset().mockResolvedValue(answers([held]))
  books.getOrders.mockReset().mockResolvedValue(answers({ orders: [], statistics: {} }))
  books.getTrades.mockReset().mockResolvedValue(answers([]))
}

async function pass(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}
const key = async (name: string) => {
  await act(async () => {
    document.body.dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true }))
  })
  await pass()
}

async function terminal() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <Scalping />
    </QueryClientProvider>
  )
  for (let step = 0; step < 6; step++) await pass()
  act(() => feed.push(CALL, 'NFO', { ltp: 101 }))
  await pass(50)
  // A stop of 5 points on every entry, as he set it.
  fireEvent.click(screen.getAllByRole('checkbox')[0])
  fireEvent.change(screen.getAllByRole('spinbutton')[0], { target: { value: '5' } })
}

beforeEach(() => {
  vi.useFakeTimers()
  localStorage.clear()
  localStorage.setItem('scalping.armed', '1') // One-Click on,
  localStorage.setItem('scalping.armed.in', 'live') // as it was turned on in Live (E55)
  feed.reset()
  allRead()
  theme.appMode = 'live'
  for (const each of [api.placeOrder, api.closeAll, api.cancelAll, api.closeLeg, api.saveSL]) {
    each.mockClear()
  }
  for (const each of [...Object.values(toasts), theme.setAppMode]) each.mockClear()
  api.getSLStates.mockReset().mockResolvedValue({ status: 'success', data: [] })
  api.saveSL.mockReset().mockResolvedValue({ status: 'success' })
})
afterEach(() => vi.useRealTimers())

const said = () => toasts.warning.mock.calls.map(([text]) => text)

describe('in Semi-Auto the terminal says that its order waits', () => {
  it('a Buy: and no stop is set for a position that is not there', async () => {
    api.placeOrder.mockResolvedValue(KEPT)
    await terminal()
    await key('ArrowUp')
    expect(api.placeOrder).toHaveBeenCalledTimes(1)
    expect(said()).toEqual([WAITS.orderNoStop])
    expect(api.saveSL).not.toHaveBeenCalled()
    expect(toasts.success).not.toHaveBeenCalled()
  })

  it.each([
    ['closes', WAITS.close],
    ['not_compared', WAITS.notCompared],
  ])('a Sell of what is held says what its approval will do: %s', async (found, words) => {
    api.placeOrder.mockResolvedValue({ ...KEPT, [found]: true })
    await terminal()
    await key('ArrowDown')
    expect(api.placeOrder.mock.calls[0][0]).toMatchObject({ action: 'SELL' })
    expect(said()).toEqual([words])
    expect(api.saveSL).not.toHaveBeenCalled()
  })

  it('a Buy that went keeps its stop, as before', async () => {
    api.placeOrder.mockResolvedValue({ status: 'success', orderid: 'L1' })
    await terminal()
    await key('ArrowUp')
    expect(api.saveSL).toHaveBeenCalledTimes(1)
    expect(said()).toEqual([])
  })

  it('Close all, and Close of one row', async () => {
    api.closeAll.mockResolvedValue({ ...KEPT, results: [{ symbol: CALL, status: 'waiting' }] })
    api.closeLeg.mockResolvedValue(KEPT)
    await terminal()
    await key('F6')
    expect(said()).toEqual([WAITS.closes])
    fireEvent.click(screen.getAllByRole('button', { name: /^Close/ }).at(-1) as HTMLElement)
    await pass()
    expect(api.closeLeg).toHaveBeenCalledTimes(1)
    // It says that it may: the server refuses an exit of the app's that would only wait (api/scalping).
    expect(api.closeLeg.mock.calls[0][0]).toMatchObject({ symbol: CALL, may_wait: true })
    expect(said()).toEqual([WAITS.closes, WAITS.close])
  })
})

/** M6.9, v0.29.0: the server's watch never acts on a position of the other side, so the stop for every
 * entry must not take the place of the one that looks after what an order leaves. */
describe('a Sell of one lot of two leaves the stop to the lot that is left', () => {
  const LEG = { symbol: CALL, exchange: 'NFO', product: 'NRML' } // the page's own product
  const STOP = { ...LEG, side: 'BUY', current_sl: 95 }
  const press = async (name: string) => {
    await key(name)
    await pass(200) // past the pause between two orders
  }
  const setFor = () => api.saveSL.mock.calls.map(([stop]) => (stop as { side: string }).side)

  beforeEach(() => {
    api.getSLStates.mockResolvedValue({ status: 'success', data: [STOP] })
    api.placeOrder.mockResolvedValue({ status: 'success', orderid: 'L1' })
    const held = { ...LEG, quantity: 130, average_price: 100, ltp: 101 }
    books.getPositions.mockResolvedValue({ status: 'success', data: [held] })
    api.getTracked.mockResolvedValue({ status: 'success', data: [LEG] })
  })

  it('and the order after the last lot sets its own, though the book is late', async () => {
    await terminal()
    await press('ArrowDown')
    expect(setFor()).toEqual([])
    await press('ArrowDown') // the second lot: nothing is left
    await press('ArrowDown') // a short is opened
    expect(api.placeOrder).toHaveBeenCalledTimes(3)
    expect(setFor()).toEqual(['SELL', 'SELL'])
  })

  it.each([
    ['its Close', () => fireEvent.click(screen.getAllByRole('button', { name: /^Close/ }).at(-1)!)],
    ['Close all', () => key('F6')],
  ])('after %s a Sell opens a short, which gets its stop', async (_what, close) => {
    api.closeLeg.mockResolvedValue({ status: 'success', orderid: 'L2' })
    api.closeAll.mockResolvedValue({ status: 'success' })
    await terminal()
    await close()
    await pass(200)
    await press('ArrowDown')
    expect(setFor()).toEqual(['SELL'])
  })

  it.each([
    ['an entry that adds', 'ArrowUp', [STOP], ['BUY']],
    ['no stop is set', 'ArrowDown', [], ['SELL']],
  ])('as before: %s', async (_what, name, data, sides) => {
    api.getSLStates.mockResolvedValue({ status: 'success', data })
    await terminal()
    await press(name)
    expect(setFor()).toEqual(sides)
  })
})

/** M6.9, v0.29.0: the server says with the stops whether the close of one would wait. */
describe('beside its stops the terminal says that a close waits', () => {
  const STOP = { symbol: CALL, exchange: 'NFO', product: 'MIS', side: 'BUY', current_sl: 95 }
  const waits = () =>
    screen.queryAllByText(/its close waits for your approval|could not read whether/)

  it.each([
    ['semi_auto', STOP_WAITS.semi_auto],
    ['mode_unread', STOP_WAITS.mode_unread],
  ])('%s: above the positions, once', async (closes_wait, words) => {
    api.getSLStates.mockResolvedValue({ status: 'success', data: [STOP], closes_wait })
    await terminal()
    expect(waits().map((each) => each.textContent)).toEqual([words])
  })

  it('under the stop for every entry while none is set; and nothing before one is', async () => {
    api.getSLStates.mockResolvedValue({ status: 'success', data: [], closes_wait: 'semi_auto' })
    await terminal() // switches the stop for every entry on
    expect(waits()).toHaveLength(1)
    fireEvent.click(screen.getAllByRole('checkbox')[0])
    expect(waits()).toHaveLength(0)
  })

  it.each([
    undefined,
    'yes',
    true,
  ])('nothing while a close goes at once (%s)', async (closes_wait) => {
    api.getSLStates.mockResolvedValue({ status: 'success', data: [STOP], closes_wait })
    await terminal()
    expect(waits()).toHaveLength(0)
  })

  it('Semi-Auto switched on elsewhere is said with the next stop that is set', async () => {
    api.getSLStates.mockResolvedValue({ status: 'success', data: [] })
    api.placeOrder.mockResolvedValue({ status: 'success', orderid: 'L1' })
    api.saveSL.mockResolvedValue({ status: 'success', closes_wait: 'semi_auto' })
    await terminal()
    expect(waits()).toHaveLength(0)
    await key('ArrowUp')
    expect(waits()).toHaveLength(1)
  })
})

it('One-Click pressed twice around a switch to Live: the second press only says why (D22)', async () => {
  const message = 'The app was switched to Live meanwhile. Nothing was sent.'
  const data = { status: 'error', message, mode_changed: true, platform_mode: 'live' }
  const sent = vi.fn(async () => {
    throw asThrown(message, { status: 412, data })
  })
  api.placeOrder.mockImplementation(() => inThisMode(sent)) // as `api/scalping.ts` sends it
  theme.appMode = 'analyzer'
  await terminal()
  await key('ArrowUp')
  expect(theme.setAppMode).toHaveBeenCalledWith('live')
  theme.appMode = 'live'
  await pass(200)
  await key('ArrowUp')
  expect(sent).toHaveBeenCalledTimes(1)
  expect(toasts.error.mock.calls.map(([text]) => text)).toEqual([message, message])
  forgetTurnForTests()
})

it('One-Click left on from practice sends nothing in Live (E55)', async () => {
  localStorage.setItem('scalping.armed.in', 'analyzer')
  await terminal()
  await key('ArrowUp')
  expect(api.placeOrder).not.toHaveBeenCalled()
  expect(toasts.error).toHaveBeenCalledWith('One-Click is off. Turn it on to trade.', 'orders')
})

describe('a book the terminal could not read (M1.11)', () => {
  const HELD = /^Your positions could not be read just now\. Any you hold are still open/
  const down = async () => {
    throw new Error('Network Error')
  }

  it.each([
    ['positions did not come', () => books.getPositions.mockImplementation(down)],
    [
      'the server could not read the positions',
      () => books.getPositions.mockResolvedValue({ status: 'error', message: 'x' }),
    ],
    ['the list of what it traded did not come', () => api.getTracked.mockImplementation(down)],
  ])('%s: it says so, with no total, and Try again reads it', async (_what, fails) => {
    fails()
    await terminal()
    expect(screen.getByText(HELD)).toBeInTheDocument()
    expect(screen.queryByText('No positions or trades today')).toBeNull()
    expect(screen.queryByText('0.00')).toBeNull()
    allRead()
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await pass(50)
    expect(screen.queryByText(HELD)).toBeNull()
    expect(screen.getAllByText(CALL).length).toBeGreaterThan(0)
  })

  it('while it is read again it never says that there are none', async () => {
    books.getPositions.mockImplementation(down)
    await terminal()
    books.getPositions.mockImplementation(() => new Promise(() => {}))
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await pass(50)
    expect(screen.getByRole('button', { name: 'Reading...' })).toBeDisabled()
    expect(screen.queryByText('No positions or trades today')).toBeNull()
  })

  it('no trades: an open position keeps its row and its Close; none held is not said', async () => {
    books.getTrades.mockImplementation(down)
    await terminal()
    expect(screen.queryByText(HELD)).toBeNull()
    expect(screen.getAllByRole('button', { name: /^Close/ }).length).toBeGreaterThan(0)
  })

  it('Orders and Trades say it too, each its own', async () => {
    books.getOrders.mockImplementation(down)
    books.getTrades.mockImplementation(down)
    await terminal()
    const said = {
      Orders: 'Your orders could not be read just now. Try again in a moment.',
      Trades: 'Your trades could not be read just now. Try again in a moment.',
    }
    for (const [name, sentence] of Object.entries(said)) {
      fireEvent.mouseDown(screen.getByRole('tab', { name }), { button: 0 })
      await pass()
      expect(screen.getByText(sentence)).toBeInTheDocument()
    }
  })

  it('a later read that fails leaves the rows, as before', async () => {
    await terminal()
    books.getPositions.mockImplementation(down)
    await key('F6') // any press that reads the books again
    await pass(3_000)
    expect(books.getPositions.mock.calls.length).toBeGreaterThan(1)
    expect(screen.queryByText(HELD)).toBeNull()
    expect(screen.getAllByText(CALL).length).toBeGreaterThan(0)
  })
})

it('its share quantity can be emptied, so 1 becomes 25 and not 125, and empty it buys nothing (E35)', async () => {
  await terminal()
  fireEvent.keyDown(screen.getAllByRole('combobox')[0], { key: 'ArrowDown' })
  fireEvent.click(screen.getByRole('option', { name: 'NSE' }))
  await pass()
  const shares = screen
    .getAllByRole<HTMLInputElement>('spinbutton')
    .filter((each) => each.value === '1')
  expect(shares).toHaveLength(1)
  for (const text of ['', '2', '25']) {
    fireEvent.change(shares[0], { target: { value: text } })
    expect(shares[0].value).toBe(text)
  }
  fireEvent.blur(shares[0])
  expect(shares[0]).toHaveValue(25)

  // With a share chosen and One-Click on: the empty box is no size, and the key says so.
  const found = [{ symbol: 'SBIN', exchange: 'NSE', lotsize: 1 }]
  const search = vi.spyOn(api, 'search').mockResolvedValue({ status: 'success', data: found })
  api.placeOrder.mockResolvedValue({ status: 'success', orderid: '1' })
  fireEvent.change(screen.getByPlaceholderText(/search/i), { target: { value: 'SBI' } })
  await pass(500)
  fireEvent.mouseDown(screen.getByText('SBIN'))
  fireEvent.click(screen.getByText('SBIN'))
  fireEvent.change(shares[0], { target: { value: '' } })
  fireEvent.blur(shares[0])
  expect(shares[0].value).toBe('')
  await key('ArrowUp')
  expect(api.placeOrder).not.toHaveBeenCalled()
  expect(toasts.error).toHaveBeenLastCalledWith(
    'Nothing was sent: the quantity box is empty. Type a quantity.',
    'orders'
  )
  fireEvent.change(shares[0], { target: { value: '25' } })
  await pass(200)
  await key('ArrowUp')
  expect(api.placeOrder).toHaveBeenCalledTimes(1)
  expect(api.placeOrder.mock.calls[0][0]).toMatchObject({ symbol: 'SBIN', quantity: 25 })
  search.mockRestore()
})
