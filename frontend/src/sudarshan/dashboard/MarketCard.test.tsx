/** The Dashboard's way to Market today (D24): the last session's nets, or the way in without them. */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const get = vi.fn()
vi.mock('@/api/client', () => ({ webClient: { get: (...args: unknown[]) => get(...args) } }))

import type { CashDay } from '@/sudarshan/market/api'
import { MarketCard } from './MarketCard'

const day = (of: string, bought: number, sold: number): CashDay => ({
  day: of,
  bought,
  sold,
  net: bought - sold,
})
const answer = (fii: CashDay | null, dii: CashDay | null) => ({
  data: {
    status: 'success',
    data: { state: 'ok', words: null, awaited: null, figures: { fii, dii, days: [], month: null } },
  },
})

function draw() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <MarketCard ready />
      </MemoryRouter>
    </QueryClientProvider>
  )
  return screen.getByRole('link')
}

beforeEach(() => {
  window.localStorage.clear()
  get.mockReset()
})

describe('the Market today card', () => {
  it('says what each side did with one day for both, and opens the page', async () => {
    get.mockResolvedValue(answer(day('2026-12-22', 11543, 14077), day('2026-12-22', 15437, 12105)))
    const link = draw()
    expect(link).toHaveAttribute('href', '/market')
    expect(await screen.findByText('\u2212\u20b92,534 Cr')).toBeInTheDocument()
    expect(link).toHaveTextContent('+\u20b93,332 Cr')
    expect(link).toHaveTextContent('Cash, Tue 22 Dec')
    expect(get).toHaveBeenCalledTimes(1)
    expect(get.mock.calls[0][1].params).toEqual({ part: 'cash' }) // the page's other reads wait for it
  })

  it('gives each side its own day when one has not come', async () => {
    get.mockResolvedValue(answer(day('2026-12-23', 5, 2), day('2026-12-22', 2, 5)))
    const link = draw()
    expect(await screen.findByText('FII · Wed 23 Dec')).toBeInTheDocument()
    expect(link).toHaveTextContent('DII · Tue 22 Dec')
  })

  it('is still the way in, with no zero in it, when nothing is known', async () => {
    get.mockRejectedValue(new Error('down'))
    const link = draw()
    await vi.waitFor(() => expect(get).toHaveBeenCalled())
    expect(link).toHaveTextContent('FII and DII figures, and what moves NIFTY')
    expect(link.textContent).not.toMatch(/[0-9]/)
  })
})
