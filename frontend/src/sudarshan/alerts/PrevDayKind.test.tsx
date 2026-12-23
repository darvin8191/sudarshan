/**
 * Previous-day alerts on the form (M10.2 type 2b): the high, the low and the close, what Save
 * sends for each, the note under them, an edit, and the card with today's level.
 */
import { QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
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

import type { AlertRow, PrevDayParams } from '@/api/marketAlerts'
import { createQueryClient } from '@/app/providers'
import { useAuthStore } from '@/stores/authStore'
import { alertRow, alertsState } from '@/test/marketAlerts'
import { feed } from '@/test/marketDataHarness'
import { AlertFormSheet, type AlertPrefill } from './AlertForm'
import { ConditionText } from './lines'
import { PREV_DAY } from './prevDay'
import { applyStatePush, STATE_KEY } from './stateCache'

const INDEX: AlertPrefill = { symbol: 'NIFTY', exchange: 'NSE_INDEX', tick: null, price: 25903.15 }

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

const press = (sheet: HTMLElement, legend: string, name: string) =>
  fireEvent.click(
    within(within(sheet).getByRole('group', { name: legend })).getByRole('button', { name })
  )
const pressed = (sheet: HTMLElement, legend: string) =>
  within(within(sheet).getByRole('group', { name: legend }))
    .getAllByRole('button')
    .filter((button) => button.getAttribute('aria-pressed') === 'true')
    .map((button) => button.textContent)
const save = (sheet: HTMLElement) =>
  fireEvent.click(within(sheet).getByRole('button', { name: 'Save' }))

beforeEach(() => {
  feed.reset()
  for (const fn of Object.values(api)) fn.mockReset()
  api.prefs.mockResolvedValue({ telegram: true, app: true })
  api.create.mockImplementation(async (draft: { kind: AlertRow['kind']; params: unknown }) =>
    alertRow({ id: 91, kind: draft.kind, params: draft.params as AlertRow['params'] })
  )
  useAuthStore.setState({ apiKey: 'key', sessionChecked: true, brokerSessionExpired: false })
})

describe('a new previous-day alert', () => {
  it('starts on the high, once a day, on an index too, and sends no way for it', async () => {
    const { sheet, onSaved } = renderForm({ prefill: INDEX })
    press(sheet, 'Alert when', 'Previous day')
    expect(pressed(sheet, 'Previous day’s')).toEqual(['High broken'])
    expect(within(sheet).queryByRole('group', { name: 'Crosses the previous close' })).toBeNull()
    expect(within(sheet).getByText(/on a Monday it is Friday’s/)).toBeInTheDocument()
    expect(
      within(sheet).getByText(/waits for the price to come back under it and break it again/)
    ).toBeInTheDocument()
    save(sheet)
    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.create).toHaveBeenCalledWith(
      expect.objectContaining({
        symbol: 'NIFTY',
        kind: 'prev_day',
        params: { what: 'high' },
        frequency: 'per_candle',
        candle: 'day',
        cooldown_s: 0,
      })
    )
  })

  it('asks the way for the close, and offers every frequency with its candle', async () => {
    const { sheet } = renderForm({ prefill: INDEX })
    press(sheet, 'Alert when', 'Previous day')
    press(sheet, 'Previous day’s', 'Close crossed')
    press(sheet, 'Crosses the previous close', 'Below')
    fireEvent.click(within(sheet).getByRole('button', { name: /^More choices/ }))
    for (const name of ['Once', 'Once per candle', 'At candle close', 'Every time'])
      expect(within(sheet).getByRole('button', { name })).toBeEnabled()
    press(sheet, 'How often', 'At candle close')
    press(sheet, 'Candle', '15 min')
    save(sheet)
    await waitFor(() => expect(api.create).toHaveBeenCalled())
    expect(api.create.mock.calls[0][0]).toMatchObject({
      params: { what: 'close', direction: 'below' },
      frequency: 'at_close',
      candle: 15,
    })
  })
})

const ROW = alertRow({
  id: 8,
  kind: 'prev_day',
  params: { what: 'low' },
  frequency: 'per_candle',
  candle_min: 0,
  cooldown_s: 0,
  words: {
    condition: 'Breaks the previous day’s low',
    meta: 'Once a day · ends 19 Jan 2027',
    checks_at: null,
  },
  check: { code: 'waiting', line: 'Waiting for the previous day’s candle', real_time: true },
})

describe('an alert already set', () => {
  it('opens on what it watches', () => {
    expect(pressed(renderForm({ row: ROW }).sheet, 'Previous day’s')).toEqual(['Low broken'])
  })

  it('draws the arrow of its way beside its condition', () => {
    const ways: Array<[PrevDayParams, string]> = [
      [{ what: 'high' }, 'up'],
      [{ what: 'low' }, 'down'],
      [{ what: 'close', direction: 'above' }, 'up'],
      [{ what: 'close', direction: 'either' }, 'either'],
    ]
    for (const [params, way] of ways) {
      const { container, unmount } = render(<ConditionText row={{ ...ROW, params }} />)
      expect(container.querySelector(`[data-way="${way}"] svg`)).not.toBeNull()
      unmount()
      expect(PREV_DAY.params(PREV_DAY.from(params))).toEqual(params)
    }
  })

  it('takes today’s level from the push that says its candle is read', () => {
    const push = (checks_at?: string | null) => ({
      engine: { code: 'ok' as const, line: 'Watching · Real-time', real_time: true },
      alerts: [
        {
          id: ROW.id,
          version: ROW.version,
          status: 'active' as const,
          status_reason: '',
          check: null,
          fired_today: 0,
          ...(checks_at === undefined ? {} : { checks_at }),
        },
      ],
      removed: [],
      server_time: alertsState({}).server_time + 1,
    })
    const state = alertsState({ alerts: [ROW] })
    const level = 'Today’s level: ₹790.00, yesterday’s low'
    const read = applyStatePush(state, push(level)).state
    expect(read.alerts[0].words).toEqual({ ...ROW.words, checks_at: level })
    expect(read.alerts[0].check).toBeNull()
    // a push without it (any other card's) leaves the words as they are
    const later = { ...push(), server_time: read.server_time + 1 }
    expect(applyStatePush(read, later).state.alerts[0].words.checks_at).toBe(level)
  })
})
