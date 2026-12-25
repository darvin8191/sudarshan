/**
 * The order book on a phone (M6.9), through the real OrderBook page at 390px:
 * a card per order with its side and status in words and icons, filled of
 * ordered, the price it works at, the last price of a working order tick by
 * tick, filter chips, and a sheet whose Modify, Cancel and Cancel all are the
 * page's own. A rejection says the broker's reason. Back closes what is open.
 */
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Order } from '@/types/trading'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))

const api = vi.hoisted(() => ({
  getOrders: vi.fn(),
  // N14.4: the positions the page reads beside its book; unread unless a test says otherwise.
  getPositions: vi.fn(),
  getMultiQuotes: vi.fn(),
  cancelOrder: vi.fn(),
  cancelAllOrders: vi.fn(),
  modifyOrder: vi.fn(),
  contractOf: vi.fn(),
}))
// B2: the sheet reads the lot size for Repeat; the ticket it opens says what it was opened with.
vi.mock('@/sudarshan/watchlist/api', () => ({
  contractOf: (...args: unknown[]) => api.contractOf(...args),
}))
vi.mock('@/components/trading/PlaceOrderDialog', async (importOriginal) => {
  const { createElement } = await import('react')
  // The ticket's own tick rounding, which Repeat uses for the price it copies (TD5), and the
  // rest of what it exports (the modify sheet's outcome line reads its tick decimals, N14.1).
  const actual = await importOriginal<typeof import('@/components/trading/PlaceOrderDialog')>()
  return {
    ...actual,
    PlaceOrderDialog: (props: Record<string, unknown>) =>
      props.open
        ? createElement(
            'section',
            { 'aria-label': 'Order ticket' },
            [
              props.action,
              props.symbol,
              props.exchange,
              `qty ${props.quantity}`,
              `lot ${props.lotSize}`,
              `product ${props.product}`,
              `strategy ${props.strategy}`,
              `type ${props.priceType ?? 'MARKET'}`,
              `price ${props.price ?? '-'}`,
              `trigger ${props.triggerPrice ?? '-'}`,
            ].join(' ')
          )
        : null,
  }
})
vi.mock('@/api/trading', () => ({
  tradingApi: {
    getOrders: (...args: unknown[]) => api.getOrders(...args),
    getPositions: (...args: unknown[]) => api.getPositions(...args),
    getMultiQuotes: (...args: unknown[]) => api.getMultiQuotes(...args),
    getQuotes: vi.fn().mockResolvedValue({ status: 'success', data: {} }),
    getDepth: vi.fn().mockResolvedValue({ status: 'success', data: { bids: [], asks: [] } }),
    cancelOrder: (...args: unknown[]) => api.cancelOrder(...args),
    cancelAllOrders: (...args: unknown[]) => api.cancelAllOrders(...args),
    modifyOrder: (...args: unknown[]) => api.modifyOrder(...args),
  },
}))
vi.mock('@/components/trading/GttTab', async () => {
  const { createElement } = await import('react')
  return {
    // B1: on a phone the GTT tab is cards (GttCards.test.tsx has them).
    default: ({ cards }: { cards?: boolean }) =>
      createElement('p', null, cards ? 'GTT book as cards' : 'GTT book, as upstream shows it'),
  }
})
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
vi.mock('@/hooks/useSupportedExchanges', () => ({
  useSupportedExchanges: () => ({ isCrypto: false }),
}))
vi.mock('@/utils/toast', () => ({
  showToast: { success: vi.fn(), error: vi.fn(), info: vi.fn(), warning: vi.fn() },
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

import OrderBook from '@/pages/OrderBook'
import { notePushedFrame, resetOrderMemoryForTests } from '@/sudarshan/books/orderFold'
import { resetSentForTests } from '@/sudarshan/books/sent'
import {
  back,
  expectAvailable,
  expectUnavailable,
  openDialog,
  pass,
  renderBook,
  settle,
  where,
} from '@/test/bookPages'
import { fakeClock, frames } from '@/test/frames'
import { feed } from '@/test/marketDataHarness'
import { fakeScreen } from '@/test/screenWidth'
import { EVERY_CANCEL_SENT, NOTHING_TO_CANCEL, ORDERS_NOT_READ, READING_ORDERS } from './OrderCards'

vi.setConfig({ testTimeout: 15_000 })

const CALL = 'NIFTY27OCT2625900CE'
const PUT = 'NIFTY27OCT2625800PE'

const WORKING = {
  symbol: CALL,
  exchange: 'NFO',
  action: 'SELL',
  quantity: 65,
  price: 168,
  trigger_price: 0,
  pricetype: 'LIMIT',
  product: 'MIS',
  orderid: '1001',
  order_status: 'open',
  timestamp: '2026-10-20 10:41:51',
  filled_quantity: 0,
  pending_quantity: 65,
} as Order
const STOP = {
  symbol: PUT,
  exchange: 'NFO',
  action: 'SELL',
  quantity: 65,
  price: 95,
  trigger_price: 96,
  pricetype: 'SL',
  product: 'MIS',
  orderid: '1002',
  order_status: 'trigger pending',
  timestamp: '2026-10-20 10:30:00',
} as Order
const FILLED = {
  symbol: CALL,
  exchange: 'NFO',
  action: 'BUY',
  quantity: 65,
  price: 0,
  trigger_price: 0,
  pricetype: 'MARKET',
  product: 'MIS',
  orderid: '1003',
  order_status: 'complete',
  average_price: 142.5,
  filled_quantity: 65,
  timestamp: '2026-10-20 10:12:18',
} as Order
const REFUSED = {
  symbol: 'BANKNIFTY27OCT2658000CE',
  exchange: 'NFO',
  action: 'BUY',
  quantity: 30,
  price: 310,
  trigger_price: 305,
  pricetype: 'SL',
  product: 'MIS',
  orderid: '1004',
  order_status: 'rejected',
  rejection_reason: 'RMS:Margin Exceeds,Required:14250.00, Available:9120.55',
  timestamp: '2026-10-20 09:22:13',
} as Order
const CANCELLED = {
  symbol: 'SBIN',
  exchange: 'NSE',
  action: 'BUY',
  quantity: 100,
  price: 800,
  trigger_price: 0,
  pricetype: 'LIMIT',
  product: 'CNC',
  orderid: '1005',
  order_status: 'cancelled',
  filled_quantity: 40,
  timestamp: '2026-10-20 09:15:30',
} as Order

const ALL = [CANCELLED, FILLED, WORKING, REFUSED, STOP]

/** A working order as Upstox's REST book has it (M6.9): no fill fields. */
const UPSTOX_WORKING = {
  symbol: CALL,
  exchange: 'NFO',
  action: 'SELL',
  quantity: 65,
  price: 168,
  trigger_price: 0,
  pricetype: 'LIMIT',
  product: 'MIS',
  orderid: '1001',
  order_status: 'open',
  timestamp: '2026-10-20 10:41:51',
} as Order

/** A frame as the shell and the page both receive it. */
function push(frame: Record<string, unknown>) {
  const full = { mode: 'live', ...frame }
  // As the shell's order-alert listener does for every frame (orderAlerts.ts).
  notePushedFrame(full)
  act(() => socket.fire('order_update', full))
}

/** Let the re-read behind an order event land (useBookSync), with the book still behind. */
async function reread() {
  const before = api.getOrders.mock.calls.length
  await pass(3_000)
  await settle()
  expect(api.getOrders.mock.calls.length).toBeGreaterThan(before)
}

function book(...orders: Order[]) {
  return {
    status: 'success',
    data: {
      orders,
      statistics: {
        total_buy_orders: 0,
        total_sell_orders: 0,
        total_completed_orders: 0,
        total_open_orders: 0,
        total_rejected_orders: 0,
      },
    },
  }
}

async function renderPhone(...orders: Order[]) {
  api.getOrders.mockResolvedValue(book(...orders))
  fakeScreen('phone')
  const view = renderBook('/orderbook', <OrderBook />)
  await settle()
  return view
}

function orderCard(orderid: string) {
  const item = document.querySelector(`li[data-order="${orderid}"]`)
  if (!item) throw new Error(`no card for order ${orderid}`)
  return within(item as HTMLElement).getByRole('button')
}

function shownOrders(): string[] {
  return [...document.querySelectorAll('li[data-order]')].map(
    (item) => item.getAttribute('data-order') ?? ''
  )
}

function user() {
  return userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
}

beforeEach(() => {
  fakeClock()
  frames.install()
  feed.reset()
  socket.clear()
  resetOrderMemoryForTests()
  resetSentForTests()
  theme.appMode = 'live'
  api.getOrders.mockReset()
  api.getPositions.mockReset().mockResolvedValue({ status: 'error', message: 'not read here' })
  api.getMultiQuotes.mockReset().mockResolvedValue({ status: 'success', results: [] })
  api.cancelOrder.mockReset().mockResolvedValue({ status: 'success' })
  api.cancelAllOrders.mockReset().mockResolvedValue({ status: 'success', message: 'Done' })
  api.modifyOrder.mockReset().mockResolvedValue({ status: 'success' })
  api.contractOf.mockReset().mockResolvedValue({ lotSize: 65, tickSize: 0.05 })
  localStorage.clear()
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('Order book on a phone: the cards', () => {
  it('shows each order newest first, its side and status in words and icons', async () => {
    await renderPhone(...ALL)
    expect(screen.queryByRole('table')).toBeNull()
    expect(shownOrders()).toEqual(['1001', '1002', '1003', '1004', '1005'])

    const working = orderCard('1001')
    expect(working).toHaveTextContent('SELL')
    expect(working).toHaveTextContent('NIFTY 25,900 CE')
    expect(working).toHaveTextContent('NFO · 27 Oct 2026 · MIS')
    expect(working).toHaveTextContent('10:41:51')
    // Nothing filled yet: the quantity alone, never "0/65".
    expect(working).toHaveTextContent('65 · Limit 168.00')
    expect(working).not.toHaveTextContent('0/65')

    const chip = (orderid: string) =>
      orderCard(orderid).querySelector('[data-status]') as HTMLElement
    expect(chip('1001')).toHaveTextContent('OPEN')
    expect(chip('1001')).toHaveClass('text-[color:var(--warning-text)]')
    expect(chip('1002')).toHaveTextContent('TRIGGER PENDING')
    expect(chip('1002')).toHaveClass('text-[color:var(--warning-text)]')
    expect(chip('1003')).toHaveTextContent('COMPLETE')
    expect(chip('1003')).toHaveClass('text-[color:var(--up)]')
    expect(chip('1004')).toHaveTextContent('REJECTED')
    expect(chip('1004')).toHaveClass('text-[color:var(--down)]')
    expect(chip('1005')).toHaveTextContent('CANCELLED')
    expect(chip('1005')).toHaveClass('text-[color:var(--neutral)]')
    // Every chip has its icon as well as its word.
    for (const orderid of ['1001', '1002', '1003', '1004', '1005']) {
      expect(chip(orderid).querySelector('svg')).not.toBeNull()
    }

    expect(orderCard('1002')).toHaveTextContent('Trigger 96.00 · Limit 95.00')
    expect(orderCard('1003')).toHaveTextContent('65/65 · Market · Avg 142.50')
    expect(orderCard('1005')).toHaveTextContent('40/100 · Limit 800.00')
  })

  it('shows the last price of a working order only, tick by tick', async () => {
    await renderPhone(WORKING, FILLED)
    act(() => {
      feed.push(CALL, 'NFO', { ltp: 151.2 })
      frames.flush()
    })
    act(() => {
      feed.push(CALL, 'NFO', { ltp: 152.4 })
      frames.flush()
    })
    expect(orderCard('1001').querySelector('[data-tick="up"]')).toHaveTextContent('152.40')
    expect(orderCard('1003')).not.toHaveTextContent('LTP')
    expect(screen.getByText('Real-time')).toBeInTheDocument()
  })

  it('gives the Orders and GTT tabs 48dp targets on a phone, and leaves the wide ones be', async () => {
    const view = await renderPhone(WORKING)
    for (const name of ['Orders', 'GTT']) {
      expect(screen.getByRole('tab', { name })).toHaveClass('h-12')
    }
    expect(screen.getByRole('tablist')).toHaveClass('h-auto')
    view.unmount()

    fakeScreen('wide')
    renderBook('/orderbook', <OrderBook />)
    await settle()
    expect(screen.getByRole('tab', { name: 'Orders' })).not.toHaveClass('h-12')
    expect(screen.getByRole('tablist')).toHaveClass('md:h-10')
  })

  it('gives the feed line a row of its own, apart from Refresh and Cancel all', async () => {
    await renderPhone(WORKING, STOP)
    act(() => {
      feed.push(CALL, 'NFO', { ltp: 151.2 })
      frames.flush()
    })
    const actions = screen.getByTestId('order-actions')
    const cancelAll = within(actions).getByRole('button', { name: 'Cancel all (2)' })
    expect(cancelAll).toHaveClass('whitespace-nowrap')
    expect(within(actions).getByRole('button', { name: 'Refresh' })).toBeInTheDocument()
    expect(actions).not.toHaveTextContent('Real-time')
    const line = screen.getByText('Real-time').closest('p') as HTMLElement
    expect(line).toHaveTextContent('LTP')
    expect(actions.contains(line)).toBe(false)
  })

  it('draws Cancel all and Cancel order in the danger colour, which colour-blind mode keeps red', async () => {
    const tap = user()
    await renderPhone(WORKING)
    const all = screen.getByRole('button', { name: 'Cancel all (1)' })
    expect(all).toHaveClass('border-destructive', 'text-destructive')
    expect(all.getAttribute('class')).not.toContain('--down')
    await tap.click(orderCard('1001'))
    const cancel = within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel order' })
    expect(cancel).toHaveClass('border-destructive', 'text-destructive')
    expect(cancel.getAttribute('class')).not.toContain('--down')
  })

  it('greys a working order’s last price once its ticks stop, keeping its arrow', async () => {
    await renderPhone(WORKING)
    act(() => {
      feed.push(CALL, 'NFO', { ltp: 151.2 })
      frames.flush()
    })
    act(() => {
      feed.push(CALL, 'NFO', { ltp: 152.4 })
      frames.flush()
    })
    const ltp = () => orderCard('1001').querySelector('[data-tick]') as HTMLElement
    expect(ltp()).toHaveClass('text-[color:var(--up)]')
    await pass(12_000)
    expect(ltp()).toHaveAttribute('data-stale', 'true')
    expect(ltp()).toHaveClass('text-muted-foreground')
    expect(ltp()).not.toHaveClass('text-[color:var(--up)]')
    expect(ltp().querySelector('svg')).toHaveAttribute('data-direction', 'up')
  })

  it('counts only working orders in Cancel all: a cancelled one is not', async () => {
    await renderPhone(WORKING, CANCELLED, FILLED, REFUSED)
    expectAvailable(screen.getByRole('button', { name: 'Cancel all (1)' }))
  })

  it('filters by Open, Executed, Rejected and Cancelled, with counts', async () => {
    const tap = user()
    await renderPhone(...ALL)
    const chips = screen.getByRole('group', { name: 'Show orders' })
    const chip = (name: RegExp) => within(chips).getByRole('button', { name })
    expect(chip(/^All/)).toHaveTextContent('All5')
    expect(chip(/^All/)).toHaveAttribute('aria-pressed', 'true')

    await tap.click(chip(/^Open/))
    expect(chip(/^Open/)).toHaveAttribute('aria-pressed', 'true')
    expect(shownOrders()).toEqual(['1001', '1002'])
    await tap.click(chip(/^Executed/))
    expect(shownOrders()).toEqual(['1003'])
    await tap.click(chip(/^Rejected/))
    expect(shownOrders()).toEqual(['1004'])
    await tap.click(chip(/^Cancelled/))
    expect(shownOrders()).toEqual(['1005'])
    await tap.click(chip(/^All/))
    expect(shownOrders()).toHaveLength(5)
  })

  it('says plainly when a filter has nothing', async () => {
    const tap = user()
    await renderPhone(WORKING)
    await tap.click(screen.getByRole('button', { name: /^Cancelled/ }))
    expect(screen.getByText('No cancelled orders')).toBeInTheDocument()
  })

  // N14.3: at 10:30 the two working orders were third and sixth of seven, newest first.
  it('puts the working orders first, in a group with their count, then the rest newest first', async () => {
    const later = { ...FILLED, orderid: '1006', timestamp: '2026-10-20 11:05:00' } as Order
    const waiting = {
      ...WORKING,
      orderid: '1007',
      order_status: 'pending',
      timestamp: '2026-10-20 09:10:00',
    } as Order
    await renderPhone(...ALL, later, waiting)
    // Newest first would be 1006, 1001, 1002, 1003, 1004, 1005, 1007.
    expect(shownOrders()).toEqual(['1001', '1002', '1007', '1006', '1003', '1004', '1005'])
    const working = screen.getByRole('region', { name: 'Working (3)' })
    expect(within(working).getByRole('list', { name: 'Working orders' }).children).toHaveLength(3)
    const done = screen.getByRole('region', { name: 'Done today (4)' })
    expect(within(done).getByRole('list', { name: 'Orders done today' }).children).toHaveLength(4)
    // The page's sentence under its title is gone on a phone.
    expect(screen.getByRole('heading', { name: 'Order Book' })).toBeInTheDocument()
    expect(screen.queryByText('View and manage your orders')).toBeNull()
  })

  it('heads only the group a filter leaves, and none when it leaves nothing', async () => {
    const tap = user()
    await renderPhone(...ALL)
    await tap.click(screen.getByRole('button', { name: /^Executed/ }))
    expect(screen.queryByRole('region', { name: /^Working/ })).toBeNull()
    expect(screen.getByRole('region', { name: 'Done today (1)' })).toBeInTheDocument()
    await tap.click(screen.getByRole('button', { name: /^Open/ }))
    expect(screen.getByRole('region', { name: 'Working (2)' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: /^Done today/ })).toBeNull()
  })

  it('says how far the last price stands from a working stop and a working limit, with the side', async () => {
    const stop = { ...STOP, symbol: CALL, trigger_price: 88, price: 87.1 } as Order
    await renderPhone(WORKING, stop, FILLED)
    // No price yet: no distance, never one from a guess.
    expect(document.querySelector('[data-distance]')).toBeNull()
    act(() => {
      feed.push(CALL, 'NFO', { ltp: 118 })
      frames.flush()
    })
    expect(orderCard('1002').querySelector('[data-distance]')).toHaveTextContent(
      'Last price ₹30.00 (25.4%) above the SELL trigger'
    )
    expect(orderCard('1001').querySelector('[data-distance]')).toHaveTextContent(
      'Last price ₹50.00 (42.4%) below the SELL limit'
    )
    expect(orderCard('1003').querySelector('[data-distance]')).toBeNull()
    act(() => {
      feed.push(CALL, 'NFO', { ltp: 88 })
      frames.flush()
    })
    expect(orderCard('1002').querySelector('[data-distance]')).toHaveTextContent(
      'Last price is at the SELL trigger'
    )
  })

  it('says plainly when there are no orders', async () => {
    await renderPhone()
    expect(screen.getByText('No orders today')).toBeInTheDocument()
    expectUnavailable(screen.getByRole('button', { name: /Cancel all/ }))
    // Read, and empty: the counts are known, and they are 0.
    expect(screen.getByRole('button', { name: /^All/ })).toHaveTextContent('All0')
  })

  // N14.3: a count that has not been read is a dash, never 0.
  it('shows a dash for every count until the order book has been read', async () => {
    api.getOrders.mockReturnValue(new Promise(() => {}))
    fakeScreen('phone')
    renderBook('/orderbook', <OrderBook />)
    const chips = within(screen.getByRole('group', { name: 'Show orders' })).getAllByRole('button')
    expect(chips.map((chip) => chip.textContent)).toEqual([
      'All—',
      'Open—',
      'Executed—',
      'Rejected—',
      'Cancelled—',
    ])
    expect(chips[0]).toHaveAccessibleName('All, count not read yet')
  })

  it('shows a dash for every count when the order book could not be read', async () => {
    api.getOrders.mockRejectedValue(new Error('network'))
    fakeScreen('phone')
    renderBook('/orderbook', <OrderBook />)
    await settle()
    expect(screen.getByRole('button', { name: /^All/ })).toHaveTextContent('All—')
    expect(document.querySelectorAll('[data-count="unread"]')).toHaveLength(5)
  })

  it('says Cancel all waits for the book before it is read', async () => {
    api.getOrders.mockReturnValue(new Promise(() => {}))
    fakeScreen('phone')
    renderBook('/orderbook', <OrderBook />)
    expectUnavailable(screen.getByRole('button', { name: 'Cancel all' }))
    expect(screen.getByRole('button', { name: 'Cancel all' })).toHaveAccessibleDescription(
      READING_ORDERS
    )
  })

  it('says why Cancel all is off when the order book could not be read', async () => {
    api.getOrders.mockRejectedValue(new Error('network'))
    fakeScreen('phone')
    renderBook('/orderbook', <OrderBook />)
    await settle()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
    const all = screen.getByRole('button', { name: 'Cancel all' })
    expectUnavailable(all)
    expect(all).toHaveAccessibleDescription(ORDERS_NOT_READ)
  })

  it('shows Cancel all as unavailable with no open order, and says why when tapped or focused', async () => {
    const tap = user()
    await renderPhone(FILLED)
    const all = screen.getByRole('button', { name: 'Cancel all' })
    expectUnavailable(all)
    expect(all).toHaveAccessibleDescription(NOTHING_TO_CANCEL)
    expect(all).toHaveClass('border-dashed', 'text-[color:var(--text-tertiary)]')
    expect(all).not.toHaveClass('border-destructive')
    const why = screen.getByTestId('why-not')
    expect(why).not.toBeVisible()
    await tap.click(all)
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(why).toBeVisible()
    expect(why).toHaveTextContent(NOTHING_TO_CANCEL)
    act(() => all.blur())
    expect(why).not.toBeVisible()
    // A tap that does not move focus (a browser that does not focus buttons) still says why.
    fireEvent.click(all)
    expect(why).toBeVisible()
    expect(screen.queryByRole('dialog')).toBeNull()
    act(() => all.focus())
    act(() => all.blur())
    expect(why).not.toBeVisible()
    act(() => all.focus())
    expect(why).toBeVisible()
    expect(api.cancelAllOrders).not.toHaveBeenCalled()
  })

  it('changes a card the moment the broker pushes a fill', async () => {
    await renderPhone(WORKING)
    act(() =>
      socket.fire('order_update', {
        mode: 'live',
        orderid: '1001',
        order_status: 'complete',
        filled_quantity: 65,
      })
    )
    expect(orderCard('1001').querySelector('[data-status]')).toHaveTextContent('COMPLETE')
  })

  it('shows a pushed fill’s count and average at once, over a re-read that is behind', async () => {
    await renderPhone(UPSTOX_WORKING)
    push({ orderid: '1001', order_status: 'complete', filled_quantity: 65, average_price: 168.05 })
    const chip = () => orderCard('1001').querySelector('[data-status]')
    expect(chip()).toHaveTextContent('COMPLETE')
    expect(orderCard('1001')).toHaveTextContent('65/65 · Limit 168.00 · Avg 168.05')

    await reread()
    expect(chip()).toHaveTextContent('COMPLETE')
    expect(orderCard('1001')).toHaveTextContent('65/65 · Limit 168.00 · Avg 168.05')
  })

  it('moves the count on a pushed part fill, and keeps it after the re-read', async () => {
    await renderPhone(UPSTOX_WORKING)
    push({ orderid: '1001', order_status: 'open', filled_quantity: 30, average_price: 168 })
    expect(orderCard('1001')).toHaveTextContent('30/65 · Limit 168.00 · Avg 168.00')

    await reread()
    expect(orderCard('1001')).toHaveTextContent('30/65 · Limit 168.00 · Avg 168.00')
    // A frame from before the fill, delivered late, does not take it back.
    push({ orderid: '1001', order_status: 'open', filled_quantity: 0 })
    expect(orderCard('1001')).toHaveTextContent('30/65')
  })

  it('keeps TRIGGER PENDING from the broker over the REST book’s "open"', async () => {
    // Upstox's REST book says "open" for a stop order waiting for its trigger.
    await renderPhone({ ...STOP, order_status: 'open' } as Order)
    const chip = () => orderCard('1002').querySelector('[data-status]')
    expect(chip()).toHaveTextContent('OPEN')
    push({ orderid: '1002', order_status: 'trigger pending' })
    expect(chip()).toHaveTextContent('TRIGGER PENDING')

    await reread()
    await pass(10_000)
    expect(chip()).toHaveTextContent('TRIGGER PENDING')
  })

  it('hands the GTT tab its cards on a phone', async () => {
    const tap = user()
    await renderPhone(WORKING)
    await tap.click(screen.getByRole('tab', { name: 'GTT' }))
    expect(await screen.findByText('GTT book as cards')).toBeInTheDocument()
  })

  it('exports the order book from the app’s own route, never following its redirect (B3)', async () => {
    const tap = user()
    const fetch = vi.fn(async () => ({ ok: false, status: 0, headers: { get: () => null } }))
    vi.stubGlobal('fetch', fetch)
    await renderPhone(WORKING)
    const actions = screen.getByTestId('order-actions')
    await tap.click(within(actions).getByRole('button', { name: 'Export order book' }))
    expect(fetch).toHaveBeenCalledWith(
      '/orderbook/export',
      expect.objectContaining({ redirect: 'manual' })
    )
  })
})

describe('Order book on a phone: the sheet and its actions', () => {
  it('repeats an order through the app’s ticket: its instrument, side and quantity (B2)', async () => {
    const tap = user()
    // The product is the order's own (MIS), whatever is picked for F&O on this phone.
    localStorage.setItem('sudarshan-ticket-product', JSON.stringify({ fno: 'NRML' }))
    await renderPhone(STOP)
    await tap.click(orderCard('1002'))
    await settle()
    await tap.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Repeat' }))
    // TD5: the stop as it was, its trigger and limit price copied, nothing sent until Place.
    expect(screen.getByRole('region', { name: 'Order ticket' })).toHaveTextContent(
      'SELL NIFTY27OCT2625800PE NFO qty 65 lot 65 product MIS strategy Orders type SL price 95 trigger 96'
    )
    expect(api.cancelOrder).not.toHaveBeenCalled()
    expect(where()).toBe('/orderbook?act=sell&row=1002')
    back()
    await waitFor(() => expect(screen.queryByRole('region', { name: 'Order ticket' })).toBeNull())
    expect(where()).toBe('/orderbook')
  })

  it('repeats an NRML order as NRML on a phone whose usual F&O product is MIS (review M3)', async () => {
    const tap = user()
    localStorage.setItem('sudarshan-ticket-product', JSON.stringify({ fno: 'MIS' }))
    await renderPhone({ ...STOP, product: 'NRML' })
    await tap.click(orderCard('1002'))
    await settle()
    await tap.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Repeat' }))
    expect(screen.getByRole('region', { name: 'Order ticket' })).toHaveTextContent(
      'SELL NIFTY27OCT2625800PE NFO qty 65 lot 65 product NRML strategy Orders type SL'
    )
  })

  it('repeats an order whose product the segment does not take in the ticket’s usual one', async () => {
    const tap = user()
    await renderPhone({ ...STOP, product: 'CNC' })
    await tap.click(orderCard('1002'))
    await settle()
    await tap.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Repeat' }))
    expect(screen.getByRole('region', { name: 'Order ticket' })).toHaveTextContent('product MIS')
  })

  it('offers Repeat on a final order too, and says when it goes to the sandbox (B2)', async () => {
    const tap = user()
    theme.appMode = 'analyzer'
    await renderPhone(FILLED)
    await tap.click(orderCard('1003'))
    await settle()
    const repeat = within(screen.getByRole('dialog')).getByRole('button', {
      name: 'Repeat in the sandbox',
    })
    await tap.click(repeat)
    expect(screen.getByRole('region', { name: 'Order ticket' })).toHaveTextContent(
      'BUY NIFTY27OCT2625900CE NFO qty 65 lot 65 product MIS'
    )
  })

  it('waits for the lot size before Repeat, and says so when it cannot be read (B2)', async () => {
    const tap = user()
    api.contractOf.mockRejectedValueOnce(new Error('Contract not found'))
    await renderPhone(STOP)
    await tap.click(orderCard('1002'))
    await settle()
    const sheet = screen.getByRole('dialog')
    expect(within(sheet).getByRole('button', { name: 'Repeat' })).toBeDisabled()
    expect(sheet).toHaveTextContent(
      'The lot size could not be read, so the order ticket stays shut.'
    )
    await tap.click(within(sheet).getByRole('button', { name: 'Try again' }))
    await settle()
    expect(within(sheet).getByRole('button', { name: 'Repeat' })).toBeEnabled()
  })

  it('names the order type in words and gives Upstox’s reason without its code (B2)', async () => {
    const tap = user()
    await renderPhone({
      ...REFUSED,
      rejection_reason: 'UDAPI1052: Order price is not within the circuit limits',
    } as Order)
    await tap.click(orderCard('1004'))
    const sheet = screen.getByRole('dialog')
    expect(within(sheet).getByTestId('rejection-reason')).toHaveTextContent(
      'Broker says: Order price is not within the circuit limits'
    )
    expect(within(sheet).getByTestId('rejection-reason')).not.toHaveTextContent('UDAPI')
    expect(sheet).toHaveTextContent('Order typeStop-loss limit (SL)')
  })

  it('says why the broker refused an order, in its own words', async () => {
    const tap = user()
    await renderPhone(REFUSED)
    await tap.click(orderCard('1004'))
    const sheet = screen.getByRole('dialog', { name: 'BANKNIFTY 58,000 CE' })
    expect(within(sheet).getByTestId('rejection-reason')).toHaveTextContent(
      'Broker says: RMS:Margin Exceeds,Required:14250.00, Available:9120.55'
    )
    expect(within(sheet).queryByRole('button', { name: 'Modify' })).toBeNull()
    expect(within(sheet).queryByRole('button', { name: 'Cancel order' })).toBeNull()
    expect(within(sheet).getByRole('link', { name: /Open the chart for/ })).toHaveAttribute(
      'href',
      '/chart/NFO/BANKNIFTY27OCT2658000CE'
    )
  })

  it('says the broker’s reason for a pushed rejection, before and after the re-read', async () => {
    const tap = user()
    await renderPhone(UPSTOX_WORKING)
    push({
      orderid: '1001',
      order_status: 'rejected',
      filled_quantity: 0,
      rejection_reason: 'RMS:Margin Exceeds,Required:14250.00, Available:9120.55',
    })
    await tap.click(orderCard('1001'))
    const reason = () => screen.getByTestId('rejection-reason')
    expect(reason()).toHaveTextContent('Broker says: RMS:Margin Exceeds')

    await reread()
    expect(reason()).toHaveTextContent('Broker says: RMS:Margin Exceeds')
  })

  it('says no reason was given for a pushed rejection whose reason is only the status word', async () => {
    const tap = user()
    await renderPhone(UPSTOX_WORKING)
    push({
      orderid: '1001',
      order_status: 'rejected',
      filled_quantity: 0,
      rejection_reason: 'rejected',
    })
    await tap.click(orderCard('1001'))
    expect(screen.getByTestId('rejection-reason')).toHaveTextContent('The broker gave no reason.')
    expect(screen.getByTestId('rejection-reason')).not.toHaveTextContent('Broker says')
  })

  it('offers Modify and Cancel on a working order only: trigger pending yes, complete or cancelled no', async () => {
    const tap = user()
    await renderPhone(STOP, FILLED, CANCELLED)
    const actions = async (orderid: string) => {
      await tap.click(orderCard(orderid))
      const sheet = screen.getByRole('dialog')
      const found = ['Modify', 'Cancel order'].filter(
        (name) => within(sheet).queryByRole('button', { name }) !== null
      )
      await tap.click(within(sheet).getByRole('button', { name: 'Close' }))
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
      return found
    }
    expect(await actions('1002')).toEqual(['Modify', 'Cancel order'])
    expect(await actions('1003')).toEqual([])
    expect(await actions('1005')).toEqual([])
  })

  it('closes a cancel confirmation once the order has ended, sending nothing', async () => {
    const tap = user()
    // After every commit: never the confirmation open over an order that has ended.
    const both: string[] = []
    const ended = () =>
      document.querySelector('li[data-order="1001"]')?.getAttribute('data-status') === 'COMPLETE'
    api.getOrders.mockResolvedValue(book(WORKING))
    fakeScreen('phone')
    renderBook('/orderbook', <OrderBook />, undefined, {
      onCommit: () => {
        if (ended() && openDialog('Cancel this order?')) both.push(where())
      },
    })
    await settle()
    await tap.click(orderCard('1001'))
    await tap.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel order' })
    )
    expect(screen.getByRole('dialog', { name: 'Cancel this order?' })).toBeInTheDocument()

    // It filled while the trader read the confirmation.
    push({ orderid: '1001', order_status: 'complete', filled_quantity: 65, average_price: 168 })
    await settle()
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: 'Cancel this order?' })).toBeNull()
    )
    // The address leaves the step too: Back from here leaves the page.
    expect(where()).toBe('/orderbook')
    expect(both).toEqual([])
    expect(api.cancelOrder).not.toHaveBeenCalled()
  })

  it('says why the sandbox ended an order at its session’s close, from the book and the push (v0.25.0)', async () => {
    const tap = user()
    theme.appMode = 'analyzer'
    const ENDED = 'Ended at the close: a day order does not carry to the next session.'
    const asked = { ...CANCELLED, orderid: '1006' } as Order // a cancel with no reason: nothing added
    await renderPhone(
      { ...CANCELLED, filled_quantity: 0, rejection_reason: ENDED } as Order,
      STOP,
      asked
    )
    const sheetOf = async (orderid: string) => {
      await tap.click(orderCard(orderid))
      return screen.getByRole('dialog')
    }
    const close = async (sheet: HTMLElement) => {
      await tap.click(within(sheet).getByRole('button', { name: 'Close' }))
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    }
    let sheet = await sheetOf('1005')
    expect(within(sheet).getByTestId('cancel-reason')).toHaveTextContent(`Sandbox says: ${ENDED}`)
    expect(within(sheet).queryByTestId('rejection-reason')).toBeNull()
    await close(sheet)
    sheet = await sheetOf('1006')
    expect(within(sheet).queryByTestId('cancel-reason')).toBeNull()
    await close(sheet)

    // The stop ends at the close: said as pushed, before the book is read again.
    push({
      mode: 'analyze',
      orderid: '1002',
      order_status: 'cancelled',
      filled_quantity: 0,
      rejection_reason: ENDED,
    })
    sheet = await sheetOf('1002')
    expect(within(sheet).getByTestId('cancel-reason')).toHaveTextContent(`Sandbox says: ${ENDED}`)
    expect(within(sheet).queryByRole('button', { name: /Cancel order/ })).toBeNull()
  })

  it('says the sandbox refused it in Analyze mode, and when no reason was given', async () => {
    const tap = user()
    theme.appMode = 'analyzer'
    await renderPhone({ ...REFUSED, rejection_reason: '' } as Order)
    await tap.click(orderCard('1004'))
    expect(screen.getByTestId('rejection-reason')).toHaveTextContent('The sandbox gave no reason.')
  })

  it('cancels through the page’s own cancel call, after a confirmation', async () => {
    const tap = user()
    await renderPhone(WORKING, FILLED)
    await tap.click(orderCard('1001'))
    await tap.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel order' })
    )
    const confirm = screen.getByRole('dialog', { name: 'Cancel this order?' })
    expect(confirm).toHaveTextContent('SELL 65 NIFTY 25,900 CE · Limit 168.00')
    await tap.dblClick(within(confirm).getByRole('button', { name: 'Cancel order' }))
    expect(api.cancelOrder).toHaveBeenCalledTimes(1)
    expect(api.cancelOrder).toHaveBeenCalledWith('1001')
    await waitFor(() => expect(where()).toBe('/orderbook'))
  })

  it('names the rest of a part-filled order in the cancel confirmation', async () => {
    const tap = user()
    await renderPhone({ ...UPSTOX_WORKING, quantity: 100 } as Order)
    push({ orderid: '1001', order_status: 'open', filled_quantity: 40, pending_quantity: 60 })
    await tap.click(orderCard('1001'))
    await tap.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel order' })
    )
    expect(screen.getByRole('dialog', { name: 'Cancel this order?' })).toHaveTextContent(
      'SELL the remaining 60 of 100 NIFTY 25,900 CE · Limit 168.00'
    )
  })

  it('marks the order "Cancel sent" and holds Cancel and Modify until it ends', async () => {
    const tap = user()
    await renderPhone(WORKING, STOP)
    await tap.click(orderCard('1001'))
    await tap.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel order' })
    )
    await tap.click(
      within(screen.getByRole('dialog', { name: 'Cancel this order?' })).getByRole('button', {
        name: 'Cancel order',
      })
    )
    await settle()
    expect(api.cancelOrder).toHaveBeenCalledTimes(1)
    expect(orderCard('1001')).toHaveTextContent('Cancel sent')
    expect(orderCard('1002')).not.toHaveTextContent('Cancel sent')
    // Cancel all now counts only the order whose cancel has not gone.
    expectAvailable(screen.getByRole('button', { name: 'Cancel all (1)' }))
    await tap.click(orderCard('1001'))
    const sheet = screen.getByRole('dialog')
    expect(within(sheet).getByRole('button', { name: 'Cancel sent' })).toBeDisabled()
    expect(within(sheet).getByRole('button', { name: 'Modify' })).toBeDisabled()
    await tap.click(within(sheet).getByRole('button', { name: 'Close' }))

    // The broker says it is cancelled: nothing held.
    push({ orderid: '1001', order_status: 'cancelled' })
    expect(orderCard('1001')).not.toHaveTextContent('Cancel sent')
    expect(orderCard('1001').querySelector('[data-status]')).toHaveTextContent('CANCELLED')
  })

  it('offers Cancel again 15 s after a cancel the order never showed', async () => {
    const tap = user()
    await renderPhone(WORKING)
    await tap.click(orderCard('1001'))
    await tap.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel order' })
    )
    await tap.click(
      within(screen.getByRole('dialog', { name: 'Cancel this order?' })).getByRole('button', {
        name: 'Cancel order',
      })
    )
    await settle()
    expect(orderCard('1001')).toHaveTextContent('Cancel sent')
    await pass(15_500)
    expect(orderCard('1001')).not.toHaveTextContent('Cancel sent')
    expectAvailable(screen.getByRole('button', { name: 'Cancel all (1)' }))
  })

  it('holds nothing when the cancel was refused', async () => {
    const tap = user()
    api.cancelOrder.mockResolvedValue({ status: 'error', message: 'Already filled' })
    await renderPhone(WORKING)
    await tap.click(orderCard('1001'))
    await tap.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel order' })
    )
    await tap.click(
      within(screen.getByRole('dialog', { name: 'Cancel this order?' })).getByRole('button', {
        name: 'Cancel order',
      })
    )
    await settle()
    expect(orderCard('1001')).not.toHaveTextContent('Cancel sent')
  })

  it('marks every working order "Cancel sent" after Cancel all', async () => {
    const tap = user()
    await renderPhone(WORKING, STOP, FILLED)
    await tap.click(screen.getByRole('button', { name: 'Cancel all (2)' }))
    await tap.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel all' }))
    await settle()
    expect(api.cancelAllOrders).toHaveBeenCalledTimes(1)
    expect(orderCard('1001')).toHaveTextContent('Cancel sent')
    expect(orderCard('1002')).toHaveTextContent('Cancel sent')
    expect(orderCard('1003')).not.toHaveTextContent('Cancel sent')
    const all = screen.getByRole('button', { name: 'Cancel all' })
    expectUnavailable(all)
    expect(all).toHaveAccessibleDescription(EVERY_CANCEL_SENT)
  })

  it('says a cancel or a modify goes to the sandbox when Analyze mode is on', async () => {
    const tap = user()
    theme.appMode = 'analyzer'
    await renderPhone(WORKING, STOP)
    await tap.click(orderCard('1001'))
    const sheet = screen.getByRole('dialog')
    expect(within(sheet).getByRole('button', { name: 'Modify in the sandbox' })).toBeInTheDocument()
    await tap.click(within(sheet).getByRole('button', { name: 'Cancel order in the sandbox' }))
    expect(screen.getByRole('dialog', { name: 'Cancel this order?' })).toHaveTextContent(
      'The order stops working in the sandbox. Analyze mode is on, so nothing goes to Upstox.'
    )
    back()
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())

    await tap.click(screen.getByRole('button', { name: 'Cancel all (2)' }))
    expect(screen.getByRole('dialog', { name: 'Cancel all open orders?' })).toHaveTextContent(
      'This will cancel all 2 open orders in the sandbox. ' +
        'Analyze mode is on, so nothing goes to Upstox.'
    )
  })

  it('makes the same cancel call as the wide table’s button, which asks first too (TD4)', async () => {
    const tap = user()
    api.getOrders.mockResolvedValue(book(WORKING))
    fakeScreen('wide')
    renderBook('/orderbook', <OrderBook />)
    await settle()
    await tap.click(screen.getByRole('button', { name: 'Cancel order 1001' }))
    expect(api.cancelOrder).not.toHaveBeenCalled()
    const asked = screen.getByRole('dialog', { name: 'Cancel this order?' })
    await tap.click(within(asked).getByRole('button', { name: 'Cancel order' }))
    await settle()
    expect(api.cancelOrder).toHaveBeenLastCalledWith('1001')
  })

  // N14.1: on a phone the page's modify is a sheet (ModifySheet.test.tsx has its figures).
  it('opens the modify sheet on the page’s own form, and Back closes it', async () => {
    const tap = user()
    await renderPhone(WORKING)
    await tap.click(orderCard('1001'))
    await tap.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Modify' }))
    const dialog = screen.getByRole('dialog', { name: 'Modify NIFTY 25,900 CE' })
    expect(dialog).toHaveTextContent('SELL65Limit · MIS')
    expect(dialog).not.toHaveTextContent(CALL)
    expect(within(dialog).getByLabelText('Price')).toHaveValue(168)
    expect(where()).toBe('/orderbook?act=modify&row=1001')

    back()
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(where()).toBe('/orderbook')
    expect(api.modifyOrder).not.toHaveBeenCalled()
  })

  it('keeps what was typed while the phone turns (the wide dialog) and back (the sheet)', async () => {
    const tap = user()
    api.getOrders.mockResolvedValue(book(WORKING))
    const screenNow = fakeScreen('phone')
    renderBook('/orderbook', <OrderBook />)
    await settle()
    await tap.click(orderCard('1001'))
    await tap.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Modify' }))
    const priceBox = () =>
      within(screen.getByRole('dialog', { name: /Modify/ })).getByLabelText('Price')
    expect(screen.getByRole('dialog', { name: 'Modify NIFTY 25,900 CE' })).toBeInTheDocument()
    await tap.clear(priceBox())
    await tap.type(priceBox(), '170')

    // The dialog hides the page under it from assistive tech, so the page is found by tag.
    act(() => screenNow.turn('wide'))
    await settle()
    expect(document.querySelector('table')).not.toBeNull()
    expect(screen.getByRole('dialog', { name: /Modify Order/ })).toBeInTheDocument()
    expect(priceBox()).toHaveValue(170)

    act(() => screenNow.turn('phone'))
    await settle()
    expect(document.querySelector('li[data-order="1001"]')).not.toBeNull()
    expect(screen.getByRole('dialog', { name: 'Modify NIFTY 25,900 CE' })).toBeInTheDocument()
    expect(priceBox()).toHaveValue(170)

    // Back closes the dialog the trader sees, and the next Back leaves the page.
    expect(where()).toBe('/orderbook?act=modify&row=1001')
    back()
    await waitFor(() => expect(screen.queryByRole('dialog', { name: /Modify/ })).toBeNull())
    expect(where()).toBe('/orderbook')
    back()
    expect(await screen.findByText('Dashboard page')).toBeInTheDocument()
    expect(api.modifyOrder).not.toHaveBeenCalled()
  })

  it('takes the entry away when the modify sheet closes itself', async () => {
    const tap = user()
    await renderPhone(WORKING)
    await tap.click(orderCard('1001'))
    await tap.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Modify' }))
    const dialog = screen.getByRole('dialog', { name: 'Modify NIFTY 25,900 CE' })
    // Nothing changed yet: there is nothing to send.
    expect(within(dialog).getByRole('button', { name: 'Modify order' })).toBeDisabled()
    await tap.click(await within(dialog).findByRole('button', { name: 'Price up by 0.05' }))
    await tap.click(within(dialog).getByRole('button', { name: 'Modify order' }))
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)
    expect(api.modifyOrder.mock.calls[0][0]).toBe('1001')
    expect(api.modifyOrder.mock.calls[0][1]).toEqual({
      symbol: CALL,
      exchange: 'NFO',
      action: 'SELL',
      product: 'MIS',
      pricetype: 'LIMIT',
      quantity: 65,
      price: 168.05,
    })
    await waitFor(() => expect(where()).toBe('/orderbook'))
    back()
    expect(await screen.findByText('Dashboard page')).toBeInTheDocument()
  })

  it('cancels all through the page’s cancel-all, after its confirmation', async () => {
    const tap = user()
    await renderPhone(WORKING, STOP, FILLED)
    const all = screen.getByRole('button', { name: 'Cancel all (2)' })
    await tap.click(all)
    const confirm = screen.getByRole('dialog', { name: 'Cancel all open orders?' })
    expect(confirm).toHaveTextContent('This will cancel all 2 open orders')
    await tap.click(within(confirm).getByRole('button', { name: 'Cancel all' }))
    expect(api.cancelAllOrders).toHaveBeenCalledTimes(1)
  })

  it('closes the sheet on Back, then leaves the page', async () => {
    const tap = user()
    await renderPhone(WORKING)
    await tap.click(orderCard('1001'))
    expect(where()).toBe('/orderbook?row=1001')
    back()
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(where()).toBe('/orderbook')
    back()
    expect(await screen.findByText('Dashboard page')).toBeInTheDocument()
  })

  it('cancels a cancel on Back, with nothing sent', async () => {
    const tap = user()
    await renderPhone(WORKING)
    await tap.click(orderCard('1001'))
    await tap.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel order' })
    )
    back()
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(api.cancelOrder).not.toHaveBeenCalled()
  })
})

// N14.1 golden: the phone's sheet is another way into the page's one modify. For the same edit
// it must hand `tradingApi.modifyOrder` exactly what the wide dialog hands it.
describe('The modify sheet and the wide dialog', () => {
  const EDITS = [
    { name: 'a LIMIT order', order: WORKING, edit: { Quantity: '130', Price: '170.05' } },
    {
      name: 'an SL order',
      // The wide table offers Modify on an order it shows as open.
      order: { ...STOP, order_status: 'open' } as Order,
      edit: { Quantity: '65', Price: '96.5', Trigger: '97.25' },
    },
  ]

  async function sentFrom(width: 'wide' | 'phone', order: Order, edit: Record<string, string>) {
    const tap = user()
    api.modifyOrder.mockClear()
    // v0.25.0: the wide dialog holds a second change of an order as the sheet does, app-wide;
    // each of the two sends here is the first of its own visit.
    resetSentForTests()
    api.getOrders.mockResolvedValue(book(order))
    fakeScreen(width)
    const view = renderBook('/orderbook', <OrderBook />)
    await settle()
    if (width === 'wide') {
      await tap.click(screen.getByRole('button', { name: `Modify order for ${order.symbol}` }))
    } else {
      await tap.click(orderCard(order.orderid))
      await tap.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Modify' }))
    }
    const dialog = screen.getByRole('dialog', { name: /^Modify/ })
    for (const [label, value] of Object.entries(edit)) {
      const field =
        label === 'Trigger'
          ? within(dialog).getByLabelText(/^Trigger price$/i)
          : within(dialog).getByLabelText(label)
      fireEvent.change(field, { target: { value } })
    }
    await tap.click(within(dialog).getByRole('button', { name: /^Modify order$/i }))
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)
    const sent = api.modifyOrder.mock.calls[0]
    view.unmount()
    return sent
  }

  it.each(EDITS)('send the same body for the same edit of $name', async ({ order, edit }) => {
    const wide = await sentFrom('wide', order, edit)
    const phone = await sentFrom('phone', order, edit)
    expect(phone).toEqual(wide)
    expect(phone[0]).toBe(order.orderid)
    expect(phone[1]).toMatchObject({ symbol: order.symbol, pricetype: order.pricetype })
  })
})

describe('Order book on a wide screen', () => {
  it('keeps upstream’s table and toolbar', async () => {
    api.getOrders.mockResolvedValue(book(WORKING, FILLED))
    fakeScreen('wide')
    renderBook('/orderbook', <OrderBook />)
    await settle()
    expect(screen.getByRole('table')).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: 'Modify order for NIFTY27OCT2625900CE' })
    ).toBeVisible()
    expect(screen.getByRole('button', { name: /Cancel All/ })).toBeInTheDocument()
    expect(document.querySelector('li[data-order]')).toBeNull()
  })
})

describe('Order book without prices', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => Promise.reject(new Error('offline')))
    )
  })
  afterEach(() => {
    auth.facts = {
      ...auth.facts,
      apiKey: 'test-api-key',
      sessionChecked: true,
      brokerSessionExpired: false,
    }
  })

  it('still checking: a quiet line, never the API key message', async () => {
    auth.facts = { ...auth.facts, apiKey: null, sessionChecked: false }
    await renderPhone()
    expect(screen.getByText('Checking your login')).toBeInTheDocument()
    expect(screen.queryByText(/API key/)).toBeNull()
  })

  it('no Upstox login: every count is a dash, never 0', async () => {
    auth.facts = { ...auth.facts, brokerSessionExpired: true }
    await renderPhone()
    expect(screen.getByText(/Upstox is not logged in today/)).toBeInTheDocument()
    expect(document.querySelectorAll('[data-count="unread"]')).toHaveLength(5)
    expect(screen.getByRole('button', { name: /^Open/ })).not.toHaveTextContent('0')
  })

  it('Upstox not logged in today: says so, with Auto login and Dashboard', async () => {
    auth.facts = { ...auth.facts, apiKey: null, brokerSessionExpired: true }
    await renderPhone()
    expect(screen.getByText(/Upstox is not logged in today/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Auto login' })).toBeInTheDocument()
    expect(screen.queryByText(/API key/)).toBeNull()
  })

  it('no API key: the existing message', async () => {
    auth.facts = { ...auth.facts, apiKey: null }
    await renderPhone()
    expect(screen.getByText('Prices and search need an API key.')).toBeInTheDocument()
  })

  it('ready: no notice', async () => {
    await renderPhone()
    expect(document.querySelector('[data-access]')).toBeNull()
  })
})

// N14.4 (design F4): "Cancel this order? ... The order stops working at the exchange." for the only
// stop on a position did not say the position is then without one.
describe('Cancel of a position’s only stop says it is left with none (N14.4)', () => {
  /** Held +65 of the put the stop closes. */
  const HELD = { symbol: PUT, exchange: 'NFO', product: 'MIS', quantity: 65, average_price: 110 }
  const TARGET = {
    ...STOP,
    orderid: '1006',
    pricetype: 'LIMIT',
    price: 132,
    trigger_price: 0,
    order_status: 'open',
  } as Order
  const leaves = () =>
    [
      ...screen
        .getByRole('dialog', { name: 'Cancel this order?' })
        .querySelectorAll('[data-stays]'),
    ].map((line) => line.textContent)
  async function askCancel(orderid: string) {
    const tap = user()
    await tap.click(orderCard(orderid))
    await tap.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel order' })
    )
    return tap
  }

  it('says so with the position’s side and size', async () => {
    api.getPositions.mockResolvedValue({ status: 'success', data: [HELD] })
    await renderPhone(STOP, TARGET)
    await askCancel('1002')
    expect(leaves()).toEqual([
      'This is the only stop on your +65 NIFTY 25,800 PE: once it is cancelled, the position has no stop.',
    ])
  })

  // Words only: this passes on the code before N14.4 as well.
  it('sends the same cancel for it as before', async () => {
    api.getPositions.mockResolvedValue({ status: 'success', data: [HELD] })
    await renderPhone(STOP, TARGET)
    const tap = await askCancel('1002')
    await tap.click(
      within(screen.getByRole('dialog', { name: 'Cancel this order?' })).getByRole('button', {
        name: 'Cancel order',
      })
    )
    await settle()
    expect(api.cancelOrder.mock.calls).toEqual([['1002']])
  })

  it('says nothing more for the target', async () => {
    api.getPositions.mockResolvedValue({ status: 'success', data: [HELD] })
    await renderPhone(STOP, TARGET)
    await askCancel('1006')
    expect(leaves()).toEqual([])
  })

  it('says nothing more while the positions are unread (never guessed)', async () => {
    await renderPhone(STOP)
    await askCancel('1002')
    expect(leaves()).toEqual([])
  })
})
