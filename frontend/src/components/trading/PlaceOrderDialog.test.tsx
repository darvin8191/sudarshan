/**
 * The order ticket the chart opens while One-Click is off. What is pinned:
 * the Lots box reads the lots the ticket carries (a 150-unit ticket on a
 * 75-lot contract is 2, not 1, and it places 150 either way); a caller's own
 * route takes the confirmed order instead of the bare API post; and the
 * dialog can be portalled into the caller, for a fullscreen pane.
 */

import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { tradingApi } from '@/api/trading'
import { useThemeStore } from '@/stores/themeStore'
import { forgetTurnForTests } from '@/sudarshan/books/namedMode'
import { setNumberGrouping } from '@/sudarshan/dashboard/numberStyle'
import { noteKillSwitch, resetKillSwitchForTests } from '@/sudarshan/risk/killSwitch'
import { TICKET_NOT_SENT } from '@/sudarshan/ticket/ticketFailure'
import { act, fireEvent, render, screen, userEvent, waitFor } from '@/test/test-utils'
import { showToast } from '@/utils/toast'
import { MarketDepthPanel } from './MarketDepthPanel'
import { lotsFor, orderLine, PlaceOrderDialog, roundToTick, tickDecimals } from './PlaceOrderDialog'
import { QuoteHeader } from './QuoteHeader'

vi.mock('@/api/trading', async () => {
  const actual = await vi.importActual<typeof import('@/api/trading')>('@/api/trading')
  return {
    ...actual,
    tradingApi: { ...actual.tradingApi, placeOrder: vi.fn() },
  }
})

vi.mock('@/utils/toast', () => ({
  showToast: { error: vi.fn(), success: vi.fn() },
}))

// The key the auth store holds. Null is the state an in-app broker login left
// it in before it re-read the session (issue 2417).
let storedApiKey: string | null = 'test-api-key'

vi.mock('@/stores/authStore', () => ({
  useAuthStore: () => ({ apiKey: storedApiKey }),
}))

vi.mock('@/hooks/useLiveQuote', () => ({
  useLiveQuote: () => ({
    data: {
      ltp: 100,
      close: 99,
      change: 1,
      changePercent: 1.01,
      bidPrice: 99.95,
      askPrice: 100.05,
      bidSize: 10,
      askSize: 10,
      depth: undefined,
    },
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

const nifty = {
  open: true,
  onOpenChange: () => {},
  symbol: 'NIFTY28MAR2420800CE',
  exchange: 'NFO',
  action: 'BUY' as const,
  quantity: 150,
  lotSize: 75,
  tickSize: 0.05,
  product: 'NRML' as const,
  priceType: 'MARKET' as const,
  strategy: 'chart-trading',
}

describe('lotsFor', () => {
  it('reads the lot count out of a quantity in units', () => {
    expect(lotsFor(150, 75)).toBe(2)
    expect(lotsFor(75, 75)).toBe(1)
    expect(lotsFor(1, 1)).toBe(1)
  })

  it('is one lot when nothing was supplied, as the option chain relies on', () => {
    expect(lotsFor(undefined, 75)).toBe(1)
    expect(lotsFor(150, 0)).toBe(1)
  })
})

describe('PlaceOrderDialog', () => {
  beforeEach(() => {
    placeOrder.mockReset()
    storedApiKey = 'test-api-key'
  })

  it('lets the chart route place without a key in the auth store', async () => {
    storedApiKey = null
    const place = vi.fn(async () => ({ orderId: 'ORD-3' }))
    const onSuccess = vi.fn()
    render(<PlaceOrderDialog {...nifty} place={place} onSuccess={onSuccess} />)
    const button = screen.getByRole('button', { name: 'Place BUY Order' })
    expect(button).toBeEnabled()
    await userEvent.click(button)
    // SUDARSHAN v0.25.0: with the order as it was sent, for a caller's own words.
    await waitFor(() =>
      expect(onSuccess).toHaveBeenCalledWith('ORD-3', {
        symbol: 'NIFTY28MAR2420800CE',
        exchange: 'NFO',
        action: 'BUY',
        quantity: 150,
        pricetype: 'MARKET',
        product: 'NRML',
      })
    )
  })

  // SUDARSHAN D22: filled in for Analyze, the phone sleeps, the app is switched to Live elsewhere; on
  // waking the app's own look turns the screen under the open ticket. Place was a real order then.
  it.each([
    ['its own post', false],
    ['the chart’s route', true],
  ])('sends nothing by %s once the screen has turned under it, says so and closes', async (_n, chart) => {
    useThemeStore.getState().setAppMode('analyzer')
    const place = vi.fn(async () => ({ orderId: 'ORD-9' }))
    const onOpenChange = vi.fn()
    render(<PlaceOrderDialog {...nifty} onOpenChange={onOpenChange} {...(chart && { place })} />)
    act(() => useThemeStore.getState().setAppMode('live'))
    await userEvent.click(screen.getByRole('button', { name: 'Place BUY Order' }))
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false))
    expect(placeOrder).not.toHaveBeenCalled()
    expect(place).not.toHaveBeenCalled()
    expect(vi.mocked(showToast.error).mock.lastCall?.[0]).toBe(
      'The app was switched to Live meanwhile. Nothing was sent.'
    )
    forgetTurnForTests()
  })

  // The other book's row for the same contract can be on the other side: the ticket under it then
  // changes from Buy to Sell. It is still the ticket opened in Analyze.
  it('is refused too when the other book’s row changed it once the screen had turned', async () => {
    useThemeStore.getState().setAppMode('analyzer')
    const onOpenChange = vi.fn()
    const { rerender } = render(<PlaceOrderDialog {...nifty} onOpenChange={onOpenChange} />)
    act(() => useThemeStore.getState().setAppMode('live'))
    rerender(<PlaceOrderDialog {...nifty} action="SELL" onOpenChange={onOpenChange} />)
    await userEvent.click(screen.getByRole('button', { name: 'Place SELL Order' }))
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false))
    expect(placeOrder).not.toHaveBeenCalled()
    forgetTurnForTests()
  })

  it('keeps the API post disabled without a key in the auth store', () => {
    storedApiKey = null
    render(<PlaceOrderDialog {...nifty} />)
    expect(screen.getByRole('button', { name: 'Place BUY Order' })).toBeDisabled()
  })

  it('scrolls its body inside the window so Place and Cancel stay reachable on a short screen', () => {
    render(<PlaceOrderDialog {...nifty} priceType="SL" />)
    const body = screen.getByTestId('ticket-body')
    expect(body.className).toContain('overflow-y-auto')
    const dialog = screen.getByRole('dialog')
    expect(dialog.className).toContain('max-h-[calc(100dvh-1rem)]')
    expect(dialog.className).toContain('overflow-hidden')
    // The buttons sit outside the scrolling body.
    expect(body.contains(screen.getByRole('button', { name: 'Place BUY Order' }))).toBe(false)
    expect(body.contains(screen.getByRole('button', { name: 'Cancel' }))).toBe(false)
  })

  // SUDARSHAN (SCR-P item 7): the three number boxes had no accessible name, so a screen reader
  // read "spin button" for each and the browser specs found the price by its position.
  it('names its quantity, price and trigger boxes by their labels', () => {
    render(<PlaceOrderDialog {...nifty} priceType="SL" />)
    const boxes = screen.getAllByRole('spinbutton')
    expect(boxes).toHaveLength(3)
    expect(screen.getByRole('spinbutton', { name: 'Quantity' })).toBe(boxes[0])
    expect(screen.getByRole('spinbutton', { name: 'Trigger Price' })).toBe(boxes[1])
    expect(screen.getByRole('spinbutton', { name: 'Price' })).toBe(boxes[2])
    // One box a label: none is named twice, none shares an id.
    expect(new Set(boxes.map((box) => box.id)).size).toBe(3)
  })

  it('names the quantity box alone on a market order', () => {
    render(<PlaceOrderDialog {...nifty} />)
    expect(screen.getByRole('spinbutton', { name: 'Quantity' })).toHaveValue(2)
    expect(screen.queryByRole('spinbutton', { name: 'Price' })).toBeNull()
    expect(screen.queryByRole('spinbutton', { name: 'Trigger Price' })).toBeNull()
  })

  it('shows the lots a units quantity stands for, over the same total', () => {
    render(<PlaceOrderDialog {...nifty} />)
    expect(screen.getByRole('spinbutton')).toHaveValue(2)
    expect(screen.getByText('Total qty: 150')).toBeInTheDocument()
  })

  it('sends the confirmed order through the caller route and never the API', async () => {
    const place = vi.fn(async () => ({ orderId: 'ORD-1' }))
    const onSuccess = vi.fn()
    render(<PlaceOrderDialog {...nifty} place={place} onSuccess={onSuccess} />)
    await userEvent.click(screen.getByRole('button', { name: 'Place BUY Order' }))
    // SUDARSHAN v0.25.0: with the order as it was sent, for a caller's own words.
    await waitFor(() =>
      expect(onSuccess).toHaveBeenCalledWith('ORD-1', {
        symbol: 'NIFTY28MAR2420800CE',
        exchange: 'NFO',
        action: 'BUY',
        quantity: 150,
        pricetype: 'MARKET',
        product: 'NRML',
      })
    )
    expect(place).toHaveBeenCalledWith({
      symbol: 'NIFTY28MAR2420800CE',
      exchange: 'NFO',
      action: 'BUY',
      quantity: 150,
      pricetype: 'MARKET',
      product: 'NRML',
    })
    expect(placeOrder).not.toHaveBeenCalled()
  })

  it('shows the route refusal and keeps the ticket open', async () => {
    const reason = 'caller expects live mode but the OpenAlgo server is in analyzer mode'
    const place = vi.fn(async () => {
      throw new Error(reason)
    })
    const onError = vi.fn()
    const onOpenChange = vi.fn()
    render(
      <PlaceOrderDialog {...nifty} place={place} onError={onError} onOpenChange={onOpenChange} />
    )
    await userEvent.click(screen.getByRole('button', { name: 'Place BUY Order' }))
    // SUDARSHAN (v0.23.0 review H1): with how the failure stands; a route's own error is a refusal.
    await waitFor(() => expect(onError).toHaveBeenCalledWith(reason, 'refused'))
    expect(showToast.error).toHaveBeenCalledWith(reason, 'orders')
    expect(onOpenChange).not.toHaveBeenCalled()
    expect(placeOrder).not.toHaveBeenCalled()
  })

  // SUDARSHAN (v0.23.0 review H1, L8): the toast was the failure's own words, "timeout exceeded".
  it('says a Place that got no answer is not confirmed, in a sentence, and tells the caller', async () => {
    placeOrder.mockRejectedValue(
      Object.assign(new Error('timeout exceeded'), { isAxiosError: true, code: 'ECONNABORTED' })
    )
    const onError = vi.fn()
    const onSend = vi.fn()
    render(<PlaceOrderDialog {...nifty} onError={onError} onSend={onSend} />)
    await userEvent.click(screen.getByRole('button', { name: 'Place BUY Order' }))
    const sentence =
      'No answer came for this order: it may still have reached Upstox. Check Orders before placing it again.'
    await waitFor(() => expect(onError).toHaveBeenCalledWith(sentence, 'unanswered'))
    expect(showToast.error).toHaveBeenCalledWith(sentence, 'orders')
    expect(onSend).toHaveBeenCalledTimes(1)
  })

  it("says the app's own 5xx is not confirmed, and keeps a refusal's words without Upstox's code", async () => {
    const failed = (status: number, data: unknown) =>
      Object.assign(new Error('Request failed'), { isAxiosError: true, response: { status, data } })
    placeOrder.mockRejectedValueOnce(failed(500, { status: 'error', message: 'Read timed out' }))
    const onError = vi.fn()
    render(<PlaceOrderDialog {...nifty} onError={onError} />)
    await userEvent.click(screen.getByRole('button', { name: 'Place BUY Order' }))
    await waitFor(() =>
      expect(onError).toHaveBeenCalledWith(
        'This order is not confirmed: it may have reached Upstox. Check Orders before placing it again.',
        'unconfirmed'
      )
    )
    placeOrder.mockRejectedValueOnce(
      failed(400, { status: 'error', message: 'Insufficient funds for this order.' })
    )
    await userEvent.click(screen.getByRole('button', { name: 'Place BUY Order' }))
    await waitFor(() =>
      expect(onError).toHaveBeenCalledWith('Insufficient funds for this order.', 'refused')
    )
  })

  it('posts through the API with the key and strategy when no route is given', async () => {
    placeOrder.mockResolvedValue({ status: 'success', orderid: 'ORD-2' } as never)
    const onSuccess = vi.fn()
    render(<PlaceOrderDialog {...nifty} onSuccess={onSuccess} />)
    await userEvent.click(screen.getByRole('button', { name: 'Place BUY Order' }))
    // SUDARSHAN v0.25.0: with the order as it was sent, for a caller's own words.
    await waitFor(() =>
      expect(onSuccess).toHaveBeenCalledWith('ORD-2', {
        symbol: 'NIFTY28MAR2420800CE',
        exchange: 'NFO',
        action: 'BUY',
        quantity: 150,
        pricetype: 'MARKET',
        product: 'NRML',
      })
    )
    expect(placeOrder).toHaveBeenCalledWith(
      expect.objectContaining({
        apikey: 'test-api-key',
        strategy: 'chart-trading',
        quantity: 150,
      })
    )
  })

  // SUDARSHAN (v0.25.0): the chart's Buy and Sell on a held contract say what is held. Words only.
  it('says what is held when told, describes Place with it, and sends the same body', async () => {
    placeOrder.mockResolvedValue({ status: 'success', orderid: 'ORD-3' } as never)
    const plain = render(<PlaceOrderDialog {...nifty} />)
    expect(screen.queryByTestId('ticket-held-note')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Place BUY Order' }))
    await waitFor(() => expect(placeOrder).toHaveBeenCalledTimes(1))
    plain.unmount()

    const words = 'You hold +150 (NRML): its ticket opens in NRML.'
    render(<PlaceOrderDialog {...nifty} heldNote={words} />)
    const note = screen.getByTestId('ticket-held-note')
    expect(note).toHaveTextContent(words)
    const place = screen.getByRole('button', { name: 'Place BUY Order' })
    expect(place.getAttribute('aria-describedby')?.split(' ')).toContain(note.id)
    await userEvent.click(place)
    await waitFor(() => expect(placeOrder).toHaveBeenCalledTimes(2))
    expect(placeOrder.mock.calls[1][0]).toEqual(placeOrder.mock.calls[0][0])
  })

  it('renders inside the container it is given', () => {
    const host = document.createElement('div')
    host.id = 'fullscreen-pane'
    document.body.appendChild(host)
    try {
      render(<PlaceOrderDialog {...nifty} container={host} />)
      expect(host.querySelector('[role="dialog"]')).not.toBeNull()
    } finally {
      host.remove()
    }
  })
})

// SUDARSHAN v0.13.0 review H1 and M2: what the ticket shows on a phone. None of it changes what
// the ticket sends (the tests above pin that).
// SUDARSHAN v0.25.0: a refused ticket showed its sentence twice in Analyze mode (the ticket's toast
// and the sandbox's), and the catch showed Upstox's code, or the transport's status line.
describe('PlaceOrderDialog: a refusal is said once, without an error code', () => {
  const failed = (status: number, data: unknown) =>
    Object.assign(new Error(`Request failed with status code ${status}`), {
      isAxiosError: true,
      response: { status, data },
    })
  const place = () => userEvent.click(screen.getByRole('button', { name: 'Place BUY Order' }))
  const shown = () => vi.mocked(showToast.error).mock.calls.map((call) => call[0])

  beforeEach(() => {
    placeOrder.mockReset()
    vi.mocked(showToast.error).mockClear()
    storedApiKey = 'test-api-key'
  })
  afterEach(() => useThemeStore.setState({ appMode: 'live' }))

  it("shows a refusal's reason without Upstox's code, and never a status line", async () => {
    placeOrder.mockRejectedValueOnce(
      failed(400, {
        status: 'error',
        message: 'UDAPI1150: The order quantity is above the freeze limit.',
      })
    )
    const onError = vi.fn()
    render(<PlaceOrderDialog {...nifty} onError={onError} />)
    await place()
    const reason = 'The order quantity is above the freeze limit.'
    await waitFor(() => expect(onError).toHaveBeenCalledWith(reason, 'refused'))
    expect(showToast.error).toHaveBeenCalledWith(reason, 'orders')

    // A gate in front of the app said no with a page of its own: no reason, and no status line.
    placeOrder.mockRejectedValueOnce(failed(403, '<html><body>Forbidden</body></html>'))
    await place()
    await waitFor(() => expect(onError).toHaveBeenLastCalledWith(TICKET_NOT_SENT, 'refused'))
    expect(showToast.error).toHaveBeenLastCalledWith(TICKET_NOT_SENT, 'orders')
    for (const text of shown()) expect(text).not.toMatch(/status code|UDAPI|\b4\d\d\b/)
  })

  it("in Analyze mode, says a refusal as the sandbox's toast does and shares that toast", async () => {
    useThemeStore.setState({ appMode: 'analyzer' })
    placeOrder.mockRejectedValueOnce(
      failed(400, {
        status: 'error',
        message: 'Quantity must be in multiples of lot size 75',
        mode: 'analyze',
      })
    )
    const onError = vi.fn()
    render(<PlaceOrderDialog {...nifty} onError={onError} />)
    await place()
    await waitFor(() =>
      expect(onError).toHaveBeenCalledWith(
        'Quantity must be in multiples of lot size 75',
        'refused'
      )
    )
    // The id the sandbox's own toast for this refusal carries (hooks/useSocket.ts): one toast.
    expect(showToast.error).toHaveBeenCalledTimes(1)
    expect(showToast.error).toHaveBeenCalledWith(
      'Quantity must be in multiples of lot size 75',
      'orders',
      {
        id: 'sandbox-refusal:NFO:NIFTY28MAR2420800CE:BUY:150',
        description: 'NIFTY 20,800 CE · 28 Mar 2024',
      }
    )
  })

  it('in Analyze mode, shares the toast for an answer not confirmed, never for no answer', async () => {
    useThemeStore.setState({ appMode: 'analyzer' })
    placeOrder.mockRejectedValueOnce(
      failed(500, {
        status: 'error',
        message: 'This order is not confirmed: it may have gone through.',
        mode: 'analyze',
      })
    )
    render(<PlaceOrderDialog {...nifty} />)
    await place()
    await waitFor(() =>
      expect(showToast.error).toHaveBeenCalledWith(
        'This order is not confirmed: it may have reached the sandbox. Check Orders before placing it again.',
        'orders',
        { id: 'sandbox-refusal:NFO:NIFTY28MAR2420800CE:BUY:150' }
      )
    )
    placeOrder.mockRejectedValueOnce(
      Object.assign(new Error('timeout exceeded'), { isAxiosError: true, code: 'ECONNABORTED' })
    )
    await place()
    await waitFor(() =>
      expect(showToast.error).toHaveBeenLastCalledWith(
        'No answer came for this order: it may still have reached the sandbox. Check Orders before placing it again.',
        'orders'
      )
    )
  })
})

describe('PlaceOrderDialog on a phone', () => {
  const comesBefore = (first: Element, second: Element) =>
    Boolean(first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING)

  // E47: the trigger before the price, which on a position's stop follows it.
  it('puts price type, product, trigger and price straight under quantity, before Size by risk (H1)', () => {
    render(<PlaceOrderDialog {...nifty} priceType="SL" price={101} triggerPrice={100.5} />)
    const quantity = screen.getByRole('spinbutton', { name: 'Quantity' })
    const type = screen.getByRole('combobox', { name: 'Price Type' })
    const price = screen.getByRole('spinbutton', { name: 'Price' })
    const trigger = screen.getByRole('spinbutton', { name: 'Trigger Price' })
    const risk = screen.getByRole('button', { name: 'Size by risk' })
    const depth = screen.getByRole('button', { name: /Market Depth/ })
    expect(comesBefore(quantity, type)).toBe(true)
    expect(comesBefore(type, trigger)).toBe(true)
    expect(comesBefore(trigger, price)).toBe(true)
    expect(comesBefore(price, risk)).toBe(true)
    expect(comesBefore(risk, depth)).toBe(true)
  })

  it('says the order in one line beside Place, outside the scrolling body (H1)', async () => {
    render(
      <PlaceOrderDialog
        {...nifty}
        symbol="SBIN"
        exchange="NSE"
        action="SELL"
        quantity={1}
        lotSize={1}
        product="CNC"
        priceType="LIMIT"
        price={803}
      />
    )
    const line = screen.getByTestId('ticket-summary')
    expect(line).toHaveTextContent('SELL 1 SBIN · LIMIT 803.00 · CNC')
    expect(screen.getByTestId('ticket-body').contains(line)).toBe(false)
    expect(screen.getByRole('button', { name: 'Place SELL Order' })).toHaveAccessibleDescription(
      'SELL 1 SBIN · LIMIT 803.00 · CNC'
    )
    // It follows the form: a tick up, then the other side.
    await userEvent.click(screen.getByRole('button', { name: 'Raise the price by one tick' }))
    await userEvent.click(screen.getByRole('button', { name: 'BUY' }))
    expect(line).toHaveTextContent('BUY 1 SBIN · LIMIT 803.05 · CNC')
  })

  it('keeps a price it was opened with when the last price is already known, and sends it', async () => {
    const place = vi.fn().mockResolvedValue({ orderId: '1' })
    render(
      <PlaceOrderDialog
        {...nifty}
        symbol="SBIN"
        exchange="NSE"
        quantity={1}
        lotSize={1}
        product="CNC"
        priceType="LIMIT"
        price={803}
        place={place}
      />
    )
    // The quote says 100: the box and the order keep the 803 that was asked for.
    expect(screen.getByRole('spinbutton', { name: 'Price' })).toHaveValue(803)
    await userEvent.click(screen.getByRole('button', { name: 'Place BUY Order' }))
    await waitFor(() => expect(place).toHaveBeenCalledTimes(1))
    expect(place.mock.calls[0][0]).toMatchObject({ pricetype: 'LIMIT', price: 803 })
  })

  it('still fills a limit with the last price when it was opened with none', () => {
    render(<PlaceOrderDialog {...nifty} priceType="LIMIT" />)
    expect(screen.getByRole('spinbutton', { name: 'Price' })).toHaveValue(100)
  })

  it('words every price type in the line, with lots beside the units', () => {
    const base = {
      action: 'BUY' as const,
      quantity: 150,
      lots: 2,
      symbol: 'NIFTY28MAR2420800CE',
      price: 101,
      trigger: 100.5,
      product: 'NRML',
    }
    const said = (priceType: 'MARKET' | 'LIMIT' | 'SL' | 'SL-M') => {
      const line = orderLine({ ...base, priceType })
      return `${line.side} ${line.rest}`
    }
    expect(said('MARKET')).toBe('BUY 150 (2 lots) NIFTY28MAR2420800CE · MARKET · NRML')
    expect(said('LIMIT')).toBe('BUY 150 (2 lots) NIFTY28MAR2420800CE · LIMIT 101.00 · NRML')
    expect(said('SL')).toBe(
      'BUY 150 (2 lots) NIFTY28MAR2420800CE · SL-L 101.00, trigger 100.50 · NRML'
    )
    expect(said('SL-M')).toBe('BUY 150 (2 lots) NIFTY28MAR2420800CE · SL-M, trigger 100.50 · NRML')
    expect(orderLine({ ...base, lots: 1, quantity: 75, priceType: 'MARKET' }).rest).toContain(
      '75 (1 lot) '
    )
  })

  // v0.16.0 phone review L3: the line's quantity, the total beside the box, the quote sizes and
  // the depth's sizes follow Display settings' grouping; what is sent is the same number.
  it('groups its quantities and sizes the way Display settings ask (L3)', () => {
    const units = (quantity: number) =>
      orderLine({ ...nifty, quantity, price: 0, trigger: 0 } as Parameters<typeof orderLine>[0])
        .rest
    expect(units(150_000)).toMatch(/^1,50,000 NIFTY 20,800 CE · 28 Mar 2024/)
    setNumberGrouping('international')
    try {
      expect(units(150_000)).toMatch(/^150,000 NIFTY 20,800 CE · 28 Mar 2024/)
      render(<PlaceOrderDialog {...nifty} quantity={150_000} />)
      expect(screen.getByText('Total qty: 150,000')).toBeInTheDocument()
      render(
        <QuoteHeader
          exchange="NSE"
          ltp={803.8}
          bidPrice={803.75}
          askPrice={803.8}
          bidSize={124_000}
          askSize={1_250}
        />
      )
      expect(screen.getByText('x124,000')).toBeInTheDocument()
      expect(screen.getByText('x1,250')).toBeInTheDocument()
      const depth = {
        buy: [{ price: 803.75, quantity: 124_000 }],
        sell: [{ price: 803.8, quantity: 1_250 }],
      }
      render(<MarketDepthPanel depth={depth} isExpanded onToggle={() => {}} />)
      expect(screen.getAllByText('124,000').length).toBeGreaterThan(0)
    } finally {
      setNumberGrouping('indian')
    }
  })

  it('names the Action, Price Type, Product and Exchange pickers and the steppers (M2)', () => {
    render(<PlaceOrderDialog {...nifty} symbol="SBIN" exchange="NSE" lotSize={1} priceType="SL" />)
    const action = screen.getByRole('group', { name: 'Action' })
    expect(action).toContainElement(screen.getByRole('button', { name: 'BUY', pressed: true }))
    expect(action).toContainElement(screen.getByRole('button', { name: 'SELL', pressed: false }))
    expect(screen.getByRole('combobox', { name: 'Price Type' })).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Product' })).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Exchange' })).toBeInTheDocument()
    for (const name of [
      'Lower the price by one tick',
      'Raise the price by one tick',
      'Lower the trigger price by one tick',
      'Raise the trigger price by one tick',
      'Close',
    ])
      expect(screen.getByRole('button', { name })).toBeInTheDocument()
  })

  it('gives every control a 48 dp box (M2)', () => {
    render(<PlaceOrderDialog {...nifty} priceType="SL" />)
    const tall = (element: HTMLElement) =>
      /(^|\s|:)(h-12|size-12|min-h-12)(\s|$)/.test(element.className)
    for (const name of ['Place BUY Order', 'Cancel', 'BUY', 'SELL', 'Lots', 'Shares', 'Close'])
      expect(tall(screen.getByRole('button', { name })), name).toBe(true)
    for (const name of ['Price Type', 'Product'])
      expect(tall(screen.getByRole('combobox', { name })), name).toBe(true)
    for (const box of screen.getAllByRole('spinbutton')) expect(tall(box)).toBe(true)
    expect(screen.getByRole('button', { name: 'Lots', pressed: true })).toBeInTheDocument()
  })

  // v0.16.0 phone review H2: with Larger text the label row read "Total qty: 6" for 65, the Shares
  // button and the ask size ran past the ticket's edge, and the title's symbol was cut. jsdom
  // draws nothing, so what makes each whole is pinned here; e2e/sd-chart and sd-options measure.
  it('lets each row of the ticket wrap or give way rather than be cut (H2)', () => {
    render(<PlaceOrderDialog {...nifty} />)
    const classes = (element: Element | null | undefined) => element?.className.split(/\s+/) ?? []
    expect(classes(screen.getByRole('spinbutton', { name: 'Quantity' }))).toEqual(
      expect.arrayContaining(['min-w-0', 'flex-1'])
    )
    expect(classes(screen.getByRole('group', { name: 'Quantity in' }))).toContain('shrink-0')
    const total = screen.getByText('Total qty: 150')
    expect(classes(total)).toContain('whitespace-nowrap')
    expect(classes(total.parentElement?.parentElement)).toContain('flex-wrap')
    expect(classes(screen.getByText('NIFTY28MAR2420800CE'))).not.toContain('truncate')
    // v0.17.0 review L5: the symbol breaks only between its parts, never inside one.
    const symbol = screen.getByText('NIFTY28MAR2420800CE')
    expect(classes(symbol)).toContain('break-words')
    expect(symbol.className).not.toMatch(/overflow-wrap:anywhere/)
    expect([...symbol.childNodes].map((node) => node.nodeName)).toEqual([
      '#text',
      'WBR',
      '#text',
      'WBR',
      '#text',
    ])
    // L5: each side keeps its label, price and size together; the row wraps only between them,
    // with no separator to hang at a line's end.
    for (const side of ['Bid:', 'Ask:']) {
      const group = screen.getByText(side).parentElement
      expect(classes(group)).toContain('whitespace-nowrap')
      expect(classes(group)).not.toContain('flex-wrap')
      expect(classes(group?.parentElement)).toContain('max-md:flex-wrap')
    }
    expect(screen.queryByText('|')).toBeNull()
    for (const name of ['Place BUY Order', 'Cancel'])
      expect(classes(screen.getByRole('button', { name }))).toContain('whitespace-normal')
  })

  it('colours the side from --buy-solid and --sell-solid, and keeps no upstream green or red (M2)', async () => {
    render(<PlaceOrderDialog {...nifty} />)
    const place = () => screen.getByRole('button', { name: /^Place (BUY|SELL) Order$/ })
    expect(place().className).toContain('bg-[color:var(--buy-solid)]')
    await userEvent.click(screen.getByRole('button', { name: 'SELL' }))
    expect(place().className).toContain('bg-[color:var(--sell-solid)]')
    // Never colour alone: the side is a word in the title, on the button and in the line.
    expect(screen.getByRole('dialog')).toHaveAccessibleName(/Place Order -\s*SELL/)
    expect(screen.getByTestId('ticket-summary')).toHaveTextContent(/^SELL /)
    for (const file of ['PlaceOrderDialog.tsx', 'QuoteHeader.tsx', 'MarketDepthPanel.tsx']) {
      const source = readFileSync(join(process.cwd(), 'src/components/trading', file), 'utf8')
      expect(
        source.match(/(?:green|red|emerald|rose|purple|amber|pink|cyan|orange|blue)-\d{3}/g) ?? [],
        file
      ).toEqual([])
    }
  })
})

// SUDARSHAN v0.13.0 verify N1 and N2: one order however Place is pressed, and the line beside it
// says the price and the exchange the order carries.
describe('PlaceOrderDialog: one press, and the line is the order', () => {
  const sbin = {
    ...nifty,
    symbol: 'SBIN',
    exchange: 'NSE',
    action: 'SELL' as const,
    quantity: 1,
    lotSize: 1,
    product: 'CNC' as const,
    priceType: 'LIMIT' as const,
    price: 803,
  }

  beforeEach(() => {
    placeOrder.mockReset()
  })

  it('sends one order for three presses in one task, through a caller route (N1)', async () => {
    let answer: (value: { orderId: string }) => void = () => {}
    const place = vi.fn(
      () =>
        new Promise<{ orderId: string }>((resolve) => {
          answer = resolve
        })
    )
    const onSuccess = vi.fn()
    render(<PlaceOrderDialog {...sbin} place={place} onSuccess={onSuccess} />)
    const button = screen.getByRole('button', { name: 'Place SELL Order' })
    await act(async () => {
      button.click()
      button.click()
      button.click()
    })
    expect(place).toHaveBeenCalledTimes(1)
    await act(async () => {
      answer({ orderId: 'ORD-1' })
    })
    expect(onSuccess).toHaveBeenCalledTimes(1)
  })

  it('sends one order for three presses in one task, through the API (N1)', async () => {
    placeOrder.mockReturnValue(new Promise(() => {}))
    render(<PlaceOrderDialog {...sbin} />)
    const button = screen.getByRole('button', { name: 'Place SELL Order' })
    await act(async () => {
      button.click()
      button.click()
      button.click()
    })
    expect(placeOrder).toHaveBeenCalledTimes(1)
  })

  it('takes a second order after the first was refused (N1)', async () => {
    const place = vi.fn().mockRejectedValueOnce(new Error('Refused.')).mockResolvedValue({
      orderId: 'ORD-2',
    })
    render(<PlaceOrderDialog {...sbin} place={place} />)
    await userEvent.click(screen.getByRole('button', { name: 'Place SELL Order' }))
    await waitFor(() => expect(place).toHaveBeenCalledTimes(1))
    await userEvent.click(await screen.findByRole('button', { name: 'Place SELL Order' }))
    await waitFor(() => expect(place).toHaveBeenCalledTimes(2))
  })

  it('says a typed price on the tick, and sends that price though the box never blurred (N2)', async () => {
    const place = vi.fn().mockResolvedValue({ orderId: '1' })
    render(<PlaceOrderDialog {...sbin} place={place} />)
    const box = screen.getByRole('spinbutton', { name: 'Price' })
    // Typed, the box still focused: 803.127 is not a price the exchange takes.
    fireEvent.change(box, { target: { value: '803.127' } })
    const line = screen.getByTestId('ticket-summary')
    expect(line).toHaveTextContent('SELL 1 SBIN · LIMIT 803.15 · CNC')
    const button = screen.getByRole('button', { name: 'Place SELL Order' })
    await act(async () => {
      button.click()
    })
    expect(place).toHaveBeenCalledTimes(1)
    expect(place.mock.calls[0][0]).toMatchObject({ price: 803.15, exchange: 'NSE' })
  })

  it('names BSE in the line once it is picked in the ticket, and sends the order there (N2)', async () => {
    const place = vi.fn().mockResolvedValue({ orderId: '1' })
    render(<PlaceOrderDialog {...sbin} price={803.15} place={place} />)
    const line = screen.getByTestId('ticket-summary')
    expect(line).toHaveTextContent('SELL 1 SBIN · LIMIT 803.15 · CNC')
    await userEvent.click(screen.getByRole('combobox', { name: 'Exchange' }))
    await userEvent.click(await screen.findByRole('option', { name: 'BSE' }))
    expect(line).toHaveTextContent('SELL 1 SBIN on BSE · LIMIT 803.15 · CNC')
    const button = screen.getByRole('button', { name: 'Place SELL Order' })
    expect(button).toHaveAccessibleDescription('SELL 1 SBIN on BSE · LIMIT 803.15 · CNC')
    await userEvent.click(button)
    await waitFor(() => expect(place).toHaveBeenCalledTimes(1))
    expect(place.mock.calls[0][0]).toMatchObject({ exchange: 'BSE', price: 803.15, symbol: 'SBIN' })
  })

  it('names BSE in the line for a ticket opened on BSE, and sends the order there (N2)', async () => {
    const place = vi.fn().mockResolvedValue({ orderId: '1' })
    render(<PlaceOrderDialog {...sbin} exchange="BSE" price={803.15} place={place} />)
    expect(screen.getByTestId('ticket-summary')).toHaveTextContent(
      'SELL 1 SBIN on BSE · LIMIT 803.15 · CNC'
    )
    expect(screen.getByRole('button', { name: 'Place SELL Order' })).toHaveAccessibleDescription(
      'SELL 1 SBIN on BSE · LIMIT 803.15 · CNC'
    )
    await userEvent.click(screen.getByRole('button', { name: 'Place SELL Order' }))
    await waitFor(() => expect(place).toHaveBeenCalledTimes(1))
    expect(place.mock.calls[0][0]).toMatchObject({ exchange: 'BSE', price: 803.15 })
  })

  it('words the exchange only when it is not the usual one (N2)', () => {
    const base = {
      action: 'SELL' as const,
      quantity: 1,
      symbol: 'SBIN',
      priceType: 'LIMIT' as const,
      price: 803.127,
      trigger: 0,
      product: 'CNC',
      tickSize: 0.05,
    }
    const rest = (exchange?: string, usualExchange?: string) =>
      orderLine({ ...base, exchange, usualExchange }).rest
    expect(rest('NSE', 'NSE')).toBe('1 SBIN · LIMIT 803.15 · CNC')
    expect(rest('BSE', 'NSE')).toBe('1 SBIN on BSE · LIMIT 803.15 · CNC')
    // A share the ticket opened on BSE is still said: NSE is a share's usual exchange.
    expect(rest('BSE', 'BSE')).toBe('1 SBIN on BSE · LIMIT 803.15 · CNC')
    expect(rest('NSE', 'BSE')).toBe('1 SBIN on NSE · LIMIT 803.15 · CNC')
    expect(rest()).toBe('1 SBIN · LIMIT 803.15 · CNC')
    // A contract's exchange is its own: never named.
    expect(
      orderLine({ ...base, symbol: 'NIFTY28MAR2420800CE', exchange: 'NFO', usualExchange: 'NFO' })
        .rest
    ).toBe('1 NIFTY 20,800 CE · 28 Mar 2024 · LIMIT 803.15 · CNC')
  })

  // v0.26.0: beside Place the contract was its code, where a wrong strike or expiry costs money.
  it('names a contract in words beside Place, as the title does, and a share by its symbol', () => {
    const ticket = render(<PlaceOrderDialog {...nifty} symbol="NIFTY28MAR3320800CE" />)
    expect(screen.getByTestId('ticket-summary')).toHaveTextContent(
      /^BUY 150 \(2 lots\) NIFTY 20,800 CE · 28 Mar 2033 · MARKET · NRML$/
    )
    expect(screen.getByTestId('ticket-summary')).not.toHaveTextContent('NIFTY28MAR3320800CE')
    ticket.unmount()
    render(<PlaceOrderDialog {...sbin} />)
    expect(screen.getByTestId('ticket-summary')).toHaveTextContent(/ SBIN · /)
  })

  it('keeps the decimals a tick needs, in the line and in the price (N2)', () => {
    expect(tickDecimals(0.05)).toBe(2)
    expect(tickDecimals(1)).toBe(2)
    expect(tickDecimals(0.0025)).toBe(4)
    expect(tickDecimals(0)).toBe(2)
    expect(roundToTick(803.127, 0.05)).toBe(803.15)
    expect(roundToTick(83.4561, 0.0025)).toBe(83.455)
    expect(roundToTick(140.95000000000002, 0.05)).toBe(140.95)
    const line = orderLine({
      action: 'BUY',
      quantity: 1000,
      lots: 1,
      symbol: 'USDINR26NOVFUT',
      priceType: 'SL',
      price: 83.4561,
      trigger: 83.4474,
      product: 'NRML',
      tickSize: 0.0025,
      exchange: 'CDS',
      usualExchange: 'CDS',
    })
    expect(line.rest).toBe('1,000 (1 lot) USDINR26NOVFUT · SL-L 83.4550, trigger 83.4475 · NRML')
  })
})

describe('PlaceOrderDialog while the kill switch is on', () => {
  beforeEach(() => resetKillSwitchForTests())

  it('says on the ticket that a new order is refused, and disables nothing', () => {
    noteKillSwitch({ known: true, on: true }, 'on')
    render(<PlaceOrderDialog {...nifty} />)
    expect(screen.getByTestId('kill-switch-note')).toHaveTextContent(
      'Kill switch on: a new order is refused'
    )
    for (const button of screen.getAllByRole('button', { name: /buy/i })) {
      expect(button).toBeEnabled()
    }
  })

  it('says only that the sandbox is covered when the guard is at the sandbox stage', () => {
    noteKillSwitch({ known: true, on: true }, 'sandbox')
    render(<PlaceOrderDialog {...nifty} />)
    expect(screen.getByTestId('kill-switch-note')).toHaveTextContent(
      'for the sandbox only: Live orders are not checked'
    )
  })

  it('has no line while it is off', () => {
    noteKillSwitch({ known: true, on: false }, 'on')
    render(<PlaceOrderDialog {...nifty} />)
    expect(screen.queryByTestId('kill-switch-note')).toBeNull()
  })
})

describe('PlaceOrderDialog: size by risk (B4)', () => {
  beforeEach(() => {
    placeOrder.mockReset()
    localStorage.clear()
  })

  it('is folded until opened, then fills whole lots into the quantity and sends nothing', async () => {
    render(<PlaceOrderDialog {...nifty} />)
    // Folded: the quantity is still the ticket's one number box.
    expect(screen.getAllByRole('spinbutton')).toHaveLength(1)
    await userEvent.click(screen.getByRole('button', { name: 'Size by risk' }))
    await userEvent.type(screen.getByLabelText('Risk (₹)'), '4500')
    await userEvent.type(screen.getByLabelText('Stop price'), '80')
    // The last price is 100, so a stop at 80 is 20 a unit, 1,500 a lot of 75.
    expect(screen.getByTestId('risk-size')).toHaveTextContent(
      '3 lots (225) risk ₹4,500.00, 20.00 a unit to the stop'
    )
    await userEvent.click(screen.getByRole('button', { name: 'Set quantity to 3 lots' }))
    expect(screen.getByText('Total qty: 225')).toBeInTheDocument()
    expect(placeOrder).not.toHaveBeenCalled()
    expect(JSON.parse(localStorage.getItem('sudarshan-ticket-risk') ?? '{}')).toEqual({
      fno: 4500,
    })
  })

  it('says where a buy’s stop goes, and offers nothing to fill', async () => {
    render(<PlaceOrderDialog {...nifty} />)
    await userEvent.click(screen.getByRole('button', { name: 'Size by risk' }))
    await userEvent.type(screen.getByLabelText('Risk (₹)'), '4500')
    await userEvent.type(screen.getByLabelText('Stop price'), '120')
    expect(screen.getByText('For a buy, the stop goes below the price.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Set quantity/ })).toBeNull()
    expect(screen.getByText('Total qty: 150')).toBeInTheDocument()
  })

  it('opens with the sum last used for the segment on this phone', async () => {
    localStorage.setItem('sudarshan-ticket-risk', JSON.stringify({ fno: 3000 }))
    render(<PlaceOrderDialog {...nifty} />)
    await userEvent.click(screen.getByRole('button', { name: 'Size by risk' }))
    expect(screen.getByLabelText('Risk (₹)')).toHaveValue(3000)
  })
})

// SUDARSHAN M5.11 N17.4 (design F11): minus and plus beside the quantity, as price and trigger
// have. What they send is pinned against the golden bodies in PlaceOrderDialog.title.test.tsx.
describe('PlaceOrderDialog: the quantity steps (N17.4)', () => {
  it('steps one lot on a contract, in Lots and in Shares, never below one, and says it beside Place', async () => {
    render(<PlaceOrderDialog {...nifty} quantity={75} />)
    const box = screen.getByRole('spinbutton', { name: 'Quantity' })
    const lower = screen.getByRole('button', { name: 'Lower the quantity by one lot' })
    const raise = screen.getByRole('button', { name: 'Raise the quantity by one lot' })
    for (const step of [lower, raise]) expect(step.className).toMatch(/(^|\s)size-12(\s|$)/)
    expect(box).toHaveValue(1)
    await userEvent.click(lower)
    expect(box).toHaveValue(1)
    expect(screen.getByText('Total qty: 75')).toBeInTheDocument()
    await userEvent.click(raise)
    await userEvent.click(raise)
    expect(box).toHaveValue(3)
    expect(screen.getByText('Total qty: 225')).toBeInTheDocument()
    expect(screen.getByTestId('ticket-summary')).toHaveTextContent(/^BUY 225 \(3 lots\) /)
    await userEvent.click(screen.getByRole('button', { name: 'Shares' }))
    expect(box).toHaveValue(225)
    await userEvent.click(lower)
    expect(box).toHaveValue(150)
    expect(screen.getByTestId('ticket-summary')).toHaveTextContent(/^BUY 150 \(2 lots\) /)
  })

  it('steps one share in cash, and an empty box steps to one', async () => {
    render(<PlaceOrderDialog {...nifty} symbol="SBIN" exchange="NSE" lotSize={1} quantity={10} />)
    const box = screen.getByRole('spinbutton', { name: 'Quantity' })
    await userEvent.click(screen.getByRole('button', { name: 'Raise the quantity by one share' }))
    expect(box).toHaveValue(11)
    fireEvent.change(box, { target: { value: '' } })
    await userEvent.click(screen.getByRole('button', { name: 'Lower the quantity by one share' }))
    expect(box).toHaveValue(1)
    expect(screen.queryByRole('button', { name: /by one lot/ })).toBeNull()
  })

  it('sends nothing when stepped: only Place sends', async () => {
    placeOrder.mockReset()
    render(<PlaceOrderDialog {...nifty} />)
    for (const name of ['Raise the quantity by one lot', 'Lower the quantity by one lot'])
      await userEvent.click(screen.getByRole('button', { name }))
    expect(placeOrder).not.toHaveBeenCalled()
  })
})
