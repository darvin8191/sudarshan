// SUDARSHAN v0.26.0 (M14.9, M16.14): the journal through the real page, with a fake service: counts
// without money, the money where the owner switched it on, one day's report, what a hidden figure
// says, and that no trade is ever named.
import { cleanup, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { resetFamilyManagerForTests } from './familyManager'
import { LINES } from './lang'
import FamilyJournal from './pages/FamilyJournal'
import { FamilyMeContext } from './session'
import { FakeSocket, fail, meOf, ok, routeFetch } from './testing/fixtures'
import { mountFamily } from './testing/harness'
import type { JournalView, Me } from './types'

const EN = (key: string) => LINES[key][0]
const GU = (key: string) => LINES[key][1]
const ON: Me = meOf('viewer', { shows: { ...meOf().shows, journal: 'counts' } })
const NOW = Date.UTC(2026, 11, 16, 6, 30) // Wednesday 12:00 in India

function viewOf(over: Partial<JournalView> = {}): JournalView {
  return {
    state: 'ok',
    period: 'month',
    day: null,
    totals: { trades: 7, won: 4, lost: 2, flat: 1, won_percent: 66.67 },
    money: null,
    days: [
      { day: 20261214, trades: 3, won: 2, net_paise: null },
      { day: 20261216, trades: 4, won: 2, net_paise: null },
    ],
    hidden: [],
    at: NOW,
    ...over,
  }
}
const MONEY = {
  net_paise: -1_23_456,
  gross_paise: 50_000,
  charges_paise: 1_73_456,
  charges_estimated: true,
  charges_missing: 2,
}

const service = (view: unknown) =>
  routeFetch({ '/family/api/journal': typeof view === 'function' ? view : ok(view) })

function mount(me: Me = ON, path = '/family/journal') {
  return mountFamily(
    path,
    <FamilyMeContext.Provider value={me}>
      <FamilyJournal />
    </FamilyMeContext.Provider>,
    '/family/journal'
  )
}
const result = (key: string) =>
  document.querySelector(`[data-result="${key}"] dd`)?.textContent ?? null
const dayRow = (day: number) => document.querySelector(`[data-day="${day}"]`) as HTMLElement

beforeEach(() => {
  FakeSocket.reset()
  vi.stubGlobal('WebSocket', FakeSocket)
  vi.useFakeTimers({ now: NOW, toFake: ['Date'] })
})

afterEach(() => {
  cleanup()
  resetFamilyManagerForTests()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('the counts', () => {
  it('are the trades, the share that won and won, lost and flat, with no money anywhere', async () => {
    const router = service(viewOf())
    const { container } = mount()
    expect((await screen.findByTestId('journal-trades')).textContent).toBe('7')
    expect(router.urls()).toEqual(['/family/api/journal?period=month'])
    expect(screen.getByTestId('journal-share').textContent).toBe('66.7% won')
    expect([result('won'), result('lost'), result('flat')]).toEqual(['4', '2', '1'])
    expect(screen.queryByTestId('journal-money')).toBeNull()
    expect(container.textContent).not.toContain('₹')
    expect(dayRow(20261216).textContent).toBe('Wed, 16 Dec4 trades · 2 won')
    const days = [...container.querySelectorAll('[data-day]')].map((row) =>
      row.getAttribute('data-day')
    )
    expect(days).toEqual(['20261216', '20261214']) // the newest first
  })

  it('of another period are one more read', async () => {
    const router = service(viewOf())
    mount()
    await screen.findByTestId('journal-trades')
    await userEvent.click(screen.getByRole('button', { name: EN('journalYear') }))
    await waitFor(() => expect(router.urls().at(-1)).toBe('/family/api/journal?period=fy'))
    expect(screen.getByRole('button', { name: EN('journalYear') })).toHaveAttribute(
      'aria-pressed',
      'true'
    )
  })

  it('a period with no trade says so, and shows no zeros as results', async () => {
    service(
      viewOf({ totals: { trades: 0, won: 0, lost: 0, flat: 0, won_percent: null }, days: [] })
    )
    mount()
    expect(await screen.findByText(EN('journalNone'))).toBeTruthy()
    expect(result('won')).toBeNull()
  })
})

describe('the money, where the owner switched it on', () => {
  it('is the net with its sign, the charges with what they do not cover, and each day', async () => {
    service(
      viewOf({
        money: MONEY,
        days: [{ day: 20261216, trades: 1, won: 0, net_paise: -1_23_456 }],
      })
    )
    mount()
    const card = await screen.findByTestId('journal-money')
    expect(within(card).getByText(/1,234\.56/).textContent).toContain('−₹1,234.56')
    expect(card.textContent).toContain('+₹500.00')
    expect(card.textContent).toContain('₹1,734.56')
    expect(card.textContent).toContain(EN('journalEstimated'))
    expect(card.textContent).toContain('2 trades are on an exchange')
    expect(dayRow(20261216).textContent).toContain('1 trade · 0 won')
    expect(dayRow(20261216).textContent).toContain('−₹1,234.56')
  })
})

describe("one day's report", () => {
  it('opens from its day, and goes back to the period it came from', async () => {
    const router = service((url: string) =>
      ok(
        url.includes('day=')
          ? viewOf({
              period: null,
              day: 20261214,
              totals: { trades: 3, won: 2, lost: 1, flat: 0, won_percent: 66.67 },
              days: [{ day: 20261214, trades: 3, won: 2, net_paise: null }],
            })
          : viewOf()
      )
    )
    mount(ON, '/family/journal?period=week')
    await waitFor(() => expect(dayRow(20261214)).not.toBeNull())
    await userEvent.click(dayRow(20261214))
    expect(await screen.findByText(/^Report of Monday, 14 December 2026$/)).toBeTruthy()
    await waitFor(() => expect(router.urls().at(-1)).toBe('/family/api/journal?day=20261214'))
    await waitFor(() => expect(screen.getByTestId('journal-trades').textContent).toBe('3'))
    expect(document.querySelector('[data-day]')).toBeNull() // the day is not listed under itself
    await userEvent.click(screen.getByRole('link', { name: EN('journalBack') }))
    expect(await screen.findByRole('button', { name: EN('journalWeek') })).toHaveAttribute(
      'aria-pressed',
      'true'
    )
  })
})

describe('what is hidden or missing is said', () => {
  it('P&L hidden: the number of trades, and in words that wins and losses are not shown', async () => {
    service(
      viewOf({
        totals: { trades: 7, won: null, lost: null, flat: null, won_percent: null },
        days: [{ day: 20261216, trades: 4, won: null, net_paise: null }],
        hidden: ['pnl'],
      })
    )
    mount()
    expect((await screen.findByTestId('journal-hidden')).textContent).toBe(EN('journalNoPnl'))
    expect(screen.getByTestId('journal-trades').textContent).toBe('7')
    expect(result('won')).toBeNull()
    expect(screen.queryByTestId('journal-share')).toBeNull()
    expect(dayRow(20261216).textContent).toContain('4 trades')
    expect(dayRow(20261216).textContent).not.toContain('won')
  })

  it('orders hidden: no count of any kind, only the share that won and the money', async () => {
    // Family review of v0.26.0, finding 4: won, lost and even add up to the number of trades.
    service(
      viewOf({
        totals: { trades: null, won: null, lost: null, flat: null, won_percent: 67 },
        money: { ...MONEY, charges_missing: null },
        days: [{ day: 20261216, trades: null, won: null, net_paise: 5_000_00 }],
        hidden: ['orders'],
      })
    )
    mount({ ...ON, shows: { ...ON.shows, journal: 'money' } })
    expect((await screen.findByTestId('journal-hidden')).textContent).toBe(EN('journalNoOrders'))
    expect(screen.getByTestId('journal-share').textContent).toBe('67% won')
    expect(screen.queryByTestId('journal-trades')).toBeNull()
    expect(result('won')).toBeNull()
    expect(screen.getByTestId('journal-money').textContent).toContain(EN('journalMissingSome'))
    expect(dayRow(20261216).textContent).not.toMatch(/trade|won/)
    expect(screen.queryByText(EN('journalNone'))).toBeNull()
  })

  it('orders hidden and nothing decided: no empty card and no zero', async () => {
    service(
      viewOf({
        totals: { trades: null, won: null, lost: null, flat: null, won_percent: null },
        days: [],
        hidden: ['orders'],
      })
    )
    mount()
    await screen.findByTestId('journal-hidden')
    expect(screen.queryByRole('region', { name: EN('menuJournal') })).toBeNull()
    expect(screen.queryByText(EN('journalNone'))).toBeNull()
  })

  it('both hidden: no figure and no zero at all', async () => {
    service(
      viewOf({
        totals: { trades: null, won: null, lost: null, flat: null, won_percent: null },
        days: [],
        hidden: ['pnl', 'orders'],
      })
    )
    mount()
    const said = await screen.findByTestId('journal-hidden')
    expect(said.textContent).toContain(EN('journalNoOrders'))
    expect(screen.queryByTestId('journal-trades')).toBeNull()
    expect(screen.queryByText(EN('journalNone'))).toBeNull() // hidden is not none
  })

  it.each([
    ['off', 'journalOff'],
    ['down', 'journalDown'],
  ] as const)('the journal %s', async (state, key) => {
    service(viewOf({ state, totals: null, days: [] }))
    mount()
    expect((await screen.findByTestId('journal-note')).textContent).toBe(EN(key))
    expect(screen.queryByText(EN('journalNone'))).toBeNull()
  })

  it('a refusal in its own words, and nothing asked where it is not switched on', async () => {
    const said = 'The journal cannot be read just now. Try again in a minute.'
    routeFetch({ '/family/api/journal': fail('busy', said) }, { '/family/api/journal': 503 })
    mount()
    expect(await screen.findByText(said)).toBeTruthy()
    cleanup()
    const router = service(viewOf())
    mount(meOf())
    expect(await screen.findByText(EN('notShared'))).toBeTruthy()
    expect(router.urls()).toEqual([])
  })
})

describe('what it never has', () => {
  it('nothing to press but a period and a day, and only reads', async () => {
    const router = service(viewOf({ money: MONEY }))
    const { container } = mount()
    await screen.findByTestId('journal-trades')
    const buttons = within(container).getAllByRole('button')
    expect(buttons.map((button) => button.textContent)).toEqual(
      ['journalToday', 'journalWeek', 'journalMonth', 'journalYear'].map(EN)
    )
    const links = within(container).getAllByRole('link')
    expect(links.every((link) => link.getAttribute('href')?.startsWith('/family/journal'))).toBe(
      true
    )
    expect(router.calls.every((call) => call.method === 'GET')).toBe(true)
  })
})

describe('in Gujarati', () => {
  it('speaks it, with the figures in the same digits', async () => {
    service(viewOf({ money: MONEY }))
    mount({ ...ON, member: { ...ON.member, language: 'gu' } })
    expect((await screen.findByTestId('journal-share')).textContent).toBe('66.7% નફામાં')
    expect(screen.getByText(GU('journalTrades'))).toBeTruthy()
    expect(screen.getByTestId('journal-money').textContent).toContain(GU('journalEstimated'))
    expect(dayRow(20261216).textContent).toMatch(/16 .*4 ટ્રેડ · 2 નફામાં/)
  })
})
