/**
 * Put-call ratio and max pain alerts on the form (M10.2, D9): which instruments carry them, the typed
 * ratio as the service stores it (its own vectors), how many instruments one follows, said before
 * Save, and the card.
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

import type { AlertRow, Limits } from '@/api/marketAlerts'
import { createQueryClient } from '@/app/providers'
import { useAuthStore } from '@/stores/authStore'
import { alertRow, alertsState } from '@/test/marketAlerts'
import { feed } from '@/test/marketDataHarness'
import vectors from '../../../../sudarshan/alerts/tests/vectors/chain.json'
import { AlertFormSheet, type AlertPrefill } from './AlertForm'
import { MAX_PAIN, NOT_OFFERED, PCR, RATIO_WORDS, ratioOf } from './chain'
import { ConditionText } from './lines'
import { STATE_KEY } from './stateCache'

const INDEX: AlertPrefill = { symbol: 'NIFTY', exchange: 'NSE_INDEX', tick: null, price: 25903.15 }
const FREE: Limits = { instruments: 200, instruments_used: 57, active: 500, active_used: 9 }

function renderForm(
  props: Partial<Parameters<typeof AlertFormSheet>[0]>,
  state: Partial<Parameters<typeof alertsState>[0]> = {}
) {
  const client = createQueryClient()
  client.setQueryData(STATE_KEY, alertsState({ limits: FREE, ...state }))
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

describe('as the alert service has them', () => {
  it.each(vectors.level)('a typed ratio %j is stored as %j', (typed, stored) => {
    expect(ratioOf(typed as string)).toBe(stored)
  })

  it.each(vectors.offered)('%s on %s carries them: %s', (symbol, exchange, offered) => {
    for (const part of [PCR, MAX_PAIN])
      expect(part.off?.(symbol as string, exchange as string)).toBe(
        offered ? undefined : vectors.refusals.instrument
      )
  })

  it('refuses in its words', () => {
    expect([NOT_OFFERED, RATIO_WORDS]).toEqual([
      vectors.refusals.instrument,
      vectors.refusals.level,
    ])
  })
})

describe('a new alert on an index’s chain', () => {
  it('crosses above a ratio, once, and sends it with two decimals', async () => {
    const { sheet, onSaved } = renderForm({ prefill: INDEX })
    press(sheet, 'Alert when', 'Put-call ratio')
    fireEvent.change(within(sheet).getByLabelText('Ratio'), { target: { value: '1.2' } })
    save(sheet)
    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.create.mock.calls[0][0]).toMatchObject({
      symbol: 'NIFTY',
      exchange: 'NSE_INDEX',
      kind: 'pcr',
      params: { direction: 'above', level: '1.20' },
      frequency: 'once',
    })
  })

  it('says that a level passed already at the open, or as the strikes move, is not told', () => {
    const { sheet } = renderForm({ prefill: INDEX })
    press(sheet, 'Alert when', 'Put-call ratio')
    expect(
      within(sheet).getByText(
        /A level it is past already when the alert is set, at the open, or when the strikes are placed again around the index, is not told: it alerts when the ratio comes back and crosses it\.$/
      )
    ).toBeInTheDocument()
  })

  it('marks a ratio it cannot take, and saves nothing', () => {
    const { sheet } = renderForm({ prefill: INDEX })
    press(sheet, 'Alert when', 'Put-call ratio')
    fireEvent.change(within(sheet).getByLabelText('Ratio'), { target: { value: '12' } })
    expect(within(sheet).getByText(RATIO_WORDS)).toBeInTheDocument()
    expect(within(sheet).getByLabelText('Ratio')).toHaveAttribute('aria-invalid', 'true')
    save(sheet)
    expect(api.create).not.toHaveBeenCalled()
  })

  it('tells max pain every time, and never at a candle’s close', async () => {
    const { sheet, onSaved } = renderForm({ prefill: INDEX })
    press(sheet, 'Alert when', 'Max pain')
    expect(within(sheet).getByText(/stood at another strike for 3 minutes/)).toBeInTheDocument()
    fireEvent.click(within(sheet).getByRole('button', { name: /^More choices/ }))
    expect(within(sheet).getByRole('button', { name: 'At candle close' })).toBeDisabled()
    save(sheet)
    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.create.mock.calls[0][0]).toMatchObject({
      kind: 'max_pain',
      params: {},
      frequency: 'every_time',
      cooldown_s: 60,
    })
  })

  it('has the room of why the other kinds are off, once it is picked', () => {
    const { sheet } = renderForm({ prefill: INDEX })
    expect(within(sheet).getByText(/^An index has no traded volume, so/)).toBeInTheDocument()
    press(sheet, 'Alert when', 'Put-call ratio')
    expect(within(sheet).queryByText(/^An index has no traded volume, so/)).toBeNull()
    expect(within(sheet).getByRole('button', { name: 'VWAP' })).toBeDisabled()
  })

  it('is not among a share’s choices', () => {
    const share = { symbol: 'SBIN', exchange: 'NSE', tick: 0.05, price: 812.4 }
    const { sheet } = renderForm({ prefill: share })
    for (const name of ['Put-call ratio', 'Max pain'])
      expect(within(sheet).queryByRole('button', { name })).toBeNull()
    expect(within(sheet).queryByText(NOT_OFFERED)).toBeNull()
  })

  it('stays, off, when the instrument is changed to one that has none', () => {
    const { sheet } = renderForm({
      prefill: { symbol: 'SBIN', exchange: 'NSE', tick: 0.05, price: 812.4, kind: 'pcr' },
    })
    expect(within(sheet).getByRole('button', { name: 'Put-call ratio' })).toBeDisabled()
    expect(within(sheet).getByText(NOT_OFFERED)).toBeInTheDocument()
  })
})

describe('the instruments it follows', () => {
  const said = (state: Parameters<typeof renderForm>[1]) => {
    const { sheet } = renderForm({ prefill: INDEX }, state)
    press(sheet, 'Alert when', 'Max pain')
    return sheet
  }
  const pcr = alertRow({ id: 5, kind: 'pcr', symbol: 'NIFTY', exchange: 'NSE_INDEX' })

  it('are counted before Save, with what is in use', () => {
    expect(
      within(said({})).getByText(
        'Follows 43 instruments: NIFTY and the 42 options nearest its money. 57 of the 200 that alerts can follow at once are in use.'
      )
    ).toBeInTheDocument()
  })

  it('are none more beside another alert on the same chain', () => {
    expect(within(said({ alerts: [pcr] })).getByText(/followed already/)).toBeInTheDocument()
  })

  it('count again when that alert is paused, or on another index', () => {
    const others = [
      { ...pcr, status: 'paused' as const },
      { ...pcr, id: 6, symbol: 'BANKNIFTY' },
    ]
    expect(within(said({ alerts: others })).getByText(/^Follows 43/)).toBeInTheDocument()
  })

  it('are said to have no room, before anything is sent', () => {
    const sheet = said({ limits: { ...FREE, instruments_used: 158 } })
    expect(within(sheet).getByText(/no room. Delete alerts/)).toHaveAttribute(
      'data-warning',
      'true'
    )
  })

  it('just fit when the index itself is followed already', () => {
    const price = alertRow({ id: 7, kind: 'price', symbol: 'NIFTY', exchange: 'NSE_INDEX' })
    const sheet = said({ alerts: [price], limits: { ...FREE, instruments_used: 158 } })
    expect(within(sheet).queryByText(/no room/)).toBeNull()
  })
})

describe('the card', () => {
  it('draws the way of the ratio, and no way for max pain', () => {
    const rows: Array<[Partial<AlertRow>, string]> = [
      [{ kind: 'pcr', params: { direction: 'above', level: '1.20' } }, 'up'],
      [{ kind: 'pcr', params: { direction: 'below', level: '0.80' } }, 'down'],
      [{ kind: 'max_pain', params: {} }, 'either'],
    ]
    for (const [row, way] of rows) {
      const { container, unmount } = render(<ConditionText row={alertRow(row)} />)
      expect(container.querySelector(`[data-way="${way}"] svg`)).not.toBeNull()
      unmount()
    }
  })
})
