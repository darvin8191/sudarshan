/**
 * A squared-off position offers no Close button.
 *
 * Issue #2054: the red X was rendered on every row, including the rows a
 * broker keeps reporting after a position is closed - quantity 0, realised
 * P&L still attached. Clicking it sent a placesmartorder the engine then
 * refused, logging "No OpenPosition Found. Not placing Exit order.", after the
 * alert channels had already announced it.
 *
 * The page's own header already works this way: Close All is disabled when
 * `stats.total` is 0, and that count deliberately excludes zero-quantity rows.
 * So does the trading dock's position table, whose header comment records the
 * rule - zero-quantity rows "stay visible with their realised figure and no
 * Close". Only this table had missed it.
 */

import { QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createQueryClient } from '@/app/providers'
import { MISSING } from '@/lib/classes'
import { fakeScreen } from '@/test/screenWidth'
import { act, fireEvent, render, screen, within } from '@/test/test-utils'
import type { Position } from '@/types/trading'

const mocks = vi.hoisted(() => ({
  getPositions: vi.fn(),
  closePosition: vi.fn(),
}))

vi.mock('@/api/trading', () => ({
  tradingApi: {
    getPositions: mocks.getPositions,
    closePosition: mocks.closePosition,
    closeAllPositions: vi.fn(),
  },
}))

vi.mock('@/stores/authStore', () => ({
  useAuthStore: () => ({ apiKey: 'test-api-key', user: { broker: 'zerodha' } }),
}))

vi.mock('@/stores/themeStore', () => ({
  onModeChange: () => () => {},
  // SUDARSHAN M6.9: a phone's cards read the mode to say where an order goes.
  useThemeStore: (pick: (state: { appMode: string }) => unknown) => pick({ appMode: 'live' }),
}))

// SUDARSHAN M6.9: a phone's cards subscribe through the shared manager, here the harness.
vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))

// The live-price hook owns the WebSocket. Pass the positions straight through
// so the table renders exactly what the API returned.
// SUDARSHAN M6.9: the module's other exports (the P&L evaluator the phone cards
// price with) are kept.
vi.mock('@/hooks/useLivePrice', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/hooks/useLivePrice')>()),
  useLivePrice: (positions: Position[]) => ({
    data: positions,
    isLive: false,
    isPaused: false,
    // SUDARSHAN: the status line's inputs (useLivePrice's feed and calendar).
    feed: { lastTickAt: null, lastUpdateAt: null, due: 0, connected: true },
    calendar: {
      isLoading: false,
      error: null,
      isMarketOpen: () => false,
      isAnyMarketOpen: () => false,
    },
  }),
}))

vi.mock('@/hooks/useOrderEventRefresh', () => ({ useOrderEventRefresh: () => {} }))
vi.mock('@/hooks/usePageVisibility', () => ({
  usePageVisibility: () => ({ isVisible: true, wasHidden: false, timeSinceHidden: 0 }),
}))
vi.mock('@/hooks/useSupportedExchanges', () => ({
  useSupportedExchanges: () => ({ isCrypto: false }),
}))

import Positions from './Positions'

const OPEN_POSITION: Position = {
  symbol: 'NIFTY25SEP2625000CE',
  exchange: 'NFO',
  product: 'NRML',
  quantity: -75,
  average_price: 120.5,
  ltp: 98.25,
  pnl: 1668.75,
} as Position

const CLOSED_POSITION: Position = {
  symbol: 'BANKNIFTY25SEP2654000PE',
  exchange: 'NFO',
  product: 'NRML',
  quantity: 0,
  average_price: 210.1,
  ltp: 185.4,
  pnl: -740.0,
} as Position

async function renderPositions(positions: Position[]) {
  mocks.getPositions.mockResolvedValue({ status: 'success', data: positions })
  render(<Positions />)
  // The first row to arrive tells us the fetch has resolved and painted.
  await screen.findByText(positions[0].symbol)
}

describe('Positions close button', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
  })

  it('offers Close on a position that is still open', async () => {
    await renderPositions([OPEN_POSITION])

    expect(
      screen.getByRole('button', { name: `Close ${OPEN_POSITION.symbol} position` })
    ).toBeInTheDocument()
  })

  it('THE DEFECT: offers no Close on a position already squared off', async () => {
    await renderPositions([CLOSED_POSITION])

    expect(
      screen.queryByRole('button', { name: `Close ${CLOSED_POSITION.symbol} position` })
    ).not.toBeInTheDocument()
  })

  it('leaves the open row actionable when both are on the page', async () => {
    await renderPositions([OPEN_POSITION, CLOSED_POSITION])

    expect(
      screen.getByRole('button', { name: `Close ${OPEN_POSITION.symbol} position` })
    ).toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: `Close ${CLOSED_POSITION.symbol} position` })
    ).not.toBeInTheDocument()
  })

  it('never sends a close request for a squared-off position', async () => {
    await renderPositions([CLOSED_POSITION])

    // Nothing on the row can reach the endpoint, so the engine is never asked
    // to exit a position that is not there, and no alert can be raised for it.
    expect(mocks.closePosition).not.toHaveBeenCalled()
  })

  it('keeps the closed row and its realised P&L visible', async () => {
    await renderPositions([CLOSED_POSITION])

    // Hiding the row would lose the realised figure, which is the reason the
    // broker still reports it. Only the action goes.
    expect(screen.getByText(CLOSED_POSITION.symbol)).toBeInTheDocument()
  })

  // SUDARSHAN: on 29 Dec a position closed at a loss read "+0.00%", in the colour of a gain.
  it('gives a closed row no percentage, in its cell, its group and the CSV, and an open row its own', async () => {
    let csv = ''
    vi.stubGlobal(
      'Blob',
      class {
        constructor(parts: string[]) {
          csv = parts.join('')
        }
      }
    )
    URL.createObjectURL = vi.fn(() => 'blob:csv')
    URL.revokeObjectURL = vi.fn()
    const sent = { ...CLOSED_POSITION, symbol: 'SBIN', pnlpercent: 0 } as Position
    await renderPositions([OPEN_POSITION, CLOSED_POSITION, sent])
    const percentOf = (symbol: string) => {
      const row = screen.getByText(symbol).closest('tr') as HTMLElement
      return within(row).getAllByRole('cell')[7]
    }
    expect(percentOf(OPEN_POSITION.symbol)).toHaveTextContent('+18.46%')
    for (const { symbol } of [CLOSED_POSITION, sent]) {
      expect(percentOf(symbol)).toHaveTextContent(MISSING)
      expect(percentOf(symbol)).not.toHaveTextContent('%')
      expect(percentOf(symbol).className).toContain('text-muted-foreground')
    }
    fireEvent.click(screen.getByRole('button', { name: /Export/ }))
    vi.unstubAllGlobals()
    const lines = csv.split('\n').map((line) => line.split(','))
    expect(lines[0].at(-1)).toBe('P&L %')
    const closed = lines.find((line) => line[0] === CLOSED_POSITION.symbol)
    expect(closed?.slice(-2)).toEqual(['-740', ''])
  })

  it('does not colour a zero quantity as a short', async () => {
    await renderPositions([CLOSED_POSITION])

    // Symbol, exchange, product, quantity - the fourth cell of the row.
    const row = screen.getByText(CLOSED_POSITION.symbol).closest('tr')
    expect(row).not.toBeNull()
    const quantityCell = within(row as HTMLElement).getAllByRole('cell')[3]

    expect(quantityCell).toHaveTextContent('0')
    expect(quantityCell.className).toContain('text-muted-foreground')
    expect(quantityCell.className).not.toContain('text-sell')
  })

  it('treats a string zero quantity as closed, not as open', async () => {
    // The API does not always send a number. Zerodha's position mapping
    // defaults quantity to the string "0", and a strict `!== 0` reads that as
    // an open position - putting the button back on the exact row this guard
    // exists to clear.
    await renderPositions([{ ...CLOSED_POSITION, quantity: '0' } as unknown as Position])

    expect(
      screen.queryByRole('button', { name: `Close ${CLOSED_POSITION.symbol} position` })
    ).not.toBeInTheDocument()
  })

  it('still offers Close when a live quantity arrives as a string', async () => {
    await renderPositions([{ ...OPEN_POSITION, quantity: '-75' } as unknown as Position])

    expect(
      screen.getByRole('button', { name: `Close ${OPEN_POSITION.symbol} position` })
    ).toBeInTheDocument()
  })

  it('disables Close All when every position is squared off', async () => {
    await renderPositions([CLOSED_POSITION])

    expect(screen.getByRole('button', { name: /Close All/ })).toBeDisabled()
  })

  // SUDARSHAN E58: Upstox lists shares sold out of the holdings as a delivery quantity below zero.
  // Close bought them back, and Close All promised to, which the server never does.
  it('offers no Close and no Close All on shares sold out of the holdings', async () => {
    const SOLD = { ...OPEN_POSITION, symbol: 'GOLDBEES', exchange: 'NSE', product: 'CNC' }
    await renderPositions([{ ...SOLD, quantity: -40 } as Position])
    expect(screen.queryByRole('button', { name: 'Close GOLDBEES position' })).toBeNull()
    expect(screen.getByRole('button', { name: /Close All/ })).toBeDisabled()
  })

  it('still offers Close on a delivery position bought today', async () => {
    const SOLD = { ...OPEN_POSITION, symbol: 'GOLDBEES', exchange: 'NSE', product: 'CNC' }
    await renderPositions([{ ...SOLD, quantity: 40 } as Position])
    expect(screen.getByRole('button', { name: 'Close GOLDBEES position' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Close All/ })).toBeEnabled()
  })
})

// SUDARSHAN M4.15, M6.9: on a phone a position is a card whose sheet opens the
// phone chart; a wide screen keeps upstream's link into the terminal.
describe('Positions chart link', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
  })
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it("opens the phone chart from a position's sheet on a phone", async () => {
    fakeScreen('phone')
    mocks.getPositions.mockResolvedValue({ status: 'success', data: [OPEN_POSITION] })
    render(
      <QueryClientProvider client={createQueryClient()}>
        <Positions />
      </QueryClientProvider>
    )
    const card = await screen.findByRole('button', { name: /NIFTY 25,000 CE/ })
    act(() => card.click())

    expect(
      screen.getByRole('link', { name: `Open the chart for ${OPEN_POSITION.symbol} on NFO` })
    ).toHaveAttribute('href', `/chart/NFO/${OPEN_POSITION.symbol}`)
  })

  it('opens the terminal from it on a wide screen, as upstream does', async () => {
    fakeScreen('wide')
    await renderPositions([OPEN_POSITION])

    expect(
      screen.getByRole('link', { name: `Open chart for ${OPEN_POSITION.symbol} on NFO` })
    ).toHaveAttribute('href', `/trading?symbol=${OPEN_POSITION.symbol}&exchange=NFO`)
  })
})

// SUDARSHAN v0.25.0 (owner, 14 Dec): with no filter set and no position, the wide page said
// "No positions match your filters / Try adjusting or clearing your filters to see results.",
// sending him to look for a filter that was never set.
describe('Positions with nothing to show, on a wide screen', () => {
  const FILTER_WORDS = 'No positions match your filters'
  const NONE = 'No open positions'
  // v0.25.0 phone review L6: words true with the market shut and for a position carried from an
  // earlier day ("Positions you take today show here, moving with every tick." was neither).
  const WHAT_SHOWS = 'Your open positions show here.'

  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    fakeScreen('wide')
  })
  afterEach(() => {
    vi.restoreAllMocks()
  })

  /** The page as saved before: its grouping and filters, as upstream keeps them. */
  function saved(prefs: { grouping?: string; product?: string[]; direction?: string[] }) {
    localStorage.setItem(
      'openalgo_positions_prefs',
      JSON.stringify({
        grouping: prefs.grouping ?? 'none',
        filters: {
          product: prefs.product ?? [],
          direction: prefs.direction ?? [],
          exchange: [],
        },
      })
    )
  }

  async function renderBook(positions: Position[]) {
    mocks.getPositions.mockResolvedValue({ status: 'success', data: positions })
    render(<Positions />)
    // The read has answered once the spinner gives way to the table or its empty state.
    await screen.findByText(new RegExp(`${NONE}|${FILTER_WORDS}|${positions[0]?.symbol ?? NONE}`))
  }

  it('THE DEFECT: with no filter set, says there are no open positions and what shows there', async () => {
    await renderBook([])

    expect(screen.getByText(NONE)).toBeInTheDocument()
    expect(screen.getByText(WHAT_SHOWS)).toBeInTheDocument()
    expect(screen.queryByText(/today|tick/i)).not.toBeInTheDocument()
    expect(screen.queryByText(FILTER_WORDS)).not.toBeInTheDocument()
    expect(screen.queryByText(/Try adjusting/)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Clear Filters' })).not.toBeInTheDocument()
  })

  it('says the same with only a grouping chosen, which hides nothing', async () => {
    saved({ grouping: 'underlying' })
    await renderBook([])

    expect(screen.getByText(NONE)).toBeInTheDocument()
    expect(screen.queryByText(FILTER_WORDS)).not.toBeInTheDocument()
  })

  it('says there is none, not that a filter hides it, when a filter is set and none is open', async () => {
    saved({ product: ['MIS'] })
    await renderBook([])

    expect(screen.getByText(NONE)).toBeInTheDocument()
    expect(screen.queryByText(FILTER_WORDS)).not.toBeInTheDocument()
  })

  it('does not list shares sold out of the holdings under Short (E61)', async () => {
    saved({ direction: ['SHORT'] })
    const share = { ...OPEN_POSITION, exchange: 'NSE' }
    const sold = { ...share, symbol: 'GOLDBEES', product: 'CNC', quantity: -40 }
    const short = { ...share, symbol: 'SBIN', product: 'MIS', quantity: -10 }
    mocks.getPositions.mockResolvedValue({ status: 'success', data: [sold, short] })
    render(<Positions />)

    expect(await screen.findByText('SBIN')).toBeInTheDocument()
    expect(screen.queryByText('GOLDBEES')).not.toBeInTheDocument()
  })

  it("keeps upstream's words and Clear Filters when a filter hides every position", async () => {
    // A pin: upstream's own behaviour, unchanged (it passes before and after).
    saved({ product: ['MIS'] })
    mocks.getPositions.mockResolvedValue({ status: 'success', data: [OPEN_POSITION] })
    render(<Positions />)

    expect(await screen.findByText(FILTER_WORDS)).toBeInTheDocument()
    expect(
      screen.getByText('Try adjusting or clearing your filters to see results.')
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Clear Filters' })).toBeInTheDocument()
    expect(screen.queryByText(NONE)).not.toBeInTheDocument()
  })
})
