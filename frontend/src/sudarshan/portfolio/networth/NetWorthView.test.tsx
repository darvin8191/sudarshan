/** The Net worth view (M7.41): whose figure it is, what it is without, the gap in the line. */
import { QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ call: vi.fn(), save: vi.fn() }))
vi.mock('../api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api')>()),
  portfolioCall: api.call,
  saveSettings: api.save,
}))
vi.mock('@/sudarshan/dashboard/MarketCalendar', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/dashboard/MarketCalendar')>()),
  MarketCalendarSource: () => null,
}))

import { createQueryClient } from '@/app/providers'
import { PortfolioError } from '../api'
import { RISK_SAME_TAB } from '../risk/RiskView'
import type { NetWorthReport } from '../types'
import { part, REPORT, row } from './fixtures'
import { NO_LINE, runsOf } from './NetWorthLine'
import { NetWorthView, NO_MEMBER } from './NetWorthView'

const opened = vi.fn()
const answer = (data: NetWorthReport) => api.call.mockResolvedValue({ enabled: true, data })
const show = (canChoose = true) =>
  render(
    <QueryClientProvider client={createQueryClient()}>
      <NetWorthView canChoose={canChoose} onOpenTab={opened} />
    </QueryClientProvider>
  )
const card = (name: string) => screen.findByRole('region', { name })

beforeEach(() => {
  opened.mockReset()
  api.call.mockReset()
  api.save.mockReset().mockResolvedValue({ enabled: true, data: {} })
  answer(REPORT)
})

describe('whose net worth', () => {
  it('opens on the family: assets less loans, by kind, by member, to the rupee', async () => {
    show()
    const top = await card('Net worth')
    expect(top.textContent).toContain('₹21,49,500.00')
    expect(top.textContent).toContain('Holds ₹51,49,500.00, owes ₹30,00,000.00')
    expect(top.textContent).toContain('+₹500.00') // 10 shares, 3,450 to 3,500
    const kinds = await card('By kind')
    expect(within(kinds).getByText('Not classified')).toBeTruthy()
    expect(kinds.textContent).toContain('Real estate')
    expect(kinds.textContent).toContain('−₹30,00,000.00')
    const members = await card('By member')
    expect(members.textContent).toContain('Account owner₹21,37,500.00')
    expect(members.textContent).toContain('Member B₹12,000.00')
  })

  it('Personal is the owner alone, Member the other one', async () => {
    show()
    await card('Net worth')
    await userEvent.click(screen.getByRole('tab', { name: 'Personal' }))
    expect((await card('Net worth')).textContent).toContain('₹21,37,500.00')
    expect(screen.queryByRole('region', { name: 'By member' })).toBeNull()
    expect((await card('Parts')).textContent).not.toContain('Index fund')
    await userEvent.click(screen.getByRole('tab', { name: 'Member' }))
    expect((await card('Net worth')).textContent).toContain('₹12,000.00')
    expect(screen.getByText('Member B')).toBeTruthy()
    expect(screen.getByText(NO_LINE)).toBeTruthy()
  })

  it('with nobody else in the portfolio the Member view says how one appears', async () => {
    answer({ ...REPORT, members: REPORT.members.slice(0, 1) })
    show()
    await card('Net worth')
    await userEvent.click(screen.getByRole('tab', { name: 'Member' }))
    expect(screen.getByText(NO_MEMBER)).toBeTruthy()
    expect(screen.queryByRole('region', { name: 'Net worth' })).toBeNull()
  })
})

describe('what it rests on', () => {
  it('names a part that could not be read over the figure, and gives today no point', async () => {
    const [shares, ...rest] = REPORT.parts
    const note = 'Upstox did not answer.'
    answer({ ...REPORT, parts: [{ ...shares, state: 'unavailable', rows: [], note }, ...rest] })
    show()
    const top = await card('Net worth')
    expect(within(top).getByRole('alert').textContent).toBe(
      'Without Upstox shares, which could not be read'
    )
    expect(top.textContent).toContain('₹21,14,500.00')
    const parts = await card('Parts')
    expect(within(parts).getByText('Not known')).toBeTruthy()
    expect(within(parts).getByText(note)).toBeTruthy()
    expect((await card('Over time')).textContent).not.toContain('the last point is now')
  })

  it('gives each part its time, what was typed its day, and opens the page it is from', async () => {
    show()
    const parts = await card('Parts')
    expect(parts.textContent).toContain('Read 10:29:56')
    expect(parts.textContent).toContain('As entered on 1 Nov 2026')
    expect(parts.textContent).toContain('Funds at the NAV of 4 Dec 2026')
    expect(parts.textContent).toContain(
      'Free ₹60,000.00; held as margin ₹40,000.00; profit not settled yet ₹2,500.00'
    )
    expect(parts.textContent).toContain('Home loan')
    await userEvent.click(within(parts).getByRole('button', { name: 'Open Home' }))
    await userEvent.click(within(parts).getAllByRole('button', { name: 'Open Upstox' })[0])
    expect(opened.mock.calls).toEqual([[5], [null]])
  })

  it('counts the mutual funds at Upstox as a part with the day of their NAV (D27)', async () => {
    const funds = part({
      key: 'mf',
      tab_id: null,
      name: 'Mutual funds at Upstox',
      rows: [row(-9, 'Alpha', 100, 120, { kind: 'mf', day: 20261204, class: 'mf_equity' })],
    })
    answer({ ...REPORT, parts: [REPORT.parts[0], funds, ...REPORT.parts.slice(1)] })
    show()
    // 21,49,500 and 100 x 120
    expect((await card('Net worth')).textContent).toContain('₹21,61,500.00')
    const parts = await card('Parts')
    expect(parts.textContent).toContain('Mutual funds at Upstox₹12,000.00')
    expect(within(parts).getAllByText('Funds at the NAV of 4 Dec 2026')).toHaveLength(2)
  })

  it('says what is not counted, and offers the choice on a share held in both places', async () => {
    const { unmount } = show()
    expect((await card('Not counted')).textContent).toContain('Old demat is archived')
    await userEvent.click(screen.getByRole('checkbox', { name: RISK_SAME_TAB }))
    expect(api.save).toHaveBeenCalledWith({ values: { upstox_same_tabs: [5] }, version: 3 })
    unmount()
    show(false) // the settings are switched off on the server: the sentence stays, the choice goes
    await card('Net worth')
    expect(screen.queryByRole('checkbox')).toBeNull()
    expect(screen.getByText(REPORT.shared[0].words)).toBeTruthy()
  })

  it('says in one sentence what stands in two of the tabs, and only then', async () => {
    const { unmount } = show()
    await card('Parts')
    expect(screen.queryByTestId('networth-twice')).toBeNull()
    unmount()
    const home = REPORT.parts[2]
    answer({
      ...REPORT,
      parts: [...REPORT.parts, { ...home, tab_id: 8, name: 'Other', loans: [] }],
    })
    show()
    await card('Parts')
    expect(screen.getByTestId('networth-twice').textContent).toBe(
      'Flat is in more than one of your tabs and counted in each, because each tab counts as another account.'
    )
  })

  it('leaves a tab that could not be worked out whole, its loan with it', async () => {
    const [shares, cash, home, funds] = REPORT.parts
    // an older service still sent the loan with such a tab
    const lost = { ...home, state: 'unavailable' as const, rows: [], note: 'Open it.' }
    answer({ ...REPORT, parts: [shares, cash, lost, funds] })
    show()
    const top = await card('Net worth')
    expect(within(top).getByRole('alert').textContent).toContain('Without Home')
    expect(top.textContent).toContain('₹1,49,500.00') // never 28,50,500 below nothing
    expect(top.textContent).not.toContain('owes')
  })

  it('counts a holding without a price at cost and says so', async () => {
    const bare = { ...REPORT.parts[0].rows[0] }
    bare.price = { ...bare.price, price_u: null }
    answer({ ...REPORT, parts: [part({ rows: [bare] })] })
    show()
    const top = await card('Net worth')
    expect(top.textContent).toContain('₹1,000.00')
    expect(top.textContent).toContain('1 holding has no price yet and is counted at cost.')
    expect(top.textContent).toContain('Today: not known yet')
  })

  it('says the sentence of a read that failed, and never a figure in its place', async () => {
    api.call.mockRejectedValue(
      new PortfolioError({ code: 'unavailable', message: 'Not answering just now.', entryId: null })
    )
    show()
    expect(await screen.findByText('Not answering just now.')).toBeTruthy()
    expect(screen.queryByText(/₹/)).toBeNull()
  })
})

describe('the line over time', () => {
  it('breaks where a day has no full record and keeps its place', () => {
    const runs = runsOf(REPORT.lines[0].points)
    expect(runs.map((run) => run.map((point) => point.at))).toEqual([[0, 1], [3]])
  })

  it('says the gap in words and ends on the figure of now', async () => {
    show()
    const line = await card('Over time')
    expect(line.textContent).toContain('1 Dec 2026 to 7 Dec 2026')
    expect(line.textContent).toContain('the last point is now')
    expect(line.textContent).toContain('1 day without a full record is left open in the line.')
    expect(line.textContent).toContain('Lowest ₹21,00,000.00 on 1 Dec 2026')
    // the flat is worth what the owner typed; Member B holds a fund alone
    expect(line.textContent).toContain('at its cost until the day of your first value')
  })
})
