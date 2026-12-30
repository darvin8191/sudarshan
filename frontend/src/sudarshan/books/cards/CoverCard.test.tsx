/**
 * M6.9 M5.20 N10.3: the card for a closing order left with no position behind it. It says what
 * the shared rule named, in a trader's words; its Cancel is the page's own cancel, asked first and
 * sent once however it is tapped; and when the books cannot say there is no card at all.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { coverOfBooks } from '@/sudarshan/books/coverBooks'
import { resetOrderMemoryForTests } from '@/sudarshan/books/orderFold'
import { resetSentForTests } from '@/sudarshan/books/sent'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@/test/test-utils'
import type { Order, Position } from '@/types/trading'
import { CoverCard, coverHeading, coverRows } from './CoverCard'

vi.mock('@/utils/toast', () => ({
  showToast: { error: vi.fn(), success: vi.fn(), warning: vi.fn() },
}))

const CALL = 'NIFTY10DEC2625900CE'
const row = (over: Record<string, unknown> = {}): Position =>
  ({
    symbol: CALL,
    exchange: 'NFO',
    product: 'MIS',
    quantity: 0,
    average_price: 0,
    ltp: 118,
    pnl: 0,
    pnlpercent: 0,
    ...over,
  }) as Position
const order = (over: Record<string, unknown>): Order =>
  ({
    symbol: CALL,
    exchange: 'NFO',
    action: 'SELL',
    quantity: 65,
    price: 0,
    trigger_price: 0,
    pricetype: 'MARKET',
    product: 'MIS',
    orderid: 'X',
    order_status: 'complete',
    timestamp: '2026-12-07 09:20:00',
    ...over,
  }) as Order
const BUY = order({ orderid: 'B1', action: 'BUY' })
const STOP = order({
  orderid: 'S1',
  pricetype: 'SL',
  price: 87.1,
  trigger_price: 88,
  order_status: 'trigger pending',
  timestamp: '2026-12-07 09:21:00',
})
const TARGET_FILLED = order({
  orderid: 'T1',
  pricetype: 'LIMIT',
  price: 132,
  timestamp: '2026-12-07 09:22:00',
})

function show(positions: Position[], orders: Order[], onCancel = vi.fn(async () => 'sent')) {
  render(
    <CoverCard
      byInstrument={coverOfBooks(positions, orders)}
      orders={orders}
      loading={false}
      onCancel={onCancel}
      ordersLink
    />
  )
  return onCancel
}

beforeEach(() => {
  resetSentForTests()
  resetOrderMemoryForTests()
})
afterEach(() => {
  cleanup()
})

describe('what the card says', () => {
  it('names the stop left working after the target filled, and what it would do', () => {
    show([row()], [BUY, STOP, TARGET_FILLED])
    const card = screen.getByRole('region', { name: '1 order has no position behind it' })
    expect(card).toHaveTextContent(
      'NIFTY 25,900 CE is closed, but your SELL stop for 65 (trigger ₹88.00) is still working. If it triggers it opens a new short position.'
    )
    // A sign beside the colour.
    expect(card.querySelector('svg')).not.toBeNull()
    expect(within(card).getByRole('link', { name: 'Open in Orders' })).toHaveAttribute(
      'href',
      '/orderbook?row=S1'
    )
  })

  it('never says of shares held for delivery that a sale opens a short (E61)', () => {
    const shares = { symbol: 'GOLDBEES', exchange: 'NSE', product: 'CNC' }
    const bought = { ...BUY, ...shares, quantity: 100 } as Order
    const stop = { ...STOP, ...shares, quantity: 100 } as Order
    const sold = { ...TARGET_FILLED, ...shares } as Order
    const said = (left: number) =>
      coverRows(
        coverOfBooks(
          [row({ ...shares, quantity: left })],
          [bought, stop, { ...sold, quantity: 100 - left } as Order]
        )
      ).map((one) => one.text)
    expect(said(50)).toEqual([
      'GOLDBEES: you hold 50, but SELL stops for 100 are working. The extra 50 can only come from your holdings.',
    ])
    // With none of today's left it sells from the holdings, which are not read here: no words.
    expect(said(0)).toEqual([])
  })

  it('says a leftover would add to the short a larger sale left', () => {
    const sold = order({ orderid: 'M2', quantity: 130, timestamp: '2026-12-07 09:30:00' })
    const rows = coverRows(coverOfBooks([row({ quantity: -65 })], [BUY, STOP, sold]))
    expect(rows.map((one) => one.text)).toEqual([
      'You are now short 65 NIFTY 25,900 CE, and your older SELL stop for 65 (trigger ₹88.00) is still working. If it triggers it would add to the short you now hold.',
    ])
  })

  it('says closing orders for more than is held, with each of them', () => {
    const big = { ...STOP, quantity: 130 } as Order
    show([row({ quantity: 65, average_price: 110 })], [BUY, big])
    const card = screen.getByRole('region', { name: 'Closing orders for more than you hold' })
    expect(card).toHaveTextContent(
      'NIFTY 25,900 CE: you hold 65, but SELL stops for 130 are working. The extra 65 would open a short position.'
    )
    expect(coverHeading(coverRows(coverOfBooks([row()], [BUY, STOP, TARGET_FILLED])))).toBe(
      '1 order has no position behind it'
    )
  })

  // v0.23.0 phone review L1: two rows read "SELL 65 · SL" and nothing else.
  it('tells two stops under one sentence apart by their triggers, with no price-type code', () => {
    const other = { ...STOP, orderid: 'S2', trigger_price: 92, price: 91 } as Order
    show([row({ quantity: 65, average_price: 110 })], [BUY, STOP, other])
    const card = screen.getByRole('region', { name: 'Closing orders for more than you hold' })
    expect(card).toHaveTextContent('SELL 65 · stop, trigger ₹88.00')
    expect(card).toHaveTextContent('SELL 65 · stop, trigger ₹92.00')
    expect(card).not.toHaveTextContent('· SL')
    expect(
      within(card).getByRole('button', { name: 'Cancel order: SELL 65 · stop, trigger ₹92.00' })
    ).toBeInTheDocument()
  })

  it('shows nothing for a stop placed after the last fill: a new entry is not a leftover', () => {
    // A rule that named every working order on a flat instrument would show a card here.
    const exit = order({ orderid: 'M1', timestamp: '2026-12-07 09:40:00' })
    const fresh = { ...STOP, orderid: 'E1', timestamp: '2026-12-07 09:45:00' }
    show([row()], [BUY, exit, fresh as Order])
    expect(screen.queryByTestId('cover-card')).toBeNull()
    // The same order placed before that fill is named, so this is not a card that never shows.
    cleanup()
    show([row()], [BUY, exit, { ...fresh, timestamp: '2026-12-07 09:30:00' } as Order])
    expect(screen.getByTestId('cover-card')).toHaveTextContent(
      'your SELL stop for 65 (trigger ₹88.00) is still working. If it triggers it opens a new short position.'
    )
  })

  it('shows nothing, and says nothing, while the books cannot say', () => {
    render(
      <CoverCard
        byInstrument={coverOfBooks(null, [BUY, STOP, TARGET_FILLED])}
        orders={[]}
        loading
        onCancel={vi.fn()}
      />
    )
    expect(screen.queryByTestId('cover-card')).toBeNull()
  })
})

describe('Cancel on the card', () => {
  it("asks first, then makes the page's own cancel once however it is tapped, and holds", async () => {
    const onCancel = show([row()], [BUY, STOP, TARGET_FILLED])
    const card = screen.getByTestId('cover-card')
    fireEvent.click(within(card).getByRole('button', { name: /^Cancel order/ }))
    expect(onCancel).not.toHaveBeenCalled()
    const ask = screen.getByRole('dialog', { name: 'Cancel this order?' })
    const yes = within(ask).getByRole('button', { name: 'Cancel order' })
    fireEvent.click(yes)
    fireEvent.click(yes)
    await waitFor(() => expect(onCancel).toHaveBeenCalledTimes(1))
    expect(onCancel).toHaveBeenCalledWith('S1')
    // Held: the card says so and offers no second Cancel until the book shows the order final.
    await waitFor(() => expect(screen.getByTestId('cover-card')).toHaveTextContent('Cancel sent'))
    expect(
      within(screen.getByTestId('cover-card')).queryByRole('button', { name: /^Cancel order/ })
    ).toBeNull()
    expect(onCancel).toHaveBeenCalledTimes(1)
  })
})
