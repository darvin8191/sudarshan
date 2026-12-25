/**
 * Open interest, IV and delta alerts on the form (M10.2 types 5 to 7): each kind's fields and
 * what Save sends, the kinds a share, an index or a future cannot have (off, with the reason),
 * the IV kind greyed with the server's reason until the feed's IV unit is set, a typed level read
 * back as the service stores it, and the figure the card shows from the page's own ticks.
 */
import { QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createElement } from 'react'
import { MemoryRouter } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))

const api = vi.hoisted(() => ({ create: vi.fn(), change: vi.fn(), prefs: vi.fn(), state: vi.fn() }))
vi.mock('@/api/marketAlerts', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/marketAlerts')>()),
  marketAlertsApi: api,
}))
const toasts = vi.hoisted(() => ({
  success: vi.fn(),
  error: vi.fn(),
  warning: vi.fn(),
  info: vi.fn(),
}))
vi.mock('@/utils/toast', () => ({ toast: toasts, showToast: toasts }))
vi.mock('@/components/trading/SymbolSearchDialog', () => ({
  SymbolSearchDialog: (props: { open: boolean; onPick: (row: Record<string, unknown>) => void }) =>
    props.open
      ? createElement(
          'button',
          {
            type: 'button',
            onClick: () => props.onPick({ symbol: 'SBIN', exchange: 'NSE', tick_size: 0.05 }),
          },
          'SBIN on NSE'
        )
      : null,
}))

vi.setConfig({ testTimeout: 15_000 })

import { type AlertRow, AlertsError, type MarketAlertsState } from '@/api/marketAlerts'
import { createQueryClient } from '@/app/providers'
import { useAuthStore } from '@/stores/authStore'
import { alertRow, alertsState } from '@/test/marketAlerts'
import { feed } from '@/test/marketDataHarness'
import { AlertFormSheet, type AlertPrefill } from './AlertForm'
import { figureNow, oiText } from './figures'
import { ConditionText } from './lines'
import { measure } from './measure'
import { STATE_KEY } from './stateCache'

const CALL: AlertPrefill = {
  symbol: 'NIFTY15DEC2626000CE',
  exchange: 'NFO',
  tick: 0.05,
  price: 112.4,
}
const FUTURE: AlertPrefill = {
  symbol: 'RELIANCE29DEC26FUT',
  exchange: 'NFO',
  tick: 0.1,
  price: 1542.1,
}
const SHARE: AlertPrefill = { symbol: 'SBIN', exchange: 'NSE', tick: 0.05, price: 99.95 }
const INDEX: AlertPrefill = { symbol: 'NIFTY', exchange: 'NSE_INDEX', tick: null, price: 25903.15 }
const IV_WAITS =
  'IV alerts wait for one check of Upstox’s IV figures on a trading day. Price, OI and delta alerts work now.'
const READY = { ready: true, reason: '', unit: 'percent' as const }

type FormProps = Partial<Parameters<typeof AlertFormSheet>[0]>

function renderForm(props: FormProps, state: Partial<MarketAlertsState> = { iv: READY }) {
  const client = createQueryClient()
  client.setQueryData(STATE_KEY, alertsState(state))
  const onSaved = vi.fn()
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <AlertFormSheet onSaved={onSaved} onClose={vi.fn()} {...props} />
      </MemoryRouter>
    </QueryClientProvider>
  )
  const sheet = screen.getByRole('dialog')
  // N16.3: How often, Wait, Ends, Send to and Note fold under "More choices": shown here.
  const more = within(sheet).getByRole('button', { name: /^More choices/ })
  if (more.getAttribute('aria-expanded') !== 'true') fireEvent.click(more)
  return { sheet, onSaved }
}

const kind = (sheet: HTMLElement, name: string) =>
  within(within(sheet).getByRole('group', { name: 'Alert when' })).getByRole('button', { name })
const pressed = (sheet: HTMLElement, legend: string) =>
  within(within(sheet).getByRole('group', { name: legend }))
    .getAllByRole('button')
    .filter((button) => button.getAttribute('aria-pressed') === 'true')
    .map((button) => button.textContent)

beforeEach(() => {
  feed.reset()
  for (const fn of Object.values(api)) fn.mockReset()
  api.prefs.mockResolvedValue({ telegram: true, app: true })
  api.create.mockImplementation(async (draft: { kind: AlertRow['kind']; params: unknown }) =>
    alertRow({ id: 90, kind: draft.kind, params: draft.params as AlertRow['params'] })
  )
  useAuthStore.setState({ apiKey: 'key', sessionChecked: true, brokerSessionExpired: false })
})

describe('open interest', () => {
  it('opens from an option leg on OI change, 10% up, once a day, and sends it', async () => {
    const user = userEvent.setup()
    const { sheet, onSaved } = renderForm({ prefill: { ...CALL, kind: 'oi' } })

    expect(pressed(sheet, 'Alert when')).toEqual(['Open interest'])
    expect(pressed(sheet, 'Watch')).toEqual(['OI change'])
    expect(pressed(sheet, 'Way')).toEqual(['Up'])
    expect(within(sheet).getByLabelText('Open interest change, in %')).toHaveValue('10')
    expect(pressed(sheet, 'How often')).toEqual(['Once per candle'])
    expect(pressed(sheet, 'Candle')).toEqual(['Day'])
    expect(within(sheet).getByRole('button', { name: 'At candle close' })).toBeDisabled()
    expect(
      within(sheet).getByText(
        'Today this counts from the open interest at the moment you set it. From the next session it counts from the last figure of the session before.'
      )
    ).toBeInTheDocument()

    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.create.mock.calls[0][0]).toMatchObject({
      symbol: 'NIFTY15DEC2626000CE',
      exchange: 'NFO',
      kind: 'oi',
      params: { what: 'change', direction: 'up', percent: '10' },
      frequency: 'per_candle',
      candle: 'day',
    })
  })

  it('starts a future at 5%, and a build-up says what it means and sends no way of its own', async () => {
    const user = userEvent.setup()
    const { sheet, onSaved } = renderForm({ prefill: FUTURE })

    await user.click(kind(sheet, 'Open interest'))
    expect(within(sheet).getByLabelText('Open interest change, in %')).toHaveValue('5')
    await user.click(within(sheet).getByRole('button', { name: 'Short covering' }))
    expect(within(sheet).queryByRole('group', { name: 'Way' })).toBeNull()
    expect(
      within(sheet).getByText('Price above the previous close and open interest down by:')
    ).toBeInTheDocument()
    const percent = within(sheet).getByLabelText('Open interest change, in %')
    await user.clear(percent)
    await user.type(percent, '2.50')
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.create.mock.calls[0][0].params).toEqual({ what: 'short_covering', percent: '2.5' })
  })

  it('refuses a percent that is not plain digits, in the form’s own words, before any send', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: { ...CALL, kind: 'oi' } })

    const percent = within(sheet).getByLabelText('Open interest change, in %')
    await user.clear(percent)
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    expect(api.create).not.toHaveBeenCalled()
    expect(within(sheet).getByRole('alert')).toHaveTextContent('Type the change in plain digits')
    expect(percent).toHaveAttribute('aria-invalid', 'true')
  })
})

describe('IV and delta', () => {
  it('reads an IV level back with one decimal and sends it as the service stores it', async () => {
    const user = userEvent.setup()
    const { sheet, onSaved } = renderForm({ prefill: CALL })

    await user.click(kind(sheet, 'IV'))
    expect(pressed(sheet, 'How often')).toEqual(['Once'])
    await user.type(within(sheet).getByLabelText('IV level, in %'), '18.55')
    expect(within(sheet).getByText('Checks at 18.6%')).toBeInTheDocument()
    await user.selectOptions(within(sheet).getByLabelText('Check'), 'at_or_above')
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.create.mock.calls[0][0]).toMatchObject({
      kind: 'iv',
      params: { op: 'at_or_above', level: '18.6' },
      frequency: 'once',
    })
  })

  it('takes a delta without its sign and says so', async () => {
    const user = userEvent.setup()
    const { sheet, onSaved } = renderForm({ prefill: CALL })

    await user.click(kind(sheet, 'Delta'))
    const level = within(sheet).getByLabelText('Delta level, without its sign')
    await user.type(level, '-0.3')
    expect(within(sheet).getByRole('alert')).toHaveTextContent(
      'Type the delta without its sign, from 0.05 to 0.95, like 0.30.'
    )
    // Review L1: 1.5 was read back as "Checks at 1.50" above "From 0.05 to 0.95".
    for (const outside of ['1.5', '0.04', '0.96', '0']) {
      await user.clear(level)
      await user.type(level, outside)
      expect(within(sheet).getByRole('alert')).toHaveTextContent(
        'Type the delta without its sign, from 0.05 to 0.95, like 0.30.'
      )
      expect(level).toHaveAttribute('aria-invalid', 'true')
      expect(within(sheet).queryByText(/^Checks at/)).toBeNull()
    }
    await user.clear(level)
    await user.type(level, '0.3')
    expect(within(sheet).queryByRole('alert')).toBeNull()
    expect(within(sheet).getByText('Checks at 0.30')).toBeInTheDocument()
    expect(within(sheet).getByText('From 0.05 to 0.95. A put’s -0.30 is typed 0.30.')).toBeVisible()
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.create.mock.calls[0][0].params).toEqual({
      greek: 'delta',
      op: 'crosses_above',
      level: '0.30',
    })
  })

  it('greys the IV kind with the server’s reason until the feed’s IV unit is set', () => {
    const { sheet } = renderForm(
      { prefill: CALL },
      { iv: { ready: false, reason: IV_WAITS, unit: null } }
    )

    expect(kind(sheet, 'IV')).toBeDisabled()
    expect(within(sheet).getByText(IV_WAITS)).toBeInTheDocument()
    expect(kind(sheet, 'Delta')).toBeEnabled()
    expect(kind(sheet, 'Open interest')).toBeEnabled()
  })

  it('keeps saying why IV is off once another kind is picked', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm(
      { prefill: CALL },
      { iv: { ready: false, reason: IV_WAITS, unit: null } }
    )

    await user.click(kind(sheet, 'Open interest'))
    expect(kind(sheet, 'IV')).toBeDisabled()
    expect(within(sheet).getByText(IV_WAITS)).toBeInTheDocument()
  })

  it('greys the IV kind before any instrument is picked too', () => {
    const { sheet } = renderForm({}, { iv: { ready: false, reason: IV_WAITS, unit: null } })

    expect(kind(sheet, 'IV')).toBeDisabled()
    expect(within(sheet).getByText(IV_WAITS)).toBeInTheDocument()
    expect(kind(sheet, 'Delta')).toBeEnabled()
  })

  it('shows the server’s refusal under the level', async () => {
    api.create.mockRejectedValue(
      new AlertsError({
        code: 'invalid',
        field: 'level',
        message: 'Enter the IV level, from 1 to 300.',
      })
    )
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: CALL })

    await user.click(kind(sheet, 'IV'))
    await user.type(within(sheet).getByLabelText('IV level, in %'), '400')
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    expect(await within(sheet).findByRole('alert')).toHaveTextContent(
      'Enter the IV level, from 1 to 300.'
    )
  })
})

describe('which instruments have which figure', () => {
  it.each([
    ['a share', SHARE],
    ['an index', INDEX],
  ])('%s has none of the three, each off with its reason', (_name, prefill) => {
    const { sheet } = renderForm({ prefill })

    for (const name of ['Open interest', 'IV', 'Delta']) expect(kind(sheet, name)).toBeDisabled()
    expect(
      within(sheet).getByText('Open interest exists on futures and options. Pick a contract.')
    ).toBeInTheDocument()
    expect(
      within(sheet).getByText('IV and delta are an option’s. Pick a call or a put.')
    ).toBeInTheDocument()
  })

  it('a future has open interest but no IV or delta', () => {
    const { sheet } = renderForm({ prefill: FUTURE })

    expect(kind(sheet, 'Open interest')).toBeEnabled()
    expect(kind(sheet, 'IV')).toBeDisabled()
    expect(kind(sheet, 'Delta')).toBeDisabled()
  })

  it('goes back to Price when a share is picked after an option’s open interest', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: { ...CALL, kind: 'oi' } })

    await user.click(within(sheet).getByRole('button', { name: /Change/ }))
    await user.click(await screen.findByRole('button', { name: 'SBIN on NSE' }))
    await waitFor(() => expect(pressed(sheet, 'Alert when')).toEqual(['Price']))
    expect(kind(sheet, 'Open interest')).toBeDisabled()
  })

  it('says where screener hits are set, on a new alert only', () => {
    const { sheet } = renderForm({ prefill: SHARE })
    expect(
      within(sheet).getByText('Screener hits are set on each screen: open the screen, then Alerts.')
    ).toBeInTheDocument()
  })
})

describe('an edit', () => {
  it('opens on a build-up alert’s own settings', () => {
    const row = alertRow({
      kind: 'oi',
      symbol: 'RELIANCE29DEC26FUT',
      exchange: 'NFO',
      params: { what: 'long_buildup', direction: 'up', percent: '5' },
      frequency: 'per_candle',
      candle_min: 0,
    })
    const { sheet } = renderForm({ row })

    expect(pressed(sheet, 'Alert when')).toEqual(['Open interest'])
    expect(pressed(sheet, 'Watch')).toEqual(['Long build-up'])
    expect(within(sheet).getByLabelText('Open interest change, in %')).toHaveValue('5')
    expect(
      within(sheet).queryByText(
        'Screener hits are set on each screen: open the screen, then Alerts.'
      )
    ).toBeNull()
  })

  it('opens on a delta alert’s check and level', () => {
    const row = alertRow({
      kind: 'greek',
      symbol: 'NIFTY15DEC2626000PE',
      exchange: 'NFO',
      params: { greek: 'delta', op: 'at_or_above', level: '0.30' },
      frequency: 'once',
    })
    const { sheet } = renderForm({ row })

    expect(within(sheet).getByLabelText('Check')).toHaveValue('at_or_above')
    expect(within(sheet).getByLabelText('Delta level, without its sign')).toHaveValue('0.30')
  })
})

describe('the figure on the card', () => {
  const option = (kindOf: AlertRow['kind'], params: AlertRow['params']) =>
    alertRow({ kind: kindOf, symbol: 'NIFTY15DEC2626000PE', exchange: 'NFO', params })

  it('stands beside the price, in the unit the server names, with words while none has come', () => {
    const oi = option('oi', { what: 'change', direction: 'up', percent: '10' })
    expect(measure(oi, { ltp: 98.15, oi: 1_420_000 })).toEqual({
      label: 'LTP',
      value: 98.15,
      distance: 'OI 14.2L',
    })
    expect(measure(oi, { ltp: 98.15 }).distance).toBe('OI \u2014 not received yet')
    const iv = option('iv', { op: 'crosses_above', level: '18.5' })
    expect(measure(iv, { ltp: 98.15, iv: 0.186 }, 'fraction').distance).toBe('IV 18.6%')
    expect(measure(iv, { ltp: 98.15, iv: 18.6 }, 'percent').distance).toBe('IV 18.6%')
    // No unit from the server: the page never guesses one.
    expect(measure(iv, { ltp: 98.15, iv: 18.6 }, null).distance).toBe(
      'IV \u2014 its unit is not set on the server'
    )
    expect(measure(iv, { ltp: 98.15 }, 'percent').distance).toBe('IV \u2014 not received yet')
    const delta = option('greek', { greek: 'delta', op: 'crosses_above', level: '0.30' })
    const greeks = { delta: -0.3094, gamma: null, theta: null, vega: null, rho: null }
    expect(measure(delta, { ltp: 98.15, greeks }).distance).toBe('Delta 0.31')
    expect(measure(delta, { ltp: 98.15 }).distance).toBe('Delta \u2014 not received yet')
  })

  it('writes open interest as the alert’s messages do', () => {
    expect([85_300, 100_000, 1_290_000, 34_200_000].map(oiText)).toEqual([
      '85,300',
      '1L',
      '12.9L',
      '3.42Cr',
    ])
    expect(figureNow('oi', { oi: 0 }, null)).toBe('OI \u2014 not received yet')
  })

  it('says a condition’s way with an arrow and words, never by colour alone', () => {
    const row = option('oi', { what: 'short_covering', direction: 'down', percent: '5' })
    row.words = { ...row.words, condition: 'Short covering with open interest down 5% or more' }
    render(<ConditionText row={row} />)
    expect(
      screen.getByText('Short covering with open interest down 5% or more')
    ).toBeInTheDocument()
  })
})
