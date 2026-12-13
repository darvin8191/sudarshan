/**
 * M5.20 M6.9 N9.3: Stop, Target and Exit part on a position's sheet, and the card's cover line,
 * through the real Positions page at phone width. The order ticket is a stand-in that prints the
 * props it was opened with (the real one is exercised in positionOrders.ticket.test.tsx and
 * PositionActions.test.tsx): what matters here is what the page hands it, and that nothing is sent.
 */
import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Position } from '@/types/trading'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))

const api = vi.hoisted(() => ({
  getPositions: vi.fn(),
  getOrders: vi.fn(),
  getMultiQuotes: vi.fn(),
  closePosition: vi.fn(),
  closeAllPositions: vi.fn(),
  contractOf: vi.fn(),
}))
vi.mock('@/api/trading', () => ({
  tradingApi: {
    getPositions: (...args: unknown[]) => api.getPositions(...args),
    getOrders: (...args: unknown[]) => api.getOrders(...args),
    getMultiQuotes: (...args: unknown[]) => api.getMultiQuotes(...args),
    closePosition: (...args: unknown[]) => api.closePosition(...args),
    closeAllPositions: (...args: unknown[]) => api.closeAllPositions(...args),
  },
}))
vi.mock('@/sudarshan/watchlist/api', () => ({
  contractOf: (...args: unknown[]) => api.contractOf(...args),
}))
const auth = vi.hoisted(() => ({
  facts: {
    apiKey: 'test-api-key' as string | null,
    sessionChecked: true,
    brokerSessionExpired: false,
    user: { broker: 'upstox' },
  },
}))
vi.mock('@/stores/authStore', () => ({
  useAuthStore: Object.assign(() => auth.facts, { getState: () => auth.facts }),
}))
const theme = vi.hoisted(() => ({ appMode: 'live' }))
vi.mock('@/stores/themeStore', () => ({
  onModeChange: () => () => {},
  useThemeStore: (pick: (state: { appMode: string }) => unknown) => pick(theme),
}))
vi.mock('@/utils/toast', () => ({
  showToast: { success: vi.fn(), error: vi.fn(), info: vi.fn(), warning: vi.fn() },
}))

/** How often the page itself renders: it asks for the supported exchanges once a render. */
const page = vi.hoisted(() => ({ renders: 0 }))
vi.mock('@/hooks/useSupportedExchanges', () => ({
  useSupportedExchanges: () => {
    page.renders += 1
    return { isCrypto: false }
  },
}))

const calendar = vi.hoisted(() => ({
  isMarketOpen: () => true,
  isAnyMarketOpen: () => true,
  isLoading: false,
  error: null,
}))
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

// The real ticket streams its own quote and posts orders; what matters here is
// that Add opens it on the position's instrument, side, lot and product.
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
              `tick ${props.tickSize}`,
              `product ${props.product ?? 'default'}`,
              `${props.priceType} qty ${props.quantity} price ${props.price ?? '-'} trigger ${props.triggerPrice ?? '-'}`,
              props.fromPosition ? 'from a position' : 'plain',
              props.strategy,
            ].join(' '),
            createElement(
              'button',
              {
                type: 'button',
                onClick: () => (props.onOpenChange as (open: boolean) => void)(false),
              },
              'Close ticket'
            )
          )
        : null,
  }
})

import Positions from '@/pages/Positions'
import { resetSentForTests } from '@/sudarshan/books/sent'
import { renderBook, settle } from '@/test/bookPages'
import { fakeClock, frames } from '@/test/frames'
import { feed } from '@/test/marketDataHarness'
import { fakeScreen } from '@/test/screenWidth'

vi.setConfig({ testTimeout: 15_000 })

const CALL = 'NIFTY10DEC2625900CE'

/** Bought 65 at 110.00, as the cover vectors have it. */
const LONG = {
  symbol: CALL,
  exchange: 'NFO',
  product: 'MIS',
  quantity: 65,
  average_price: 110,
  ltp: 118,
  pnl: 520,
  pnlpercent: 7.27,
  day_buy_quantity: 65,
  day_sell_quantity: 0,
} as Position

const BUY = {
  symbol: CALL,
  exchange: 'NFO',
  action: 'BUY',
  quantity: 65,
  price: 0,
  trigger_price: 0,
  pricetype: 'MARKET',
  product: 'MIS',
  orderid: 'B1',
  order_status: 'complete',
  timestamp: '2026-12-07 09:20:00',
}
const STOP = {
  ...BUY,
  action: 'SELL',
  pricetype: 'SL',
  price: 87.1,
  trigger_price: 88,
  orderid: 'S1',
  order_status: 'trigger pending',
  timestamp: '2026-12-07 09:21:00',
}
const TARGET = {
  ...BUY,
  action: 'SELL',
  pricetype: 'LIMIT',
  price: 132,
  orderid: 'T1',
  order_status: 'open',
  timestamp: '2026-12-07 09:22:00',
}

const orders = (...rows: unknown[]) => ({ status: 'success', data: { orders: rows } })

async function renderPhone(position: Position, ...book: unknown[]) {
  api.getPositions.mockResolvedValue({ status: 'success', data: [position] })
  api.getOrders.mockResolvedValue(orders(...book))
  fakeScreen('phone')
  renderBook('/positions', <Positions />)
  await settle()
}

const user = () => userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
const card = () => screen.getByRole('button', { name: /NIFTY 25900 CE/ })
const sheet = () => screen.getByRole('dialog')
const ticket = () => screen.queryByRole('region', { name: 'Order ticket' })

beforeEach(() => {
  fakeClock()
  resetSentForTests()
  theme.appMode = 'live'
  frames.install()
  feed.reset()
  socket.clear()
  localStorage.clear()
  api.getPositions.mockReset()
  api.getOrders.mockReset()
  api.getMultiQuotes.mockReset().mockResolvedValue({ status: 'success', results: [] })
  api.closePosition.mockReset().mockResolvedValue({ status: 'success', message: 'Closed' })
  api.closeAllPositions.mockReset().mockResolvedValue({ status: 'success' })
  api.contractOf.mockReset().mockResolvedValue({ lotSize: 65, tickSize: 0.05 })
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe("a position's card says what protects it", () => {
  it('says "No stop" with a sign when no closing order works', async () => {
    await renderPhone(LONG, BUY)
    const line = card().querySelector('[data-cover]')
    expect(line).toHaveAttribute('data-cover', 'none')
    expect(line).toHaveTextContent('No stop')
    expect(line?.querySelector('svg')).not.toBeNull()
  })

  it('names the stop and the target with what each covers', async () => {
    await renderPhone(LONG, BUY, STOP, TARGET)
    expect(card().querySelector('[data-cover]')).toHaveTextContent(
      'Stop ₹88.00 for 65 · Target ₹132.00 for 65'
    )
    expect(card().querySelector('[data-cover]')).toHaveAttribute('data-cover', 'ok')
  })

  it('says how much of a larger position a stop covers', async () => {
    await renderPhone(
      { ...LONG, quantity: 130, day_buy_quantity: 130 } as Position,
      {
        ...BUY,
        quantity: 130,
      },
      STOP
    )
    expect(card().querySelector('[data-cover]')).toHaveTextContent('Stop ₹88.00 covers 65 of 130')
  })

  it('says nothing while the order book cannot be read: not checked is never "No stop"', async () => {
    api.getPositions.mockResolvedValue({ status: 'success', data: [LONG] })
    api.getOrders.mockResolvedValue({ status: 'error', message: 'no' })
    fakeScreen('phone')
    renderBook('/positions', <Positions />)
    await settle()
    expect(card().querySelector('[data-cover]')).toBeNull()
    await user().click(card())
    expect(within(sheet()).getByRole('button', { name: 'Stop' })).toBeDisabled()
    expect(within(sheet()).getByRole('button', { name: 'Target' })).toBeDisabled()
    expect(sheet()).toHaveTextContent('Your orders could not be read, so Stop and Target stay shut')
    api.getOrders.mockResolvedValue(orders(BUY))
    await user().click(within(sheet()).getByRole('button', { name: 'Try again' }))
    await settle()
    expect(within(sheet()).getByRole('button', { name: 'Stop' })).toBeEnabled()
  })

  it('follows a pushed order update at once, before any re-read', async () => {
    await renderPhone(LONG, BUY, STOP)
    expect(card().querySelector('[data-cover]')).toHaveTextContent('Stop ₹88.00 for 65')
    const reads = api.getOrders.mock.calls.length
    act(() => socket.fire('order_update', { orderid: 'S1', order_status: 'cancelled' }))
    expect(api.getOrders).toHaveBeenCalledTimes(reads)
    expect(card().querySelector('[data-cover]')).toHaveTextContent('No stop')
  })
})

describe("a position's sheet: Stop, Target and Exit part", () => {
  it('opens the order ticket filled in by the rule, and sends nothing by itself', async () => {
    const tap = user()
    await renderPhone(LONG, BUY)
    await tap.click(card())
    await tap.click(within(sheet()).getByRole('button', { name: 'Stop' }))
    expect(ticket()).toHaveTextContent(
      `SELL ${CALL} NFO lot 65 tick 0.05 product MIS SL qty 65 price 87.1 trigger 88 from a position Positions`
    )
    await tap.click(within(ticket() as HTMLElement).getByRole('button', { name: 'Close ticket' }))
    await tap.click(within(sheet()).getByRole('button', { name: 'Target' }))
    expect(ticket()).toHaveTextContent('SELL')
    expect(ticket()).toHaveTextContent('LIMIT qty 65 price 132 trigger -')
    await tap.click(within(ticket() as HTMLElement).getByRole('button', { name: 'Close ticket' }))
    await tap.click(within(sheet()).getByRole('button', { name: 'Exit part' }))
    // One lot at the last price the card shows.
    expect(ticket()).toHaveTextContent('LIMIT qty 65 price 118 trigger -')
    expect(api.closePosition).not.toHaveBeenCalled()
  })

  it('offers Modify, not a second stop, for a position already covered', async () => {
    const tap = user()
    await renderPhone(LONG, BUY, STOP)
    await tap.click(card())
    expect(within(sheet()).queryByRole('button', { name: 'Stop' })).toBeNull()
    // N14.2: it opens that stop's modify sheet over the position (PositionActions.test.tsx).
    expect(within(sheet()).getByRole('button', { name: 'Modify stop' })).toHaveAttribute(
      'aria-haspopup',
      'dialog'
    )
    expect(sheet()).toHaveTextContent('Stop: sell 65 if it falls to ₹88.00')
    expect(within(sheet()).getByRole('link', { name: 'Modify or cancel' })).toHaveAttribute(
      'href',
      '/orderbook?row=S1'
    )
    // The target is not covered: its ticket is still offered.
    expect(within(sheet()).getByRole('button', { name: 'Target' })).toBeEnabled()
  })

  it('sizes a stop for the part a working stop does not cover', async () => {
    const tap = user()
    await renderPhone(
      { ...LONG, quantity: 130, day_buy_quantity: 130 } as Position,
      {
        ...BUY,
        quantity: 130,
      },
      STOP
    )
    await tap.click(card())
    await tap.click(within(sheet()).getByRole('button', { name: 'Stop' }))
    expect(ticket()).toHaveTextContent('SL qty 65 price 87.1 trigger 88')
  })

  it('says the orders go to the sandbox in Analyze mode', async () => {
    theme.appMode = 'analyzer'
    await renderPhone(LONG, BUY)
    await user().click(card())
    for (const name of [/^Stop/, /^Target/, /^Exit part/]) {
      expect(within(sheet()).getByRole('button', { name })).toHaveTextContent('in the sandbox')
    }
  })

  it('offers none of the three while an exit for the position is on its way', async () => {
    const tap = user()
    let answer: (value: unknown) => void = () => {}
    api.closePosition.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    await renderPhone(LONG, BUY)
    await tap.click(card())
    await tap.click(within(sheet()).getByRole('button', { name: /^Exit(?! part)/ }))
    await tap.click(screen.getByRole('button', { name: 'Exit' }))
    await settle()
    await tap.click(card())
    for (const name of ['Stop', 'Target', 'Exit part']) {
      expect(within(sheet()).getByRole('button', { name })).toBeDisabled()
    }
    await act(async () => answer({ status: 'success', message: 'Closed' }))
  })
})

describe('a closing order left with no position behind it (N10.3)', () => {
  it('shows the card on the push that fills the target, before any re-read', async () => {
    await renderPhone(LONG, BUY, STOP, TARGET)
    expect(screen.queryByTestId('cover-card')).toBeNull()
    const reads = [api.getOrders.mock.calls.length, api.getPositions.mock.calls.length]
    act(() =>
      socket.fire('order_update', { orderid: 'T1', order_status: 'complete', filled_quantity: 65 })
    )
    // The positions row still says 65 held; the fill the order book now shows corrects it.
    expect([api.getOrders.mock.calls.length, api.getPositions.mock.calls.length]).toEqual(reads)
    const shown = screen.getByRole('region', { name: '1 order has no position behind it' })
    expect(shown).toHaveTextContent(
      'NIFTY 25900 CE is closed, but your SELL stop for 65 (trigger ₹88.00) is still working. If it triggers it opens a new short position.'
    )
    expect(within(shown).getByRole('button', { name: /^Cancel order/ })).toBeEnabled()
  })

  it('shows no card for a position with its stop and target both working', async () => {
    await renderPhone(LONG, BUY, STOP, TARGET)
    expect(screen.queryByTestId('cover-card')).toBeNull()
  })
})
