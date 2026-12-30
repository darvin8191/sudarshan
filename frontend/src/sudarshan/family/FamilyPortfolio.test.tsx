// SUDARSHAN P6 D6: the viewer's shared-portfolios screen and the base-path option on the owner's
// portfolio client. Synthetic figures only.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MarketDataProvider } from '@/contexts/MarketDataContext'
import { getFamilyManager, resetFamilyManagerForTests } from './familyManager'
import FamilyPortfolio from './pages/FamilyPortfolio'
import { allocationOf, holdingsOf, summaryLines, sumOf, totalsOf } from './portfolioView'
import { FakeSocket, ok, routeFetch } from './testing/fixtures'

const tab = (id: number, name: string, level: 'view' | 'restricted' = 'view') => ({
  id,
  name,
  kind: 'custom',
  level,
  expires_at: null,
})

const live = (value?: number, gain?: number, today?: number) => ({
  rows: [],
  totals: {
    ...(value === undefined ? {} : { value_paise: value }),
    ...(gain === undefined ? {} : { overall_gain_paise: gain }),
    ...(today === undefined ? {} : { today: { paise: today, pct: '0.5000' } }),
  },
})

const portfolio = (over: Record<string, unknown> = {}) => ({
  read_at: Date.now() - 4_000,
  state: 'ok',
  words: null,
  hidden: [],
  tabs: [tab(1, 'Long term'), tab(2, 'Safe', 'restricted')],
  summary: {
    entries: [
      { tab: { id: 1, name: 'Long term' }, live: live(100_000, 10_000, 500) },
      { tab: { id: 2, name: 'Safe' }, live: live(50_000, 5_000, 250) },
    ],
  },
  ...over,
})

const tabAnswer = (id: number, view: unknown, over: Record<string, unknown> = {}) => ({
  tab: tab(id, id === 1 ? 'Long term' : 'Safe'),
  read_at: Date.now() - 3_000,
  state: 'ok',
  words: null,
  hidden: [],
  view,
  ...over,
})

const holdingRow = (name: string) => ({ asset: { id: name, name, symbol: name } })

function mount(path = '/family/portfolio') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MarketDataProvider manager={getFamilyManager()}>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/family/portfolio" element={<FamilyPortfolio />} />
          </Routes>
        </MemoryRouter>
      </MarketDataProvider>
    </QueryClientProvider>
  )
}

beforeEach(() => {
  FakeSocket.reset()
  vi.stubGlobal('WebSocket', FakeSocket)
})
afterEach(() => {
  cleanup()
  resetFamilyManagerForTests()
  vi.unstubAllGlobals()
})

describe('the reader', () => {
  it('absent is hidden, null is not known, and neither is 0', () => {
    expect(totalsOf(live()).value).toBeUndefined()
    expect(totalsOf({ totals: { value_paise: null } }).value).toBeNull()
    expect(totalsOf(live(12_345)).value).toBeCloseTo(123.45)
    expect(totalsOf(null).value).toBeUndefined()
  })

  it('a sum over a hidden line is hidden, never a smaller sum', () => {
    const lines = summaryLines({
      entries: [
        { tab: { id: 1, name: 'A' }, live: live(100) },
        { tab: { id: 2, name: 'B' }, live: live() },
      ],
    })
    expect(sumOf(lines, (f) => f.value)).toBeUndefined()
    expect(sumOf(lines.slice(0, 1), (f) => f.value)).toBe(1)
  })

  it('leaves out what it does not know the shape of', () => {
    expect(summaryLines({ entries: [{ nonsense: true }, 7] })).toEqual([])
    expect(holdingsOf({ rows: [{ asset: {} }, null] })).toEqual([])
    expect(allocationOf({ allocation: { by_class: [{ label: 'Equity', holdings: 2 }] } })).toEqual([
      { label: 'Equity', holdings: 2, value: undefined, pct: undefined },
    ])
  })
})

// v0.21.0 B1: the Upstox tab as the service sends it, seen in the readiness run: `live: null`
// and its holdings as the `upstox` part; its custom-tab view is empty. Two shares worth
// ₹3,500.00 at ₹3,400.00 cost, previous close ₹3,450.00, and one worth ₹90.00.
const upstoxTab = (level: 'view' | 'restricted' = 'view') => ({
  id: 1,
  name: 'Upstox',
  kind: 'upstox',
  level,
  expires_at: null,
})
const upstoxRow = (masked = false) => ({
  instrument_key: 'NSE_EQ|SYNTH1',
  exchange: 'NSE',
  symbol: 'SYNTH1',
  name: 'Synthetic One',
  ...(masked
    ? {}
    : {
        qty_u: 1_000_000,
        avg_price_u: 3_400 * 10_000,
        pnl_paise: 10_000,
      }),
  last_price_u: 3_500 * 10_000,
  close_price_u: 3_450 * 10_000,
})
const smallRow = (masked = false) => ({
  instrument_key: 'NSE_EQ|SYNTH2',
  exchange: 'NSE',
  symbol: 'SYNTH2',
  name: 'Synthetic Two',
  ...(masked ? {} : { qty_u: 1_000_000, avg_price_u: 100 * 10_000, pnl_paise: -1_000 }),
  last_price_u: 90 * 10_000,
  close_price_u: 90 * 10_000,
})
const upstoxPortfolio = ({
  masked = false,
  state = 'ok',
  level = 'view' as 'view' | 'restricted',
  funds = undefined as object | undefined,
} = {}) =>
  portfolio({
    tabs: [upstoxTab(level)],
    summary: {
      read_at: Date.now() - 4_000,
      entries: [
        {
          tab: { id: 1, name: 'Upstox', kind: 'upstox', system: true },
          live: null,
          upstox: {
            state,
            read_at: state === 'ok' ? Date.now() - 4_000 : null,
            note: null,
            holdings: state === 'ok' ? [upstoxRow(masked), smallRow(masked)] : [],
            mutual_funds: funds,
          },
        },
      ],
    },
  })
const emptyCustomView = { rows: [], totals: live(0, 0).totals }

describe('the Upstox tab (v0.21.0 B1)', () => {
  it('is worth what its holdings are worth, in the summary and in the tab, never Hidden or 0', async () => {
    const router = routeFetch({
      '/family/api/portfolio/tabs/1': ok(tabAnswer(1, emptyCustomView)),
      '/family/api/portfolio': ok(upstoxPortfolio()),
    })
    mount()
    const shared = await screen.findByTestId('shared-value')
    await waitFor(() => expect(shared.textContent).toContain('3,590.00'))
    expect(shared.textContent).not.toContain('Hidden')
    // today: (3,500 - 3,450) x 1 + (90 - 90) x 1
    expect(screen.getByTestId('shared-today').textContent).toContain('50.00')
    const value = await screen.findByTestId('tab-value')
    expect(value.textContent).toContain('3,590.00')
    expect(value.textContent).not.toMatch(/₹0\.00/)
    // overall gain: 100.00 - 10.00
    expect(screen.getByTestId('tab-gain').textContent).toContain('90.00')
    const holdings = screen.getByRole('list', { name: 'Holdings' })
    expect(within(holdings).getByText('Synthetic One')).toBeTruthy()
    expect(within(holdings).getByText('Synthetic Two')).toBeTruthy()
    expect(screen.getByRole('link', { name: /on Holdings/ }).getAttribute('href')).toBe(
      '/family/holdings'
    )
    // its empty custom-tab view is never read
    expect(router.urls().some((url) => url.startsWith('/family/api/portfolio/tabs/'))).toBe(false)
  })

  it('has the mutual funds held there at their NAV, by the same mask (D27)', async () => {
    // 10 units at 120, bought for 100 each
    const shown = { qty_u: 10_000_000, avg_price_u: 1_000_000, pnl_paise: 20_000 }
    const fund = { isin: null, name: 'Alpha Fund', last_price_u: 1_200_000, nav_day: 20261203 }
    const part = (row: object) => ({ state: 'ok', read_at: 1, note: null, data: [row] })
    routeFetch({
      '/family/api/portfolio': ok(upstoxPortfolio({ funds: part({ ...fund, ...shown }) })),
    })
    const { unmount } = mount()
    const value = await screen.findByTestId('tab-value')
    expect(value.textContent).toContain('4,790.00') // 3,590 and 1,200
    expect(screen.getByTestId('tab-gain').textContent).toContain('290.00')
    expect(screen.getByTestId('shared-today').textContent).toContain('50.00') // the shares' alone
    expect(screen.getByText('Alpha Fund')).toBeTruthy()
    expect(screen.getByText('NAV of 3 Dec 2026')).toBeTruthy()
    unmount()
    routeFetch({
      '/family/api/portfolio': ok(upstoxPortfolio({ masked: true, funds: part(fund) })),
    })
    mount()
    const hidden = await screen.findByTestId('tab-value')
    expect(hidden.textContent).toContain('Hidden')
    expect(screen.getByText('Alpha Fund')).toBeTruthy()
  })

  it('is Hidden for a member whose mask took the quantities and P&L', async () => {
    routeFetch({
      '/family/api/portfolio/tabs/1': ok(tabAnswer(1, emptyCustomView)),
      '/family/api/portfolio': ok(upstoxPortfolio({ masked: true })),
    })
    mount()
    const shared = await screen.findByTestId('shared-value')
    await waitFor(() => expect(shared.textContent).toContain('Hidden'))
    expect(shared.textContent).not.toMatch(/\d/)
    const value = await screen.findByTestId('tab-value')
    expect(value.textContent).toContain('Hidden')
    expect(screen.getByTestId('tab-gain').textContent).toContain('Hidden')
  })

  it('is not known, never 0, while Upstox is still being read', async () => {
    routeFetch({
      '/family/api/portfolio/tabs/1': ok(tabAnswer(1, emptyCustomView)),
      '/family/api/portfolio': ok(upstoxPortfolio({ state: 'reading' })),
    })
    mount()
    const value = await screen.findByTestId('tab-value')
    expect(value.textContent).toBe('-')
    expect(screen.getByTestId('shared-value').textContent).toBe('-')
  })

  it('shared with limited detail shows the holdings by name and no money', async () => {
    routeFetch({
      '/family/api/portfolio/tabs/1': ok(tabAnswer(1, emptyCustomView)),
      '/family/api/portfolio': ok(upstoxPortfolio({ masked: true, level: 'restricted' })),
    })
    mount()
    expect(await screen.findByText('Synthetic One')).toBeTruthy()
    expect(screen.queryByTestId('tab-value')).toBeNull()
    expect(screen.getByText(/Shared with limited detail/)).toBeTruthy()
  })
})

describe('Portfolio screen', () => {
  it('shows the summary first, with the sums', async () => {
    routeFetch({
      '/family/api/portfolio/tabs/1': ok(tabAnswer(1, { rows: [], totals: live(1).totals })),
      '/family/api/portfolio': ok(portfolio()),
    })
    mount()
    const value = await screen.findByTestId('shared-value')
    await waitFor(() => expect(value.textContent).toContain('1,500.00'))
    expect(screen.getByTestId('shared-today').textContent).toContain('7.50')
    expect(screen.getByRole('heading', { name: 'Shared portfolios' })).toBeTruthy()
  })

  // Review M2 (v0.12.0): "Shared portfolios ▲ +₹1,500.00" in profit green read as a profit of
  // that size. Worth is a size: no sign, no arrow, no trend colour. Fails on the old screen.
  it('draws what a portfolio is worth plain, and keeps the sign for the gain and for today', async () => {
    routeFetch({
      '/family/api/portfolio/tabs/1': ok(
        tabAnswer(1, {
          rows: [],
          totals: live(100_000, 10_000, 500).totals,
          allocation: {
            by_class: [{ label: 'Equity', holdings: 2, value_paise: 100_000, pct: '100.00' }],
          },
        })
      ),
      '/family/api/portfolio': ok(portfolio()),
    })
    mount()
    const plain = (el: HTMLElement) => {
      expect(el.textContent).not.toMatch(/[+▲▼]/)
      expect(el.querySelector('svg')).toBeNull()
      expect(el.querySelector('[data-direction]')).toBeNull()
      expect(el.innerHTML).not.toMatch(/var\(--(up|down)\)|text-profit|text-loss/)
      expect(el.querySelector('[data-plain]')).not.toBeNull()
    }
    const shared = await screen.findByTestId('shared-value')
    await waitFor(() => expect(shared.textContent).toContain('1,500.00'))
    plain(shared)
    const lines = shared.closest('section')?.querySelector('ul') as HTMLElement
    expect(lines.textContent).toContain('1,000.00')
    plain(lines)
    const value = await screen.findByTestId('tab-value')
    await waitFor(() => expect(value.textContent).toContain('1,000.00'))
    plain(value)
    plain(screen.getByRole('list', { name: 'Allocation' }))
    // a gain is a gain: signed, with its arrow
    const gain = screen.getByTestId('tab-gain')
    expect(gain.querySelector('[data-direction="up"]')).not.toBeNull()
    expect(gain.textContent).toContain('+')
    expect(screen.getByTestId('shared-today').querySelector('[data-direction="up"]')).not.toBeNull()
  })

  it('shows Hidden where the mask took the figures, never 0', async () => {
    routeFetch({
      '/family/api/portfolio/tabs/1': ok(tabAnswer(1, { rows: [], totals: {} })),
      '/family/api/portfolio': ok(
        portfolio({
          summary: {
            entries: [{ tab: { id: 1, name: 'Long term' }, live: { rows: [], totals: {} } }],
          },
        })
      ),
    })
    mount()
    const value = await screen.findByTestId('shared-value')
    expect(value.textContent).toContain('Hidden')
    expect(value.textContent).not.toMatch(/0\.00/)
    const body = await screen.findByTestId('tab-value')
    expect(body.textContent).toContain('Hidden')
    expect(screen.getByTestId('tab-gain').textContent).toContain('Hidden')
  })

  it('a restricted tab shows holdings and counts, and no money', async () => {
    routeFetch({
      '/family/api/portfolio/tabs/2': ok(
        tabAnswer(2, {
          rows: [holdingRow('ALPHA'), holdingRow('BETA')],
          allocation: { by_class: [{ label: 'Equity', holdings: 2 }] },
        })
      ),
      '/family/api/portfolio': ok(portfolio()),
    })
    mount('/family/portfolio?tab=2')
    const holdings = await screen.findByRole('list', { name: 'Holdings' })
    expect(within(holdings).getByText('ALPHA')).toBeTruthy()
    const allocation = screen.getByRole('list', { name: 'Allocation' })
    expect(allocation.textContent).toContain('2 holdings')
    expect(screen.queryByTestId('tab-value')).toBeNull()
    expect(screen.getAllByText(/limited detail/i).length).toBeGreaterThan(0)
    expect(allocation.textContent).not.toMatch(/₹/)
  })

  // The age of a price (`fresh`) is hidden by no privacy category (privacy_fields.json version 3).
  // v0.10.0 left it open: a member not shown quantities lost the line that says how old the
  // figures are, and the family page showed it to nobody. Fails on the old page: no such line.
  it('says how old each holding price is, for a member shown no figures too', async () => {
    routeFetch({
      '/family/api/portfolio/tabs/2': ok(
        tabAnswer(
          2,
          {
            rows: [
              // as the masks leave a row for a member who is shown no figures: the asset, the age
              {
                asset: { id: 1, name: 'A fund' },
                fresh: { state: 'fresh', words: 'NAV of 21 Oct' },
              },
              {
                asset: { id: 2, name: 'Gold' },
                fresh: { state: 'old', words: 'Value from 1 Oct · 45 days old' },
              },
              {
                asset: { id: 3, name: 'ALPHA', symbol: 'ALPHA' },
                fresh: { state: 'fresh', words: null },
              },
              { asset: { id: 4, name: 'Odd' }, fresh: { state: 'old', words: { paise: 5 } } },
            ],
          },
          { hidden: ['pnl', 'qty', 'funds', 'orders'] }
        )
      ),
      '/family/api/portfolio': ok(portfolio({ hidden: ['pnl', 'qty', 'funds', 'orders'] })),
    })
    mount('/family/portfolio?tab=2')
    const holdings = await screen.findByRole('list', { name: 'Holdings' })
    const ages = within(holdings).getAllByTestId('holding-age')
    expect(ages.map((age) => age.textContent)).toEqual([
      'NAV of 21 Oct',
      'Old price: Value from 1 Oct · 45 days old',
      'Old price: Old price',
    ])
    // an old price carries an icon and the word, never colour alone (rule 6)
    expect(ages[0].querySelector('svg')).toBeNull()
    expect(ages[1].querySelector('svg')).not.toBeNull()
    expect(ages[1].hasAttribute('data-old')).toBe(true)
    expect(holdings.textContent).not.toMatch(/₹|\d{3,}/)
    expect(holdingsOf({ rows: [{ asset: { id: 9, name: 'X' } }] })).toEqual([
      { key: '9', name: 'X', symbol: null, age: null, old: false },
    ])
  })

  it('marks the selected tab by weight and a check, never by colour alone (rule 6)', async () => {
    routeFetch({
      '/family/api/portfolio/tabs/2': ok(tabAnswer(2, { rows: [holdingRow('ALPHA')] })),
      '/family/api/portfolio': ok(portfolio()),
    })
    mount('/family/portfolio?tab=2')
    await screen.findByRole('list', { name: 'Holdings' })
    const tabs = screen.getAllByRole('tab')
    const chosen = tabs.filter((tab) => tab.getAttribute('aria-selected') === 'true')
    expect(chosen).toHaveLength(1)
    for (const tab of tabs) {
      const selected = tab.getAttribute('aria-selected') === 'true'
      expect(tab.querySelector('[data-mark="selected"]') !== null).toBe(selected)
      expect(tab.className.includes('font-bold')).toBe(selected)
    }
  })

  it('has no way to change anything', async () => {
    const router = routeFetch({
      '/family/api/portfolio/tabs/1': ok(tabAnswer(1, { rows: [holdingRow('ALPHA')] })),
      '/family/api/portfolio': ok(portfolio()),
    })
    mount()
    await screen.findByRole('list', { name: 'Holdings' })
    for (const button of [...screen.queryAllByRole('button'), ...screen.getAllByRole('tab')]) {
      const name = button.getAttribute('aria-label') ?? button.textContent ?? ''
      expect(name).not.toMatch(
        /new tab|add|import|customi[sz]e|settings|delete|edit|buy|sell|rename/i
      )
    }
    expect(router.calls.every((call) => call.method === 'GET')).toBe(true)
    expect(router.urls().every((url) => url.startsWith('/family/api/'))).toBe(true)
  })

  it('changes tab and reads that tab', async () => {
    const router = routeFetch({
      '/family/api/portfolio/tabs/1': ok(tabAnswer(1, { rows: [holdingRow('ALPHA')] })),
      '/family/api/portfolio/tabs/2': ok(tabAnswer(2, { rows: [holdingRow('BETA')] })),
      '/family/api/portfolio': ok(portfolio()),
    })
    mount()
    await screen.findByText('ALPHA')
    await userEvent.click(screen.getByRole('tab', { name: /Safe/ }))
    await screen.findByText('BETA')
    expect(router.urls()).toContain('/family/api/portfolio/tabs/2')
  })

  it('says it is a read at a time, never Live, and gives the service words', async () => {
    routeFetch({
      '/family/api/portfolio/tabs/1': ok(tabAnswer(1, { rows: [] })),
      '/family/api/portfolio': ok(
        portfolio({
          state: 'unreachable',
          words: 'The account cannot be read right now; prices still move.',
        })
      ),
    })
    mount()
    expect(await screen.findByText(/cannot be read right now/)).toBeTruthy()
    expect((await screen.findAllByText(/Portfolios? from \d\d:\d\d:\d\d/)).length).toBeGreaterThan(
      0
    )
    expect(screen.queryByText(/^Live$/)).toBeNull()
  })

  it('says Not shared with you for a tab no longer shared', async () => {
    routeFetch({
      '/family/api/portfolio/tabs/1': ok(tabAnswer(1, null, { state: 'not_shared' })),
      '/family/api/portfolio': ok(portfolio()),
    })
    mount()
    expect(await screen.findAllByText('Not shared with you.')).not.toHaveLength(0)
  })
})

describe('portfolioCall base path option', () => {
  it('sends to the base it is given, and to the owner prefix when none is given', async () => {
    vi.resetModules()
    const get = vi.fn().mockResolvedValue({
      data: { status: 'success', enabled: true, data: { tab: 1 } },
    })
    vi.doMock('@/api/client', () => ({ webClient: { get, request: vi.fn() } }))
    const { portfolioCall } = await import('@/sudarshan/portfolio/api')
    await portfolioCall('tab_get', { id: 3 } as never)
    await portfolioCall('tab_get', { id: 3 } as never, undefined, { base: '/family/api/portfolio' })
    expect(get.mock.calls[0][0]).toBe('/sudarshan/portfolio/api/tabs/3')
    expect(get.mock.calls[1][0]).toBe('/family/api/portfolio/tabs/3')
    vi.doUnmock('@/api/client')
  })
})
