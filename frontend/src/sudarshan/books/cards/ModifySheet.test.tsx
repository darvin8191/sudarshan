/**
 * The phone's modify sheet (M5.7 M6.9, N14.1): its rule for one step, what it shows, and what
 * its button hands the page. The harness stands in for the Orders page: it holds the page's
 * modify form and its handler, which makes the app's one modify call (`modifyOrderSend`), so
 * what reaches `tradingApi.modifyOrder` here is what the page would send. The same edit through
 * the real page's wide dialog and through the sheet is compared in OrderCards.test.tsx.
 */
import { AxiosError, AxiosHeaders } from 'axios'
import { useState } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { Order, Position } from '@/types/trading'

const api = vi.hoisted(() => ({ modifyOrder: vi.fn(), contractOf: vi.fn() }))
const toast = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
const side = vi.hoisted(() => ({ positions: [] as unknown[] }))
vi.mock('@/api/trading', () => ({ tradingApi: api }))
vi.mock('@/utils/toast', () => ({ showToast: toast }))
vi.mock('@/sudarshan/watchlist/api', () => ({
  contractOf: (...args: unknown[]) => api.contractOf(...args),
}))
vi.mock('@/sudarshan/books/useSideBook', () => ({
  usePositionsBook: () => ({ rows: side.positions, at: 1, failed: false, refresh: async () => {} }),
}))
vi.mock('@/sudarshan/books/QuoteStatus', () => ({ QuoteStatus: () => <span>Real-time</span> }))
// A position's Modify stop sheet reads the order's own quote (M1): one figure, no socket.
vi.mock('@/hooks/useLiveQuote', () => ({
  useLiveQuote: () => ({
    data: { ltp: 118 },
    isLoading: false,
    feed: { lastTickAt: null, lastUpdateAt: null, due: 1, connected: true },
    calendar: {
      isLoading: false,
      error: null,
      isMarketOpen: () => true,
      isAnyMarketOpen: () => true,
    },
  }),
}))
const theme = vi.hoisted(() => ({ appMode: 'live' }))
vi.mock('@/stores/themeStore', () => ({
  onModeChange: () => () => {},
  useThemeStore: (pick: (state: { appMode: string }) => unknown) => pick(theme),
}))

import { modifyOrderSend } from '@/sudarshan/books/orderSends'
import { noteModifyPushed, resetSentForTests } from '@/sudarshan/books/sent'
import { OPEN_GUARD } from '@/sudarshan/watchlist/openGuard'
import { act, fireEvent, render, screen, userEvent, waitFor, within } from '@/test/test-utils'
import {
  crossedStop,
  decimalsOf,
  MODIFY_HOLD_MS,
  ModifySheet,
  modifyHeldWords,
  modifyMark,
  noteModifyHeld,
  OrderModifySheet,
  resetModifyMarksForTests,
  settleModifyMarks,
  stepped,
  useModifyMarks,
  waitWords,
} from './ModifySheet'

const CALL = 'NIFTY08DEC2625900CE'
const STOP = {
  symbol: CALL,
  exchange: 'NFO',
  action: 'SELL',
  quantity: 65,
  price: 87.1,
  trigger_price: 88,
  pricetype: 'SL',
  product: 'MIS',
  orderid: 'S1',
  order_status: 'trigger pending',
  timestamp: '2026-12-07 09:21:00',
} as Order
const LIMIT = {
  symbol: 'RELIANCE',
  exchange: 'NSE',
  action: 'BUY',
  quantity: 20,
  price: 1432.5,
  trigger_price: 0,
  pricetype: 'LIMIT',
  product: 'CNC',
  orderid: 'L1',
  order_status: 'open',
  timestamp: '2026-12-07 09:30:00',
} as Order
const HELD = {
  symbol: CALL,
  exchange: 'NFO',
  product: 'MIS',
  quantity: 65,
  average_price: 110,
} as Position

const QUOTE = {
  ltp: 118,
  loading: false,
  feed: { lastTickAt: null, lastUpdateAt: null, due: 1, connected: true },
  calendar: {
    isLoading: false,
    error: null,
    isMarketOpen: () => true,
    isAnyMarketOpen: () => true,
  },
}

/** The Orders page's part: its modify form, and its handler over the app's one modify call. */
function Page({ order, orders, ltp = 118 }: { order: Order; orders?: Order[]; ltp?: number }) {
  const [open, setOpen] = useState(true)
  const [form, setForm] = useState({
    quantity: order.quantity,
    price: order.price,
    trigger_price: order.trigger_price,
    pricetype: order.pricetype,
    product: order.product,
  })
  return (
    <ModifySheet
      open={open}
      onOpenChange={setOpen}
      order={order}
      orders={orders ?? [order]}
      apiKey="test-key"
      quote={{ ...QUOTE, ltp }}
      form={form}
      onForm={(figures) => setForm((now) => ({ ...now, ...figures }))}
      onSend={async () => {
        const outcome = await modifyOrderSend(order, form, () => {})
        if (outcome !== 'refused') setOpen(false)
        return outcome
      }}
    />
  )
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

const sheet = () => screen.getByRole('dialog', { name: /^Modify / })
const box = (name: string) => within(sheet()).getByLabelText(name)
const send = () => within(sheet()).getByRole('button', { name: /^Modify order/ })
/** Minus and plus wait for the lot and tick size: found once they are read. */
const step = (name: string) => within(sheet()).findByRole('button', { name })

beforeEach(() => {
  api.modifyOrder.mockReset().mockResolvedValue({ status: 'success', orderid: 'S1' })
  api.contractOf.mockReset().mockResolvedValue({ lotSize: 65, tickSize: 0.05 })
  for (const each of Object.values(toast)) each.mockReset()
  side.positions = []
  theme.appMode = 'live'
  resetSentForTests()
  resetModifyMarksForTests()
})

describe('one step', () => {
  it.each([
    // value, size, direction, decimals, result
    [88, 0.05, 'up', 2, 88.05],
    [88, 0.05, 'down', 2, 87.95],
    [88.05, 0.05, 'up', 2, 88.1],
    [140.95, 0.05, 'up', 2, 141],
    // Between two ticks: to the nearer tick in the direction asked, not a tick and a bit.
    [88.02, 0.05, 'up', 2, 88.05],
    [88.02, 0.05, 'down', 2, 88],
    // Never below one step, and an empty box starts from nothing.
    [0.05, 0.05, 'down', 2, 0.05],
    [null, 0.05, 'up', 2, 0.05],
    [null, 0.05, 'down', 2, 0.05],
    [0.0125, 0.0025, 'up', 4, 0.015],
    // Quantity: a lot at a time for a contract, one for a share.
    [65, 65, 'up', 0, 130],
    [130, 65, 'down', 0, 65],
    [65, 65, 'down', 0, 65],
    [70, 65, 'up', 0, 130],
    [70, 65, 'down', 0, 65],
    [20, 1, 'up', 0, 21],
    [1, 1, 'down', 0, 1],
  ] as const)('%s by %s %s is %s', (value, size, direction, decimals, result) => {
    expect(stepped(value, size, direction, decimals)).toBe(result)
  })

  it('writes a tick with two decimals, or as many as a finer tick needs', () => {
    expect(decimalsOf(0.05)).toBe(2)
    expect(decimalsOf(1)).toBe(2)
    expect(decimalsOf(0.0025)).toBe(4)
  })

  it('says when a stop-limit’s price is on the wrong side of its trigger', () => {
    expect(crossedStop('SELL', 88, 87.1)).toBeNull()
    expect(crossedStop('SELL', 88, 88)).toBeNull()
    expect(crossedStop('SELL', 80, 87.1)).toMatch(/^For a SELL stop the price must be at or below/)
    expect(crossedStop('BUY', 150, 151)).toBeNull()
    expect(crossedStop('BUY', 150, 149)).toMatch(/^For a BUY stop the price must be at or above/)
  })
})

describe('the modify sheet', () => {
  it('says the order in words, never its code, with the last price and its state', async () => {
    render(<Page order={STOP} />)
    expect(sheet()).toHaveTextContent('NIFTY 25,900 CE')
    expect(sheet()).toHaveTextContent('NFO · 8 Dec 2026')
    expect(sheet()).not.toHaveTextContent(CALL)
    expect(sheet()).toHaveTextContent('SELL65Stop-loss limit (SL) · MIS')
    expect(within(sheet()).getByTestId('modify-last')).toHaveTextContent(
      'Last price 118.00Real-time'
    )
    expect(box('Quantity')).toHaveValue(65)
    expect(box('Trigger price')).toHaveValue(88)
    expect(box('Price')).toHaveValue(87.1)
    // Nothing changed yet: nothing to send.
    expect(send()).toBeDisabled()
    await step('Trigger price up by 0.05')
    expect(api.modifyOrder).not.toHaveBeenCalled()
  })

  it('moves the trigger and the price a tick a tap, the quantity a lot a tap', async () => {
    const tap = userEvent.setup()
    render(<Page order={STOP} />)
    await tap.click(await step('Trigger price up by 0.05'))
    await tap.click(await step('Trigger price up by 0.05'))
    expect(box('Trigger price')).toHaveValue(88.1)
    await tap.click(await step('Price down by 0.05'))
    expect(box('Price')).toHaveValue(87.05)
    await tap.click(await step('Quantity up by 1 lot (65)'))
    expect(box('Quantity')).toHaveValue(130)
    await tap.click(await step('Quantity down by 1 lot (65)'))
    await tap.click(await step('Quantity down by 1 lot (65)'))
    expect(box('Quantity')).toHaveValue(65)
  })

  it('counts a share one by one', async () => {
    const tap = userEvent.setup()
    api.contractOf.mockResolvedValue({ lotSize: 1, tickSize: 0.1 })
    render(<Page order={LIMIT} />)
    await tap.click(await step('Quantity up by 1'))
    expect(box('Quantity')).toHaveValue(21)
    await tap.click(await step('Price down by 0.10'))
    expect(box('Price')).toHaveValue(1432.4)
    expect(within(sheet()).queryByLabelText('Trigger price')).toBeNull()
  })

  it('leaves minus and plus off, and says why, when the lot and tick size cannot be read', async () => {
    api.contractOf.mockRejectedValue(new Error('Contract not found'))
    render(<Page order={STOP} />)
    await waitFor(() =>
      expect(sheet()).toHaveTextContent(
        'The lot and tick size could not be read, so minus and plus are off. Type the figures.'
      )
    )
    for (const button of within(sheet()).getAllByRole('button', { name: / (up|down) by / }))
      expect(button).toBeDisabled()
    // Typing still works, and the change can be sent.
    fireEvent.change(box('Trigger price'), { target: { value: '90' } })
    expect(send()).toBeEnabled()
  })

  it('says what the new trigger would lose against the position’s average', async () => {
    const tap = userEvent.setup()
    side.positions = [HELD]
    render(<Page order={STOP} />)
    await step('Trigger price up by 0.05')
    expect(within(sheet()).getByTestId('ticket-outcome')).toHaveTextContent(
      'At ₹88.00 this closes 65 for about ₹1,430 less than you paid.'
    )
    fireEvent.change(box('Trigger price'), { target: { value: '100' } })
    expect(within(sheet()).getByTestId('ticket-outcome')).toHaveTextContent(
      'At ₹100.00 this closes 65 for about ₹650 less than you paid.'
    )
    await tap.click(await step('Trigger price up by 0.05'))
    expect(within(sheet()).getByTestId('ticket-outcome')).toHaveTextContent('At ₹100.05')
  })

  it('does not say that a buy closes shares sold out of the holdings (E61)', async () => {
    const share = { ...HELD, symbol: 'RELIANCE', exchange: 'NSE', average_price: 1400 }
    api.contractOf.mockResolvedValue({ lotSize: 1, tickSize: 0.1 })
    side.positions = [{ ...share, product: 'CNC', quantity: -40 }]
    render(<Page order={LIMIT} />)
    await step('Price up by 0.10') // the tick size has come, and with it the line
    expect(within(sheet()).queryByTestId('ticket-outcome')).toBeNull()
  })

  it('has no such line when no position is held, or the order does not close it', async () => {
    render(<Page order={STOP} />)
    await step('Trigger price up by 0.05')
    expect(within(sheet()).queryByTestId('ticket-outcome')).toBeNull()
  })

  it('refuses a quantity that is not whole lots, a box left empty, and a crossed stop', async () => {
    render(<Page order={STOP} />)
    await step('Trigger price up by 0.05')
    fireEvent.change(box('Quantity'), { target: { value: '70' } })
    expect(sheet()).toHaveTextContent('Enter a whole number of lots: 1 lot is 65.')
    expect(send()).toBeDisabled()
    fireEvent.change(box('Quantity'), { target: { value: '130' } })
    expect(send()).toBeEnabled()
    fireEvent.change(box('Price'), { target: { value: '' } })
    expect(sheet()).toHaveTextContent('Enter a price above 0.')
    expect(send()).toBeDisabled()
    fireEvent.change(box('Price'), { target: { value: '89' } })
    expect(sheet()).toHaveTextContent('For a SELL stop the price must be at or below the trigger.')
    expect(send()).toBeDisabled()
    expect(api.modifyOrder).not.toHaveBeenCalled()
  })

  it('warns when the last price has already reached the trigger', async () => {
    render(<Page order={STOP} />)
    await step('Trigger price up by 0.05')
    expect(within(sheet()).queryByTestId('modify-passed')).toBeNull()
    fireEvent.change(box('Trigger price'), { target: { value: '120' } })
    fireEvent.change(box('Price'), { target: { value: '119' } })
    expect(within(sheet()).getByTestId('modify-passed')).toHaveTextContent(
      'The last price 118.00 has already reached this trigger: the stop would trigger at once.'
    )
  })

  it('sends the page’s own modify with the stepped figures, once for three quick taps', async () => {
    let answer: (value: unknown) => void = () => {}
    api.modifyOrder.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    const tap = userEvent.setup()
    render(<Page order={STOP} />)
    await tap.click(await step('Trigger price up by 0.05'))
    await tap.click(await step('Price up by 0.05'))
    const button = send()
    fireEvent.click(button)
    fireEvent.click(button)
    fireEvent.click(button)
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)
    expect(api.modifyOrder).toHaveBeenCalledWith('S1', {
      symbol: CALL,
      exchange: 'NFO',
      action: 'SELL',
      product: 'MIS',
      pricetype: 'SL',
      quantity: 65,
      price: 87.15,
      trigger_price: 88.05,
    })
    expect(within(sheet()).getByRole('button', { name: 'Modifying' })).toBeDisabled()
    await act(async () => answer({ status: 'success', orderid: 'S1' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)
  })

  it('takes no tap for its first half second', async () => {
    OPEN_GUARD.ms = 500
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      render(<Page order={STOP} />)
      const up = await step('Trigger price up by 0.05')
      // The second tap of a double tap, on whatever opened under the finger.
      fireEvent.pointerDown(up)
      fireEvent.click(up)
      expect(box('Trigger price')).toHaveValue(88)
      await act(async () => vi.advanceTimersByTime(600))
      fireEvent.click(up)
      expect(box('Trigger price')).toHaveValue(88.05)
    } finally {
      vi.useRealTimers()
    }
  })

  it('keeps the sheet open on a refusal, with Upstox’s words and no code', async () => {
    api.modifyOrder.mockRejectedValue(
      answered(400, { status: 'error', message: 'UDAPI100041: Price is out of the day range' })
    )
    const tap = userEvent.setup()
    render(<Page order={STOP} />)
    await tap.click(await step('Trigger price up by 0.05'))
    await tap.click(send())
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        'Not changed: Price is out of the day range.',
        'orders',
        expect.objectContaining({ description: expect.stringContaining('stands as it was') })
      )
    )
    expect(box('Trigger price')).toHaveValue(88.05)
    await waitFor(() => expect(send()).toBeEnabled())
    expect(modifyMark(new Map(), false, 'S1')).toBeUndefined()
  })

  it.each([
    ['whose answer was lost', new AxiosError('timeout of 45000ms exceeded', 'ECONNABORTED'), true],
    [
      'the app could not confirm',
      answered(500, { status: 'error', message: "HTTPSConnectionPool(host='x'): Read timed out." }),
      false,
    ],
  ])('marks a change %s "not confirmed", never failed, and sends nothing again', async (_name, error, noAnswer) => {
    api.modifyOrder.mockRejectedValue(error)
    const tap = userEvent.setup()
    const view = render(<Page order={STOP} />)
    await tap.click(await step('Trigger price up by 0.05'))
    await tap.click(send())
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(toast.error).not.toHaveBeenCalled()
    expect(toast.warning).toHaveBeenCalledTimes(1)
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)
    view.unmount()

    // Opened again while it is held: it says so, and its button waits.
    render(<Page order={STOP} />)
    await step('Trigger price up by 0.05')
    fireEvent.change(box('Trigger price'), { target: { value: '90' } })
    expect(within(sheet()).getByTestId('modify-unconfirmed')).toHaveTextContent(
      noAnswer
        ? 'Change not confirmed: no answer came, and it may still be going through.'
        : 'Change not confirmed: it may have gone through.'
    )
    expect(send()).toBeDisabled()
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)
  })

  it('says an order that ended while the sheet was open cannot be changed', () => {
    render(<Page order={STOP} orders={[{ ...STOP, order_status: 'complete' }]} />)
    expect(within(sheet()).getByTestId('modify-closed')).toHaveTextContent(
      'This order is no longer working (COMPLETE), so nothing of it can be changed.'
    )
    expect(within(sheet()).queryByRole('button', { name: /^Modify order/ })).toBeNull()
  })

  it('says its change goes to the sandbox in Analyze mode', async () => {
    theme.appMode = 'analyzer'
    render(<Page order={STOP} />)
    await step('Trigger price up by 0.05')
    expect(send()).toHaveTextContent('Modify order in the sandbox')
  })
})

describe('why the button waits (v0.24.0 phone review L1, at 320 px with Larger text)', () => {
  const waitingLine = () => within(sheet()).queryByTestId('modify-hint')

  it('names the boxes the order has, in one short line', () => {
    expect(waitWords(true, true)).toBe('Change the trigger, price or quantity first.')
    expect(waitWords(true, false)).toBe('Change the trigger or quantity first.')
    expect(waitWords(false, true)).toBe('Change the price or quantity first.')
    expect(waitWords(false, false)).toBe('Change the quantity first.')
  })

  it('sits under the Quantity row, before the foot, and describes the button it holds back', async () => {
    render(<Page order={STOP} />)
    await step('Trigger price up by 0.05')
    const line = waitingLine() as HTMLElement
    expect(line).toHaveTextContent('Change the trigger, price or quantity first.')
    expect(send()).toBeDisabled()
    expect(send().getAttribute('aria-describedby')?.split(' ')).toContain(line.id)
    // Right after the Quantity row, in its own group: before the foot and its button.
    const plus = await step('Quantity up by 1 lot (65)')
    expect(plus.compareDocumentPosition(line) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(line.compareDocumentPosition(send()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(line.parentElement?.contains(box('Quantity'))).toBe(true)
  })

  it('names a limit order’s two boxes, and goes once a figure is changed', async () => {
    const tap = userEvent.setup()
    render(<Page order={LIMIT} />)
    await step('Price up by 0.05')
    expect(waitingLine()).toHaveTextContent('Change the price or quantity first.')
    await tap.click(await step('Price up by 0.05'))
    expect(waitingLine()).toBeNull()
    expect(send()).toBeEnabled()
    expect(send()).not.toHaveAttribute('aria-describedby')
  })

  it('is not said while a change of the order is on its way: the foot says that', async () => {
    noteModifyHeld(false, STOP, 'unanswered')
    render(<Page order={STOP} />)
    await step('Trigger price up by 0.05')
    expect(within(sheet()).getByTestId('modify-unconfirmed')).toHaveTextContent(
      /^Change not confirmed: no answer came/
    )
    expect(waitingLine()).toBeNull()
    expect(send()).toBeDisabled()
  })
})

describe('a change not confirmed', () => {
  function Marks() {
    return <p>{modifyHeldWords(modifyMark(useModifyMarks(), false, 'S1')) ?? 'no mark'}</p>
  }

  it('is held until the book shows the order changed, ended or gone', () => {
    render(<Marks />)
    act(() => noteModifyHeld(false, STOP, 'unconfirmed'))
    expect(screen.getByText(/^Change not confirmed: it may have gone through/)).toBeInTheDocument()
    // The same figures, or the other mode's book: still held.
    act(() => settleModifyMarks(false, [STOP]))
    act(() => settleModifyMarks(true, []))
    expect(screen.queryByText('no mark')).toBeNull()
    act(() => settleModifyMarks(false, [{ ...STOP, trigger_price: 88.05 }]))
    expect(screen.getByText('no mark')).toBeInTheDocument()

    act(() => noteModifyHeld(false, STOP, 'unanswered'))
    act(() => settleModifyMarks(false, [{ ...STOP, order_status: 'complete' }]))
    expect(screen.getByText('no mark')).toBeInTheDocument()
    act(() => noteModifyHeld(false, STOP, 'unanswered'))
    act(() => settleModifyMarks(false, []))
    expect(screen.getByText('no mark')).toBeInTheDocument()
  })

  it('ends by itself: 15 s after an answer not confirmed, 150 s after none', () => {
    vi.useFakeTimers()
    try {
      render(<Marks />)
      act(() => noteModifyHeld(false, STOP, 'unconfirmed'))
      act(() => void vi.advanceTimersByTime(MODIFY_HOLD_MS.unconfirmed - 1))
      expect(screen.queryByText('no mark')).toBeNull()
      act(() => void vi.advanceTimersByTime(1))
      expect(screen.getByText('no mark')).toBeInTheDocument()
      act(() => noteModifyHeld(false, STOP, 'unanswered'))
      act(() => void vi.advanceTimersByTime(149_999))
      expect(screen.queryByText('no mark')).toBeNull()
      act(() => void vi.advanceTimersByTime(1))
      expect(screen.getByText('no mark')).toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })
})

// v0.24.0 phone review M1: the sheet held its button for its own life only. Closed while its
// change had no answer and opened again on the same order, a tap sent a second, identical modify.
// The change is now noted before anything is awaited, in the books' store (L2: kept across a
// reload, `sent.test.ts`), and every sheet on the order says it is on its way and sends nothing.
describe('a change on its way (v0.24.0 phone review M1)', () => {
  function Card({ orderid = 'S1' }: { orderid?: string }) {
    return (
      <p data-testid="card">
        {modifyHeldWords(modifyMark(useModifyMarks(), false, orderid)) ?? 'no note'}
      </p>
    )
  }

  it('holds the order from the tap: closed and opened again, a tap sends nothing while it has no answer', async () => {
    let answer: (value: unknown) => void = () => {}
    api.modifyOrder.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    const tap = userEvent.setup()
    render(<Card />)
    const first = render(<Page order={STOP} />)
    await tap.click(await step('Trigger price up by 0.05'))
    await tap.click(send())
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)
    expect(screen.getByTestId('card')).toHaveTextContent('A change for this order is on its way')
    // Closed while the change has no answer.
    first.unmount()

    const second = render(<Page order={STOP} />)
    await tap.click(await step('Trigger price up by 0.05'))
    expect(within(sheet()).getByTestId('modify-unconfirmed')).toHaveTextContent(
      'A change for this order is on its way: no answer yet. Wait for it before changing the order again.'
    )
    expect(send()).toBeDisabled()
    fireEvent.submit(send().closest('form') as HTMLFormElement)
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)

    // Its answer comes, a refusal: the order is let go at once, and the open sheet can send.
    await act(async () => answer({ status: 'error', message: 'Price is out of the day range' }))
    await waitFor(() => expect(send()).toBeEnabled())
    expect(screen.getByTestId('card')).toHaveTextContent('no note')
    second.unmount()
  })

  it('after an answer, holds until the book shows the change, then lets go', async () => {
    const tap = userEvent.setup()
    render(<Card />)
    const view = render(<Page order={STOP} />)
    await tap.click(await step('Trigger price up by 0.05'))
    await tap.click(send())
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(screen.getByTestId('card')).toHaveTextContent(
      'Change sent: the order shows it once the book is read again.'
    )
    view.unmount()
    // A book read from before the change landed holds it; one with the new trigger lets it go.
    act(() => settleModifyMarks(false, [STOP]))
    expect(screen.getByTestId('card')).not.toHaveTextContent('no note')
    act(() => settleModifyMarks(false, [{ ...STOP, trigger_price: 88.05 }]))
    expect(screen.getByTestId('card')).toHaveTextContent('no note')
  })

  // v0.25.0: an order change needs a tap on its button. The keypad's Enter or Go never sends.
  it('never sends from the keypad’s Enter or Go: only a tap on Modify order sends', async () => {
    const tap = userEvent.setup()
    render(<Page order={STOP} />)
    await tap.click(await step('Trigger price up by 0.05'))
    expect(send()).toBeEnabled()
    const box = within(sheet()).getByLabelText('Trigger price')
    // Enter in a box, and the form's own submit however it is raised.
    await tap.type(box, '{Enter}')
    fireEvent.keyDown(box, { key: 'Enter', code: 'Enter' })
    const form = send().closest('form')
    if (form) fireEvent.submit(form)
    expect(api.modifyOrder).not.toHaveBeenCalled()
    expect(send()).toHaveAttribute('type', 'button')
    expect(sheet().querySelector('[type="submit"]')).toBeNull()
    // The edit is still there, and the button sends it, once.
    await tap.click(send())
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)
  })

  it('holds a position’s Modify stop the same way: closed and opened again, nothing more is sent', async () => {
    api.modifyOrder.mockReturnValue(new Promise(() => {}))
    const tap = userEvent.setup()
    const props = {
      order: STOP,
      orders: [STOP],
      position: HELD,
      apiKey: 'test-key',
      refresh: () => {},
      onClose: () => {},
    }
    const first = render(<OrderModifySheet {...props} />)
    await tap.click(await step('Trigger price up by 0.05'))
    await tap.click(send())
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)
    first.unmount()

    render(<OrderModifySheet {...props} />)
    await tap.click(await step('Trigger price up by 0.05'))
    expect(within(sheet()).getByTestId('modify-unconfirmed')).toHaveTextContent(
      'A change for this order is on its way'
    )
    expect(send()).toBeDisabled()
    fireEvent.submit(send().closest('form') as HTMLFormElement)
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)
  })
})

// v0.26.0 (F4 of the v0.25.0 review): the phone changes a stop while the laptop has its Modify open.
describe('a change made in another tab or on another device', () => {
  const CHANGED = { ...STOP, price: 89, trigger_price: 90 } as Order

  it('holds this sheet until the book shows it, then fills the boxes not typed in and says so', async () => {
    const tap = userEvent.setup()
    act(() => settleModifyMarks(false, [STOP]))
    const view = render(<Page order={STOP} orders={[STOP]} />)
    await tap.click(await step('Quantity up by 1 lot (65)'))
    expect(send()).toBeEnabled()

    act(() => noteModifyPushed(false, 'S1'))
    expect(within(sheet()).getByTestId('modify-unconfirmed')).toHaveTextContent(
      'Just changed from another tab, device or strategy: the new figures show here in a moment. Wait for them before changing it again.'
    )
    expect(send()).toBeDisabled()
    fireEvent.click(send())
    expect(api.modifyOrder).not.toHaveBeenCalled()

    act(() => settleModifyMarks(false, [CHANGED]))
    view.rerender(<Page order={STOP} orders={[CHANGED]} />)
    expect(within(sheet()).queryByTestId('modify-unconfirmed')).toBeNull()
    expect(within(sheet()).getByTestId('modify-moved')).toHaveTextContent(
      'This order changed while this was open. It is now 65 at 89.00, trigger 90.00. Check the boxes before you send.'
    )
    expect(box('Trigger price')).toHaveValue(90)
    expect(box('Price')).toHaveValue(89)
    // Typed here: kept.
    expect(box('Quantity')).toHaveValue(130)

    // What is sent carries the other device's price and trigger, not the ones from the opening.
    await tap.click(send())
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)
    expect(api.modifyOrder.mock.calls[0]).toContainEqual(
      expect.objectContaining({ quantity: 130, price: 89, trigger_price: 90 })
    )
  })

  it('keeps a price typed here, and waits for an edit when none was made', async () => {
    const tap = userEvent.setup()
    const view = render(<Page order={STOP} orders={[STOP]} />)
    await tap.click(await step('Trigger price up by 0.05'))
    view.rerender(<Page order={STOP} orders={[CHANGED]} />)
    expect(box('Trigger price')).toHaveValue(88.05)
    expect(box('Price')).toHaveValue(89)
    view.unmount()

    const plain = render(<Page order={STOP} orders={[STOP]} />)
    await step('Trigger price up by 0.05')
    plain.rerender(<Page order={STOP} orders={[CHANGED]} />)
    expect(box('Trigger price')).toHaveValue(90)
    expect(send()).toBeDisabled()
    expect(within(sheet()).getByTestId('modify-hint')).toHaveTextContent(
      'Change the trigger, price or quantity first.'
    )
  })

  it('says nothing of a change while nothing changed', async () => {
    render(<Page order={STOP} orders={[STOP]} />)
    await step('Trigger price up by 0.05')
    expect(within(sheet()).queryByTestId('modify-moved')).toBeNull()
  })
})
