/**
 * A chart line's sheet (M4.7, C6): each action is the page's own call, made
 * once however it is tapped, through the open guard, and held "sent" by
 * `books/sent.ts`; nothing here is a new way to send an order.
 */
import { QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { AlertRow } from '@/api/marketAlerts'
import { createQueryClient } from '@/app/providers'
import { useThemeStore } from '@/stores/themeStore'
import { resetAlertActionsForTests } from '@/sudarshan/alerts/actions'
import { resetOrderMemoryForTests } from '@/sudarshan/books/orderFold'
import { modifyOrderSend } from '@/sudarshan/books/orderSends'
import { beginSends, resetSentForTests } from '@/sudarshan/books/sent'
import { OPEN_GUARD } from '@/sudarshan/watchlist/openGuard'
import type { Order, Position } from '@/types/trading'
import { LineSheet, type LineSheetProps } from './LineSheet'
import { type ChartLine, linesOf } from './overlays'
import { PriceStore } from './prices'
import type { ChartBooks } from './useChartLines'

const api = vi.hoisted(() => ({
  closePosition: vi.fn(),
  cancelOrder: vi.fn(),
  modifyOrder: vi.fn(),
  getOrders: vi.fn(),
  remove: vi.fn(),
  toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))
vi.mock('@/api/trading', () => ({ tradingApi: api }))
// N9.4: the lot and tick the three position actions need, and a stand-in for the order ticket
// that prints what it was opened with (the real one is exercised in the books' own tests).
vi.mock('@/sudarshan/watchlist/api', () => ({
  contractOf: async () => ({ lotSize: 65, tickSize: 0.05 }),
}))
// N14.2: the covering stop's modify sheet reads the order's own quote while it is open.
vi.mock('@/hooks/useLiveQuote', () => ({
  useLiveQuote: () => ({
    data: { ltp: 140, close: 131, change: 9, changePercent: 6.87, depth: undefined },
    isLive: false,
    isConnected: false,
    isLoading: false,
    isPaused: false,
    isFallbackMode: false,
    dataSource: 'none',
    refresh: async () => {},
    feed: { lastTickAt: null, lastUpdateAt: null, due: 1, connected: true, noTrade: false },
    calendar: {
      isLoading: false,
      error: null,
      isMarketOpen: () => true,
      isAnyMarketOpen: () => true,
    },
  }),
}))
vi.mock('@/components/trading/PlaceOrderDialog', async (importOriginal) => {
  const { createElement } = await import('react')
  return {
    // The ticket's figure helpers stay real: the modify sheet's outcome line reads by the tick.
    ...(await importOriginal<typeof import('@/components/trading/PlaceOrderDialog')>()),
    PlaceOrderDialog: (props: Record<string, unknown>) =>
      props.open
        ? createElement(
            'section',
            { 'aria-label': 'Order ticket' },
            `${props.action} ${props.symbol} ${props.product} ${props.priceType} qty ${props.quantity} price ${props.price ?? '-'} trigger ${props.triggerPrice ?? '-'} ${props.strategy} ${props.fromPosition ? 'from a position' : 'plain'}`
          )
        : null,
  }
})
vi.mock('@/api/marketAlerts', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/marketAlerts')>()),
  marketAlertsApi: { remove: api.remove },
}))
vi.mock('@/utils/toast', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/utils/toast')>()),
  showToast: api.toast,
  toast: api.toast,
}))

const SYMBOL = 'NIFTY18NOV2625900CE'
const held: Position = {
  symbol: SYMBOL,
  exchange: 'NFO',
  product: 'NRML',
  quantity: 65,
  average_price: 131.2,
  ltp: 140,
  pnl: 572,
  pnlpercent: 6.7,
}
const stop: Order = {
  symbol: SYMBOL,
  exchange: 'NFO',
  action: 'SELL',
  quantity: 65,
  price: 119.5,
  trigger_price: 120,
  pricetype: 'SL',
  product: 'NRML',
  orderid: 'A1',
  order_status: 'trigger pending',
  timestamp: '2026-11-16 10:41:51',
}
const watch = {
  id: 7,
  version: 3,
  status: 'active',
  kind: 'price',
  symbol: SYMBOL,
  exchange: 'NFO',
  params: { op: 'at_or_above', level: '150' },
} as AlertRow

const refresh = vi.fn(async () => {})
const books = (over: Partial<ChartBooks> = {}): ChartBooks => ({
  positions: [held],
  orders: [stop],
  bookAt: Date.now(),
  sandbox: false,
  loading: false,
  failed: false,
  refresh,
  ...over,
})
const drawn = (from: ChartBooks = books()): ChartLine[] =>
  linesOf({
    symbol: SYMBOL,
    exchange: 'NFO',
    decimals: 2,
    positions: from.positions,
    orders: from.orders,
    alerts: [watch],
  }).lines

const handlers = { onClose: vi.fn(), onAdd: vi.fn(), onEditAlert: vi.fn() }

function sheet(ids: string[] | null, over: Partial<LineSheetProps> = {}) {
  const from = over.books ?? books()
  return (
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter>
        <LineSheet
          ids={ids}
          lines={drawn(from)}
          books={from}
          apiKey="test-key"
          tick={0.05}
          canAdd
          prices={new PriceStore((run) => run())}
          quiet={false}
          {...handlers}
          {...over}
        />
      </MemoryRouter>
    </QueryClientProvider>
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  resetSentForTests()
  resetOrderMemoryForTests()
  resetAlertActionsForTests()
  useThemeStore.setState({ appMode: 'live' })
  api.closePosition.mockResolvedValue({ status: 'success', orderid: 'X9' })
  api.cancelOrder.mockResolvedValue({ status: 'success', data: { orderid: 'A1' } })
  api.modifyOrder.mockResolvedValue({ status: 'success' })
  api.getOrders.mockResolvedValue({ status: 'success', data: { orders: [stop], statistics: {} } })
  api.remove.mockResolvedValue({})
})
afterEach(() => {
  OPEN_GUARD.ms = 0
  vi.useRealTimers()
})

const actions = () => screen.getByRole('dialog', { name: 'NIFTY 25,900 CE' })

describe("a position line's sheet", () => {
  it('offers Exit and Add, saying what each sends, with the P&L beside the name', () => {
    render(sheet(['position:NRML']))
    const dialog = within(actions())
    expect(actions()).toHaveTextContent('Buy 65 @ 131.20')
    expect(actions()).toHaveTextContent('+₹572.00')
    expect(dialog.getByRole('button', { name: /^Exit(?! part)/ })).toHaveTextContent(
      'Sell 65 at market'
    )
    expect(dialog.getByRole('button', { name: /^Add/ })).toHaveTextContent('Buy more')
    // An order's own Modify and Cancel are on its line; the position's covering stop is
    // changed from its own Modify stop (N14.2).
    expect(dialog.queryByRole('button', { name: /^Modify$|Cancel order/ })).toBeNull()
  })

  it("asks first, then sends the Positions page's own close once, in the position's product", async () => {
    render(sheet(['position:NRML']))
    await userEvent.click(within(actions()).getByRole('button', { name: /^Exit(?! part)/ }))
    expect(api.closePosition).not.toHaveBeenCalled()
    const confirm = screen.getByRole('dialog', { name: /^Exit NIFTY.*: sell 65 at market\?$/ })
    expect(confirm).toHaveTextContent('Sells 65 (NRML) at market price to close this position.')
    const yes = within(confirm).getByRole('button', { name: 'Exit' })
    // A double tap is one exit.
    fireEvent.click(yes)
    fireEvent.click(yes)
    await waitFor(() => expect(api.closePosition).toHaveBeenCalledTimes(1))
    expect(api.closePosition).toHaveBeenCalledWith(SYMBOL, 'NFO', 'NRML')
    await waitFor(() =>
      // v0.25.0: the contract as every toast names it (its year only once it is not this one's).
      expect(api.toast.success).toHaveBeenCalledWith(
        expect.stringMatching(/^Exit sent: sell 65 NIFTY 25,900 CE · 18 Nov( 2026)?$/),
        'positions',
        // v0.26.0: one toast with the server's own word on it.
        { id: expect.stringMatching(/^live-order:/) }
      )
    )
    expect(refresh).toHaveBeenCalled()
  })

  it('stays "Exit sent" after it, and a second exit cannot be sent while it is held', async () => {
    render(sheet(['position:NRML']))
    await userEvent.click(within(actions()).getByRole('button', { name: /^Exit(?! part)/ }))
    await userEvent.click(
      within(screen.getByRole('dialog', { name: /^Exit NIFTY/ })).getByRole('button', {
        name: 'Exit',
      })
    )
    const exit = await waitFor(() => {
      const button = within(actions()).getByRole('button', { name: /^Exit(?! part)/ })
      expect(button).toHaveTextContent('Exit sent')
      return button
    })
    expect(exit).toBeDisabled()
    fireEvent.click(exit)
    expect(screen.queryByRole('dialog', { name: /^Exit NIFTY/ })).toBeNull()
    expect(api.closePosition).toHaveBeenCalledTimes(1)
  })

  it('reads "not confirmed", never a refusal, when the exit may have reached the broker', async () => {
    api.closePosition.mockRejectedValue(
      Object.assign(new Error('timeout'), { isAxiosError: true, code: 'ECONNABORTED' })
    )
    render(sheet(['position:NRML']))
    await userEvent.click(within(actions()).getByRole('button', { name: /^Exit(?! part)/ }))
    await userEvent.click(
      within(screen.getByRole('dialog', { name: /^Exit NIFTY/ })).getByRole('button', {
        name: 'Exit',
      })
    )
    await waitFor(() => expect(api.toast.warning).toHaveBeenCalled())
    expect(api.toast.error).not.toHaveBeenCalled()
    await waitFor(() =>
      expect(within(actions()).getByRole('button', { name: /^Exit(?! part)/ })).toBeDisabled()
    )
  })

  it("says the exit goes to the sandbox in Analyze mode, where the page's call sends it", async () => {
    useThemeStore.setState({ appMode: 'analyzer' })
    render(sheet(['position:NRML'], { books: books({ sandbox: true }) }))
    expect(within(actions()).getByRole('button', { name: /^Exit(?! part)/ })).toHaveTextContent(
      'Sell 65 in the sandbox'
    )
    await userEvent.click(within(actions()).getByRole('button', { name: /^Exit(?! part)/ }))
    expect(screen.getByRole('dialog', { name: /^Exit NIFTY/ })).toHaveTextContent(
      'Analyze mode is on, so nothing goes to Upstox.'
    )
  })

  it('hands Add the position, so the ticket opens on its side and product; off until the lot is known', async () => {
    const { rerender } = render(sheet(['position:NRML'], { canAdd: false }))
    expect(within(actions()).getByRole('button', { name: /^Add/ })).toBeDisabled()
    rerender(sheet(['position:NRML']))
    await userEvent.click(within(actions()).getByRole('button', { name: /^Add/ }))
    expect(handlers.onAdd).toHaveBeenCalledWith(held)
    expect(api.closePosition).not.toHaveBeenCalled()
  })

  it('takes no tap for half a second after it opens, nor does its confirmation', () => {
    vi.useFakeTimers()
    OPEN_GUARD.ms = 500
    render(sheet(['position:NRML']))
    const exit = () => within(actions()).getByRole('button', { name: /^Exit(?! part)/ })
    fireEvent.click(exit())
    expect(screen.queryByRole('dialog', { name: /^Exit NIFTY/ })).toBeNull()
    act(() => void vi.advanceTimersByTime(500))
    fireEvent.click(exit())
    const yes = within(screen.getByRole('dialog', { name: /^Exit NIFTY/ })).getByRole('button', {
      name: 'Exit',
    })
    fireEvent.click(yes)
    expect(api.closePosition).not.toHaveBeenCalled()
    act(() => void vi.advanceTimersByTime(500))
    fireEvent.click(yes)
    expect(api.closePosition).toHaveBeenCalledTimes(1)
  })
})

describe("a position line's sheet: Stop, Target and Exit part (N9.4)", () => {
  const ticket = () => screen.queryByRole('region', { name: 'Order ticket' })
  const bare = () => books({ orders: [] })

  it('opens the order ticket filled in by the rule for each, and sends nothing', async () => {
    const prices = new PriceStore((run) => run())
    render(sheet(['position:NRML'], { books: bare(), prices }))
    const dialog = within(actions())
    await waitFor(() => expect(dialog.getByRole('button', { name: 'Stop' })).toBeEnabled())
    await userEvent.click(dialog.getByRole('button', { name: 'Stop' }))
    // 20% under 131.20 on the tick, and the limit 1% (at least 50 paise) under that.
    expect(ticket()).toHaveTextContent(
      `SELL ${SYMBOL} NRML SL qty 65 price 103.9 trigger 104.95 Positions from a position`
    )
    expect(api.closePosition).not.toHaveBeenCalled()
    expect(api.modifyOrder).not.toHaveBeenCalled()
  })

  it('offers Exit part once the chart has a last price, at that price for one lot', async () => {
    const prices = new PriceStore((run) => run())
    render(sheet(['position:NRML'], { books: bare(), prices }))
    const dialog = within(actions())
    await waitFor(() => expect(dialog.getByRole('button', { name: 'Target' })).toBeEnabled())
    expect(dialog.getByRole('button', { name: 'Exit part' })).toBeDisabled()
    act(() => prices.set({ ltp: 140.02 } as Parameters<PriceStore['set']>[0]))
    await userEvent.click(dialog.getByRole('button', { name: 'Exit part' }))
    expect(ticket()).toHaveTextContent('SELL')
    expect(ticket()).toHaveTextContent('LIMIT qty 65 price 140 trigger -')
  })

  it('offers Modify for the stop that already covers the position, never a second stop', async () => {
    render(sheet(['position:NRML']))
    const dialog = within(actions())
    // N14.2 on the chart: a button that opens the stop's own modify sheet here, not a link away.
    expect(await dialog.findByRole('button', { name: 'Modify stop' })).toBeEnabled()
    expect(dialog.queryByRole('link', { name: 'Modify stop' })).toBeNull()
    expect(dialog.queryByRole('button', { name: 'Stop' })).toBeNull()
    expect(actions()).toHaveTextContent('Stop: sell 65 if it falls to ₹120.00')
  })

  it("opens that stop's modify sheet over the line and sends the Orders page's own modify, once (N14.2)", async () => {
    render(sheet(['position:NRML']))
    fireEvent.click(await within(actions()).findByRole('button', { name: 'Modify stop' }))
    const modify = () => screen.getByRole('dialog', { name: 'Modify NIFTY 25,900 CE' })
    fireEvent.click(
      await within(modify()).findByRole('button', { name: 'Trigger price up by 0.05' })
    )
    const send = within(modify()).getByRole('button', { name: 'Modify order' })
    fireEvent.click(send)
    fireEvent.click(send)
    fireEvent.click(send)
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: 'Modify NIFTY 25,900 CE' })).toBeNull()
    )
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)
    const sent = api.modifyOrder.mock.calls[0]
    // The very call the Orders page makes for the same edit of its form.
    api.modifyOrder.mockClear()
    await modifyOrderSend(
      stop,
      { quantity: 65, price: 119.5, trigger_price: 120.05, pricetype: 'SL' },
      () => {}
    )
    expect(sent).toEqual(api.modifyOrder.mock.calls[0])
    expect(sent).toEqual([
      'A1',
      {
        symbol: SYMBOL,
        exchange: 'NFO',
        action: 'SELL',
        product: 'NRML',
        pricetype: 'SL',
        quantity: 65,
        price: 119.5,
        trigger_price: 120.05,
      },
    ])
    // The position's sheet stays, and the chart's own order book is read after the answer.
    expect(actions()).toBeInTheDocument()
    expect(handlers.onClose).not.toHaveBeenCalled()
    await waitFor(() => expect(refresh).toHaveBeenCalled(), { timeout: 3_000 })
    expect(api.closePosition).not.toHaveBeenCalled()
    expect(api.cancelOrder).not.toHaveBeenCalled()
  })

  it('links to Orders when two stops cover the position, where they stand together', async () => {
    const twice = { ...held, quantity: 130 }
    const second = { ...stop, orderid: 'A2', trigger_price: 115, price: 114.5 }
    render(
      sheet(['position:NRML'], { books: books({ positions: [twice], orders: [stop, second] }) })
    )
    const dialog = within(actions())
    const modify = await dialog.findByRole('link', { name: 'Modify stop' })
    expect(modify).toHaveAttribute('href', '/orderbook?row=A1')
    expect(dialog.queryByRole('button', { name: 'Modify stop' })).toBeNull()
  })

  it('keeps Stop and Target shut while the books are unread, and all three while an exit is held', async () => {
    const { rerender } = render(
      sheet(['position:NRML'], { books: books({ orders: [], bookAt: null, loading: true }) })
    )
    // Lines are drawn from the last book; the cover is not judged until one is read.
    expect(within(actions()).getByRole('button', { name: 'Stop' })).toBeDisabled()
    expect(within(actions()).getByRole('button', { name: 'Target' })).toBeDisabled()
    rerender(sheet(['position:NRML'], { books: bare() }))
    await waitFor(() =>
      expect(within(actions()).getByRole('button', { name: 'Stop' })).toBeEnabled()
    )
    await userEvent.click(within(actions()).getByRole('button', { name: /^Exit(?! part)/ }))
    await userEvent.click(
      within(screen.getByRole('dialog', { name: /^Exit NIFTY/ })).getByRole('button', {
        name: 'Exit',
      })
    )
    await waitFor(() => expect(api.closePosition).toHaveBeenCalledTimes(1))
    for (const name of ['Stop', 'Target', 'Exit part']) {
      expect(within(actions()).getByRole('button', { name })).toBeDisabled()
    }
  })

  it('is absent for an instrument that takes no orders', () => {
    render(sheet(['position:NRML'], { canAdd: false }))
    expect(within(actions()).queryByRole('button', { name: 'Stop' })).toBeNull()
    expect(within(actions()).queryByRole('button', { name: 'Modify stop' })).toBeNull()
    expect(within(actions()).queryByRole('link', { name: 'Modify stop' })).toBeNull()
  })
})

describe("an order line's sheet", () => {
  it('asks first, then sends the Orders page\'s own cancel once, and stays "Cancel sent"', async () => {
    render(sheet(['order:A1:trigger']))
    expect(actions()).toHaveTextContent('SELL 65 SL trigger 120.00')
    await userEvent.click(within(actions()).getByRole('button', { name: 'Cancel order' }))
    expect(api.cancelOrder).not.toHaveBeenCalled()
    const confirm = screen.getByRole('dialog', { name: 'Cancel this order?' })
    expect(confirm).toHaveTextContent('The order stops working at the exchange.')
    const yes = within(confirm).getByRole('button', { name: 'Cancel order' })
    fireEvent.click(yes)
    fireEvent.click(yes)
    await waitFor(() => expect(api.cancelOrder).toHaveBeenCalledTimes(1))
    expect(api.cancelOrder).toHaveBeenCalledWith('A1')
    const cancel = await waitFor(() =>
      within(actions()).getByRole('button', { name: 'Cancel sent' })
    )
    expect(cancel).toBeDisabled()
    // A cancel on its way holds Modify too.
    expect(within(actions()).getByRole('button', { name: 'Modify' })).toBeDisabled()
  })

  it('lets a held cancel go when the order book shows the order final', async () => {
    const { rerender } = render(sheet(['order:A1:trigger']))
    await userEvent.click(within(actions()).getByRole('button', { name: 'Cancel order' }))
    await userEvent.click(
      within(screen.getByRole('dialog', { name: 'Cancel this order?' })).getByRole('button', {
        name: 'Cancel order',
      })
    )
    await waitFor(() => within(actions()).getByRole('button', { name: 'Cancel sent' }))
    // The book now shows it cancelled: its lines are gone, and so is the sheet.
    rerender(
      sheet(['order:A1:trigger'], {
        books: books({ orders: [{ ...stop, order_status: 'cancelled' }], bookAt: Date.now() + 1 }),
      })
    )
    await waitFor(() => expect(handlers.onClose).toHaveBeenCalled())
  })

  it("modifies through the Orders page's own call: the whole order back, with what was changed", async () => {
    render(sheet(['order:A1:price']))
    await userEvent.click(within(actions()).getByRole('button', { name: 'Modify' }))
    const form = within(actions())
    expect(form.getByLabelText('Quantity')).toHaveValue(65)
    expect(form.getByLabelText('Trigger price')).toHaveValue(120)
    const price = form.getByLabelText('Price')
    await userEvent.clear(price)
    await userEvent.type(price, '118.5')
    const send = form.getByRole('button', { name: 'Modify order' })
    fireEvent.click(send)
    fireEvent.click(send)
    await waitFor(() => expect(api.modifyOrder).toHaveBeenCalledTimes(1))
    expect(api.modifyOrder).toHaveBeenCalledWith('A1', {
      symbol: SYMBOL,
      exchange: 'NFO',
      action: 'SELL',
      product: 'NRML',
      pricetype: 'SL',
      quantity: 65,
      price: 118.5,
      trigger_price: 120,
    })
    await waitFor(() => expect(handlers.onClose).toHaveBeenCalled())
    // v0.25.0: the order as it now stands ("Order modified: A1" before).
    expect(api.toast.success).toHaveBeenCalledWith(
      expect.stringMatching(
        /^Change sent: sell 65 NIFTY 25,900 CE · 18 Nov( 2026)? if the price falls to 120\.00, limit 118\.50$/
      ),
      'orders'
    )
  })

  it('sends nothing for a figure that cannot be sent, and says which', async () => {
    render(sheet(['order:A1:price']))
    await userEvent.click(within(actions()).getByRole('button', { name: 'Modify' }))
    const form = within(actions())
    await userEvent.clear(form.getByLabelText('Price'))
    expect(form.getByText('Enter a price above 0.')).toBeVisible()
    expect(form.getByRole('button', { name: 'Modify order' })).toBeDisabled()
    await userEvent.type(form.getByLabelText('Price'), '119')
    await userEvent.clear(form.getByLabelText('Quantity'))
    await userEvent.type(form.getByLabelText('Quantity'), '0')
    expect(form.getByText('Enter a whole quantity above 0.')).toBeVisible()
    fireEvent.submit(form.getByLabelText('Quantity').closest('form') as HTMLFormElement)
    expect(api.modifyOrder).not.toHaveBeenCalled()
  })

  // v0.25.0 (the stray read v0250-held saw in a later test): the book read a modify asks for a
  // second later is the chart's own, so a chart that has gone meanwhile reads nothing.
  it('drops the book read a modify asks for once the chart has gone', async () => {
    const chart = new AbortController()
    const mine = vi.fn(async () => {})
    render(
      sheet(['order:A1:price'], { books: books({ refresh: mine, readSignal: () => chart.signal }) })
    )
    await userEvent.click(within(actions()).getByRole('button', { name: 'Modify' }))
    const form = within(actions())
    await userEvent.clear(form.getByLabelText('Price'))
    await userEvent.type(form.getByLabelText('Price'), '118.5')
    fireEvent.click(form.getByRole('button', { name: 'Modify order' }))
    await waitFor(() => expect(handlers.onClose).toHaveBeenCalled())
    chart.abort()
    await new Promise((resolve) => setTimeout(resolve, 1300))
    expect(mine).not.toHaveBeenCalled()
  })

  it("keeps the form open with the refusal in the broker's words when a modify is refused", async () => {
    api.modifyOrder.mockResolvedValue({ status: 'error', message: 'Price out of range' })
    render(sheet(['order:A1:price']))
    await userEvent.click(within(actions()).getByRole('button', { name: 'Modify' }))
    await userEvent.click(within(actions()).getByRole('button', { name: 'Modify order' }))
    await waitFor(() =>
      expect(api.toast.error).toHaveBeenCalledWith(
        'Not changed: Price out of range.',
        'orders',
        expect.objectContaining({ description: expect.stringContaining('stands as it was') })
      )
    )
    expect(handlers.onClose).not.toHaveBeenCalled()
    expect(within(actions()).getByLabelText('Price')).toBeVisible()
  })
})

// v0.25.0: the hold on a second change (books/sent.ts, kind 'modify'), as the Modify sheets keep it.
describe("an order line's sheet: one change at a time", () => {
  const WAIT =
    'A change for this order is on its way: no answer yet. Wait for it before changing the order again.'
  const openForm = async () => {
    await userEvent.click(within(actions()).getByRole('button', { name: 'Modify' }))
    return within(actions())
  }

  it('sends no second change while the first has no answer, from a sheet closed and opened again', async () => {
    let answer: (value: unknown) => void = () => {}
    api.modifyOrder.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    const first = render(sheet(['order:A1:price']))
    await userEvent.click((await openForm()).getByRole('button', { name: 'Modify order' }))
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)
    // Its own form says the change is on its way.
    expect(actions()).toHaveTextContent(WAIT)
    first.unmount()

    // Closed and opened again, with no answer yet: Modify waits, and says why.
    render(sheet(['order:A1:price']))
    expect(actions()).toHaveTextContent(WAIT)
    expect(within(actions()).getByRole('button', { name: 'Modify' })).toBeDisabled()
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)

    // The answer comes: held as sent until the book shows the change.
    await act(async () => answer({ status: 'success' }))
    await waitFor(() =>
      expect(actions()).toHaveTextContent(
        'Change sent: the order shows it once the book is read again. Wait for that before changing it again.'
      )
    )
    expect(within(actions()).getByRole('button', { name: 'Modify' })).toBeDisabled()

    // The book read again shows the change: the hold lets go and Modify opens.
    cleanup()
    render(
      sheet(['order:A1:price'], {
        books: books({ orders: [{ ...stop, price: 118 }], bookAt: Date.now() + 1 }),
      })
    )
    await waitFor(() =>
      expect(within(actions()).getByRole('button', { name: 'Modify' })).toBeEnabled()
    )
    expect(actions()).not.toHaveTextContent('Change sent')
  })

  it('refuses a form that was open when another change of the order went, in the same words', async () => {
    render(sheet(['order:A1:price']))
    const form = await openForm()
    // A change sent elsewhere (a line slid on the chart, the Orders page) while this form is open.
    act(() => {
      beginSends('modify', false, [
        { id: 'A1', figures: { quantity: 65, price: 119.5, trigger_price: 120 } },
      ])
    })
    expect(actions()).toHaveTextContent(WAIT)
    const send = form.getByRole('button', { name: 'Modify order' })
    expect(send).toBeDisabled()
    fireEvent.click(send)
    fireEvent.submit(form.getByLabelText('Quantity').closest('form') ?? send)
    expect(api.modifyOrder).not.toHaveBeenCalled()
  })

  // v0.25.0: an order change needs a tap on its button. The keypad's Enter or Go never sends.
  it('never sends from the keypad’s Enter or Go: only a tap on Modify order sends', async () => {
    render(sheet(['order:A1:price']))
    const form = await openForm()
    const price = form.getByLabelText('Price')
    await userEvent.clear(price)
    await userEvent.type(price, '118.5{Enter}')
    const element = price.closest('form')
    if (element) fireEvent.submit(element)
    expect(api.modifyOrder).not.toHaveBeenCalled()
    const send = form.getByRole('button', { name: 'Modify order' })
    expect(send).toHaveAttribute('type', 'button')
    expect(actions().querySelector('[type="submit"]')).toBeNull()
    await userEvent.click(send)
    await waitFor(() => expect(api.modifyOrder).toHaveBeenCalledTimes(1))
    expect(api.modifyOrder.mock.calls[0][1]).toMatchObject({ price: 118.5, trigger_price: 120 })
  })

  it('lets go at once when the change is refused, and sends the same body the next time', async () => {
    api.modifyOrder.mockResolvedValueOnce({ status: 'error', message: 'Price out of range' })
    render(sheet(['order:A1:price']))
    const form = await openForm()
    await userEvent.click(form.getByRole('button', { name: 'Modify order' }))
    await waitFor(() => expect(api.toast.error).toHaveBeenCalled())
    await waitFor(() => expect(form.getByRole('button', { name: 'Modify order' })).toBeEnabled())
    expect(actions()).not.toHaveTextContent('A change for this order')
    await userEvent.click(form.getByRole('button', { name: 'Modify order' }))
    await waitFor(() => expect(api.modifyOrder).toHaveBeenCalledTimes(2))
    expect(api.modifyOrder.mock.calls[1]).toEqual(api.modifyOrder.mock.calls[0])
    expect(api.modifyOrder.mock.calls[0]).toEqual([
      'A1',
      {
        symbol: SYMBOL,
        exchange: 'NFO',
        action: 'SELL',
        product: 'NRML',
        pricetype: 'SL',
        quantity: 65,
        price: 119.5,
        trigger_price: 120,
      },
    ])
  })
})

describe("an alert line's sheet, and lines that share a target", () => {
  it("opens the alert's own form for Edit, and deletes after asking", async () => {
    render(sheet(['alert:7']))
    expect(actions()).toHaveTextContent('Alert ≥ 150.00')
    await userEvent.click(within(actions()).getByRole('button', { name: 'Edit' }))
    expect(handlers.onEditAlert).toHaveBeenCalledWith(7)
    await userEvent.click(within(actions()).getByRole('button', { name: 'Delete' }))
    expect(api.remove).not.toHaveBeenCalled()
    await userEvent.click(
      within(screen.getByRole('dialog', { name: 'Delete this alert?' })).getByRole('button', {
        name: 'Delete',
      })
    )
    await waitFor(() => expect(api.remove).toHaveBeenCalledWith(7))
  })

  it('lists the lines under a shared target first, and acts only on the one picked', async () => {
    render(sheet(['order:A1:trigger', 'order:A1:price', 'position:NRML']))
    const list = within(screen.getByRole('list', { name: 'Lines near this price' }))
    expect(list.getAllByRole('button').map((button) => button.textContent)).toEqual([
      'Buy 65 @ 131.20',
      'SELL 65 SL trigger 120.00',
      'SELL 65 SL limit 119.50',
    ])
    expect(screen.queryByRole('button', { name: /^Exit(?! part)/ })).toBeNull()
    await userEvent.click(list.getByRole('button', { name: 'Buy 65 @ 131.20' }))
    expect(within(actions()).getByRole('button', { name: /^Exit(?! part)/ })).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Cancel order' })).toBeNull()
  })

  it('warns before any action on a line whose book could not be read', () => {
    const lines = linesOf({
      symbol: SYMBOL,
      exchange: 'NFO',
      decimals: 2,
      positions: [held],
      orders: [],
      alerts: [],
      staleNote: 'as of 10:42:07',
    }).lines
    render(sheet(['position:NRML'], { lines, books: books({ failed: true }) }))
    expect(actions()).toHaveTextContent(
      'The books could not be read just now: this line is as of 10:42:07. Check Positions or Orders before acting on it.'
    )
  })

  it('shows nothing while no label has been tapped, and closes when its line has gone', async () => {
    const { rerender } = render(sheet(null))
    expect(screen.queryByRole('dialog')).toBeNull()
    rerender(sheet(['order:GONE:price']))
    await waitFor(() => expect(handlers.onClose).toHaveBeenCalled())
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})

// N14.4 on the chart: Exit and Cancel say what they leave behind, in the Positions and Orders
// pages' own words (`books/cards/stays.ts`). Words only: each sends what it sent before.
describe('what the questions leave behind (N14.4)', () => {
  const stays = (dialog: HTMLElement) =>
    [...dialog.querySelectorAll('[data-stays]')].map((line) => line.textContent)

  it('Exit with the stop working says the stop stays working, and sends the same close', async () => {
    render(sheet(['position:NRML']))
    await userEvent.click(within(actions()).getByRole('button', { name: /^Exit(?! part)/ }))
    const confirm = screen.getByRole('dialog', { name: /^Exit NIFTY.*: sell 65 at market\?$/ })
    expect(stays(confirm)).toEqual([
      'Your stop for 65 (trigger ₹120.00) stays working. Cancel it in Orders after.',
    ])
    expect(api.cancelOrder).not.toHaveBeenCalled()
    fireEvent.click(within(confirm).getByRole('button', { name: 'Exit' }))
    await waitFor(() => expect(api.closePosition).toHaveBeenCalledTimes(1))
    expect(api.closePosition).toHaveBeenCalledWith(SYMBOL, 'NFO', 'NRML')
    expect(api.cancelOrder).not.toHaveBeenCalled()
  })

  it('Cancel of the position’s only stop says it is left with none, and sends the same cancel', async () => {
    render(sheet(['order:A1:trigger']))
    await userEvent.click(within(actions()).getByRole('button', { name: 'Cancel order' }))
    const confirm = screen.getByRole('dialog', { name: 'Cancel this order?' })
    expect(stays(confirm)).toEqual([
      'This is the only stop on your +65 NIFTY 25,900 CE: once it is cancelled, the position has no stop.',
    ])
    fireEvent.click(within(confirm).getByRole('button', { name: 'Cancel order' }))
    await waitFor(() => expect(api.cancelOrder).toHaveBeenCalledTimes(1))
    expect(api.cancelOrder).toHaveBeenCalledWith('A1')
    expect(api.closePosition).not.toHaveBeenCalled()
  })

  it('says nothing more when no order works on the position, or it is not the only stop', async () => {
    const { unmount } = render(sheet(['position:NRML'], { books: books({ orders: [] }) }))
    await userEvent.click(within(actions()).getByRole('button', { name: /^Exit(?! part)/ }))
    expect(stays(screen.getByRole('dialog', { name: /^Exit NIFTY/ }))).toEqual([])
    unmount()
    const second = { ...stop, orderid: 'A2', trigger_price: 115, price: 114.5 }
    const twice = books({ positions: [{ ...held, quantity: 130 }], orders: [stop, second] })
    render(sheet(['order:A1:trigger'], { books: twice }))
    await userEvent.click(within(actions()).getByRole('button', { name: 'Cancel order' }))
    expect(stays(screen.getByRole('dialog', { name: 'Cancel this order?' }))).toEqual([])
  })

  it.each([
    ['the last read failed', { failed: true }],
    ['the books are the sandbox’s and the screen is in Live', { sandbox: true }],
  ])('says nothing of orders when %s', async (_why, over) => {
    const { unmount } = render(sheet(['position:NRML'], { books: books(over) }))
    await userEvent.click(within(actions()).getByRole('button', { name: /^Exit(?! part)/ }))
    const confirm = screen.getByRole('dialog', { name: /^Exit NIFTY/ })
    expect(confirm).toHaveTextContent('Sells 65 (NRML) at market price to close this position.')
    expect(stays(confirm)).toEqual([])
    unmount()
    render(sheet(['order:A1:trigger'], { books: books(over) }))
    await userEvent.click(within(actions()).getByRole('button', { name: 'Cancel order' }))
    expect(stays(screen.getByRole('dialog', { name: 'Cancel this order?' }))).toEqual([])
  })

  it('says it in Analyze mode too, from the sandbox’s books', async () => {
    useThemeStore.setState({ appMode: 'analyzer' })
    render(sheet(['position:NRML'], { books: books({ sandbox: true }) }))
    await userEvent.click(within(actions()).getByRole('button', { name: /^Exit(?! part)/ }))
    expect(stays(screen.getByRole('dialog', { name: /^Exit NIFTY/ }))).toEqual([
      'Your stop for 65 (trigger ₹120.00) stays working. Cancel it in Orders after.',
    ])
  })
})
