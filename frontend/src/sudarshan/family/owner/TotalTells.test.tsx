// SUDARSHAN v0.28.0 (M7.41): the owner is told what the household's total would give away to one member
// beyond what they see: the parts they are not shown, by name, before the switch and while it is on.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const portfolio = vi.hoisted(() => ({ call: vi.fn() }))
vi.mock('@/sudarshan/portfolio/api', async () => ({
  ...(await vi.importActual<typeof import('@/sudarshan/portfolio/api')>(
    '@/sudarshan/portfolio/api'
  )),
  portfolioCall: portfolio.call,
}))

import { PortfolioError } from '@/sudarshan/portfolio/api'
import type { NetWorthClose, NetWorthClosePart } from '@/sudarshan/portfolio/types'
import type { Privacy } from '../types'
import { cardOf } from './fixtures'
import {
  TELLS_NO_CLOSE,
  TELLS_NOTHING,
  TELLS_UNREAD,
  TotalTells,
  tellsWords,
  untold,
} from './TotalTells'

const SHOWN: Privacy = { pnl: true, qty: true, funds: true, orders: true }
const part = (
  key: NetWorthClosePart['key'],
  name: string,
  seen: boolean,
  net_paise = 100,
  loans_paise = 0
): NetWorthClosePart => ({
  key,
  tab_id: key === 'tab' ? 4 : null,
  name,
  net_paise,
  loans_paise,
  seen,
})
const closeOf = (...parts: NetWorthClosePart[]): NetWorthClose => ({
  day: 20261224,
  net_paise: parts.reduce((sum, each) => sum + each.net_paise, 0),
  parts,
})

function mount(on: boolean, privacy: Privacy = SHOWN) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <TotalTells card={cardOf({ id: 7, privacy })} on={on} />
    </QueryClientProvider>
  )
}
const answers = (data: NetWorthClose) =>
  portfolio.call.mockResolvedValue({ enabled: true, data, words: null })

beforeEach(() => {
  cleanup()
  portfolio.call.mockReset()
})

describe('what the total gives away', () => {
  it('is the parts the member is not shown, by name', () => {
    const close = closeOf(
      part('shares', 'Upstox shares', true),
      part('cash', 'Cash', false),
      part('tab', 'Long term', false),
      part('tab', 'Gold', true)
    )
    expect(untold(close, SHOWN)).toEqual(['Cash', 'Long term'])
    // the cash is not in the total of a member whose funds are hidden, so it cannot be told
    expect(untold(close, { ...SHOWN, funds: false })).toEqual(['Long term'])
  })

  it('leaves out a part worth nothing, never one that owes', () => {
    const close = closeOf(
      part('tab', 'Empty', false, 0),
      part('tab', 'Owes', false, -5, 5),
      part('tab', 'Even', false, 0, 70)
    )
    expect(untold(close, SHOWN)).toEqual(['Owes', 'Even'])
  })

  it('is the loan on a tab they are shown: their page has what it holds, not what is owed', () => {
    const close = closeOf(part('tab', 'Flat', true, 20, 30), part('tab', 'Gold', true))
    expect(untold(close, SHOWN)).toEqual(['the loans on Flat'])
  })

  it('a part the server says nothing of counts as not shown', () => {
    const { seen: _, ...older } = part('tab', 'Long term', true)
    expect(untold(closeOf(older), SHOWN)).toEqual(['Long term'])
  })

  it('says one exactly, several together, and many without a list that never ends', () => {
    expect(tellsWords([])).toBe(TELLS_NOTHING)
    expect(tellsWords(['Gold'])).toContain('work out Gold to the rupee')
    expect(tellsWords(['Gold', 'Flat', 'Plot'])).toContain('work out Gold, Flat and Plot together')
    expect(tellsWords(['A', 'B', 'C', 'D', 'E'])).toContain('A, B, C, D and E together')
    expect(tellsWords(['A', 'B', 'C', 'D', 'E', 'F'])).toContain('A, B, C, D and 2 more together')
  })
})

describe('under the switch', () => {
  it('asks for this member, and warns while the switch is on', async () => {
    answers(closeOf(part('shares', 'Upstox shares', true), part('tab', 'Long term', false)))
    mount(true)
    const said = await screen.findByTestId('total-tells')
    expect(said.textContent).toBe(tellsWords(['Long term']))
    expect(said.hasAttribute('data-warns')).toBe(true)
    expect(portfolio.call.mock.calls[0].slice(0, 2)).toEqual(['networth_close', { member: '7' }])
  })

  it('says the same before it is switched on, as a line and not a warning', async () => {
    answers(closeOf(part('tab', 'Long term', false)))
    mount(false)
    const said = await screen.findByTestId('total-tells')
    expect(said.textContent).toBe(tellsWords(['Long term']))
    expect(said.hasAttribute('data-warns')).toBe(false)
  })

  it('never says that nothing is given away when it could not tell', async () => {
    portfolio.call.mockRejectedValue(new PortfolioError('unavailable', 'It did not answer.'))
    mount(true)
    await waitFor(() => expect(screen.getByTestId('total-tells').textContent).toBe(TELLS_UNREAD))
    cleanup()
    answers({ day: null, net_paise: null, parts: [] })
    mount(true)
    await waitFor(() => expect(screen.getByTestId('total-tells').textContent).toBe(TELLS_NO_CLOSE))
  })
})
