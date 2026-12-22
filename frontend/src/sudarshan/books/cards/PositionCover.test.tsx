/**
 * M5.20 M6.9 N9.3: Stop, Target and Exit part on a position's sheet, and the card's cover line,
 * through the real Positions page at phone width. The order ticket is a stand-in that prints the
 * props it was opened with (the real one is exercised in positionOrders.ticket.test.tsx and
 * PositionActions.test.tsx): what matters here is what the page hands it, and that nothing is sent.
 */
import { act, fireEvent, screen, within } from '@testing-library/react'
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
const card = () => screen.getByRole('button', { name: /NIFTY 25,900 CE/ })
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
      'NIFTY 25,900 CE is closed, but your SELL stop for 65 (trigger ₹88.00) is still working. If it triggers it opens a new short position.'
    )
    expect(within(shown).getByRole('button', { name: /^Cancel order/ })).toBeEnabled()
  })

  it('shows no card for a position with its stop and target both working', async () => {
    await renderPhone(LONG, BUY, STOP, TARGET)
    expect(screen.queryByTestId('cover-card')).toBeNull()
  })
})

// N14.4 (design F4): the exit and Exit all questions said nothing of what they leave behind: after
// the exit the stop was a leftover, and Exit all named no position and no order.
describe('what an exit and Exit all leave behind, in their questions (N14.4)', () => {
  const SHARES = {
    symbol: 'RELIANCE',
    exchange: 'NSE',
    product: 'MIS',
    quantity: 20,
    average_price: 1400,
    ltp: 1410,
    pnl: 200,
    pnlpercent: 0.71,
  } as Position

  async function renderAt(width: 'phone' | 'wide', positions: Position[], ...book: unknown[]) {
    api.getPositions.mockResolvedValue({ status: 'success', data: positions })
    api.getOrders.mockResolvedValue(orders(...book))
    fakeScreen(width)
    renderBook('/positions', <Positions />)
    await settle()
  }
  const asked = (name: string | RegExp) => screen.getByRole('dialog', { name })
  const stays = (dialog: HTMLElement) =>
    [...dialog.querySelectorAll('[data-stays]')].map((line) => line.textContent)
  const STOP_STAYS = 'Your stop for 65 (trigger ₹88.00) stays working. Cancel it in Orders after.'
  const LEFT_OPEN =
    'NIFTY 25,900 CE stays open: an order is working to close it. Cancel that order in Orders first to close it here.'

  it('Exit with a stop working says it stays working and where to cancel it', async () => {
    const tap = user()
    await renderAt('phone', [LONG], BUY, STOP)
    await tap.click(card())
    await tap.click(within(sheet()).getByRole('button', { name: /^Exit(?! part)/ }))
    const exit = asked('Exit NIFTY 25,900 CE?')
    expect(exit).toHaveTextContent('Sells 65 (MIS) at market price to close this position.')
    expect(stays(exit)).toEqual([STOP_STAYS])
  })

  it('Exit with no stop or target working adds nothing', async () => {
    const tap = user()
    await renderAt('phone', [LONG], BUY)
    await tap.click(card())
    await tap.click(within(sheet()).getByRole('button', { name: /^Exit(?! part)/ }))
    expect(stays(asked('Exit NIFTY 25,900 CE?'))).toEqual([])
  })

  it('Exit all names what it closes, the position a stop keeps open in Live, and cancels nothing', async () => {
    const tap = user()
    await renderAt('phone', [LONG, SHARES], BUY, STOP)
    await tap.click(screen.getByRole('button', { name: 'Exit all' }))
    // v0.26.0: said from the order book read as the question opens.
    await settle()
    const all = asked('Exit all positions?')
    expect(all).toHaveTextContent(
      'This closes 1 of your 2 open positions at market price: sell 20 RELIANCE. This cannot be undone.'
    )
    expect(stays(all)).toEqual([LEFT_OPEN, 'Your working order is not cancelled.'])
  })

  // v0.24.0 phone review L3: in Live, with the one position kept open by its stop, Exit all
  // closes nothing. Its question said so and then "This cannot be undone.", and still offered
  // Exit all. Now it says only what is so, Exit all is not offered, and nothing is sent.
  it('Exit all that would close nothing says so plainly, offers no Exit all and sends nothing', async () => {
    const tap = user()
    await renderAt('phone', [LONG], BUY, STOP)
    await tap.click(screen.getByRole('button', { name: 'Exit all' }))
    // v0.26.0: decided on the order book read as the question opens.
    await settle()
    const all = asked('Exit all positions?')
    expect(all).toHaveTextContent(
      'This closes nothing: an order is working to close your open position. Cancel it in Orders first.'
    )
    expect(all).not.toHaveTextContent('This cannot be undone.')
    const exitAll = within(all).getByRole('button', { name: 'Exit all' })
    expect(exitAll).toBeDisabled()
    fireEvent.click(exitAll)
    await settle()
    expect(api.closeAllPositions).not.toHaveBeenCalled()
    await tap.click(within(all).getByRole('button', { name: 'Close' }))
    await settle()
    expect(screen.queryByRole('dialog', { name: 'Exit all positions?' })).toBeNull()
    expect(api.closeAllPositions).not.toHaveBeenCalled()
  })

  it('in Analyze, Exit all closes both and says the stop is left working', async () => {
    const tap = user()
    theme.appMode = 'analyzer'
    await renderAt('phone', [LONG, SHARES], BUY, STOP)
    await tap.click(screen.getByRole('button', { name: 'Exit all' }))
    const all = asked('Exit all positions?')
    expect(all).toHaveTextContent(
      'This closes all 2 open positions at market price in the sandbox: sell 65 NIFTY 25,900 CE and sell 20 RELIANCE.'
    )
    expect(stays(all)).toEqual([
      'Your working order is not cancelled. Your stop for 65 (trigger ₹88.00) on NIFTY 25,900 CE stays working after the exit: cancel it in Orders after.',
    ])
  })

  it('on a wide screen, Close and Close All say the same', async () => {
    const tap = user()
    await renderAt('wide', [LONG, SHARES], BUY, STOP)
    await tap.click(screen.getByRole('button', { name: `Close ${CALL} position` }))
    const exit = asked(/^Exit .*: sell 65 at market\?$/)
    expect(stays(exit)).toEqual([STOP_STAYS])
    await tap.click(within(exit).getByRole('button', { name: 'Keep it' }))
    await settle()
    await tap.click(screen.getByRole('button', { name: /Close All/ }))
    // Held review F5: said from the order book read as the question opens.
    await settle()
    const all = asked('Close All Positions?')
    expect(all).toHaveTextContent(
      'This closes 1 of your 2 open positions at market price: sell 20 RELIANCE. This cannot be undone.'
    )
    expect(stays(all)).toEqual([LEFT_OPEN, 'Your working order is not cancelled.'])
  })

  // v0.25.0: the wide table's Close All, as the phone's Exit all (v0.24.0 phone review L3): with
  // nothing it can close it says only that, offers no Close All, and sends nothing.
  it('on a wide screen, Close All that would close nothing is not offered and sends nothing', async () => {
    const tap = user()
    await renderAt('wide', [LONG], BUY, STOP)
    await tap.click(screen.getByRole('button', { name: /Close All/ }))
    // Held review F5: decided on the order book read as the question opens.
    await settle()
    const all = asked('Close All Positions?')
    expect(all).toHaveTextContent(
      'This closes nothing: an order is working to close your open position. Cancel it in Orders first.'
    )
    expect(all).not.toHaveTextContent('This cannot be undone.')
    const closeAll = within(all).getByRole('button', { name: 'Close All' })
    expect(closeAll).toBeDisabled()
    fireEvent.click(closeAll)
    await settle()
    expect(api.closeAllPositions).not.toHaveBeenCalled()
    await tap.click(within(all).getByRole('button', { name: 'Close' }))
    await settle()
    expect(screen.queryByRole('dialog', { name: 'Close All Positions?' })).toBeNull()
    expect(api.closeAllPositions).not.toHaveBeenCalled()
  })

  // v0.25.0 held review F5: Close All was off on the order book read beside the table, up to 45 s
  // old: a stop cancelled outside the app with no push kept it off ("This closes nothing").
  describe('on a wide screen, Close All decides on the order book read as its question opens', () => {
    const CLOSES =
      'This closes your open position at market price: sell 65 NIFTY 25,900 CE. This cannot be undone.'

    it('a stop gone since the table’s read does not keep it off', async () => {
      const tap = user()
      await renderAt('wide', [LONG], BUY, STOP)
      const reads = api.getOrders.mock.calls.length
      // The stop is cancelled outside the app, and no push comes.
      api.getOrders.mockResolvedValue(orders(BUY))
      await tap.click(screen.getByRole('button', { name: /Close All/ }))
      await settle()
      const all = asked('Close All Positions?')
      expect(within(all).getByRole('button', { name: 'Close All' })).toBeEnabled()
      expect(all).toHaveTextContent(CLOSES)
      expect(stays(all)).toEqual([])
      expect(within(all).getByRole('button', { name: 'Cancel' })).toBeInTheDocument()
      // One read of the order book, as the question opened.
      expect(api.getOrders).toHaveBeenCalledTimes(reads + 1)
      await tap.click(within(all).getByRole('button', { name: 'Close All' }))
      await settle()
      expect(api.closeAllPositions.mock.calls).toEqual([[]])
    })

    it('is offered while that read is on its way, saying nothing of orders, and sends as before', async () => {
      const tap = user()
      await renderAt('wide', [LONG], BUY, STOP)
      api.getOrders.mockReturnValue(new Promise(() => {}))
      await tap.click(screen.getByRole('button', { name: /Close All/ }))
      await settle()
      const all = asked('Close All Positions?')
      expect(all).toHaveTextContent(CLOSES)
      expect(stays(all)).toEqual([])
      // v0.26.0: it says that it is reading them, as the phone's does.
      expect(all.querySelector('[data-orders="reading"]')).toHaveTextContent(
        'Reading your orders now.'
      )
      await tap.click(within(all).getByRole('button', { name: 'Close All' }))
      await settle()
      expect(api.closeAllPositions.mock.calls).toEqual([[]])
    })

    it('is offered when that read fails', async () => {
      const tap = user()
      await renderAt('wide', [LONG], BUY, STOP)
      api.getOrders.mockResolvedValue({ status: 'error', message: 'no' })
      await tap.click(screen.getByRole('button', { name: /Close All/ }))
      await settle()
      const all = asked('Close All Positions?')
      expect(all).toHaveTextContent(CLOSES)
      expect(all.querySelector('[data-orders="failed"]')).toHaveTextContent(
        'Your orders could not be read just now'
      )
      expect(within(all).getByRole('button', { name: 'Close All' })).toBeEnabled()
    })

    it('reads again each time it opens, and a push while it is open moves it', async () => {
      const tap = user()
      await renderAt('wide', [LONG], BUY)
      const reads = api.getOrders.mock.calls.length
      // A stop placed since, seen by the question's own read: nothing to close.
      api.getOrders.mockResolvedValue(orders(BUY, STOP))
      await tap.click(screen.getByRole('button', { name: /Close All/ }))
      await settle()
      let all = asked('Close All Positions?')
      expect(within(all).getByRole('button', { name: 'Close All' })).toBeDisabled()
      // Its stop is cancelled and the push says so: Close All is offered at once.
      act(() => socket.fire('order_update', { orderid: 'S1', order_status: 'cancelled' }))
      expect(within(all).getByRole('button', { name: 'Close All' })).toBeEnabled()
      await tap.click(within(all).getByRole('button', { name: 'Cancel' }))
      await settle()
      // Opened again: read again, and its answer decides, not the push before it.
      await tap.click(screen.getByRole('button', { name: /Close All/ }))
      await settle()
      expect(api.getOrders).toHaveBeenCalledTimes(reads + 2)
      all = asked('Close All Positions?')
      expect(within(all).getByRole('button', { name: 'Close All' })).toBeDisabled()
      expect(api.closeAllPositions).not.toHaveBeenCalled()
    })

    it('in Analyze, reads nothing more and is never off', async () => {
      const tap = user()
      theme.appMode = 'analyzer'
      await renderAt('wide', [LONG], BUY, STOP)
      const reads = api.getOrders.mock.calls.length
      await tap.click(screen.getByRole('button', { name: /Close All/ }))
      await settle()
      expect(api.getOrders).toHaveBeenCalledTimes(reads)
      const all = asked('Close All Positions?')
      expect(within(all).getByRole('button', { name: 'Close All' })).toBeEnabled()
    })
  })

  // v0.26.0: the phone's Exit all decided on the order book its cards last read, which has no timer
  // of its own: after a stop cancelled outside SUDARSHAN with no push it said "This closes nothing"
  // over a position it would close, for as long as the page stayed open.
  describe('on a phone, Exit all decides on the order book read as its question opens', () => {
    const CLOSES =
      'This closes your open position at market price: sell 65 NIFTY 25,900 CE. This cannot be undone.'
    const NOTHING =
      'This closes nothing: an order is working to close your open position. Cancel it in Orders first.'
    const READING =
      'Reading your orders now. A position with an order working to close it stays open: this will name it.'
    const FAILED =
      'Your orders could not be read just now, so this cannot say what stays open. Exit all reads them again before it sends anything, and names each position it leaves open.'
    const tapExitAll = (tap: ReturnType<typeof user>) =>
      tap.click(screen.getByRole('button', { name: 'Exit all' }))
    const line = (dialog: HTMLElement) => dialog.querySelector('[data-orders]')

    it('a stop gone since the cards’ read does not say "This closes nothing", and Exit all sends', async () => {
      const tap = user()
      await renderAt('phone', [LONG], BUY, STOP)
      const reads = [api.getOrders.mock.calls.length, api.getPositions.mock.calls.length]
      // The stop is cancelled outside the app, and no push comes.
      api.getOrders.mockResolvedValue(orders(BUY))
      await tapExitAll(tap)
      await settle()
      const all = asked('Exit all positions?')
      expect(all).toHaveTextContent(CLOSES)
      expect(all).not.toHaveTextContent('This closes nothing')
      expect(stays(all)).toEqual([])
      expect(line(all)).toBeNull()
      // One read of each book, as the question opened, and the card behind follows it.
      expect(api.getOrders).toHaveBeenCalledTimes(reads[0] + 1)
      expect(api.getPositions).toHaveBeenCalledTimes(reads[1] + 1)
      expect(document.querySelector('[data-cover]')).toHaveTextContent('No stop')
      const exitAll = within(all).getByRole('button', { name: 'Exit all' })
      expect(exitAll).toBeEnabled()
      await tap.click(exitAll)
      await settle()
      expect(api.closeAllPositions.mock.calls).toEqual([[]])
    })

    it('says it is reading, never "This closes nothing", and Exit all sends meanwhile', async () => {
      const tap = user()
      await renderAt('phone', [LONG], BUY, STOP)
      api.getOrders.mockReturnValue(new Promise(() => {}))
      await tapExitAll(tap)
      await settle()
      const all = asked('Exit all positions?')
      expect(all).toHaveTextContent(CLOSES)
      expect(all).not.toHaveTextContent('This closes nothing')
      expect(line(all)).toHaveAttribute('data-orders', 'reading')
      expect(line(all)).toHaveTextContent(READING)
      expect(within(all).getByRole('status')).toBe(line(all))
      expect(line(all)?.querySelector('svg')).not.toBeNull()
      await tap.click(within(all).getByRole('button', { name: 'Exit all' }))
      await settle()
      expect(api.closeAllPositions.mock.calls).toEqual([[]])
    })

    it('then takes the read’s answer: with every position kept open it says so and is off', async () => {
      const tap = user()
      await renderAt('phone', [LONG], BUY)
      let answer: (value: unknown) => void = () => {}
      api.getOrders.mockReturnValue(
        new Promise((resolve) => {
          answer = resolve
        })
      )
      await tapExitAll(tap)
      await settle()
      const all = asked('Exit all positions?')
      expect(line(all)).toHaveAttribute('data-orders', 'reading')
      await act(async () => answer(orders(BUY, STOP)))
      expect(line(all)).toBeNull()
      expect(all).toHaveTextContent(NOTHING)
      expect(within(all).getByRole('button', { name: 'Exit all' })).toBeDisabled()
    })

    it('says when the orders could not be read, and stays on', async () => {
      const tap = user()
      await renderAt('phone', [LONG], BUY, STOP)
      api.getOrders.mockResolvedValue({ status: 'error', message: 'no' })
      await tapExitAll(tap)
      await settle()
      const all = asked('Exit all positions?')
      expect(all).toHaveTextContent(CLOSES)
      expect(all).not.toHaveTextContent('This closes nothing')
      expect(line(all)).toHaveAttribute('data-orders', 'failed')
      expect(line(all)).toHaveTextContent(FAILED)
      await tap.click(within(all).getByRole('button', { name: 'Exit all' }))
      await settle()
      expect(api.closeAllPositions.mock.calls).toEqual([[]])
    })

    it('says so after 10 s with no answer, and a late answer still decides', async () => {
      const tap = user()
      await renderAt('phone', [LONG], BUY)
      let answer: (value: unknown) => void = () => {}
      api.getOrders.mockReturnValue(
        new Promise((resolve) => {
          answer = resolve
        })
      )
      await tapExitAll(tap)
      await settle()
      const all = asked('Exit all positions?')
      await act(async () => {
        await vi.advanceTimersByTimeAsync(9_000)
      })
      expect(line(all)).toHaveAttribute('data-orders', 'reading')
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1_500)
      })
      expect(line(all)).toHaveAttribute('data-orders', 'failed')
      expect(within(all).getByRole('button', { name: 'Exit all' })).toBeEnabled()
      await act(async () => answer(orders(BUY, STOP)))
      expect(line(all)).toBeNull()
      expect(all).toHaveTextContent(NOTHING)
    })

    it('reads again each time it opens, and a push while it is open moves it', async () => {
      const tap = user()
      await renderAt('phone', [LONG], BUY)
      const reads = api.getOrders.mock.calls.length
      api.getOrders.mockResolvedValue(orders(BUY, STOP))
      await tapExitAll(tap)
      await settle()
      let all = asked('Exit all positions?')
      expect(within(all).getByRole('button', { name: 'Exit all' })).toBeDisabled()
      act(() => socket.fire('order_update', { orderid: 'S1', order_status: 'cancelled' }))
      expect(within(all).getByRole('button', { name: 'Exit all' })).toBeEnabled()
      await tap.click(within(all).getByRole('button', { name: 'Cancel' }))
      await settle()
      api.getOrders.mockReturnValue(new Promise(() => {}))
      await tapExitAll(tap)
      await settle()
      expect(api.getOrders).toHaveBeenCalledTimes(reads + 2)
      // The opening before it says nothing about this one.
      all = asked('Exit all positions?')
      expect(line(all)).toHaveAttribute('data-orders', 'reading')
      expect(api.closeAllPositions).not.toHaveBeenCalled()
    })

    it('a position gone since the cards’ read: nothing to exit, said, and nothing is sent', async () => {
      const tap = user()
      await renderAt('phone', [LONG], BUY)
      api.getPositions.mockResolvedValue({
        status: 'success',
        data: [{ ...LONG, quantity: 0, day_sell_quantity: 65 }],
      })
      await tapExitAll(tap)
      await settle()
      const all = asked('Exit all positions?')
      expect(all).toHaveTextContent('Nothing is open any more, so there is nothing to exit.')
      expect(all).not.toHaveTextContent('This cannot be undone.')
      expect(line(all)).toBeNull()
      const exitAll = within(all).getByRole('button', { name: 'Exit all' })
      expect(exitAll).toBeDisabled()
      fireEvent.click(exitAll)
      await settle()
      expect(api.closeAllPositions).not.toHaveBeenCalled()
      expect(within(all).getByRole('button', { name: 'Close' })).toBeEnabled()
    })

    it('in Analyze, reads nothing more, and says nothing of a read', async () => {
      const tap = user()
      theme.appMode = 'analyzer'
      await renderAt('phone', [LONG], BUY, STOP)
      const reads = [api.getOrders.mock.calls.length, api.getPositions.mock.calls.length]
      await tapExitAll(tap)
      await settle()
      expect(api.getOrders).toHaveBeenCalledTimes(reads[0])
      expect(api.getPositions).toHaveBeenCalledTimes(reads[1])
      const all = asked('Exit all positions?')
      expect(line(all)).toBeNull()
      expect(within(all).getByRole('button', { name: 'Exit all' })).toBeEnabled()
    })
  })

  it('on a wide screen, Close All with something to close is offered and sends as before', async () => {
    const tap = user()
    await renderAt('wide', [LONG, SHARES], BUY, STOP)
    await tap.click(screen.getByRole('button', { name: /Close All/ }))
    const all = asked('Close All Positions?')
    expect(within(all).getByRole('button', { name: 'Cancel' })).toBeInTheDocument()
    await tap.click(within(all).getByRole('button', { name: 'Close All' }))
    await settle()
    expect(api.closeAllPositions).toHaveBeenCalledTimes(1)
  })

  // Words only: what each question sends is what it sent before, stop or no stop. These pass on
  // the code before N14.4 as well.
  it.each([
    ['no order working', [BUY]],
    ['a stop working', [BUY, STOP]],
  ])('Exit and Exit all send what they always sent, with %s', async (_case, book) => {
    const tap = user()
    await renderAt('phone', [LONG, SHARES], ...book)
    await tap.click(screen.getByRole('button', { name: /NIFTY 25,900 CE/ }))
    await tap.click(within(sheet()).getByRole('button', { name: /^Exit(?! part)/ }))
    await tap.click(within(asked('Exit NIFTY 25,900 CE?')).getByRole('button', { name: 'Exit' }))
    await settle()
    expect(api.closePosition.mock.calls).toEqual([[CALL, 'NFO', 'MIS']])
    await act(async () => {
      await vi.advanceTimersByTimeAsync(200_000)
    })
    await settle()
    await tap.click(screen.getByRole('button', { name: 'Exit all' }))
    await tap.click(within(asked('Exit all positions?')).getByRole('button', { name: 'Exit all' }))
    await settle()
    expect(api.closeAllPositions.mock.calls).toEqual([[]])
  })
})
