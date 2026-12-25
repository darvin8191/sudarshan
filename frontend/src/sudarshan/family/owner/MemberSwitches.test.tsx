// SUDARSHAN v0.27.0: the owner's switches for one member. Each is off until it is tapped, is made
// for that member alone (never a role, never everyone), and is taken away at its own version.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ shareList: vi.fn(), shareSet: vi.fn(), shareRemove: vi.fn() }))
vi.mock('../ownerApi', async () => ({
  ...(await vi.importActual<typeof import('../ownerApi')>('../ownerApi')),
  ownerApi: api,
}))

const screener = vi.hoisted(() => ({ state: vi.fn() }))
vi.mock('@/sudarshan/screener/api', () => ({ screenerApi: screener }))
const goals = vi.hoisted(() => ({ listGoals: vi.fn() }))
vi.mock('@/sudarshan/portfolio/api', async () => ({
  ...(await vi.importActual<typeof import('@/sudarshan/portfolio/api')>(
    '@/sudarshan/portfolio/api'
  )),
  listGoals: goals.listGoals,
}))

import { PortfolioError } from '@/sudarshan/portfolio/api'
import { OwnerError } from '../ownerApi'
import type { Share } from '../types'
import { cardOf, shareOf } from './fixtures'
import { MemberSwitches } from './MemberSwitches'
import { MEMBER_PARTS, PART_UNNOTED, PARTS_NOTE } from './memberParts'
import { GOALS_NONE, GOALS_OFF, GOALS_UNREAD, SCANS_NONE, SCANS_UNREAD } from './OwnedSwitches'

function mount(shares: Share[] | Error = [], card = cardOf()) {
  let rows = shares instanceof Error ? [] : [...shares]
  api.shareList.mockImplementation(async () => {
    if (shares instanceof Error) throw shares
    return rows
  })
  api.shareSet.mockImplementation(async (sent: Partial<Share>) => {
    const made = shareOf({ ...sent, id: 40 + rows.length, version: 1 })
    rows = [...rows, made]
    return made
  })
  api.shareRemove.mockImplementation(async ({ id }: { id: number }) => {
    rows = rows.filter((row) => row.id !== id)
    return { ok: true, words: null }
  })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <MemberSwitches card={card} />
    </QueryClientProvider>
  )
}

const listed = (goals: unknown[]) => ({ enabled: true, data: { as_of: 1, goals } })
const part = (kind: string) =>
  MEMBER_PARTS.find((each) => each.kind === kind) as (typeof MEMBER_PARTS)[number]
const ready = async () => waitFor(() => expect(screen.getAllByRole('switch')[0]).toBeEnabled())

beforeEach(() => {
  for (const fn of Object.values(api)) fn.mockReset()
  screener.state.mockReset().mockResolvedValue({ enabled: true, screens: [] })
  goals.listGoals.mockReset().mockResolvedValue(listed([]))
})

describe('what the page says is what the member gets (v0.27.0)', () => {
  it('a switch OpenAlgo has not noted says so under it, after a reload too', async () => {
    mount([
      shareOf({ id: 9, kind: 'chart', ref: 'prices', member_id: 1, noted: false }),
      shareOf({ id: 10, kind: 'own_list', ref: 'own', member_id: 1, noted: true }),
      shareOf({ id: 11, kind: 'chain', ref: 'NIFTY', member_id: 1, noted: false }),
      shareOf({ id: 12, kind: 'regime', ref: 'market', member_id: 1 }),
    ])
    await ready()
    expect(screen.getByTestId('part-chart-prices-unnoted').textContent).toBe(PART_UNNOTED.join(' '))
    expect(PART_UNNOTED[1]).toMatch(/[\u0A80-\u0AFF]/) // and in Gujarati
    expect(screen.queryByTestId('part-own_list-own-unnoted')).toBeNull()
    expect(screen.queryByTestId('part-regime-market-unnoted')).toBeNull() // an older server
    expect(screen.getByTestId('parts-chain-unnoted').textContent).toContain('NIFTY: switched on')
  })

  it('with their orders hidden the journal line says the count goes', async () => {
    const journal = part('journal')
    mount([], cardOf({ privacy: { pnl: true, qty: true, funds: false, orders: false } }))
    await ready()
    expect(screen.getByText(journal.without?.line ?? '')).toBeTruthy()
    expect(screen.queryByText(journal.line)).toBeNull()
    cleanup()
    mount()
    await ready()
    expect(screen.getByText(journal.line)).toBeTruthy()
  })
})

describe("the household's net worth (v0.28.0)", () => {
  it('with their P&L hidden the row says no figure is shown, and nothing is worked out', async () => {
    const total = part('household')
    mount([], cardOf({ privacy: { pnl: false, qty: true, funds: false, orders: true } }))
    await ready()
    expect(screen.getByText(total.without?.line ?? '')).toBeTruthy()
    expect(screen.queryByTestId('total-tells')).toBeNull()
    cleanup()
    mount()
    await ready()
    expect(screen.getByText(total.line)).toBeTruthy()
    expect(await screen.findByTestId('total-tells')).toBeTruthy()
  })
})

describe('the parts a member can be given', () => {
  it('are all off for a member the owner gave nothing to, and the page says so', async () => {
    mount()
    await ready()
    expect(screen.getByText(PARTS_NOTE)).toBeTruthy()
    const switches = screen.getAllByRole('switch')
    expect(switches.length).toBeGreaterThanOrEqual(MEMBER_PARTS.length)
    for (const each of switches) expect(each.getAttribute('aria-checked')).toBe('false')
  })

  it.each(
    MEMBER_PARTS.map((each) => [each.name, each] as const)
  )('%s: one tap makes one share for this member alone, and the next takes it away', async (name, {
    kind,
    ref,
  }) => {
    mount([shareOf({ id: 7, kind, ref, member_id: 2 })]) // another member's own switch
    await ready()
    const toggle = screen.getByRole('switch', { name })
    expect(toggle.getAttribute('aria-checked')).toBe('false')
    await userEvent.click(toggle)
    expect(api.shareSet).toHaveBeenCalledTimes(1)
    expect(api.shareSet.mock.calls[0][0]).toMatchObject({
      kind,
      ref,
      member_id: 1,
      role: null,
      expires_at: null,
    })
    await waitFor(() => expect(toggle.getAttribute('aria-checked')).toBe('true'))
    await userEvent.click(toggle)
    expect(api.shareRemove).toHaveBeenCalledWith({ id: 41, version: 1 })
    await waitFor(() => expect(toggle.getAttribute('aria-checked')).toBe('false'))
  })

  it('the journal starts as counts, and its money is a second switch on the same share', async () => {
    mount([shareOf({ id: 7, kind: 'journal', ref: 'trades', level: 'restricted', version: 4 })])
    await ready()
    const { name, more } = part('journal')
    const money = screen.getByRole('switch', { name: `${name}: ${more?.name.toLowerCase()}` })
    expect(money.getAttribute('aria-checked')).toBe('false')
    await userEvent.click(money)
    expect(api.shareSet.mock.calls[0][0]).toMatchObject({
      kind: 'journal',
      ref: 'trades',
      member_id: 1,
      level: 'view',
      version: 4,
    })
  })

  it('switching the journal on never gives the money, and the second switch waits for it', async () => {
    mount()
    await ready()
    expect(screen.queryByRole('switch', { name: /with the money/ })).toBeNull()
    await userEvent.click(screen.getByRole('switch', { name: part('journal').name }))
    expect(api.shareSet.mock.calls[0][0]).toMatchObject({ kind: 'journal', level: 'restricted' })
    expect(await screen.findByRole('switch', { name: /with the money/ })).toHaveAttribute(
      'aria-checked',
      'false'
    )
  })

  it('says that a member whose profit and loss is hidden sees no money whatever it says', async () => {
    const card = cardOf({ privacy: { pnl: false, qty: true, funds: false, orders: true } })
    mount([shareOf({ id: 7, kind: 'journal', ref: 'trades', level: 'view' })], card)
    await ready()
    expect(screen.getByText(part('journal').more?.hidden as string)).toBeTruthy()
  })

  it('shows the sentence of a refusal, and reads the switches again after a conflict', async () => {
    mount()
    await ready()
    api.shareSet.mockRejectedValue(
      new OwnerError('conflict', 'This was changed on another screen. Reload and try again.')
    )
    const reads = api.shareList.mock.calls.length
    await userEvent.click(screen.getByRole('switch', { name: part('own_list').name }))
    expect(await screen.findByText(/changed on another screen/)).toBeTruthy()
    await waitFor(() => expect(api.shareList.mock.calls.length).toBeGreaterThan(reads))
  })

  it('says so when they could not be read, and offers no switch that would guess', async () => {
    mount(new OwnerError('unavailable', 'The family service is not answering.'))
    expect(await screen.findByText(/could not be read just now/)).toBeTruthy()
    expect(screen.queryAllByRole('switch')).toHaveLength(0)
  })
})

describe('the goals', () => {
  const goal = (id: number, name: string, archived = false) => ({ id, name, archived })
  const said = (name: string) => screen.getByRole('switch', { name })

  it('are one switch each, without their amounts until a second one is on', async () => {
    goals.listGoals.mockResolvedValue(
      listed([goal(3, 'A house'), goal(4, 'Studies'), goal(5, 'An old one', true)])
    )
    mount([shareOf({ id: 6, kind: 'goal', ref: '4', member_id: 1, level: 'restricted' })])
    await screen.findByRole('switch', { name: 'A house' })
    await ready()
    expect(screen.queryByRole('switch', { name: 'An old one' })).toBeNull()
    expect(said('Studies')).toHaveAttribute('aria-checked', 'true')
    await userEvent.click(said('Studies: with the amounts'))
    expect(api.shareSet.mock.calls[0][0]).toMatchObject({
      kind: 'goal',
      ref: '4',
      level: 'view',
      member_id: 1,
    })
    await waitFor(() => expect(said('A house')).toBeEnabled())
    await userEvent.click(said('A house'))
    expect(api.shareSet.mock.calls[1][0]).toMatchObject({
      kind: 'goal',
      ref: '3',
      level: 'restricted',
    })
  })

  it('says when there is none and when they were not read, and one archived can be switched off', async () => {
    mount()
    expect(await screen.findByText(GOALS_NONE)).toBeTruthy()
    cleanup()
    goals.listGoals.mockResolvedValue(listed([goal(5, 'An old one', true)]))
    mount([shareOf({ id: 8, kind: 'goal', ref: '5', member_id: 1 })])
    const gone = await screen.findByRole('switch', { name: 'A goal that is no longer there' })
    await ready()
    await userEvent.click(gone)
    expect(api.shareRemove).toHaveBeenCalledWith({ id: 8, version: 1 })
    cleanup()
    goals.listGoals.mockRejectedValue(new Error('no answer'))
    mount()
    expect(await screen.findByText(GOALS_UNREAD)).toBeTruthy()
    cleanup()
    goals.listGoals.mockRejectedValue(
      new PortfolioError({ code: 'not_ready', message: 'Not ready.', entryId: null })
    )
    mount()
    expect(await screen.findByText(GOALS_OFF)).toBeTruthy()
  })
})

describe('the saved scans', () => {
  const screens = [
    { id: 7, name: 'Morning breakout', where: 'F&O stocks · 15-min' },
    { id: 9, name: 'After the close', where: 'NIFTY 500 · after the close' },
  ]
  const on = (name: string) => screen.getByRole('switch', { name }).getAttribute('aria-checked')

  it('are one switch each, by the name the owner gave them', async () => {
    screener.state.mockResolvedValue({ enabled: true, screens })
    mount([shareOf({ id: 5, kind: 'scan', ref: '9', member_id: 1 })])
    await screen.findByRole('switch', { name: 'Morning breakout' })
    await ready()
    expect([on('Morning breakout'), on('After the close')]).toEqual(['false', 'true'])
    await userEvent.click(screen.getByRole('switch', { name: 'Morning breakout' }))
    expect(api.shareSet.mock.calls[0][0]).toMatchObject({ kind: 'scan', ref: '7', member_id: 1 })
    await waitFor(() => expect(on('Morning breakout')).toBe('true'))
    await userEvent.click(screen.getByRole('switch', { name: 'After the close' }))
    expect(api.shareRemove).toHaveBeenCalledWith({ id: 5, version: 1 })
  })

  it('one deleted since can still be switched off', async () => {
    screener.state.mockResolvedValue({ enabled: true, screens })
    mount([shareOf({ id: 6, kind: 'scan', ref: '70', member_id: 1 })])
    const gone = await screen.findByRole('switch', { name: 'A scan that is no longer there' })
    await ready()
    await userEvent.click(gone)
    expect(api.shareRemove).toHaveBeenCalledWith({ id: 6, version: 1 })
  })

  it('ten are the most: the rest wait until one is switched off', async () => {
    const many = Array.from({ length: 12 }, (_, n) => ({ id: n + 1, name: `S${n + 1}`, where: '' }))
    screener.state.mockResolvedValue({ enabled: true, screens: many })
    mount(
      many
        .slice(0, 10)
        .map(({ id }) => shareOf({ id, kind: 'scan', ref: String(id), member_id: 1 }))
    )
    const last = await screen.findByRole('switch', { name: 'S12' })
    await ready()
    expect(last).toBeDisabled()
    expect(screen.getByRole('switch', { name: 'S1' })).toBeEnabled()
  })

  it('says so when there is none, when the screener is off, and when it was not read', async () => {
    mount()
    expect(await screen.findByText(SCANS_NONE)).toBeTruthy()
    screener.state.mockResolvedValue({
      enabled: false,
      screens: [],
      engine: { line: 'The screener is switched off on the server.' },
    })
    mount()
    expect(await screen.findByText('The screener is switched off on the server.')).toBeTruthy()
    screener.state.mockRejectedValue(new Error('no'))
    mount()
    expect(await screen.findByText(SCANS_UNREAD)).toBeTruthy()
  })
})
