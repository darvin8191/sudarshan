/**
 * A screener row's sheet and the positions (v0.25.0): an order on something already held uses
 * its product. The positions are read while the row's sheet or its ticket is open, the sheet
 * says what is held and starts on the product that holds it, and a Place is read back.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, useNavigate, useSearchParams } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
const book = vi.hoisted(() => ({ getPositions: vi.fn() }))
vi.mock('@/api/trading', () => ({ tradingApi: { getPositions: book.getPositions } }))
vi.mock('@/sudarshan/watchlist/api', async (original) => ({
  ...(await original<typeof import('@/sudarshan/watchlist/api')>()),
  contractOf: async () => ({ lotSize: 1, tickSize: 0.05 }),
}))
vi.mock('@/api/oi-profile', () => ({
  oiProfileApi: { getUnderlyings: async () => ({ status: 'success', underlyings: [] }) },
}))
const ticket = vi.hoisted(() => ({ props: [] as Array<Record<string, unknown>> }))
vi.mock('@/components/trading/PlaceOrderDialog', () => ({
  PlaceOrderDialog: (props: Record<string, unknown> & { open: boolean }) => {
    if (!props.open) return null
    ticket.props.push(props)
    return <div role="dialog" aria-label="Order ticket" />
  },
}))

import { HELD_REREAD_MS } from '@/sudarshan/ticket/held'
import { OPEN_GUARD } from '@/sudarshan/watchlist/openGuard'
import { rowView } from '@/sudarshan/watchlist/rows'
import type { LiveRow } from '@/sudarshan/watchlist/useLiveRows'
import { RowSheets } from './RowSheets'
import type { Address } from './useScreenerAddress'

const row: LiveRow = {
  item: { id: 0, symbol: 'TESTCO', exchange: 'NSE', position: 0 },
  key: 'NSE:TESTCO',
  view: rowView(undefined, undefined),
  direction: null,
  stale: false,
  tickAt: null,
}

/** A future, whose usual product is MIS: a contract held in NRML opens elsewhere. */
const FUTURE = 'NIFTY29DEC26FUT'
const futureRow: LiveRow = { ...row, item: { ...row.item, symbol: FUTURE, exchange: 'NFO' } }

/** The screen's own address, moved from the test: a sheet closed (Back) and opened again. */
const address = { go: (_sheet: string | null) => {} }

function Host({ shown = row }: { shown?: LiveRow }) {
  // Each opening is a move through the history, as useScreenerAddress makes it: a ticket is told
  // from an old one by that (v0.26.0, ticket/useOldTicket.ts).
  const navigate = useNavigate()
  const sheet = useSearchParams()[0].get('sheet')
  const setSheet = (next: string | null) => {
    navigate(next ? `/screener?sheet=${next}` : '/screener')
  }
  address.go = setSheet
  return (
    <RowSheets
      address={{ sheet } as Address}
      row={shown}
      listName="Movers"
      apiKey="test-key"
      isOpen={() => true}
      feed={{ connected: true, fallback: false, epoch: 1 }}
      now={0}
      openSheet={(next) => setSheet(next)}
      closeSheet={() => setSheet(null)}
    />
  )
}
const show = (start: string | null = 'symbol', shown: LiveRow = row) =>
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter initialEntries={[start ? `/screener?sheet=${start}` : '/screener']}>
        <Host shown={shown} />
      </MemoryRouter>
    </QueryClientProvider>
  )
const opened = () => {
  const { symbol, exchange, action, lotSize, tickSize, product, strategy } = ticket.props.at(
    -1
  ) as Record<string, unknown>
  return { symbol, exchange, action, lotSize, tickSize, product, strategy }
}
const tap = async (name: 'BUY' | 'SELL', title = 'TESTCO') => {
  const button = within(screen.getByRole('dialog', { name: title })).getByRole('button', {
    name,
  })
  await waitFor(() => expect(button).toBeEnabled())
  fireEvent.click(button)
}

beforeEach(() => {
  localStorage.clear()
  OPEN_GUARD.ms = 0
  ticket.props = []
  book.getPositions.mockReset().mockResolvedValue({ status: 'success', data: [] })
})
afterEach(() => {
  vi.useRealTimers()
})

describe('a screener row’s sheet and the positions', () => {
  it('reads nothing until a row’s sheet opens', async () => {
    show(null)
    await act(async () => {})
    expect(book.getPositions).not.toHaveBeenCalled()
  })

  it('opens a share bought today in the product that holds it, says so, and reads it back after a Place', async () => {
    book.getPositions.mockResolvedValue({
      status: 'success',
      data: [{ symbol: 'TESTCO', exchange: 'NSE', product: 'MIS', quantity: 10 }],
    })
    show()
    const sheet = screen.getByRole('dialog', { name: 'TESTCO' })
    await waitFor(() =>
      expect(sheet).toHaveTextContent('You hold +10 (MIS): its ticket opens in MIS.')
    )
    await tap('SELL')
    expect(opened()).toEqual({
      symbol: 'TESTCO',
      exchange: 'NSE',
      action: 'SELL',
      lotSize: 1,
      tickSize: 0.05,
      product: 'MIS',
      strategy: 'Screener',
    })
    expect(book.getPositions).toHaveBeenCalledTimes(1)

    vi.useFakeTimers()
    act(() => (ticket.props.at(-1)?.onError as (m: string, o: string) => void)('No', 'refused'))
    await act(async () => vi.advanceTimersByTimeAsync(HELD_REREAD_MS + 100))
    expect(book.getPositions).toHaveBeenCalledTimes(1)
    act(() => (ticket.props.at(-1)?.onSuccess as (id: string) => void)('P1'))
    await act(async () => vi.advanceTimersByTimeAsync(HELD_REREAD_MS - 100))
    expect(book.getPositions).toHaveBeenCalledTimes(1)
    await act(async () => vi.advanceTimersByTimeAsync(200))
    expect(book.getPositions).toHaveBeenCalledTimes(2)
  })

  it('says the positions are still being read until they answer, then opens a share not held as before', async () => {
    let answer: (value: unknown) => void = () => {}
    book.getPositions.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    show()
    const sheet = screen.getByRole('dialog', { name: 'TESTCO' })
    expect(sheet).toHaveTextContent(
      'Your positions are still being read, so check the product in the ticket.'
    )
    await act(async () => answer({ status: 'success', data: [] }))
    await waitFor(() => expect(sheet).not.toHaveTextContent('Your positions'))
    await tap('BUY')
    expect(opened()).toEqual({
      symbol: 'TESTCO',
      exchange: 'NSE',
      action: 'BUY',
      lotSize: 1,
      tickSize: 0.05,
      product: 'CNC',
      strategy: 'Screener',
    })
  })

  // v0.25.0 held review F1: a sheet opened again kept the positions of its first opening, so it
  // said nothing while its own read was on its way, and SELL opened an MIS ticket for a contract
  // bought in NRML since (an MIS short beside the NRML long).
  const HELD_NRML = {
    status: 'success',
    data: [{ symbol: FUTURE, exchange: 'NFO', product: 'NRML', quantity: 65 }],
  }
  const READING = 'Your positions are still being read, so check the product in the ticket.'
  const later = () => {
    const read: { answer: (value: unknown) => void } = { answer: () => {} }
    book.getPositions.mockReturnValueOnce(
      new Promise((resolve) => {
        read.answer = resolve
      })
    )
    return read
  }

  it('opened again, says the positions are being read until that opening’s read lands', async () => {
    show('symbol', futureRow)
    const first = screen.getByRole('dialog', { name: 'NIFTY FUT' })
    await waitFor(() => expect(book.getPositions).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(first).not.toHaveTextContent('Your positions'))
    // Closed; the future is then bought in NRML elsewhere (the broker's own app).
    act(() => address.go(null))
    const read = later()
    act(() => address.go('symbol'))
    await waitFor(() => expect(book.getPositions).toHaveBeenCalledTimes(2))
    const sheet = screen.getByRole('dialog', { name: 'NIFTY FUT' })
    expect(sheet).toHaveTextContent(READING)
    expect(sheet).not.toHaveTextContent('You hold')
    await act(async () => read.answer(HELD_NRML))
    await waitFor(() =>
      expect(sheet).toHaveTextContent('You hold +65 (NRML): its ticket opens in NRML.')
    )
    expect(sheet).not.toHaveTextContent('Your positions')
    await tap('SELL', 'NIFTY FUT')
    expect(opened()).toMatchObject({ symbol: FUTURE, action: 'SELL', product: 'NRML' })
  })

  it('after a Place from its own ticket, opened again reads again and shows what is held now', async () => {
    show('symbol', futureRow)
    await waitFor(() => expect(book.getPositions).toHaveBeenCalledTimes(1))
    await tap('BUY', 'NIFTY FUT')
    expect(opened()).toMatchObject({ symbol: FUTURE, action: 'BUY', product: 'MIS' })
    // Placed (NRML picked in the ticket); the ticket closes, and the row's sheet with it. Its
    // read a moment later finds the screen's read switched off and reads nothing.
    vi.useFakeTimers()
    act(() => (ticket.props.at(-1)?.onSuccess as (id: string) => void)('P1'))
    act(() => address.go(null))
    await act(async () => vi.advanceTimersByTimeAsync(HELD_REREAD_MS + 100))
    expect(book.getPositions).toHaveBeenCalledTimes(1)
    vi.useRealTimers()
    const read = later()
    act(() => address.go('symbol'))
    await waitFor(() => expect(book.getPositions).toHaveBeenCalledTimes(2))
    const sheet = screen.getByRole('dialog', { name: 'NIFTY FUT' })
    expect(sheet).toHaveTextContent(READING)
    await act(async () => read.answer(HELD_NRML))
    await waitFor(() =>
      expect(sheet).toHaveTextContent('You hold +65 (NRML): its ticket opens in NRML.')
    )
    await tap('SELL', 'NIFTY FUT')
    expect(opened()).toMatchObject({ symbol: FUTURE, action: 'SELL', product: 'NRML' })
  })
})
