/**
 * An alert on a position's profit or loss on the phone (M10.2, D9): the figure is the Positions
 * page's own (the alert service's vectors, run through the page's code), the form picks one of the
 * open positions and says where it stands, and the address the position's sheet opens it with.
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
const api = vi.hoisted(() => ({ create: vi.fn(), change: vi.fn(), prefs: vi.fn(), state: vi.fn() }))
vi.mock('@/api/marketAlerts', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/marketAlerts')>()),
  marketAlertsApi: api,
}))
const trading = vi.hoisted(() => ({ getPositions: vi.fn(), getMultiQuotes: vi.fn() }))
vi.mock('@/api/trading', () => ({ tradingApi: trading }))
vi.mock('@/sudarshan/books/market', () => ({
  useMarketCalendar: () => ({ isOpen: () => true, anyOpen: () => true }),
}))
vi.mock('@/sudarshan/books/useBookSync', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/books/useBookSync')>()),
  useBookSync: () => async () => undefined,
}))
const toasts = vi.hoisted(() => ({
  success: vi.fn(),
  error: vi.fn(),
  warning: vi.fn(),
  info: vi.fn(),
}))
vi.mock('@/utils/toast', () => ({ toast: toasts, showToast: toasts }))
vi.mock('@/components/trading/SymbolSearchDialog', () => ({ SymbolSearchDialog: () => null }))

vi.setConfig({ testTimeout: 15_000 })

import type { AlertRow } from '@/api/marketAlerts'
import { createQueryClient } from '@/app/providers'
import { positionPnlAt } from '@/hooks/useLivePrice'
import { useAuthStore } from '@/stores/authStore'
import { priceRow } from '@/sudarshan/books/prices'
import { alertRow, alertsState } from '@/test/marketAlerts'
import { feed } from '@/test/marketDataHarness'
import type { Position } from '@/types/trading'
import { AlertFormSheet, type AlertPrefill } from './AlertForm'
import { PositionAlertLink } from './PositionAlertLink'
import { amountOf, canWatch, POSITION, reached } from './position'
import { STATE_KEY } from './stateCache'
import { alertOverlayOf } from './useAlertOverlay'

const VECTORS = JSON.parse(
  readFileSync(
    join(process.cwd(), '..', 'sudarshan', 'alerts', 'tests', 'vectors', 'position.json'),
    'utf-8'
  )
) as {
  pnl: Array<{ name: string; row: Partial<Position>; price: number; want: number | null }>
}

const CE = 'NIFTY29DEC2626000CE'
const position = (changes: Partial<Position> = {}): Position =>
  ({
    symbol: CE,
    exchange: 'NFO',
    product: 'NRML',
    quantity: 65,
    average_price: 100,
    ltp: 100,
    pnl: 0,
    ...changes,
  }) as Position

describe('the figure, by the page’s own code', () => {
  it.each(VECTORS.pnl.map((each) => [each.name, each] as const))('%s', (_name, {
    row,
    price,
    want,
  }) => {
    const item = position(row)
    const tick = { lastUpdate: 2, updateSource: 'websocket', data: { ltp: price } } as never
    const shown = priceRow(item, { tick, bookAt: 1 }, positionPnlAt)
    expect(shown.ltp).toBe(price)
    // Null: the page's figure stands as the book gave it, and the alert is not checked.
    expect(shown.pnl).toBeCloseTo(want === null ? (item.pnl as number) : want, 2)
  })
})

describe('what is typed and what can be watched', () => {
  it.each([
    ['5,000', 5000],
    ['5000.5', 5000.5],
    [' 12 ', 12],
    ['0', null],
    ['-2000', null],
    ['5e3', null],
    ['10.005', null],
    ['1000000001', null],
    ['', null],
  ])('%s', (text, want) => expect(amountOf(text)).toBe(want))

  it('is sent as the service stores it', () => {
    expect(POSITION.params({ side: 'loss', amount: '2,000.50', product: 'MIS' })).toEqual({
      side: 'loss',
      amount: '2000.5',
      product: 'MIS',
    })
  })

  it('is open, on an exchange alerts follow, and no sale from holdings', () => {
    expect(canWatch(position())).toBe(true)
    expect(canWatch(position({ quantity: 0 }))).toBe(false)
    expect(canWatch(position({ exchange: 'MCX' }))).toBe(false)
    expect(canWatch(position({ exchange: 'NSE', product: 'CNC', quantity: -10 }))).toBe(false)
    expect(canWatch(position({ exchange: 'NSE', product: 'CNC', quantity: 10 }))).toBe(true)
  })

  it('knows when the amount is reached already', () => {
    expect(reached({ side: 'profit', amount: '500' }, 500)).toBe(true)
    expect(reached({ side: 'profit', amount: '500' }, 499.99)).toBe(false)
    expect(reached({ side: 'loss', amount: '500' }, -500)).toBe(true)
    expect(reached({ side: 'loss', amount: '500' }, 700)).toBe(false)
    expect(reached({ side: 'loss', amount: '' }, -700)).toBe(false)
  })
})

function renderForm(props: Partial<Parameters<typeof AlertFormSheet>[0]>) {
  const client = createQueryClient()
  client.setQueryData(STATE_KEY, alertsState({}))
  const onSaved = vi.fn()
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <AlertFormSheet onSaved={onSaved} onClose={vi.fn()} {...props} />
      </MemoryRouter>
    </QueryClientProvider>
  )
  return { sheet: screen.getByRole('dialog'), onSaved }
}

const button = (sheet: HTMLElement, name: string | RegExp) =>
  within(sheet).getByRole('button', { name })
const holds = (...rows: Position[]) =>
  trading.getPositions.mockResolvedValue({ status: 'success', data: rows })

const FROM_SHEET: AlertPrefill = {
  symbol: CE,
  exchange: 'NFO',
  tick: null,
  price: null,
  kind: 'position',
  product: 'NRML',
}

beforeEach(() => {
  feed.reset()
  for (const fn of [...Object.values(api), ...Object.values(trading)]) fn.mockReset()
  api.prefs.mockResolvedValue({ telegram: true, app: true })
  api.create.mockImplementation(async (draft: { kind: AlertRow['kind']; params: unknown }) =>
    alertRow({ id: 91, kind: draft.kind, params: draft.params as AlertRow['params'] })
  )
  useAuthStore.setState({ apiKey: 'key', sessionChecked: true, brokerSessionExpired: false })
})

describe('the form, opened from the position’s sheet', () => {
  it('stands on that position, says its profit now, and sends one alert', async () => {
    holds(position({ pnl: 3120, ltp: 148 }), position({ symbol: 'NIFTY29DEC2625000PE' }))
    const { sheet, onSaved } = renderForm({ prefill: FROM_SHEET })
    expect(await within(sheet).findByText(/NRML · long 65$/)).toBeInTheDocument()
    expect(within(sheet).queryByText(/25000 PE/)).toBeNull() // the other one is one tap away
    expect(within(sheet).queryByRole('button', { name: /Search|Change/ })).toBeNull()
    expect(within(sheet).getByText('Now a profit of ₹3,120.00.')).toBeInTheDocument()
    const amount = within(sheet).getByLabelText('Profit in ₹, this much or more')
    fireEvent.change(amount, { target: { value: '5,000' } })
    fireEvent.click(button(sheet, 'Save'))
    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.create).toHaveBeenCalledWith(
      expect.objectContaining({
        symbol: CE,
        exchange: 'NFO',
        kind: 'position',
        params: { side: 'profit', amount: '5000', product: 'NRML' },
        frequency: 'once',
        cooldown_s: 0,
      })
    )
  })

  it('says so when the amount is reached already, and refuses one that is no amount', async () => {
    holds(position({ pnl: -2500 }))
    const { sheet } = renderForm({ prefill: FROM_SHEET })
    await within(sheet).findByText('Now a loss of ₹2,500.00.')
    fireEvent.click(button(sheet, 'Loss'))
    const amount = within(sheet).getByLabelText('Loss in ₹, this much or more')
    fireEvent.change(amount, { target: { value: '2000' } })
    expect(
      within(sheet).getByText(
        'Now a loss of ₹2,500.00 already: the alert goes at once, or at the next trade.'
      )
    ).toBeInTheDocument()
    fireEvent.change(amount, { target: { value: '-2000' } })
    expect(within(sheet).getByRole('alert')).toHaveTextContent(
      'Enter the loss in rupees, a number above 0.'
    )
    expect(amount).toHaveAttribute('aria-invalid', 'true')
    fireEvent.click(button(sheet, 'Save'))
    expect(api.create).not.toHaveBeenCalled()
  })

  it('says of a delivery buy alone that it ends when the shares move to the holdings', () => {
    const said = (product: string) =>
      POSITION.note?.({ side: 'profit', amount: '', product }, 'day') ?? ''
    expect(said('CNC')).toMatch(
      /A delivery buy moves to your holdings by the next trading day, and the alert ends then\.$/
    )
    for (const product of ['MIS', 'NRML']) expect(said(product)).not.toMatch(/holdings/)
  })

  it('offers once and once a day, with no candle and no wait', async () => {
    holds(position())
    const { sheet } = renderForm({ prefill: FROM_SHEET })
    await within(sheet).findByText(/NRML · long 65$/)
    fireEvent.click(button(sheet, /^More choices/))
    expect(button(sheet, 'Once a day')).toBeEnabled()
    expect(within(sheet).queryByText('At candle close')).toBeNull()
    expect(within(sheet).queryByLabelText('Wait between alerts')).toBeNull()
  })
})

describe('the form, opened on the Alerts page', () => {
  it('lists the open positions to pick from, and moves with the ticks', async () => {
    holds(
      position({ pnl: 0, ltp: 100 }),
      position({ symbol: 'NIFTY29DEC2625000PE', quantity: -130, product: 'MIS', pnl: 650 }),
      position({ symbol: 'CLOSED', quantity: 0 })
    )
    const { sheet } = renderForm({})
    fireEvent.click(button(sheet, 'Profit or loss'))
    expect(await within(sheet).findByText(/NRML · long 65$/)).toBeInTheDocument()
    expect(within(sheet).queryByText('CLOSED')).toBeNull()
    expect(button(sheet, 'Save')).toBeDisabled() // none picked yet
    fireEvent.click(button(sheet, /MIS · short 130/))
    expect(within(sheet).queryByText(/NRML · long 65$/)).toBeNull()
    expect(within(sheet).getByText('Now a profit of ₹650.00.')).toBeInTheDocument()
    fireEvent.click(button(sheet, 'Pick another position'))
    fireEvent.click(button(sheet, /NRML · long 65/))
    act(() => feed.push(CE, 'NFO', { ltp: 90 }))
    expect(await within(sheet).findByText('Now a loss of ₹650.00.')).toBeInTheDocument()
  })

  it('says when there is none, and when they could not be read', async () => {
    holds()
    const { sheet } = renderForm({})
    fireEvent.click(button(sheet, 'Profit or loss'))
    expect(
      await within(sheet).findByText('You have no open position to set an alert on.')
    ).toBeInTheDocument()
  })

  it('reads again on a tap after a failure', async () => {
    trading.getPositions.mockRejectedValueOnce(new Error('down'))
    const { sheet } = renderForm({})
    fireEvent.click(button(sheet, 'Profit or loss'))
    await within(sheet).findByText('Your positions could not be read.')
    holds(position())
    fireEvent.click(button(sheet, 'Try again'))
    expect(await within(sheet).findByText(/NRML · long 65$/)).toBeInTheDocument()
  })
})

it('an edit keeps its position, and says when that is not open now', async () => {
  holds(position({ product: 'MIS' }))
  const row = alertRow({
    id: 7,
    kind: 'position',
    symbol: CE,
    exchange: 'NFO',
    params: { side: 'loss', amount: '2000', product: 'NRML', book: 'live' },
  })
  const { sheet } = renderForm({ row })
  expect(within(sheet).getByLabelText('Loss in ₹, this much or more')).toHaveValue('2000')
  expect(
    await within(sheet).findByText('Your open positions do not show this one under NRML now.')
  ).toBeInTheDocument()
})

it('the position’s sheet links to the form with that position in the address', () => {
  render(
    <MemoryRouter>
      <PositionAlertLink position={position({ symbol: 'M&M29DEC26FUT' })} />
    </MemoryRouter>
  )
  const link = screen.getByRole('link', { name: 'Alert on profit or loss' })
  const address = new URL(link.getAttribute('href') as string, 'http://x')
  expect(address.pathname).toBe('/market-alerts')
  expect(alertOverlayOf(address.searchParams)).toEqual({
    kind: 'position',
    symbol: 'M&M29DEC26FUT',
    exchange: 'NFO',
    product: 'NRML',
  })
  expect(alertOverlayOf(new URLSearchParams('sheet=position&symbol=X'))).toBeNull()
})
