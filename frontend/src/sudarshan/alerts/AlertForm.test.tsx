/**
 * The alert form (M10.3): a new alert opens on the contract's defaults with its level empty and the
 * snapped live price as its hint, each kind brings its own defaults, choices that make no sense for an index
 * are off with the reason, the level is read back as the engine reads it, a crossing that would
 * wait says so, an edit opens on the alert's own settings and sends them all back (its end only
 * when changed, its version as it opened), Save sends once, and a refusal marks its field in the
 * server's words. The instrument search is a stand-in; its real dialog is /trading's.
 */
import { QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createElement } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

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
          'section',
          { 'aria-label': 'Instrument search' },
          createElement(
            'button',
            {
              type: 'button',
              onClick: () => props.onPick({ symbol: 'SBIN', exchange: 'NSE', tick_size: 0.05 }),
            },
            'SBIN on NSE'
          ),
          createElement(
            'button',
            {
              type: 'button',
              onClick: () =>
                props.onPick({ symbol: 'GOLDM05FEB27FUT', exchange: 'MCX', tick_size: 1 }),
            },
            'GOLDM on MCX'
          ),
          createElement(
            'button',
            {
              type: 'button',
              onClick: () => props.onPick({ symbol: 'JEERAUNJHA', exchange: 'NCDEX' }),
            },
            'JEERA on NCDEX'
          ),
          createElement(
            'button',
            {
              type: 'button',
              onClick: () => props.onPick({ symbol: 'NIFTY', exchange: 'NSE_INDEX' }),
            },
            'NIFTY on NSE_INDEX'
          )
        )
      : null,
}))

vi.setConfig({ testTimeout: 15_000 })

import { type AlertRow, AlertsError } from '@/api/marketAlerts'
import { createQueryClient } from '@/app/providers'
import { useAuthStore } from '@/stores/authStore'
import { alertRow, alertsState, NOW } from '@/test/marketAlerts'
import { feed } from '@/test/marketDataHarness'
import { AlertFormSheet, type AlertPrefill } from './AlertForm'
import { NO_ANSWER_HOLD_MS } from './actions'
import { STATE_KEY } from './stateCache'

const NIFTY: AlertPrefill = {
  symbol: 'NIFTY',
  exchange: 'NSE_INDEX',
  tick: null,
  price: 25903.149999999998,
}
const SBIN: AlertPrefill = { symbol: 'SBIN', exchange: 'NSE', tick: 0.05, price: 99.95 }

type FormProps = Partial<Parameters<typeof AlertFormSheet>[0]>

/** The form as a host draws it; `cached` false for one away from the Alerts page (no /state). */
function renderForm(props: FormProps = {}, cached = true) {
  const client = createQueryClient()
  if (cached) client.setQueryData(STATE_KEY, alertsState())
  const onSaved = vi.fn()
  const onClose = vi.fn()
  const tree = (given: FormProps) => (
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <AlertFormSheet onSaved={onSaved} onClose={onClose} {...given} />
      </MemoryRouter>
    </QueryClientProvider>
  )
  const view = render(tree(props))
  return {
    client,
    onSaved,
    onClose,
    sheet: screen.getByRole('dialog'),
    /** The host drawing the form again, with what it has now. */
    rerender: (next: FormProps) => view.rerender(tree({ ...props, ...next })),
  }
}

const pressed = (sheet: HTMLElement, legend: string) =>
  within(within(sheet).getByRole('group', { name: legend }))
    .getAllByRole('button')
    .filter((button) => button.getAttribute('aria-pressed') === 'true')
    .map((button) => button.textContent)

/** N16.3: How often, Wait, Ends, Send to and Note fold under "More choices" for a new alert. */
const more = (sheet: HTMLElement) => {
  const row = within(sheet).getByRole('button', { name: /^More choices/ })
  if (row.getAttribute('aria-expanded') !== 'true') fireEvent.click(row)
}

beforeEach(() => {
  feed.reset()
  for (const fn of Object.values(api)) fn.mockReset()
  api.prefs.mockResolvedValue({ telegram: true, app: true })
  for (const fn of Object.values(toasts)) fn.mockReset()
  useAuthStore.setState({ apiKey: 'key', sessionChecked: true, brokerSessionExpired: false })
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const unanswered = () =>
  new AlertsError({ code: 'unanswered', message: 'No answer came from OpenAlgo.', field: null })

describe('a new alert', () => {
  it('opens on the contract’s defaults, its level empty with the price snapped to the paisa as its hint', async () => {
    const { sheet } = renderForm({ prefill: NIFTY })
    more(sheet)

    expect(within(sheet).getByRole('heading', { name: 'New alert' })).toBeInTheDocument()
    // Decision O12, from a symbol as from the Alerts page: nothing typed for him.
    expect(within(sheet).getByLabelText('Price level')).toHaveValue('')
    expect(within(sheet).getByLabelText('Price level')).toHaveAttribute('placeholder', '25903.15')
    expect(pressed(sheet, 'Alert when')).toEqual(['Price'])
    expect(within(sheet).getByLabelText('Check')).toHaveValue('crosses_above')
    expect(pressed(sheet, 'How often')).toEqual(['Once'])
    expect(within(sheet).getByLabelText('Wait between alerts')).toHaveValue('0')
    expect(pressed(sheet, 'Ends')).toEqual(['In 60 days'])
    expect(await within(sheet).findByText('As in your alert settings.')).toBeInTheDocument()
  })

  it('reads where alerts go from the server, and takes no tap on Send to before it answers', async () => {
    let answer: (prefs: { telegram: boolean; app: boolean }) => void = () => {}
    api.prefs.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    const { sheet } = renderForm({ prefill: SBIN }, false)
    more(sheet)

    expect(within(sheet).getByText('Reading your alert settings')).toBeInTheDocument()
    expect(within(sheet).queryByRole('switch')).toBeNull()
    expect(within(sheet).queryByText('As in your alert settings.')).toBeNull()

    answer({ telegram: false, app: true })
    expect(await within(sheet).findByText('As in your alert settings.')).toBeInTheDocument()
    expect(within(sheet).getByRole('switch', { name: 'Telegram' })).not.toBeChecked()
    expect(within(sheet).getByRole('switch', { name: 'App' })).toBeChecked()
    expect(within(sheet).getByRole('switch', { name: 'App' })).toBeEnabled()
    expect(api.prefs).toHaveBeenCalledTimes(1)
  })

  it('shows the settings /state holds while it reads them, without taking a tap', async () => {
    let answer: (prefs: { telegram: boolean; app: boolean }) => void = () => {}
    api.prefs.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    const { sheet } = renderForm({ prefill: SBIN })
    more(sheet)

    expect(within(sheet).getByRole('switch', { name: 'Telegram' })).toBeDisabled()
    expect(within(sheet).getByText('Reading your alert settings')).toBeInTheDocument()
    answer({ telegram: true, app: true })
    await waitFor(() =>
      expect(within(sheet).getByRole('switch', { name: 'Telegram' })).toBeEnabled()
    )
  })

  it('says the settings could not be read, in the server’s words, and still saves', async () => {
    const sentence =
      'The alert service is not answering. Your alerts are kept; checking resumes when it is back.'
    api.prefs.mockRejectedValue(
      new AlertsError({ code: 'not_answering', message: sentence, field: null })
    )
    const { sheet } = renderForm({ prefill: SBIN }, false)
    more(sheet)

    expect(
      await within(sheet).findByText(`${sentence} This alert follows your alert settings.`)
    ).toBeInTheDocument()
    expect(within(sheet).queryByRole('switch')).toBeNull()
    expect(within(sheet).getByRole('button', { name: 'Save' })).toBeEnabled()
  })

  it('runs a derivative to its expiry unless told otherwise', () => {
    const { sheet } = renderForm({
      prefill: { symbol: 'NIFTY25NOV26FUT', exchange: 'NFO', tick: 0.1, price: 26010.1 },
    })
    more(sheet)
    expect(pressed(sheet, 'Ends')).toEqual(['At expiry'])
  })

  it('reads the level back as the engine will, and warns when a crossing would wait', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: NIFTY })

    await user.clear(within(sheet).getByLabelText('Price level'))
    await user.type(within(sheet).getByLabelText('Price level'), '25900')
    expect(within(sheet).getByText('Checks at 25,900.00')).toBeInTheDocument()
    expect(
      within(sheet).getByText(
        "NIFTY is already at or above 25,900.00. 'Crosses above' waits for it to fall below and come back; 'Is at or above' fires at once."
      )
    ).toBeInTheDocument()

    await user.selectOptions(within(sheet).getByLabelText('Check'), 'at_or_above')
    expect(
      within(sheet).getByText('NIFTY is at or above 25,900.00 now, so this fires at once.')
    ).toBeInTheDocument()
  })

  it('refuses a level or a move typed as anything but plain digits, in its own words', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: SBIN })
    const level = within(sheet).getByLabelText('Price level')
    const sentence =
      "Type the level in plain digits, with one '.' before any decimals, like 25900 or 100.05."

    for (const text of ['1e3', '१०००', '1_000']) {
      await user.clear(level)
      await user.type(level, text)
      expect(level).toHaveAttribute('aria-invalid', 'true')
      expect(within(sheet).getByRole('alert')).toHaveTextContent(sentence)
      expect(within(sheet).queryByText(/Checks at/)).toBeNull()
      await user.click(within(sheet).getByRole('button', { name: 'Save' }))
      expect(api.create).not.toHaveBeenCalled()
    }

    await user.clear(level)
    await user.type(level, '1,000')
    expect(level).not.toHaveAttribute('aria-invalid')
    expect(within(sheet).getByText('Checks at ₹1,000.00')).toBeInTheDocument()

    await user.click(within(sheet).getByRole('button', { name: '% move' }))
    await user.type(within(sheet).getByLabelText('Move, in %'), '2e1')
    expect(within(sheet).getByRole('alert')).toHaveTextContent(
      "Type the move in plain digits, with one '.' before any decimals, like 2 or 1.5."
    )
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    expect(api.create).not.toHaveBeenCalled()
  })

  it('refuses an edit whose stored level is not plain digits until it is typed again', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({
      row: alertRow({ params: { op: 'crosses_above', level: '1E+3', source: 'ltp' } }),
    })

    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    expect(api.change).not.toHaveBeenCalled()
    expect(within(sheet).getByLabelText('Price level')).toHaveAttribute('aria-invalid', 'true')
  })

  it('says where a level off the tick is met', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: SBIN })

    await user.clear(within(sheet).getByLabelText('Price level'))
    await user.type(within(sheet).getByLabelText('Price level'), '100.03')
    expect(within(sheet).getByText('Checks at ₹100.05 (nearest tick)')).toBeInTheDocument()
  })

  it('gives each kind its own defaults', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: SBIN })
    more(sheet)

    await user.click(within(sheet).getByRole('button', { name: '% move' }))
    expect(pressed(sheet, 'How often')).toEqual(['Once per candle'])
    expect(pressed(sheet, 'Candle')).toEqual(['Day'])
    expect(pressed(sheet, 'From')).toEqual(['Previous close'])

    await user.click(within(sheet).getByRole('button', { name: 'Day high/low' }))
    expect(pressed(sheet, 'How often')).toEqual(['Once per candle'])
    expect(within(sheet).getByLabelText('From')).toHaveValue('09:30')
    expect(within(sheet).getByRole('button', { name: 'At candle close' })).toBeDisabled()

    await user.click(within(sheet).getByRole('button', { name: 'VWAP' }))
    expect(pressed(sheet, 'How often')).toEqual(['Every time'])
    expect(within(sheet).getByLabelText('Wait between alerts')).toHaveValue('900')
    expect(within(sheet).getByRole('button', { name: 'Volume' })).toBeEnabled()
  })

  it('turns off what an index cannot have, and says why', () => {
    const { sheet } = renderForm({ prefill: NIFTY })

    expect(within(sheet).getByRole('button', { name: 'VWAP' })).toBeDisabled()
    expect(
      within(sheet).getByText('An index has no traded volume, so it has no VWAP. Use its future.')
    ).toBeInTheDocument()
    expect(within(sheet).getByRole('button', { name: 'Bid' })).toBeDisabled()
    expect(within(sheet).getByRole('button', { name: 'Ask' })).toBeDisabled()
    expect(
      within(sheet).getByText('An index has no bid or ask. Watch its last price instead.')
    ).toBeInTheDocument()
  })

  it('puts the watch back on the last price when an index is picked after the bid', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: SBIN })

    await user.click(within(sheet).getByRole('button', { name: 'Bid' }))
    expect(pressed(sheet, 'Watch')).toEqual(['Bid'])
    await user.click(within(sheet).getByRole('button', { name: /Change/ }))
    await user.click(screen.getByRole('button', { name: 'NIFTY on NSE_INDEX' }))

    expect(pressed(sheet, 'Watch')).toEqual(['Last price'])
  })

  it('offers no "At candle close" on the bid or the ask, and says why', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: SBIN })
    more(sheet)
    expect(within(sheet).getByRole('button', { name: 'At candle close' })).toBeEnabled()

    await user.click(within(sheet).getByRole('button', { name: 'Ask' }))
    expect(within(sheet).getByRole('button', { name: 'At candle close' })).toBeDisabled()
    expect(
      within(sheet).getByText(
        "'At candle close' judges the last trade price. For the bid or ask, pick another frequency."
      )
    ).toBeInTheDocument()
  })

  it('keeps a note to 120 characters', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: SBIN })
    more(sheet)

    await user.type(within(sheet).getByLabelText('Note (optional)'), 'n'.repeat(125))
    expect(within(sheet).getByLabelText('Note (optional)')).toHaveValue('n'.repeat(120))
  })

  it('refuses an instrument market alerts do not cover, in the server’s sentence', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm()

    await user.click(within(sheet).getByRole('button', { name: /Pick an instrument/ }))
    await user.click(screen.getByRole('button', { name: 'JEERA on NCDEX' }))
    expect(
      within(sheet).getByText(
        'Market alerts work on NSE and BSE shares, indices, futures and options, and on MCX and currency contracts.'
      )
    ).toBeInTheDocument()
    expect(within(sheet).getByRole('button', { name: 'Save' })).toBeDisabled()

    await user.click(within(sheet).getByRole('button', { name: /Pick an instrument/ }))
    await user.click(screen.getByRole('button', { name: 'SBIN on NSE' }))
    expect(within(sheet).getByRole('button', { name: 'Save' })).toBeEnabled()
  })

  it('saves once however fast it is tapped, sending the draft without an end of its own', async () => {
    let answer: (row: AlertRow) => void = () => {}
    api.create.mockReturnValue(
      new Promise<AlertRow>((resolve) => {
        answer = resolve
      })
    )
    const user = userEvent.setup()
    const { sheet, onSaved, client } = renderForm({ prefill: SBIN })

    // O12: the level starts empty, so it is typed as the price it opened at.
    await user.type(within(sheet).getByLabelText('Price level'), '99.95')
    await user.dblClick(within(sheet).getByRole('button', { name: 'Save' }))
    expect(api.create).toHaveBeenCalledTimes(1)
    expect(api.create.mock.calls[0][0]).toEqual({
      symbol: 'SBIN',
      exchange: 'NSE',
      kind: 'price',
      params: { op: 'crosses_above', level: '99.95', source: 'ltp' },
      frequency: 'once',
      cooldown_s: 0,
      note: '',
      channels: null,
      price: 99.95,
    })

    const saved = alertRow({ id: 77 })
    answer(saved)
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith(saved, true))
    expect(
      client.getQueryData<{ alerts: AlertRow[] }>(STATE_KEY)?.alerts.map((row) => row.id)
    ).toContain(77)
  })

  it('marks the field the answer names, in the server’s words, and lets Save go again', async () => {
    const sentence = "Every time on 'Is at or above' needs at least 1 minute between alerts."
    api.create.mockRejectedValue(
      new AlertsError({ code: 'invalid', message: sentence, field: 'cooldown_s' })
    )
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: SBIN })

    await user.click(within(sheet).getByRole('button', { name: 'Save' }))

    const wait = within(sheet).getByLabelText('Wait between alerts')
    expect(wait).toHaveAttribute('aria-invalid', 'true')
    expect(document.getElementById(wait.getAttribute('aria-describedby') ?? '')?.textContent).toBe(
      sentence
    )
    expect(within(sheet).getByRole('button', { name: 'Save' })).toBeEnabled()

    await user.selectOptions(wait, '60')
    expect(within(sheet).queryByText(sentence)).toBeNull()
  })

  it('shows a refusal for a field not on screen above Save, so its sentence is not lost', async () => {
    const sentence = 'Type the move as a number of percent, more than 0.'
    api.create.mockRejectedValue(
      new AlertsError({ code: 'invalid', message: sentence, field: 'percent' })
    )
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: SBIN })

    await user.click(within(sheet).getByRole('button', { name: 'Save' }))

    expect(await within(sheet).findByRole('alert')).toHaveTextContent(sentence)
    expect(sheet.querySelector('[aria-invalid="true"]')).toBeNull()
  })
})

describe('Save', () => {
  it('sends once even when the form is sent twice before it redraws', async () => {
    api.create.mockReturnValue(new Promise(() => {}))
    const { sheet } = renderForm({ prefill: SBIN })
    const form = sheet.querySelector('form') as HTMLFormElement

    act(() => {
      fireEvent.submit(form)
      fireEvent.submit(form)
    })
    expect(api.create).toHaveBeenCalledTimes(1)
    expect(within(sheet).getByRole('button', { name: 'Saving' })).toBeDisabled()
  })

  it('holds Save after no answer, so a second tap cannot make a second alert, then lets it go', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['setTimeout', 'clearTimeout'] })
    api.create.mockRejectedValueOnce(unanswered()).mockResolvedValueOnce(alertRow({ id: 78 }))
    api.state.mockResolvedValue(alertsState())
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    const { sheet } = renderForm({ prefill: SBIN })

    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    expect(await within(sheet).findByRole('alert')).toHaveTextContent(/may or may not be saved/)
    await waitFor(() => expect(api.state).toHaveBeenCalledTimes(1))
    const save = within(sheet).getByRole('button', { name: 'Save' })
    expect(save).toBeDisabled()
    await user.click(save)
    expect(api.create).toHaveBeenCalledTimes(1)

    await act(async () => {
      await vi.advanceTimersByTimeAsync(NO_ANSWER_HOLD_MS)
    })
    expect(within(sheet).getByRole('button', { name: 'Save' })).toBeEnabled()
  })

  it('closes onto the alert when the alerts read again show it was made after all', async () => {
    api.create.mockRejectedValue(unanswered())
    const made = alertRow({
      id: 78,
      params: { op: 'crosses_above', level: '99.95', source: 'ltp' },
    })
    api.state.mockResolvedValue(alertsState({ alerts: [alertRow(), made] }))
    const user = userEvent.setup()
    const { sheet, onSaved } = renderForm({ prefill: SBIN })

    await user.type(within(sheet).getByLabelText('Price level'), '99.95')
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith(made, true))
    expect(api.create).toHaveBeenCalledTimes(1)
  })

  it('does not take an alert that was there before the tap for the one it made', async () => {
    api.create.mockRejectedValue(unanswered())
    const twin = alertRow({
      id: 12,
      params: { op: 'crosses_above', level: '99.95', source: 'ltp' },
    })
    const client = createQueryClient()
    api.state.mockResolvedValue(alertsState({ alerts: [twin] }))
    client.setQueryData(STATE_KEY, alertsState({ alerts: [twin] }))
    const onSaved = vi.fn()
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <AlertFormSheet prefill={SBIN} onSaved={onSaved} onClose={() => {}} />
        </MemoryRouter>
      </QueryClientProvider>
    )
    const user = userEvent.setup()

    // The twin's own level, so only "there before the tap" tells the two apart.
    await user.type(within(screen.getByRole('dialog')).getByLabelText('Price level'), '99.95')
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(api.state).toHaveBeenCalledTimes(1))
    expect(onSaved).not.toHaveBeenCalled()
  })

  it('reads the alerts again after a refusal, as after a conflict', async () => {
    const sentence =
      'This alert has stopped (Fired once at 10:42 on 21 Oct). Use Restart to check it again.'
    api.create.mockRejectedValue(
      new AlertsError({ code: 'refused', message: sentence, field: null })
    )
    const user = userEvent.setup()
    const { sheet, client } = renderForm({ prefill: SBIN })
    const invalidate = vi.spyOn(client, 'invalidateQueries')

    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    expect(await within(sheet).findByRole('alert')).toHaveTextContent(sentence)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: STATE_KEY })
  })

  it('says a save that answered after the form closed was made, and opens nothing', async () => {
    let answer: (row: AlertRow) => void = () => {}
    api.create.mockReturnValue(
      new Promise<AlertRow>((resolve) => {
        answer = resolve
      })
    )
    const user = userEvent.setup()
    const client = createQueryClient()
    const onSaved = vi.fn()
    const view = render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <AlertFormSheet prefill={SBIN} onSaved={onSaved} onClose={() => {}} />
        </MemoryRouter>
      </QueryClientProvider>
    )
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Save' }))
    view.unmount()

    await act(async () => answer(alertRow({ id: 78 })))
    expect(onSaved).not.toHaveBeenCalled()
    expect(toasts.success).toHaveBeenCalledTimes(1)
    expect(toasts.success.mock.calls[0][0]).toBe('Alert set: SBIN')
  })
})

describe('an edit', () => {
  const held = alertRow({
    params: { op: 'at_or_above', level: '100', source: 'ltp' },
    frequency: 'every_time',
    cooldown_s: 300,
    note: 'book half',
    channels: { telegram: true, app: false },
  })

  it('opens on the alert’s own settings and sends them all back, its end only when changed', async () => {
    api.change.mockResolvedValue({ ...held, version: 4 })
    const user = userEvent.setup()
    const { sheet, onSaved } = renderForm({ row: held })

    expect(within(sheet).getByRole('heading', { name: 'Edit alert' })).toBeInTheDocument()
    expect(within(sheet).getByLabelText('Check')).toHaveValue('at_or_above')
    expect(pressed(sheet, 'How often')).toEqual(['Every time'])
    expect(within(sheet).getByLabelText('Wait between alerts')).toHaveValue('300')
    expect(pressed(sheet, 'Ends')).toEqual(['As now'])
    expect(within(sheet).getByRole('switch', { name: 'App' })).not.toBeChecked()

    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    expect(api.change).toHaveBeenCalledWith(12, {
      version: 3,
      action: 'edit',
      alert: {
        symbol: 'SBIN',
        exchange: 'NSE',
        kind: 'price',
        params: { op: 'at_or_above', level: '100', source: 'ltp' },
        frequency: 'every_time',
        cooldown_s: 300,
        note: 'book half',
        channels: { telegram: true, app: false },
      },
    })
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith({ ...held, version: 4 }, false))
  })

  it('sends no end, a date or null as the owner picks', async () => {
    api.change.mockResolvedValue(held)
    const user = userEvent.setup()
    const { sheet } = renderForm({ row: held })

    await user.click(within(sheet).getByRole('button', { name: 'No end' }))
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(api.change).toHaveBeenCalledTimes(1))
    expect(api.change.mock.calls[0][1].alert.ends).toBeNull()
  })

  it('sends the date picked as its last day', async () => {
    api.change.mockResolvedValue(held)
    const user = userEvent.setup()
    const { sheet } = renderForm({ row: held })

    await user.click(within(sheet).getByRole('button', { name: 'On a date' }))
    fireEvent.change(within(sheet).getByLabelText('Works through'), {
      target: { value: '2026-12-31' },
    })
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(api.change).toHaveBeenCalledTimes(1))
    expect(api.change.mock.calls[0][1].alert.ends).toBe('2026-12-31')
  })

  it('says how it ends now beside "As now"', () => {
    const { sheet } = renderForm({ row: held })
    expect(within(sheet).getByText('Works through 21 Dec')).toBeInTheDocument()
  })

  it('keeps its own frequency and wait when its kind is tapped again', async () => {
    api.change.mockResolvedValue({ ...held, version: 4 })
    const user = userEvent.setup()
    const { sheet } = renderForm({ row: held })

    await user.click(within(sheet).getByRole('button', { name: 'Price' }))
    expect(pressed(sheet, 'How often')).toEqual(['Every time'])
    expect(within(sheet).getByLabelText('Wait between alerts')).toHaveValue('300')

    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(api.change).toHaveBeenCalledTimes(1))
    expect(api.change.mock.calls[0][1].alert).toMatchObject({
      frequency: 'every_time',
      cooldown_s: 300,
    })
  })

  it('sends the version it opened on even when the alert moves on while it is open', async () => {
    api.change.mockResolvedValue({ ...held, version: 5 })
    const user = userEvent.setup()
    const { sheet, rerender } = renderForm({ row: held })

    rerender({ row: { ...held, version: 4 } })
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(api.change).toHaveBeenCalledTimes(1))
    expect(api.change.mock.calls[0][1].version).toBe(3)
  })

  it('says the auction line for a stock in its closing auction, not Delayed', () => {
    const now = Date.now()
    const auction = { from: now - 60_000, close: now + 10 * 60_000, until: now + 15 * 60_000 }
    const { sheet } = renderForm({ row: { ...held, auction } })

    expect(
      within(sheet).getByText(/^Closing auction · price at about \d\d:\d\d$/)
    ).toBeInTheDocument()
    expect(sheet.querySelector('[data-feed]')).toBeNull()
  })

  it('drops an alert already gone, in the server’s words', async () => {
    api.change.mockRejectedValue(
      new AlertsError({ code: 'gone', message: 'This alert has been deleted.', field: null })
    )
    const user = userEvent.setup()
    const { sheet, client } = renderForm({ row: held })

    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(toasts.info).toHaveBeenCalledWith('This alert has been deleted.'))
    expect(
      client.getQueryData<{ alerts: AlertRow[] }>(STATE_KEY)?.alerts.map((each) => each.id)
    ).not.toContain(12)
  })

  it('closes onto the edit when the alerts read again show it landed after all', async () => {
    api.change.mockRejectedValue(unanswered())
    const landed = { ...held, version: 4 }
    api.state.mockResolvedValue(alertsState({ alerts: [landed] }))
    const user = userEvent.setup()
    const { sheet, onSaved } = renderForm({ row: held })

    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith(landed, false))
  })

  it('sends the version it opened on, so an edit made elsewhere meanwhile is refused', async () => {
    const sentence = 'This alert was changed on another screen. Open it again, then edit it.'
    api.change.mockRejectedValue(
      new AlertsError({ code: 'conflict', message: sentence, field: null })
    )
    const user = userEvent.setup()
    const { sheet, client } = renderForm({ row: held })
    const invalidate = vi.spyOn(client, 'invalidateQueries')

    await user.click(within(sheet).getByRole('button', { name: 'Save' }))

    expect(api.change.mock.calls[0][1].version).toBe(3)
    expect(within(sheet).getByRole('alert')).toHaveTextContent(sentence)
    expect(invalidate).toHaveBeenCalledWith({ queryKey: STATE_KEY })
  })
})

describe('access to prices in the form', () => {
  it('still checking: a quiet line and no API key message', () => {
    useAuthStore.setState({ apiKey: null, sessionChecked: false, brokerSessionExpired: false })
    const { sheet } = renderForm({ prefill: NIFTY })
    expect(within(sheet).getByText('Checking your login')).toBeInTheDocument()
    expect(within(sheet).queryByText(/API key/)).toBeNull()
  })

  it('Upstox not logged in today: says so with both links', () => {
    useAuthStore.setState({ apiKey: 'key', sessionChecked: true, brokerSessionExpired: true })
    const { sheet } = renderForm({ prefill: NIFTY })
    expect(within(sheet).getByText(/Upstox is not logged in today/)).toBeInTheDocument()
    expect(within(sheet).getByRole('link', { name: 'Auto login' })).toBeInTheDocument()
    expect(within(sheet).getByRole('link', { name: 'Dashboard' })).toBeInTheDocument()
  })

  it('no API key: the message and its link', () => {
    useAuthStore.setState({ apiKey: null, sessionChecked: true, brokerSessionExpired: false })
    const { sheet } = renderForm({ prefill: NIFTY })
    expect(within(sheet).getByText('Prices and search need an API key.')).toBeInTheDocument()
    expect(
      within(sheet).getByRole('link', { name: 'Create one under API Key' })
    ).toBeInTheDocument()
  })

  it('ready: no notice', () => {
    const { sheet } = renderForm({ prefill: NIFTY })
    expect(sheet.querySelector('[data-access]')).toBeNull()
  })
})

describe('a time alert (M10.2 type 9)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'], shouldAdvanceTime: true })
    vi.setSystemTime(NOW)
  })

  const pick = (sheet: HTMLElement, legend: string, name: string) =>
    within(within(sheet).getByRole('group', { name: legend })).getByRole('button', { name })

  it('has its own fields: a time, the days, Once a day or Once; no candle and no wait', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: NIFTY })
    more(sheet)

    await user.click(pick(sheet, 'Alert when', 'Time'))
    const at = within(sheet).getByLabelText('At')
    expect(at).toHaveAttribute('type', 'time')
    expect(at).toHaveAttribute('step', '60')
    expect(at).toHaveValue('09:20')
    expect(at.className).toContain('h-12') // a 48 dp target
    expect(pressed(sheet, 'On')).toEqual(['Trading days'])
    for (const button of within(within(sheet).getByRole('group', { name: 'On' })).getAllByRole(
      'button'
    ))
      expect(button.className).toContain('min-h-12')
    expect(
      within(within(sheet).getByRole('group', { name: 'How often' }))
        .getAllByRole('button')
        .map((button) => button.textContent)
    ).toEqual(['Once a day', 'Once'])
    expect(pressed(sheet, 'How often')).toEqual(['Once a day'])
    expect(within(sheet).queryByRole('group', { name: 'Candle' })).toBeNull()
    expect(within(sheet).queryByLabelText('Wait between alerts')).toBeNull()
    expect(within(sheet).getByText('For a contract, its own expiry day.')).toBeInTheDocument()
    expect(
      within(sheet).getByText(
        'Sends at 09:20 on trading days: NIFTY’s last price, the change on the day and today’s high and low.'
      )
    ).toBeInTheDocument()
  })

  it('sends kind time with its params and Once a day; expiry days start with a note', async () => {
    api.create.mockReturnValue(new Promise(() => {}))
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: NIFTY })
    more(sheet)

    await user.click(pick(sheet, 'Alert when', 'Time'))
    fireEvent.change(within(sheet).getByLabelText('At'), { target: { value: '14:45' } })
    await user.click(pick(sheet, 'On', 'Expiry days'))
    expect(within(sheet).getByLabelText('Note (optional)')).toHaveValue(
      'Check positions that expire today'
    )
    expect(
      within(sheet).getByText(
        'Sends at 14:45 on NIFTY’s expiry days: its last price, the change on the day and today’s high and low.'
      )
    ).toBeInTheDocument()
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    expect(api.create).toHaveBeenCalledTimes(1)
    expect(api.create.mock.calls[0][0]).toEqual({
      symbol: 'NIFTY',
      exchange: 'NSE_INDEX',
      kind: 'time',
      params: { at: '14:45', days: 'expiry' },
      frequency: 'per_candle',
      candle: 'day',
      cooldown_s: 0,
      note: 'Check positions that expire today',
      channels: null,
      price: NIFTY.price,
    })
  })

  it('keeps a note already typed when expiry days are picked, and says Once in its preview', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: NIFTY })
    more(sheet)

    await user.click(pick(sheet, 'Alert when', 'Time'))
    await user.type(within(sheet).getByLabelText('Note (optional)'), 'roll the hedge')
    await user.click(pick(sheet, 'On', 'Expiry days'))
    await user.click(pick(sheet, 'How often', 'Once'))
    expect(within(sheet).getByLabelText('Note (optional)')).toHaveValue('roll the hedge')
    expect(
      within(sheet).getByText(
        'Sends once, at 09:20 on NIFTY’s next expiry day: its last price, the change on the day and today’s high and low.'
      )
    ).toBeInTheDocument()
  })

  it('names today in a Once preview while today’s time is still ahead (L2)', async () => {
    const what = 'the change on the day and today’s high and low.'
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: NIFTY })
    more(sheet)

    await user.click(pick(sheet, 'Alert when', 'Time'))
    fireEvent.change(within(sheet).getByLabelText('At'), { target: { value: '14:45' } })
    await user.click(pick(sheet, 'How often', 'Once'))
    // 10:42 now: 14:45 is still ahead today, so the service sends it today on a trading day.
    expect(
      within(sheet).getByText(
        `Sends once, at 14:45 today, or on the next trading day if today is not one: NIFTY’s last price, ${what}`
      )
    ).toBeInTheDocument()
    await user.click(pick(sheet, 'On', 'Expiry days'))
    expect(
      within(sheet).getByText(
        `Sends once, at 14:45 on NIFTY’s next expiry day, today if it is one: its last price, ${what}`
      )
    ).toBeInTheDocument()
    // 10:00 has gone by: its next day.
    fireEvent.change(within(sheet).getByLabelText('At'), { target: { value: '10:00' } })
    expect(
      within(sheet).getByText(
        `Sends once, at 10:00 on NIFTY’s next expiry day: its last price, ${what}`
      )
    ).toBeInTheDocument()
    await user.click(pick(sheet, 'On', 'Trading days'))
    expect(
      within(sheet).getByText(
        `Sends once, at 10:00 on the next trading day: NIFTY’s last price, ${what}`
      )
    ).toBeInTheDocument()
  })

  it('gives a contract on expiry days its one expiry day (L2)', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({
      prefill: { symbol: 'BANKNIFTY30DEC2658500PE', exchange: 'NFO', tick: 0.05, price: 1048.25 },
    })

    await user.click(pick(sheet, 'Alert when', 'Time'))
    await user.click(pick(sheet, 'On', 'Expiry days'))
    expect(
      within(sheet).getByText(
        'Sends at 09:20 on its expiry day: BANKNIFTY 58500 PE’s last price, the change on the day and today’s high and low.'
      )
    ).toBeInTheDocument()
  })

  it('takes the filled-in expiry note out again on trading days, unless it was changed (L2)', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: NIFTY })
    more(sheet)

    await user.click(pick(sheet, 'Alert when', 'Time'))
    const note = within(sheet).getByLabelText('Note (optional)')
    await user.click(pick(sheet, 'On', 'Expiry days'))
    expect(note).toHaveValue('Check positions that expire today')
    await user.click(pick(sheet, 'On', 'Trading days'))
    expect(note).toHaveValue('')
    await user.click(pick(sheet, 'On', 'Expiry days'))
    await user.type(note, ' and roll the hedge')
    await user.click(pick(sheet, 'On', 'Trading days'))
    expect(note).toHaveValue('Check positions that expire today and roll the hedge')
  })

  it('shows the server’s refusal under the time field', async () => {
    const sentence = 'Pick a time between 09:16 and 15:29.'
    api.create.mockRejectedValue(
      new AlertsError({ code: 'invalid', message: sentence, field: 'at' })
    )
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: NIFTY })

    await user.click(pick(sheet, 'Alert when', 'Time'))
    fireEvent.change(within(sheet).getByLabelText('At'), { target: { value: '15:35' } })
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))

    const at = within(sheet).getByLabelText('At')
    await waitFor(() => expect(at).toHaveAttribute('aria-invalid', 'true'))
    expect(document.getElementById(at.getAttribute('aria-describedby') ?? '')?.textContent).toBe(
      sentence
    )
  })

  it('opens an edit on a time alert’s own settings', () => {
    const row = alertRow({
      kind: 'time',
      symbol: 'NIFTY',
      exchange: 'NSE_INDEX',
      instrument_key: 'NSE_INDEX|Nifty 50',
      params: { at: '14:45', days: 'expiry' },
      frequency: 'once',
      cooldown_s: 0,
      note: '',
    })
    const { sheet } = renderForm({ row })

    expect(pressed(sheet, 'Alert when')).toEqual(['Time'])
    expect(within(sheet).getByLabelText('At')).toHaveValue('14:45')
    expect(pressed(sheet, 'On')).toEqual(['Expiry days'])
    expect(pressed(sheet, 'How often')).toEqual(['Once'])
    expect(within(sheet).getByLabelText('Note (optional)')).toHaveValue('')
  })
})

describe('saving from where you are (N16.3, decision O12)', () => {
  it('folds How often, Wait, Ends, Send to and Note under one row that says what is set', async () => {
    const { sheet } = renderForm({ prefill: SBIN })
    const row = within(sheet).getByRole('button', { name: /^More choices/ })

    expect(row).toHaveAttribute('aria-expanded', 'false')
    expect(within(sheet).queryByRole('group', { name: 'How often' })).toBeNull()
    expect(within(sheet).queryByLabelText('Wait between alerts')).toBeNull()
    expect(within(sheet).queryByRole('group', { name: 'Ends' })).toBeNull()
    expect(within(sheet).queryByLabelText('Note (optional)')).toBeNull()
    await waitFor(() =>
      expect(within(sheet).getByTestId('more-words')).toHaveTextContent(
        'Once · ends in 60 days · Telegram and app'
      )
    )

    fireEvent.click(row)
    expect(row).toHaveAttribute('aria-expanded', 'true')
    expect(document.getElementById(row.getAttribute('aria-controls') ?? '')).toBeInTheDocument()
    expect(pressed(sheet, 'How often')).toEqual(['Once'])
    expect(within(sheet).getByLabelText('Wait between alerts')).toHaveValue('0')
    expect(pressed(sheet, 'Ends')).toEqual(['In 60 days'])
    expect(within(sheet).getByLabelText('Note (optional)')).toHaveValue('')
  })

  it('says each choice as it is set, in the row', async () => {
    const user = userEvent.setup()
    api.prefs.mockResolvedValue({ telegram: true, app: false })
    const { sheet } = renderForm({
      prefill: { symbol: 'NIFTY25NOV26FUT', exchange: 'NFO', tick: 0.1, price: 26010.1 },
    })
    const words = () => within(sheet).getByTestId('more-words')
    await waitFor(() => expect(words()).toHaveTextContent('Once · ends at expiry · Telegram only'))

    more(sheet)
    await user.click(
      within(within(sheet).getByRole('group', { name: 'How often' })).getByRole('button', {
        name: 'Every time',
      })
    )
    await user.selectOptions(within(sheet).getByLabelText('Wait between alerts'), '900')
    await user.click(
      within(within(sheet).getByRole('group', { name: 'Ends' })).getByRole('button', {
        name: 'No end',
      })
    )
    await user.type(within(sheet).getByLabelText('Note (optional)'), 'trail it')
    expect(words()).toHaveTextContent(
      'Every time · 15 min between · no end · Telegram only · with a note'
    )
  })

  it('is reached by the keyboard: the row is a button that Enter and Space open', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: SBIN })
    const row = within(sheet).getByRole('button', { name: /^More choices/ })

    row.focus()
    await user.keyboard('{Enter}')
    expect(row).toHaveAttribute('aria-expanded', 'true')
    await user.tab()
    expect(
      within(within(sheet).getByRole('group', { name: 'How often' })).getByRole('button', {
        name: 'Once',
      })
    ).toHaveFocus()
    row.focus()
    await user.keyboard(' ')
    expect(row).toHaveAttribute('aria-expanded', 'false')
  })

  it('opens an edit with every choice shown', () => {
    const { sheet } = renderForm({ row: alertRow({ frequency: 'every_time', cooldown_s: 300 }) })

    expect(within(sheet).getByRole('button', { name: /^More choices/ })).toHaveAttribute(
      'aria-expanded',
      'true'
    )
    expect(pressed(sheet, 'How often')).toEqual(['Every time'])
  })

  it('opens the fold on a refusal of a choice in it, and it stays open', async () => {
    const sentence = 'Type a note of 120 characters at most.'
    api.create.mockRejectedValue(
      new AlertsError({ code: 'invalid', message: sentence, field: 'note' })
    )
    const user = userEvent.setup()
    const { sheet } = renderForm({ prefill: SBIN })

    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    const note = await within(sheet).findByLabelText('Note (optional)')
    expect(note).toHaveAttribute('aria-invalid', 'true')
    expect(within(sheet).getByRole('button', { name: /^More choices/ })).toHaveAttribute(
      'aria-expanded',
      'true'
    )
    await user.type(note, 'x')
    expect(within(sheet).getByLabelText('Note (optional)')).not.toHaveAttribute('aria-invalid')
  })

  it('keeps Save and Cancel in a foot that stays on the sheet as it scrolls', () => {
    const { sheet } = renderForm({ prefill: SBIN })
    const foot = within(sheet).getByTestId('form-foot')

    expect(foot.className).toContain('sticky')
    // Flush with the sheet's edge: the scrolling part's own bottom padding taken back (review L4).
    expect(foot.className).toContain('-bottom-4')
    expect(within(foot).getByRole('button', { name: 'Save' })).toBeEnabled()
    expect(within(foot).getByRole('button', { name: 'Cancel' })).toBeEnabled()
  })

  it('starts the level empty with the last price as its hint, so it opens on no caution', async () => {
    const user = userEvent.setup()
    const { sheet } = renderForm()

    await user.click(within(sheet).getByRole('button', { name: /Pick an instrument/ }))
    await user.click(screen.getByRole('button', { name: 'SBIN on NSE' }))
    act(() => feed.push('SBIN', 'NSE', { ltp: 812.4 }))
    const level = within(sheet).getByLabelText('Price level')
    await waitFor(() => expect(level).toHaveAttribute('placeholder', '812.40'))
    expect(level).toHaveValue('')
    expect(within(sheet).queryByText(/is already at or above/)).toBeNull()
    expect(within(sheet).getByRole('button', { name: 'Save' })).toBeEnabled()
  })

  it('opened from a symbol, starts the level empty too, the price it came with as the hint (O12)', async () => {
    const user = userEvent.setup()
    const { sheet, onSaved } = renderForm({ prefill: SBIN })
    const level = within(sheet).getByLabelText('Price level')

    expect(level).toHaveValue('')
    expect(level).toHaveAttribute('placeholder', '99.95')
    expect(within(sheet).queryByText(/is already at or/)).toBeNull()
    // The first tick takes the hint over; the box is still his to fill.
    act(() => feed.push('SBIN', 'NSE', { ltp: 100.1 }))
    await waitFor(() => expect(level).toHaveAttribute('placeholder', '100.10'))
    expect(level).toHaveValue('')

    api.create.mockResolvedValue(alertRow({ id: 9 }))
    await user.type(level, '101')
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1))
    expect(api.create.mock.calls[0][0]).toMatchObject({
      symbol: 'SBIN',
      exchange: 'NSE',
      params: { op: 'crosses_above', level: '101', source: 'ltp' },
    })
  })
})
