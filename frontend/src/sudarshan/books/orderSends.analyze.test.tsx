/**
 * v0.25.0 (the v0.25.0 phone review's L7, left open by the words lanes): in Analyze mode a
 * modify, a cancel and the app's own Exit each showed two toasts, the page's ("Order modified:
 * <id>", "Cancel sent. ...", "Exit sent: sell 130 NIFTY 15 DEC 25900 CE") and the sandbox's own
 * (`analyzer_update`), the Exit's contract in two forms. The page now says an answer from the
 * sandbox in the sandbox's words and with its toast's id, so sonner shows one toast, whichever
 * speaks first. The page's sends (books/orderSends.ts) and the socket handler (hooks/useSocket.ts)
 * run here against one sonner, as in the app.
 */
import { renderHook } from '@testing-library/react'
import { AxiosError, AxiosHeaders } from 'axios'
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
  const toast = { success: vi.fn(), error: vi.fn(), info: vi.fn(), warning: vi.fn() }
  return { handlers, socket, toast }
})
const api = vi.hoisted(() => ({
  cancelOrder: vi.fn(),
  modifyOrder: vi.fn(),
  closePosition: vi.fn(),
}))

vi.mock('socket.io-client', () => ({ io: () => world.socket }))
vi.mock('sonner', () => ({ toast: world.toast }))
vi.mock('@/api/trading', () => ({ tradingApi: api }))
vi.mock('@/sudarshan/books/sharedSocket', () => ({
  acquireSharedSocket: (make: () => unknown) => make(),
  releaseSharedSocket: () => {},
}))
vi.mock('@/sudarshan/books/orderAlerts', () => ({
  installOrderAlerts: () => () => {},
  noteAppCancelEvent: () => {},
}))
vi.mock('@/sudarshan/alerts/marketAlerts', () => ({ installMarketAlerts: () => {} }))

import { useSocket } from '@/hooks/useSocket'
import { useAuthStore } from '@/stores/authStore'
import type { Order, Position } from '@/types/trading'
import { cancelOrderSend, closePositionSend, modifyOrderSend } from './orderSends'
import { NO_ANSWER } from './sendOutcome'

const wrapper = ({ children }: { children: ReactNode }) => <MemoryRouter>{children}</MemoryRouter>
const CALL = 'NIFTY15DEC2625900CE'
const IN_WORDS = 'NIFTY 25,900 CE · 15 Dec'
const ORDER_ID = '26121442317723'
type Style = keyof typeof world.toast

/** Every toast sonner was asked for, in order: its style, its words and its options. */
function asked(): Array<[Style, string, Record<string, unknown> | undefined]> {
  const all: Array<[Style, string, Record<string, unknown> | undefined, number]> = []
  for (const style of Object.keys(world.toast) as Style[]) {
    const calls = world.toast[style].mock.calls as Array<[string, Record<string, unknown>?]>
    world.toast[style].mock.invocationCallOrder.forEach((at, n) => {
      all.push([style, calls[n][0], calls[n][1], at])
    })
  }
  return all.sort((a, b) => a[3] - b[3]).map(([style, text, options]) => [style, text, options])
}

/** What sonner shows: a toast per id, as the last call with it left it, and one per call without. */
function shown() {
  const byId = new Map<unknown, [Style, string, Record<string, unknown> | undefined]>()
  const loose: Array<[Style, string, Record<string, unknown> | undefined]> = []
  for (const call of asked()) {
    if (call[2]?.id) byId.set(call[2].id, call)
    else loose.push(call)
  }
  return [...byId.values(), ...loose]
}

function fireAnalyzer(request: Record<string, unknown>, response: Record<string, unknown>) {
  const fire = world.handlers.get('analyzer_update')?.[0]
  expect(fire).toBeTypeOf('function')
  fire?.({ request, response })
}

function answered(status: number, data: unknown) {
  return new AxiosError('Request failed', 'ERR_BAD_RESPONSE', undefined, undefined, {
    status,
    statusText: '',
    headers: {},
    config: { headers: new AxiosHeaders() },
    data,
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
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-14T11:43:00+05:30') })
  renderHook(() => useSocket(), { wrapper })
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const STOP = {
  orderid: ORDER_ID,
  symbol: CALL,
  exchange: 'NFO',
  action: 'SELL',
  product: 'NRML',
  pricetype: 'SL',
  quantity: 130,
  price: 81.65,
  trigger_price: 82.5,
} as Order
const FORM = { pricetype: 'SL', quantity: 130, price: 79.2, trigger_price: 80 }
/** The change as blueprints/orders.py's modify route hands it on to the socket. */
const CHANGE_EVENT = {
  orderid: ORDER_ID,
  symbol: CALL,
  exchange: 'NFO',
  action: 'SELL',
  product: 'NRML',
  pricetype: 'SL',
  price: 79.2,
  quantity: 130,
  disclosed_quantity: 0,
  trigger_price: 80,
  api_type: 'modifyorder',
}
const CHANGED = {
  status: 'success',
  orderid: ORDER_ID,
  message: 'Order modified successfully',
  mode: 'analyze',
}
const CHANGED_WORDS = `Sandbox: stop changed, sell 130 ${IN_WORDS} if the price falls to 80.00, limit 79.20`

const LONG = {
  symbol: CALL,
  exchange: 'NFO',
  product: 'NRML',
  quantity: 130,
  average_price: 102,
  ltp: 110,
  pnl: 1040,
} as Position
/** The app's own Exit as blueprints/orders.py's close route hands it to the sandbox. */
const EXIT_EVENT = {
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
  api_type: 'placesmartorder',
}
const EXIT_ID = `sandbox-exit:NFO:${CALL}:NRML`

describe('a change in Analyze mode', () => {
  it('is one toast in the sandbox’s words, the page answering first', async () => {
    api.modifyOrder.mockResolvedValue(CHANGED)
    expect(await modifyOrderSend(STOP, FORM, () => {})).toBe('sent')
    fireAnalyzer(CHANGE_EVENT, CHANGED)
    // It said "Order modified: 26121442317723" beside the sandbox's own toast.
    expect(asked()).toEqual([
      ['success', CHANGED_WORDS, { id: `sandbox-change:${ORDER_ID}` }],
      ['success', CHANGED_WORDS, { id: `sandbox-change:${ORDER_ID}` }],
    ])
    expect(shown()).toHaveLength(1)
  })

  it('is one toast whichever speaks first', async () => {
    fireAnalyzer(CHANGE_EVENT, CHANGED)
    api.modifyOrder.mockResolvedValue(CHANGED)
    await modifyOrderSend(STOP, FORM, () => {})
    expect(shown()).toEqual([['success', CHANGED_WORDS, { id: `sandbox-change:${ORDER_ID}` }]])
  })

  it('refused by the sandbox is one toast, its sentence with the contract under it', async () => {
    const refused = {
      status: 'error',
      message:
        'This order has already filled, so nothing was changed. The fill is in the Trade Book.',
      mode: 'analyze',
    }
    api.modifyOrder.mockRejectedValue(answered(400, refused))
    expect(await modifyOrderSend(STOP, FORM, () => {})).toBe('refused')
    fireAnalyzer(CHANGE_EVENT, refused)
    expect(shown()).toEqual([
      ['error', refused.message, { id: `sandbox-change:${ORDER_ID}`, description: IN_WORDS }],
    ])
  })
})

describe('a cancel in Analyze mode', () => {
  const cancelled = {
    status: 'success',
    orderid: ORDER_ID,
    message: 'Order cancelled successfully',
    mode: 'analyze',
  }
  // As blueprints/orders.py's cancel route hands it on: the order id alone.
  const event = { orderid: ORDER_ID, api_type: 'cancelorder' }

  it('is one toast in the sandbox’s words', async () => {
    api.cancelOrder.mockResolvedValue(cancelled)
    expect(await cancelOrderSend(ORDER_ID, () => {})).toBe('sent')
    fireAnalyzer(event, cancelled)
    // It said "Cancel sent. The order shows as cancelled once Orders has it." beside it.
    expect(shown()).toEqual([
      [
        'success',
        'Sandbox: order cancelled',
        { id: `sandbox-cancel:${ORDER_ID}`, description: `Order ID ${ORDER_ID}` },
      ],
    ])
    expect(asked()).toHaveLength(2)
  })

  it('refused by the sandbox is one toast', async () => {
    const refused = {
      status: 'error',
      message: 'This order was already cancelled.',
      mode: 'analyze',
    }
    fireAnalyzer(event, refused)
    api.cancelOrder.mockRejectedValue(answered(400, refused))
    expect(await cancelOrderSend(ORDER_ID, () => {})).toBe('refused')
    expect(shown()).toEqual([
      ['error', 'This order was already cancelled.', { id: `sandbox-cancel:${ORDER_ID}` }],
    ])
  })

  it('that the sandbox broke on is one toast, said as not confirmed', async () => {
    const broke = {
      status: 'error',
      message:
        "This cancel is not confirmed: it may have gone through. Check the order's status before cancelling it again.",
      mode: 'analyze',
    }
    api.cancelOrder.mockRejectedValue(answered(500, broke))
    expect(await cancelOrderSend(ORDER_ID, () => {})).toBe('unconfirmed')
    fireAnalyzer(event, broke)
    expect(shown()).toHaveLength(1)
    expect(shown()[0][2]).toEqual({ id: `sandbox-cancel:${ORDER_ID}` })
  })

  it('with no answer at all keeps a toast of its own: the sandbox’s may be the answer', async () => {
    api.cancelOrder.mockRejectedValue(new AxiosError('timeout of 45000ms exceeded', 'ECONNABORTED'))
    expect(await cancelOrderSend(ORDER_ID, () => {})).toBe('unanswered')
    expect(asked()).toEqual([['warning', NO_ANSWER.cancel, undefined]])
  })
})

describe("the app's own Exit in Analyze mode", () => {
  it('is one toast, the contract named one way, as the sandbox says it', async () => {
    const placed = { status: 'success', orderid: ORDER_ID, mode: 'analyze' }
    api.closePosition.mockResolvedValue(placed)
    const answer = await closePositionSend(LONG, () => {})
    expect(answer).toEqual({ outcome: 'sent', orderids: [ORDER_ID] })
    // The sandbox's event names what it sent; the page's answer does not carry it.
    fireAnalyzer(EXIT_EVENT, { ...placed, sent: { action: 'SELL', quantity: 130, closes: true } })
    // It said "Exit sent: sell 130 NIFTY 15 DEC 25900 CE" beside "Sandbox: exit placed, ...".
    const words = `Sandbox: exit placed, sell 130 ${IN_WORDS} at market`
    expect(asked()).toEqual([
      ['success', words, { id: EXIT_ID }],
      ['success', words, { id: EXIT_ID }],
    ])
  })

  it('from flat says the sandbox’s own sentence once, never that an exit was sent', async () => {
    const none = {
      status: 'success',
      message: 'No OpenPosition Found. Not placing Exit order.',
      mode: 'analyze',
    }
    fireAnalyzer(EXIT_EVENT, none)
    api.closePosition.mockResolvedValue(none)
    await closePositionSend(LONG, () => {})
    expect(shown()).toEqual([['info', none.message, { id: EXIT_ID, description: IN_WORDS }]])
  })

  it('refused by the sandbox is one toast, the contract in words', async () => {
    const busy = {
      status: 'error',
      message: `Another order for ${CALL} is still being processed. Try again in a moment.`,
      mode: 'analyze',
    }
    api.closePosition.mockRejectedValue(answered(409, busy))
    expect(await closePositionSend(LONG, () => {})).toBe('placing')
    fireAnalyzer(EXIT_EVENT, busy)
    expect(shown()).toEqual([
      [
        'error',
        `Another order for ${IN_WORDS} is still being processed. Try again in a moment.`,
        { id: EXIT_ID },
      ],
    ])
  })
})

describe('in Live mode the page speaks alone, in a trader’s words', () => {
  it('names a change as the order now stands, never its id first', async () => {
    api.modifyOrder.mockResolvedValue({ status: 'success', orderid: ORDER_ID })
    await modifyOrderSend(STOP, FORM, () => {})
    // It read "Order modified: 26121442317723".
    expect(asked()).toEqual([
      [
        'success',
        `Change sent: sell 130 ${IN_WORDS} if the price falls to 80.00, limit 79.20`,
        undefined,
      ],
    ])
  })

  it('names the Exit’s contract as every toast does, and keeps the cancel’s sentence', async () => {
    api.closePosition.mockResolvedValue({ status: 'success', orderid: ORDER_ID })
    await closePositionSend({ ...LONG, quantity: -1950 } as Position, () => {})
    api.cancelOrder.mockResolvedValue({ status: 'success', orderid: ORDER_ID })
    await cancelOrderSend(ORDER_ID, () => {})
    expect(asked()).toEqual([
      // It read "Exit sent: buy 1,950 NIFTY 15 DEC 25900 CE". Under its order's id since v0.26.0:
      // the server's event says the same exit, and the two are one toast.
      ['success', `Exit sent: buy 1,950 ${IN_WORDS}`, { id: `live-order:${ORDER_ID}` }],
      ['success', 'Cancel sent. The order shows as cancelled once Orders has it.', undefined],
    ])
  })
})
