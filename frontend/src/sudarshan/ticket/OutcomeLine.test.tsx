/**
 * M5.20 N9.2: under a ticket opened from a position, one line says what the order would make or
 * lose against the average, from the boxes as they stand. Words only: a ticket opened anywhere
 * else shows no such line, and Place sends the same request with or without it.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { tradingApi } from '@/api/trading'
import { PlaceOrderDialog } from '@/components/trading/PlaceOrderDialog'
import { type PositionTicket, stopTicket, ticketProps } from '@/sudarshan/books/positionOrders'
import vectors from '@/sudarshan/books/positionOrders.vectors.json'
import { cleanup, fireEvent, render, screen, userEvent, waitFor, within } from '@/test/test-utils'
import { type OutcomeFields, outcomeText } from './OutcomeLine'

vi.mock('@/api/trading', async () => {
  const actual = await vi.importActual<typeof import('@/api/trading')>('@/api/trading')
  return { ...actual, tradingApi: { ...actual.tradingApi, placeOrder: vi.fn() } }
})
vi.mock('@/utils/toast', () => ({ showToast: { error: vi.fn(), success: vi.fn() } }))
vi.mock('@/stores/authStore', () => ({ useAuthStore: () => ({ apiKey: 'test-api-key' }) }))
vi.mock('@/hooks/useLiveQuote', () => ({
  useLiveQuote: () => ({
    data: { ltp: 121.5, close: 118, change: 3.5, changePercent: 2.97, depth: undefined },
    isLive: false,
    isConnected: false,
    isLoading: false,
    isPaused: false,
    isFallbackMode: false,
    dataSource: 'none',
    refresh: async () => {},
  }),
}))

const placeOrder = vi.mocked(tradingApi.placeOrder)

const long: PositionTicket = { kind: 'stop', average: 110, held: 65, limitFollowsTrigger: true }
const short: PositionTicket = { kind: 'stop', average: 110, held: -65, limitFollowsTrigger: true }
const fields = (over: Partial<OutcomeFields>): OutcomeFields => ({
  action: 'SELL',
  priceType: 'SL',
  price: 87.1,
  trigger: 88,
  quantity: 65,
  ltp: 121.5,
  tickSize: 0.05,
  ...over,
})

beforeEach(() => {
  placeOrder.mockReset()
  placeOrder.mockResolvedValue({ status: 'success', orderid: 'ORD-9' } as never)
})

afterEach(() => {
  cleanup()
})

describe('the outcome sentence', () => {
  it('reads a stop at its trigger and a limit at its price, against what was paid', () => {
    expect(outcomeText(long, fields({}))).toEqual({
      text: 'At ₹88.00 this closes 65 for about ₹1,430 less than you paid.',
      tone: 'down',
    })
    expect(outcomeText(long, fields({ priceType: 'LIMIT', price: 132 }))).toEqual({
      text: 'At ₹132.00 this closes 65 for about ₹1,430 more than you paid.',
      tone: 'up',
    })
    expect(outcomeText(long, fields({ priceType: 'SL-M', trigger: 99.05 }))?.text).toBe(
      'At ₹99.05 this closes 65 for about ₹711.75 less than you paid.'
    )
  })

  // The review of 30 Dec 2026 (M1): 65 held as MIS, its stop changed to NRML, is a new short.
  it('says nothing of closing in a product or on an exchange it is not held in', () => {
    const mis = { ...long, product: 'MIS', exchange: 'NFO' }
    expect(outcomeText(mis, fields({ product: 'MIS', exchange: 'NFO' }))?.text).toContain(
      'closes 65'
    )
    expect(outcomeText(mis, fields({ product: 'NRML', exchange: 'NFO' }))).toBeNull()
    expect(
      outcomeText({ ...mis, exchange: 'NSE' }, fields({ product: 'MIS', exchange: 'BSE' }))
    ).toBeNull()
  })

  it('turns round for a short: buying back higher costs more than was received, and loses', () => {
    // A rule that read a short as a long would call this buy at 132 a gain.
    expect(outcomeText(short, fields({ action: 'BUY', trigger: 132, price: 133.35 }))).toEqual({
      // review L4: a loss, said in words; "more than you received" alone reads like a gain
      text: 'At ₹132.00 this closes 65 for about ₹1,430 more than you received, a loss.',
      tone: 'down',
    })
    expect(outcomeText(short, fields({ action: 'BUY', priceType: 'LIMIT', price: 88 }))).toEqual({
      text: 'At ₹88.00 this closes 65 for about ₹1,430 less than you received, a profit.',
      tone: 'up',
    })
  })

  it('reads a market order at the last price, and says so', () => {
    expect(outcomeText(long, fields({ priceType: 'MARKET' }))?.text).toBe(
      'At the last price ₹121.50 this closes 65 for about ₹747.50 more than you paid.'
    )
    expect(outcomeText(long, fields({ priceType: 'MARKET', ltp: undefined }))).toBeNull()
  })

  it('never says that delivery shares would open a short position (E61)', () => {
    const shares = { ...long, product: 'CNC', exchange: 'NSE' }
    const more = (product: string) => fields({ quantity: 130, product, exchange: 'NSE' })
    expect(outcomeText(shares, more('CNC'))?.text).toContain(
      'You hold 65: the other 65 can only come from your holdings.'
    )
    expect(outcomeText({ ...shares, product: 'MIS' }, more('MIS'))?.text).toContain(
      'the other 65 would open a new short position.'
    )
  })

  it('says what an order larger than the position would do with the rest', () => {
    expect(outcomeText(long, fields({ quantity: 130 }))?.text).toBe(
      'At ₹88.00 this closes 65 for about ₹1,430 less than you paid. You hold 65: the other 65 would open a new short position.'
    )
    expect(outcomeText(short, fields({ action: 'BUY', trigger: 132, quantity: 195 }))?.text).toBe(
      'At ₹132.00 this closes 65 for about ₹1,430 more than you received, a loss. You hold 65: the other 130 would open a new long position.'
    )
  })

  it('says nothing when the ticket no longer closes the position, or has no price yet', () => {
    expect(outcomeText(long, fields({ action: 'BUY' }))).toBeNull()
    expect(outcomeText(long, fields({ trigger: 0 }))).toBeNull()
    expect(outcomeText(long, fields({ quantity: 0 }))).toBeNull()
    expect(outcomeText({ ...long, held: 0 }, fields({}))).toBeNull()
    expect(outcomeText(long, fields({ priceType: 'LIMIT', price: 110 }))).toEqual({
      text: 'At ₹110.00 this closes 65 for about what you paid.',
      tone: 'flat',
    })
  })
})

describe('the line under the ticket', () => {
  const vector = vectors.cases[0]
  const order = stopTicket(vector.position, vector.contract, 0)
  if (!order) throw new Error('the first vector offers a stop')
  const props = ticketProps(vector.position, vector.contract, order)

  it('shows for a ticket opened from a position, follows the boxes, and describes Place', async () => {
    render(<PlaceOrderDialog open onOpenChange={() => {}} {...props} strategy="Positions" />)
    const ticket = await screen.findByRole('dialog', { name: /^Place Order/ })
    const line = within(ticket).getByTestId('ticket-outcome')
    expect(line).toHaveTextContent('At ₹88.00 this closes 65 for about ₹1,430 less than you paid.')
    expect(line).toHaveAttribute('data-tone', 'down')
    // A sign beside the colour: the line is never told by colour alone.
    expect(line.querySelector('svg')).not.toBeNull()
    fireEvent.change(within(ticket).getByRole('spinbutton', { name: 'Trigger Price' }), {
      target: { value: '99' },
    })
    expect(line).toHaveTextContent('At ₹99.00 this closes 65 for about ₹715 less than you paid.')
    const place = within(ticket).getByRole('button', { name: /^Place SELL Order$/ })
    expect(place.getAttribute('aria-describedby')).toContain(line.id)
  })

  it('changes nothing Place sends', async () => {
    render(<PlaceOrderDialog open onOpenChange={() => {}} {...props} strategy="Positions" />)
    const ticket = await screen.findByRole('dialog', { name: /^Place Order/ })
    await userEvent.click(within(ticket).getByRole('button', { name: /^Place SELL Order$/ }))
    await waitFor(() => expect(placeOrder).toHaveBeenCalledTimes(1))
    expect(placeOrder.mock.calls[0][0]).toEqual({
      apikey: 'test-api-key',
      strategy: 'Positions',
      ...vector.sends,
    })
  })

  it('is absent from a ticket opened anywhere else', async () => {
    const { fromPosition: _from, ...plain } = props
    render(<PlaceOrderDialog open onOpenChange={() => {}} {...plain} />)
    const ticket = await screen.findByRole('dialog', { name: /^Place Order/ })
    expect(within(ticket).queryByTestId('ticket-outcome')).toBeNull()
  })
})
