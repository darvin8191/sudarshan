/**
 * The Overview of a custom tab in jsdom (M7.23). Pinned: Summary, Today, holdings as cards and as a
 * table, top movers; "No price yet" and "not known yet" are words, never 0; an old NAV carries a
 * clock and the word; "Real-time" appears only once a tick newer than the read arrives.
 */
import { QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
const api = vi.hoisted(() => ({ call: vi.fn() }))
vi.mock('../api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api')>()),
  portfolioCall: api.call,
  getFo: (id: number) => api.call('fo_get', { id }),
}))
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket: null }),
}))
vi.mock('@/sudarshan/dashboard/MarketCalendar', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/dashboard/MarketCalendar')>()),
  MarketCalendarSource: () => null,
}))

import { createQueryClient } from '@/app/providers'
import { feed } from '@/test/marketDataHarness'
import { tab } from '../sheets/fixtures'
import type { TabView } from '../types'
import { FIXED, report, row, view } from './fixtures'
import { TabOverview } from './Overview'

/** A tab with no futures or options in it. */
const NO_FO = { contracts: [], positions: [], closed: [], entries: [] }

function show(data: object, part: 'overview' | 'holdings' = 'overview') {
  api.call.mockImplementation(async (op: string) => {
    if (op === 'tab_get') return { enabled: true, data }
    if (op === 'fo_get') return { enabled: true, data: NO_FO }
    throw new Error(`unexpected op ${op}`)
  })
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter>
        <TabOverview tab={tab(2, 'Gold')} part={part} onAdd={() => {}} onImport={() => {}} />
      </MemoryRouter>
    </QueryClientProvider>
  )
}

beforeEach(() => {
  api.call.mockReset()
  feed.reset()
})

describe('the Overview', () => {
  it('shows the Summary and Today with signs, arrows and the read time', async () => {
    show(
      view([
        row(1, 'Alpha', { price: 1_100_000 }), // value 1,100 on cost 900
        row(2, 'Beta', { price: 900_000 }), // value 900 on cost 900
      ])
    )
    const summary = await screen.findByRole('region', { name: 'Summary' })
    expect(within(summary).getByText('₹2,000.00')).toBeTruthy() // value, in Khand
    expect(within(summary).getByText('Invested in current holdings ₹1,800.00')).toBeTruthy()
    expect(within(summary).getAllByText('+₹200.00')).toHaveLength(2) // overall gain and unrealised
    const today = screen.getByRole('region', { name: 'Today' })
    expect(within(today).getByText('+₹20.00')).toBeTruthy() // +110 and −90 against yesterday's close
    expect(screen.getByText('Read 10:41:05')).toBeTruthy()
    expect(screen.queryByText('Real-time')).toBeNull() // no tick yet
  })

  it('says Today is not known yet, and a holding has no price yet, never a zero', async () => {
    show(
      view([
        row(1, 'Alpha', { prev: null }),
        row(2, 'Gamma', { price: null, prev: null, day: null }),
      ])
    )
    await screen.findByRole('region', { name: 'Summary' })
    const today = screen.getByRole('region', { name: 'Today' })
    expect(within(today).getByText('Today: not known yet')).toBeTruthy()
    const cards = screen.getByRole('list', { name: 'Holdings cards' })
    expect(within(cards).getAllByText('No price yet').length).toBeGreaterThan(0)
    expect(within(cards).getAllByText('Not known yet').length).toBeGreaterThan(0)
    expect(screen.getByText('1 holding has no price yet and is counted at cost.')).toBeTruthy()
  })

  it('shows net worth and each loan with its age when the tab has a loan', async () => {
    const loans = [
      {
        asset_id: 9,
        name: 'Home loan',
        outstanding_paise: 150_000,
        day: 20260901,
        state: 'owing' as const,
        words: null,
        fresh: { state: 'old' as const, words: 'Balance from 1 Sep · 55 days old' },
      },
    ]
    show({
      ...view([row(1, 'Alpha', { price: 1_100_000 })]),
      fixed: { ...FIXED, liabilities_paise: 150_000 },
      liabilities: loans,
    })
    const summary = await screen.findByRole('region', { name: 'Summary' })
    expect(within(summary).getByText(/Net worth/).textContent).toContain('−₹400.00') // 1,100 − 1,500
    expect(within(summary).getByText(/after loans of ₹1,500.00/)).toBeTruthy()
    const list = within(summary).getByRole('list', { name: 'Loans' })
    expect(within(list).getByText('Home loan')).toBeTruthy()
    expect(within(list).getByText('₹1,500.00')).toBeTruthy()
    expect(within(list).getByText(/Old ·/)).toBeTruthy()
    expect(within(list).getByText(/55 days old/)).toBeTruthy()
    // A return figure never moves for a loan: the overall gain is still +200.
    expect(within(summary).getAllByText('+₹200.00')).toHaveLength(2)
  })

  it('shows no net worth line and no loans list on a tab without a loan', async () => {
    show(view([row(1, 'Alpha', { price: 1_100_000 })]))
    const summary = await screen.findByRole('region', { name: 'Summary' })
    expect(within(summary).queryByText(/Net worth/)).toBeNull()
    expect(within(summary).queryByRole('list', { name: 'Loans' })).toBeNull()
  })

  it('lists the old values in the Notes widget, and Update opens the price sheet', async () => {
    const data = view([row(1, 'Alpha', { price: 1_100_000 })])
    show({
      ...data,
      layout: { ...data.layout, spec: { ...data.layout.spec, widgets: ['summary', 'notes'] } },
      assets: [
        { id: 3, kind: 'manual', name: 'Gold coin', unit_label: 'g', asset_class: 'gold' },
      ] as unknown as TabView['assets'],
      notes: [
        {
          asset_id: 3,
          name: 'Gold coin',
          kind: 'manual',
          words: 'Value from 12 Sep · 45 days old',
          price_day: 20260912,
        },
        {
          asset_id: 4,
          name: 'Some Fund',
          kind: 'nav',
          words: 'NAV of 21 Oct; AMFI has not published a newer one.',
          price_day: 20261021,
        },
      ],
    })
    const notes = await screen.findByRole('region', { name: 'Notes on prices' })
    expect(within(notes).getAllByText(/Old ·/)).toHaveLength(2)
    expect(within(notes).getByText(/45 days old/)).toBeTruthy()
    await userEvent.click(within(notes).getByRole('button', { name: 'Update Gold coin' }))
    expect(await screen.findByText('Update the value')).toBeTruthy()
    expect(screen.getByLabelText('Value (₹ per g)')).toBeTruthy()
  })

  it('opens the NAV sheet from an old NAV, not the value sheet, and has no notes on a past day', async () => {
    const data = view([row(1, 'Alpha', { price: 1_100_000 })])
    const notes = [
      {
        asset_id: 4,
        name: 'Some Fund',
        kind: 'nav' as const,
        words: 'NAV of 21 Oct; AMFI has not published a newer one.',
        price_day: 20261021,
      },
    ]
    const layout = { ...data.layout, spec: { ...data.layout.spec, widgets: ['summary', 'notes'] } }
    const { unmount } = show({ ...data, layout, notes })
    const region = await screen.findByRole('region', { name: 'Notes on prices' })
    await userEvent.click(within(region).getByRole('button', { name: 'Update Some Fund' }))
    expect(await screen.findByText('Enter the NAV')).toBeTruthy()
    expect(screen.getByLabelText('NAV (₹ per unit)')).toBeTruthy()
    expect(screen.queryByText('Update the value')).toBeNull()
    unmount()
    show({ ...data, layout, notes, as_of: 20260912 })
    await screen.findByRole('region', { name: 'Summary' })
    expect(screen.queryByRole('region', { name: 'Notes on prices' })).toBeNull()
  })

  it('says every value is current when the Notes widget is on and nothing is old', async () => {
    const data = view([row(1, 'Alpha', { price: 1_100_000 })])
    show({
      ...data,
      layout: { ...data.layout, spec: { ...data.layout.spec, widgets: ['notes'] } },
    })
    const notes = await screen.findByRole('region', { name: 'Notes on prices' })
    expect(within(notes).getByText('Every value on this tab is current.')).toBeTruthy()
  })

  it('opens the balance sheet from a loan', async () => {
    const data = view([row(1, 'Alpha', { price: 1_100_000 })])
    show({
      ...data,
      fixed: { ...FIXED, liabilities_paise: 150_000 },
      liabilities: [
        {
          asset_id: 9,
          name: 'Home loan',
          outstanding_paise: 150_000,
          day: 20261001,
          state: 'owing' as const,
          words: null,
          fresh: { state: 'fresh', words: 'Balance from 1 Oct · 25 days old' },
        },
      ],
    })
    const loans = await screen.findByRole('list', { name: 'Loans' })
    await userEvent.click(within(loans).getByRole('button', { name: 'Update' }))
    expect(await screen.findByText('Update the balance')).toBeTruthy()
    expect(screen.getByLabelText('Outstanding balance (₹)')).toBeTruthy()
  })

  it('lists loans that are on no tab and moves one to this tab with its version', async () => {
    const data = view([row(1, 'Alpha', { price: 1_100_000 })])
    const loose = {
      asset_id: 12,
      name: 'Car loan',
      outstanding_paise: 400_000,
      day: 20261102,
      state: 'owing' as const,
      words: null,
      fresh: { state: 'fresh' as const, words: 'Balance from 2 Nov · 8 days old' },
    }
    api.call.mockImplementation(async (op: string) => {
      if (op === 'tab_get') return { enabled: true, data: { ...data, loose_loans: [loose] } }
      if (op === 'loan_move') return { enabled: true, data: { id: 12 } }
      throw new Error(`unexpected op ${op}`)
    })
    render(
      <QueryClientProvider client={createQueryClient()}>
        <MemoryRouter>
          <TabOverview tab={tab(2, 'Gold')} part="overview" onAdd={() => {}} onImport={() => {}} />
        </MemoryRouter>
      </QueryClientProvider>
    )
    const list = await screen.findByRole('list', { name: 'Loans not on a tab' })
    expect(screen.getAllByText('Loans not on a tab').length).toBeGreaterThan(0)
    expect(within(list).getByText('Car loan')).toBeTruthy()
    expect(within(list).getByText(/₹4,000.00/)).toBeTruthy()
    await userEvent.click(within(list).getByRole('button', { name: 'Move Car loan to a tab' }))
    await waitFor(() =>
      expect(api.call).toHaveBeenCalledWith('loan_move', {
        id: 12,
        tab_id: data.tab.id,
        version: data.tab.version,
      })
    )
  })

  it('says the loans are hidden while a filter narrows the tab, and shows loans with words', async () => {
    const data = view([row(1, 'Alpha', { price: 1_100_000 })])
    show({ ...data, loans_hidden: true })
    expect(await screen.findByText(/Loans and net worth are for the whole tab/)).toBeTruthy()
    show({
      ...data,
      liabilities: [
        {
          asset_id: 9,
          name: 'Spare loan',
          outstanding_paise: 0,
          day: 20261001,
          state: 'zero',
          words: 'Entered at 0, so it lowers nothing. Update the balance once you owe something.',
          fresh: { state: 'fresh', words: 'Balance from 1 Oct' },
        },
        {
          asset_id: 10,
          name: 'Car loan',
          outstanding_paise: 0,
          day: 20261231,
          state: 'later',
          words: 'Its balance starts on 31 Dec. It lowers net worth from that day, not before.',
          fresh: { state: 'fresh', words: null },
        },
      ],
    })
    const loans = await screen.findByRole('list', { name: 'Loans' })
    expect(within(loans).getByText(/Entered at 0, so it lowers nothing/)).toBeTruthy()
    expect(within(loans).getByText(/Its balance starts on 31 Dec/)).toBeTruthy()
    expect(within(loans).queryByText('₹0.00')).toBeNull() // no amount drawn for either
  })

  it('marks an old NAV with a clock and the word Old', async () => {
    show(
      view([
        row(3, 'Fund', {
          kind: 'mf',
          fresh: { state: 'old', words: 'NAV of 21 Oct; AMFI has not published a newer one.' },
          mode: 'pending',
        }),
      ])
    )
    const cards = await screen.findByRole('list', { name: 'Holdings cards' })
    expect(within(cards).getByText(/Old ·/)).toBeTruthy()
    expect(within(cards).getByText(/NAV of 21 Oct/)).toBeTruthy()
    expect(within(cards).getByText('Waiting for the NAV')).toBeTruthy()
  })

  it('lists the best and worst movers', async () => {
    show(view([row(1, 'Alpha', { price: 1_100_000 }), row(2, 'Beta', { price: 900_000 })]))
    const movers = await screen.findByRole('region', { name: 'Top movers' })
    expect(
      within(within(movers).getByRole('list', { name: 'Best today' })).getByText('Alpha')
    ).toBeTruthy()
    expect(
      within(within(movers).getByRole('list', { name: 'Worst today' })).getByText('Beta')
    ).toBeTruthy()
  })

  it('draws a table with the layout columns beside the cards', async () => {
    show(view([row(1, 'Alpha')]), 'holdings')
    const table = await screen.findByRole('table')
    expect(
      within(table)
        .getAllByRole('columnheader')
        .map((c) => c.textContent)
    ).toEqual(['Name', 'Quantity', 'Average cost', 'Price', 'Today', 'Value', 'Gain', 'Weight'])
    expect(screen.queryByRole('region', { name: 'Summary' })).toBeNull() // Holdings part only
  })

  it('moves with a tick newer than the read, and then says Real-time', async () => {
    show(view([row(1, 'ALPHA', { symbol: 'ALPHA' })]))
    await screen.findByRole('region', { name: 'Summary' })
    act(() => feed.push('ALPHA', 'NSE', { ltp: 110 })) // 10 units: value 1,100
    await waitFor(() => expect(screen.getAllByText('Real-time').length).toBeGreaterThan(0))
    const summary = screen.getByRole('region', { name: 'Summary' })
    expect(within(summary).getByText('₹1,100.00')).toBeTruthy()
  })

  it('says what to do on an empty tab', async () => {
    show(view([]))
    expect(await screen.findByText('Nothing here yet. Add an entry or import a file.')).toBeTruthy()
  })

  describe('allocation and filters', () => {
    const layout = (widgets: string[]) => ({
      ...view([]).layout,
      spec: { ...view([]).layout.spec, widgets },
    })
    const slices = {
      class: [
        { key: 'equity', label: 'Equity', value_paise: 60_000, pct: '60.0000', holdings: 1 },
        { key: 'gold', label: 'Gold and silver', value_paise: 40_000, pct: '40.0000', holdings: 1 },
      ],
    }

    function serveFiltered(rows: ReturnType<typeof row>[], extra: object = {}) {
      api.call.mockImplementation(
        async (op: string, args: { classes?: string[]; as_of?: number }) => {
          if (op !== 'tab_get') throw new Error(op)
          const keep = args.classes?.length
            ? rows.filter((r) => r.asset.asset_class === args.classes?.[0])
            : rows
          return {
            enabled: true,
            data: view(keep, {
              layout: layout(['allocation', 'holdings']),
              allocation: slices as never,
              as_of: args.as_of ?? null,
              ...extra,
            }),
          }
        }
      )
      return render(
        <QueryClientProvider client={createQueryClient()}>
          <MemoryRouter>
            <TabOverview
              tab={tab(2, 'Gold')}
              part="overview"
              onAdd={() => {}}
              onImport={() => {}}
            />
          </MemoryRouter>
        </QueryClientProvider>
      )
    }

    const gold = () => {
      const r = row(2, 'Bar', { price: 900_000 })
      r.asset.asset_class = 'gold'
      return r
    }

    it('a tap on a bar reads the tab again with that class', async () => {
      serveFiltered([row(1, 'Alpha'), gold()])
      await userEvent.click(await screen.findByRole('button', { name: /Gold and silver/ }))
      await waitFor(() =>
        expect(api.call).toHaveBeenLastCalledWith('tab_get', { id: 2, classes: ['gold'] })
      )
      const cards = await screen.findByRole('list', { name: 'Holdings cards' })
      await waitFor(() => expect(within(cards).queryByText('Alpha')).toBeNull())
      expect(within(cards).getByText('Bar')).toBeTruthy()
      expect(
        within(screen.getByRole('list', { name: 'Allocation by class' }))
          .getByRole('button', { name: /Gold and silver/ })
          .getAttribute('aria-pressed')
      ).toBe('true')
    })

    it('says so, with a way out, when nothing matches', async () => {
      serveFiltered([row(1, 'Alpha')])
      await userEvent.click(await screen.findByRole('button', { name: /Gold and silver/ }))
      expect(await screen.findByText('No holding matches these filters.')).toBeTruthy()
      await userEvent.click(screen.getAllByRole('button', { name: 'Clear filters' })[0])
      expect(await screen.findByRole('list', { name: 'Holdings cards' })).toBeTruthy()
    })

    it('as of a date reads with the day and says value on that day is not known', async () => {
      serveFiltered([row(1, 'Alpha', { price: null, day: null })])
      await userEvent.click(await screen.findByRole('button', { name: /Filters/ }))
      await userEvent.type(screen.getByLabelText('As of a date'), '2026-09-12')
      await waitFor(() =>
        expect(api.call).toHaveBeenLastCalledWith('tab_get', { id: 2, as_of: 20260912 })
      )
      expect(await screen.findByText(/Value on that day is not known/)).toBeTruthy()
      expect(screen.getByText('Value as on 12 Sep 2026')).toBeTruthy()
      expect(screen.queryByText('Real-time')).toBeNull()
    })
  })

  describe('the performance widgets', () => {
    function serveWith(widgets: string[], performance: () => unknown) {
      const data = view([row(1, 'Alpha')])
      data.layout.spec.widgets = widgets as never
      api.call.mockImplementation(async (op: string) => {
        if (op === 'tab_get') return { enabled: true, data }
        if (op === 'performance') return { enabled: true, data: performance() }
        throw new Error(`unexpected op ${op}`)
      })
      return render(
        <QueryClientProvider client={createQueryClient()}>
          <MemoryRouter>
            <TabOverview
              tab={tab(2, 'Gold')}
              part="overview"
              onAdd={() => {}}
              onImport={() => {}}
            />
          </MemoryRouter>
        </QueryClientProvider>
      )
    }

    it('draws the return and the income where the layout puts them', async () => {
      serveWith(['summary', 'performance', 'income'], report)
      expect(await screen.findByRole('region', { name: 'Performance' })).toBeTruthy()
      expect(screen.getByRole('region', { name: 'Income' })).toBeTruthy()
      expect(screen.queryByRole('region', { name: 'Value against money put in' })).toBeNull()
    })

    it('says in words when the figures cannot be read, and tries again on request', async () => {
      let n = 0
      serveWith(['performance'], () => {
        n += 1
        if (n === 1) throw new Error('down')
        return report()
      })
      await userEvent.click(await screen.findByRole('button', { name: 'Try again' }))
      expect(await screen.findByRole('region', { name: 'Performance' })).toBeTruthy()
    })
  })

  describe('layout grouping and the default saved view', () => {
    const asset = (r: ReturnType<typeof row>, patch: object) => ({
      ...r,
      asset: { ...r.asset, ...patch },
    })
    function serveLayout(data: ReturnType<typeof view>, customizing = false) {
      api.call.mockImplementation(async (op: string) => {
        if (op === 'tab_get') return { enabled: true, data }
        throw new Error(`unexpected op ${op}`)
      })
      return render(
        <QueryClientProvider client={createQueryClient()}>
          <MemoryRouter>
            <TabOverview
              tab={tab(2, 'Gold')}
              part="holdings"
              customizing={customizing}
              onAdd={() => {}}
              onImport={() => {}}
            />
          </MemoryRouter>
        </QueryClientProvider>
      )
    }

    it('lists the holdings under a heading for each group of the layout', async () => {
      const data = view([
        asset(row(1, 'Alpha'), { asset_class: 'equity' }),
        asset(row(2, 'Bar'), { asset_class: 'gold' }),
      ])
      data.layout.spec.group = 'class'
      serveLayout(data)
      expect(await screen.findByRole('region', { name: 'Equity' })).toBeTruthy()
      expect(screen.getByRole('region', { name: 'Gold and silver' })).toBeTruthy()
    })

    it('opens with the default saved view: its filters, its sort, group and columns', async () => {
      const data = view([asset(row(1, 'Alpha'), { asset_class: 'equity' })])
      data.views = [
        {
          id: 9,
          tab_id: 2,
          name: 'Long term',
          is_default: true,
          version: 1,
          spec: {
            filters: { accounts: [], classes: ['equity'], tags: [], held: 'over', as_of: null },
            sort: 'name',
            group: 'class',
            columns: ['name'],
          },
        },
      ]
      serveLayout(data)
      await waitFor(() =>
        expect(api.call).toHaveBeenCalledWith('tab_get', {
          id: 2,
          classes: ['equity'],
          held: 'over',
        })
      )
      expect(await screen.findByText('Long term')).toBeTruthy() // "View: Long term"
      expect(screen.getByRole('button', { name: 'Back to the layout' })).toBeTruthy()
    })

    it('opens the Customize sheet when the address asks for it', async () => {
      serveLayout(view([row(1, 'Alpha')]), true)
      expect(await screen.findByRole('dialog', { name: /Customize/ })).toBeTruthy()
    })
  })
})

describe('futures and options', () => {
  it('stand under the holdings of a tab in use, and on no day in the past', async () => {
    show(view([row(1, 'Alpha')]))
    const wait = { timeout: 5000 } // two reads and two draws: more than a second on a busy machine
    expect(await screen.findByRole('region', { name: 'Futures and options' }, wait)).toBeTruthy()
    expect(api.call).toHaveBeenCalledWith('fo_get', { id: 2 })
  })

  it('are left out of a view of a day in the past', async () => {
    show({ ...view([row(1, 'Alpha')]), as_of: 20261001 })
    await screen.findByText('Value as on 1 Oct 2026')
    expect(screen.queryByRole('region', { name: 'Futures and options' })).toBeNull()
  })
})
