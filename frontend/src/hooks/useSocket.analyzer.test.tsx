/**
 * A refused order in Analyze mode (SUDARSHAN): the toast shows the server's own sentence after
 * the symbol, and never the word "Error", which reads as a fault the trader caused when it is
 * a limit the platform kept (the daily loss lock, the price band, the kill switch).
 *
 * v0.25.0 (the owner's Analyze session, 14 Dec): every sandbox order's toast is in a trader's
 * words. A stop placed from a position read "SELL Order Placed for Symbol: NIFTY15DEC2625900CE,
 * Qty: 130, Order ID: 26121442317723": a stop read as a plain sell, the contract as a code.
 */
import { renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const world = vi.hoisted(() => {
  const handlers = new Map<string, Array<(...args: unknown[]) => void>>()
  const socket = {
    on(event: string, handler: (...args: unknown[]) => void) {
      handlers.set(event, [...(handlers.get(event) ?? []), handler])
      return socket
    },
    off() {
      return socket
    },
  }
  return { handlers, socket, toast: { error: vi.fn(), success: vi.fn(), info: vi.fn() } }
})

vi.mock('socket.io-client', () => ({ io: () => world.socket }))
vi.mock('sonner', () => ({ toast: world.toast }))
vi.mock('@/sudarshan/books/sharedSocket', () => ({
  acquireSharedSocket: (make: () => unknown) => make(),
  releaseSharedSocket: () => {},
}))
vi.mock('@/sudarshan/books/orderAlerts', () => ({
  installOrderAlerts: () => () => {},
  noteAppCancelEvent: () => {},
}))
vi.mock('@/sudarshan/alerts/marketAlerts', () => ({ installMarketAlerts: () => {} }))

import { useAuthStore } from '@/stores/authStore'
import { fakeScreen } from '@/test/screenWidth'
import { useSocket } from './useSocket'

const wrapper = ({ children }: { children: ReactNode }) => <MemoryRouter>{children}</MemoryRouter>

function analyzerUpdate(symbol: string | undefined, message: string) {
  const fire = world.handlers.get('analyzer_update')?.[0]
  expect(fire).toBeTypeOf('function')
  fire?.({
    request: { api_type: 'placeorder', symbol, action: 'BUY' },
    response: { status: 'error', message },
  })
}

beforeEach(() => {
  world.handlers.clear()
  vi.clearAllMocks()
  vi.stubGlobal(
    'Audio',
    class {
      play = () => Promise.resolve()
    }
  )
  useAuthStore.setState({ isAuthenticated: true })
})
afterEach(() => {
  vi.unstubAllGlobals()
  // A test that answers the phone layout's question (`fakeScreen`) undoes it here.
  vi.restoreAllMocks()
})

describe('a refused order in Analyze mode', () => {
  it("shows only the server's sentence: no symbol and no Error in front", () => {
    // Backlog 2d (Analyzer session): it read "NIFTY17NOV2825200CE - Error: ...", then
    // "NIFTY17NOV2825200CE: ...".
    renderHook(() => useSocket(), { wrapper })
    analyzerUpdate('NIFTY17NOV2825200CE', 'Daily loss limit reached: new orders are locked.')
    // v0.12.0 review L6: the sentence is still alone on the first line; the symbol is the second,
    // so a refused TradingView alert says which order it was.
    // v0.25.0: with the id it shares with the order ticket's own toast for the same refusal.
    expect(world.toast.error).toHaveBeenCalledWith(
      'Daily loss limit reached: new orders are locked.',
      { id: 'sandbox-refusal::NIFTY17NOV2825200CE:BUY:', description: 'NIFTY17NOV2825200CE' }
    )
  })

  it('does not repeat a symbol the sentence already names', () => {
    renderHook(() => useSocket(), { wrapper })
    analyzerUpdate('SBIN', 'SBIN is not allowed for trading today.')
    expect(world.toast.error).toHaveBeenCalledWith('SBIN is not allowed for trading today.', {
      id: 'sandbox-refusal::SBIN:BUY:',
    })
  })

  it('names the symbol under a refusal that came as an order notification', () => {
    renderHook(() => useSocket(), { wrapper })
    world.handlers.get('order_notification')?.[0]?.({
      symbol: 'SBIN',
      status: 'error',
      message: 'The kill switch is on.',
    })
    expect(world.toast.error).toHaveBeenCalledWith('The kill switch is on.', {
      description: 'SBIN',
    })
  })

  it('names the symbol only when the server gave no sentence', () => {
    renderHook(() => useSocket(), { wrapper })
    analyzerUpdate('SBIN', '')
    expect(world.toast.error).toHaveBeenCalledWith('SBIN', { id: 'sandbox-refusal::SBIN:BUY:' })
  })

  it('shows the sentence alone when the order names no symbol, still in the error style', () => {
    renderHook(() => useSocket(), { wrapper })
    analyzerUpdate(undefined, 'The kill switch is on.')
    // v0.25.0: no shared toast for an order that names no contract; the ticket's always does.
    expect(world.toast.error).toHaveBeenCalledWith('The kill switch is on.')
  })
})

describe('a smart order that sent nothing, in Live mode', () => {
  it("shows the server's sentence alone, as Analyze mode shows the same answer", () => {
    // It read "SBIN: infoPositions Already Matched. No Action needed.": the symbol and the
    // status word glued in front of the sentence.
    renderHook(() => useSocket(), { wrapper })
    const fire = world.handlers.get('order_notification')?.[0]
    expect(fire).toBeTypeOf('function')
    fire?.({
      symbol: 'SBIN',
      status: 'info',
      message: 'Positions Already Matched. No Action needed.',
    })
    expect(world.toast.info).toHaveBeenCalledWith('Positions Already Matched. No Action needed.')
  })
})

/** An analyzer_update as the server sends it: the order's request and the sandbox's answer. */
function fireAnalyzer(request: Record<string, unknown>, response: Record<string, unknown>) {
  const fire = world.handlers.get('analyzer_update')?.[0]
  expect(fire).toBeTypeOf('function')
  fire?.({ request, response })
}

const CALL = 'NIFTY15DEC2625900CE'
const ORDER_ID = '26121442317723'
const CODES = ['Order Placed', 'Symbol:', 'Qty:', 'Order ID:', 'Size:', CALL, ORDER_ID]

/** The one toast shown, by its style; fails when another style showed one too. */
function onlyToast(style: 'success' | 'error' | 'info') {
  for (const other of ['success', 'error', 'info'] as const) {
    if (other !== style) expect(world.toast[other]).not.toHaveBeenCalled()
  }
  expect(world.toast[style]).toHaveBeenCalledTimes(1)
  return world.toast[style].mock.calls[0] as [string, { description?: string }?]
}

describe('a sandbox order in a trader words (v0.25.0, 14 Dec Analyze session)', () => {
  // The contract's year is named only when it is not this year's: India's date is fixed here.
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-14T11:43:00+05:30') })
  })
  afterEach(() => vi.useRealTimers())

  it('THE DEFECT: a stop placed from a position reads as a stop, the contract in words', () => {
    renderHook(() => useSocket(), { wrapper })
    // As place_order_service passes it on: the ticket's request (no api_type) and the answer.
    fireAnalyzer(
      {
        strategy: 'Python',
        symbol: CALL,
        exchange: 'NFO',
        action: 'SELL',
        quantity: 130,
        pricetype: 'SL',
        product: 'NRML',
        price: 81.65,
        trigger_price: 82.5,
      },
      { status: 'success', orderid: ORDER_ID, mode: 'analyze' }
    )
    const [text, more] = onlyToast('success')
    expect(text).toBe(
      'Sandbox: stop placed, sell 130 NIFTY 25,900 CE · 15 Dec if the price falls to 82.50, limit 81.65'
    )
    // Nothing under it: the sentence names the order, and the id never leads.
    expect(more).toBeUndefined()
    for (const code of CODES) expect(text).not.toContain(code)
  })

  it('says a market order is at market and a limit order its limit', () => {
    renderHook(() => useSocket(), { wrapper })
    const order = { symbol: CALL, exchange: 'NFO', action: 'BUY', quantity: '130', product: 'MIS' }
    fireAnalyzer(
      { ...order, pricetype: 'MARKET', price: 0, trigger_price: 0 },
      { status: 'success', orderid: ORDER_ID }
    )
    fireAnalyzer(
      { ...order, pricetype: 'LIMIT', price: '102', trigger_price: 0 },
      { status: 'success', orderid: '26121442317724' }
    )
    expect(world.toast.success.mock.calls).toEqual([
      ['Sandbox: order placed, buy 130 NIFTY 25,900 CE · 15 Dec at market'],
      ['Sandbox: order placed, buy 130 NIFTY 25,900 CE · 15 Dec, limit 102.00'],
    ])
  })

  it('says a buy stop waits for the price to rise, a share by its symbol, a later year by name', () => {
    renderHook(() => useSocket(), { wrapper })
    fireAnalyzer(
      {
        symbol: CALL,
        exchange: 'NFO',
        action: 'BUY',
        quantity: 65,
        pricetype: 'SL-M',
        trigger_price: 120,
      },
      { status: 'success', orderid: ORDER_ID }
    )
    fireAnalyzer(
      { symbol: 'SBIN', exchange: 'NSE', action: 'BUY', quantity: 10, pricetype: 'MARKET' },
      { status: 'success', orderid: ORDER_ID }
    )
    fireAnalyzer(
      {
        symbol: 'NIFTY29JUN2726000PE',
        exchange: 'NFO',
        action: 'SELL',
        quantity: 1950,
        pricetype: 'MARKET',
      },
      { status: 'success', orderid: ORDER_ID }
    )
    expect(world.toast.success.mock.calls).toEqual([
      ['Sandbox: stop placed, buy 65 NIFTY 25,900 CE · 15 Dec if the price rises to 120.00'],
      ['Sandbox: order placed, buy 10 SBIN at market'],
      ['Sandbox: order placed, sell 1,950 NIFTY 26,000 PE · 29 Jun 2027 at market'],
    ])
  })

  it('says a change as the order now stands, and a cancel without a code in its sentence', () => {
    renderHook(() => useSocket(), { wrapper })
    fireAnalyzer(
      {
        api_type: 'modifyorder',
        orderid: ORDER_ID,
        symbol: CALL,
        exchange: 'NFO',
        action: 'SELL',
        product: 'NRML',
        pricetype: 'SL',
        quantity: 130,
        price: 79.2,
        trigger_price: 80,
      },
      { status: 'success', orderid: ORDER_ID, message: 'Order modified successfully' }
    )
    fireAnalyzer(
      { api_type: 'cancelorder', orderid: ORDER_ID, strategy: 'Python' },
      { status: 'success', orderid: ORDER_ID, message: 'Order cancelled successfully' }
    )
    expect(world.toast.success.mock.calls).toEqual([
      [
        'Sandbox: stop changed, sell 130 NIFTY 25,900 CE · 15 Dec if the price falls to 80.00, limit 79.20',
        // v0.25.0: one toast with the page's own answer to the change (books/orderSends.ts).
        { id: `sandbox-change:${ORDER_ID}` },
      ],
      // The cancel's event names no contract, so its order id follows, small, as the only clue.
      [
        'Sandbox: order cancelled',
        { id: `sandbox-cancel:${ORDER_ID}`, description: `Order ID ${ORDER_ID}` },
      ],
    ])
  })

  it('names what a smart order sent, never the alert quantity, and an exit as one', () => {
    renderHook(() => useSocket(), { wrapper })
    const alert = {
      api_type: 'placesmartorder',
      strategy: 'TradingView',
      symbol: CALL,
      exchange: 'NFO',
      product: 'NRML',
      pricetype: 'MARKET',
      price: 0,
      trigger_price: 0,
    }
    // An exit alert (position size 0): its request's quantity is the alert's own.
    fireAnalyzer(
      { ...alert, action: 'SELL', quantity: 65, position_size: 0 },
      {
        status: 'success',
        orderid: ORDER_ID,
        sent: { action: 'SELL', quantity: 130, closes: true },
      }
    )
    fireAnalyzer(
      { ...alert, action: 'BUY', quantity: 130, position_size: 130 },
      { status: 'success', orderid: ORDER_ID, sent: { action: 'BUY', quantity: 65, closes: false } }
    )
    expect(world.toast.success.mock.calls).toEqual([
      ['Sandbox: exit placed, sell 130 NIFTY 25,900 CE · 15 Dec at market'],
      ['Sandbox: order placed, buy 65 NIFTY 25,900 CE · 15 Dec at market, for a position of 130'],
    ])
  })

  it('says how many of a split order were placed', () => {
    renderHook(() => useSocket(), { wrapper })
    fireAnalyzer(
      {
        api_type: 'splitorder',
        symbol: CALL,
        exchange: 'NFO',
        action: 'BUY',
        quantity: 1950,
        splitsize: 650,
        pricetype: 'MARKET',
        product: 'MIS',
      },
      {
        status: 'success',
        results: [
          { status: 'success', orderid: '1' },
          { status: 'success', orderid: '2' },
          { status: 'error', message: 'Quantity must be in multiples of lot size 65' },
        ],
      }
    )
    const [text, more] = onlyToast('success')
    expect(text).toBe('Sandbox: split order, buy 1,950 NIFTY 25,900 CE · 15 Dec at market')
    expect(more).toEqual({ description: '2 of 3 orders placed' })
  })

  it("says nothing for a read of an order's status, which is not an order", () => {
    renderHook(() => useSocket(), { wrapper })
    // It read "Order Placed - ID: ..." for every status read in Analyze mode.
    fireAnalyzer(
      { api_type: 'orderstatus', orderid: ORDER_ID, strategy: 'Python' },
      { status: 'success', mode: 'analyze', data: { orderid: ORDER_ID, order_status: 'complete' } }
    )
    expect(world.toast.success).not.toHaveBeenCalled()
    expect(world.toast.info).not.toHaveBeenCalled()
    expect(world.toast.error).not.toHaveBeenCalled()
  })

  it("shows a refusal's reason without an error code, the contract in words under it", () => {
    renderHook(() => useSocket(), { wrapper })
    fireAnalyzer(
      { api_type: 'placeorder', symbol: CALL, exchange: 'NFO', action: 'BUY', quantity: 60 },
      { status: 'error', message: 'Quantity must be in multiples of lot size 65', mode: 'analyze' }
    )
    fireAnalyzer(
      { api_type: 'placeorder', symbol: CALL, exchange: 'NFO', action: 'BUY', quantity: 65 },
      { status: 'error', message: 'UDAPI1150: The order quantity is above the freeze limit.' }
    )
    expect(world.toast.error.mock.calls).toEqual([
      [
        'Quantity must be in multiples of lot size 65',
        {
          id: 'sandbox-refusal:NFO:NIFTY15DEC2625900CE:BUY:60',
          description: 'NIFTY 25,900 CE · 15 Dec',
        },
      ],
      [
        'The order quantity is above the freeze limit.',
        {
          id: 'sandbox-refusal:NFO:NIFTY15DEC2625900CE:BUY:65',
          description: 'NIFTY 25,900 CE · 15 Dec',
        },
      ],
    ])
  })

  it("shares one toast with the order ticket's own answer to a refused order", () => {
    // It showed the sentence twice: the ticket's toast and this one (v0.25.0). The request as
    // place_order_service passes it on: the schema's reading of the ticket's order (a whole
    // quantity, a missing price as 0), and no api_type. The ticket's toast for the same refusal
    // carries this id (components/trading/PlaceOrderDialog.test.tsx).
    renderHook(() => useSocket(), { wrapper })
    fireAnalyzer(
      {
        strategy: 'chart-trading',
        exchange: 'NFO',
        symbol: 'NIFTY28MAR2420800CE',
        action: 'BUY',
        quantity: 150,
        pricetype: 'MARKET',
        product: 'NRML',
        price: 0.0,
        trigger_price: 0.0,
        disclosed_quantity: 0,
        underlying_ltp: null,
      },
      { status: 'error', message: 'Quantity must be in multiples of lot size 75', mode: 'analyze' }
    )
    expect(world.toast.error).toHaveBeenCalledWith('Quantity must be in multiples of lot size 75', {
      id: 'sandbox-refusal:NFO:NIFTY28MAR2420800CE:BUY:150',
      description: 'NIFTY 20,800 CE · 28 Mar 2024',
    })
    // A cancel's refusal shares one toast with the page's own answer to that cancel (v0.25.0,
    // books/orderSends.ts), keyed on its order, never with a placed order's.
    fireAnalyzer(
      { api_type: 'cancelorder', orderid: ORDER_ID },
      { status: 'error', message: 'This order was already cancelled.', mode: 'analyze' }
    )
    expect(world.toast.error).toHaveBeenLastCalledWith('This order was already cancelled.', {
      id: `sandbox-cancel:${ORDER_ID}`,
    })
    // Anything else but a plain order keeps a toast of its own.
    fireAnalyzer(
      { api_type: 'placesmartorder', strategy: 'TradingView', symbol: CALL, exchange: 'NFO' },
      { status: 'error', message: 'The kill switch is on.', mode: 'analyze' }
    )
    expect(world.toast.error).toHaveBeenLastCalledWith('The kill switch is on.', {
      description: 'NIFTY 25,900 CE · 15 Dec',
    })
  })
})

describe('Live order toasts are not changed by the sandbox words', () => {
  it('keeps the Live placed toast as it was (a pin: it passes before and after)', () => {
    renderHook(() => useSocket(), { wrapper })
    const fire = world.handlers.get('order_event')?.[0]
    expect(fire).toBeTypeOf('function')
    fire?.({ symbol: CALL, action: 'SELL', orderid: ORDER_ID, exchange: 'NFO', mode: 'live' })
    expect(world.toast.error).toHaveBeenCalledWith(
      `SELL Order Placed for Symbol: ${CALL}, Order ID: ${ORDER_ID}`
    )
  })
})

describe('a sandbox exit and a refusal naming its contract (v0.25.0)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-14T11:43:00+05:30') })
  })
  afterEach(() => vi.useRealTimers())

  it("says the app's own Exit as the sell it is, never its request's placeholder BUY", () => {
    renderHook(() => useSocket(), { wrapper })
    // As blueprints/orders.py's close route sends it in Analyze mode: a smart order to size 0
    // whose side and quantity are placeholders ("BUY", "0"); the answer says what went.
    fireAnalyzer(
      {
        api_type: 'placesmartorder',
        strategy: 'UI Exit Position',
        exchange: 'NFO',
        symbol: CALL,
        action: 'BUY',
        product_type: 'NRML',
        pricetype: 'MARKET',
        quantity: '0',
        price: '0',
        trigger_price: '0',
        disclosed_quantity: '0',
        position_size: '0',
      },
      {
        status: 'success',
        orderid: ORDER_ID,
        sent: { action: 'SELL', quantity: 130, closes: true },
      }
    )
    const [text] = onlyToast('success')
    // It read "BUY Order Placed for Symbol: NIFTY15DEC2625900CE, Qty: 0, Order ID: ...".
    expect(text).toBe('Sandbox: exit placed, sell 130 NIFTY 25,900 CE · 15 Dec at market')
  })

  it("says one position's close in words, and keeps Exit all's own count", () => {
    renderHook(() => useSocket(), { wrapper })
    const close = {
      api_type: 'closeposition',
      strategy: 'Python',
      exchange: 'NFO',
      product: 'NRML',
    }
    fireAnalyzer(
      { ...close, symbol: CALL },
      { status: 'success', orderid: ORDER_ID, message: `Position close order placed for ${CALL}` }
    )
    fireAnalyzer(close, { status: 'success', message: 'Closed 2 positions', closed_positions: 2 })
    expect(world.toast.success.mock.calls).toEqual([
      ['Sandbox: exit placed for NIFTY 25,900 CE · 15 Dec'],
      ['Closed 2 positions'],
    ])
  })

  it('writes the contract a refusal names as a code in words, and adds it under none', () => {
    renderHook(() => useSocket(), { wrapper })
    fireAnalyzer(
      {
        api_type: 'closeposition',
        strategy: 'Python',
        symbol: CALL,
        exchange: 'NFO',
        product: 'NRML',
      },
      { status: 'error', message: `No open position found for ${CALL}`, mode: 'analyze' }
    )
    const [text, more] = onlyToast('error')
    expect(text).toBe('No open position found for NIFTY 25,900 CE · 15 Dec')
    expect(more).toBeUndefined()
  })
})

describe('one toast for one result, and none that says what did not happen (v0.25.0)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-14T11:43:00+05:30') })
  })
  afterEach(() => vi.useRealTimers())

  /** The app's own Exit as blueprints/orders.py's close route sends it in Analyze mode. */
  const APP_EXIT = {
    api_type: 'placesmartorder',
    strategy: 'UI Exit Position',
    exchange: 'NFO',
    symbol: CALL,
    action: 'BUY',
    product_type: 'NRML',
    pricetype: 'MARKET',
    quantity: '0',
    price: '0',
    trigger_price: '0',
    disclosed_quantity: '0',
    position_size: '0',
  }

  it("shares the app's own Exit's toast with the page's answer to it, keyed on its position", () => {
    renderHook(() => useSocket(), { wrapper })
    fireAnalyzer(APP_EXIT, {
      status: 'success',
      orderid: ORDER_ID,
      sent: { action: 'SELL', quantity: 130, closes: true },
    })
    // The page says the same words with this id (books/orderSends.test.ts).
    expect(world.toast.success).toHaveBeenCalledWith(
      'Sandbox: exit placed, sell 130 NIFTY 25,900 CE · 15 Dec at market',
      { id: `sandbox-exit:NFO:${CALL}:NRML` }
    )
  })

  it('REVIEW M2: a TradingView exit alert from flat never reads "exit placed"', () => {
    // The v0.25.0 phone review's probe (frontend/src/review/sandboxToast.review.test.tsx): as
    // services/place_smart_order_service.py passes it on in Analyze mode, the alert's request
    // (apikey removed, api_type added) and the sandbox's answer, with no "sent" (nothing went).
    renderHook(() => useSocket(), { wrapper })
    fireAnalyzer(
      {
        api_type: 'placesmartorder',
        strategy: 'TradingView',
        symbol: CALL,
        exchange: 'NFO',
        action: 'SELL',
        quantity: '65',
        position_size: '0',
        product: 'NRML',
        pricetype: 'MARKET',
        price: '0',
        trigger_price: '0',
      },
      {
        status: 'success',
        message: 'No open position found. Not placing exit order.',
        mode: 'analyze',
      }
    )
    const all = [
      ...world.toast.success.mock.calls,
      ...world.toast.info.mock.calls,
      ...world.toast.error.mock.calls,
    ].map((call) => String(call[0]))
    expect(all.join(' | ')).not.toMatch(/exit placed|order placed/)
    // The sandbox's own sentence, in the info style, and which contract it was about.
    const [text, more] = onlyToast('info')
    expect(text).toBe('No open position found. Not placing exit order.')
    expect(more).toEqual({ description: 'NIFTY 25,900 CE · 15 Dec' })
  })

  it("says the app's own Exit from flat in the sandbox's words, once with the page's answer", () => {
    renderHook(() => useSocket(), { wrapper })
    fireAnalyzer(APP_EXIT, {
      status: 'success',
      message: 'No OpenPosition Found. Not placing Exit order.',
      mode: 'analyze',
    })
    expect(world.toast.info).toHaveBeenCalledWith(
      'No OpenPosition Found. Not placing Exit order.',
      { id: `sandbox-exit:NFO:${CALL}:NRML`, description: 'NIFTY 25,900 CE · 15 Dec' }
    )
    expect(world.toast.success).not.toHaveBeenCalled()
  })

  it('REVIEW L4: a split order none of whose orders went is a refusal, never green', () => {
    renderHook(() => useSocket(), { wrapper })
    // The server answers success even then (services/split_order_service.py).
    fireAnalyzer(
      {
        api_type: 'splitorder',
        symbol: CALL,
        exchange: 'NFO',
        action: 'BUY',
        quantity: 1300,
        splitsize: 650,
        pricetype: 'MARKET',
        product: 'MIS',
      },
      {
        status: 'success',
        mode: 'analyze',
        results: [
          { status: 'error', message: 'Insufficient funds. Add funds and try again.' },
          { status: 'error', message: 'Insufficient funds. Add funds and try again.' },
        ],
      }
    )
    const [text, more] = onlyToast('error')
    expect(text).toBe(
      'Sandbox: split order not placed, buy 1,300 NIFTY 25,900 CE · 15 Dec at market'
    )
    expect(more).toEqual({
      description: 'No order was placed: Insufficient funds. Add funds and try again.',
    })
  })

  it("counts Cancel all in the Orders page's words, once with its answer", () => {
    // It showed the sandbox's sentence beside the page's "Successfully canceled 2 orders".
    renderHook(() => useSocket(), { wrapper })
    fireAnalyzer(
      { api_type: 'cancelallorder' },
      {
        status: 'success',
        message: '2 orders cancelled.',
        canceled_orders: ['S1', 'S2'],
        failed_cancellations: [],
        mode: 'analyze',
      }
    )
    expect(world.toast.success).toHaveBeenCalledWith('2 orders cancelled.', {
      id: 'sudarshan-cancel-all-result',
    })
  })

  it('says Cancel all with nothing working in a neutral style, never as a success', () => {
    renderHook(() => useSocket(), { wrapper })
    fireAnalyzer(
      { api_type: 'cancelallorder' },
      {
        status: 'success',
        message: 'No open orders to cancel',
        canceled_orders: [],
        failed_cancellations: [],
        mode: 'analyze',
      }
    )
    const [text, more] = onlyToast('info')
    expect(text).toBe('No working orders to cancel.')
    expect(more).toEqual({ id: 'sudarshan-cancel-all-result' })
  })

  it('says a Cancel all that left an order working as a refusal, and its break in one toast', () => {
    renderHook(() => useSocket(), { wrapper })
    fireAnalyzer(
      { api_type: 'cancelallorder' },
      {
        status: 'success',
        message: '1 order cancelled; 1 could not be cancelled. Check Orders for it.',
        canceled_orders: ['S1'],
        failed_cancellations: [{ orderid: 'S2', message: 'This order was already cancelled.' }],
        mode: 'analyze',
      }
    )
    fireAnalyzer(
      { api_type: 'cancelallorder' },
      {
        status: 'error',
        message:
          "Cancel all is not confirmed: some cancels may have gone through. Check the orders' status before cancelling again.",
        mode: 'analyze',
      }
    )
    expect(world.toast.success).not.toHaveBeenCalled()
    // v0.25.0 phone review 2, M1: both stay long enough to read, the toaster's 3 s took them.
    expect(world.toast.error.mock.calls).toEqual([
      [
        '1 order cancelled; 1 could not be cancelled. Check Orders for it.',
        { id: 'sudarshan-cancel-all-result', duration: 12_000 },
      ],
      [
        "Cancel all is not confirmed: some cancels may have gone through. Check the orders' status before cancelling again.",
        { id: 'sudarshan-cancel-all-result', duration: 12_000 },
      ],
    ])
  })

  // v0.25.0 phone review 2, M1: on a phone at the screen's top the long warning lay over the
  // Orders page's Cancel all button; it rises from the foot there, as the page's own does.
  it('says a Cancel all that left an order working from a phone screen’s foot', () => {
    fakeScreen('phone')
    renderHook(() => useSocket(), { wrapper })
    fireAnalyzer(
      { api_type: 'cancelallorder' },
      {
        status: 'success',
        message: '1 order cancelled; 1 could not be cancelled. Check Orders for it.',
        canceled_orders: ['S1'],
        failed_cancellations: ['S2'],
        mode: 'analyze',
      }
    )
    expect(world.toast.error.mock.calls).toEqual([
      [
        '1 order cancelled; 1 could not be cancelled. Check Orders for it.',
        { id: 'sudarshan-cancel-all-result', duration: 12_000, position: 'bottom-center' },
      ],
    ])
  })
})
