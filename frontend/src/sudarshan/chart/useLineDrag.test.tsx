/**
 * Moving a working order by sliding its label (M4.7, N7.3): off until the
 * setting is on, asked first, sent once through the Orders page's own modify,
 * refused with a sentence when the order can no longer be moved, and shown as
 * sent until the order book settles it. Every send here is a fake.
 */
import { act, fireEvent, render, screen } from '@testing-library/react'
import { useRef } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { modifyHeldNow, sendModifyHeld } from '@/sudarshan/books/modifyHold'
import { beginSends, resetSentForTests, sendHeld } from '@/sudarshan/books/sent'
import { OPEN_GUARD } from '@/sudarshan/watchlist/openGuard'
import type { Order } from '@/types/trading'
import { LineLabels } from './LineLabels'
import { MOVE_WAIT_MS, NO_ANSWER_WAIT_MS } from './lineDrag'
import { MoveSheet } from './MoveSheet'
import { type LineY, orderLines } from './overlays'
import type { PhoneChart } from './phoneChart'
import { PriceStore } from './prices'
import type { ChartBooks } from './useChartLines'
import { PRESS_MS, useLineDrag } from './useLineDrag'

const send = vi.hoisted(() => ({
  modify: vi.fn(async (..._args: unknown[]): Promise<string> => 'sent'),
  toast: vi.fn(),
}))
vi.mock('@/sudarshan/books/orderSends', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/books/orderSends')>()),
  modifyOrderSend: send.modify,
}))
vi.mock('@/utils/toast', () => ({
  showToast: { warning: send.toast, error: send.toast, success: vi.fn(), info: vi.fn() },
}))

const order = (over: Partial<Order> = {}): Order => ({
  symbol: 'NIFTY09DEC2626000CE',
  exchange: 'NFO',
  action: 'BUY',
  quantity: 65,
  price: 102.5,
  trigger_price: 0,
  pricetype: 'LIMIT',
  product: 'MIS',
  orderid: 'A1',
  order_status: 'open',
  timestamp: '',
  ...over,
})

/** A chart 200 px tall on which a height of y is a price of 200 - y. */
function fakeOwner(ys: LineY[]) {
  const previews = new Map<string, number>()
  return {
    previews,
    owner: {
      overlayLayout: () => ys,
      onOverlayLayout: () => () => {},
      priceAt: (y: number) => (y < 0 || y > 200 ? null : Math.round((200 - y) * 100) / 100),
      previewLine: (id: string, price: number | null) => {
        if (price === null) previews.delete(id)
        else previews.set(id, price)
      },
    } as unknown as PhoneChart,
  }
}

const refresh = vi.fn(async () => {})
const booksOf = (orders: Order[], over: Partial<ChartBooks> = {}): ChartBooks => ({
  positions: [],
  orders,
  bookAt: 1,
  sandbox: false,
  loading: false,
  failed: false,
  refresh,
  ...over,
})

const prices = new PriceStore((run) => run())
const onOpen = vi.fn()

function Harness({
  owner,
  books,
  enabled = true,
  sandbox = false,
}: {
  owner: PhoneChart
  books: ChartBooks
  enabled?: boolean
  sandbox?: boolean
}) {
  const surface = useRef<HTMLDivElement>(null)
  const drag = useLineDrag({
    owner,
    surface,
    lines: books.orders.flatMap((one) => orderLines(one, 2)),
    books,
    enabled,
    tick: 0.05,
    decimals: 2,
    prices,
    sandbox,
  })
  return (
    <div ref={surface}>
      <LineLabels
        owner={owner}
        lines={drag.lines}
        more={null}
        bookAt={books.bookAt}
        prices={prices}
        quiet={false}
        onOpen={onOpen}
        drag={drag}
      />
      <MoveSheet
        asking={drag.asking}
        open
        busy={drag.busy}
        sandbox={sandbox}
        onConfirm={drag.confirm}
        onPutBack={drag.putBack}
      />
      {drag.notice && <output data-testid="notice">{drag.notice}</output>}
    </div>
  )
}

/** jsdom has no PointerEvent; a MouseEvent carrying the pointer fields is enough here. */
function pointer(type: string, y: number, id = 1) {
  const event = new MouseEvent(type, { bubbles: true, cancelable: true, clientX: 20, clientY: y })
  Object.assign(event, { pointerId: id, pointerType: 'touch' })
  return event
}
const label = () => screen.getByRole('button', { name: /BUY 65|SELL 65/ })
const down = (y: number, id = 1) =>
  act(() => void label().dispatchEvent(pointer('pointerdown', y, id)))
const move = (y: number, id = 1) =>
  act(() => void window.dispatchEvent(pointer('pointermove', y, id)))
const up = (y: number, id = 1) => act(() => void window.dispatchEvent(pointer('pointerup', y, id)))
const hold = () => act(() => void vi.advanceTimersByTime(PRESS_MS))
/** Press the label, slide to a height, and lift. */
function slide(toY: number) {
  down(97.5)
  hold()
  move(toY)
  up(toY)
  // The tap that lifting the finger would make is ignored for a moment.
  act(() => void vi.advanceTimersByTime(SETTLE_MS))
}
const SETTLE_MS = 400
const question = () => screen.queryByTestId('move-sheet')
const modifyButton = () => screen.getByRole('button', { name: /Modify order/ })

const LIMIT_Y: LineY[] = [{ id: 'order:A1:price', y: 97 }]

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-12-07T05:12:07Z'))
  resetSentForTests()
  send.modify.mockReset()
  send.modify.mockResolvedValue('sent')
  send.toast.mockReset()
  onOpen.mockReset()
  refresh.mockClear()
  prices.set({ ltp: 110, at: Date.now(), polled: false } as never)
})
afterEach(() => {
  // A slide's last timer takes its own listener away.
  vi.runOnlyPendingTimers()
  vi.useRealTimers()
})

describe('the setting', () => {
  it('off: a label is not marked movable, and a long press that slides does nothing', () => {
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()])} enabled={false} />)
    expect(label()).not.toHaveAttribute('data-movable')
    expect(label()).not.toHaveAccessibleName(/press and drag/)
    slide(95.95)
    expect(chart.previews.size).toBe(0)
    expect(question()).toBeNull()
    expect(send.modify).not.toHaveBeenCalled()
  })

  it('on: a working order says it can be pressed and dragged, in words', () => {
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    expect(label()).toHaveAttribute('data-movable')
    expect(label()).toHaveAccessibleName(/press and drag to move the order/)
  })
})

describe('a press and a slide', () => {
  it('a press under 250 ms is a tap: nothing slides, and the tap opens the sheet as before', () => {
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    down(97.5)
    act(() => void vi.advanceTimersByTime(PRESS_MS - 1))
    up(97.5)
    fireEvent.click(label())
    expect(onOpen).toHaveBeenCalledWith(['order:A1:price'])
    move(60)
    expect(chart.previews.size).toBe(0)
    expect(question()).toBeNull()
  })

  it('a finger that moves before 250 ms is not a slide', () => {
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    down(97.5)
    move(60)
    hold()
    move(50)
    up(50)
    expect(chart.previews.size).toBe(0)
    expect(question()).toBeNull()
  })

  it('the line follows the finger as a preview, and lifting asks and sends nothing', () => {
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    down(97.5)
    hold()
    expect(label()).toHaveAttribute('data-dragging')
    move(96)
    expect(chart.previews.get('order:A1:price')).toBe(104)
    move(95.93)
    expect(chart.previews.get('order:A1:price')).toBe(104.05)
    up(95.93)
    expect(question()).toHaveTextContent('Move BUY 65 LIMIT from ₹102.50 to ₹104.05?')
    expect(question()).toHaveTextContent('Nothing is sent until you tap Modify order.')
    expect(send.modify).not.toHaveBeenCalled()
    // Still shown where it was dropped while the question is up.
    expect(chart.previews.get('order:A1:price')).toBe(104.05)
  })

  it('the tap that lifting the finger would make is swallowed, so the line sheet does not open', () => {
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    down(97.5)
    hold()
    move(95.95)
    up(95.95)
    const click = new MouseEvent('click', { bubbles: true, cancelable: true })
    document.body.dispatchEvent(click)
    expect(click.defaultPrevented).toBe(true)
    expect(onOpen).not.toHaveBeenCalled()
  })

  it('warns, without blocking, when the new price may fill at once', () => {
    prices.set({ ltp: 103.8, at: Date.now(), polled: false } as never)
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    slide(95.95)
    expect(question()).toHaveTextContent(
      '₹104.05 is above the last price ₹103.80: it may fill at once.'
    )
    expect(modifyButton()).toBeEnabled()
  })

  it('a slide of less than one tick asks nothing', () => {
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    slide(97.48)
    expect(question()).toBeNull()
    expect(chart.previews.size).toBe(0)
  })

  it.each([
    ['a cancelled touch', () => act(() => void window.dispatchEvent(pointer('pointercancel', 60)))],
    ['a second finger', () => act(() => void window.dispatchEvent(pointer('pointerdown', 60, 2)))],
    [
      'Escape',
      () => act(() => void window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))),
    ],
  ])('%s puts the line back and asks nothing', (_name, stop) => {
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    down(97.5)
    hold()
    move(60)
    expect(chart.previews.size).toBe(1)
    stop()
    expect(chart.previews.size).toBe(0)
    up(60)
    expect(question()).toBeNull()
    expect(send.modify).not.toHaveBeenCalled()
  })

  it("a stop-limit's trigger takes its limit with it, on the chart and in the question", () => {
    const stop = order({
      action: 'SELL',
      pricetype: 'SL',
      price: 95.5,
      trigger_price: 96,
      order_status: 'trigger pending',
    })
    const chart = fakeOwner([
      { id: 'order:A1:trigger', y: 104 },
      { id: 'order:A1:price', y: 104.5 },
    ])
    render(<Harness owner={chart.owner} books={booksOf([stop])} />)
    down(104)
    hold()
    move(102)
    expect(Object.fromEntries(chart.previews)).toEqual({
      'order:A1:trigger': 98,
      'order:A1:price': 97.5,
    })
    up(102)
    expect(question()).toHaveTextContent(
      'Move the stop of SELL 65: trigger ₹96.00 to ₹98.00, limit ₹95.50 to ₹97.50?'
    )
  })

  it('a position or an alert is never movable, and two orders under one finger are not', () => {
    const chart = fakeOwner([
      { id: 'order:A1:price', y: 97 },
      { id: 'order:B2:price', y: 99 },
    ])
    render(
      <Harness
        owner={chart.owner}
        books={booksOf([order(), order({ orderid: 'B2', price: 101 })])}
      />
    )
    expect(screen.getByRole('button', { name: /2 lines here/ })).not.toHaveAttribute('data-movable')
  })
})

describe('the question', () => {
  it('Modify order sends the existing modify once, however it is tapped', async () => {
    let answer: (outcome: string) => void = () => {}
    send.modify.mockImplementation(
      () =>
        new Promise<string>((resolve) => {
          answer = resolve
        })
    )
    const chart = fakeOwner(LIMIT_Y)
    // v0.25.0: the chart's own life goes with the send, so its book read a second later is
    // dropped once the chart has gone (`useChartBooks().readSignal`).
    const life = new AbortController()
    const books = booksOf([order()], { readSignal: () => life.signal })
    render(<Harness owner={chart.owner} books={books} />)
    slide(95.95)
    fireEvent.click(modifyButton())
    fireEvent.click(screen.getByRole('button', { name: /Modifying/ }))
    fireEvent.click(screen.getByRole('button', { name: /Modifying/ }))
    expect(send.modify).toHaveBeenCalledTimes(1)
    expect(send.modify).toHaveBeenCalledWith(
      books.orders[0],
      { pricetype: 'LIMIT', quantity: 65, price: 104.05, trigger_price: 0 },
      expect.any(Function),
      life.signal
    )
    await act(async () => answer(true))
    expect(question()).toBeNull()
    expect(send.modify).toHaveBeenCalledTimes(1)
  })

  it('takes no tap for its first half second, so a double tap sends nothing', () => {
    OPEN_GUARD.ms = 500
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    slide(95.95)
    fireEvent.click(modifyButton())
    act(() => void vi.advanceTimersByTime(499 - SETTLE_MS))
    fireEvent.click(modifyButton())
    expect(send.modify).not.toHaveBeenCalled()
    act(() => void vi.advanceTimersByTime(1))
    fireEvent.click(modifyButton())
    expect(send.modify).toHaveBeenCalledTimes(1)
  })

  it('Put back sends nothing and the line is where the book has it', () => {
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    slide(95.95)
    fireEvent.click(screen.getByRole('button', { name: 'Put back' }))
    expect(question()).toBeNull()
    expect(chart.previews.size).toBe(0)
    expect(send.modify).not.toHaveBeenCalled()
  })

  it('a refusal leaves the question up, and Modify order can be tapped again', async () => {
    send.modify.mockResolvedValue('refused')
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    slide(95.95)
    await act(async () => void fireEvent.click(modifyButton()))
    expect(question()).not.toBeNull()
    expect(modifyButton()).toBeEnabled()
    expect(screen.queryByText(/Moving to/)).toBeNull()
  })

  it('a refusal that comes after the question was closed puts the line back', async () => {
    // v0.22.0 verify: Put back (or the phone's Back) while the modify was on its way left the
    // line drawn at the new price with no mark when the modify was then refused.
    let answer: (outcome: string) => void = () => {}
    send.modify.mockImplementation(
      () =>
        new Promise<string>((resolve) => {
          answer = resolve
        })
    )
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    slide(95.95)
    fireEvent.click(modifyButton())
    fireEvent.click(screen.getByRole('button', { name: 'Put back' }))
    expect(question()).toBeNull()
    expect(chart.previews.get('order:A1:price')).toBe(104.05) // still on its way: not undone
    await act(async () => answer('refused'))
    expect(chart.previews.size).toBe(0)
    expect(label()).toHaveAttribute('data-movable')
    expect(screen.queryByText(/Moving to|not confirmed/)).toBeNull()
    expect(send.modify).toHaveBeenCalledTimes(1)
  })

  it("in Analyze mode says the order is the sandbox's", () => {
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()], { sandbox: true })} sandbox />)
    slide(95.95)
    expect(modifyButton()).toHaveTextContent('in the sandbox')
    expect(question()).toHaveTextContent('Analyze mode is on, so nothing goes to Upstox.')
  })
})

describe('an order that can no longer be moved', () => {
  it.each([
    [
      'filled',
      order({ order_status: 'complete' }),
      'This order has filled, so it cannot be moved.',
    ],
    [
      'cancelled',
      order({ order_status: 'cancelled' }),
      'This order is no longer open, so it cannot be moved.',
    ],
    [
      'changed elsewhere',
      order({ price: 103 }),
      'This order changed while you were moving it, so nothing was sent. Slide it again from where it is now.',
    ],
  ])('%s while the question was up: refused with a sentence, nothing sent', (_name, after, words) => {
    const chart = fakeOwner(LIMIT_Y)
    const view = render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    slide(95.95)
    view.rerender(<Harness owner={chart.owner} books={booksOf([after], { bookAt: 2 })} />)
    fireEvent.click(modifyButton())
    expect(send.modify).not.toHaveBeenCalled()
    expect(send.toast).toHaveBeenCalledWith(words, 'orders')
    expect(question()).toBeNull()
    expect(chart.previews.size).toBe(0)
  })

  it('filled while the finger was down: lifting asks nothing and says why', () => {
    const chart = fakeOwner(LIMIT_Y)
    const view = render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    down(97.5)
    hold()
    move(95.95)
    view.rerender(
      <Harness
        owner={chart.owner}
        books={booksOf([order({ order_status: 'complete' })], { bookAt: 2 })}
      />
    )
    up(95.95)
    expect(question()).toBeNull()
    expect(send.toast).toHaveBeenCalledWith(
      'This order has filled, so it cannot be moved.',
      'orders'
    )
    expect(chart.previews.size).toBe(0)
  })

  it('a cancel on its way blocks the slide', () => {
    void sendHeld('cancel', false, [{ id: 'A1' }], () => new Promise(() => {}))
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    expect(label()).not.toHaveAttribute('data-movable')
    slide(95.95)
    expect(question()).toBeNull()
    expect(chart.previews.size).toBe(0)
  })

  // v0.25.0: the hold on a second change (books/sent.ts, kind 'modify'), as the Modify sheets keep it.
  const WAIT =
    'A change for this order is on its way: no answer yet. Wait for it before changing the order again.'

  it('a change of the order on its way from anywhere blocks the slide', () => {
    beginSends('modify', false, [
      { id: 'A1', figures: { quantity: 65, price: 102.5, trigger_price: 0 } },
    ])
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    expect(label()).not.toHaveAttribute('data-movable')
    slide(95.95)
    expect(question()).toBeNull()
    expect(send.modify).not.toHaveBeenCalled()
    expect(chart.previews.size).toBe(0)
  })

  it('a change sent while the question was up: Modify order sends nothing and says why, in the sheets’ words', () => {
    const chart = fakeOwner(LIMIT_Y)
    render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    slide(95.95)
    // The Orders page (or another sheet) sends a change of the same order meanwhile.
    act(() => {
      beginSends('modify', false, [
        { id: 'A1', figures: { quantity: 65, price: 102.5, trigger_price: 0 } },
      ])
    })
    fireEvent.click(modifyButton())
    expect(send.modify).not.toHaveBeenCalled()
    expect(send.toast).toHaveBeenCalledWith(WAIT, 'orders')
    expect(question()).toBeNull()
    expect(chart.previews.size).toBe(0)
  })

  it('its own change is noted from the tap, so no sheet can send a second one meanwhile', async () => {
    let answer: (outcome: string) => void = () => {}
    send.modify.mockImplementation(
      () =>
        new Promise<string>((resolve) => {
          answer = resolve
        })
    )
    const chart = fakeOwner(LIMIT_Y)
    const books = booksOf([order()])
    render(<Harness owner={chart.owner} books={books} />)
    slide(95.95)
    fireEvent.click(modifyButton())
    expect(send.modify).toHaveBeenCalledTimes(1)
    expect(modifyHeldNow(false, 'A1')).toBe(WAIT)
    const second = vi.fn(async () => 'sent')
    expect(sendModifyHeld(false, books.orders[0], second)).toBeNull()
    expect(second).not.toHaveBeenCalled()
    // A refusal lets go at once.
    await act(async () => answer('refused'))
    expect(modifyHeldNow(false, 'A1')).toBeNull()
  })

  it('lines from a book that could not be read are not movable', () => {
    const chart = fakeOwner(LIMIT_Y)
    function Stale() {
      const surface = useRef<HTMLDivElement>(null)
      const books = booksOf([order()], { failed: true })
      const drag = useLineDrag({
        owner: chart.owner,
        surface,
        lines: orderLines(order(), 2).map((line) => ({
          ...line,
          stale: true,
          note: 'as of 10:42:07',
        })),
        books,
        enabled: true,
        tick: 0.05,
        decimals: 2,
        prices,
        sandbox: false,
      })
      return <output>{String(drag.lines[0].movable === true)}</output>
    }
    render(<Stale />)
    expect(screen.getByText('false')).toBeInTheDocument()
  })
})

describe('after the modify is accepted', () => {
  async function moved() {
    const chart = fakeOwner(LIMIT_Y)
    const view = render(<Harness owner={chart.owner} books={booksOf([order()])} />)
    slide(95.95)
    await act(async () => void fireEvent.click(modifyButton()))
    return { chart, view }
  }
  const later = (ms: number) => Date.now() + ms

  it('the line stays at the new price, marked as sent, and cannot be slid again meanwhile', async () => {
    const { chart } = await moved()
    expect(chart.previews.get('order:A1:price')).toBe(104.05)
    expect(label()).toHaveTextContent('Moving to ₹104.05 · sent')
    expect(label()).not.toHaveAttribute('data-movable')
  })

  it.each([
    ['unanswered', NO_ANSWER_WAIT_MS],
    ['unconfirmed', MOVE_WAIT_MS],
  ])('a modify that is %s holds the label as not confirmed until the book settles it', async (outcome, wait) => {
    // Review M1: it read "Failed", the line went back movable, and a tap sent it again.
    send.modify.mockResolvedValue(outcome)
    const { chart, view } = await moved()
    expect(screen.queryByRole('button', { name: /Modify order/ })).toBeNull() // the question closed
    expect(chart.previews.get('order:A1:price')).toBe(104.05)
    expect(label()).toHaveTextContent('To ₹104.05 · not confirmed')
    expect(label()).not.toHaveAttribute('data-movable')
    // Reads that still show the old price do not end it: the book may not have it yet.
    for (const at of [1000, 2000, 3000])
      view.rerender(
        <Harness owner={chart.owner} books={booksOf([order()], { bookAt: later(at) })} />
      )
    expect(chart.previews.get('order:A1:price')).toBe(104.05)
    act(() => void vi.advanceTimersByTime(wait - 1))
    expect(label()).not.toHaveAttribute('data-movable')
    act(() => void vi.advanceTimersByTime(1))
    expect(chart.previews.size).toBe(0)
    expect(screen.getByTestId('notice')).toHaveTextContent(
      'This move was not confirmed, and Upstox still shows ₹102.50 for this order. Open Orders to check it before moving it again.'
    )
    expect(send.modify).toHaveBeenCalledTimes(1) // never again by itself
  })

  it('a modify not confirmed that the book then shows at the new price is settled', async () => {
    send.modify.mockResolvedValue('unanswered')
    const { chart, view } = await moved()
    view.rerender(
      <Harness
        owner={chart.owner}
        books={booksOf([order({ price: 104.05 })], { bookAt: later(1000) })}
      />
    )
    expect(chart.previews.size).toBe(0)
    expect(screen.queryByTestId('notice')).toBeNull()
    expect(label()).toHaveAttribute('data-movable')
  })

  it('a book read that shows the new price settles it', async () => {
    const { chart, view } = await moved()
    view.rerender(
      <Harness
        owner={chart.owner}
        books={booksOf([order({ price: 104.05 })], { bookAt: later(1000) })}
      />
    )
    expect(chart.previews.size).toBe(0)
    expect(screen.queryByText(/Moving to/)).toBeNull()
    expect(screen.queryByTestId('notice')).toBeNull()
    expect(label()).toHaveAttribute('data-movable')
  })

  it('an order event that shows it filled settles it too', async () => {
    const { chart, view } = await moved()
    view.rerender(
      <Harness owner={chart.owner} books={booksOf([order({ order_status: 'complete' })])} />
    )
    expect(chart.previews.size).toBe(0)
    expect(screen.queryByTestId('notice')).toBeNull()
  })

  it('one read with the old price waits; the second puts the line back and says so', async () => {
    const { chart, view } = await moved()
    view.rerender(
      <Harness owner={chart.owner} books={booksOf([order()], { bookAt: later(1000) })} />
    )
    expect(chart.previews.get('order:A1:price')).toBe(104.05)
    expect(screen.queryByTestId('notice')).toBeNull()
    view.rerender(
      <Harness owner={chart.owner} books={booksOf([order()], { bookAt: later(2000) })} />
    )
    expect(chart.previews.size).toBe(0)
    expect(screen.getByTestId('notice')).toHaveTextContent(
      'Upstox still shows ₹102.50 for this order. Open Orders to check it.'
    )
    expect(send.modify).toHaveBeenCalledTimes(1)
  })

  it('a read asked before the modify was accepted is not counted', async () => {
    const { chart, view } = await moved()
    view.rerender(<Harness owner={chart.owner} books={booksOf([order()], { bookAt: 5 })} />)
    view.rerender(<Harness owner={chart.owner} books={booksOf([order()], { bookAt: 6 })} />)
    expect(chart.previews.get('order:A1:price')).toBe(104.05)
  })

  it('15 s with no read puts it back with its sentence, and nothing is sent again', async () => {
    const { chart } = await moved()
    act(() => void vi.advanceTimersByTime(MOVE_WAIT_MS - 1))
    expect(chart.previews.get('order:A1:price')).toBe(104.05)
    act(() => void vi.advanceTimersByTime(1))
    expect(chart.previews.size).toBe(0)
    expect(screen.getByTestId('notice')).toHaveTextContent('Upstox still shows ₹102.50')
    expect(send.modify).toHaveBeenCalledTimes(1)
  })
})
