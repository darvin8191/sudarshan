// SUDARSHAN v0.27.0 (M7.34, M13.7, M3.1): the goals, TRINETRA's reading and the funds, through the real
// page and the real cards with a fake service: what each says, what a hidden figure says, what is
// not there at all until the owner switches it on, and that nothing here can change a thing.
import { act, cleanup, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { FundsCard } from './FundsCard'
import { resetFamilyManagerForTests } from './familyManager'
import { HOUSEHOLD_REREAD_MS, HouseholdCard } from './HouseholdCard'
import { LINES } from './lang'
import FamilyGoals from './pages/FamilyGoals'
import { RegimeLine } from './RegimeLine'
import { FamilyMeContext } from './session'
import { bookOf, FakeSocket, fail, meOf, ok, routeFetch } from './testing/fixtures'
import { mountFamily } from './testing/harness'
import type { Goal, GoalList, Household, Me, Regime, RegimeRow } from './types'

const EN = (key: string) => LINES[key][0]
const GU = (key: string) => LINES[key][1]
const NOW = Date.UTC(2026, 11, 16, 6, 30) // Wednesday 12:00 in India
const showing = (shows: Partial<Me['shows']>): Me =>
  meOf('viewer', { shows: { ...meOf().shows, ...shows } })
const inGujarati = (me: Me): Me => ({ ...me, member: { ...me.member, language: 'gu' } })

function mount(me: Me, what: React.ReactNode) {
  return mountFamily(
    '/family/goals',
    <FamilyMeContext.Provider value={me}>{what}</FamilyMeContext.Provider>,
    '/family/goals'
  )
}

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

describe('the goals', () => {
  const ON = showing({ goals: true })
  const goalOf = (over: Partial<Goal> = {}): Goal => ({
    id: 3,
    name: 'A house',
    name_alt: 'ઘર',
    target_day: 20301231,
    months_left: 48,
    percent: 42.2,
    on_track: false,
    value_paise: null,
    target_paise: null,
    monthly_paise: null,
    problem: false,
    partial: false,
    ...over,
  })
  const service = (goals: Goal[], over: Partial<GoalList> = {}) =>
    routeFetch({ '/family/api/goals': ok({ state: 'ok', goals, hidden: [], at: NOW, ...over }) })
  const card = async (id = 3) => {
    await waitFor(() => expect(document.querySelector(`[data-goal="${id}"]`)).not.toBeNull())
    return document.querySelector(`[data-goal="${id}"]`) as HTMLElement
  }

  it('say how far, by when and whether on track, with no amount until it is switched on', async () => {
    service([goalOf(), goalOf({ id: 4, name: 'Studies', name_alt: null, on_track: true })])
    const { container } = mount(ON, <FamilyGoals />)
    const house = await card()
    expect(house.textContent).toContain('A houseઘર42.2%')
    expect(house.textContent).toContain('By December 2030 · 48 months left')
    expect(house.textContent).toContain(EN('goalNeedsMore'))
    expect(within(house).getByRole('progressbar', { name: 'A house' })).toHaveAttribute(
      'aria-valuenow',
      '42'
    )
    expect((await card(4)).textContent).toContain(EN('goalOnTrack'))
    expect(container.textContent).not.toContain('₹')
    expect(within(container).queryAllByRole('button')).toHaveLength(0)
    expect(within(container).queryAllByRole('link')).toHaveLength(0)
  })

  it('without the amounts: no share reached, said in words, and still whether on track', async () => {
    // v0.27.0: beside the portfolio's value the share reached would give the target away.
    service([goalOf({ percent: null })])
    const { container } = mount(ON, <FamilyGoals />)
    const house = await card()
    expect(within(house).getByTestId('goal-no-percent').textContent).toBe(EN('goalNoPercent'))
    expect(within(house).queryByRole('progressbar')).toBeNull()
    expect(house.textContent).toContain(EN('goalNeedsMore'))
    expect(container.textContent).not.toContain('%')
  })

  it('with the amounts: what it holds, its target and what to add', async () => {
    service([
      goalOf({ value_paise: 4_217_391_00, target_paise: 1_00_00_000_00, monthly_paise: 77_700_00 }),
    ])
    mount(ON, <FamilyGoals />)
    expect((await screen.findByTestId('goal-amounts')).textContent).toBe(
      '₹42,17,391 of ₹1,00,00,000'
    )
    expect((await card()).textContent).toContain('About ₹77,700 to add every month')
  })

  it('hidden profit and loss: the name and the date, in words why no more, and never 0%', async () => {
    service([goalOf({ percent: null, on_track: null })], { hidden: ['pnl'] })
    mount(ON, <FamilyGoals />)
    expect((await screen.findByTestId('goals-hidden')).textContent).toBe(EN('goalsNoPnl'))
    const house = await card()
    expect(house.textContent).toContain('By December 2030')
    expect(house.textContent).not.toContain('%')
    expect(screen.queryByRole('progressbar')).toBeNull()
  })

  it('a goal not worked out, one that counts less than it did, and one past its date say so', async () => {
    service([
      goalOf({ percent: null, on_track: null, problem: true, months_left: null }),
      goalOf({ id: 4, partial: true }),
      goalOf({ id: 5, target_day: 20261130, months_left: 0 }),
    ])
    mount(ON, <FamilyGoals />)
    expect((await card(3)).textContent).toContain(EN('goalProblem'))
    expect((await card(4)).textContent).toContain(EN('goalPartial'))
    expect((await card(5)).textContent).toContain('Its date, November 2026, has passed')
  })

  it.each([
    ['off', 'goalsOff'],
    ['down', 'goalsDown'],
  ] as const)('the server %s is said, and is not "none"', async (state, key) => {
    service([], { state })
    mount(ON, <FamilyGoals />)
    expect((await screen.findByTestId('goals-note')).textContent).toBe(EN(key))
    expect(screen.queryByText(EN('goalsNone'))).toBeNull()
  })

  it('asks for nothing where it is not switched on, and speaks Gujarati', async () => {
    const router = service([goalOf()])
    mount(meOf(), <FamilyGoals />)
    expect(await screen.findByText(EN('notShared'))).toBeTruthy()
    expect(router.urls()).toEqual([])
    cleanup()
    mount(inGujarati(ON), <FamilyGoals />)
    expect((await card()).textContent).toContain(GU('goalNeedsMore'))
    expect((await card()).textContent).toMatch(/2030 સુધીમાં · 48 મહિના બાકી/)
  })
})

describe('the market reading', () => {
  const ON = showing({ regime: true })
  const rowOf = (over: Partial<RegimeRow> = {}): RegimeRow => ({
    instrument: 'NIFTY',
    label: 'Trending up',
    bias: 'bull',
    quality: 'ok',
    since: NOW - 60 * 60_000,
    as_of: NOW - 60_000,
    ...over,
  })
  const service = (over: Partial<Regime> = {}) =>
    routeFetch({
      '/family/api/regime': ok({
        state: 'ok',
        fresh: 'fresh',
        read_at: NOW - 60_000,
        rows: [rowOf()],
        ...over,
      }),
    })

  it('is the words, which way it leans, since when and when it was read, and not advice', async () => {
    service({
      rows: [
        rowOf(),
        rowOf({ instrument: 'BANKNIFTY', bias: 'bear', quality: 'degraded', since: null }),
      ],
    })
    mount(ON, <RegimeLine />)
    const card = await screen.findByTestId('regime')
    const nifty = card.querySelector('[data-regime="NIFTY"]') as HTMLElement
    expect(nifty.textContent).toBe('NIFTYTrending upBullishsince 11:00')
    const bank = card.querySelector('[data-regime="BANKNIFTY"]') as HTMLElement
    expect(bank.textContent).toContain(EN('regimeDegraded'))
    expect(bank.textContent).toContain('Bearish')
    expect(card.textContent).toContain('Read by TRINETRA at 11:59. It is not advice to trade.')
  })

  it('with no label (not the known words) says which way it leans instead', async () => {
    service({ rows: [rowOf({ label: null, bias: 'bear' })] })
    mount(ON, <RegimeLine />)
    const card = await screen.findByTestId('regime')
    const nifty = card.querySelector('[data-regime="NIFTY"]') as HTMLElement
    expect(nifty.textContent).toBe('NIFTYBearishBearishsince 11:00')
  })

  it('an old one says it is the last one, and is not coloured as the market now', async () => {
    service({ fresh: 'stale' })
    mount(ON, <RegimeLine />)
    const card = await screen.findByTestId('regime')
    expect(card.textContent).toContain('has not published since 11:59')
    expect(within(card).getByText('Bullish').className).toContain('--stale')
  })

  it('no data is said and never a lean', async () => {
    service({ rows: [rowOf({ quality: 'no_data' })] })
    mount(ON, <RegimeLine />)
    const card = await screen.findByTestId('regime')
    expect(card.textContent).toContain(EN('regimeNoData'))
    expect(card.textContent).not.toContain('Bullish')
  })

  it.each([
    ['the view off', { state: 'off', rows: [] }],
    ['no answer', { state: 'down', rows: [] }],
    ['nothing to say', { rows: [] }],
  ] as const)('%s: there is no card', async (_name, over) => {
    const router = service(over as Partial<Regime>)
    mount(ON, <RegimeLine />)
    await waitFor(() => expect(router.urls()).toHaveLength(1))
    expect(screen.queryByTestId('regime')).toBeNull()
  })

  it('is neither there nor asked for until it is switched on', async () => {
    const router = service()
    mount(meOf(), <RegimeLine />)
    await new Promise((done) => setTimeout(done, 20))
    expect(router.urls()).toEqual([])
    expect(screen.queryByTestId('regime')).toBeNull()
  })
})

describe('the funds', () => {
  const FUNDS = {
    available_paise: 1_23_456_78,
    groups: [
      {
        key: 'cash_available_to_trade',
        label: 'Cash',
        total_paise: 1_00_000_00,
        lines: [
          { key: 'margin_used.total', label: 'Margin used', paise: 5_000_00 },
          { key: 'margin_used.loss.realised', label: 'Realised losses', paise: 777_00 },
        ],
      },
      {
        key: 'pledge_available_to_trade',
        label: 'Pledge',
        total_paise: 23_456_78,
        lines: [{ key: 'margin_used.total', label: 'Margin used', paise: 1_000_00 }],
      },
    ],
  }
  const shown = meOf('viewer', {
    privacy: { pnl: true, qty: true, funds: true, orders: true },
    hidden: [],
  })
  const service = (rows: unknown[], over: Record<string, unknown> = {}) =>
    routeFetch({ '/family/api/book': ok({ ...bookOf('funds', rows as never[]), ...over }) })

  it('are what is free, what it is made of and the margin in use, with the time', async () => {
    service([FUNDS], { read_at: NOW })
    mount(shown, <FundsCard />)
    expect((await screen.findByTestId('funds-free')).textContent).toBe('₹1,23,456.78')
    const card = screen.getByTestId('funds')
    expect(card.textContent).toContain('Cash₹1,00,000.00')
    expect(card.textContent).toContain('Against pledged holdings₹23,456.78')
    expect(card.textContent).toContain('Margin in use₹6,000.00')
    expect(card.textContent).toContain('Read at 12:00')
    expect(card.textContent).not.toContain('777') // the day's losses are not the funds' to tell
  })

  it('with the profit and loss hidden the amounts are too, in words and never as 0', async () => {
    service([
      { groups: [{ key: 'cash_available_to_trade', lines: [{ key: 'margin_used.total' }] }] },
    ])
    mount({ ...shown, privacy: { ...shown.privacy, pnl: false }, hidden: ['pnl'] }, <FundsCard />)
    expect(await screen.findByText(EN('fundsNoPnl'))).toBeTruthy()
    expect(screen.getByTestId('funds').textContent).not.toMatch(/₹|\b0\b/)
  })

  it('not read yet says why, in the words the service gave', async () => {
    const words = 'Upstox does not give funds between midnight and 5:30 AM.'
    service([], { state: 'closed', words, read_at: null })
    mount(shown, <FundsCard />)
    expect(await screen.findByText(words)).toBeTruthy()
  })

  it('are neither there nor asked for where the owner shows none, which is the default', async () => {
    const router = service([FUNDS])
    mount(meOf(), <FundsCard />)
    await new Promise((done) => setTimeout(done, 20))
    expect(router.urls()).toEqual([])
    expect(screen.queryByTestId('funds')).toBeNull()
  })
})

describe("the household's net worth (M7.41)", () => {
  const ON = showing({ household: true })
  const view = (over: Partial<Household> = {}) => ({
    '/family/api/household': ok({
      state: 'ok',
      day: 20261215,
      total_paise: 1_23_45_678_90,
      with_cash: true,
      hidden: [],
      at: NOW,
      ...over,
    }),
  })

  it('is not there, and not asked for, until the owner switches it on', () => {
    const router = routeFetch({})
    mount(meOf(), <HouseholdCard />)
    expect(screen.queryByTestId('household')).toBeNull()
    expect(router.calls).toEqual([])
  })

  it('is one figure with the day it is of, and says when the cash is not in it', async () => {
    routeFetch(view())
    mount(ON, <HouseholdCard />)
    expect((await screen.findByTestId('household-total')).textContent).toBe('₹1,23,45,678.90')
    expect(screen.getByText(/at the close of 15 Dec 2026/)).toBeTruthy()
    expect(screen.queryByText(EN('householdNoCash'))).toBeNull()
    cleanup()
    routeFetch(view({ with_cash: false, hidden: ['funds'] }))
    mount(inGujarati(ON), <HouseholdCard />)
    expect(await screen.findByText(GU('householdNoCash'))).toBeTruthy()
  })

  it('goes from a screen left open when the owner switches it off or hides their P&L', async () => {
    let answer: unknown = view()['/family/api/household']
    routeFetch({ '/family/api/household': () => answer })
    vi.useFakeTimers({ now: NOW, shouldAdvanceTime: true })
    mount(ON, <HouseholdCard />)
    expect(await screen.findByTestId('household-total')).toBeTruthy()
    answer = fail('unavailable', 'Not just now.') // one read that fails: the close is still true
    await act(() => vi.advanceTimersByTimeAsync(HOUSEHOLD_REREAD_MS))
    expect(screen.getByTestId('household-total')).toBeTruthy()
    answer = fail('not_shared', 'Not shared with you.')
    await act(() => vi.advanceTimersByTimeAsync(HOUSEHOLD_REREAD_MS))
    expect(screen.queryByTestId('household-total')).toBeNull()
    expect(screen.getByText('Not shared with you.')).toBeTruthy()
    answer = view({ hidden: ['pnl'], day: null, total_paise: null })['/family/api/household']
    await act(() => vi.advanceTimersByTimeAsync(HOUSEHOLD_REREAD_MS))
    expect(screen.queryByTestId('household-total')).toBeNull()
    expect(screen.getByText(EN('householdNoPnl'))).toBeTruthy()
  })

  it.each([
    ['householdNoPnl', { hidden: ['pnl'], day: null, total_paise: null }],
    ['householdNone', { day: null, total_paise: null }],
    ['householdOff', { state: 'off', day: null, total_paise: null }],
    ['goalsDown', { state: 'down', day: null, total_paise: null }],
  ] as const)('without a figure it says why, never 0: %s', async (key, over) => {
    routeFetch(view(over as Partial<Household>))
    mount(ON, <HouseholdCard />)
    expect(await screen.findByText(EN(key))).toBeTruthy()
    expect(screen.queryByTestId('household-total')).toBeNull()
  })
})
