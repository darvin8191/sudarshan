/**
 * A Live order's and a Live exit's toasts, from the server's events (v0.26.0). An Exit from the app
 * showed two, the page's "Exit sent: sell 65 ..." and the event's "Position close order placed
 * successfully."; a placed order read "SELL Order Placed for Symbol: ..., Order ID: ...", in the
 * style of a refusal, beside Holdings' own. Each pair is one toast now, in the page's words,
 * whichever comes first.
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
  /** What a trader sees: one line per id, the last thing said under it; one per toast without. */
  const shown = new Map<string, string>()
  let alone = 0
  const say = (style: string) => (text: string, options?: { id?: string }) => {
    shown.set(options?.id ?? `alone-${++alone}`, `${style}: ${text}`)
  }
  const toast = {
    success: vi.fn(say('success')),
    error: vi.fn(say('error')),
    warning: vi.fn(say('warning')),
    info: vi.fn(say('info')),
    dismiss: vi.fn((id: string) => shown.delete(id)),
  }
  return { handlers, socket, shown, toast, api: { closePosition: vi.fn() } }
})
vi.mock('socket.io-client', () => ({ io: () => world.socket }))
vi.mock('sonner', () => ({ toast: world.toast }))
vi.mock('@/api/trading', () => ({ tradingApi: world.api }))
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
import { useThemeStore } from '@/stores/themeStore'
import { modifyHeldNow } from '@/sudarshan/books/modifyHold'
import { closePositionSend } from '@/sudarshan/books/orderSends'
import { noteModifyBook, resetSentForTests } from '@/sudarshan/books/sent'
import type { Position } from '@/types/trading'
import { useSocket } from './useSocket'

const CALL = 'NIFTY15DEC2625900CE'
const ID = '26121442317723'
const LONG = { symbol: CALL, exchange: 'NFO', product: 'NRML', quantity: 65 } as Position
const wrapper = ({ children }: { children: ReactNode }) => <MemoryRouter>{children}</MemoryRouter>
const fire = (event: string, data: unknown) => world.handlers.get(event)?.[0]?.(data)
const seen = () => [...world.shown.values()]

/** As subscribers/socketio_subscriber.py `on_position_closed` sends it for the app's Exit. */
const CLOSED = {
  status: 'success',
  message: 'Position close order placed successfully.',
  mode: 'live',
  symbol: CALL,
  exchange: 'NFO',
  product: 'NRML',
  orderid: ID,
  sent: { action: 'SELL', quantity: 65 },
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-14T11:43:00+05:30') })
  world.handlers.clear()
  world.shown.clear()
  resetSentForTests()
  vi.clearAllMocks()
  world.api.closePosition.mockResolvedValue({
    status: 'success',
    message: 'Position close order placed successfully.',
    orderid: ID,
  })
  vi.stubGlobal(
    'Audio',
    class {
      play = () => Promise.resolve()
    }
  )
  useAuthStore.setState({ isAuthenticated: true })
  renderHook(() => useSocket(), { wrapper })
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('an Exit in Live shows one toast', () => {
  const ONE = ['success: Exit sent: sell 65 NIFTY 25,900 CE · 15 Dec']

  it('when the server’s event comes before the answer', async () => {
    fire('close_position_event', CLOSED)
    expect(seen()).toEqual(ONE)
    await closePositionSend(LONG, () => {})
    expect(seen()).toEqual(ONE)
  })

  it('when the answer comes first', async () => {
    await closePositionSend(LONG, () => {})
    fire('close_position_event', CLOSED)
    expect(seen()).toEqual(ONE)
  })

  it('names the position for an exit sent from elsewhere, and keeps Exit all’s own sentence', () => {
    fire('close_position_event', { ...CLOSED, sent: undefined })
    expect(seen()).toEqual(['success: Exit sent: NIFTY 25,900 CE · 15 Dec'])
    world.shown.clear()
    fire('close_position_event', {
      status: 'success',
      message: 'All Open Positions SquaredOff',
      mode: 'live',
    })
    expect(seen()).toEqual(['success: All Open Positions SquaredOff'])
  })
})

/** E53: `sudarshan/books/mode_told.py`. */
describe('the app switched on another device or in Telegram', () => {
  afterEach(() => useThemeStore.setState({ appMode: 'live' }))

  it('turns the page and says so, once', () => {
    useThemeStore.setState({ appMode: 'analyzer' })
    fire('app_mode_changed', { analyze_mode: false })
    fire('app_mode_changed', { analyze_mode: false })
    expect(useThemeStore.getState().appMode).toBe('live')
    expect(world.toast.warning).toHaveBeenCalledOnce()
    expect(world.toast.warning).toHaveBeenCalledWith(
      'The app is in Live mode now',
      expect.objectContaining({
        description: 'Switched on another device or in Telegram. Orders go to your broker.',
      })
    )
    fire('app_mode_changed', { analyze_mode: true })
    expect(useThemeStore.getState().appMode).toBe('analyzer')
    expect(seen()).toEqual(['info: The app is in Analyze mode now'])
  })

  it('is asked for as the connection comes, and comes back: what it missed is not told again', () => {
    const ask = vi.spyOn(useThemeStore.getState(), 'syncAppMode').mockResolvedValue()
    fire('connect', undefined)
    fire('connect', undefined)
    expect(ask).toHaveBeenCalledTimes(2)
  })
})

/** M6.9, v0.29.0: `sudarshan/books/stop_told.py`. */
describe('what became of the close of a scalping stop', () => {
  const where = { symbol: CALL, exchange: 'NFO', product: 'MIS', cleared: true }
  const says = 'Your stop on NIFTY 25900 CE as MIS was hit at 95.00 (10:32:05).'

  it('is said on whatever page is open, once, and long enough to act on', () => {
    fire('scalping_sl_update', { ...where, says, tone: 'warning' })
    fire('scalping_sl_update', { ...where, says, tone: 'warning' })
    expect(seen()).toEqual([`warning: ${says}`])
    expect(world.toast.warning.mock.calls[0][1]).toMatchObject({ duration: 30_000 })
  })

  it('the last word on a stop takes the place of the one before, another stop has its own', () => {
    fire('scalping_sl_update', { ...where, cleared: false, says: 'It was refused.', tone: 'error' })
    fire('scalping_sl_update', { ...where, says: 'It has gone out after all.', tone: 'success' })
    fire('scalping_sl_update', { ...where, product: 'NRML', says: 'Not done.', tone: 'a new one' })
    expect(seen()).toEqual(['success: It has gone out after all.', 'warning: Not done.'])
  })

  it('a stop that moved, or that went, is not', () => {
    fire('scalping_sl_update', { ...where, cleared: false, current_sl: 96 })
    fire('scalping_sl_update', where)
    fire('scalping_sl_update', undefined)
    expect(seen()).toEqual([])
  })
})

describe('a placed order in Live', () => {
  it('says what was placed, the contract in words, no order id, never as a refusal', () => {
    fire('order_event', {
      symbol: CALL,
      action: 'SELL',
      orderid: ID,
      exchange: 'NFO',
      price_type: 'SL',
      product_type: 'NRML',
      mode: 'live',
      quantity: 65,
      price: 87.1,
      trigger_price: 88,
    })
    expect(seen()).toEqual([
      'success: Stop placed: sell 65 NIFTY 25,900 CE · 15 Dec if the price falls to 88.00, limit 87.10',
    ])
    expect(world.toast.error).not.toHaveBeenCalled()
  })

  it('that names nothing says where to look, still with no id', () => {
    fire('order_event', { symbol: '', action: '', orderid: ID, mode: 'live' })
    expect(seen()).toEqual(['success: Order placed. See it in Orders.'])
  })
})

// F4 of the v0.25.0 review: the push reaches every tab, so a change sent from the phone holds the
// laptop's Modify as well, until its own book shows it. No toast: nobody here sent it.
describe('an order changed in another tab or on another device', () => {
  const STOP = {
    orderid: 'S1',
    order_status: 'trigger pending',
    quantity: 65,
    price: 87.1,
    trigger_price: 88,
  }
  const words = (sandbox: boolean) => modifyHeldNow(sandbox, 'S1')

  it('holds the order’s Modify here from the server’s push, in Live and in the sandbox', () => {
    noteModifyBook(false, [STOP])
    noteModifyBook(true, [STOP])
    fire('modify_order_event', { status: 'success', orderid: 'S1', mode: 'live' })
    expect(words(false)).toContain('Just changed from another tab, device or strategy')
    expect(words(true)).toBeNull()
    expect(seen()).toEqual([])
    noteModifyBook(false, [{ ...STOP, trigger_price: 90 }])
    expect(words(false)).toBeNull()

    fire('analyzer_update', {
      request: { api_type: 'modifyorder', orderid: 'S1', symbol: CALL, exchange: 'NFO' },
      response: { status: 'success', orderid: 'S1', mode: 'analyze' },
    })
    expect(words(true)).toContain('Just changed from another tab, device or strategy')
    expect(words(false)).toBeNull()
  })

  it('holds nothing for a change the sandbox refused, or any other order news', () => {
    noteModifyBook(true, [STOP])
    fire('analyzer_update', {
      request: { api_type: 'modifyorder', orderid: 'S1', symbol: CALL, exchange: 'NFO' },
      response: { status: 'error', message: 'Order already complete', mode: 'analyze' },
    })
    fire('analyzer_update', {
      request: { api_type: 'orderstatus', orderid: 'S1' },
      response: { status: 'success', mode: 'analyze' },
    })
    expect(words(true)).toBeNull()
  })
})
