/**
 * M1.11 (v0.29.0): a card of the Dashboard that breaks takes only itself down. Each card is broken in
 * turn: its place says so by its name, with Try again, and the page's title and every other card stay.
 */
import { act } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const cards = vi.hoisted(() => {
  const broken = { name: '' }
  /** A card that draws its name, or cannot be drawn while a test has broken it. */
  const card = (name: string) => () => {
    if (broken.name === name)
      throw new TypeError("Cannot read properties of undefined (reading 'rows')")
    return <section aria-label={name}>{name}</section>
  }
  return { broken, card }
})

vi.mock('@/sudarshan/dashboard/StatusRow', () => ({
  StatusRow: cards.card('StatusRow'),
  useDayFactsShared: () => null,
}))
vi.mock('@/sudarshan/dashboard/MarketCalendar', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./MarketCalendar')>()),
  MarketCalendarSource: cards.card('MarketCalendarSource'),
}))
vi.mock('@/sudarshan/dashboard/IndexStrip', () => ({ IndexStrip: cards.card('IndexStrip') }))
/** The P&L card can be broken by the figures it is given, too. */
vi.mock('@/sudarshan/dashboard/PnlCard', () => ({
  PnlCard: ({ funds }: { funds: { collateral: string } | null }) => {
    if (funds?.collateral === 'broken') throw new TypeError('Cannot read properties of null')
    return cards.card('PnlCard')()
  },
}))
vi.mock('@/sudarshan/dashboard/PortfolioCard', () => ({
  PortfolioCard: cards.card('PortfolioCard'),
}))
vi.mock('@/sudarshan/dashboard/HoldingsCard', () => ({ HoldingsCard: cards.card('HoldingsCard') }))
vi.mock('@/sudarshan/dashboard/AlertsCard', () => ({ AlertsCard: cards.card('AlertsCard') }))
vi.mock('@/sudarshan/dashboard/MarketCard', () => ({ MarketCard: cards.card('MarketCard') }))
vi.mock('@/sudarshan/dashboard/ScreenerCard', () => ({ ScreenerCard: cards.card('ScreenerCard') }))
vi.mock('@/sudarshan/dashboard/Shortcuts', () => ({ Shortcuts: cards.card('Shortcuts') }))
vi.mock('@/sudarshan/dashboard/SystemList', () => ({ SystemList: cards.card('SystemList') }))
vi.mock('@/sudarshan/signals', () => ({
  GapBiasCard: cards.card('GapBiasCard'),
  SwingCard: cards.card('SwingCard'),
}))
vi.mock('@/sudarshan/books/useBookSync', () => ({ useBookSync: () => {} }))
const reported = vi.hoisted(() => vi.fn())
vi.mock('@/utils/errorReporter', () => ({ reportClientError: reported }))

import Dashboard from '@/pages/Dashboard'
import { useAuthStore } from '@/stores/authStore'
import { render, screen, userEvent } from '@/test/test-utils'
import { SENT_FIRST } from './CardGuard'
import { setPortfolioCard } from './portfolioCard'

/** Each card, and what the page calls it when it cannot be drawn. */
const NAMES: Record<string, string> = {
  StatusRow: "The market's status",
  MarketCalendarSource: 'The market calendar',
  IndexStrip: 'The index prices',
  GapBiasCard: "TRINETRA's gap reading",
  PnlCard: 'Your P&L and funds',
  PortfolioCard: 'Portfolio',
  HoldingsCard: 'Holdings',
  AlertsCard: "Today's alerts",
  SwingCard: "TRINETRA's swing reading",
  MarketCard: 'Market today',
  ScreenerCard: 'Screener',
  Shortcuts: 'Shortcuts',
  SystemList: 'System',
}

let fundsReads = 0
let collateral = '0.00'
beforeEach(() => {
  fundsReads = 0
  collateral = '0.00'
  reported.mockReset()
  vi.spyOn(console, 'error').mockImplementation(() => {}) // React names the broken card itself
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      if (url === '/auth/dashboard-data') fundsReads += 1
      const pnl = { m2mrealized: '0.00', m2munrealized: '0.00' }
      const funds = { availablecash: '1.00', collateral, utiliseddebits: '0.00', ...pnl }
      return { ok: true, status: 200, json: async () => ({ status: 'success', data: funds }) }
    })
  )
  useAuthStore.setState({ apiKey: null, sessionChecked: false })
  act(() => setPortfolioCard(true))
})
afterEach(() => {
  cards.broken.name = ''
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  act(() => setPortfolioCard(false))
})

describe('a card that cannot be drawn', () => {
  it.each(Object.entries(NAMES))('%s takes only itself down', async (broken, name) => {
    cards.broken.name = broken
    render(<Dashboard />)
    expect(
      await screen.findByText(`${name} could not be shown. Try again, or reload the page.`)
    ).toBeVisible()
    expect(screen.getAllByRole('alert')).toHaveLength(1)
    expect(screen.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible()
    for (const other of Object.keys(NAMES))
      if (other !== broken) expect(screen.getByRole('region', { name: other })).toBeVisible()
    // the program's own words go to the error log, and only there
    expect(screen.queryByText(/Cannot read/)).toBeNull()
    expect(reported.mock.calls[0][0].message).toContain('Cannot read properties')
  })

  it('is drawn again on Try again, once what broke it is gone', async () => {
    cards.broken.name = 'HoldingsCard'
    render(<Dashboard />)
    const again = await screen.findByRole('button', { name: 'Try again' })
    await userEvent.click(again) // still broken: it says so again
    expect(screen.getByRole('alert')).toBeVisible()
    cards.broken.name = ''
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(screen.getByRole('region', { name: 'HoldingsCard' })).toBeVisible()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('the P&L card says to look at Orders first, and Try again reads the funds afresh', async () => {
    cards.broken.name = 'PnlCard'
    render(<Dashboard />)
    expect(await screen.findByText(SENT_FIRST)).toBeVisible()
    const before = fundsReads
    cards.broken.name = ''
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('region', { name: 'PnlCard' })).toBeVisible()
    expect(fundsReads).toBe(before + 1)
  })

  it('one press brings back a P&L card that its own figures broke, once new ones are read', async () => {
    collateral = 'broken'
    render(<Dashboard />)
    const again = await screen.findByRole('button', { name: 'Try again' })
    const before = fundsReads
    collateral = '0.00'
    await userEvent.click(again)
    expect(await screen.findByRole('region', { name: 'PnlCard' })).toBeVisible()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(fundsReads).toBe(before + 1)
  })
})
