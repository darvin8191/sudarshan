/**
 * NIFTY's and BANKNIFTY's own IV rank on the form (M10.2, D9): the refusals and the IV a level stands at
 * as the alert service has them (its own vectors), where the index's IV stood at the last record and how
 * many of its days were worked out from closing prices, what Save sends, and the refusal it comes back
 * with while the year is short.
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
vi.mock('@/sudarshan/options/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/options/api')>()),
  readDayRecord: vi.fn(),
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
import { type DayRecordRead, readDayRecord } from '@/sudarshan/options/api'
import { dayOf, ownDays } from '@/sudarshan/options/ivYear'
import type { DayRecordAnswer } from '@/sudarshan/screener/types'
import { alertRow, alertsState } from '@/test/marketAlerts'
import { feed } from '@/test/marketDataHarness'
import vectors from '../../../../sudarshan/alerts/tests/vectors/iv_rank.json'
import { AlertFormSheet, type AlertPrefill } from './AlertForm'
import { IV_RANK, ivAt, NOT_KEPT, standsWords } from './ivRank'
import { STATE_KEY } from './stateCache'
import { PLACE_WORDS } from './vixRank'

const recordOf = (rows: number[][]): DayRecordAnswer => ({
  underlying: 'NIFTY',
  rows: rows.map(([session, iv, workedOut]) => ({
    session,
    atm_iv: iv,
    near_iv: null,
    straddle: null,
    pcr: null,
    max_pain: null,
    vix: null,
    expiry: null,
    missed: {},
    worked_out: workedOut === 1,
  })),
  iv_rank: null,
  iv_percentile: null,
  words: '',
  pcr_words: '',
})
const HALF = vectors.years[0].rows
const TODAY = dayOf(vectors.before)
const ok = (rows: number[][]): DayRecordRead => ({ state: 'ok', record: recordOf(rows) })
const FORM = { what: 'rank', direction: 'above', level: '' } as const

const NIFTY: AlertPrefill = { symbol: 'NIFTY', exchange: 'NSE_INDEX', tick: null, price: 26_012.35 }

function renderForm(prefill: AlertPrefill) {
  const client = createQueryClient()
  client.setQueryData(STATE_KEY, alertsState({}))
  const onSaved = vi.fn()
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <AlertFormSheet onSaved={onSaved} onClose={vi.fn()} prefill={prefill} />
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
  window.localStorage.clear()
  for (const fn of Object.values(api)) fn.mockReset()
  vi.mocked(readDayRecord).mockReset().mockResolvedValue(ok(HALF))
  api.prefs.mockResolvedValue({ telegram: true, app: true })
  api.create.mockImplementation(async (draft: { kind: AlertRow['kind']; params: unknown }) =>
    alertRow({ id: 92, kind: draft.kind, params: draft.params as AlertRow['params'] })
  )
  useAuthStore.setState({ apiKey: 'key', sessionChecked: true, brokerSessionExpired: false })
})

describe('as the alert service has it', () => {
  it('refuses in its words, and is kept for the two indices', () => {
    expect([NOT_KEPT, PLACE_WORDS]).toEqual([vectors.refusals.instrument, vectors.refusals.level])
    for (const [symbol, exchange, offered] of vectors.offered as Array<[string, string, boolean]>)
      expect(IV_RANK.off?.(symbol, exchange)).toBe(offered ? undefined : NOT_KEPT)
  })

  it.each(vectors.levels)('$what $level stands at an IV', ({ what, level, want }) => {
    const own = { what: what as 'rank' | 'percentile', level }
    const days = ownDays(recordOf(HALF))
    expect(ivAt(days, TODAY, { ...own, direction: 'above' })).toBe(want[0])
    expect(ivAt(days, TODAY, { ...own, direction: 'below' })).toBe(want[1])
  })
})

describe('where its IV stands', () => {
  it('says the last record, the days it stands on and the level typed', () => {
    expect(standsWords('NIFTY', ok(HALF), TODAY, FORM)).toBe(
      'At the 29 Dec record its IV was 15.00%: rank 56, of its last 126 sessions (10.00% to 19.00%), 120 of them worked out from closing prices.'
    )
    expect(standsWords('NIFTY', ok(HALF), TODAY, { ...FORM, level: '80' })).toMatch(
      /closing prices\. Rank 80 today is 17\.16% or more\.$/
    )
    const below = { what: 'percentile', direction: 'below', level: '80' } as const
    expect(standsWords('NIFTY', ok(HALF), TODAY, below)).toMatch(
      /percentile 52, .* Percentile 80 today is 17\.00% or less\.$/
    )
  })

  it('says when there are too few days, none at all, and when the record is off or not read', () => {
    expect(standsWords('NIFTY', ok(HALF.slice(-8)), TODAY, FORM)).toBe(
      "NIFTY's own IV is kept for 8 sessions so far, and its place in the year needs 60. Save says from when this alert can be set."
    )
    expect(standsWords('BANKNIFTY', ok([]), TODAY, FORM)).toMatch(/is kept for no sessions so far/)
    expect(standsWords('NIFTY', { state: 'off' }, TODAY, FORM)).toBe(
      "SUDARSHAN's daily record is switched off on the server, so NIFTY's own IV of the last year is not kept, and this alert cannot be set."
    )
    expect(standsWords('NIFTY', { state: 'failed' }, TODAY, FORM)).toMatch(/could not be read/)
    expect(standsWords('NIFTY', { state: 'reading' }, TODAY, FORM)).toBeNull()
  })

  it('has no rank in a year of one IV', () => {
    const flat = vectors.years[7].rows
    expect(standsWords('NIFTY', ok(flat), TODAY, { ...FORM, level: '80' })).toMatch(
      /its IV was 12\.50%: no rank, .* all of them worked out from closing prices\.$/
    )
  })
})

describe('a new alert on NIFTY', () => {
  it('reads the record once as it is picked, and sends the way and a whole number', async () => {
    const { sheet, onSaved } = renderForm(NIFTY)
    expect(readDayRecord).not.toHaveBeenCalled()
    press(sheet, 'Alert when', 'IV rank')
    expect(await within(sheet).findByText(/of its last 126 sessions/)).toHaveTextContent(
      '120 of them worked out from closing prices'
    )
    press(sheet, "NIFTY's own IV in its last year", 'Percentile')
    press(sheet, 'Crosses', 'Below')
    fireEvent.change(within(sheet).getByLabelText('Percentile, 1 to 99'), {
      target: { value: '20' },
    })
    fireEvent.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(onSaved).toHaveBeenCalled())
    expect(api.create.mock.calls[0][0]).toMatchObject({
      symbol: 'NIFTY',
      kind: 'iv_rank',
      params: { what: 'percentile', direction: 'below', level: 20 },
      frequency: 'once',
    })
    expect(readDayRecord).toHaveBeenCalledTimes(1)
    expect(vi.mocked(readDayRecord).mock.calls[0][0]).toBe('NIFTY')
  })

  it("shows the service's own words when it cannot be set yet", async () => {
    const { AlertsError } = await import('@/api/marketAlerts')
    const words =
      "NIFTY's own IV rank needs 60 sessions of its IV, and 8 are kept so far. One is added each trading day, so it can be set from Wed 10 Mar 2027."
    api.create.mockRejectedValue(
      new AlertsError({ code: 'invalid', message: words, field: 'kind' })
    )
    const { sheet, onSaved } = renderForm(NIFTY)
    press(sheet, 'Alert when', 'IV rank')
    fireEvent.change(within(sheet).getByLabelText('Rank, 1 to 99'), { target: { value: '80' } })
    fireEvent.click(within(sheet).getByRole('button', { name: 'Save' }))
    expect(await within(sheet).findByText(words)).toBeInTheDocument()
    expect(onSaved).not.toHaveBeenCalled()
  })

  it('is India VIX’s own on INDIAVIX, and on no other index', () => {
    const { sheet } = renderForm({ ...NIFTY, symbol: 'FINNIFTY' })
    expect(within(sheet).queryByRole('button', { name: 'IV rank' })).toBeNull()
    expect(within(sheet).queryByRole('button', { name: 'VIX rank' })).toBeNull()
  })
})
