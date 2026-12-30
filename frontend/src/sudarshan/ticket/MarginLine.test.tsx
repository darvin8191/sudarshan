/**
 * The order ticket's margin line (B5: M5.9): the margin read 400 ms after the ticket opens and
 * after each change, one read at a time and only for the order as it stands; the funds once;
 * "not read" for anything not read, never ₹0; nothing read for an order that is not filled in.
 */
import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const post = vi.hoisted(() => vi.fn())
vi.mock('@/api/client', () => ({ apiClient: { post: (...args: unknown[]) => post(...args) } }))

import type { PositionTicket } from '@/sudarshan/books/positionOrders'
import { HeldContext, type HeldUnread, heldMarks } from './held'
import { MARGIN_SETTLE_MS, MarginLine, type MarginOrder, newMargin } from './MarginLine'

const ORDER: MarginOrder = {
  symbol: 'NIFTY25NOV2625800PE',
  exchange: 'NFO',
  action: 'SELL',
  quantity: 130,
  pricetype: 'MARKET',
  product: 'MIS',
  price: 0,
  triggerPrice: 0,
}

const FUNDS = {
  status: 'success',
  data: {
    availablecash: '250000.00',
    collateral: '0.00',
    m2mrealized: '0.00',
    m2munrealized: '0.00',
    utiliseddebits: '1200.00',
  },
}

/** The margin each read answers, by quantity; a promise held open stands for a slow read. */
let margins: Record<number, number> = {}
let held: Array<() => void> = []
let slow = false

function answer(url: string, body: { positions?: Array<{ quantity: string }> }) {
  if (url === '/funds') return Promise.resolve({ data: FUNDS })
  const quantity = Number(body.positions?.[0]?.quantity)
  const reply = {
    data: { status: 'success', data: { total_margin_required: margins[quantity] ?? 0 } },
  }
  if (!slow) return Promise.resolve(reply)
  return new Promise((resolve) => held.push(() => resolve(reply)))
}

const marginReads = () => post.mock.calls.filter(([url]) => url === '/margin')
const line = () => screen.getByTestId('margin-line')

async function wait(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  margins = { 65: 6200.25, 130: 12345.5, 195: 18500 }
  held = []
  slow = false
  post.mockReset().mockImplementation(answer)
})

afterEach(() => {
  vi.useRealTimers()
})

describe('the margin line', () => {
  it('reads the margin 400 ms after the ticket opens, and the funds at once', async () => {
    render(<MarginLine apiKey="k" order={ORDER} sandbox={false} />)
    await wait(0)
    expect(marginReads()).toHaveLength(0)
    expect(line()).toHaveTextContent('Margin needed reading · available ₹2,50,000.00')
    await wait(MARGIN_SETTLE_MS)
    expect(line()).toHaveTextContent('Margin needed ₹12,345.50 · available ₹2,50,000.00')
    expect(marginReads()[0][1]).toMatchObject({
      apikey: 'k',
      positions: [
        {
          symbol: 'NIFTY25NOV2625800PE',
          exchange: 'NFO',
          action: 'SELL',
          quantity: '130',
          product: 'MIS',
          pricetype: 'MARKET',
          price: '0',
        },
      ],
    })
  })

  it('reads once after a burst of changes, saying the old figure is updating meanwhile', async () => {
    const view = render(<MarginLine apiKey="k" order={ORDER} sandbox={false} />)
    await wait(MARGIN_SETTLE_MS)
    view.rerender(<MarginLine apiKey="k" order={{ ...ORDER, quantity: 65 }} sandbox={false} />)
    await wait(200)
    view.rerender(<MarginLine apiKey="k" order={{ ...ORDER, quantity: 195 }} sandbox={false} />)
    expect(line()).toHaveTextContent('Margin needed ₹12,345.50 updating')
    await wait(MARGIN_SETTLE_MS)
    expect(marginReads()).toHaveLength(2)
    expect(line()).toHaveTextContent('Margin needed ₹18,500.00 · available')
    expect(line()).not.toHaveTextContent('updating')
    expect(post.mock.calls.filter(([url]) => url === '/funds')).toHaveLength(1)
  })

  it('keeps one read in flight, then reads the order as it stands, not each step', async () => {
    slow = true
    const view = render(<MarginLine apiKey="k" order={ORDER} sandbox={false} />)
    await wait(MARGIN_SETTLE_MS)
    expect(marginReads()).toHaveLength(1)
    view.rerender(<MarginLine apiKey="k" order={{ ...ORDER, quantity: 65 }} sandbox={false} />)
    await wait(MARGIN_SETTLE_MS)
    view.rerender(<MarginLine apiKey="k" order={{ ...ORDER, quantity: 195 }} sandbox={false} />)
    await wait(MARGIN_SETTLE_MS)
    expect(marginReads()).toHaveLength(1)
    await act(async () => held.shift()?.())
    await wait(0)
    expect(marginReads()).toHaveLength(2)
    expect(marginReads()[1][1]).toMatchObject({ positions: [{ quantity: '195' }] })
    await act(async () => held.shift()?.())
    await wait(0)
    expect(line()).toHaveTextContent('Margin needed ₹18,500.00')
  })

  it('says "not read" for a margin or funds it could not read, never ₹0', async () => {
    post.mockImplementation((url: string) =>
      url === '/funds'
        ? Promise.resolve({
            data: {
              status: 'success',
              data: { availablecash: '0.00', collateral: '0.00', utiliseddebits: '0.00' },
            },
          })
        : Promise.reject(new Error('timeout of 10000ms exceeded'))
    )
    render(<MarginLine apiKey="k" order={ORDER} sandbox={false} />)
    await wait(MARGIN_SETTLE_MS)
    expect(line()).toHaveTextContent('Margin needed not read · available not read')
    expect(line()).not.toHaveTextContent('₹0')
  })

  it('says nothing of closing with the quantity box empty', async () => {
    render(
      <MarginLine apiKey="k" order={{ ...ORDER, action: 'BUY', quantity: 0 }} sandbox={false} />
    )
    await wait(MARGIN_SETTLE_MS)
    expect(line()).toHaveTextContent('Margin needed - · available ₹2,50,000.00')
    expect(marginReads()).toHaveLength(0)
  })

  it('reads nothing for an order not filled in: a limit with no price', async () => {
    render(
      <MarginLine apiKey="k" order={{ ...ORDER, pricetype: 'LIMIT', price: 0 }} sandbox={false} />
    )
    await wait(MARGIN_SETTLE_MS * 2)
    expect(marginReads()).toHaveLength(0)
    expect(line()).toHaveTextContent('Margin needed - · available')
  })

  it('says the funds are the sandbox’s in Analyze mode', async () => {
    render(<MarginLine apiKey="k" order={ORDER} sandbox />)
    await wait(MARGIN_SETTLE_MS)
    expect(line()).toHaveTextContent('available in the sandbox ₹2,50,000.00')
  })
})

describe('an order opened from a position (E45)', () => {
  const held = (units: number, resting: number | null = 0): PositionTicket => ({
    kind: 'stop',
    average: 110,
    held: units,
    limitFollowsTrigger: true,
    beside: resting === null ? null : { resting, sold: null },
  })
  const line = () => screen.getByTestId('margin-line')
  const show = async (from: PositionTicket, order: Partial<MarginOrder> = {}, sandbox = false) => {
    render(<MarginLine apiKey="k" order={{ ...ORDER, ...order }} sandbox={sandbox} from={from} />)
    await wait(MARGIN_SETTLE_MS)
  }

  it('asks for no margin where the order closes what is held, and reads none', async () => {
    await show(held(130))
    expect(line()).toHaveTextContent(
      'No new margin: this closes what you hold · available ₹2,50,000.00'
    )
    expect(marginReads()).toHaveLength(0)
  })

  it('says a second exit beside one that waits may be asked margin, and how much', async () => {
    await show(held(130, 130))
    expect(line()).toHaveTextContent(
      'Your other exit still waits, so Upstox may ask margin for this one: ₹12,345.50 · available'
    )
    expect(marginReads()).toHaveLength(1)
  })

  it('prices only what is more than the two exits may close together', async () => {
    await show(held(130, 65))
    expect(marginReads()[0][1]).toMatchObject({ positions: [{ quantity: '65' }] })
    expect(line()).toHaveTextContent('Upstox may ask margin for this one: ₹6,200.25')
  })

  it('takes a calculator that asks nothing for the second exit at its word', async () => {
    margins = { 130: 0 }
    await show(held(130, 130), { product: 'CNC' })
    expect(line()).toHaveTextContent('No new margin: this closes what you hold')
  })

  it('asks nothing for a second exit in Analyze mode: the sandbox blocks none', async () => {
    await show(held(130, 130), {}, true)
    expect(line()).toHaveTextContent(
      'No new margin: this closes what you hold · available in the sandbox ₹2,50,000.00'
    )
    expect(marginReads()).toHaveLength(0)
  })

  it('names the leg that a closed one may leave uncovered, and gives no figure of its own', async () => {
    await show({ ...held(130), beside: { resting: 0, sold: 'NIFTY' } })
    expect(line()).toHaveTextContent(
      'You have also sold NIFTY: without this leg Upstox may ask more margin for it · available ₹2,50,000.00'
    )
    expect(marginReads()).toHaveLength(0)
  })

  it.each([
    ['a short bought back', held(-65), 'BUY', 65, { units: 0, why: 'closes' }],
    ['a part of a position', held(130), 'SELL', 65, { units: 0, why: 'closes' }],
    ['more than is held: the rest opens one', held(65), 'SELL', 195, { units: 130, why: 'opens' }],
    ['added to instead', held(65), 'BUY', 65, { units: 65, why: 'opens' }],
    ['a book not read', held(65, null), 'SELL', 65, { units: 65, why: 'opens' }],
    ['nothing held any more', held(0), 'SELL', 65, { units: 65, why: 'opens' }],
    ['a ticket of its own', undefined, 'SELL', 65, { units: 65, why: 'opens' }],
  ] as const)('%s', (_name, from, action, quantity, expected) => {
    expect(newMargin(from, { action, quantity }, false)).toEqual(expected)
  })

  // The review of 30 Dec 2026 (M1, M2, L6): what the ticket lets the trader change, and what else
  // is held.
  const mis = { ...held(65), product: 'MIS', exchange: 'NFO' }
  it.each([
    ['as it is held', mis, { product: 'MIS', exchange: 'NFO' }, 'closes'],
    ['in another product: a new short', mis, { product: 'NRML', exchange: 'NFO' }, 'opens'],
    [
      'on the other exchange',
      { ...mis, exchange: 'NSE' },
      { product: 'MIS', exchange: 'BSE' },
      'opens',
    ],
    [
      'a bought leg under a sold one',
      { ...mis, beside: { resting: 0, sold: 'NIFTY' } },
      { product: 'MIS' },
      'uncovers',
    ],
  ] as const)('65 sold %s', (_name, from, over, why) => {
    const order = { action: 'SELL', quantity: 65, ...over } as const
    expect(newMargin(from, order, false).why).toBe(why)
    // The sandbox margins each contract by itself: a sold leg beside changes nothing there.
    expect(newMargin(from, order, true).why).toBe(why === 'uncovers' ? 'closes' : why)
  })

  it('prices shares bought again after a sale from the holdings, and a sold leg bought back is a close', () => {
    const sale = { ...held(-10), product: 'CNC', exchange: 'NSE' }
    const buy = { action: 'BUY', quantity: 10, product: 'CNC', exchange: 'NSE' } as const
    expect(newMargin(sale, buy, false)).toEqual({ units: 10, why: 'opens' })
    const sold = { ...held(-65), beside: { resting: 0, sold: 'NIFTY' } }
    expect(newMargin(sold, { action: 'BUY', quantity: 65 }, false).why).toBe('closes')
  })
})

/** v0.30.0: Holdings' own Sell read "Margin needed ₹4,108.80" of shares already owned. */
describe('a sale of shares for delivery', () => {
  const SALE = {
    ...ORDER,
    symbol: 'GOLDBEES',
    exchange: 'NSE',
    action: 'SELL',
    quantity: 40,
    product: 'CNC',
  } as const

  it('needs no margin and asks for none, in Live and in Analyze mode', async () => {
    for (const sandbox of [false, true]) {
      const { unmount } = render(<MarginLine apiKey="k" order={SALE} sandbox={sandbox} />)
      await wait(MARGIN_SETTLE_MS)
      expect(screen.getByTestId('margin-line')).toHaveTextContent(
        `No margin needed: a delivery sale is of shares you own · available ${sandbox ? 'in the sandbox ' : ''}₹2,50,000.00`
      )
      unmount()
    }
    expect(marginReads()).toHaveLength(0)
  })

  it('is told from a buy, an intraday sale and a contract, which are priced as before', () => {
    expect(newMargin(undefined, SALE, false)).toEqual({ units: 0, why: 'delivery' })
    expect(newMargin(undefined, { ...SALE, exchange: 'BSE' }, false).why).toBe('delivery')
    const priced = { units: 40, why: 'opens' }
    expect(newMargin(undefined, { ...SALE, action: 'BUY' }, false)).toEqual(priced)
    expect(newMargin(undefined, { ...SALE, product: 'MIS' }, false)).toEqual(priced)
    expect(newMargin(undefined, { ...SALE, exchange: 'NFO' }, false)).toEqual(priced)
  })

  it('closes what was bought today as every close does, and the rest is of the holdings', () => {
    const today = {
      held: 10,
      product: 'CNC',
      exchange: 'NSE',
      beside: { resting: 0, sold: null },
    }
    expect(newMargin(today, { ...SALE, quantity: 10 }, false).why).toBe('closes')
    expect(newMargin(today, { ...SALE, quantity: 50 }, false)).toEqual({
      units: 0,
      why: 'delivery',
    })
  })
})

/** E52: the option chain's own Sell of what is held said the margin of a new short. */
describe('an order opened elsewhere, over a screen that reads the positions (E52)', () => {
  const line = () => screen.getByTestId('margin-line')
  const show = async (
    rows: Array<[string, string, number]>,
    order: Partial<MarginOrder> = {},
    { sandbox = false, unread = false as HeldUnread } = {}
  ) => {
    const marks = heldMarks(
      rows.map(([symbol, product, quantity]) => ({ symbol, exchange: 'NFO', product, quantity }))
    )
    render(
      <HeldContext.Provider value={{ marks, unread }}>
        <MarginLine apiKey="k" order={{ ...ORDER, ...order }} sandbox={sandbox} />
      </HeldContext.Provider>
    )
    await wait(MARGIN_SETTLE_MS)
  }
  const mine = (quantity: number): [string, string, number] => [
    ORDER.symbol,
    ORDER.product,
    quantity,
  ]

  it('needs none in the sandbox where it closes what is held', async () => {
    await show([mine(130)], {}, { sandbox: true })
    expect(line()).toHaveTextContent(
      'No new margin: this closes what you hold · available in the sandbox ₹2,50,000.00'
    )
    expect(marginReads()).toHaveLength(0)
  })

  it('says in Live that another exit which waits may change that: the orders are not read here', async () => {
    await show([mine(130)])
    expect(line()).toHaveTextContent(
      'No new margin: this closes what you hold, unless another exit of it still waits · available ₹2,50,000.00'
    )
    expect(marginReads()).toHaveLength(0)
  })

  it('prices only what is more than is held', async () => {
    await show([mine(65)])
    expect(marginReads()[0][1]).toMatchObject({ positions: [{ quantity: '65' }] })
    expect(line()).toHaveTextContent('Margin needed ₹6,200.25')
  })

  it.each([
    ['nothing of it is held', [['NIFTY05JAN2726000CE', 'MIS', 130]], {}, false],
    ['it is held in another product', [[ORDER.symbol, 'CNC', 130]], {}, false],
    ['it adds to what is held', [mine(-130)], {}, false],
    ['the positions could not be read', [mine(130)], {}, true],
    ['the positions are still being read', [mine(130)], {}, 'reading'],
  ] as const)('prices the whole order when %s', async (_name, rows, order, unread) => {
    await show(rows as never, order, { unread })
    expect(marginReads()[0][1]).toMatchObject({ positions: [{ quantity: '130' }] })
    expect(line()).toHaveTextContent('Margin needed ₹12,345.50')
  })
})
