/**
 * A row's sheet on a screen that reads the positions (v0.25.0): for a contract held in one
 * product the picker starts on that product, the sheet says what is held in the option chain's
 * words, and Buy and Sell open the ticket in it. A product picked on the sheet stands and the
 * line says what that does. A contract not held opens exactly as before.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
vi.mock('./api', async (original) => ({
  ...(await original<typeof import('./api')>()),
  contractOf: async () => ({ lotSize: 65, tickSize: 0.05 }),
}))
vi.mock('@/api/oi-profile', () => ({
  oiProfileApi: { getUnderlyings: async () => ({ status: 'success', underlyings: [] }) },
}))

import { type HeldBook, HeldContext, type HeldMark } from '@/sudarshan/ticket/held'
import { OPEN_GUARD } from './openGuard'
import { rowView } from './rows'
import { type OrderRequest, SymbolSheet } from './SymbolSheet'
import type { LiveRow } from './useLiveRows'

const CALL = 'TEST17NOV2625900CE'
const row = (symbol: string, exchange: string): LiveRow => ({
  item: { id: 7, symbol, exchange, position: 0 },
  key: `${exchange}:${symbol}`,
  view: rowView(undefined, undefined),
  direction: null,
  stale: false,
  tickAt: null,
})
const orders: OrderRequest[] = []

function show(book: HeldBook | null, symbol = CALL, exchange = 'NFO') {
  const sheet = (
    <SymbolSheet
      row={row(symbol, exchange)}
      listName="Core"
      apiKey="test-key"
      marketOpen
      feed={{ connected: true, fallback: false, epoch: 1 }}
      now={0}
      onClose={() => {}}
      onOrder={(order) => orders.push(order)}
      onAlert={() => {}}
    />
  )
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter>
        {book ? <HeldContext.Provider value={book}>{sheet}</HeldContext.Provider> : sheet}
      </MemoryRouter>
    </QueryClientProvider>
  )
}
const held = (list: HeldMark[], key = `NFO:${CALL}`): HeldBook => ({
  marks: new Map([[key, list]]),
  unread: false,
})
const sheet = () => screen.getByRole('dialog')
const tap = async (name: 'BUY' | 'SELL') => {
  const button = within(sheet()).getByRole('button', { name })
  await waitFor(() => expect(button).toBeEnabled())
  fireEvent.click(button)
  return orders.at(-1)
}
const pressed = () =>
  within(within(sheet()).getByRole('group', { name: 'The ticket opens with' }))
    .getAllByRole('button', { pressed: true })
    .map((button) => button.textContent)
const line = () => document.querySelector('[data-held-line]')?.textContent ?? null
/** The request a contract not held opened before this change, to the byte. */
const AS_BEFORE = (action: 'BUY' | 'SELL', symbol = CALL, exchange = 'NFO', product = 'MIS') => ({
  item: { id: 7, symbol, exchange, position: 0 },
  action,
  contract: { lotSize: 65, tickSize: 0.05 },
  product,
})

beforeEach(() => {
  orders.length = 0
  localStorage.clear()
  OPEN_GUARD.ms = 0
})

describe('a row’s sheet on a screen that reads the positions', () => {
  it('starts the picker on the held product, says so, and opens Buy and Sell in it', async () => {
    show(held([{ quantity: 65, product: 'NRML' }]))
    expect(line()).toBe('You hold CE +65 (NRML): its ticket opens in NRML.')
    expect(pressed()).toEqual(['NRMLCarry forward'])
    expect(await tap('SELL')).toEqual({ ...AS_BEFORE('SELL'), product: 'NRML' })
    expect(await tap('BUY')).toEqual({ ...AS_BEFORE('BUY'), product: 'NRML' })
    // Starting on it is not a pick: nothing is remembered for the segment.
    expect(localStorage.length).toBe(0)
  })

  it('names no side for a contract that is not an option', async () => {
    show(held([{ quantity: -130, product: 'NRML' }], 'NFO:TEST24NOV26FUT'), 'TEST24NOV26FUT')
    expect(line()).toBe('You hold −130 (NRML): its ticket opens in NRML.')
    expect(await tap('BUY')).toEqual({ ...AS_BEFORE('BUY', 'TEST24NOV26FUT'), product: 'NRML' })
  })

  it('lets a product picked on the sheet stand, and says what that opens', async () => {
    show(held([{ quantity: 65, product: 'NRML' }]))
    fireEvent.click(within(sheet()).getByRole('button', { name: /MIS/ }))
    expect(pressed()).toEqual(['MISIntraday'])
    expect(line()).toBe(
      'You hold CE +65 (NRML): you picked MIS, so its ticket opens in MIS and would open a new MIS position, not change the NRML one.'
    )
    expect(await tap('SELL')).toEqual(AS_BEFORE('SELL'))
  })

  it('opens a contract held in two products as every ticket opens, saying both', async () => {
    show(
      held([
        { quantity: 130, product: 'MIS' },
        { quantity: -65, product: 'NRML' },
      ])
    )
    expect(line()).toBe(
      'You hold CE +130 (MIS) and −65 (NRML): its ticket opens in MIS as usual, so check the product.'
    )
    expect(await tap('SELL')).toEqual(AS_BEFORE('SELL'))
  })

  it('says to check the product while the positions are unread', () => {
    show({ marks: new Map(), unread: true })
    expect(line()).toBe(
      'Your positions could not be read just now, so check the product in the ticket.'
    )
  })

  it('opens a share bought today in the product that holds it', async () => {
    show(held([{ quantity: 10, product: 'MIS' }], 'NSE:TESTCO'), 'TESTCO', 'NSE')
    expect(line()).toBe('You hold +10 (MIS): its ticket opens in MIS.')
    expect(await tap('SELL')).toEqual({ ...AS_BEFORE('SELL', 'TESTCO', 'NSE'), product: 'MIS' })
  })

  it('opens a contract not held exactly as before, with or without a provider', async () => {
    show({ marks: new Map(), unread: false })
    expect(line()).toBeNull()
    expect(pressed()).toEqual(['MISIntraday'])
    expect(await tap('SELL')).toEqual(AS_BEFORE('SELL'))
  })

  it('opens exactly as before under no provider', async () => {
    show(null)
    expect(line()).toBeNull()
    expect(await tap('BUY')).toEqual(AS_BEFORE('BUY'))
  })
})
