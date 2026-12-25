/**
 * The Upstox tab's Allocation and Performance views (M7.15) in jsdom, the bridge a stand-in that
 * answers as the contract says. Pinned: the bars are worked out from the holdings and move with
 * a tick, "Real-time" shows only once ticks arrive, a holding with no class is said as not
 * classified (never guessed), the return says it is a closing record's and not real-time, a
 * share with no purchase in the history is listed as not counted, a read that fails or waits
 * says so in words with no zero in its place, and neither view has an order button.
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
  saveTaxInput: (args: object) => api.call('tax_input_set', args),
  deleteTaxInput: (args: object) => api.call('tax_input_delete', args),
}))
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({
    playAlertSound: () => {},
    socket: { on: () => {}, off: () => {} },
  }),
}))
vi.mock('@/sudarshan/dashboard/MarketCalendar', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/dashboard/MarketCalendar')>()),
  MarketCalendarSource: () => null,
}))

import { createQueryClient } from '@/app/providers'
import { useThemeStore } from '@/stores/themeStore'
import { feed } from '@/test/marketDataHarness'
import { PortfolioError } from '../api'
import type { UpstoxAllocation, UpstoxEodDay, UpstoxHistory, UpstoxPerformance } from '../types'
import { unclassifiedWords } from './AllocationView'
import { holding, READ_AT } from './fixtures'
import { HistoryView } from './HistoryView'
import { closeWords, VALUE_LINE_WORDS, valueLineCaption } from './PerformanceView'
import { UpstoxTab } from './UpstoxTab'

// INFY: 10 at 1,500 is 15,000. TCS: 5 at 1,000 is 5,000.
const INFY = holding()
const TCS = holding({
  instrument_key: 'NSE_EQ|INE000B00002',
  symbol: 'TCS',
  name: 'Tata Consultancy Services',
  isin: 'INE000B00002',
  qty_u: 5_000_000,
  avg_price_u: 9_000_000,
  last_price_u: 10_000_000,
  close_price_u: 10_000_000,
  pnl_paise: 50_000,
})
const BOOK = { holdings: { state: 'ok', read_at: READ_AT, note: null, data: [INFY, TCS] } }
const CLASSES: UpstoxAllocation = {
  state: 'ok',
  read_at: READ_AT,
  note: null,
  classes: [
    { instrument_key: INFY.instrument_key, asset_class: 'equity', sector: 'IT' },
    { instrument_key: TCS.instrument_key, asset_class: null, sector: null },
  ],
  allocation: { class: [], sector: [] },
}
const figure = { beta: null, correlation: null, excess_pct: null, stat_days: 0, stat_note: null }
const REPORT: UpstoxPerformance = {
  state: 'ok',
  note: null,
  from: 20240401,
  read_at: READ_AT,
  data: {
    valuation_day: 20261023,
    first_flow_day: 20251023,
    value_paise: 3_300_000,
    money_in_paise: 3_000_000,
    money_out_paise: 0,
    fee_paise: 0,
    net_put_in_paise: 3_000_000,
    total_gain_paise: 300_000,
    absolute_return_pct: '10.0000',
    xirr: { state: 'shown', pct: '10.0000', from_day: null, words: null },
    twr: {
      start_day: 20261022,
      pct: '-1.2500',
      annualised_pct: null,
      words: 'TWR since 22 Oct 2026',
    },
    benchmarks: [
      {
        benchmark: 'nifty50',
        label: 'NIFTY 50',
        value_paise: 3_150_000,
        xirr_pct: '5.0000',
        twr_pct: null,
        flagged: false,
        words: ['Dividends not included'],
        ...figure,
      },
    ],
  },
  uncounted: [
    {
      isin: 'INE000Z01011',
      symbol: 'SMALLCO',
      name: 'Small Company',
      qty_u: 3_000_000,
      value_paise: 27_000,
    },
  ],
  uncounted_value_paise: 27_000,
  words: ['Shares and ETFs only, from Upstox’s trade history since 1 Apr 2024.'],
}

/** Closing records: 2, 3 and 4 Dec 2026, the middle one with its holdings not read. */
const closing = (day: number, value: number | null, cost: number | null): UpstoxEodDay => ({
  day,
  read_at: READ_AT,
  holdings_value_paise: value,
  holdings_cost_paise: cost,
  positions_pnl_paise: 0,
  not_read: [],
  provisional: false,
  late: false,
})
const HISTORY: UpstoxHistory = {
  days: [
    closing(20261204, 2_100_000, 1_800_000),
    closing(20261202, 1_900_000, 1_800_000),
    closing(20261203, null, null),
  ],
  note: null,
}

function serve(over: Partial<Record<string, () => unknown>> = {}) {
  const answers: Record<string, () => unknown> = {
    upstox_book: () => BOOK,
    upstox_allocation: () => CLASSES,
    upstox_performance: () => REPORT,
    upstox_history: () => HISTORY,
    ...over,
  }
  api.call.mockImplementation(async (op: string) => {
    const answer = answers[op]
    if (!answer) throw new Error(`unexpected op ${op}`)
    return { enabled: true, data: answer() }
  })
}

function show(view: 'allocation' | 'performance') {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter>
        <UpstoxTab view={view} onView={() => {}} />
      </MemoryRouter>
    </QueryClientProvider>
  )
}

const bars = (name: string) =>
  within(screen.getByRole('list', { name }))
    .getAllByRole('listitem')
    .map((li) => li.textContent)

beforeEach(() => {
  api.call.mockReset()
  feed.reset()
  useThemeStore.setState({ appMode: 'live' })
})

describe('the parts of the Upstox tab', () => {
  it('offers Allocation and Performance beside the six it had', async () => {
    serve()
    show('allocation')
    const names = screen.getAllByRole('tab').map((t) => t.textContent)
    expect(names).toEqual([
      'Holdings',
      'Positions',
      'Funds',
      'Allocation',
      'Performance',
      'History',
      'Trades',
      'P&L',
    ])
  })
})

describe('Allocation', () => {
  it('draws the bars by class from the holdings and says what is not classified', async () => {
    serve()
    show('allocation')
    await screen.findByRole('list', { name: 'Allocation by class' })
    expect(bars('Allocation by class')).toEqual([
      'Equity75.00%₹15,000.00 · 1 holding',
      'Not classified25.00%₹5,000.00 · 1 holding',
    ])
    // v0.16.0 phone review L5: a name is never cut ("E.." at 320 px with Larger text); where it
    // and its figures do not fit on one line, the figures go under it.
    const name = within(screen.getByRole('list', { name: 'Allocation by class' })).getByText(
      'Not classified'
    )
    expect(name).not.toHaveClass('truncate')
    expect(name.parentElement).toHaveClass('flex-wrap')
    expect(screen.getByText('₹20,000.00')).toBeTruthy()
    expect(screen.getByText('Read 10:41:05')).toBeTruthy()
    expect(screen.getByText(unclassifiedWords(1, true))).toBeTruthy()
    // It reads the holdings as the Holdings view does, and the classes once.
    expect(api.call).toHaveBeenCalledWith('upstox_book', {
      parts: ['holdings'],
      max_age: undefined,
    })
    expect(api.call.mock.calls.filter(([op]) => op === 'upstox_allocation').length).toBe(1)
    await userEvent.click(screen.getByRole('button', { name: 'Sector' }))
    expect(bars('Allocation by sector')).toEqual([
      'IT75.00%₹15,000.00 · 1 holding',
      'No sector set25.00%₹5,000.00 · 1 holding',
    ])
    expect(screen.getByRole('button', { name: 'Sector' }).getAttribute('aria-pressed')).toBe('true')
  })

  it('moves the bars with a tick, and says Real-time only once ticks arrive', async () => {
    serve()
    show('allocation')
    await screen.findByRole('list', { name: 'Allocation by class' })
    expect(screen.queryByText('Real-time')).toBeNull()
    act(() => feed.push('INFY', 'NSE', { ltp: 500 }))
    // INFY is now 10 at 500: 5,000 of 10,000, level with TCS; equal bars go by label.
    await waitFor(() =>
      expect(bars('Allocation by class')).toEqual([
        'Equity50.00%₹5,000.00 · 1 holding',
        'Not classified50.00%₹5,000.00 · 1 holding',
      ])
    )
    expect(screen.getByText('₹10,000.00')).toBeTruthy()
    expect(screen.getAllByText('Real-time').length).toBe(1)
  })

  it('is read-only: no order button anywhere', async () => {
    serve()
    show('allocation')
    await screen.findByRole('list', { name: 'Allocation by class' })
    expect(screen.queryByRole('button', { name: /buy|sell|exit|order/i })).toBeNull()
  })

  it('says so in words when the classes cannot be read, and draws no bar', async () => {
    const words = 'Your portfolio is not available just now. Try again in a minute.'
    serve({
      upstox_allocation: () => {
        throw new PortfolioError({ code: 'unavailable', message: words, entryId: null })
      },
    })
    show('allocation')
    expect(await screen.findByText(words)).toBeTruthy()
    expect(screen.queryByRole('list', { name: 'Allocation by class' })).toBeNull()
    expect(screen.queryByText(/Not classified/)).toBeNull() // unread is not unclassified
    expect(screen.getByRole('button', { name: 'Try again' })).toBeTruthy()
  })

  it('shows the service sentence, and no zero, when the holdings were not read', async () => {
    const words = 'Upstox did not answer.'
    serve({
      upstox_book: () => ({
        holdings: { state: 'unavailable', read_at: null, note: words, data: null },
      }),
    })
    show('allocation')
    expect(await screen.findByText(words)).toBeTruthy()
    expect(screen.queryByText(/₹0/)).toBeNull()
  })
})

describe('the class and sector of a holding, set from Allocation (N8.1)', () => {
  /** The service's classes, which follow what was saved. */
  function serveSaving(save: (args: Record<string, unknown>) => void = () => {}) {
    let classes = CLASSES.classes
    serve({ upstox_allocation: () => ({ ...CLASSES, classes }) })
    const answers = api.call.getMockImplementation() as (op: string) => Promise<unknown>
    api.call.mockImplementation(async (op: string, args: Record<string, unknown>) => {
      if (op !== 'upstox_classify') return answers(op)
      save(args)
      classes = classes.map((c) =>
        c.instrument_key === args.instrument_key
          ? { ...c, asset_class: args.asset_class as 'equity', sector: args.sector as string }
          : c
      )
      return { enabled: true, data: {} }
    })
  }
  const rowOf = (symbol: string) =>
    within(screen.getByRole('region', { name: 'Class and sector of each holding' })).getByRole(
      'button',
      { name: new RegExp(`^${symbol}`) }
    )
  const sent = () => api.call.mock.calls.filter(([op]) => op === 'upstox_classify')

  it('lists each holding with its class in words, the unclassified one first', async () => {
    serveSaving()
    show('allocation')
    await screen.findByRole('list', { name: 'Allocation by class' })
    const rows = within(
      screen.getByRole('region', { name: 'Class and sector of each holding' })
    ).getAllByRole('button')
    expect(rows.map((row) => row.textContent)).toEqual([
      'TCSNot classifiedSet',
      'INFYEquity · ITChange',
    ])
    for (const row of rows) expect(row).toHaveClass('min-h-12')
  })

  it('asks for a class before it saves, then saves once and moves the bars at once', async () => {
    serveSaving()
    show('allocation')
    await screen.findByRole('list', { name: 'Allocation by class' })
    await userEvent.click(rowOf('TCS'))
    // Review M7: the holding is the title, whole; "Class and sector" is the line under it.
    const sheet = screen.getByRole('dialog', { name: 'TCS' })
    expect(within(sheet).getByRole('heading', { name: 'TCS' })).toHaveClass('line-clamp-2')
    expect(sheet).toHaveTextContent(/^TCSClass and sector/)
    await userEvent.click(within(sheet).getByRole('button', { name: 'Save' }))
    expect(within(sheet).getByRole('alert')).toHaveTextContent('Pick a class from the list.')
    expect(sent()).toEqual([])
    await userEvent.selectOptions(within(sheet).getByRole('combobox', { name: 'Class' }), 'Equity')
    await userEvent.type(within(sheet).getByLabelText(/^Sector/), ' Energy ')
    await userEvent.dblClick(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(sent()).toEqual([
      [
        'upstox_classify',
        {
          request_id: expect.stringMatching(/.{8,}/),
          instrument_key: TCS.instrument_key,
          asset_class: 'equity',
          sector: 'Energy',
        },
      ],
    ])
    expect(screen.getByText('Saved. Allocation now counts it under Equity, Energy.')).toBeTruthy()
    await waitFor(() =>
      expect(bars('Allocation by class')).toEqual(['Equity100.00%₹20,000.00 · 2 holdings'])
    )
    // The other holding is where it was: IT keeps its bar, Energy has its own.
    await userEvent.click(screen.getByRole('button', { name: 'Sector' }))
    expect(bars('Allocation by sector')).toEqual([
      'IT75.00%₹15,000.00 · 1 holding',
      'Energy25.00%₹5,000.00 · 1 holding',
    ])
    expect(rowOf('INFY')).toHaveTextContent('Equity · IT')
    expect(rowOf('TCS')).toHaveTextContent('Equity · Energy')
    expect(screen.queryByText(/no class or sector yet/)).toBeNull()
  })

  it('opens on what the holding has, and an empty sector saves as none', async () => {
    serveSaving()
    show('allocation')
    await screen.findByRole('list', { name: 'Allocation by class' })
    await userEvent.click(rowOf('INFY'))
    const sheet = screen.getByRole('dialog', { name: 'INFY' })
    expect(within(sheet).getByRole('combobox', { name: 'Class' })).toHaveValue('equity')
    const sector = within(sheet).getByLabelText(/^Sector/)
    expect(sector).toHaveValue('IT')
    await userEvent.clear(sector)
    await userEvent.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(sent()).toHaveLength(1))
    expect(sent()[0][1]).toMatchObject({ asset_class: 'equity', sector: null })
    expect(
      await screen.findByText('Saved. Allocation now counts it under Equity, no sector set.')
    ).toBeTruthy()
  })

  // v0.26.0: the tax paper's choice on an ETF, kept apart from its class.
  describe('the tag on an ETF', () => {
    const TAG = 'Equity ETF (taxed like shares)'
    const etf = {
      isin: 'INF204KB14I2',
      name: 'Nifty',
      symbol: 'NIFTYBEES',
      not_equity: null,
      words: null,
      id: null,
      version: null,
    }
    /** The TCS row stands in for an ETF: its class answer carries the tag's state. */
    function serveEtf(change: object = {}) {
      serve({
        upstox_allocation: () => ({
          ...CLASSES,
          classes: CLASSES.classes.map((c) =>
            c.instrument_key === TCS.instrument_key ? { ...c, etf: { ...etf, ...change } } : c
          ),
        }),
      })
      const answers = api.call.getMockImplementation() as (op: string) => Promise<unknown>
      api.call.mockImplementation(async (op: string, args: { row?: { isin?: string } }) => {
        if (op === 'tax_input_set')
          return {
            enabled: true,
            data: { kind: 'equity_etf', row: { ...args.row, id: 9, version: 1 } },
          }
        if (op === 'tax_input_delete' || op === 'upstox_classify')
          return { enabled: true, data: {} }
        return answers(op)
      })
    }
    const of = (op: string) => api.call.mock.calls.filter(([name]) => name === op)

    it('is saved alone when no class is picked, and says what the tax paper does now', async () => {
      serveEtf()
      show('allocation')
      await screen.findByRole('list', { name: 'Allocation by class' })
      await userEvent.click(rowOf('TCS'))
      const sheet = screen.getByRole('dialog', { name: 'TCS' })
      const box = within(sheet).getByRole('checkbox', { name: /^Equity ETF/ })
      expect(box).not.toBeChecked()
      expect(within(sheet).getByText(TAG)).toBeTruthy()
      await userEvent.click(box)
      await userEvent.click(within(sheet).getByRole('button', { name: 'Save' }))
      expect(
        await screen.findByText(
          'Saved. The tax paper now counts it as an equity ETF, taxed like shares.'
        )
      ).toBeTruthy()
      expect(of('tax_input_set')).toEqual([
        [
          'tax_input_set',
          { kind: 'equity_etf', row: { isin: 'INF204KB14I2' }, request_id: expect.any(String) },
        ],
      ])
      expect(of('upstox_classify')).toEqual([]) // nothing was classified for him
    })

    it('comes off with the tick, from the version it was read at', async () => {
      serveEtf({ id: 4, version: 2 })
      show('allocation')
      await screen.findByRole('list', { name: 'Allocation by class' })
      await userEvent.click(rowOf('TCS'))
      const sheet = screen.getByRole('dialog', { name: 'TCS' })
      const box = within(sheet).getByRole('checkbox', { name: /^Equity ETF/ })
      expect(box).toBeChecked()
      await userEvent.click(box)
      await userEvent.click(within(sheet).getByRole('button', { name: 'Save' }))
      expect(
        await screen.findByText('Saved. The tax paper no longer counts it like shares.')
      ).toBeTruthy()
      expect(of('tax_input_delete')).toEqual([
        ['tax_input_delete', { kind: 'equity_etf', id: 4, version: 2 }],
      ])
    })

    it('is not offered on a gold ETF, which says why; a share has no word of it', async () => {
      const words = 'This is a gold ETF by its name or class. Ask your CA.'
      serveEtf({ not_equity: 'gold', words })
      show('allocation')
      await screen.findByRole('list', { name: 'Allocation by class' })
      await userEvent.click(rowOf('TCS'))
      const sheet = screen.getByRole('dialog', { name: 'TCS' })
      expect(within(sheet).getByText(words)).toBeTruthy()
      expect(within(sheet).queryByRole('checkbox')).toBeNull()
      await userEvent.click(within(sheet).getByRole('button', { name: 'Cancel' }))
      await userEvent.click(rowOf('INFY'))
      expect(within(screen.getByRole('dialog', { name: 'INFY' })).queryByText(/ETF/)).toBeNull()
    })
  })

  it('a refusal is said in the sheet in the service words, and the bars stay', async () => {
    const words =
      'Your Upstox holdings could not be read just now, so nothing was saved. Try again in a minute.'
    serveSaving(() => {
      throw new PortfolioError({ code: 'unavailable', message: words, entryId: null })
    })
    show('allocation')
    await screen.findByRole('list', { name: 'Allocation by class' })
    await userEvent.click(rowOf('TCS'))
    const sheet = screen.getByRole('dialog', { name: 'TCS' })
    await userEvent.selectOptions(
      within(sheet).getByRole('combobox', { name: 'Class' }),
      'Gold and silver'
    )
    await userEvent.click(within(sheet).getByRole('button', { name: 'Save' }))
    expect(await within(sheet).findByRole('alert')).toHaveTextContent(words)
    await userEvent.click(within(sheet).getByRole('button', { name: 'Cancel' }))
    expect(bars('Allocation by class')).toEqual([
      'Equity75.00%₹15,000.00 · 1 holding',
      'Not classified25.00%₹5,000.00 · 1 holding',
    ])
  })
})

describe('Performance', () => {
  it('shows the return as a closing record, with sign and arrow, and the index beside it', async () => {
    serve()
    show('performance')
    const section = await screen.findByRole('region', { name: 'Return' })
    expect(
      within(section).getByText(`${closeWords(20261023)} · trades since 1 Apr 2024`)
    ).toBeTruthy()
    expect(within(section).getByText('Closing record')).toBeTruthy()
    expect(within(section).getByText('+₹3,000.00')).toBeTruthy()
    expect(within(section).getAllByText('+10.00%').length).toBe(2) // the gain and the XIRR
    // A loss carries a true minus and an arrow, not colour alone.
    const twr = within(section).getByText('−1.25%')
    expect(twr.parentElement?.querySelector('svg') ?? twr.querySelector('svg')).toBeTruthy()
    expect(within(section).getByText('NIFTY 50')).toBeTruthy()
    expect(within(section).getByText('+5.00%')).toBeTruthy()
    expect(screen.getByText(REPORT.words[0])).toBeTruthy()
  })

  it('lists a share with no purchase in the history as not counted, never as cost nothing', async () => {
    serve()
    show('performance')
    const section = await screen.findByRole('region', { name: 'Not counted' })
    expect(within(section).getByText('SMALLCO')).toBeTruthy()
    expect(within(section).getByText('3 shares')).toBeTruthy()
    expect(
      within(section).getByText(/left out of the return, not taken as bought for nothing/)
    ).toBeTruthy()
  })

  it('moves only the value now with a tick, and marks it Real-time', async () => {
    serve()
    show('performance')
    const now = await screen.findByRole('region', { name: 'Holdings value now' })
    expect(within(now).getByText('₹20,000.00')).toBeTruthy()
    expect(screen.queryByText('Real-time')).toBeNull()
    act(() => feed.push('INFY', 'NSE', { ltp: 1600 }))
    await waitFor(() => expect(within(now).getByText('₹21,000.00')).toBeTruthy())
    expect(within(now).getByText('Real-time')).toBeTruthy()
    // The return is the closing record's: it did not move.
    expect(
      within(screen.getByRole('region', { name: 'Return' })).getByText('₹33,000.00')
    ).toBeTruthy()
  })

  it('waits in words, with no figure in their place', async () => {
    const words = 'Reading from Upstox. This takes a moment.'
    serve({
      upstox_performance: () => ({
        ...REPORT,
        state: 'waiting',
        note: words,
        data: null,
        uncounted: [],
        uncounted_value_paise: 0,
        words: [],
        from: null,
        read_at: null,
      }),
    })
    show('performance')
    expect(await screen.findByText(words)).toBeTruthy()
    expect(screen.queryByRole('region', { name: 'Return' })).toBeNull()
    expect(screen.queryByRole('region', { name: 'Not counted' })).toBeNull()
    expect(screen.queryByText(/%/)).toBeNull()
  })

  it('says a failed read in words and offers another try', async () => {
    const words = 'Your portfolio is not available just now. Try again in a minute.'
    let fail = true
    serve({
      upstox_performance: () => {
        if (fail) throw new PortfolioError({ code: 'unavailable', message: words, entryId: null })
        return REPORT
      },
    })
    show('performance')
    expect(await screen.findByText(words)).toBeTruthy()
    fail = false
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('region', { name: 'Return' })).toBeTruthy()
  })
})

describe('the value line in Performance (N8.2)', () => {
  const line = () => screen.getByRole('region', { name: 'Value at each close' })
  const points = (root: HTMLElement) =>
    [...root.querySelectorAll('polyline')].map((one) => one.getAttribute('points'))

  it('draws the History view own line from the same closing records, and says they are not real-time', async () => {
    serve()
    show('performance')
    await screen.findByRole('region', { name: 'Return' })
    await waitFor(() => expect(line().querySelector('svg')).not.toBeNull())
    const drawn = points(line())
    const name = within(line()).getByRole('img').getAttribute('aria-label')
    expect(name).toBe(
      'Value of your holdings against what you put in, 2 Dec 2026 to 4 Dec 2026. Now ₹21,000.00 against ₹18,000.00 invested.'
    )
    expect(within(line()).getByText(valueLineCaption(20261204))).toBeTruthy()
    expect(valueLineCaption(20261204)).toBe('Closing records, not real-time. Last: 4 Dec 2026.')
    // Review L4: a figure at each end of the line, each with the close it is of.
    const ends = line().querySelector('[data-value-ends]') as HTMLElement
    expect(ends).toHaveTextContent(/Value at the close of 2 Dec 2026₹[\d,]+\.\d{2}/)
    expect(ends).toHaveTextContent('Value at the close of 4 Dec 2026₹21,000.00')
    expect(within(line()).queryByText('Real-time')).toBeNull()
    // The same points as History draws for the same answer: one series, not a second rule.
    const history = render(
      <MemoryRouter>
        <HistoryView history={HISTORY} />
      </MemoryRouter>
    )
    expect(drawn).toEqual(points(history.container))
    expect(drawn).toHaveLength(2)
    // The day whose holdings were not read is left out, never drawn as a zero.
    expect(drawn[0]?.split(' ')).toHaveLength(2)
  })

  it.each([
    ['no closing record yet', { days: [], note: null }, VALUE_LINE_WORDS.none],
    [
      'the service own note',
      { days: [], note: 'Closing records start on Monday.' },
      'Closing records start on Monday.',
    ],
    [
      'one record',
      { days: [closing(20261204, 2_100_000, 1_800_000)], note: null },
      VALUE_LINE_WORDS.one,
    ],
  ] as const)('%s: words, never an empty box', async (_name, history, words) => {
    serve({ upstox_history: () => history })
    show('performance')
    await screen.findByRole('region', { name: 'Return' })
    expect(await within(line()).findByText(words)).toBeTruthy()
    expect(line().querySelector('svg, figure')).toBeNull()
  })

  it('says so when the closing records cannot be read, and keeps the return figures', async () => {
    serve({
      upstox_history: () => {
        throw new PortfolioError({ code: 'unavailable', message: 'x', entryId: null })
      },
    })
    show('performance')
    await screen.findByRole('region', { name: 'Return' })
    expect(await within(line()).findByText(VALUE_LINE_WORDS.unread)).toBeTruthy()
    expect(screen.getByRole('region', { name: 'Return' })).toBeTruthy()
  })

  it('reads the closing records once when the view opens, never on a timer, and not for Allocation', async () => {
    serve()
    const reads = () => api.call.mock.calls.filter(([op]) => op === 'upstox_history').length
    const view = show('performance')
    await waitFor(() => expect(line().querySelector('svg')).not.toBeNull())
    vi.useFakeTimers()
    try {
      await act(async () => void (await vi.advanceTimersByTimeAsync(30 * 60_000)))
    } finally {
      vi.useRealTimers()
    }
    expect(reads()).toBe(1)
    view.unmount()
    api.call.mockClear()
    show('allocation')
    await screen.findByRole('list', { name: 'Allocation by class' })
    expect(reads()).toBe(0)
  })
})
