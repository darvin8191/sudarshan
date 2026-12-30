/**
 * M5.20 N9.3: the position's three actions through the real order ticket. Stop opens the ticket
 * the rule gives and Place sends exactly that; the ticket takes no tap in its first half second;
 * and the distance of a stop that was placed is where the next one starts.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { tradingApi } from '@/api/trading'
import { coverOfBooks } from '@/sudarshan/books/coverBooks'
import { modifyOrderSend } from '@/sudarshan/books/orderSends'
import vectors from '@/sudarshan/books/positionOrders.vectors.json'
import { NO_ANSWER_HOLD_MS, resetSentForTests, SENT_HOLD_MS } from '@/sudarshan/books/sent'
import { OPEN_GUARD } from '@/sudarshan/watchlist/openGuard'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@/test/test-utils'
import type { Order, Position } from '@/types/trading'
import { showToast } from '@/utils/toast'
import { resetModifyMarksForTests } from './ModifySheet'
import {
  coverWords,
  DISTANCE_KEY,
  PositionActions,
  type PositionCover,
  REACHED_AFTER_MS,
  rememberedDistance,
} from './PositionActions'

vi.mock('@/sudarshan/watchlist/api', () => ({
  contractOf: async () => ({ lotSize: 65, tickSize: 0.05 }),
}))
vi.mock('@/api/trading', async () => {
  const actual = await vi.importActual<typeof import('@/api/trading')>('@/api/trading')
  return {
    ...actual,
    tradingApi: { ...actual.tradingApi, placeOrder: vi.fn(), modifyOrder: vi.fn() },
  }
})
vi.mock('@/utils/toast', () => ({
  showToast: { error: vi.fn(), success: vi.fn(), warning: vi.fn() },
}))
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
    // N14.2: the modify sheet's status line reads where the quote stands.
    feed: { lastTickAt: null, lastUpdateAt: null, due: 1, connected: true, noTrade: false },
    calendar: {
      isLoading: false,
      error: null,
      isMarketOpen: () => true,
      isAnyMarketOpen: () => true,
    },
  }),
}))

const placeOrder = vi.mocked(tradingApi.placeOrder)
const modifyOrder = vi.mocked(tradingApi.modifyOrder)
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

/** The actions as the Positions sheet and the chart's line sheet show them; `modifyHere` false links away. */
function show(held: Position, cover = coverOf(held), modifyHere = true) {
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
        modifyHere={modifyHere}
      />
    </QueryClientProvider>
  )
  const view = render(tree(cover))
  return { rerender: (next: PositionCover) => view.rerender(tree(next)) }
}

beforeEach(() => {
  resetSentForTests()
  resetModifyMarksForTests()
  localStorage.clear()
  placeOrder.mockReset()
  placeOrder.mockResolvedValue({ status: 'success', orderid: 'ORD-9' } as never)
  modifyOrder.mockReset()
  modifyOrder.mockResolvedValue({ status: 'success', orderid: 'ORD-9' } as never)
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
    // The book shows the order: the hold ends and the stop is modified, never doubled (N14.2).
    view.rerender(coverOf(position, [stopOrder()]))
    const modify = await screen.findByRole('button', { name: 'Modify stop' })
    expect(modify).toBeEnabled()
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

// N14.2 (design F1): Modify stop was a link to Orders, then the order, then Modify: four taps to
// move a stop. With one order covering the position it now opens that order's modify sheet here.
describe('Modify stop opens the covering order’s modify sheet (N14.2)', () => {
  const coverWith = (orders: Order[], refresh = async () => {}) => ({
    ...coverOf(position, orders),
    orders: { rows: orders, at: 1, failed: false, refresh },
  })
  const sheet = () => screen.getByRole('dialog', { name: /^Modify NIFTY/ })
  beforeEach(() => {
    vi.mocked(showToast.error).mockClear()
    vi.mocked(showToast.warning).mockClear()
  })

  it.each([
    ['stop', stopOrder(), 'Trigger price up by 0.05', { trigger_price: 99.05 }],
    [
      'target',
      stopOrder({
        orderid: 'T-4',
        pricetype: 'LIMIT',
        price: 132,
        trigger_price: 0,
        order_status: 'open',
      }),
      'Price up by 0.05',
      { price: 132.05 },
    ],
  ] as const)('Modify %s opens its sheet here and sends what the Orders page sends for the same edit, once', async (kind, working, plus, edit) => {
    const refresh = vi.fn(async () => {})
    show(position, coverWith([working], refresh))
    // A button that opens a sheet over the position, not a link away from it.
    expect(screen.queryByRole('link', { name: `Modify ${kind}` })).toBeNull()
    fireEvent.click(await screen.findByRole('button', { name: `Modify ${kind}` }))
    expect(sheet()).toBeInTheDocument()
    fireEvent.click(await within(sheet()).findByRole('button', { name: plus }))
    const send = within(sheet()).getByRole('button', { name: 'Modify order' })
    fireEvent.click(send)
    fireEvent.click(send)
    fireEvent.click(send)
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(modifyOrder).toHaveBeenCalledTimes(1)
    const sent = modifyOrder.mock.calls[0]
    // The Orders page's own handler, for the same edit of its form (`openModifyDialog`).
    modifyOrder.mockClear()
    await modifyOrderSend(
      working,
      {
        quantity: working.quantity,
        price: working.price,
        trigger_price: working.trigger_price,
        pricetype: working.pricetype,
        ...edit,
      },
      () => {}
    )
    expect(sent).toEqual(modifyOrder.mock.calls[0])
    expect(sent).toEqual([
      working.orderid,
      {
        symbol: position.symbol,
        exchange: 'NFO',
        action: 'SELL',
        product: 'MIS',
        pricetype: working.pricetype,
        quantity: 65,
        ...(kind === 'stop' ? { price: 98, trigger_price: 99.05 } : { price: 132.05 }),
      },
    ])
    // The book is read for it a second after the answer, as the Orders page reads its own.
    await waitFor(() => expect(refresh).toHaveBeenCalled(), { timeout: 3_000 })
    expect(placeOrder).not.toHaveBeenCalled()
  })

  it('takes no tap for half a second after the sheet opens', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      OPEN_GUARD.ms = 500
      show(position, coverWith([stopOrder()]))
      // The lot and tick size are read (Exit part waits for them), so the sheet's plus is live.
      await waitFor(() => expect(screen.getByRole('button', { name: 'Exit part' })).toBeEnabled())
      fireEvent.click(screen.getByRole('button', { name: 'Modify stop' }))
      const up = within(sheet()).getByRole('button', { name: 'Trigger price up by 0.05' })
      // The second tap of a double tap lands where the plus now is: nothing moves.
      fireEvent.pointerDown(up)
      fireEvent.click(up)
      await act(async () => {
        await vi.advanceTimersByTimeAsync(100)
      })
      expect(within(sheet()).getByRole('spinbutton', { name: 'Trigger price' })).toHaveValue(99)
      await act(async () => {
        await vi.advanceTimersByTimeAsync(600)
      })
      fireEvent.click(up)
      expect(within(sheet()).getByRole('spinbutton', { name: 'Trigger price' })).toHaveValue(99.05)
      expect(modifyOrder).not.toHaveBeenCalled()
    } finally {
      vi.useRealTimers()
    }
  })

  it('says a change whose answer was lost on the stop’s line, and holds the sheet until the book shows it', async () => {
    modifyOrder.mockRejectedValueOnce(
      Object.assign(new Error('timeout exceeded'), { isAxiosError: true, code: 'ECONNABORTED' })
    )
    const view = show(position, coverWith([stopOrder()]))
    fireEvent.click(await screen.findByRole('button', { name: 'Modify stop' }))
    fireEvent.click(
      await within(sheet()).findByRole('button', { name: 'Trigger price up by 0.05' })
    )
    fireEvent.click(within(sheet()).getByRole('button', { name: 'Modify order' }))
    // It may have gone: the sheet closes onto the position, never "failed".
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(vi.mocked(showToast.error)).not.toHaveBeenCalled()
    expect(vi.mocked(showToast.warning)).toHaveBeenCalledTimes(1)
    const line = await screen.findByText(/^Change not confirmed: no answer came/)
    expect(line.closest('[data-sent="unconfirmed"]')).not.toBeNull()
    // Opened again meanwhile: the same words, and its button waits.
    fireEvent.click(screen.getByRole('button', { name: 'Modify stop' }))
    expect(within(sheet()).getByTestId('modify-unconfirmed')).toHaveTextContent(
      'Change not confirmed'
    )
    expect(within(sheet()).getByRole('button', { name: 'Modify order' })).toBeDisabled()
    fireEvent.click(within(sheet()).getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    // The book shows the new trigger: the change landed, and nothing is said any more.
    view.rerender(coverWith([stopOrder({ trigger_price: 99.05 })]))
    await waitFor(() => expect(screen.queryByText(/Change not confirmed/)).toBeNull())
    expect(modifyOrder).toHaveBeenCalledTimes(1)
  })

  it('links to Orders when two stops cover the position, where they stand together', async () => {
    show(
      { ...position, quantity: 130 } as Position,
      coverOf({ ...position, quantity: 130 } as Position, [
        stopOrder(),
        stopOrder({ orderid: 'ORD-10', trigger_price: 95, price: 94 }),
      ])
    )
    const modify = await screen.findByRole('link', { name: 'Modify stop' })
    expect(modify).toHaveAttribute('href', '/orderbook?row=ORD-9')
    expect(screen.queryByRole('button', { name: 'Modify stop' })).toBeNull()
  })

  it('links to that order in Orders where the screen does not take it up', async () => {
    show(position, coverWith([stopOrder()]), false)
    const modify = await screen.findByRole('link', { name: 'Modify stop' })
    expect(modify).toHaveAttribute('href', '/orderbook?row=ORD-9')
    expect(screen.queryByRole('button', { name: 'Modify stop' })).toBeNull()
  })

  it('waits while an exit for the position is on its way', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={client}>
        <PositionActions
          position={position}
          ltp={118}
          apiKey="test-api-key"
          sandbox={false}
          cover={coverWith([stopOrder()])}
          exitHeld
          modifyHere
        />
      </QueryClientProvider>
    )
    expect(await screen.findByRole('button', { name: 'Modify stop' })).toBeDisabled()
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

  // E68: a stop is a limit order once its trigger is reached. Jumped over, it closes nothing, and
  // the card went on saying "Stop ₹88.00 for 65".
  describe('once the price is past a stop that still works', () => {
    const T0 = Date.parse('2026-12-31T10:00:00+05:30')
    const at = (last: number | null, held: Position, orders: Order[], now = T0) =>
      coverWords(coverOfBooks([held], orders).get(`NFO:${held.symbol}`), held, last, now)
    /** The words once the price has stood there for `REACHED_AFTER_MS`. */
    const later = (last: number, held: Position, ...orders: Order[]) => {
      at(last, held, orders)
      return at(last, held, orders, T0 + REACHED_AFTER_MS)
    }
    const sell = stopOrder({ trigger_price: 88, price: 87.1 })
    const plain = { text: 'Stop ₹88.00 for 65', state: 'ok' }

    it('says that it was reached, where it waits and what to do', () => {
      const says = {
        text: 'Stop ₹88.00 reached, not filled: it waits at ₹87.10. Exit, or change the order.',
        state: 'reached',
      }
      expect(later(86.4, position, sell)).toEqual(says)
      const target = stopOrder({ orderid: 'T1', pricetype: 'LIMIT', price: 132 })
      expect(later(86.4, position, sell, target)).toEqual(says)
    })

    it('keeps the plain line of a stop that is about to fill, each time the price gets there', () => {
      expect(at(118, position, [sell])).toEqual(plain)
      expect(at(87.9, position, [sell], T0 + 1000)).toEqual(plain)
      expect(at(86.4, position, [sell], T0 + 1000 + REACHED_AFTER_MS - 1)).toEqual(plain)
      expect(at(88.05, position, [sell], T0 + 7000)).toEqual(plain)
      expect(at(87.9, position, [sell], T0 + 60_000)).toEqual(plain)
      expect(at(87.9, position, [sell], T0 + 60_000 + REACHED_AFTER_MS)?.state).toBe('reached')
    })

    it('keeps the plain line at the trigger, above it, and while no price is live', () => {
      for (const last of [88, 88.05, 118, null, 0]) {
        at(last, position, [sell])
        expect(at(last, position, [sell], T0 + 3_600_000)).toEqual(plain)
      }
    })

    it('reads a short position the other way round, and one of two stops', () => {
      const short = { ...position, quantity: -65 }
      const buy = stopOrder({
        orderid: 'B1',
        action: 'BUY',
        trigger_price: 140,
        price: 0,
        pricetype: 'SL-M',
      })
      expect(later(139, short, buy)?.state).toBe('ok')
      expect(later(141, short, buy)?.text).toBe(
        'Stop ₹140.00 reached, not filled. Exit, or change the order.'
      )
      const two = { ...position, quantity: 130 }
      const lower = stopOrder({ orderid: 'S2', trigger_price: 80, price: 79 })
      expect(later(86.4, two, sell, lower)?.text).toBe(
        '1 of 2 stops reached, not filled. Exit, or change the order.'
      )
    })

    it('is said in the sheet beside the order, only of a price that is live', async () => {
      const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
      const sheet = (live: boolean) => (
        <QueryClientProvider client={client}>
          <PositionActions
            position={position}
            ltp={86.4}
            live={live}
            apiKey="test-api-key"
            sandbox={false}
            cover={coverOf(position, [sell])}
            exitHeld={false}
            modifyHere
          />
        </QueryClientProvider>
      )
      at(118, position, [sell])
      const clock = vi.spyOn(Date, 'now').mockReturnValue(T0)
      try {
        const { rerender } = render(sheet(false))
        expect(screen.getByRole('button', { name: 'Modify stop' })).toBeInTheDocument()
        rerender(sheet(true))
        clock.mockReturnValue(T0 + REACHED_AFTER_MS)
        rerender(sheet(false))
        expect(screen.queryByText(/reached, not filled/)).toBeNull()
        rerender(sheet(true))
        expect(screen.getByText(/^Stop ₹88\.00 reached, not filled/)).toBeInTheDocument()
      } finally {
        clock.mockRestore()
      }
    })
  })

  it('says nothing when the books cannot say, or nothing is held', () => {
    expect(coverWords(undefined, position)).toBeNull()
    expect(words({ ...position, quantity: 0 })).toBeNull()
  })
})
