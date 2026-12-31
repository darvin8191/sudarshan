/**
 * India VIX's rank and percentile on the form (M10.2, D9): the typed level and the refusals as the alert
 * service has them (its own vectors), where India VIX stands now by the IV tab's rules, what Save
 * sends, and that no other instrument offers it.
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
const daily = vi.hoisted(() => ({ load: vi.fn() }))
vi.mock('@/sudarshan/chart/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/chart/api')>()),
  loadDailyBars: daily.load,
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
import { resetDailyCloses } from '@/sudarshan/options/useVolContext'
import { alertRow, alertsState } from '@/test/marketAlerts'
import { feed } from '@/test/marketDataHarness'
import vectors from '../../../../sudarshan/alerts/tests/vectors/vix_rank.json'
import { AlertFormSheet, type AlertPrefill } from './AlertForm'
import { STATE_KEY } from './stateCache'
import { NOT_VIX, PLACE_WORDS, placeOf, VIX_RANK } from './vixRank'

const INDIA_VIX: AlertPrefill = {
  symbol: 'INDIAVIX',
  exchange: 'NSE_INDEX',
  tick: null,
  price: 18.73,
}

/** 126 closes at 10 and 126 at 20, on the days before today. */
const YEAR = Array.from({ length: 252 }, (_, n) => ({
  day: new Date(Date.now() - (n + 2) * 86_400_000).toISOString().slice(0, 10),
  open: null,
  high: null,
  low: null,
  close: n % 2 ? 10 : 20,
}))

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

beforeEach(() => {
  feed.reset()
  resetDailyCloses()
  window.localStorage.clear()
  for (const fn of [...Object.values(api), daily.load]) fn.mockReset()
  daily.load.mockResolvedValue(YEAR)
  api.prefs.mockResolvedValue({ telegram: true, app: true })
  api.create.mockImplementation(async (draft: { kind: AlertRow['kind']; params: unknown }) =>
    alertRow({ id: 91, kind: draft.kind, params: draft.params as AlertRow['params'] })
  )
  useAuthStore.setState({ apiKey: 'key', sessionChecked: true, brokerSessionExpired: false })
})

describe('as the alert service has it', () => {
  it.each(vectors.typed)('a typed level %j is %j', (typed, stored) => {
    expect(placeOf(typed as string)).toBe(stored)
  })

  it('refuses in its words, and is India VIX’s alone', () => {
    expect([NOT_VIX, PLACE_WORDS]).toEqual([vectors.refusals.instrument, vectors.refusals.level])
    expect(VIX_RANK.off?.('INDIAVIX', 'NSE_INDEX')).toBeUndefined()
    for (const [symbol, exchange] of [
      ['NIFTY', 'NSE_INDEX'],
      ['INDIAVIX', 'NSE'],
    ])
      expect(VIX_RANK.off?.(symbol, exchange)).toBe(NOT_VIX)
  })
})

describe('a new alert on India VIX', () => {
  it('says where it stands now, by the IV tab’s rules, for the rank and the percentile', async () => {
    const { sheet } = renderForm({ prefill: INDIA_VIX })
    press(sheet, 'Alert when', 'VIX rank')
    expect(
      await within(sheet).findByText('Now 87 at 18.73, of its last 252 sessions (10.00 to 20.00).')
    ).toBeInTheDocument()
    press(sheet, 'India VIX in its last year', 'Percentile')
    expect(
      within(sheet).getByText('Now 50 at 18.73, of its last 252 sessions (10.00 to 20.00).')
    ).toBeInTheDocument()
    expect(daily.load).toHaveBeenCalledTimes(1)
  })

  it('sends the way and a whole number, once', async () => {
    const { sheet, onSaved } = renderForm({ prefill: INDIA_VIX })
    press(sheet, 'Alert when', 'VIX rank')
    press(sheet, 'Crosses', 'Below')
    fireEvent.change(within(sheet).getByLabelText('Rank, 1 to 99'), { target: { value: '20' } })
    fireEvent.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.create.mock.calls[0][0]).toMatchObject({
      symbol: 'INDIAVIX',
      kind: 'vix_rank',
      params: { what: 'rank', direction: 'below', level: 20 },
      frequency: 'once',
    })
  })

  it('marks a level it cannot take, and saves nothing', () => {
    const { sheet } = renderForm({ prefill: INDIA_VIX })
    press(sheet, 'Alert when', 'VIX rank')
    fireEvent.change(within(sheet).getByLabelText('Rank, 1 to 99'), { target: { value: '100' } })
    expect(within(sheet).getByText(PLACE_WORDS)).toBeInTheDocument()
    fireEvent.click(within(sheet).getByRole('button', { name: 'Save' }))
    expect(api.create).not.toHaveBeenCalled()
  })

  it('says nothing of where it stands when its closes cannot be read', async () => {
    daily.load.mockResolvedValue(null)
    const { sheet } = renderForm({ prefill: INDIA_VIX })
    press(sheet, 'Alert when', 'VIX rank')
    await waitFor(() => expect(daily.load).toHaveBeenCalled())
    expect(within(sheet).queryByText(/^Now /)).toBeNull()
  })

  it('is not among another index’s choices: NIFTY’s IV rank is its own (IvRankKind.test.tsx)', () => {
    const { sheet } = renderForm({
      prefill: { symbol: 'SENSEX', exchange: 'BSE_INDEX', tick: null, price: 84_872.1 },
    })
    expect(within(sheet).queryByRole('button', { name: 'VIX rank' })).toBeNull()
    expect(within(sheet).queryByRole('button', { name: 'IV rank' })).toBeNull()
    expect(within(sheet).getByRole('button', { name: 'Put-call ratio' })).toBeEnabled()
  })

  it('has a name of its own beside NIFTY’s, while no instrument is picked (E77)', () => {
    const { sheet } = renderForm({})
    const names = within(within(sheet).getByRole('group', { name: 'Alert when' }))
      .getAllByRole('button')
      .map((button) => button.textContent)
    expect(names).toContain('VIX rank')
    expect(names).toContain('IV rank')
    expect(new Set(names).size).toBe(names.length)
  })
})
