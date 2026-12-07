/**
 * M5.20 N9.1: the position tickets through the real order ticket. The ticket opens as the vector
 * says, nothing is sent until Place, and the request Place sends equals the vector's fields; and
 * a stop-limit's limit follows its trigger until the price box is touched, then never again.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { tradingApi } from '@/api/trading'
import { PlaceOrderDialog } from '@/components/trading/PlaceOrderDialog'
import { cleanup, fireEvent, render, screen, userEvent, waitFor, within } from '@/test/test-utils'
import {
  type PositionOrder,
  partTicket,
  stopTicket,
  targetTicket,
  ticketProps,
} from './positionOrders'
import vectors from './positionOrders.vectors.json'

vi.mock('@/api/trading', async () => {
  const actual = await vi.importActual<typeof import('@/api/trading')>('@/api/trading')
  return { ...actual, tradingApi: { ...actual.tradingApi, placeOrder: vi.fn() } }
})
vi.mock('@/utils/toast', () => ({ showToast: { error: vi.fn(), success: vi.fn() } }))
vi.mock('@/stores/authStore', () => ({ useAuthStore: () => ({ apiKey: 'test-api-key' }) }))
vi.mock('@/hooks/useLiveQuote', () => ({
  useLiveQuote: () => ({
    // A last price far from every vector's own, so a price taken from it would show.
    data: { ltp: 777.7, close: 770, change: 7.7, changePercent: 1, depth: undefined },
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
type Case = (typeof vectors.cases)[number]

function ticketOf(vector: Case): PositionOrder | null {
  if (vector.kind === 'stop')
    return stopTicket(vector.position, vector.contract, vector.covered ?? 0)
  if (vector.kind === 'target')
    return targetTicket(vector.position, vector.contract, vector.covered ?? 0)
  return partTicket(vector.position, vector.contract, vector.ltp)
}

function open(vector: Case) {
  const order = ticketOf(vector)
  if (!order) throw new Error('this vector offers no ticket')
  render(
    <PlaceOrderDialog
      open
      onOpenChange={() => {}}
      {...ticketProps(vector.position, vector.contract, order)}
      strategy="Positions"
    />
  )
}

beforeEach(() => {
  placeOrder.mockReset()
  placeOrder.mockResolvedValue({ status: 'success', orderid: 'ORD-9' } as never)
})

afterEach(() => {
  cleanup()
})

const offered = vectors.cases.filter((vector) => vector.ticket !== null)

describe.each(offered)('the ticket for $name', (vector) => {
  it('sends nothing until Place, then exactly the fields the rule gave', async () => {
    open(vector)
    const ticket = await screen.findByRole('dialog', { name: /^Place Order/ })
    const side = within(within(ticket).getByRole('group', { name: 'Action' })).getByRole('button', {
      pressed: true,
    })
    expect(side).toHaveTextContent(vector.ticket?.action ?? '')
    expect(placeOrder).not.toHaveBeenCalled()
    await userEvent.click(within(ticket).getByRole('button', { name: /^Place (BUY|SELL) Order$/ }))
    await waitFor(() => expect(placeOrder).toHaveBeenCalledTimes(1))
    expect(placeOrder.mock.calls[0][0]).toEqual({
      apikey: 'test-api-key',
      strategy: 'Positions',
      ...vector.sends,
    })
  })
})

describe("a position's stop-limit: the limit follows the trigger", () => {
  const boxes = async () => {
    const ticket = await screen.findByRole('dialog', { name: /^Place Order/ })
    return {
      ticket,
      trigger: within(ticket).getByRole('spinbutton', { name: 'Trigger Price' }),
      price: within(ticket).getByRole('spinbutton', { name: 'Price', exact: true }),
    }
  }

  it('moves the limit with an edited trigger, for a sell below it and for a buy above it', async () => {
    open(vectors.cases[0])
    const long = await boxes()
    expect(long.trigger).toHaveValue(88)
    expect(long.price).toHaveValue(87.1)
    fireEvent.change(long.trigger, { target: { value: '90' } })
    expect(long.price).toHaveValue(89.1)
    await userEvent.click(
      within(long.ticket).getByRole('button', { name: 'Lower the trigger price by one tick' })
    )
    expect(long.trigger).toHaveValue(89.95)
    expect(long.price).toHaveValue(89.05)
    cleanup()

    open(vectors.cases[1])
    const short = await boxes()
    fireEvent.change(short.trigger, { target: { value: '140' } })
    expect(short.price).toHaveValue(141.4)
  })

  it('stops following once the price box is touched, and never starts again', async () => {
    open(vectors.cases[0])
    const { ticket, trigger, price } = await boxes()
    fireEvent.change(price, { target: { value: '86' } })
    fireEvent.change(trigger, { target: { value: '92' } })
    expect(price).toHaveValue(86)
    fireEvent.change(trigger, { target: { value: '95' } })
    expect(price).toHaveValue(86)
    await userEvent.click(within(ticket).getByRole('button', { name: /^Place SELL Order$/ }))
    await waitFor(() => expect(placeOrder).toHaveBeenCalledTimes(1))
    expect(placeOrder.mock.calls[0][0]).toMatchObject({ price: 86, trigger_price: 95 })
  })

  it('sends what the boxes hold after the limit followed', async () => {
    open(vectors.cases[0])
    const { ticket, trigger } = await boxes()
    fireEvent.change(trigger, { target: { value: '90' } })
    await userEvent.click(within(ticket).getByRole('button', { name: /^Place SELL Order$/ }))
    await waitFor(() => expect(placeOrder).toHaveBeenCalledTimes(1))
    expect(placeOrder.mock.calls[0][0]).toMatchObject({
      pricetype: 'SL',
      price: 89.1,
      trigger_price: 90,
    })
  })

  it('leaves a ticket not opened from a position as it was: the two boxes are independent', async () => {
    render(
      <PlaceOrderDialog
        open
        onOpenChange={() => {}}
        symbol="NIFTY10DEC2625900CE"
        exchange="NFO"
        action="SELL"
        quantity={65}
        lotSize={65}
        tickSize={0.05}
        product="MIS"
        priceType="SL"
        price={87.1}
        triggerPrice={88}
      />
    )
    const { trigger, price } = await boxes()
    fireEvent.change(trigger, { target: { value: '90' } })
    expect(price).toHaveValue(87.1)
  })
})
