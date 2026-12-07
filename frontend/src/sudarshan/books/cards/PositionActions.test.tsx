/**
 * M5.20 N9.3: the position's three actions through the real order ticket. Stop opens the ticket
 * the rule gives and Place sends exactly that; the ticket takes no tap in its first half second;
 * and the distance of a stop that was placed is where the next one starts.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { tradingApi } from '@/api/trading'
import { coverOfBooks } from '@/sudarshan/books/coverBooks'
import vectors from '@/sudarshan/books/positionOrders.vectors.json'
import { NO_ANSWER_HOLD_MS, resetSentForTests, SENT_HOLD_MS } from '@/sudarshan/books/sent'
import { OPEN_GUARD } from '@/sudarshan/watchlist/openGuard'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@/test/test-utils'
import type { Order, Position } from '@/types/trading'
import { showToast } from '@/utils/toast'
import {
  coverWords,
  DISTANCE_KEY,
  PositionActions,
  type PositionCover,
  rememberedDistance,
} from './PositionActions'

vi.mock('@/sudarshan/watchlist/api', () => ({
  contractOf: async () => ({ lotSize: 65, tickSize: 0.05 }),
}))
vi.mock('@/api/trading', async () => {
  const actual = await vi.importActual<typeof import('@/api/trading')>('@/api/trading')
  return { ...actual, tradingApi: { ...actual.tradingApi, placeOrder: vi.fn() } }
})
vi.mock('@/utils/toast', () => ({ showToast: { error: vi.fn(), success: vi.fn() } }))
vi.mock('@/stores/authStore', () => ({ useAuthStore: () => ({ apiKey: 'test-api-key' }) }))
vi.mock('@/hooks/useLiveQuote', () => ({
  useLiveQuote: () => ({
    data: { ltp: 118, close: 112, change: 6, changePercent: 5.36, depth: undefined },
    isLive: false,
    isConnected: false,
    isLoading: false,
    isPaused: false,
    isFallbackMode: false,
    dataSource: 'none',
    refresh: async () => {},
  }),
}))

const placeOrder = vi.mocked(tradingApi.placeOrder)
const vector = vectors.cases[0]
const position = { ...vector.position, ltp: 118, pnl: 520, pnlpercent: 7.27 } as Position
const short = { ...vectors.cases[1].position, ltp: 118, pnl: -520, pnlpercent: -7.27 } as Position

const stopOrder = (over: Partial<Order> = {}): Order => ({
  symbol: position.symbol,
  exchange: 'NFO',
  action: 'SELL',
  quantity: 65,
  price: 98,
  trigger_price: 99,
  pricetype: 'SL',
  product: 'MIS',
  orderid: 'ORD-9',
  order_status: 'trigger pending',
  timestamp: '2026-12-07 09:21:00',
  ...over,
})

function coverOf(held: Position, orders: Order[] = [], state: PositionCover['state'] = 'ready') {
  return {
    orders: { rows: orders, at: 1, failed: false, refresh: async () => {} },
    state,
    byInstrument: coverOfBooks([held], orders),
  } satisfies PositionCover
}

function show(held: Position, cover = coverOf(held)) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const tree = (with_: PositionCover) => (
    <QueryClientProvider client={client}>
      <PositionActions
        position={held}
        ltp={118}
        apiKey="test-api-key"
        sandbox={false}
        cover={with_}
        exitHeld={false}
      />
    </QueryClientProvider>
  )
  const view = render(tree(cover))
  return { rerender: (next: PositionCover) => view.rerender(tree(next)) }
}

beforeEach(() => {
  resetSentForTests()
  localStorage.clear()
  placeOrder.mockReset()
  placeOrder.mockResolvedValue({ status: 'success', orderid: 'ORD-9' } as never)
})

afterEach(() => {
  OPEN_GUARD.ms = 0
  cleanup()
})

describe('Stop, Target and Exit part through the real ticket', () => {
  it('sends nothing until Place, then the request the rule gave, once', async () => {
    show(position)
    const stop = await screen.findByRole('button', { name: 'Stop' })
    await waitFor(() => expect(stop).toBeEnabled())
    fireEvent.click(stop)
    const ticket = await screen.findByRole('dialog', { name: /^Place Order/ })
    expect(within(ticket).getByTestId('ticket-outcome')).toHaveTextContent(
      'At ₹88.00 this closes 65 for about ₹1,430 less than you paid.'
    )
    expect(placeOrder).not.toHaveBeenCalled()
    const place = within(ticket).getByRole('button', { name: 'Place SELL Order' })
    fireEvent.click(place)
    fireEvent.click(place)
    await waitFor(() => expect(placeOrder).toHaveBeenCalledTimes(1))
    expect(placeOrder.mock.calls[0][0]).toEqual({
      apikey: 'test-api-key',
      strategy: 'Positions',
      ...vector.sends,
    })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(placeOrder).toHaveBeenCalledTimes(1)
  })

  it("opens a short's stop as a BUY with its limit above its trigger", async () => {
    show(short)
    const stop = await screen.findByRole('button', { name: 'Stop' })
    await waitFor(() => expect(stop).toBeEnabled())
    fireEvent.click(stop)
    const ticket = await screen.findByRole('dialog', { name: /^Place Order/ })
    expect(within(ticket).getByRole('spinbutton', { name: 'Trigger Price' })).toHaveValue(132)
    expect(within(ticket).getByRole('spinbutton', { name: 'Price', exact: true })).toHaveValue(
      133.35
    )
    expect(within(ticket).getByTestId('ticket-outcome')).toHaveTextContent(
      'for about ₹1,430 more than you received'
    )
  })

  it('takes no tap for half a second after the ticket opens: a double tap places nothing', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      OPEN_GUARD.ms = 500
      show(position)
      const stop = await screen.findByRole('button', { name: 'Stop' })
      await waitFor(() => expect(stop).toBeEnabled())
      fireEvent.click(stop)
      const ticket = await screen.findByRole('dialog', { name: /^Place Order/ })
      const place = within(ticket).getByRole('button', { name: 'Place SELL Order' })
      // The second tap of the double tap lands where Place now is.
      fireEvent.pointerDown(place)
      fireEvent.click(place)
      await act(async () => {
        await vi.advanceTimersByTimeAsync(100)
      })
      expect(placeOrder).not.toHaveBeenCalled()
      await act(async () => {
        await vi.advanceTimersByTimeAsync(600)
      })
      fireEvent.click(place)
      await waitFor(() => expect(placeOrder).toHaveBeenCalledTimes(1))
    } finally {
      vi.useRealTimers()
    }
  })

  it('starts the next stop at the distance of the one just placed', async () => {
    const view = show(position)
    const stop = await screen.findByRole('button', { name: 'Stop' })
    await waitFor(() => expect(stop).toBeEnabled())
    fireEvent.click(stop)
    const ticket = await screen.findByRole('dialog', { name: /^Place Order/ })
    fireEvent.change(within(ticket).getByRole('spinbutton', { name: 'Trigger Price' }), {
      target: { value: '99' },
    })
    fireEvent.click(within(ticket).getByRole('button', { name: 'Place SELL Order' }))
    await waitFor(() => expect(placeOrder).toHaveBeenCalledTimes(1))
    expect(rememberedDistance(true)).toBeNull()
    // The order book now shows the order that was placed, at the trigger it was placed with.
    view.rerender(coverOf(position, [stopOrder()]))
    await waitFor(() => expect(rememberedDistance(true)).toBe(0.1))
    expect(JSON.parse(localStorage.getItem(DISTANCE_KEY) ?? '{}')).toEqual({ option: 0.1 })
    expect(rememberedDistance(false)).toBeNull()
  })

  // v0.23.0 review H2: with the push connection down nothing told the page about its own Place.
  // "No stop" stayed, Stop stayed open, and a second stop for the same 65 was sent.
  it('reads the order book at once after Place and holds Stop as sent until the book shows the order', async () => {
    const refresh = vi.fn(async () => {})
    const before = { ...coverOf(position), orders: { rows: [], at: 1, failed: false, refresh } }
    const view = show(position, before)
    const stop = await screen.findByRole('button', { name: 'Stop' })
    await waitFor(() => expect(stop).toBeEnabled())
    fireEvent.click(stop)
    const ticket = await screen.findByRole('dialog', { name: /^Place Order/ })
    fireEvent.click(within(ticket).getByRole('button', { name: 'Place SELL Order' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    // No order event arrives (the push connection is down): the book is read all the same.
    expect(refresh).toHaveBeenCalled()
    const held = screen.getByRole('button', { name: 'Stop sent' })
    expect(held).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Stop' })).toBeNull()
    expect(screen.getByText('Stop sent: waiting for your orders to show it.')).toBeInTheDocument()
    // Target is another order: it stays open.
    expect(screen.getByRole('button', { name: 'Target' })).toBeEnabled()
    // A book that does not list the order yet (Upstox's lag) changes nothing.
    view.rerender({ ...before, orders: { ...before.orders, rows: [], at: 2 } })
    expect(screen.getByRole('button', { name: 'Stop sent' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Stop sent' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(placeOrder).toHaveBeenCalledTimes(1)
    // The book shows the order: the hold ends and the stop is changed in Orders, never doubled.
    view.rerender(coverOf(position, [stopOrder()]))
    const modify = await screen.findByRole('link', { name: 'Modify stop' })
    expect(modify).toHaveAttribute('href', '/orderbook?row=ORD-9')
    expect(screen.queryByRole('button', { name: /^Stop/ })).toBeNull()
  })

  it('a rejected stop the book shows opens Stop again, and a refused Place holds nothing', async () => {
    const view = show(position)
    const stop = await screen.findByRole('button', { name: 'Stop' })
    await waitFor(() => expect(stop).toBeEnabled())
    fireEvent.click(stop)
    let ticket = await screen.findByRole('dialog', { name: /^Place Order/ })
    fireEvent.click(within(ticket).getByRole('button', { name: 'Place SELL Order' }))
    await screen.findByRole('button', { name: 'Stop sent' })
    view.rerender(coverOf(position, [stopOrder({ order_status: 'rejected' })]))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Stop' })).toBeEnabled())
    // The app's own refusal: nothing was sent, the ticket stays and nothing is held.
    placeOrder.mockRejectedValueOnce(
      Object.assign(new Error('Request failed'), {
        isAxiosError: true,
        response: { status: 400, data: { status: 'error', message: 'Quantity is not a lot.' } },
      })
    )
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }))
    ticket = await screen.findByRole('dialog', { name: /^Place Order/ })
    fireEvent.click(within(ticket).getByRole('button', { name: 'Place SELL Order' }))
    await waitFor(() => expect(placeOrder).toHaveBeenCalledTimes(2))
    await waitFor(() =>
      expect(vi.mocked(showToast.error)).toHaveBeenCalledWith('Quantity is not a lot.', 'orders')
    )
    expect(screen.getByRole('dialog', { name: /^Place Order/ })).toBeInTheDocument()
  })

  it('a Place that got no answer closes the ticket and holds Stop as not confirmed for 150 s', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const refresh = vi.fn(async () => {})
      const before = { ...coverOf(position), orders: { rows: [], at: 1, failed: false, refresh } }
      placeOrder.mockRejectedValueOnce(
        Object.assign(new Error('timeout exceeded'), { isAxiosError: true, code: 'ECONNABORTED' })
      )
      show(position, before)
      const stop = await screen.findByRole('button', { name: 'Stop' })
      await waitFor(() => expect(stop).toBeEnabled())
      fireEvent.click(stop)
      const ticket = await screen.findByRole('dialog', { name: /^Place Order/ })
      fireEvent.click(within(ticket).getByRole('button', { name: 'Place SELL Order' }))
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
      // A sentence, never the failure's own words.
      expect(vi.mocked(showToast.error)).toHaveBeenCalledWith(
        'No answer came for this order: it may still have reached Upstox. Check Orders before placing it again.',
        'orders'
      )
      expect(refresh).toHaveBeenCalled()
      expect(screen.getByRole('button', { name: 'Stop sent' })).toBeDisabled()
      expect(
        screen.getByText(
          'Stop not confirmed: it may have reached Upstox. Check Orders before placing another.'
        )
      ).toBeInTheDocument()
      await act(async () => {
        await vi.advanceTimersByTimeAsync(SENT_HOLD_MS + 5_000)
      })
      expect(screen.getByRole('button', { name: 'Stop sent' })).toBeDisabled()
      await act(async () => {
        await vi.advanceTimersByTimeAsync(NO_ANSWER_HOLD_MS)
      })
      // Its time ran out: Stop is offered again, saying what is known of the first.
      expect(screen.getByRole('button', { name: 'Stop' })).toBeEnabled()
      expect(screen.getByText(/was not confirmed: it may have reached Upstox/)).toBeInTheDocument()
      expect(placeOrder).toHaveBeenCalledTimes(1)
    } finally {
      vi.useRealTimers()
    }
  })

  it('keeps Stop and Target shut until the order book is read; Exit part needs only a price', async () => {
    show(position, coverOf(position, [], 'reading'))
    const part = await screen.findByRole('button', { name: 'Exit part' })
    await waitFor(() => expect(part).toBeEnabled())
    expect(screen.getByRole('button', { name: 'Stop' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Target' })).toBeDisabled()
    expect(screen.getByText(/Reading your orders/)).toBeInTheDocument()
  })

  // v0.23.0 phone review L5: with one lot held, "Exit part" opened a ticket for all of it unsaid.
  it('says before the tap that Exit part on one lot is an order for all of it', async () => {
    const view = show(position)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Exit part' })).toBeEnabled())
    expect(
      screen.getByText('You hold one lot: Exit part opens a limit order for all of it.')
    ).toBeInTheDocument()
    cleanup()
    void view
    const two = { ...position, quantity: 130 } as Position
    show(two)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Exit part' })).toBeEnabled())
    expect(screen.queryByText(/You hold one lot/)).toBeNull()
  })
})

describe('the cover line', () => {
  const words = (held: Position, ...orders: Order[]) =>
    coverWords(coverOfBooks([held], orders).get(`NFO:${held.symbol}`), held)

  it('reads as the position stands', () => {
    expect(words(position)).toEqual({ text: 'No stop', state: 'none' })
    expect(words(position, stopOrder({ trigger_price: 88 }))).toEqual({
      text: 'Stop ₹88.00 for 65',
      state: 'ok',
    })
    const target = stopOrder({
      orderid: 'T1',
      pricetype: 'LIMIT',
      price: 132,
      order_status: 'open',
    })
    expect(words(position, target)).toEqual({
      text: 'No stop · Target ₹132.00 for 65',
      state: 'none',
    })
    expect(words({ ...position, quantity: 130 }, stopOrder({ trigger_price: 88 }))?.text).toBe(
      'Stop ₹88.00 covers 65 of 130'
    )
  })

  it('warns, in words and with a sign, when stops add up to more than is held', () => {
    expect(words(position, stopOrder({ trigger_price: 88, quantity: 130 }))).toEqual({
      text: 'Stop ₹88.00 for 130, 65 more than you hold',
      state: 'over',
    })
    const two = words(
      { ...position, quantity: 195 },
      stopOrder({ trigger_price: 88 }),
      stopOrder({ orderid: 'S2', trigger_price: 90 })
    )
    expect(two?.text).toBe('2 stops cover 130 of 195')
  })

  it('says nothing when the books cannot say, or nothing is held', () => {
    expect(coverWords(undefined, position)).toBeNull()
    expect(words({ ...position, quantity: 0 })).toBeNull()
  })
})
