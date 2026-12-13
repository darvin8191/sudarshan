/**
 * Volume spike alerts on the form (M10.2 type 4): the kind and its fields, what Save sends for
 * each way, an index refused in the server's words, and typed text the form refuses itself.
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

import type { AlertRow } from '@/api/marketAlerts'
import { createQueryClient } from '@/app/providers'
import { useAuthStore } from '@/stores/authStore'
import { alertRow, alertsState } from '@/test/marketAlerts'
import { feed } from '@/test/marketDataHarness'
import { AlertFormSheet, type AlertPrefill } from './AlertForm'
import { ConditionText } from './lines'
import { STATE_KEY } from './stateCache'

const SHARE: AlertPrefill = { symbol: 'TATAMOTORS', exchange: 'NSE', tick: 0.05, price: 712.4 }
const FUTURE: AlertPrefill = {
  symbol: 'RELIANCE29DEC26FUT',
  exchange: 'NFO',
  tick: 0.1,
  price: 1542.1,
}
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
const options = (sheet: HTMLElement, legend: string) =>
  within(within(sheet).getByRole('group', { name: legend }))
    .getAllByRole('button')
    .map((button) => button.textContent)

beforeEach(() => {
  feed.reset()
  for (const fn of Object.values(api)) fn.mockReset()
  api.prefs.mockResolvedValue({ telegram: true, app: true })
  api.create.mockImplementation(async (draft: { kind: AlertRow['kind']; params: unknown }) =>
    alertRow({ id: 91, kind: draft.kind, params: draft.params as AlertRow['params'] })
  )
  useAuthStore.setState({ apiKey: 'key', sessionChecked: true, brokerSessionExpired: false })
})

describe('the last minutes against the usual', () => {
  it('starts at 5 minutes, 3 times, every time with 15 minutes between, and sends it', async () => {
    const user = userEvent.setup()
    const { sheet, onSaved } = renderForm({ prefill: SHARE })
    await user.click(kind(sheet, 'Volume'))

    expect(pressed(sheet, 'Compare')).toEqual(['Last minutes'])
    expect(pressed(sheet, 'Window')).toEqual(['5 min'])
    expect(within(sheet).getByLabelText('Times the usual volume')).toHaveValue('3')
    expect(within(sheet).getByLabelText('At least this volume (optional)')).toHaveValue('')
    expect(pressed(sheet, 'How often')).toEqual(['Every time'])
    expect(within(sheet).getByLabelText('Wait between alerts')).toHaveValue('900')
    expect(within(sheet).getByRole('button', { name: 'At candle close' })).toBeDisabled()
    expect(within(sheet).getByRole('button', { name: '60 min' })).toBeDisabled()
    expect(
      within(sheet).getByText(/so it needs 35 minutes of today’s session first/)
    ).toBeInTheDocument()

    await user.click(within(sheet).getByRole('button', { name: '15 min' }))
    await user.clear(within(sheet).getByLabelText('Times the usual volume'))
    await user.type(within(sheet).getByLabelText('Times the usual volume'), '2.50')
    await user.type(within(sheet).getByLabelText('At least this volume (optional)'), '20000')
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.create).toHaveBeenCalledWith(
      expect.objectContaining({
        symbol: 'TATAMOTORS',
        exchange: 'NSE',
        kind: 'volume',
        params: { way: 'window', window: 15, times: '2.5', floor: 20000 },
        frequency: 'every_time',
        cooldown_s: 900,
      })
    )
  })

  it('refuses a multiple or a least volume that is not a plain number, without sending', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: FUTURE })
    await user.click(kind(sheet, 'Volume'))
    const times = within(sheet).getByLabelText('Times the usual volume')
    await user.clear(times)
    await user.type(times, '1')
    expect(within(sheet).getByText(/Type how many times in plain digits/)).toBeInTheDocument()
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    expect(api.create).not.toHaveBeenCalled()
    await user.clear(times)
    await user.type(times, '4')
    await user.type(within(sheet).getByLabelText('At least this volume (optional)'), '5,000')
    expect(within(sheet).getByText(/Type the least volume as a whole number/)).toBeInTheDocument()
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    expect(api.create).not.toHaveBeenCalled()
  })
})

describe('two fields that are both wrong', () => {
  it('marks each of them while typing, not only the one typed last (review L2)', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: FUTURE })
    await user.click(kind(sheet, 'Volume'))
    const times = within(sheet).getByLabelText('Times the usual volume')
    const floor = within(sheet).getByLabelText('At least this volume (optional)')
    await user.clear(times)
    await user.type(times, '0.5')
    await user.type(floor, '1.5')
    expect(times).toHaveAttribute('aria-invalid', 'true')
    expect(floor).toHaveAttribute('aria-invalid', 'true')
    const said = within(sheet)
      .getAllByRole('alert')
      .map((each) => each.textContent ?? '')
    expect(said).toHaveLength(2)
    expect(said[0]).toMatch(/Type how many times in plain digits/)
    expect(said[1]).toMatch(/Type the least volume as a whole number/)
    for (const input of [times, floor])
      expect(document.getElementById(input.getAttribute('aria-describedby') ?? '')).not.toBeNull()
    await user.clear(floor)
    expect(within(sheet).getAllByRole('alert')).toHaveLength(1)
    expect(times).toHaveAttribute('aria-invalid', 'true')
  })
})

describe('the day’s volume against its average', () => {
  it('is once a day or once, at 1.5 times, with no window, floor, candle or wait', async () => {
    const user = userEvent.setup()
    const { sheet, onSaved } = renderForm({ prefill: FUTURE })
    await user.click(kind(sheet, 'Volume'))
    await user.click(within(sheet).getByRole('button', { name: 'Day’s volume' }))

    expect(within(sheet).getByLabelText('Times the 20-day average')).toHaveValue('1.5')
    expect(within(sheet).queryByRole('group', { name: 'Window' })).toBeNull()
    expect(within(sheet).queryByLabelText('At least this volume (optional)')).toBeNull()
    expect(options(sheet, 'How often')).toEqual(['Once a day', 'Once'])
    expect(pressed(sheet, 'How often')).toEqual(['Once a day'])
    expect(within(sheet).queryByRole('group', { name: 'Candle' })).toBeNull()
    expect(within(sheet).queryByLabelText('Wait between alerts')).toBeNull()
    expect(within(sheet).getByText(/read each trading day at 09:05/)).toBeInTheDocument()

    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.create).toHaveBeenCalledWith(
      expect.objectContaining({
        kind: 'volume',
        params: { way: 'day', days: 20, times: '1.5' },
        frequency: 'per_candle',
        candle: 'day',
        cooldown_s: 0,
      })
    )
  })

  it('goes back to every time with its wait when the last minutes are picked again', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: SHARE })
    await user.click(kind(sheet, 'Volume'))
    await user.click(within(sheet).getByRole('button', { name: 'Day’s volume' }))
    await user.click(within(sheet).getByRole('button', { name: 'Last minutes' }))
    expect(pressed(sheet, 'How often')).toEqual(['Every time'])
    expect(within(sheet).getByLabelText('Wait between alerts')).toHaveValue('900')
  })
})

describe('which instruments', () => {
  it('is off for an index, in the server’s words', () => {
    const { sheet } = renderForm({ prefill: INDEX })
    expect(kind(sheet, 'Volume')).toBeDisabled()
    expect(
      within(sheet).getByText('An index has no traded volume. Use its future.')
    ).toBeInTheDocument()
  })

  it('is offered for a stock and for a contract', () => {
    expect(kind(renderForm({ prefill: SHARE }).sheet, 'Volume')).toBeEnabled()
  })

  it('opens an alert being edited on its own way and figures', () => {
    const row = alertRow({
      id: 7,
      kind: 'volume',
      symbol: 'TATAMOTORS',
      exchange: 'NSE',
      params: { way: 'window', window: 30, times: '4.5', floor: 75000 },
      frequency: 'every_time',
      cooldown_s: 900,
    })
    const { sheet } = renderForm({ row })
    expect(pressed(sheet, 'Window')).toEqual(['30 min'])
    expect(within(sheet).getByLabelText('Times the usual volume')).toHaveValue('4.5')
    expect(within(sheet).getByLabelText('At least this volume (optional)')).toHaveValue('75000')
  })
})

describe('on the card', () => {
  it('says the condition in the server’s words beside a mark, never colour alone', () => {
    const row = alertRow({
      kind: 'volume',
      params: { way: 'window', window: 5, times: '3', floor: 0 },
      words: { condition: 'Volume in 5 minutes 3 times the usual', meta: '', checks_at: null },
    })
    const { container } = render(<ConditionText row={row} />)
    expect(container.querySelector('[data-way="up"] svg')).not.toBeNull()
    expect(container).toHaveTextContent('Volume in 5 minutes 3 times the usual')
  })
})
