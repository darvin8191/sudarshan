/**
 * A screener row's sheet and the positions (v0.25.0): an order on something already held uses
 * its product. The positions are read while the row's sheet or its ticket is open, the sheet
 * says what is held and starts on the product that holds it, and a Place is read back.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useState } from 'react'
import { MemoryRouter } from 'react-router'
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

function Host({ start }: { start: string | null }) {
  const [sheet, setSheet] = useState<string | null>(start)
  return (
    <RowSheets
      address={{ sheet } as Address}
      row={row}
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
const show = (start: string | null = 'symbol') =>
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter>
        <Host start={start} />
      </MemoryRouter>
    </QueryClientProvider>
  )
const opened = () => {
  const { symbol, exchange, action, lotSize, tickSize, product, strategy } = ticket.props.at(
    -1
  ) as Record<string, unknown>
  return { symbol, exchange, action, lotSize, tickSize, product, strategy }
}
const tap = async (name: 'BUY' | 'SELL') => {
  const button = within(screen.getByRole('dialog', { name: 'TESTCO' })).getByRole('button', {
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
})
