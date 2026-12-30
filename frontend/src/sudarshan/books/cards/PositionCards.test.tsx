/**
 * Positions on a phone (M6.9), through the real Positions page at 390px: one
 * card per position with its figures in words and signs (never colour alone),
 * prices that move with ticks and grey out when ticks stop, closed positions
 * grouped below, and a sheet whose Exit, Exit all and Add are the page's own
 * calls. Back closes what is open before it leaves the page. On a wide screen
 * the table is upstream's, unchanged.
 */
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Position } from '@/types/trading'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))

const api = vi.hoisted(() => ({
  getPositions: vi.fn(),
  getMultiQuotes: vi.fn(),
  closePosition: vi.fn(),
  closeAllPositions: vi.fn(),
  contractOf: vi.fn(),
}))
vi.mock('@/api/trading', () => ({
  tradingApi: {
    getPositions: (...args: unknown[]) => api.getPositions(...args),
    getMultiQuotes: (...args: unknown[]) => api.getMultiQuotes(...args),
    closePosition: (...args: unknown[]) => api.closePosition(...args),
    closeAllPositions: (...args: unknown[]) => api.closeAllPositions(...args),
  },
}))
vi.mock('@/sudarshan/watchlist/api', () => ({
  contractOf: (...args: unknown[]) => api.contractOf(...args),
}))
const auth = vi.hoisted(() => ({
  facts: {
    apiKey: 'test-api-key' as string | null,
    sessionChecked: true,
    brokerSessionExpired: false,
    user: { broker: 'upstox' },
  },
}))
vi.mock('@/stores/authStore', () => ({
  useAuthStore: Object.assign(() => auth.facts, { getState: () => auth.facts }),
}))
const theme = vi.hoisted(() => ({ appMode: 'live' }))
vi.mock('@/stores/themeStore', () => ({
  onModeChange: () => () => {},
  useThemeStore: (pick: (state: { appMode: string }) => unknown) => pick(theme),
}))
vi.mock('@/utils/toast', () => ({
  showToast: { success: vi.fn(), error: vi.fn(), info: vi.fn(), warning: vi.fn() },
}))

/** How often the page itself renders: it asks for the supported exchanges once a render. */
const page = vi.hoisted(() => ({ renders: 0 }))
vi.mock('@/hooks/useSupportedExchanges', () => ({
  useSupportedExchanges: () => {
    page.renders += 1
    return { isCrypto: false }
  },
}))

const calendar = vi.hoisted(() => ({
  isMarketOpen: () => true,
  isAnyMarketOpen: () => true,
  isLoading: false,
  error: null,
}))
vi.mock('@/hooks/useMarketStatus', () => ({ useMarketStatus: () => calendar }))

const socket = vi.hoisted(() => {
  const handlers = new Map<string, Set<(...args: unknown[]) => void>>()
  return {
    on(event: string, handler: (...args: unknown[]) => void) {
      handlers.set(event, (handlers.get(event) ?? new Set()).add(handler))
      return this
    },
    off(event: string, handler: (...args: unknown[]) => void) {
      handlers.get(event)?.delete(handler)
      return this
    },
    fire(event: string, ...args: unknown[]) {
      for (const handler of [...(handlers.get(event) ?? [])]) handler(...args)
    },
    clear: () => handlers.clear(),
  }
})
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket }),
}))

// The real ticket streams its own quote and posts orders; what matters here is
// that Add opens it on the position's instrument, side, lot and product.
vi.mock('@/components/trading/PlaceOrderDialog', async () => {
  const { createElement } = await import('react')
  return {
    PlaceOrderDialog: (props: Record<string, unknown>) =>
      props.open
        ? createElement(
            'section',
            { 'aria-label': 'Order ticket' },
            [
              props.action,
              props.symbol,
              props.exchange,
              `lot ${props.lotSize}`,
              `tick ${props.tickSize}`,
              `product ${props.product ?? 'default'}`,
              props.strategy,
            ].join(' '),
            createElement(
              'button',
              {
                type: 'button',
                onClick: () => (props.onOpenChange as (open: boolean) => void)(false),
              },
              'Close ticket'
            )
          )
        : null,
  }
})

import Positions from '@/pages/Positions'
import { resetSentForTests } from '@/sudarshan/books/sent'
import {
  back,
  expectAvailable,
  expectUnavailable,
  frame,
  openDialog,
  pass,
  renderBook,
  settle,
  where,
} from '@/test/bookPages'
import { fakeClock, frames } from '@/test/frames'
import { feed } from '@/test/marketDataHarness'
import { fakeScreen } from '@/test/screenWidth'
import { NOTHING_TO_EXIT, SOLD_NOT_SHORT, SOLD_TODAY } from './PositionCards'
import { STALE } from './parts'

vi.setConfig({ testTimeout: 15_000 })

const CALL = 'NIFTY27OCT2625900CE'
const PUT = 'BANKNIFTY27OCT2657500PE'
const FUT = 'NIFTY27OCT26FUT'

/** Bought 65 at 142.50, the book read at 152.50: +650 open. */
const LONG = {
  symbol: CALL,
  exchange: 'NFO',
  product: 'MIS',
  quantity: 65,
  average_price: 142.5,
  ltp: 152.5,
  pnl: 650,
  pnlpercent: 7.02,
  realised: 0,
  unrealised: 650,
  day_buy_quantity: 65,
  day_buy_value: 9262.5,
  day_sell_quantity: 0,
  day_sell_value: 0,
  overnight_quantity: 0,
} as Position

/** Sold 30 at 228.40, carried: +483 open. */
const SHORT = {
  symbol: PUT,
  exchange: 'NFO',
  product: 'NRML',
  quantity: -30,
  average_price: 228.4,
  ltp: 212.3,
  pnl: 483,
  pnlpercent: 7.05,
  realised: 0,
  unrealised: 483,
} as Position

/** Squared off today with 1,200 booked. */
const CLOSED = {
  symbol: FUT,
  exchange: 'NFO',
  product: 'MIS',
  quantity: 0,
  average_price: 0,
  ltp: 25921.4,
  pnl: 1200,
  pnlpercent: 0,
  realised: 1200,
  unrealised: 0,
} as Position

/**
 * Carried in from yesterday, as Upstox's book reads it (sudarshan/books/tests, CARRIED):
 * bought 65 at 100, closed yesterday at 118.40, last 130. Realised and unrealised are the
 * day's (0 and 754), pnl the net (1,950): they do not add up, so only the total is shown.
 */
const CARRIED = {
  symbol: 'NIFTY27OCT2625700CE',
  exchange: 'NFO',
  product: 'NRML',
  quantity: 65,
  average_price: 100,
  ltp: 130,
  pnl: 1950,
  pnlpercent: 30,
  realised: 0,
  unrealised: 754,
  day_buy_quantity: 0,
  day_buy_value: 0,
  day_sell_quantity: 0,
  day_sell_value: 0,
  overnight_quantity: 65,
} as Position

/** Carried in and squared off today: 900 net, of which the day's part is 300. */
const CLOSED_CARRIED = {
  symbol: 'BANKNIFTY27OCT2657000CE',
  exchange: 'NFO',
  product: 'NRML',
  quantity: 0,
  average_price: 0,
  ltp: 410,
  pnl: 900,
  pnlpercent: 0,
  realised: 300,
  unrealised: 0,
} as Position

/** 40 shares sold out of the holdings, as Upstox's positions show them: delivery, below zero (E58). */
const SOLD = {
  symbol: 'GOLDBEES',
  exchange: 'NSE',
  product: 'CNC',
  quantity: -40,
  average_price: 102.61,
  ltp: 102.71,
  pnl: -4,
  pnlpercent: -0.1,
  realised: 0,
  unrealised: -4,
  day_buy_quantity: 0,
  day_buy_value: 0,
  day_sell_quantity: 40,
  day_sell_value: 4104.4,
  overnight_quantity: 0,
} as Position

function book(...positions: Position[]) {
  return { status: 'success', data: positions }
}

function tick(symbol: string, data: Record<string, unknown>) {
  act(() => {
    feed.push(symbol, 'NFO', data)
    frames.flush()
  })
}

function card(name: RegExp) {
  return screen.getByRole('button', { name })
}

/** The NIFTY call's card among the closed ones, once the book says it is closed. */
function closedCall() {
  return document.querySelector(`li[data-position="NFO:${CALL}:MIS"][data-closed]`)
}

async function renderPhone(...positions: Position[]) {
  api.getPositions.mockResolvedValue(book(...positions))
  fakeScreen('phone')
  renderBook('/positions', <Positions />)
  await settle()
}

function user() {
  return userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
}

beforeEach(() => {
  fakeClock()
  resetSentForTests()
  theme.appMode = 'live'
  frames.install()
  feed.reset()
  socket.clear()
  localStorage.clear()
  page.renders = 0
  api.getPositions.mockReset()
  api.getMultiQuotes.mockReset().mockResolvedValue({ status: 'success', results: [] })
  api.closePosition.mockReset().mockResolvedValue({ status: 'success', message: 'Closed' })
  api.closeAllPositions.mockReset().mockResolvedValue({ status: 'success' })
  api.contractOf.mockReset().mockResolvedValue({ lotSize: 65, tickSize: 0.05 })
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('Positions on a phone: the cards', () => {
  it('exports the positions from the app’s own route, never following its redirect (B3)', async () => {
    const tap = user()
    const fetch = vi.fn(async () => ({ ok: false, status: 0, headers: { get: () => null } }))
    vi.stubGlobal('fetch', fetch)
    await renderPhone(LONG)
    await tap.click(screen.getByRole('button', { name: 'Export positions' }))
    expect(fetch).toHaveBeenCalledWith(
      '/positions/export',
      expect.objectContaining({ redirect: 'manual' })
    )
  })

  it('shows each open position as a card, its figures carried by signs and words', async () => {
    await renderPhone(LONG, SHORT)
    expect(screen.queryByRole('table')).toBeNull()

    const long = card(/NIFTY 25,900 CE/)
    expect(long).toHaveTextContent('MIS')
    expect(long).toHaveTextContent('+65LONG')
    expect(long).toHaveTextContent('NFO · 27 Oct 2026 · Avg 142.50')
    // v0.16.0 phone review L5: the line wraps rather than cutting the average price, which is
    // kept whole ("Avg 25,850..." at 320 px with Larger text).
    const average = within(long).getByText('Avg 142.50')
    expect(average).toHaveClass('whitespace-nowrap')
    expect(average.parentElement).not.toHaveClass('truncate')
    expect(long).toHaveTextContent('LTP152.50')
    expect(long).toHaveTextContent('+₹650.00')
    expect(long).toHaveTextContent('+7.02%')
    // The P&L's arrow points the way its sign does.
    expect(long.querySelector('span[data-direction="up"] > svg')).toHaveAttribute(
      'data-direction',
      'up'
    )

    const short = card(/BANKNIFTY 57,500 PE/)
    expect(short).toHaveTextContent('NRML')
    expect(short).toHaveTextContent('−30SHORT')
    const side = short.querySelector('[data-side="SHORT"]')
    expect(side).toHaveClass('text-[color:var(--sell-solid)]')
    expect(long.querySelector('[data-side="LONG"]')).toHaveClass('text-[color:var(--buy-solid)]')
  })

  it('totals the P&L in one big figure, split into realised and unrealised', async () => {
    await renderPhone(LONG, SHORT, CLOSED)
    const total = screen.getByTestId('positions-total')
    expect(total).toHaveTextContent('+₹2,333.00')
    expect(total.querySelector('svg[data-direction="up"]')).not.toBeNull()
    expect(total.querySelector('.sd-display')).not.toBeNull()
    const summary = screen.getByRole('region', { name: 'Total P&L' })
    expect(summary).toHaveTextContent('Realised +₹1,200.00')
    expect(summary).toHaveTextContent('Unrealised +₹1,133.00')
    expect(summary).toHaveTextContent('2 open positions')
  })

  it('shows the total alone when a position’s booked and open do not add up to its P&L', async () => {
    await renderPhone(LONG, CARRIED)
    const summary = screen.getByRole('region', { name: 'Total P&L' })
    expect(screen.getByTestId('positions-total')).toHaveTextContent('+₹2,600.00')
    expect(summary).not.toHaveTextContent('Realised')
    expect(summary).not.toHaveTextContent('Unrealised')
  })

  it('keeps a closed position’s booked figure at its P&L, and the total alone', async () => {
    await renderPhone(LONG, CLOSED_CARRIED)
    const closed = screen.getByRole('region', { name: 'Closed (1)' })
    const row = within(closed).getByRole('button', { name: /BANKNIFTY 57,000 CE/ })
    expect(row).toHaveTextContent('+₹900.00')
    expect(row).toHaveTextContent('Booked')
    expect(screen.getByRole('region', { name: 'Total P&L' })).not.toHaveTextContent('Realised')
  })

  it('moves the P&L and the LTP with every tick, with the last tick’s arrow', async () => {
    await renderPhone(LONG, SHORT)

    tick(CALL, { ltp: 154.5 })
    let long = card(/NIFTY 25,900 CE/)
    // 650 + (154.50 - 152.50) x 65
    expect(long).toHaveTextContent('+₹780.00')
    expect(long.querySelector('[data-tick="up"]')).toHaveTextContent('154.50')

    tick(CALL, { ltp: 150 })
    long = card(/NIFTY 25,900 CE/)
    expect(long).toHaveTextContent('+₹487.50')
    expect(long.querySelector('[data-tick="down"]')).toHaveTextContent('150.00')
    expect(screen.getByTestId('positions-total')).toHaveTextContent('+₹970.50')
    expect(screen.getByText('Real-time')).toBeInTheDocument()
  })

  it('greys a position whose ticks have stopped, keeping its sign, arrow and a clock', async () => {
    await renderPhone(LONG)
    tick(CALL, { ltp: 149 })
    const total = screen.getByTestId('positions-total')
    expect(total).toHaveClass('text-[color:var(--up)]')
    await pass(12_000)

    const long = card(/NIFTY 25,900 CE/)
    expect(long.closest('li')).toHaveAttribute('data-stale', 'true')
    const pnl = long.querySelector('span[data-direction]') as HTMLElement
    expect(pnl).toHaveAttribute('data-stale', 'true')
    expect(pnl).toHaveClass(STALE)
    expect(pnl).not.toHaveClass('text-[color:var(--up)]')
    expect(pnl).toHaveTextContent('+₹422.50')
    expect(pnl.querySelector(':scope > svg')).toHaveAttribute('data-direction', 'up')
    const percent = [...long.querySelectorAll('span[data-stale]')].find((el) =>
      el.textContent?.endsWith('%')
    )
    expect(percent).toHaveClass(STALE)
    const ltp = long.querySelector('[data-tick="down"]') as HTMLElement
    expect(ltp).toHaveAttribute('data-stale', 'true')
    expect(ltp).toHaveClass('text-muted-foreground')
    // The big total too: grey, still signed and with its arrow.
    expect(screen.getByTestId('positions-total')).toHaveClass(STALE)
    expect(screen.getByTestId('positions-total')).not.toHaveClass('text-[color:var(--up)]')
    expect(screen.getByTestId('positions-total')).toHaveTextContent('+₹422.50')
    expect(screen.getByText(/Stale · updated 12s ago/)).toBeInTheDocument()
  })

  it('points a losing position’s arrow down, its own arrow, not the last tick’s', async () => {
    // Bought at 142.50, now 130: a loss, while the last tick was up.
    await renderPhone({ ...LONG, ltp: 129, pnl: -877.5, pnlpercent: -9.47 } as Position)
    tick(CALL, { ltp: 130 })
    const long = card(/NIFTY 25,900 CE/)
    const pnl = long.querySelector('span[data-direction]') as HTMLElement
    expect(pnl).toHaveAttribute('data-direction', 'down')
    expect(pnl.querySelector(':scope > svg')).toHaveAttribute('data-direction', 'down')
    expect(long.querySelector('[data-tick="up"]')).toHaveTextContent('130.00')
    const total = screen.getByTestId('positions-total')
    // The arrow stays with the figure, in its one unbreakable box (lane v0240-polish).
    expect(total.querySelector('[data-figure] > svg')).toHaveAttribute('data-direction', 'down')
  })

  it('groups closed positions below, muted, with what they booked', async () => {
    await renderPhone(LONG, CLOSED)
    const open = screen.getByRole('list', { name: 'Open positions' })
    expect(within(open).queryByText('NIFTY FUT')).toBeNull()

    const closed = screen.getByRole('region', { name: 'Closed (1)' })
    const row = within(closed).getByRole('button', { name: /NIFTY FUT/ })
    expect(row).toHaveTextContent('+₹1,200.00')
    expect(row).toHaveTextContent('Booked')
    expect(row).toHaveTextContent('Closed')
    expect(row).toHaveClass('bg-[color:var(--surface-2)]')
  })

  it('subscribes only what is held: a closed position’s figures are the book’s', async () => {
    await renderPhone(LONG, CLOSED)
    expect(feed.live()).toContain(`NFO:${CALL}:LTP`)
    expect(feed.opened.filter((key) => key.includes(FUT))).toEqual([])
    const closed = screen.getByRole('region', { name: 'Closed (1)' })
    expect(within(closed).getByRole('button', { name: /NIFTY FUT/ })).toHaveTextContent(
      '+₹1,200.00'
    )
    expect(screen.getByTestId('positions-total')).toHaveTextContent('+₹1,850.00')
  })

  it('draws Exit all in the danger colour, which colour-blind mode keeps red', async () => {
    await renderPhone(LONG)
    const all = screen.getByRole('button', { name: 'Exit all' })
    expect(all).toHaveClass('border-destructive', 'text-destructive')
    expect(all.getAttribute('class')).not.toContain('--down')
  })

  it('says plainly when there are no positions', async () => {
    await renderPhone()
    expect(screen.getByText('No open positions')).toBeInTheDocument()
    // v0.25.0 phone review L6: true with the market shut, and for a position carried over.
    expect(screen.getByText('Your open positions show here.')).toBeInTheDocument()
    expect(screen.queryByText(/today|tick/i)).toBeNull()
  })

  it.each([
    ['live', 'live'],
    ['analyze', 'analyzer'],
  ])('waits for no prices in %s mode when every position is closed: the page has no feed line', async (_mode, appMode) => {
    theme.appMode = appMode
    await renderPhone(CLOSED, CLOSED_CARRIED)
    const summary = screen.getByRole('region', { name: 'Total P&L' })
    expect(summary).toHaveTextContent('No open positions')
    // N14.5: the line sits under the page's title now; there is none anywhere.
    expect(document.querySelector('[data-feed]')).toBeNull()
    await pass(60_000)
    expect(document.querySelector('[data-feed]')).toBeNull()
    expect(document.body).not.toHaveTextContent('Waiting for prices')
  })

  // N14.5 (design F8 a): the title, the export and Refresh row and the total card took 290 px
  // at 360 x 800 before the first position. The phone spec measures it; here, what is where.
  it('heads the page in two rows, and loses nothing the header showed', async () => {
    await renderPhone(LONG, SHORT)
    const title = screen.getByRole('heading', { name: 'Positions', level: 1 })
    // Where the figures stand is said under the title, in its row.
    expect(title.parentElement?.querySelector('[data-feed]')).not.toBeNull()
    // Export and Refresh are named 48 dp icons.
    for (const name of ['Export positions', 'Refresh']) {
      const icon = screen.getByRole('button', { name })
      expect(icon).toHaveClass('w-12')
      expect(icon.textContent?.trim()).toBe('')
    }
    // The total, its count and Exit all, in the card's one block (Exit all floated at its top
    // right, the figure beside it or under it: lane v0240-polish).
    const summary = screen.getByRole('region', { name: 'Total P&L' })
    expect(summary).toHaveTextContent('Total P&L· 2 open positions')
    const row = screen.getByTestId('positions-total').parentElement
    expect(row && within(row).getByRole('button', { name: 'Exit all' })).toBeTruthy()
    expect(summary.querySelector('[data-feed]')).toBeNull()
  })

  it('shows Exit all as unavailable with nothing open, and says why when tapped or focused', async () => {
    const tap = user()
    await renderPhone(CLOSED)
    const all = screen.getByRole('button', { name: 'Exit all' })
    expectUnavailable(all)
    expect(all).toHaveAccessibleDescription(NOTHING_TO_EXIT)
    // Grey with a dashed edge: not the danger colour of an Exit all that can be sent.
    expect(all).toHaveClass('border-dashed', 'text-[color:var(--text-tertiary)]')
    expect(all).not.toHaveClass('border-destructive')
    expect(all).not.toHaveClass('text-destructive')
    const why = screen.getByTestId('why-not')
    expect(why).not.toBeVisible()

    await tap.click(all)
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(why).toBeVisible()
    expect(why).toHaveTextContent(NOTHING_TO_EXIT)
    act(() => all.blur())
    expect(why).not.toBeVisible()
    // A tap that does not move focus (a browser that does not focus buttons) still says why.
    fireEvent.click(all)
    expect(why).toBeVisible()
    expect(screen.queryByRole('dialog')).toBeNull()
    act(() => all.focus())
    act(() => all.blur())
    expect(why).not.toBeVisible()
    act(() => all.focus())
    expect(why).toBeVisible()
    expect(api.closeAllPositions).not.toHaveBeenCalled()
  })

  it('shows every position, whatever filters the wide table saved on this device', async () => {
    localStorage.setItem(
      'openalgo_positions_prefs',
      JSON.stringify({
        grouping: 'none',
        filters: { product: ['CNC'], direction: [], exchange: [] },
      })
    )
    await renderPhone(LONG, SHORT)
    expect(card(/NIFTY 25,900 CE/)).toBeInTheDocument()
    expect(card(/BANKNIFTY 57,500 PE/)).toBeInTheDocument()
  })

  it('puts positions of one underlying under a header with their subtotal and a way to the payoff (N11.5)', async () => {
    const future = { ...LONG, symbol: FUT, quantity: -65, pnl: -200, unrealised: -200 } as Position
    await renderPhone(SHORT, LONG, future)
    const list = screen.getByRole('list', { name: 'Open positions' })
    // NIFTY's two come together under their header, in the book's order; BANKNIFTY alone has none.
    expect(
      [...list.children].map(
        (li) => li.getAttribute('data-position-group') ?? li.getAttribute('data-position')
      )
    ).toEqual([`NFO:${PUT}:NRML`, 'NIFTY', `NFO:${CALL}:MIS`, `NFO:${FUT}:MIS`])
    expect(within(list).getByRole('heading', { level: 3 })).toHaveTextContent(
      'NIFTY · 2 positions · +₹450.00'
    )
    expect(
      within(list).getByRole('link', { name: 'Payoff of your NIFTY positions' })
    ).toHaveAttribute('href', '/options?view=payoff&x=NFO&u=NIFTY&from=positions')
    // The subtotal is the cards' own figures: it moves with a tick, with no read.
    tick(CALL, { ltp: 162.5 })
    expect(within(list).getByRole('heading', { level: 3 })).toHaveTextContent('+₹1,100.00')
    // Each card still opens its own sheet.
    await user().click(card(/NIFTY 27 Oct FUT|NIFTY.*FUT/))
    expect(screen.getByRole('dialog')).toHaveTextContent('FUT')
  })

  it('leaves a day with one position of each underlying as it was: no header (N11.5)', async () => {
    await renderPhone(LONG, SHORT)
    const list = screen.getByRole('list', { name: 'Open positions' })
    expect(list.querySelector('[data-position-group]')).toBeNull()
    expect(within(list).queryByRole('link', { name: /Payoff/ })).toBeNull()
  })
})

describe('Positions on a phone: the sheet and its actions', () => {
  it('exits through the page’s own close call, once, after a confirmation', async () => {
    const tap = user()
    await renderPhone(LONG, SHORT)
    await tap.click(card(/NIFTY 25,900 CE/))
    const sheet = screen.getByRole('dialog', { name: 'NIFTY 25,900 CE' })
    expect(sheet).toHaveTextContent('Sell 65 at market')

    await tap.click(within(sheet).getByRole('button', { name: /^Exit(?! part)/ }))
    const confirm = screen.getByRole('dialog', { name: 'Exit NIFTY 25,900 CE?' })
    expect(confirm).toHaveTextContent('Sells 65 (MIS) at market price')
    expect(api.closePosition).not.toHaveBeenCalled()

    await tap.dblClick(within(confirm).getByRole('button', { name: 'Exit' }))
    expect(api.closePosition).toHaveBeenCalledTimes(1)
    expect(api.closePosition).toHaveBeenCalledWith(CALL, 'NFO', 'MIS')
    await waitFor(() => expect(where()).toBe('/positions'))
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('marks the position "Exit sent" and holds its Exit until the book shows the change', async () => {
    const tap = user()
    await renderPhone(LONG, SHORT)
    await tap.click(card(/NIFTY 25,900 CE/))
    await tap.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: /^Exit(?! part)/ })
    )
    await tap.click(
      within(screen.getByRole('dialog', { name: 'Exit NIFTY 25,900 CE?' })).getByRole('button', {
        name: 'Exit',
      })
    )
    await settle()
    expect(api.closePosition).toHaveBeenCalledTimes(1)
    // The broker's book lags the order: the re-read after it still says 65.
    expect(card(/NIFTY 25,900 CE/)).toHaveTextContent('Exit sent')
    expect(card(/BANKNIFTY 57,500 PE/)).not.toHaveTextContent('Exit sent')
    const all = screen.getByRole('button', { name: 'Exit all' })
    expectUnavailable(all)
    // Exit all would size from the same book: it says which exit it waits for.
    expect(all).toHaveAccessibleDescription(
      /^An exit for NIFTY 25,900 CE was sent at \d\d:\d\d:\d\d and has not shown in the book yet\. Check Orders before sending another\.$/
    )
    await tap.click(all)
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByTestId('why-not')).toHaveTextContent('An exit for NIFTY 25,900 CE was sent')
    await tap.click(card(/NIFTY 25,900 CE/))
    const exit = within(screen.getByRole('dialog')).getByRole('button', { name: /^Exit(?! part)/ })
    expect(exit).toBeDisabled()
    expect(exit).toHaveTextContent('Exit sent')
    await tap.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Close' }))

    // The book catches up: the position is closed, and nothing is held any more.
    api.getPositions.mockResolvedValue(book(SHORT, { ...LONG, quantity: 0, pnl: 650 } as Position))
    await tap.click(screen.getByRole('button', { name: 'Refresh' }))
    await settle()
    expect(screen.queryByText('Exit sent')).toBeNull()
    expectAvailable(screen.getByRole('button', { name: 'Exit all' }))
  })

  it('offers Exit again 15 s after an exit the book never showed', async () => {
    const tap = user()
    await renderPhone(LONG)
    await tap.click(card(/NIFTY 25,900 CE/))
    await tap.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: /^Exit(?! part)/ })
    )
    await tap.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Exit' }))
    await settle()
    expect(card(/NIFTY 25,900 CE/)).toHaveTextContent('Exit sent')

    await pass(14_000)
    expect(card(/NIFTY 25,900 CE/)).toHaveTextContent('Exit sent')
    await pass(1_500)
    expect(card(/NIFTY 25,900 CE/)).not.toHaveTextContent('Exit sent')
    await tap.click(card(/NIFTY 25,900 CE/))
    expect(
      within(screen.getByRole('dialog')).getByRole('button', { name: /^Exit(?! part)/ })
    ).toBeEnabled()
  })

  it('holds nothing when the exit was refused, so it can be tried again', async () => {
    const tap = user()
    api.closePosition.mockResolvedValue({ status: 'error', message: 'Not now' })
    await renderPhone(LONG)
    await tap.click(card(/NIFTY 25,900 CE/))
    await tap.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: /^Exit(?! part)/ })
    )
    await tap.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Exit' }))
    await settle()
    expect(api.closePosition).toHaveBeenCalledTimes(1)
    expect(card(/NIFTY 25,900 CE/)).not.toHaveTextContent('Exit sent')
    expectAvailable(screen.getByRole('button', { name: 'Exit all' }))
  })

  it('marks every open position "Exit sent" after Exit all', async () => {
    const tap = user()
    await renderPhone(LONG, SHORT, CLOSED)
    await tap.click(screen.getByRole('button', { name: 'Exit all' }))
    await tap.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Exit all' }))
    await settle()
    expect(api.closeAllPositions).toHaveBeenCalledTimes(1)
    expect(card(/NIFTY 25,900 CE/)).toHaveTextContent('Exit sent')
    expect(card(/BANKNIFTY 57,500 PE/)).toHaveTextContent('Exit sent')
    expectUnavailable(screen.getByRole('button', { name: 'Exit all' }))
    await pass(15_500)
    expect(screen.queryByText('Exit sent')).toBeNull()
  })

  it('says an exit goes to the sandbox when Analyze mode is on', async () => {
    const tap = user()
    theme.appMode = 'analyzer'
    await renderPhone(LONG, SHORT)
    await tap.click(card(/NIFTY 25,900 CE/))
    const sheet = screen.getByRole('dialog')
    expect(within(sheet).getByRole('button', { name: /^Exit(?! part)/ })).toHaveTextContent(
      'Sell 65 in the sandbox'
    )
    const add = within(sheet).getByRole('button', { name: /^Add/ })
    expect(add).toHaveTextContent('Buy more in the sandbox')
    await tap.click(within(sheet).getByRole('button', { name: /^Exit(?! part)/ }))
    expect(screen.getByRole('dialog', { name: 'Exit NIFTY 25,900 CE?' })).toHaveTextContent(
      'Sells 65 (MIS) at market price in the sandbox to close this position. ' +
        'Analyze mode is on, so nothing goes to Upstox.'
    )
    back()
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())

    await tap.click(screen.getByRole('button', { name: 'Exit all' }))
    // N14.4: and it names what it closes, by position, side and size.
    expect(screen.getByRole('dialog', { name: 'Exit all positions?' })).toHaveTextContent(
      'This closes all 2 open positions at market price in the sandbox: ' +
        'sell 65 NIFTY 25,900 CE and buy 30 BANKNIFTY 57,500 PE. ' +
        'Analyze mode is on, so nothing goes to Upstox.'
    )
  })

  it('names no sandbox when orders go to the broker', async () => {
    const tap = user()
    await renderPhone(LONG)
    await tap.click(card(/NIFTY 25,900 CE/))
    const sheet = screen.getByRole('dialog')
    expect(sheet).not.toHaveTextContent('sandbox')
    await tap.click(within(sheet).getByRole('button', { name: /^Exit(?! part)/ }))
    const confirm = screen.getByRole('dialog', { name: 'Exit NIFTY 25,900 CE?' })
    expect(confirm).toHaveTextContent('This cannot be undone.')
    expect(confirm).not.toHaveTextContent('sandbox')
  })

  it('exits the position whose sheet it is: the second card’s, not the first', async () => {
    const tap = user()
    await renderPhone(LONG, SHORT)
    await tap.click(card(/BANKNIFTY 57,500 PE/))
    await tap.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: /^Exit(?! part)/ })
    )
    await tap.click(
      within(screen.getByRole('dialog', { name: 'Exit BANKNIFTY 57,500 PE?' })).getByRole(
        'button',
        {
          name: 'Exit',
        }
      )
    )
    expect(api.closePosition).toHaveBeenCalledTimes(1)
    expect(api.closePosition).toHaveBeenCalledWith(PUT, 'NFO', 'NRML')
  })

  it('sends one exit for two taps in the same moment', async () => {
    const tap = user()
    await renderPhone(LONG)
    await tap.click(card(/NIFTY 25,900 CE/))
    await tap.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: /^Exit(?! part)/ })
    )
    const exit = within(screen.getByRole('dialog', { name: 'Exit NIFTY 25,900 CE?' })).getByRole(
      'button',
      { name: 'Exit' }
    )
    act(() => {
      exit.click()
      exit.click()
    })
    await settle()
    expect(api.closePosition).toHaveBeenCalledTimes(1)
  })

  it('closes an exit confirmation once the book shows the position closed, sending nothing', async () => {
    const tap = user()
    // After every commit: never the confirmation open over the closed position.
    const both: string[] = []
    api.getPositions.mockResolvedValue(book(LONG, SHORT))
    fakeScreen('phone')
    renderBook('/positions', <Positions />, undefined, {
      onCommit: () => {
        if (closedCall() && openDialog('Exit NIFTY 25,900 CE?')) both.push(where())
      },
    })
    await settle()
    await tap.click(card(/NIFTY 25,900 CE/))
    await tap.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: /^Exit(?! part)/ })
    )
    expect(screen.getByRole('dialog', { name: 'Exit NIFTY 25,900 CE?' })).toBeInTheDocument()

    // Squared off elsewhere (the broker's app, a stop): the next read says so.
    api.getPositions.mockResolvedValue(book({ ...LONG, quantity: 0, pnl: 650 } as Position, SHORT))
    act(() =>
      socket.fire('order_update', { mode: 'live', orderid: 'x1', order_status: 'complete' })
    )
    await pass(3_000)
    await settle()
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: 'Exit NIFTY 25,900 CE?' })).toBeNull()
    )
    // The address leaves the step too: Back from here leaves the page.
    expect(where()).toBe('/positions')
    expect(both).toEqual([])
    expect(api.closePosition).not.toHaveBeenCalled()
  })

  it('closes the Add ticket once the book shows the position closed, its address too', async () => {
    const tap = user()
    const ticket = () => screen.queryByRole('region', { name: 'Order ticket' })
    const both: string[] = []
    api.getPositions.mockResolvedValue(book(LONG, SHORT))
    fakeScreen('phone')
    renderBook('/positions', <Positions />, undefined, {
      onCommit: () => {
        if (closedCall() && ticket()) both.push(where())
      },
    })
    await settle()
    await tap.click(card(/NIFTY 25,900 CE/))
    const add = within(screen.getByRole('dialog')).getByRole('button', { name: /^Add/ })
    await waitFor(() => expect(add).toBeEnabled())
    await tap.click(add)
    expect(ticket()).toBeInTheDocument()
    expect(where()).toContain('act=add')

    api.getPositions.mockResolvedValue(book({ ...LONG, quantity: 0, pnl: 650 } as Position, SHORT))
    act(() =>
      socket.fire('order_update', { mode: 'live', orderid: 'x1', order_status: 'complete' })
    )
    await pass(3_000)
    await settle()
    await waitFor(() => expect(ticket()).toBeNull())
    expect(where()).toBe('/positions')
    expect(both).toEqual([])
  })

  it('makes the same call as the wide table’s close button', async () => {
    const tap = user()
    api.getPositions.mockResolvedValue(book(SHORT))
    fakeScreen('wide')
    const wide = renderBook('/positions', <Positions />)
    await settle()
    await tap.click(screen.getByRole('button', { name: `Close ${PUT} position` }))
    await tap.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Exit' }))
    expect(api.closePosition).toHaveBeenLastCalledWith(PUT, 'NFO', 'NRML')

    wide.unmount()
    vi.restoreAllMocks()
    api.closePosition.mockClear()
    // The table's exit holds the phone's too (sentExits.test.tsx); this compares the calls.
    resetSentForTests()
    await renderPhone(SHORT)
    await tap.click(card(/BANKNIFTY 57,500 PE/))
    await tap.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: /^Exit(?! part)/ })
    )
    const confirm = screen.getByRole('dialog', { name: 'Exit BANKNIFTY 57,500 PE?' })
    expect(confirm).toHaveTextContent('Buys 30 (NRML) at market price')
    await tap.click(within(confirm).getByRole('button', { name: 'Exit' }))
    expect(api.closePosition).toHaveBeenLastCalledWith(PUT, 'NFO', 'NRML')
  })

  it('exits everything through the page’s close-all, after a confirmation', async () => {
    const tap = user()
    await renderPhone(LONG, SHORT, CLOSED)
    await tap.click(screen.getByRole('button', { name: 'Exit all' }))
    const confirm = screen.getByRole('dialog', { name: 'Exit all positions?' })
    expect(confirm).toHaveTextContent('closes all 2 open positions at market price')
    await tap.click(within(confirm).getByRole('button', { name: 'Exit all' }))
    expect(api.closeAllPositions).toHaveBeenCalledTimes(1)
  })

  it('shows shares sold out of the holdings as sold, never as a short to exit (E58)', async () => {
    const tap = user()
    await renderPhone(SOLD)
    // Not counted, so Exit all has nothing to send, and says so.
    expect(screen.getByRole('region', { name: 'Total P&L' })).toHaveTextContent('No open positions')
    const all = screen.getByRole('button', { name: 'Exit all' })
    expectUnavailable(all)
    expect(all).toHaveAccessibleDescription(NOTHING_TO_EXIT)
    const list = screen.getByRole('list', { name: 'Sold from holdings' })
    expect(list).toHaveTextContent(SOLD_TODAY)
    expect(list).toHaveTextContent('SOLD')
    expect(list).not.toHaveTextContent('SHORT')
    expect(list).not.toHaveTextContent('No stop')
    // The day's total keeps the figure the book gives it.
    expect(screen.getByRole('region', { name: 'Total P&L' })).toHaveTextContent('₹4.00')

    await tap.click(within(list).getByRole('button', { name: /GOLDBEES/ }))
    const sheet = screen.getByRole('dialog', { name: 'GOLDBEES' })
    expect(sheet).toHaveTextContent(SOLD_NOT_SHORT)
    for (const name of [/^Exit/, /^Add/, /^Stop/, /^Target/]) {
      expect(within(sheet).queryByRole('button', { name })).toBeNull()
    }
    expect(sheet).toHaveTextContent('Sold today')
    expect(api.closePosition).not.toHaveBeenCalled()
  })

  it('leaves the sold shares out of Exit all beside a position that is open (E58)', async () => {
    const tap = user()
    await renderPhone(LONG, SOLD)
    expect(screen.getByRole('region', { name: 'Total P&L' })).toHaveTextContent('1 open position')
    await tap.click(screen.getByRole('button', { name: 'Exit all' }))
    const confirm = screen.getByRole('dialog', { name: 'Exit all positions?' })
    expect(confirm).toHaveTextContent('This closes your open position at market price: sell 65')
    expect(confirm).not.toHaveTextContent('GOLDBEES')
    await tap.click(within(confirm).getByRole('button', { name: 'Exit all' }))
    expect(api.closeAllPositions).toHaveBeenCalledTimes(1)
    await settle()
    // Nothing went for them, so nothing says that an exit did.
    expect(screen.getByRole('list', { name: 'Open positions' })).toHaveTextContent('Exit sent')
    expect(screen.getByRole('list', { name: 'Sold from holdings' })).not.toHaveTextContent(
      'Exit sent'
    )
  })

  it('still exits a delivery position bought today, and an intraday short of shares', async () => {
    await renderPhone(
      { ...SOLD, quantity: 40, symbol: 'SBIN' } as Position,
      { ...SOLD, product: 'MIS', symbol: 'INFY' } as Position
    )
    expect(screen.getByRole('region', { name: 'Total P&L' })).toHaveTextContent('2 open positions')
    expect(screen.queryByRole('list', { name: 'Sold from holdings' })).toBeNull()
    expect(screen.getByRole('list', { name: 'Open positions' })).toHaveTextContent('SHORT')
  })

  it('offers no Exit all and no Exit when every position is closed', async () => {
    const tap = user()
    await renderPhone(CLOSED)
    expectUnavailable(screen.getByRole('button', { name: 'Exit all' }))
    await tap.click(card(/NIFTY FUT/))
    const sheet = screen.getByRole('dialog', { name: 'NIFTY FUT' })
    expect(within(sheet).queryByRole('button', { name: /^Exit(?! part)/ })).toBeNull()
    expect(within(sheet).queryByRole('button', { name: /^Add/ })).toBeNull()
    expect(sheet).toHaveTextContent('Realised+₹1,200.00')
    expect(api.closePosition).not.toHaveBeenCalled()
  })

  it('adds through the app’s order ticket on the same side and product, one lot', async () => {
    const tap = user()
    await renderPhone(LONG, SHORT)
    await tap.click(card(/BANKNIFTY 57,500 PE/))
    const add = within(screen.getByRole('dialog')).getByRole('button', { name: /^Add/ })
    await waitFor(() => expect(add).toBeEnabled())
    await tap.click(add)
    expect(screen.getByRole('region', { name: 'Order ticket' })).toHaveTextContent(
      `SELL ${PUT} NFO lot 65 tick 0.05 product NRML Positions`
    )
    expect(api.contractOf).toHaveBeenCalledWith('test-api-key', PUT, 'NFO')
  })

  it('shows the broker’s details: booked, open, bought and sold today, carried', async () => {
    const tap = user()
    await renderPhone(LONG)
    await tap.click(card(/NIFTY 25,900 CE/))
    const details = within(screen.getByRole('dialog')).getByRole('region', { name: 'Details' })
    expect(details).toHaveTextContent('Average price142.50')
    expect(details).toHaveTextContent('Realised₹0.00')
    expect(details).toHaveTextContent('Unrealised+₹650.00')
    expect(details).toHaveTextContent('Bought today65 · ₹9,262.50')
    expect(details).toHaveTextContent('Sold today0 · ₹0.00')
    expect(details).toHaveTextContent('Overnight quantity0')
    expect(details).toHaveTextContent('ProductMIS · Intraday')

    tick(CALL, { ltp: 154.5 })
    expect(details).toHaveTextContent('Unrealised+₹780.00')
  })

  it('leaves booked and open out of a carried position’s sheet: they do not add up', async () => {
    const tap = user()
    await renderPhone(CARRIED)
    await tap.click(card(/NIFTY 25,700 CE/))
    const sheet = screen.getByRole('dialog', { name: 'NIFTY 25,700 CE' })
    expect(sheet).toHaveTextContent('+₹1,950.00')
    const details = within(sheet).getByRole('region', { name: 'Details' })
    expect(details).not.toHaveTextContent('Realised')
    expect(details).not.toHaveTextContent('Unrealised')
    expect(details).toHaveTextContent('Overnight quantity+65')
  })

  it('leaves out the details a broker does not send', async () => {
    const tap = user()
    const bare = { ...LONG } as Record<string, unknown>
    for (const key of ['realised', 'unrealised', 'day_buy_quantity', 'day_buy_value'])
      delete bare[key]
    for (const key of ['day_sell_quantity', 'day_sell_value', 'overnight_quantity'])
      delete bare[key]
    await renderPhone(bare as unknown as Position)
    expect(screen.getByRole('region', { name: 'Total P&L' })).not.toHaveTextContent('Realised')
    await tap.click(card(/NIFTY 25,900 CE/))
    const details = within(screen.getByRole('dialog')).getByRole('region', { name: 'Details' })
    expect(details).not.toHaveTextContent('Bought today')
    expect(details).not.toHaveTextContent('Overnight')
  })

  it('opens the phone chart from the sheet', async () => {
    const tap = user()
    await renderPhone(LONG)
    await tap.click(card(/NIFTY 25,900 CE/))
    const chart = within(screen.getByRole('dialog')).getByRole('link', {
      name: `Open the chart for ${CALL} on NFO`,
    })
    expect(chart).toHaveAttribute('href', `/chart/NFO/${CALL}`)
  })
})

describe('Positions on a phone and the Back button', () => {
  it('closes the sheet on Back, then leaves the page', async () => {
    const tap = user()
    await renderPhone(LONG)
    await tap.click(card(/NIFTY 25,900 CE/))
    expect(where()).toBe(`/positions?row=${encodeURIComponent(`NFO:${CALL}:MIS`)}`)

    back()
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(where()).toBe('/positions')
    back()
    expect(await screen.findByText('Dashboard page')).toBeInTheDocument()
  })

  it('leaves the same history when the sheet is closed by its button', async () => {
    const tap = user()
    await renderPhone(LONG)
    await tap.click(card(/NIFTY 25,900 CE/))
    await tap.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(where()).toBe('/positions'))
    back()
    expect(await screen.findByText('Dashboard page')).toBeInTheDocument()
  })

  it('cancels an exit on Back, back to the cards, with nothing sent', async () => {
    const tap = user()
    await renderPhone(LONG)
    await tap.click(card(/NIFTY 25,900 CE/))
    await tap.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: /^Exit(?! part)/ })
    )
    expect(screen.getByRole('dialog', { name: 'Exit NIFTY 25,900 CE?' })).toBeInTheDocument()

    back()
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(where()).toBe('/positions')
    expect(api.closePosition).not.toHaveBeenCalled()
  })

  it('closes the order ticket on Back', async () => {
    const tap = user()
    await renderPhone(LONG)
    await tap.click(card(/NIFTY 25,900 CE/))
    const add = within(screen.getByRole('dialog')).getByRole('button', { name: /^Add/ })
    await waitFor(() => expect(add).toBeEnabled())
    await tap.click(add)
    expect(screen.getByRole('region', { name: 'Order ticket' })).toBeInTheDocument()

    back()
    await waitFor(() => expect(screen.queryByRole('region', { name: 'Order ticket' })).toBeNull())
    expect(where()).toBe('/positions')
  })

  it('never reopens a confirmation from the address: an exit opens only from a tap', async () => {
    api.getPositions.mockResolvedValue(book(LONG))
    fakeScreen('phone')
    const row = encodeURIComponent(`NFO:${CALL}:MIS`)
    renderBook('/positions', <Positions />, ['/dashboard', `/positions?act=exit&row=${row}`])
    await settle()
    await waitFor(() => expect(where()).toBe('/positions'))
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})

describe('Positions on a wide screen', () => {
  it('keeps upstream’s table, and follows the screen as it turns', async () => {
    api.getPositions.mockResolvedValue(book(LONG, CLOSED))
    const screenNow = fakeScreen('wide')
    renderBook('/positions', <Positions />)
    await settle()

    expect(screen.getByRole('table')).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: /Symbol/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: `Close ${CALL} position` })).toBeInTheDocument()
    expect(screen.queryByTestId('positions-total')).toBeNull()

    act(() => screenNow.turn('phone'))
    expect(screen.queryByRole('table')).toBeNull()
    expect(card(/NIFTY 25,900 CE/)).toBeInTheDocument()

    act(() => screenNow.turn('wide'))
    expect(screen.getByRole('table')).toBeInTheDocument()
    frame()
  })
})

describe('Positions without prices', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => Promise.reject(new Error('offline')))
    )
  })
  afterEach(() => {
    auth.facts = {
      ...auth.facts,
      apiKey: 'test-api-key',
      sessionChecked: true,
      brokerSessionExpired: false,
    }
  })

  it('still checking: a quiet line, never the API key message', async () => {
    auth.facts = { ...auth.facts, apiKey: null, sessionChecked: false }
    await renderPhone()
    expect(screen.getByText('Checking your login')).toBeInTheDocument()
    expect(screen.queryByText(/API key/)).toBeNull()
  })

  it('Upstox not logged in today: says so, with Auto login and Dashboard', async () => {
    auth.facts = { ...auth.facts, apiKey: null, brokerSessionExpired: true }
    await renderPhone()
    expect(screen.getByText(/Upstox is not logged in today/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Auto login' })).toBeInTheDocument()
    expect(screen.queryByText(/API key/)).toBeNull()
  })

  it('no API key: the existing message', async () => {
    auth.facts = { ...auth.facts, apiKey: null }
    await renderPhone()
    expect(screen.getByText('Prices and search need an API key.')).toBeInTheDocument()
  })

  it('ready: no notice', async () => {
    await renderPhone()
    expect(document.querySelector('[data-access]')).toBeNull()
  })
})
