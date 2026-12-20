/** The margin for all legs together and "Trade the legs" (M11.7, N11.3), the ticket a stand-in. */
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const post = vi.hoisted(() => vi.fn())
vi.mock('@/api/client', () => ({ apiClient: { post }, webClient: {} }))
const ticket = vi.hoisted(() => ({
  shown: [] as Array<Record<string, unknown>>,
  now: null as null | {
    onOpenChange(open: boolean): void
    onSuccess?(id: string): void
    onSend?(): void
    onError?(message: string, outcome?: 'refused' | 'unconfirmed' | 'unanswered'): void
  },
}))
const getPositions = vi.hoisted(() => vi.fn())
vi.mock('@/api/trading', () => ({ tradingApi: { getPositions } }))
vi.mock('@/components/trading/PlaceOrderDialog', () => ({
  PlaceOrderDialog: (
    props: Record<string, unknown> & {
      open: boolean
      onOpenChange(open: boolean): void
      onSuccess?(id: string): void
    }
  ) => {
    ticket.now = props.open ? props : null
    if (!props.open) return null
    ticket.shown.push({ ...props })
    return <div role="dialog" aria-label="Order ticket" />
  },
}))

import { MARGIN_SETTLE_MS } from '@/sudarshan/ticket/MarginLine'
import { MarginAll, PickedLegsTrade, resetTradeMemoryForTests, TradeLegs } from './PayoffTrade'
import { legsOfPicks, type Pick, tradeOrder } from './payoff'

const C = 'NIFTY17NOV2625900CE'
const SOLD = 'NIFTY17NOV2626000CE'
const P = 'NIFTY17NOV2625900PE'
const legsOf = (picks: Pick[], last = 100) =>
  legsOfPicks(picks, () => ({ lot: 65, tick: 0.05, last, iv: 12 })).legs
/** The sold leg was picked first: the tickets must still open with the bought one. */
const SPREAD: Pick[] = [
  { exchange: 'NFO', symbol: SOLD, side: -1, lots: 2 },
  { exchange: 'NFO', symbol: C, side: 1, lots: 1 },
]

const routed = (ui: ReactElement) => <MemoryRouter>{ui}</MemoryRouter>
const margins = () => post.mock.calls.filter(([path]) => path === '/margin')
const settle = async (ms = MARGIN_SETTLE_MS) => {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

beforeEach(() => {
  vi.useFakeTimers()
  localStorage.clear()
  ticket.shown = []
  ticket.now = null
  resetTradeMemoryForTests()
  getPositions.mockReset().mockResolvedValue({ status: 'success', data: [] })
  post
    .mockReset()
    .mockImplementation(async (path: string) =>
      path === '/margin'
        ? { data: { status: 'success', data: { total_margin_required: 48_200 } } }
        : { data: { status: 'success', data: { availablecash: '120000.00', collateral: '0' } } }
    )
})
afterEach(() => {
  vi.useRealTimers()
})

describe('the margin for all legs together', () => {
  it('asks once for the whole list, 400 ms after the legs settle', async () => {
    render(<MarginAll apiKey="test-key" legs={legsOf(SPREAD)} sandbox={false} />)
    expect(margins()).toHaveLength(0)
    expect(screen.getAllByText('reading', { selector: '.font-semibold' })).toHaveLength(2)
    await settle()
    expect(margins()).toHaveLength(1)
    expect(margins()[0][1].positions).toEqual([
      {
        symbol: SOLD,
        exchange: 'NFO',
        action: 'SELL',
        quantity: '130',
        product: 'MIS',
        pricetype: 'MARKET',
        price: '0',
        trigger_price: '0',
      },
      {
        symbol: C,
        exchange: 'NFO',
        action: 'BUY',
        quantity: '65',
        product: 'MIS',
        pricetype: 'MARKET',
        price: '0',
        trigger_price: '0',
      },
    ])
    expect(document.querySelector('[data-payoff-margin]')?.textContent).toBe(
      'Margin for all legs together ₹48,200.00 · available ₹1,20,000.00'
    )
  })

  it('a tick that moves the prices asks nothing; a change of lots asks again', async () => {
    const view = render(<MarginAll apiKey="test-key" legs={legsOf(SPREAD)} sandbox={false} />)
    await settle()
    view.rerender(<MarginAll apiKey="test-key" legs={legsOf(SPREAD, 101.5)} sandbox={false} />)
    await settle(5000)
    expect(margins()).toHaveLength(1)
    const more = [{ ...SPREAD[0], lots: 3 }, SPREAD[1]]
    view.rerender(<MarginAll apiKey="test-key" legs={legsOf(more)} sandbox={false} />)
    await settle()
    expect(margins()).toHaveLength(2)
    expect(margins()[1][1].positions[0].quantity).toBe('195')
  })

  it('says "not read", never a rupee figure, when it cannot be read; the sandbox is named', async () => {
    post.mockRejectedValue(new Error('network'))
    render(<MarginAll apiKey="test-key" legs={legsOf(SPREAD.slice(1))} sandbox />)
    await settle()
    expect(document.querySelector('[data-payoff-margin]')?.textContent).toBe(
      'Margin for this leg not read · available in the sandbox not read'
    )
  })
})

describe('Trade the legs', () => {
  it('buys first: the rule', () => {
    expect(
      tradeOrder(legsOf([...SPREAD, { exchange: 'NFO', symbol: P, side: 1, lots: 1 }])).map(
        (leg) => leg.symbol
      )
    ).toEqual([C, P, SOLD])
  })

  it('opens nothing until asked, then one ticket per tap, the bought leg first', async () => {
    render(routed(<TradeLegs legs={legsOf(SPREAD)} sandbox={false} />))
    expect(ticket.shown).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: 'Trade the legs' }))
    // Starting lists the legs; no ticket opens under the finger.
    expect(ticket.now).toBeNull()
    const rows = screen.getAllByRole('listitem')
    expect(rows.map((row) => row.getAttribute('data-trade-state'))).toEqual(['next', 'waiting'])
    expect(within(rows[0]).getByText('1. Buy 1 x 25,900 CE')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Open the ticket: Buy 1 x 25,900 CE' }))
    expect(ticket.now).toMatchObject({
      symbol: C,
      exchange: 'NFO',
      action: 'BUY',
      quantity: 65,
      lotSize: 65,
      tickSize: 0.05,
      product: 'MIS',
      strategy: 'Payoff',
    })
    // He presses Place: the ticket says the order went, then closes.
    act(() => {
      ticket.now?.onSend?.()
      ticket.now?.onSuccess?.('1')
      ticket.now?.onOpenChange(false)
    })
    expect(ticket.now).toBeNull()
    expect(screen.getAllByRole('listitem')[0]).toHaveAttribute('data-trade-state', 'placed')
    // The sold leg waits for its own tap.
    expect(ticket.shown).toHaveLength(1)

    fireEvent.click(screen.getByRole('button', { name: 'Open the ticket: Sell 2 x 26,000 CE' }))
    expect(ticket.now).toMatchObject({ symbol: SOLD, action: 'SELL', quantity: 130 })
    // Closed without Place: skipped, and said so.
    act(() => ticket.now?.onOpenChange(false))
    const done = screen.getAllByRole('listitem')[1]
    expect(done).toHaveAttribute('data-trade-state', 'skipped')
    expect(within(done).getByText('Skipped: no order sent')).toBeInTheDocument()
    expect(
      screen.getByText('Every leg has been gone through: see each line above.')
    ).toBeInTheDocument()
    // This file sends nothing itself: no request at all was made here.
    expect(post).not.toHaveBeenCalled()
  })

  // v0.25.0: an order on something already held uses its product, from Trade the legs too.
  it('opens a picked leg that is held in the product that holds it, and the ticket says so', async () => {
    getPositions.mockResolvedValue({
      status: 'success',
      data: [{ symbol: SOLD, exchange: 'NFO', product: 'NRML', quantity: 130 }],
    })
    render(routed(<TradeLegs legs={legsOf(SPREAD)} sandbox={false} apiKey="test-key" />))
    // A payoff that is only looked at reads no book: the read is the run's.
    await settle(0)
    expect(getPositions).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Trade the legs' }))
    await settle(0)
    expect(getPositions).toHaveBeenCalledTimes(1)
    // The bought leg is not held: the ticket it always opened, with no word of holdings.
    fireEvent.click(screen.getByRole('button', { name: 'Open the ticket: Buy 1 x 25,900 CE' }))
    expect(ticket.now).toMatchObject({ symbol: C, action: 'BUY', quantity: 65, product: 'MIS' })
    expect(ticket.now?.heldNote).toBeUndefined()
    act(() => ticket.now?.onOpenChange(false))
    fireEvent.click(screen.getByRole('button', { name: 'Open the ticket: Sell 2 x 26,000 CE' }))
    expect(ticket.now).toMatchObject({
      symbol: SOLD,
      action: 'SELL',
      quantity: 130,
      product: 'NRML',
      heldNote: 'You hold +130 (NRML): its ticket opens in NRML.',
    })
  })

  // v0.23.0 review H1: Place pressed, no answer (the order may have reached Upstox), the ticket
  // closed. The leg read "Skipped: no order sent" and the sold leg was offered.
  it('reads a leg whose Place got no answer as not confirmed, and waits before the next leg', () => {
    render(routed(<TradeLegs legs={legsOf(SPREAD)} sandbox={false} />))
    fireEvent.click(screen.getByRole('button', { name: 'Trade the legs' }))
    fireEvent.click(screen.getByRole('button', { name: 'Open the ticket: Buy 1 x 25,900 CE' }))
    act(() => {
      ticket.now?.onSend?.()
      ticket.now?.onError?.('No answer came for this order', 'unanswered')
    })
    // The ticket closes by itself: Place is not pressed on top of an order that may have gone.
    expect(ticket.now).toBeNull()
    const row = screen.getAllByRole('listitem')[0]
    expect(row).toHaveAttribute('data-trade-state', 'unconfirmed')
    expect(
      within(row).getByText('Not confirmed: check Orders before placing this leg again')
    ).toBeInTheDocument()
    expect(screen.queryByText(/Skipped/)).toBeNull()
    // The sold leg is not offered until he says he has looked.
    expect(screen.queryByRole('button', { name: /Open the ticket/ })).toBeNull()
    expect(
      screen.getByText(/Buy 1 x 25,900 CE is not confirmed: it may have\s+reached Upstox/)
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open Orders' })).toHaveAttribute('href', '/orderbook')
    fireEvent.click(screen.getByRole('button', { name: 'I have checked Orders: go on' }))
    expect(
      screen.getByRole('button', { name: 'Open the ticket: Sell 2 x 26,000 CE' })
    ).toBeInTheDocument()
    expect(ticket.shown).toHaveLength(1)
  })

  it('a ticket closed while its Place is on its way is not confirmed; the late answer puts it right', () => {
    render(routed(<TradeLegs legs={legsOf(SPREAD)} sandbox={false} />))
    fireEvent.click(screen.getByRole('button', { name: 'Trade the legs' }))
    fireEvent.click(screen.getByRole('button', { name: 'Open the ticket: Buy 1 x 25,900 CE' }))
    const open = ticket.now
    act(() => {
      open?.onSend?.()
      // The phone's Back, before any answer.
      open?.onOpenChange(false)
    })
    expect(screen.getAllByRole('listitem')[0]).toHaveAttribute('data-trade-state', 'unconfirmed')
    act(() => open?.onSuccess?.('1'))
    expect(screen.getAllByRole('listitem')[0]).toHaveAttribute('data-trade-state', 'placed')
    expect(
      screen.getByRole('button', { name: 'Open the ticket: Sell 2 x 26,000 CE' })
    ).toBeInTheDocument()
  })

  it('a refusal the app answered, then the ticket closed, reads as not placed', () => {
    render(routed(<TradeLegs legs={legsOf(SPREAD)} sandbox={false} />))
    fireEvent.click(screen.getByRole('button', { name: 'Trade the legs' }))
    fireEvent.click(screen.getByRole('button', { name: 'Open the ticket: Buy 1 x 25,900 CE' }))
    act(() => {
      ticket.now?.onSend?.()
      ticket.now?.onError?.('Not enough funds', 'refused')
    })
    // Nothing was sent: the ticket stays, to put the figures right.
    expect(ticket.now).not.toBeNull()
    act(() => ticket.now?.onOpenChange(false))
    const row = screen.getAllByRole('listitem')[0]
    expect(within(row).getByText('Not placed: the order was refused')).toBeInTheDocument()
  })

  // Review M3 and L2.
  it('remembers what a run placed: a second run of the same legs says which and when', () => {
    vi.setSystemTime(new Date(2026, 11, 7, 10, 42, 0))
    render(routed(<TradeLegs legs={legsOf(SPREAD)} sandbox={false} />))
    fireEvent.click(screen.getByRole('button', { name: 'Trade the legs' }))
    fireEvent.click(screen.getByRole('button', { name: 'Open the ticket: Buy 1 x 25,900 CE' }))
    act(() => {
      ticket.now?.onSend?.()
      ticket.now?.onSuccess?.('1')
      ticket.now?.onOpenChange(false)
    })
    // The button that ends a run is not the word for a stop order.
    expect(screen.queryByRole('button', { name: 'Stop' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'End run' }))
    expect(
      screen.getByText(/Buy 1 x 25,900 CE was placed at 10:42 already\. Trading the legs again/)
    ).toBeInTheDocument()
    vi.setSystemTime(new Date(2026, 11, 7, 10, 44, 0))
    fireEvent.click(screen.getByRole('button', { name: 'Trade the legs' }))
    const rows = screen.getAllByRole('listitem')
    expect(within(rows[0]).getByText('Next · placed at 10:42 already')).toBeInTheDocument()
    expect(within(rows[1]).getByText('Waiting')).toBeInTheDocument()
  })

  it('other legs start again: nothing placed of the old set is carried over', () => {
    const view = render(routed(<TradeLegs legs={legsOf(SPREAD)} sandbox />))
    expect(screen.getByText(/in the sandbox/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Trade the legs' }))
    view.rerender(routed(<TradeLegs legs={legsOf([{ ...SPREAD[1], lots: 2 }])} sandbox />))
    expect(screen.getByRole('button', { name: 'Trade the legs' })).toBeInTheDocument()
  })
})

// v0.25.0: the margin line prices each leg in the product its ticket will open with, a held leg in
// its own; the tickets open from the same read of the positions.
describe('the margin and the tickets on one read of the positions', () => {
  const HELD_SOLD = {
    status: 'success',
    data: [{ symbol: SOLD, exchange: 'NFO', product: 'NRML', quantity: -130 }],
  }
  const products = (call = 0) =>
    (margins()[call][1].positions as Array<{ symbol: string; product: string }>).map(
      (row) => `${row.symbol} ${row.product}`
    )

  it('prices a held leg in its own product and the other with the ticket rule', async () => {
    getPositions.mockResolvedValue(HELD_SOLD)
    render(routed(<PickedLegsTrade apiKey="test-key" legs={legsOf(SPREAD)} sandbox={false} />))
    await settle(0) // the positions answer; the margin's own wait starts then
    await settle()
    expect(getPositions).toHaveBeenCalledTimes(1)
    expect(margins()).toHaveLength(1)
    expect(products()).toEqual([`${SOLD} NRML`, `${C} MIS`])
  })

  it('reads the margin once the positions have answered, not before', async () => {
    let answer: (value: unknown) => void = () => {}
    getPositions.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    render(routed(<PickedLegsTrade apiKey="test-key" legs={legsOf(SPREAD)} sandbox={false} />))
    await settle(MARGIN_SETTLE_MS * 3)
    expect(margins()).toHaveLength(0)
    expect(document.querySelector('[data-payoff-margin]')?.textContent).toContain(
      'Margin for all legs together reading'
    )
    await act(async () => answer(HELD_SOLD))
    await settle()
    expect(margins()).toHaveLength(1)
    expect(products()).toEqual([`${SOLD} NRML`, `${C} MIS`])
  })

  it('prices every leg with the ticket rule when the positions could not be read', async () => {
    getPositions.mockRejectedValue(new Error('network'))
    render(routed(<PickedLegsTrade apiKey="test-key" legs={legsOf(SPREAD)} sandbox={false} />))
    await settle(0)
    await settle()
    expect(products()).toEqual([`${SOLD} MIS`, `${C} MIS`])
  })

  it('opens the held leg’s ticket in its product from the same read, with no second read', async () => {
    getPositions.mockResolvedValue(HELD_SOLD)
    render(routed(<PickedLegsTrade apiKey="test-key" legs={legsOf(SPREAD)} sandbox={false} />))
    await settle(0)
    fireEvent.click(screen.getByRole('button', { name: 'Trade the legs' }))
    fireEvent.click(screen.getByRole('button', { name: 'Open the ticket: Buy 1 x 25,900 CE' }))
    expect(ticket.now).toMatchObject({ symbol: C, product: 'MIS' })
    act(() => ticket.now?.onOpenChange(false))
    fireEvent.click(screen.getByRole('button', { name: 'Open the ticket: Sell 2 x 26,000 CE' }))
    expect(ticket.now).toMatchObject({
      symbol: SOLD,
      product: 'NRML',
      heldNote: 'You hold −130 (NRML): its ticket opens in NRML.',
    })
    expect(getPositions).toHaveBeenCalledTimes(1)
  })
})
