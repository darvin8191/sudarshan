/**
 * v0.26.0 (F3 of the v0.25.0 review): the ticket of a screener's row, on its dashboard and on the
 * Results tab. A laptop's Forward brought a closed one back as it was decided at its own tap,
 * whatever was bought or closed since. It opens only from a tap now.
 */
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { MemoryRouter, useLocation, useNavigate } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/sudarshan/watchlist/SymbolSheet', () => ({
  SymbolSheet: ({ row, onOrder }: { row: unknown; onOrder: (request: unknown) => void }) =>
    row ? (
      <button
        type="button"
        onClick={() =>
          onOrder({
            item: { symbol: 'INFY', exchange: 'NSE' },
            action: 'SELL',
            contract: { lotSize: 1, tickSize: 0.05 },
            product: 'MIS',
          })
        }
      >
        Sell INFY
      </button>
    ) : null,
}))
vi.mock('@/components/trading/PlaceOrderDialog', () => ({
  PlaceOrderDialog: ({ open, product }: { open: boolean; product?: string }) =>
    open ? <div role="dialog">Order ticket {product}</div> : null,
}))
vi.mock('@/sudarshan/alerts/AlertForm', () => ({
  AlertFormSheet: () => null,
  toastAlertSet: () => {},
}))
vi.mock('@/sudarshan/ticket/useHeldTickets', () => ({
  useHeldTickets: () => ({
    book: null,
    marks: new Map(),
    rows: null,
    failed: false,
    refresh: async () => {},
    ticket: {},
  }),
}))
vi.mock('@/sudarshan/access', () => ({ usePriceAccess: () => ({ apiKey: 'test-key' }) }))
vi.mock('@/sudarshan/dashboard/MarketCalendar', async (original) => ({
  ...(await original<typeof import('@/sudarshan/dashboard/MarketCalendar')>()),
  MarketCalendarSource: () => null,
}))
vi.mock('./Results', () => ({
  Results: ({
    openKey,
    children,
  }: {
    openKey: string | null
    children: (shown: { row: unknown; feed: null; now: number }) => ReactNode
  }) => children({ row: openKey ? { item: { exchange: 'NSE' } } : null, feed: null, now: 0 }),
}))

import { ResultsPanel } from './ResultsPanel'
import { RowSheets } from './RowSheets'
import { useScreenerAddress } from './useScreenerAddress'

let go: (by: number) => void = () => {}
function Page({ of }: { of: 'dashboard' | 'results' }) {
  const { address, openSheet, closeSheet } = useScreenerAddress()
  const navigate = useNavigate()
  const { search } = useLocation()
  go = (by) => act(() => navigate(by))
  const row = address.sheet === 'symbol' ? { item: { exchange: 'NSE' } } : null
  return (
    <>
      <output aria-label="Address">{search}</output>
      <button type="button" onClick={() => openSheet('symbol', { k: 'NSE:INFY' })}>
        INFY
      </button>
      {of === 'dashboard' ? (
        <RowSheets
          address={address}
          row={row as never}
          listName="Mine"
          apiKey="test-key"
          isOpen={() => true}
          feed={null as never}
          now={0}
          openSheet={openSheet}
          closeSheet={closeSheet}
        />
      ) : (
        <ResultsPanel
          screen={{ spec: { name: 'Mine' } } as never}
          address={address}
          hearing={null as never}
          openSheet={openSheet}
          closeSheet={closeSheet}
        />
      )}
    </>
  )
}

afterEach(cleanup)

describe.each(['dashboard', 'results'] as const)('a row’s ticket on the screener’s %s', (of) => {
  it('is not brought back by Forward; the row’s own sheet is a tap away as before', () => {
    render(
      <MemoryRouter initialEntries={['/screener?screen=3']}>
        <Page of={of} />
      </MemoryRouter>
    )
    const tap = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
    tap('INFY')
    tap('Sell INFY')
    expect(screen.getByRole('dialog')).toHaveTextContent('Order ticket MIS')
    go(-1)
    expect(screen.queryByRole('dialog')).toBeNull()
    go(1)
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByLabelText('Address')).toHaveTextContent('?screen=3')
    go(1)
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByLabelText('Address').textContent).toBe('?screen=3')
    tap('INFY')
    tap('Sell INFY')
    expect(screen.getByRole('dialog')).toHaveTextContent('Order ticket MIS')
  })
})
