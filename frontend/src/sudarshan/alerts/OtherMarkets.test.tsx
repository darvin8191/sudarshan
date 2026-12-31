/**
 * Alerts on MCX and currency (M10.2, D10): found in the form's own search, where a contract reads in
 * words; until when its market trades, in the service's words, also where the page around the form
 * holds no state; a currency price in its own steps; only what does not exist there is off; and a
 * card that goes by its contract's own session. The search is the real one, over made-up rows.
 */
import { QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))

const api = vi.hoisted(() => ({ create: vi.fn(), change: vi.fn(), prefs: vi.fn(), state: vi.fn() }))
vi.mock('@/api/marketAlerts', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/marketAlerts')>()),
  marketAlertsApi: api,
}))
const search = vi.hoisted(() => vi.fn())
vi.mock('@/sudarshan/chart/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/chart/api')>()),
  searchSymbols: search,
}))

vi.setConfig({ testTimeout: 15_000 })

import type { MarketAlertsState, OtherMarket } from '@/api/marketAlerts'
import { createQueryClient } from '@/app/providers'
import { useAuthStore } from '@/stores/authStore'
import { useBrokerStore } from '@/stores/brokerStore'
import { alertRow, alertsState, WATCHING } from '@/test/marketAlerts'
import { feed } from '@/test/marketDataHarness'
import { AlertFormSheet, type AlertPrefill } from './AlertForm'
import { measure, money, segmentOpen } from './measure'
import { NOT_FOLLOWED } from './position'
import { STATE_KEY } from './stateCache'

const MCX: OtherMarket = {
  words: 'MCX trades until 23:55.',
  open: true,
  calendar: '',
  own: [
    {
      names: ['MENTHAOIL', 'CARDAMOM'],
      words: 'This contract is closed now. It opens Thu 09:00 and trades until 17:00.',
      open: false,
    },
  ],
}
const CDS: OtherMarket = {
  words: 'NSE’s currency market trades until 17:00.',
  open: true,
  calendar: 'Its own holidays are read from Upstox once an alert is set there.',
  own: [],
}
const GOLD: AlertPrefill = { symbol: 'GOLD05FEB27FUT', exchange: 'MCX', tick: 1, price: 130990 }
const DOLLAR: AlertPrefill = {
  symbol: 'USDINR27JAN27FUT',
  exchange: 'CDS',
  tick: 0.0025,
  price: 84.255,
}
const ROWS = [
  { symbol: 'GOLDM05FEB27FUT', exchange: 'MCX', name: 'GOLDM', tick_size: 1 },
  { symbol: 'GOLDM29JAN27131000CE', exchange: 'MCX', name: 'GOLDM', tick_size: 0.5 },
  { symbol: 'GOLDBEES', exchange: 'NSE', name: 'NIPPON INDIA ETF GOLD BEES', tick_size: 0.01 },
  { symbol: 'GOLDPETAL', exchange: 'NCDEX', name: 'GOLDPETAL' },
]

function renderForm(prefill: AlertPrefill | null, state: Partial<MarketAlertsState> | null) {
  const client = createQueryClient()
  if (state) client.setQueryData(STATE_KEY, alertsState(state))
  const onSaved = vi.fn()
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <AlertFormSheet prefill={prefill} onSaved={onSaved} onClose={vi.fn()} />
      </MemoryRouter>
    </QueryClientProvider>
  )
  return { onSaved, sheet: screen.getByRole('dialog', { name: 'New alert' }) }
}

const kinds = (sheet: HTMLElement) => within(sheet).getByRole('group', { name: 'Alert when' })

beforeEach(() => {
  feed.reset()
  for (const fn of [...Object.values(api), search]) fn.mockReset()
  api.prefs.mockResolvedValue({ telegram: true, app: true })
  search.mockResolvedValue(ROWS)
  useAuthStore.setState({ apiKey: 'key', sessionChecked: true, brokerSessionExpired: false })
  useBrokerStore.setState({
    capabilities: {
      broker_name: 'upstox',
      broker_type: 'IN_stock',
      supported_exchanges: ['NSE', 'NFO', 'CDS', 'MCX', 'NSE_INDEX'],
      leverage_config: false,
    },
    isLoaded: true,
  })
})

describe('finding a contract there', () => {
  it('shows each result in words, and the one picked is set like any other', async () => {
    api.create.mockResolvedValue(alertRow({ id: 91, symbol: 'GOLDM05FEB27FUT', exchange: 'MCX' }))
    const user = userEvent.setup()
    const { sheet, onSaved } = renderForm(null, { markets: { MCX, CDS } })

    await user.click(within(sheet).getByRole('button', { name: /Pick an instrument/ }))
    const found = await screen.findByRole('dialog', { name: 'Instrument' })
    expect(within(found).getByRole('button', { name: 'Commodity' })).toBeInTheDocument()
    expect(within(found).getByRole('button', { name: 'Currency' })).toBeInTheDocument()
    expect(
      within(found).getByText(
        'NSE and BSE shares, indices, futures and options, and MCX and currency contracts.'
      )
    ).toBeInTheDocument()
    await waitFor(() => expect(within(found).getByLabelText('Search symbol')).toHaveFocus())
    await user.type(within(found).getByLabelText('Search symbol'), 'GOLD')

    expect(
      await within(found).findByRole('button', { name: /^GOLDM 131000 CE ?MCX · 29 Jan 2027$/ })
    ).toBeInTheDocument()
    expect(
      within(found).getByRole('button', { name: /^GOLDBEES ?NSE · NIPPON INDIA ETF GOLD BEES$/ })
    ).toBeInTheDocument()
    expect(within(found).queryByText(/GOLDPETAL/)).toBeNull() // NCDEX: none is set there
    await user.click(within(found).getByRole('button', { name: /^GOLDM FUT ?MCX · 5 Feb 2027$/ }))

    expect(await within(sheet).findByText('GOLDM FUT')).toBeInTheDocument()
    expect(within(sheet).getByText('MCX · 5 Feb 2027')).toBeInTheDocument()
    expect(within(sheet).getByText('MCX trades until 23:55.')).toBeInTheDocument()
    await user.type(within(sheet).getByLabelText('Price level'), '131000')
    expect(within(sheet).getByText('Checks at ₹1,31,000.00')).toBeInTheDocument()
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.create.mock.calls[0][0]).toMatchObject({
      symbol: 'GOLDM05FEB27FUT',
      exchange: 'MCX',
      params: { op: 'crosses_above', level: '131000', source: 'ltp' },
    })
  })
})

describe('when it trades', () => {
  it('is asked of the service where the page around the form holds no alerts', async () => {
    api.state.mockResolvedValue(alertsState({ markets: { MCX, CDS } }))
    const { sheet } = renderForm(GOLD, null)
    expect(await within(sheet).findByText('MCX trades until 23:55.')).toBeInTheDocument()
    expect(api.state).toHaveBeenCalledTimes(1)
  })

  it('is not asked for an instrument of NSE', async () => {
    renderForm({ symbol: 'SBIN', exchange: 'NSE', tick: 0.05, price: 812.4 }, null)
    await waitFor(() => expect(api.prefs).toHaveBeenCalled())
    expect(api.state).not.toHaveBeenCalled()
  })

  it('is a contract’s own where it keeps other hours, and its price says the market is closed', () => {
    const { sheet } = renderForm(
      { ...GOLD, symbol: 'MENTHAOIL29JAN27FUT', tick: 0.1, price: 951.2 },
      { markets: { MCX } }
    )
    expect(
      within(sheet).getByText(
        'This contract is closed now. It opens Thu 09:00 and trades until 17:00.'
      )
    ).toBeInTheDocument()
    expect(within(sheet).getByText(/Market closed/)).toBeInTheDocument()
  })

  it('adds what is not known of its calendar, and nothing at all while the service has not said', () => {
    const { sheet } = renderForm(DOLLAR, { markets: { CDS } })
    expect(within(sheet).getByText(CDS.words)).toBeInTheDocument()
    expect(within(sheet).getByText(CDS.calendar)).toBeInTheDocument()
    expect(within(sheet).queryByText(/MCX trades/)).toBeNull()
  })
})

describe('what is set there', () => {
  it('a currency price in its own steps, not in paise', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm(DOLLAR, { markets: { CDS } })
    const level = within(sheet).getByLabelText('Price level')
    expect(level).toHaveAttribute('placeholder', '84.2550')

    await user.type(level, '84.256')
    expect(within(sheet).getByText('Checks at ₹84.2575 (nearest tick)')).toBeInTheDocument()
    // One step under the level is under it.
    act(() => feed.push('USDINR27JAN27FUT', 'CDS', { ltp: 84.255 }))
    expect(within(sheet).queryByText(/already at or above/)).toBeNull()
    act(() => feed.push('USDINR27JAN27FUT', 'CDS', { ltp: 84.2575 }))
    expect(
      await within(sheet).findByText(/^USDINR FUT is already at or above ₹84\.2560/)
    ).toBeInTheDocument()
    expect(within(sheet).getByText('₹84.2575')).toBeInTheDocument()
  })

  it('every kind but a position’s and the three of an index, which are not among the choices', () => {
    const { sheet } = renderForm(GOLD, { markets: { MCX } })
    const choices = within(kinds(sheet))
    for (const name of ['Price', '% move', 'Day high/low', 'VWAP', 'Time', 'Open interest']) {
      expect(choices.getByRole('button', { name })).toBeEnabled()
    }
    for (const name of ['Volume', 'Indicator', 'Previous day']) {
      expect(choices.getByRole('button', { name })).toBeEnabled()
    }
    for (const name of ['VIX rank', 'IV rank', 'Put-call ratio', 'Max pain', 'Profit or loss']) {
      expect(choices.queryByRole('button', { name })).toBeNull()
    }
    // Nor its reason, which would stand between the kinds and the first field on every form there.
    expect(within(sheet).queryByText(NOT_FOLLOWED)).toBeNull()
  })

  it('an hour of volume, which a day of NSE is too short for: going back there takes 5 minutes', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ ...GOLD, kind: 'volume' }, { markets: { MCX } })
    const hour = () => within(sheet).getByRole('button', { name: '60 min' })
    expect(hour()).toBeEnabled()
    await user.click(hour())
    expect(hour()).toHaveAttribute('aria-pressed', 'true')

    await user.click(within(sheet).getByRole('button', { name: /Change/ }))
    const found = await screen.findByRole('dialog', { name: 'Instrument' })
    await user.click(await within(found).findByRole('button', { name: /^GOLDBEES/ }))
    expect(await within(sheet).findByText('GOLDBEES')).toBeInTheDocument()
    expect(hour()).toBeDisabled()
    expect(within(sheet).getByRole('button', { name: '5 min' })).toHaveAttribute(
      'aria-pressed',
      'true'
    )
  })
})

describe('a card there', () => {
  const dollar = alertRow({
    symbol: 'USDINR27JAN27FUT',
    exchange: 'CDS',
    instrument_key: 'NCD_FO|1234',
    params: { op: 'crosses_above', level: '84.2575', source: 'ltp' },
  })

  it('counts a currency’s distance in its own steps', () => {
    expect(money(dollar, 84.255)).toBe('₹84.2550')
    expect(measure(dollar, { ltp: 84.255 }).distance).toBe('₹0.0025 below the level')
    expect(measure(dollar, { ltp: 84.2575 }).distance).toBe('at the level')
    const euro = { ...dollar, symbol: 'EURUSD27JAN27FUT' }
    expect(money(euro, 1.0845)).toBe('1.0845')
  })

  it('is open or closed by its contract’s own session, else by its segment’s', () => {
    const closed = { code: 'outside_hours', line: 'Market closed', real_time: false } as const
    const segments = { NCD_FO: closed, 'NCD_FO+cross': WATCHING }
    expect(segmentOpen(segments, dollar)).toBe(false)
    expect(segmentOpen(segments, { ...dollar, session: 'NCD_FO+cross' })).toBe(true)
    expect(segmentOpen({}, { ...dollar, session: 'NCD_FO+cross' })).toBeNull()
  })
})
