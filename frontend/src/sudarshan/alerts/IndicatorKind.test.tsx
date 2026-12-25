/**
 * Indicator alerts on the form (M10.2 type 3): the kind and its fields, what Save sends for each
 * choice with its candle, typed text refused under its own field but not on the way to it, a
 * refusal of the service's, an edit, and the card.
 */
import { QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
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
vi.mock('@/components/trading/SymbolSearchDialog', () => ({ SymbolSearchDialog: () => null }))

vi.setConfig({ testTimeout: 15_000 })

import { type AlertRow, AlertsError } from '@/api/marketAlerts'
import { createQueryClient } from '@/app/providers'
import { useAuthStore } from '@/stores/authStore'
import { alertRow, alertsState } from '@/test/marketAlerts'
import { feed } from '@/test/marketDataHarness'
import { AlertFormSheet, type AlertPrefill } from './AlertForm'
import { ConditionText } from './lines'
import { measure, needsQuote } from './measure'
import { STATE_KEY } from './stateCache'

const SHARE: AlertPrefill = { symbol: 'TATAMOTORS', exchange: 'NSE', tick: 0.05, price: 712.4 }
const INDEX: AlertPrefill = { symbol: 'NIFTY', exchange: 'NSE_INDEX', tick: null, price: 25903.15 }

type FormProps = Partial<Parameters<typeof AlertFormSheet>[0]>

function renderForm(props: FormProps) {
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

const group = (sheet: HTMLElement, legend: string) =>
  within(within(sheet).getByRole('group', { name: legend }))
const press = (sheet: HTMLElement, legend: string, name: string) =>
  fireEvent.click(group(sheet, legend).getByRole('button', { name }))
const options = (sheet: HTMLElement, legend: string) =>
  group(sheet, legend)
    .getAllByRole('button')
    .map((button) => button.textContent)
const pressed = (sheet: HTMLElement, legend: string) =>
  group(sheet, legend)
    .getAllByRole('button')
    .filter((button) => button.getAttribute('aria-pressed') === 'true')
    .map((button) => button.textContent)
const save = (sheet: HTMLElement) =>
  fireEvent.click(within(sheet).getByRole('button', { name: 'Save' }))
const moreWords = (sheet: HTMLElement) => within(sheet).getByTestId('more-words').textContent
const showMore = (sheet: HTMLElement) =>
  fireEvent.click(within(sheet).getByRole('button', { name: /^More choices/ }))

beforeEach(() => {
  feed.reset()
  for (const fn of Object.values(api)) fn.mockReset()
  api.prefs.mockResolvedValue({ telegram: true, app: true })
  api.create.mockImplementation(async (draft: { kind: AlertRow['kind']; params: unknown }) =>
    alertRow({ id: 91, kind: draft.kind, params: draft.params as AlertRow['params'] })
  )
  useAuthStore.setState({ apiKey: 'key', sessionChecked: true, brokerSessionExpired: false })
})

describe('the price and an EMA', () => {
  it('starts above the EMA of 20 on 15-minute candles, at the close, and sends its candle', async () => {
    const { sheet, onSaved } = renderForm({ prefill: SHARE })
    press(sheet, 'Alert when', 'Indicator')

    expect(pressed(sheet, 'Watch')).toEqual(['Price and EMA'])
    expect(pressed(sheet, 'Price crosses the EMA')).toEqual(['Above'])
    expect(within(sheet).getByLabelText('EMA length')).toHaveValue('20')
    expect(options(sheet, 'Candle')).toEqual(['5 min', '15 min', '60 min', 'Day'])
    expect(pressed(sheet, 'Candle')).toEqual(['15 min'])
    expect(
      within(sheet).getByText(/Checked when each 15-minute candle closes, never inside it/)
    ).toBeInTheDocument()
    expect(moreWords(sheet)).toMatch(/^At 15 min candle close · ends in 60 days/)

    save(sheet)
    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.create).toHaveBeenCalledWith(
      expect.objectContaining({
        symbol: 'TATAMOTORS',
        kind: 'indicator',
        params: { what: 'price_ema', direction: 'above', length: 20 },
        frequency: 'at_close',
        candle: 15,
        cooldown_s: 0,
      })
    )
  })

  it('is offered for an index, on the day candle, and Once keeps the candle', async () => {
    const { sheet, onSaved } = renderForm({ prefill: INDEX })
    press(sheet, 'Alert when', 'Indicator')
    press(sheet, 'Price crosses the EMA', 'Either way')
    press(sheet, 'Candle', 'Day')
    expect(within(sheet).getByText(/Checked when the day’s candle closes/)).toBeInTheDocument()
    showMore(sheet)
    expect(options(sheet, 'How often')).toEqual(['At candle close', 'Once'])
    press(sheet, 'How often', 'Once')
    expect(moreWords(sheet)).toMatch(/^Once, at a day candle’s close/)
    // the candle is the kind's own field: not asked for a second time under More choices
    expect(within(sheet).getAllByRole('group', { name: 'Candle' })).toHaveLength(1)
    save(sheet)
    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.create).toHaveBeenCalledWith(
      expect.objectContaining({
        kind: 'indicator',
        params: { what: 'price_ema', direction: 'either', length: 20 },
        frequency: 'once',
        candle: 'day',
      })
    )
  })
})

describe('two EMAs, and the RSI', () => {
  it('sends both lengths of two EMAs', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: SHARE })
    press(sheet, 'Alert when', 'Indicator')
    press(sheet, 'Watch', 'Two EMAs')
    press(sheet, 'First EMA crosses the second', 'Below')
    const slow = within(sheet).getByLabelText('Second EMA (longer)')
    await user.clear(slow)
    await user.type(slow, '50')
    press(sheet, 'Candle', '60 min')
    save(sheet)
    await waitFor(() => expect(api.create).toHaveBeenCalled())
    expect(api.create.mock.calls[0][0]).toMatchObject({
      params: { what: 'ema_ema', direction: 'below', length: 9, slow: 50 },
      candle: 60,
    })
  })

  it('sends the RSI’s length and its level as the service stores it', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: SHARE })
    press(sheet, 'Alert when', 'Indicator')
    press(sheet, 'Watch', 'RSI')
    const level = within(sheet).getByLabelText('RSI level')
    await user.clear(level)
    await user.type(level, '62.50')
    expect(within(sheet).getByText(/The RSI is worked on closing prices/)).toBeInTheDocument()
    save(sheet)
    await waitFor(() => expect(api.create).toHaveBeenCalled())
    expect(api.create.mock.calls[0][0]).toMatchObject({
      params: { what: 'rsi', direction: 'above', length: 14, level: '62.5' },
    })
  })

  it('keeps what was typed for each choice', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: SHARE })
    press(sheet, 'Alert when', 'Indicator')
    const length = within(sheet).getByLabelText('EMA length')
    await user.clear(length)
    await user.type(length, '50')
    press(sheet, 'Watch', 'RSI')
    expect(within(sheet).getByLabelText('RSI length')).toHaveValue('14')
    press(sheet, 'Watch', 'Price and EMA')
    expect(within(sheet).getByLabelText('EMA length')).toHaveValue('50')
    // and after a look at another kind
    press(sheet, 'Alert when', 'Price')
    press(sheet, 'Alert when', 'Indicator')
    expect(within(sheet).getByLabelText('EMA length')).toHaveValue('50')
  })
})

describe('a figure it cannot take', () => {
  it('is refused under its own field once it is left, not on the way to it, and never sent', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: SHARE })
    press(sheet, 'Alert when', 'Indicator')
    press(sheet, 'Watch', 'RSI')
    const length = within(sheet).getByLabelText('RSI length')
    const level = within(sheet).getByLabelText('RSI level')
    await user.clear(length)
    await user.type(length, '1')
    expect(within(sheet).queryByRole('alert')).toBeNull() // on the way to 14
    await user.clear(level)
    await user.type(level, '150')
    // both are wrong now, and both say so
    const said = within(sheet)
      .getAllByRole('alert')
      .map((each) => each.textContent)
    expect(said).toEqual([
      'Pick an RSI length from 2 to 50 candles.',
      'Enter the RSI level, from 1 to 99.',
    ])
    for (const input of [length, level]) {
      expect(input).toHaveAttribute('aria-invalid', 'true')
      expect(document.getElementById(input.getAttribute('aria-describedby') ?? '')).not.toBeNull()
    }
    save(sheet)
    expect(api.create).not.toHaveBeenCalled()
    expect(within(sheet).getAllByRole('alert')).toHaveLength(2)
  })

  it('shows the service’s refusal under the field it names', async () => {
    api.create.mockRejectedValue(
      new AlertsError({
        code: 'refused',
        message: 'Pick a candle of 5, 15 or 60 minutes, or Day.',
        field: 'candle',
      })
    )
    const { sheet } = renderForm({ prefill: SHARE })
    press(sheet, 'Alert when', 'Indicator')
    save(sheet)
    const said = await within(sheet).findByRole('alert')
    expect(said).toHaveTextContent('Pick a candle of 5, 15 or 60 minutes, or Day.')
    expect(within(sheet).getByRole('group', { name: 'Candle' })).toContainElement(said)
    // its field is not one of those folded under More choices for this kind
    expect(
      within(sheet)
        .getByRole('button', { name: /^More choices/ })
        .getAttribute('aria-expanded')
    ).toBe('false')
  })
})

const ROW = alertRow({
  id: 7,
  kind: 'indicator',
  symbol: 'TATAMOTORS',
  exchange: 'NSE',
  params: { what: 'ema_ema', direction: 'below', length: 9, slow: 50 },
  frequency: 'once',
  candle_min: 60,
  cooldown_s: 0,
  words: {
    condition: 'EMA 9 crosses below EMA 50 on 60-min candles',
    meta: 'Once, at a 60-min candle’s close',
    checks_at: null,
  },
})

describe('an alert already set', () => {
  it('opens on its own choice, figures and candle, and an edit of its note sends them back', async () => {
    api.change.mockResolvedValue(ROW)
    const { sheet } = renderForm({ row: ROW })
    expect(pressed(sheet, 'Alert when')).toEqual(['Indicator'])
    expect(pressed(sheet, 'Watch')).toEqual(['Two EMAs'])
    expect(pressed(sheet, 'Candle')).toEqual(['60 min'])
    expect(within(sheet).getByLabelText('Second EMA (longer)')).toHaveValue('50')
    expect(pressed(sheet, 'How often')).toEqual(['Once'])
    fireEvent.change(within(sheet).getByLabelText('Note (optional)'), {
      target: { value: 'Trail' },
    })
    save(sheet)
    await waitFor(() => expect(api.change).toHaveBeenCalled())
    expect(api.change.mock.calls[0][1].alert).toMatchObject({
      kind: 'indicator',
      params: { what: 'ema_ema', direction: 'below', length: 9, slow: 50 },
      frequency: 'once',
      candle: 60,
      note: 'Trail',
    })
  })

  it('says its condition on the card beside its arrow, with the price and its change', () => {
    const { container } = render(<ConditionText row={ROW} />)
    expect(container.querySelector('[data-way="down"] svg')).not.toBeNull()
    expect(container).toHaveTextContent('EMA 9 crosses below EMA 50 on 60-min candles')
    expect(needsQuote(ROW)).toBe(false) // the last price alone: no fuller stream for it
    expect(measure(ROW, { ltp: 102, cp: 100 } as never)).toEqual({
      label: 'LTP',
      value: 102,
      distance: '+2.00% on the day',
    })
  })
})
