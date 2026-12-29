/**
 * The Order book, live (M6.1): the broker's own updates change a row the
 * moment they are pushed, a re-read follows them, a re-read that trails the
 * push cannot put a filled order back to "open" (nor can a frame delivered
 * late), a page opened just after a fill shows the fill, an answer a newer read
 * has overtaken is dropped, and the LTP of working orders comes from the feed,
 * never from a timer.
 */
import { act } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Order } from '@/types/trading'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))

const getOrders = vi.fn()
const getMultiQuotes = vi.fn()
const modifyOrder = vi.fn()
vi.mock('@/api/trading', () => ({
  tradingApi: {
    getOrders: (...args: unknown[]) => getOrders(...args),
    getMultiQuotes: (...args: unknown[]) => getMultiQuotes(...args),
    getQuotes: vi.fn().mockResolvedValue({ status: 'success', data: {} }),
    getDepth: vi.fn().mockResolvedValue({ status: 'success', data: { bids: [], asks: [] } }),
    cancelOrder: vi.fn(),
    cancelAllOrders: vi.fn(),
    modifyOrder: (...args: unknown[]) => modifyOrder(...args),
  },
}))
vi.mock('@/components/trading/GttTab', () => ({ default: () => null }))
vi.mock('@/stores/authStore', () => ({
  useAuthStore: () => ({ apiKey: 'test-api-key', user: { broker: 'upstox' } }),
}))
vi.mock('@/stores/themeStore', () => ({
  onModeChange: () => () => {},
  useThemeStore: (pick: (state: { appMode: string }) => unknown) => pick({ appMode: 'live' }),
}))
vi.mock('@/hooks/useSupportedExchanges', () => ({
  useSupportedExchanges: () => ({ isCrypto: false }),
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

import { notePushedFrame, resetOrderMemoryForTests } from '@/sudarshan/books/orderFold'
import { noteModifyPushed, resetSentForTests } from '@/sudarshan/books/sent'
import { feed } from '@/test/marketDataHarness'
import { fakeScreen } from '@/test/screenWidth'
import { fireEvent, render, screen, within } from '@/test/test-utils'
import OrderBook from './OrderBook'

const CALL = 'NIFTY28OCT2525900CE'

const OPEN: Order = {
  symbol: CALL,
  exchange: 'NFO',
  action: 'BUY',
  quantity: 65,
  price: 120,
  trigger_price: 0,
  pricetype: 'LIMIT',
  product: 'NRML',
  orderid: '251020000598204',
  order_status: 'open',
  timestamp: '20-Oct-2026 10:15:02',
}

const STATS = {
  total_buy_orders: 1,
  total_sell_orders: 0,
  total_completed_orders: 0,
  total_open_orders: 1,
  total_rejected_orders: 0,
}

function book(...orders: Order[]) {
  return { status: 'success', data: { orders, statistics: STATS } }
}

async function pass(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

function statusOf(orderid: string) {
  const row = screen.getByText(orderid).closest('tr') as HTMLElement
  return within(row)
}

beforeEach(() => {
  vi.useFakeTimers()
  feed.reset()
  socket.clear()
  resetOrderMemoryForTests()
  resetSentForTests()
  modifyOrder.mockReset().mockResolvedValue({ status: 'success' })
  getOrders.mockReset().mockResolvedValue(book(OPEN))
  getMultiQuotes.mockReset().mockResolvedValue({ status: 'success', results: [] })
})

afterEach(() => {
  vi.useRealTimers()
})

describe('Order book, live', () => {
  it("re-reads the book when the broker pushes an order's update", async () => {
    render(<OrderBook />)
    await pass(0)
    expect(getOrders).toHaveBeenCalledTimes(1)

    act(() =>
      socket.fire('order_update', { mode: 'live', orderid: OPEN.orderid, order_status: 'open' })
    )
    await pass(500)
    expect(getOrders).toHaveBeenCalledTimes(2)
  })

  it('changes the row on the push, and a re-read that still says open cannot put it back', async () => {
    render(<OrderBook />)
    await pass(0)
    expect(statusOf(OPEN.orderid).getByText('open')).toBeInTheDocument()

    const complete = {
      mode: 'live',
      orderid: OPEN.orderid,
      order_status: 'complete',
      filled_quantity: 65,
    }
    // The shell's alert listener remembers it app-wide; the page folds it into its row.
    act(() => {
      notePushedFrame(complete)
      socket.fire('order_update', complete)
    })
    expect(statusOf(OPEN.orderid).getByText('complete')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: `Cancel order ${OPEN.orderid}` })).toBeNull()

    // Upstox's REST book trails its push by a second or two.
    await pass(1_000)
    expect(getOrders).toHaveBeenCalledTimes(2)
    expect(statusOf(OPEN.orderid).getByText('complete')).toBeInTheDocument()

    // A frame delivered late does not undo the fill either.
    act(() =>
      socket.fire('order_update', { mode: 'live', orderid: OPEN.orderid, order_status: 'open' })
    )
    expect(statusOf(OPEN.orderid).getByText('complete')).toBeInTheDocument()
  })

  it('shows the fill on a page opened just after it, and reads again once the broker has caught up', async () => {
    notePushedFrame({ mode: 'live', orderid: OPEN.orderid, order_status: 'complete' })
    await pass(1_000)
    render(<OrderBook />)
    await pass(0)
    // Its first read still says open; the push says complete.
    expect(statusOf(OPEN.orderid).getByText('complete')).toBeInTheDocument()

    getOrders.mockResolvedValue(book({ ...OPEN, order_status: 'complete' }))
    await pass(2_000)
    expect(getOrders).toHaveBeenCalledTimes(2)
    expect(statusOf(OPEN.orderid).getByText('complete')).toBeInTheDocument()
  })

  it('keeps Cancel and Modify for a status the book does not use, such as "not cancelled"', async () => {
    render(<OrderBook />)
    await pass(0)
    act(() =>
      socket.fire('order_update', {
        mode: 'live',
        orderid: OPEN.orderid,
        order_status: 'not cancelled',
      })
    )
    expect(screen.getByRole('button', { name: `Cancel order ${OPEN.orderid}` })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: `Modify order for ${CALL}` })).toBeInTheDocument()
  })

  it('drops an answer a newer read has overtaken', async () => {
    let answerFirst: (value: unknown) => void = () => {}
    getOrders.mockReset()
    getOrders.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          answerFirst = resolve
        })
    )
    getOrders.mockResolvedValue(book({ ...OPEN, order_status: 'complete' }))
    render(<OrderBook />)
    await pass(0)

    // A newer read, after a fill, answers first.
    act(() => socket.fire('order_event', {}))
    await pass(500)
    expect(getOrders).toHaveBeenCalledTimes(2)
    // The first, older answer arrives late: it must not replace the newer book.
    await act(async () => answerFirst(book(OPEN)))
    expect(statusOf(OPEN.orderid).getByText('complete')).toBeInTheDocument()
  })

  it('moves the LTP of a working order with the feed and asks REST for prices only once', async () => {
    render(<OrderBook />)
    await pass(0)
    expect(getMultiQuotes).toHaveBeenCalledTimes(1)

    act(() => feed.push(CALL, 'NFO', { ltp: 121.5 }))
    expect(screen.getAllByText('₹121.50').length).toBeGreaterThan(0)
    await pass(5 * 60_000)
    expect(getMultiQuotes).toHaveBeenCalledTimes(1)
  })
})

// SUDARSHAN M4.15, M6.9: on a phone an order's card opens a sheet whose Chart
// opens the phone chart; a wide screen keeps upstream's link into the terminal.
describe('Order book chart link', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it("opens the phone chart from an order's sheet on a phone, the terminal on a wide screen", async () => {
    const screenNow = fakeScreen('phone')
    render(<OrderBook />)
    await pass(0)
    act(() => screen.getByRole('button', { name: /NIFTY 25,900 CE/ }).click())
    expect(screen.getByRole('link', { name: `Open the chart for ${CALL} on NFO` })).toHaveAttribute(
      'href',
      `/chart/NFO/${CALL}`
    )

    act(() => screenNow.turn('wide'))
    expect(screen.getByRole('link', { name: `Open chart for ${CALL} on NFO` })).toHaveAttribute(
      'href',
      `/trading?symbol=${CALL}&exchange=NFO`
    )
  })
})

// SUDARSHAN v0.25.0: the wide Modify Order dialog keeps the hold on a second change that the
// phone's Modify sheet keeps (books/sent.ts, kind 'modify'); what it sends is unchanged.
describe('Order book, wide: one change of an order at a time', () => {
  const WAIT =
    'A change for this order is on its way: no answer yet. Wait for it before changing the order again.'
  const pencil = () => screen.getByRole('button', { name: `Modify order for ${CALL}` })
  const dialog = () => screen.getByRole('dialog')
  const send = () => within(dialog()).getByRole('button', { name: 'Modify Order' })
  const BODY = {
    symbol: CALL,
    exchange: 'NFO',
    action: 'BUY',
    product: 'NRML',
    pricetype: 'LIMIT',
    quantity: 65,
    price: 120,
  }

  it('sends no change with an emptied quantity or price (E35)', async () => {
    render(<OrderBook />)
    await pass(0)
    act(() => pencil().click())
    for (const [label, kept] of [
      ['Quantity', 65],
      ['Price', 120],
    ] as const) {
      const box = within(dialog()).getByLabelText(label)
      expect(send()).toBeEnabled()
      fireEvent.change(box, { target: { value: '' } })
      expect(send(), label).toBeDisabled()
      fireEvent.change(box, { target: { value: String(kept) } })
    }
    expect(modifyOrder).not.toHaveBeenCalled()
    act(() => within(dialog()).getByRole('button', { name: 'Cancel' }).click())
  })

  it('sends one change however Modify Order is pressed, with the body it always sent', async () => {
    let answer: (value: unknown) => void = () => {}
    modifyOrder.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    render(<OrderBook />)
    await pass(0)
    act(() => pencil().click())
    act(() => send().click())
    act(() => send().click())
    act(() => send().click())
    expect(modifyOrder).toHaveBeenCalledTimes(1)
    expect(modifyOrder).toHaveBeenCalledWith(OPEN.orderid, BODY)
    // While it has no answer the dialog says so and its button waits.
    expect(dialog()).toHaveTextContent(WAIT)
    expect(send()).toBeDisabled()

    // Closed and opened again with no answer yet: still one change, and the row's Modify waits.
    act(() => within(dialog()).getByRole('button', { name: 'Cancel' }).click())
    expect(pencil()).toBeDisabled()
    expect(statusOf(OPEN.orderid).getByText(WAIT)).toBeInTheDocument()
    expect(modifyOrder).toHaveBeenCalledTimes(1)

    // Accepted: held as sent until the book read after it shows the change.
    getOrders.mockResolvedValue(book({ ...OPEN, price: 121 }))
    await act(async () => answer({ status: 'success' }))
    expect(pencil()).toBeDisabled()
    await pass(3_000)
    expect(pencil()).toBeEnabled()
    expect(modifyOrder).toHaveBeenCalledTimes(1)
  })

  it('lets go at once when the change is refused, and the next press sends the same body', async () => {
    modifyOrder.mockResolvedValueOnce({ status: 'error', message: 'Price out of range' })
    render(<OrderBook />)
    await pass(0)
    act(() => pencil().click())
    act(() => send().click())
    await pass(0)
    expect(send()).toBeEnabled()
    expect(dialog()).not.toHaveTextContent('A change for this order')
    act(() => send().click())
    await pass(0)
    expect(modifyOrder).toHaveBeenCalledTimes(2)
    expect(modifyOrder.mock.calls[1]).toEqual([OPEN.orderid, BODY])
    expect(modifyOrder.mock.calls[0]).toEqual([OPEN.orderid, BODY])
  })

  // v0.26.0 (F4): the holds are this tab's own; the server's push that a change went holds it too.
  it('waits for a change made on the phone, then fills the boxes not typed in and says so', async () => {
    modifyOrder.mockResolvedValue({ status: 'success' })
    render(<OrderBook />)
    await pass(0)
    act(() => pencil().click())
    const box = (name: string) => within(dialog()).getByLabelText(name)
    fireEvent.change(box('Quantity'), { target: { value: '130' } })
    act(() => noteModifyPushed(false, OPEN.orderid))
    expect(dialog()).toHaveTextContent('Just changed from another tab, device or strategy')
    expect(send()).toBeDisabled()

    getOrders.mockResolvedValue(book({ ...OPEN, price: 121 }))
    act(() => socket.fire('modify_order_event', { orderid: OPEN.orderid }))
    await pass(500)
    expect(dialog()).toHaveTextContent(
      'This order changed while this was open. It is now 65 at 121.00. Check the boxes before you send.'
    )
    expect(box('Price')).toHaveValue(121)
    modifyOrder.mockReturnValue(new Promise(() => {}))
    act(() => send().click())
    // The phone's price goes with this edit, not the one the form opened with.
    expect(modifyOrder).toHaveBeenCalledWith(OPEN.orderid, { ...BODY, quantity: 130, price: 121 })
    // And this change is held by its own figures: a book read that still shows the phone's
    // change alone does not let it go.
    act(() => socket.fire('order_update', { orderid: OPEN.orderid }))
    await pass(500)
    expect(dialog()).toHaveTextContent(WAIT)
    expect(send()).toBeDisabled()
    expect(modifyOrder).toHaveBeenCalledTimes(1)
  })

  // v0.26.0: a first change's late answer closed whatever Modify form was open by then.
  it('closes only the form a late answer came from', async () => {
    let answer: (value: unknown) => void = () => {}
    modifyOrder.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    const PUT = { ...OPEN, symbol: CALL.replace(/CE$/, 'PE'), orderid: `${OPEN.orderid}9` }
    getOrders.mockResolvedValue(book(OPEN, PUT))
    render(<OrderBook />)
    await pass(0)
    act(() => pencil().click())
    act(() => send().click())
    act(() => within(dialog()).getByRole('button', { name: 'Cancel' }).click())
    act(() => screen.getByRole('button', { name: `Modify order for ${PUT.symbol}` }).click())
    expect(dialog()).toHaveTextContent(PUT.symbol)
    await act(async () => answer({ status: 'success' }))
    await pass(500)
    expect(dialog()).toHaveTextContent(PUT.symbol)
  })

  it('ends the hold when the broker pushes a final status for the order', async () => {
    modifyOrder.mockReturnValue(new Promise(() => {}))
    render(<OrderBook />)
    await pass(0)
    act(() => pencil().click())
    act(() => send().click())
    act(() => within(dialog()).getByRole('button', { name: 'Cancel' }).click())
    expect(statusOf(OPEN.orderid).getByText(WAIT)).toBeInTheDocument()
    const complete = { mode: 'live', orderid: OPEN.orderid, order_status: 'complete' }
    act(() => {
      notePushedFrame(complete)
      socket.fire('order_update', complete)
    })
    expect(statusOf(OPEN.orderid).queryByText(WAIT)).toBeNull()
  })
})
