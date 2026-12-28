/**
 * The options page on the market-data harness: the bridge's reads answered by the test, real
 * subscriptions, ticks pushed by hand.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { type InitialEntry, MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
vi.mock('./api', async (original) => ({
  ...(await original<typeof import('./api')>()),
  readListing: vi.fn(),
  readChain: vi.fn(),
  readFallback: vi.fn(),
}))
const calendar = vi.hoisted(() => {
  const state = { open: true as boolean }
  return {
    state,
    value: {
      isLoading: false,
      error: null,
      isMarketOpen: () => state.open,
      isAnyMarketOpen: () => state.open,
    },
  }
})
vi.mock('@/hooks/useMarketStatus', () => ({ useMarketStatus: () => calendar.value }))
// N15.4: the positions the Chain tab marks its held legs from: none unless a test says so.
const book = vi.hoisted(() => ({ getPositions: vi.fn() }))
vi.mock('@/api/trading', () => ({ tradingApi: { getPositions: book.getPositions } }))
const ticket = vi.hoisted(() => ({ props: [] as Array<Record<string, unknown>> }))
vi.mock('@/components/trading/PlaceOrderDialog', () => ({
  PlaceOrderDialog: (
    props: Record<string, unknown> & { open: boolean; onOpenChange(open: boolean): void }
  ) => {
    if (!props.open) return null
    ticket.props.push(props)
    return (
      <div role="dialog" aria-label="Order ticket">
        <button type="button" onClick={() => props.onOpenChange(false)}>
          Close ticket
        </button>
      </div>
    )
  },
}))
const same = vi.hoisted(() => ({
  rows: [] as unknown[],
  state: 'ready' as 'ready' | 'error',
  off: false,
  retry: vi.fn(),
}))
vi.mock('@/sudarshan/watchlist/useSameStrike', () => ({
  useSameStrike: (args: unknown) => ({
    state: same.state,
    rows: args ? same.rows : [],
    off: same.off,
    retry: same.retry,
  }),
}))
// The Straddle tab's chart is the chart lane's: here it is a stand-in that draws nothing.
vi.mock('@/sudarshan/chart/computedChart', () => ({
  ComputedChart: class {
    async loadComputed() {}
    tick() {}
    resync() {}
    hoursArrived() {}
    setAppMode() {}
    destroy() {}
  },
}))
vi.mock('@/sudarshan/chart/useSessionCalendar', () => ({ useSessionCalendar: () => null }))
vi.mock('@/components/auth/AuthSync', () => ({ syncSession: vi.fn(async () => {}) }))
vi.mock('@/api/client', () => ({
  webClient: {
    get: vi.fn(async (_url: string, config: { params: { exchange: string } }) => ({
      data: {
        status: 'success',
        underlyings:
          config.params.exchange === 'NFO' ? ['NIFTY', 'RELIANCE', 'RELINFRA'] : ['SENSEX'],
      },
    })),
  },
  apiClient: {},
}))

import { useAuthStore } from '@/stores/authStore'
import { frames } from '@/test/frames'
import { feed } from '@/test/marketDataHarness'
import { readChain, readFallback, readListing } from './api'
import { PICK_HOLD_MS } from './ChainRow'
import { chainOf, EXPIRY, LISTING, NOW, symbolOf } from './fixtures'
import OptionsPage, { HELD_REREAD_MS, LOGIN_NEEDED } from './OptionsPage'
import { readLastChain, saveLastChain } from './prefs'

const listingRead = vi.mocked(readListing)
const chainRead = vi.mocked(readChain)

function Where() {
  const location = useLocation()
  return <output data-testid="where">{location.pathname + location.search}</output>
}

async function open(path: InitialEntry = '/options/NFO/NIFTY', before: InitialEntry[] = []) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[...before, path]}>
        <Routes>
          <Route path="/options" element={<OptionsPage />} />
          <Route path="/options/:exchange/:underlying" element={<OptionsPage />} />
          <Route path="*" element={<p>another page</p>} />
        </Routes>
        <Where />
      </MemoryRouter>
    </QueryClientProvider>
  )
  await settle()
  return view
}

async function settle() {
  // The reads are answered by the test at once; a few turns let each answer reach the screen.
  for (let turn = 0; turn < 5; turn += 1) {
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
  }
  act(() => frames.flush())
}

const where = () => screen.getByTestId('where').textContent
/** The picked legs' chips, as they read. */
const picked = () =>
  [...document.querySelectorAll('[data-pick-chip]')].map((chip) =>
    chip.textContent?.replace(', change side or lots', '')
  )
const state = () =>
  document.querySelector('[data-options-state]')?.getAttribute('data-options-state')

// A page of 21 rows queried by role is slow in jsdom on a busy machine: the default 5 s is too tight.
vi.setConfig({ testTimeout: 30_000 })

beforeEach(() => {
  same.rows = []
  same.state = 'ready'
  same.off = false
  same.retry.mockClear()
  localStorage.clear()
  feed.reset()
  frames.install()
  ticket.props = []
  vi.spyOn(Date, 'now').mockReturnValue(NOW + 2000)
  calendar.state.open = true
  useAuthStore.setState({ apiKey: 'test-key', sessionChecked: true, brokerSessionExpired: false })
  listingRead.mockReset().mockResolvedValue({ state: 'ok', words: null, listing: LISTING })
  chainRead.mockReset().mockResolvedValue({ state: 'ok', words: null, chain: chainOf() })
  vi.mocked(readFallback).mockReset().mockResolvedValue(null)
  book.getPositions.mockReset().mockResolvedValue({ status: 'success', data: [] })
})

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('the legs held, on the Chain tab (N15.4)', () => {
  const position = (strike: number, side: 'CE' | 'PE', quantity: number) => ({
    symbol: symbolOf(strike, side),
    exchange: 'NFO',
    product: 'NRML',
    quantity,
    average_price: 100,
    ltp: 0,
    pnl: 0,
    pnlpercent: 0,
  })

  it('marks each leg held with its signed quantity and LONG or SHORT, from one read of the book', async () => {
    book.getPositions.mockResolvedValue({
      status: 'success',
      data: [position(25_900, 'CE', 65), position(26_000, 'CE', -65), position(25_850, 'PE', 0)],
    })
    await open()
    await waitFor(() => expect(document.querySelectorAll('[data-held]')).toHaveLength(2))
    const row = (strike: number) =>
      document.querySelector(`[data-strike="${strike}"]`) as HTMLElement
    expect(row(25_900).querySelector('[data-leg="CE"] [data-held]')).toHaveTextContent('+65 LONG')
    expect(row(26_000).querySelector('[data-leg="CE"] [data-held]')).toHaveTextContent('−65 SHORT')
    expect(book.getPositions).toHaveBeenCalledTimes(1)
    expect(book.getPositions).toHaveBeenCalledWith('test-key')
  })

  // v0.26.0 (F6): bought outside SUDARSHAN with the order stream down, nothing told the chain.
  it('marks a leg bought elsewhere at the books’ 45 s re-read', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    try {
      await open()
      expect(book.getPositions).toHaveBeenCalledTimes(1)
      expect(document.querySelectorAll('[data-held]')).toHaveLength(0)
      book.getPositions.mockResolvedValue({
        status: 'success',
        data: [position(25_900, 'CE', 65)],
      })
      await act(async () => vi.advanceTimersByTime(45_000))
      await settle()
      expect(book.getPositions).toHaveBeenCalledTimes(2)
      expect(document.querySelectorAll('[data-held]')).toHaveLength(1)
    } finally {
      vi.useRealTimers()
    }
  })

  it('reads nothing while another tab shows, and nothing while the chain cannot be read', async () => {
    chainRead.mockResolvedValue({
      state: 'unavailable',
      words: 'The chain could not be read.',
      chain: null,
    })
    await open()
    expect(book.getPositions).not.toHaveBeenCalled()
    cleanup()
    chainRead.mockResolvedValue({ state: 'ok', words: null, chain: chainOf() })
    await open('/options/NFO/NIFTY?tab=oi')
    expect(book.getPositions).not.toHaveBeenCalled()
  })

  it('says when the positions could not be read', async () => {
    book.getPositions.mockRejectedValue(new Error('no answer'))
    await open()
    await waitFor(() =>
      expect(document.querySelector('[data-held-note]')).toHaveTextContent(
        'Your positions could not be read'
      )
    )
    expect(document.querySelectorAll('[data-held]')).toHaveLength(0)
  })
})

/**
 * v0.24.0 phone review H1: an order on something already held uses its product. Buy and Sell in
 * the strike sheet of a leg held in one product open the ticket in that product, and the sheet
 * says what is held; a leg held in two says both and opens as every ticket does, saying so; a
 * leg not held opens exactly as before. A Place from the chain reads the marks again.
 */
describe('a held leg’s ticket, from the strike sheet (v0.24.0 phone review H1)', () => {
  const position = (strike: number, side: 'CE' | 'PE', quantity: number, product = 'NRML') => ({
    symbol: symbolOf(strike, side),
    exchange: 'NFO',
    product,
    quantity,
    average_price: 100,
    ltp: 0,
    pnl: 0,
    pnlpercent: 0,
  })
  /** The page's clock, moved on for each sheet opened. */
  let at = NOW + 2000
  beforeEach(() => {
    at = NOW + 2000
  })
  /** The strike sheet of a side, opened by a tap and past its first half second. */
  const sheetOf = async (strike: number, side: 'CE' | 'PE') => {
    at += 2000
    vi.mocked(Date.now).mockReturnValue(at)
    fireEvent.click(
      document.querySelector(`[data-strike="${strike}"] [data-leg="${side}"]`) as HTMLElement
    )
    await settle()
    vi.mocked(Date.now).mockReturnValue(at + 1000) // past the 500 ms guard
    return screen.getByRole('dialog', { name: /^NIFTY \d/ })
  }
  const closeTicket = async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Close ticket' }))
    await settle()
  }
  /** What the ticket was opened with: the fields that decide what its Place sends. */
  const opened = () => {
    const { symbol, exchange, action, lotSize, tickSize, product, strategy } = ticket.props.at(
      -1
    ) as Record<string, unknown>
    return { symbol, exchange, action, lotSize, tickSize, product, strategy }
  }

  it('opens a leg held in one product in that product, says so, and leaves a leg not held as it was', async () => {
    book.getPositions.mockResolvedValue({
      status: 'success',
      data: [position(25_900, 'CE', 65), position(26_000, 'CE', -65)],
    })
    await open()
    await waitFor(() => expect(document.querySelectorAll('[data-held]')).toHaveLength(2))

    const sheet = await sheetOf(25_900, 'CE')
    expect(sheet).toHaveTextContent('You hold CE +65 (NRML): its ticket opens in NRML.')
    fireEvent.click(within(sheet).getByRole('button', { name: 'Sell CE' }))
    await settle()
    expect(opened()).toEqual({
      symbol: symbolOf(25_900, 'CE'),
      exchange: 'NFO',
      action: 'SELL',
      lotSize: 65,
      tickSize: 0.05,
      product: 'NRML',
      strategy: 'Options',
    })
    await closeTicket()

    // Buy on it adds to it: the same product.
    fireEvent.click(within(await sheetOf(25_900, 'CE')).getByRole('button', { name: 'Buy CE' }))
    await settle()
    expect(opened()).toMatchObject({ action: 'BUY', product: 'NRML' })
    await closeTicket()

    // The strike's put is not held: the ticket's own rule, exactly as before.
    const put = await sheetOf(25_900, 'PE')
    expect(put).toHaveTextContent('You hold CE +65 (NRML)')
    fireEvent.click(within(put).getByRole('button', { name: 'Sell PE' }))
    await settle()
    expect(opened()).toEqual({
      symbol: symbolOf(25_900, 'PE'),
      exchange: 'NFO',
      action: 'SELL',
      lotSize: 65,
      tickSize: 0.05,
      product: 'MIS',
      strategy: 'Options',
    })
    await closeTicket()

    // A strike with nothing held says nothing of it.
    expect(await sheetOf(25_950, 'CE')).not.toHaveTextContent('You hold')
    expect(book.getPositions).toHaveBeenCalledTimes(1)
  })

  it('says both products of a leg held in two, and opens it as every ticket opens, saying so', async () => {
    book.getPositions.mockResolvedValue({
      status: 'success',
      data: [position(26_000, 'CE', -65, 'NRML'), position(26_000, 'CE', 130, 'MIS')],
    })
    await open()
    await waitFor(() => expect(document.querySelectorAll('[data-held]')).toHaveLength(2))
    const sheet = await sheetOf(26_000, 'CE')
    expect(sheet).toHaveTextContent(
      'You hold CE +130 (MIS) and −65 (NRML): its ticket opens in MIS as usual, so check the product.'
    )
    fireEvent.click(within(sheet).getByRole('button', { name: 'Sell CE' }))
    await settle()
    expect(opened()).toMatchObject({ symbol: symbolOf(26_000, 'CE'), product: 'MIS' })
  })

  it('opens the leg from the Straddle tab in its product too, reading the positions for it', async () => {
    book.getPositions.mockResolvedValue({ status: 'success', data: [position(25_900, 'PE', -65)] })
    await open('/options/NFO/NIFTY?tab=straddle')
    expect(book.getPositions).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '25,900 put' }))
    await settle()
    const sheet = screen.getByRole('dialog', { name: 'NIFTY 25,900' })
    await waitFor(() => expect(sheet).toHaveTextContent('You hold PE −65 (NRML)'))
    vi.mocked(Date.now).mockReturnValue(NOW + 3000) // past the 500 ms guard
    fireEvent.click(within(sheet).getByRole('button', { name: 'Buy PE' }))
    await settle()
    expect(opened()).toMatchObject({ symbol: symbolOf(25_900, 'PE'), product: 'NRML' })
    expect(book.getPositions).toHaveBeenCalledTimes(1)
  })

  it('says what is not known when the positions could not be read', async () => {
    book.getPositions.mockRejectedValue(new Error('no answer'))
    await open()
    await waitFor(() => expect(document.querySelector('[data-held-note]')).not.toBeNull())
    expect(await sheetOf(25_900, 'CE')).toHaveTextContent(
      'Your positions could not be read just now, so check the product in the ticket.'
    )
  })

  it('reads the marks again a moment after a Place that went or may have gone, never after a refusal', async () => {
    book.getPositions
      .mockResolvedValueOnce({ status: 'success', data: [position(25_900, 'CE', 65)] })
      .mockResolvedValue({ status: 'success', data: [] })
    await open()
    await waitFor(() => expect(document.querySelectorAll('[data-held]')).toHaveLength(1))
    const wait = async (ms: number) => {
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, ms))
      })
      await settle()
    }

    // Refused: nothing reached the broker, nothing is read.
    fireEvent.click(within(await sheetOf(25_900, 'CE')).getByRole('button', { name: 'Sell CE' }))
    await settle()
    act(() =>
      (ticket.props.at(-1)?.onError as (m: string, o: string) => void)('No funds', 'refused')
    )
    await closeTicket()
    await wait(HELD_REREAD_MS + 150)
    expect(book.getPositions).toHaveBeenCalledTimes(1)

    // Placed, with the push connection down: one read, the books' moment later, and the mark
    // follows what it shows.
    fireEvent.click(within(await sheetOf(25_900, 'CE')).getByRole('button', { name: 'Sell CE' }))
    await settle()
    act(() => {
      ;(ticket.props.at(-1)?.onSuccess as (orderid: string) => void)('P1')
      ;(ticket.props.at(-1)?.onOpenChange as (open: boolean) => void)(false)
    })
    await settle()
    expect(book.getPositions).toHaveBeenCalledTimes(1)
    expect(document.querySelectorAll('[data-held]')).toHaveLength(1)
    await wait(HELD_REREAD_MS + 150)
    expect(book.getPositions).toHaveBeenCalledTimes(2)
    expect(document.querySelectorAll('[data-held]')).toHaveLength(0)
  })
})

describe('the options page', () => {
  it('opens NIFTY’s nearest expiry the first time, from a bare /options', async () => {
    await open('/options')
    expect(where()).toBe('/options/NFO/NIFTY')
    expect(screen.getByRole('heading', { level: 1, name: 'NIFTY' })).toBeInTheDocument()
    expect(listingRead.mock.calls[0].slice(0, 2)).toEqual(['NFO', 'NIFTY'])
    expect(chainRead.mock.calls[0].slice(0, 3)).toEqual(['NFO', 'NIFTY', EXPIRY])
    expect(readLastChain()).toEqual({ exchange: 'NFO', underlying: 'NIFTY', expiry: EXPIRY })
  })

  it('opens the underlying and expiry last used on this phone', async () => {
    saveLastChain({ exchange: 'NFO', underlying: 'NIFTY', expiry: '2026-11-24' })
    await open('/options')
    expect(where()).toBe('/options/NFO/NIFTY?expiry=2026-11-24')
    expect(chainRead.mock.calls[0][2]).toBe('2026-11-24')
  })

  it('takes the underlying’s own exchange in the address, and an expiry the listing lacks falls to the nearest', async () => {
    await open('/options/NSE_INDEX/nifty?expiry=2020-01-01')
    expect(listingRead.mock.calls[0].slice(0, 2)).toEqual(['NFO', 'NIFTY'])
    expect(chainRead.mock.calls[0][2]).toBe(EXPIRY)
    // v0.25.0: and the address says the expiry shown.
    expect(where()).toBe(`/options/NSE_INDEX/nifty?expiry=${EXPIRY}`)
  })

  // v0.25.0 (seen 14 Dec): a bare /options went to ?expiry=2026-11-23, a week gone, while the
  // page showed 15 Dec.
  it('never opens a remembered expiry that has passed: the first live one shows, and the address names no other', async () => {
    saveLastChain({ exchange: 'NFO', underlying: 'NIFTY', expiry: '2026-11-10' })
    await open('/options')
    expect(where()).toBe('/options/NFO/NIFTY')
    expect(chainRead.mock.calls[0][2]).toBe(EXPIRY)
    expect(readLastChain()).toEqual({ exchange: 'NFO', underlying: 'NIFTY', expiry: EXPIRY })
  })

  it('replaces a passed expiry in the address with the expiry shown, the first live one, keeping the rest', async () => {
    saveLastChain({ exchange: 'NFO', underlying: 'NIFTY', expiry: '2026-11-24' })
    await open('/options/NFO/NIFTY?expiry=2026-11-10&tab=oi')
    expect(chainRead.mock.calls[0][2]).toBe(EXPIRY)
    expect(where()).toBe(`/options/NFO/NIFTY?expiry=${EXPIRY}&tab=oi`)
    expect(screen.getByRole('tab', { name: 'OI', selected: true })).toBeInTheDocument()
  })

  it('shows the header strip: spot and change, the future’s basis, ATM IV, PCR, max pain, Real-time', async () => {
    await open()
    act(() => {
      feed.push('NIFTY', 'NSE_INDEX', { ltp: 25_920, prev_close: 25_800 }, 'websocket', NOW + 1500)
      feed.push('NIFTY24NOV26FUT', 'NFO', { ltp: 25_968 }, 'websocket', NOW + 1500)
      feed.push(symbolOf(25_900, 'CE'), 'NFO', { ltp: 150 }, 'websocket', NOW + 1500)
    })
    act(() => frames.flush())
    const spot = document.querySelector('[data-spot]') as HTMLElement
    expect(spot).toHaveTextContent('25,920.00')
    expect(spot).toHaveTextContent('+0.47%')
    expect(spot.querySelector('[data-direction="up"]')).not.toBeNull()
    expect(spot).toHaveTextContent('Fut 25,968.00 (+48.00)')
    const facts = document.querySelector('[data-chain-facts]') as HTMLElement
    expect(facts.textContent).toMatch(/ATM IV\d+\.\d/)
    expect(facts.textContent).toMatch(/PCR\d\.\d\d/)
    expect(facts.textContent).toMatch(/Max pain\d\d,\d{3}/)
    // The header's line, and the chain's bar's (N15.3), which stays once the header scrolls away.
    expect(screen.getAllByText('Real-time')).toHaveLength(2)
    expect(
      within(document.querySelector('[data-chain-bar]') as HTMLElement).getByText('Real-time')
    ).toBeInTheDocument()
    expect(document.querySelector('[data-wings]')).toBeNull() // read two seconds ago
  })

  it('says the far strikes’ time once the snapshot is older than ninety seconds', async () => {
    chainRead.mockResolvedValue({
      state: 'ok',
      words: null,
      chain: chainOf({ asOf: NOW - 120_000 }),
    })
    await open()
    expect(document.querySelector('[data-wings]')).toHaveTextContent('far strikes as of 10:40:05')
  })

  it('never says Real-time without ticks: the market closed says so', async () => {
    calendar.state.open = false
    await open()
    expect(screen.queryByText('Real-time')).toBeNull()
    expect(screen.getAllByText('Market closed')).toHaveLength(2)
    expect(
      within(document.querySelector('[data-chain-bar]') as HTMLElement).getByText('Market closed')
    ).toBeInTheDocument()
  })

  it('says Reconnecting with the figures’ age when the socket drops', async () => {
    await open()
    act(() => feed.push('NIFTY', 'NSE_INDEX', { ltp: 25_920 }, 'websocket', NOW + 1500))
    act(() => frames.flush())
    act(() =>
      feed.setState({ connectionState: 'disconnected', isConnected: false, isAuthenticated: false })
    )
    expect(screen.queryByText('Real-time')).toBeNull()
    expect(screen.getAllByText(/^Reconnecting · updated/)).toHaveLength(2)
  })

  it('names each expiry with its days left, marks the chosen one, and reads the one tapped', async () => {
    await open()
    const chips = within(screen.getByRole('list', { name: 'Expiry' })).getAllByRole('button')
    expect(chips.map((chip) => chip.textContent)).toEqual([
      '17 Nov · 1d',
      '24 Nov · 8d',
      '29 Dec · 43d',
    ])
    expect(chips[0]).toHaveAttribute('aria-pressed', 'true')
    expect(chips[1]).toHaveAccessibleName('24 Nov, 8 days left')
    fireEvent.click(chips[1])
    await settle()
    expect(where()).toBe('/options/NFO/NIFTY?expiry=2026-11-24')
    expect(chainRead).toHaveBeenLastCalledWith('NFO', 'NIFTY', '2026-11-24', expect.anything())
    expect(readLastChain().expiry).toBe('2026-11-24')
  })

  it('says "today" on the expiry day', async () => {
    vi.mocked(Date.now).mockReturnValue(NOW + 86_400_000)
    await open()
    expect(screen.getByRole('button', { name: '17 Nov, expires today' })).toHaveTextContent(
      '17 Nov · today'
    )
  })

  it('picks another underlying: the indices first, then a search over the master', async () => {
    await open()
    fireEvent.click(screen.getByRole('button', { name: /Change the underlying/ }))
    const sheet = screen.getByRole('dialog', { name: 'Underlying' })
    expect(
      within(sheet)
        .getAllByRole('button')
        .slice(1, 7)
        .map((each) => each.textContent)
    ).toEqual([
      'NIFTYNFO · open',
      'BANKNIFTYNFO',
      'FINNIFTYNFO',
      'MIDCPNIFTYNFO',
      'SENSEXBFO',
      'BANKEXBFO',
    ]) // prettier-ignore
    fireEvent.change(within(sheet).getByRole('searchbox'), { target: { value: 'rel' } })
    await waitFor(() =>
      expect(within(sheet).getByRole('button', { name: /RELIANCE/ })).toBeInTheDocument()
    )
    // v0.25.0 phone review M3: the wide table on purpose, which a phone does not send back here.
    // Phone review 2, L1: on MCX itself, not NFO NIFTY with MCX to pick again.
    expect(within(sheet).getByRole('link', { name: /MCX options/ })).toHaveAttribute(
      'href',
      '/optionchain?exchange=MCX&wide=1'
    )
    fireEvent.click(within(sheet).getByRole('button', { name: /RELIANCE/ }))
    await settle()
    expect(where()).toBe('/options/NFO/RELIANCE')
  })

  it('with today’s Upstox login lapsed, draws nothing as current and offers Reconnect', async () => {
    useAuthStore.setState({ apiKey: null, sessionChecked: true, brokerSessionExpired: true })
    await open()
    expect(state()).toBe('signin')
    expect(screen.getByText(LOGIN_NEEDED)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Reconnect' })).toHaveAttribute('href', '/broker')
    expect(document.querySelector('[data-spot]')).toBeNull()
    expect(document.querySelector('[data-chain-facts]')).toBeNull()
    expect(screen.queryByText('Real-time')).toBeNull()
    expect(chainRead).not.toHaveBeenCalled()
    expect(feed.live()).toEqual([])
  })

  it('shows the same card with the server’s sentence when Upstox refuses the token', async () => {
    chainRead.mockResolvedValue({ state: 'signin', words: LOGIN_NEEDED, chain: null })
    await open()
    expect(state()).toBe('signin')
    expect(document.querySelector('[data-spot]')).toBeNull()
  })

  it('keeps the chain when a read fails, with the sentence, the time of the open interest and Try again', async () => {
    await open()
    chainRead.mockResolvedValue({
      state: 'unavailable',
      words: 'The option chain could not be read.',
      chain: null,
    })
    vi.mocked(Date.now).mockReturnValue(NOW + 10_000)
    fireEvent.click(screen.getByRole('button', { name: 'Read the option chain again' }))
    await settle()
    expect(state()).toBe('unavailable')
    expect(
      screen.getByText(
        'The option chain could not be read. Prices keep moving; open interest is as of 10:42:05.'
      )
    ).toBeInTheDocument()
    expect(document.querySelector('[data-chain-facts]')).not.toBeNull()
    chainRead.mockResolvedValue({
      state: 'ok',
      words: null,
      chain: chainOf({ asOf: NOW + 16_000 }),
    })
    vi.mocked(Date.now).mockReturnValue(NOW + 16_000)
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await settle()
    expect(state()).toBeUndefined()
  })

  it('says so for an underlying with no options, with the wide chain one tap away', async () => {
    listingRead.mockResolvedValue({
      state: 'none',
      words: 'No options that still trade are listed for ABC.',
      listing: null,
    })
    await open('/options/NFO/ABC')
    expect(state()).toBe('none')
    expect(screen.getByText('No options that still trade are listed for ABC.')).toBeInTheDocument()
    // v0.25.0: asked for on purpose, so a phone does not send it back here.
    expect(screen.getByRole('link', { name: 'Open the wide option chain' })).toHaveAttribute(
      'href',
      '/optionchain?exchange=NFO&underlying=ABC&wide=1'
    )
    expect(screen.getByRole('button', { name: 'Pick another underlying' })).toBeInTheDocument()
    expect(chainRead).not.toHaveBeenCalled()
  })

  // v0.25.0 (the owner's ask of 15 Dec): on a phone /optionchain opens this page by itself, and
  // the wide table is one tap away at its foot, asked for on purpose.
  it('offers the wide table at its foot, on the same underlying and asked for on purpose', async () => {
    await open()
    const links = screen.getAllByRole('link', { name: 'Open the wide option chain' })
    expect(links).toHaveLength(1)
    expect(links[0]).toHaveAttribute('href', '/optionchain?exchange=NFO&underlying=NIFTY&wide=1')
    // The page's last thing but its sheets: after the tabs and the chain.
    const panel = screen.getByRole('tabpanel')
    expect(panel.compareDocumentPosition(links[0]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('does not ask the bridge for MCX: it points to the wide option chain', async () => {
    await open('/options/MCX/CRUDEOIL')
    expect(state()).toBe('none')
    expect(screen.getByText(/Upstox has no option chain for MCX/)).toBeInTheDocument()
    expect(listingRead).not.toHaveBeenCalled()
    expect(screen.getByRole('link', { name: 'Open the wide option chain' })).toHaveAttribute(
      'href',
      '/optionchain?exchange=MCX&underlying=CRUDEOIL&wide=1'
    )
  })

  it('offers Try again when the expiries cannot be read', async () => {
    listingRead.mockResolvedValueOnce({
      state: 'unavailable',
      words: 'The expiries could not be read.',
      listing: null,
    })
    await open()
    expect(state()).toBe('unavailable')
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await settle()
    expect(screen.getByRole('heading', { level: 1, name: 'NIFTY' })).toBeInTheDocument()
  })

  it('opens the existing strike sheet on a tapped side, without a watchlist row’s buttons', async () => {
    await open()
    expect(document.querySelectorAll('[data-strike]')).toHaveLength(21)
    fireEvent.click(screen.getByRole('button', { name: /^25,900 put/ }))
    await settle()
    const sheet = screen.getByRole('dialog', { name: 'NIFTY 25,900' })
    expect(sheet).toHaveTextContent('NFO · 17 Nov · 1d')
    expect(sheet).toHaveTextContent('ATM')
    expect(within(sheet).getByRole('button', { name: 'Buy CE' })).toBeEnabled()
    expect(within(sheet).getByRole('button', { name: 'Sell PE' })).toBeEnabled()
    expect(within(sheet).queryByRole('link', { name: /option chain/i })).toBeNull()
    for (const name of ['Edit row', 'Remove row'])
      expect(within(sheet).queryByText(name)).toBeNull()
    expect(feed.live()).toHaveLength(84) // a followed strike's legs are already on the socket
    fireEvent.click(within(sheet).getByRole('button', { name: 'Close' }))
    await settle()
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('does not reopen an order ticket with the page: a ticket opens only from a tap (review M1)', async () => {
    const order = {
      item: { symbol: symbolOf(25_950, 'CE'), exchange: 'NFO' },
      action: 'SELL',
      contract: { lotSize: 65, tickSize: 0.05 },
      product: 'NRML',
    }
    await open({ pathname: '/options/NFO/NIFTY', state: { sheet: 'ticket', order } }, [
      '/options/NFO/NIFTY',
    ])
    await settle()
    expect(screen.queryByRole('dialog', { name: 'Order ticket' })).toBeNull()
    expect(screen.getByTestId('where')).toHaveTextContent('/options/NFO/NIFTY')
  })

  it('opens the app’s own ticket from the sheet’s Buy and Sell, with the ticket’s product rule', async () => {
    await open()
    fireEvent.click(screen.getByRole('button', { name: /^25,950 call/ }))
    await settle()
    fireEvent.click(screen.getByRole('button', { name: 'Sell CE' }))
    await settle()
    expect(screen.getByRole('dialog', { name: 'Order ticket' })).toBeInTheDocument()
    expect(ticket.props.at(-1)).toMatchObject({
      symbol: symbolOf(25_950, 'CE'),
      exchange: 'NFO',
      action: 'SELL',
      lotSize: 65,
      tickSize: 0.05,
      product: 'MIS',
      strategy: 'Options',
    })
    fireEvent.click(screen.getByRole('button', { name: 'Close ticket' }))
    await settle()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(document.querySelectorAll('[data-strike]')).toHaveLength(21)
  })

  it('follows a far strike’s legs, and the same strike on later expiries, only while its sheet is open', async () => {
    same.rows = [
      {
        expiry: '2026-11-24',
        ce: {
          exchange: 'NFO',
          symbol: 'NIFTY24NOV2624500CE',
          key: 'NFO:NIFTY24NOV2624500CE',
          name: '',
          lot: 65,
          tick: 0.05,
          expiry: '2026-11-24',
          isin: null,
        },
        pe: null,
      },
    ]
    await open()
    fireEvent.click(screen.getByText('Show more strikes'))
    fireEvent.click(screen.getByText(/^Show 20 far strikes/))
    fireEvent.click(document.querySelector('[data-strike="24500"] [data-leg="CE"]') as HTMLElement)
    await settle()
    expect(feed.live()).toHaveLength(87)
    expect(feed.live()).toContain(`NFO:${symbolOf(24_500, 'PE')}:Quote`)
    expect(feed.live()).toContain('NFO:NIFTY24NOV2624500CE:Quote')
    expect(screen.getByRole('dialog', { name: 'NIFTY 24,500' })).toHaveTextContent('A far strike')
    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    await settle()
    expect(feed.live()).toHaveLength(84)
    same.rows = []
  }, 20_000)

  it('says the other expiries could not be read, with Try again, when their read fails', async () => {
    same.state = 'error'
    await open()
    fireEvent.click(document.querySelector('[data-strike="25900"] [data-leg="CE"]') as HTMLElement)
    await settle()
    const sheet = screen.getByRole('dialog', { name: 'NIFTY 25,900' })
    expect(sheet).toHaveTextContent('Same strike, other expiries')
    expect(sheet).toHaveTextContent('The other expiries could not be read.')
    fireEvent.click(within(sheet).getByRole('button', { name: 'Try again' }))
    expect(same.retry).toHaveBeenCalledTimes(1)
  })

  it('leaves the other expiries out when the watchlists switch is off, where asking again cannot help', async () => {
    same.state = 'error'
    same.off = true
    await open()
    fireEvent.click(document.querySelector('[data-strike="25900"] [data-leg="CE"]') as HTMLElement)
    await settle()
    const sheet = screen.getByRole('dialog', { name: 'NIFTY 25,900' })
    expect(sheet).not.toHaveTextContent('other expiries')
    expect(within(sheet).queryByRole('button', { name: 'Try again' })).toBeNull()
  })

  it('switches between the Chain and the OI tab, kept in the address beside the expiry', async () => {
    await open('/options/NFO/NIFTY?expiry=2026-11-24')
    const tabs = within(screen.getByRole('tablist')).getAllByRole('tab')
    expect(tabs.map((tab) => tab.textContent)).toEqual(['Chain', 'OI', 'IV', 'Straddle'])
    expect(tabs[0]).toHaveAttribute('aria-selected', 'true')
    fireEvent.click(tabs[1])
    await settle()
    expect(where()).toBe('/options/NFO/NIFTY?expiry=2026-11-24&tab=oi')
    expect(screen.getByRole('tab', { name: 'OI' })).toHaveAttribute('aria-selected', 'true')
    expect(document.querySelector('[data-oi-facts]')).not.toBeNull()
    expect(document.querySelector('[data-chain-rows]')).toBeNull()
    expect(feed.live()).toHaveLength(84) // one model, one set of ticks: the tab changes nothing on the socket
    expect(chainRead).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByRole('tab', { name: 'Chain' }))
    await settle()
    expect(where()).toBe('/options/NFO/NIFTY?expiry=2026-11-24')
  })

  it('opens the list around the strike the address names', async () => {
    await open('/options/NFO/NIFTY?strike=26500')
    const drawn = [...document.querySelectorAll<HTMLElement>('[data-strike]')].map((row) =>
      Number(row.dataset.strike)
    )
    expect(drawn[0]).toBe(26_000)
    expect(drawn.at(-1)).toBe(27_000)
  })

  it('leads the strike sheet with the side that was tapped, and draws no watchlist row’s buttons', async () => {
    await open()
    fireEvent.click(document.querySelector('[data-strike="25900"] [data-leg="PE"]') as HTMLElement)
    await settle()
    const sheet = screen.getByRole('dialog', { name: 'NIFTY 25,900' })
    expect(
      [...sheet.querySelectorAll('thead th')].map((th) => th.textContent).filter(Boolean)
    ).toEqual(['PE', 'CE'])
    expect(
      within(sheet)
        .getAllByRole('button', { name: /^(Buy|Sell) (CE|PE)$/ })
        .map((button) => button.textContent)
    ).toEqual(['Buy PE', 'Sell PE', 'Buy CE', 'Sell CE'])
    expect(within(sheet).queryByText('Edit row')).toBeNull()
    expect(within(sheet).queryByText('Remove row')).toBeNull()
    expect(sheet.parentElement?.querySelector('style')).toBeNull() // no rule hides anything any more
  })

  it('opens a leg’s own sheet from the strike sheet: its chart, an alert, and the ticket', async () => {
    await open()
    fireEvent.click(document.querySelector('[data-strike="25900"] [data-leg="CE"]') as HTMLElement)
    await settle()
    vi.mocked(Date.now).mockReturnValue(NOW + 3000) // past the 500 ms guard
    fireEvent.click(
      within(screen.getByRole('dialog', { name: 'NIFTY 25,900' })).getByRole('button', {
        name: 'PE: chart, alert, depth',
      })
    )
    await settle()
    const leg = screen.getByRole('dialog', { name: 'NIFTY 25900 PE' })
    expect(within(leg).getByRole('link', { name: 'Chart' })).toHaveAttribute(
      'href',
      `/chart/NFO/${symbolOf(25_900, 'PE')}`
    )
    // N1.5: that strike's straddle on the full chart, the call and the put bought once each.
    expect(within(leg).getByRole('link', { name: 'Chart with the other side' })).toHaveAttribute(
      'href',
      `/chart?legs=NFO:${symbolOf(25_900, 'CE')}*1,NFO:${symbolOf(25_900, 'PE')}*1`
    )
    expect(within(leg).getByRole('button', { name: /Set alert/ })).toBeInTheDocument()
    expect(leg).toHaveTextContent('Market depth')
    // The sheet's own Buy and Sell are the watchlist's: they wait for the lot size it reads itself.
    expect(within(leg).getByRole('button', { name: 'BUY' })).toBeInTheDocument()
    // The leg is one of the 84 instruments already followed: its sheet adds none.
    expect(new Set(feed.live().map((each) => each.split(':').slice(0, 2).join(':'))).size).toBe(84)
    fireEvent.click(within(leg).getByRole('button', { name: 'Close' }))
    await settle()
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('opens the Straddle tab on a tapped strike, inside the 84 instruments already followed', async () => {
    await open()
    fireEvent.click(screen.getByRole('button', { name: /^Straddle at 25,950/ }))
    await settle()
    expect(where()).toBe('/options/NFO/NIFTY?tab=straddle&strike=25950')
    expect(screen.getByRole('tab', { name: 'Straddle' })).toHaveAttribute('aria-selected', 'true')
    expect(document.querySelector('[data-straddle-strike]')).toHaveAttribute(
      'data-straddle-strike',
      '25950'
    )
    expect(feed.live()).toHaveLength(84) // its two legs are the window's own
    expect(chainRead).toHaveBeenCalledTimes(1)
    // Stepping across the whole window still follows nothing new.
    for (let step = 0; step < 6; step += 1)
      fireEvent.click(screen.getByRole('button', { name: 'Higher strike' }))
    await settle()
    expect(feed.live()).toHaveLength(84)
  })

  it('follows a far strike’s two legs only while its straddle is shown: 86, then 84 again', async () => {
    await open('/options/NFO/NIFTY?tab=straddle&strike=24500')
    expect(document.querySelector('[data-straddle-strike]')).toHaveAttribute(
      'data-straddle-strike',
      '24500'
    )
    expect(feed.live()).toHaveLength(86)
    expect(feed.live()).toContain(`NFO:${symbolOf(24_500, 'CE')}:Quote`)
    expect(feed.live()).toContain(`NFO:${symbolOf(24_500, 'PE')}:Quote`)
    // They move its premium, as the page says ("followed while shown"): it stood at the last read.
    const premium = () => document.querySelector('[data-straddle-premium]')?.textContent
    act(() => {
      feed.push(symbolOf(24_500, 'CE'), 'NFO', { ltp: 1_400 })
      feed.push(symbolOf(24_500, 'PE'), 'NFO', { ltp: 3.25 })
      frames.flush()
    })
    expect(premium()).toBe('1,403.25')
    fireEvent.click(screen.getByRole('tab', { name: 'OI' }))
    await settle()
    expect(feed.live()).toHaveLength(84)
  })

  it('"Trade the legs" on the Straddle tab opens the strike sheet, and from it the app’s own ticket', async () => {
    await open('/options/NFO/NIFTY?tab=straddle')
    fireEvent.click(screen.getByRole('button', { name: '25,900 put' }))
    await settle()
    const sheet = screen.getByRole('dialog', { name: 'NIFTY 25,900' })
    expect(feed.live()).toHaveLength(84)
    vi.mocked(Date.now).mockReturnValue(NOW + 3000) // past the 500 ms guard
    fireEvent.click(within(sheet).getByRole('button', { name: 'Sell PE' }))
    await settle()
    expect(ticket.props.at(-1)).toMatchObject({
      symbol: symbolOf(25_900, 'PE'),
      exchange: 'NFO',
      action: 'SELL',
    })
  })

  it('opens the straddle on the full chart from the Straddle tab, at its timeframe (N1.5)', async () => {
    await open('/options/NFO/NIFTY?tab=straddle')
    fireEvent.click(screen.getByRole('button', { name: 'Open on full chart' }))
    await settle()
    expect(where()).toBe(
      `/chart?legs=NFO:${symbolOf(25_900, 'CE')}*1,NFO:${symbolOf(25_900, 'PE')}*1&tf=5m`
    )
  })

  it('picks legs by a press on the Chain tab and charts them together; a tap still opens the sheet (N1.5)', async () => {
    await open()
    const cell = (strike: number, side: 'CE' | 'PE') =>
      document.querySelector(`[data-strike="${strike}"] [data-leg="${side}"]`) as HTMLElement
    const hold = async (target: HTMLElement) => {
      fireEvent.pointerDown(target, { clientX: 10, clientY: 10 })
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, PICK_HOLD_MS + 60))
      })
      fireEvent.pointerUp(target)
      fireEvent.click(target)
      await settle()
    }
    await hold(cell(25_900, 'CE'))
    expect(picked()).toEqual(['Buy 1 x 25,900 CE'])
    expect(screen.queryByRole('dialog')).toBeNull() // the press that picked opened no sheet
    expect(screen.queryByRole('button', { name: 'Chart together' })).toBeNull()
    await hold(cell(26_000, 'PE'))
    expect(picked()).toEqual(['Buy 1 x 25,900 CE', 'Buy 1 x 26,000 PE'])
    // A tap is still a tap: the strike sheet opens over the picks.
    fireEvent.click(cell(25_950, 'CE'))
    await settle()
    expect(screen.getByRole('dialog', { name: 'NIFTY 25,950' })).toBeInTheDocument()
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Close' }))
    await settle()
    fireEvent.click(screen.getByRole('button', { name: 'Chart together' }))
    await settle()
    expect(where()).toBe(
      `/chart?legs=NFO:${symbolOf(25_900, 'CE')}*1,NFO:${symbolOf(26_000, 'PE')}*1`
    )
  })

  it('lets the picks go with Clear, and a second press on a picked leg lets that one go', async () => {
    await open()
    const ce = document.querySelector('[data-strike="25900"] [data-leg="CE"]') as HTMLElement
    const hold = async () => {
      fireEvent.pointerDown(ce, { clientX: 10, clientY: 10 })
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, PICK_HOLD_MS + 60))
      })
      fireEvent.pointerUp(ce)
      await settle()
    }
    await hold()
    expect(ce).toHaveAttribute('data-picked', 'true')
    await hold()
    expect(ce).not.toHaveAttribute('data-picked')
    await hold()
    fireEvent.click(screen.getByRole('button', { name: 'Clear' }))
    await settle()
    expect(ce).not.toHaveAttribute('data-picked')
    expect(screen.getByText(/Press and hold a call or put to pick it/)).toBeInTheDocument()
  })

  it('picks legs with the Pick button after each side, for a keyboard and a screen reader', async () => {
    await open()
    const pickOf = (words: string) =>
      screen.getByRole('button', { name: `Pick ${words} for a chart` })
    const call = pickOf('25,900 call')
    const put = pickOf('26,000 put')
    // A real button after its side, pressed or not; the side itself still opens the sheet.
    expect(call).toHaveAttribute('aria-pressed', 'false')
    expect(call.previousElementSibling).toBe(
      document.querySelector('[data-strike="25900"] [data-leg="CE"]')
    )
    const tabStops = [...document.querySelectorAll('[data-strike="25900"] button')].map(
      (button) => button.getAttribute('data-pick') ?? button.getAttribute('data-leg') ?? 'strike'
    )
    expect(tabStops).toEqual(['CE', 'CE', 'strike', 'PE', 'PE'])
    call.focus()
    fireEvent.click(call) // Enter or Space on a button is its click
    await settle()
    expect(call).toHaveAttribute('aria-pressed', 'true')
    // v0.21.0 phone review L4: pressed, it reads "Picked" (it used to look the same), and it
    // sits under the side's figures, in room the side makes for it, never over the price.
    expect(call.querySelector('[aria-hidden="true"]:not(svg)')?.textContent).toBe('Picked')
    expect(put.querySelector('[aria-hidden="true"]:not(svg)')?.textContent).toBe('Pick')
    expect(call.className).toContain('bottom-1')
    expect(call.parentElement?.className).toContain('has-[[data-pick]:focus-visible]:pb-[3.5rem]')
    expect(picked()).toEqual(['Buy 1 x 25,900 CE'])
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(document.querySelector('[data-strike="25900"] [data-leg="CE"]')).toHaveAttribute(
      'data-picked',
      'true'
    )
    fireEvent.click(put)
    await settle()
    expect(picked()).toEqual(['Buy 1 x 25,900 CE', 'Buy 1 x 26,000 PE'])
    // Pressed again, a side is let go.
    fireEvent.click(put)
    await settle()
    expect(put).toHaveAttribute('aria-pressed', 'false')
    expect(picked()).toEqual(['Buy 1 x 25,900 CE'])
    fireEvent.click(put)
    await settle()
    fireEvent.click(screen.getByRole('button', { name: 'Chart together' }))
    await settle()
    expect(where()).toBe(
      `/chart?legs=NFO:${symbolOf(25_900, 'CE')}*1,NFO:${symbolOf(26_000, 'PE')}*1`
    )
  })

  it('a picked leg takes a side and lots from its chip; the chart and the payoff get both (N11.4)', async () => {
    await open()
    const pickOf = (words: string) =>
      screen.getByRole('button', { name: `Pick ${words} for a chart` })
    fireEvent.click(pickOf('25,900 call'))
    await settle()
    // One leg has a payoff, though not yet a chart together.
    expect(screen.queryByRole('button', { name: 'Chart together' })).toBeNull()
    const call = encodeURIComponent(`NFO:${symbolOf(25_900, 'CE')}*1`)
    expect(screen.getByRole('link', { name: 'Payoff' })).toHaveAttribute(
      'href',
      `/options?view=payoff&legs=${call}`
    )
    fireEvent.click(pickOf('26,000 call'))
    await settle()

    fireEvent.click(screen.getByRole('button', { name: /26,000 CE, change side or lots/ }))
    await settle()
    const sheet = screen.getByRole('dialog', { name: '26,000 CE' })
    expect(within(sheet).getByText('1 lot = 65')).toBeInTheDocument()
    expect(within(sheet).getByRole('button', { name: 'Buy' })).toHaveAttribute(
      'aria-pressed',
      'true'
    )
    fireEvent.click(within(sheet).getByRole('button', { name: 'Sell' }))
    await settle()
    fireEvent.click(within(sheet).getByRole('button', { name: 'One lot more' }))
    await settle()
    // The sheet stays open while it is edited.
    expect(screen.getByRole('dialog', { name: '26,000 CE' })).toBeInTheDocument()
    expect(
      within(screen.getByRole('dialog')).getByRole('status', { name: 'Lots' })
    ).toHaveTextContent('2')
    expect(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Sell' })
    ).toHaveAttribute('aria-pressed', 'true')
    // Five lots at most.
    for (let i = 0; i < 5; i += 1) {
      fireEvent.click(
        within(screen.getByRole('dialog')).getByRole('button', { name: 'One lot more' })
      )
      await settle()
    }
    expect(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'One lot more' })
    ).toBeDisabled()
    expect(
      within(screen.getByRole('dialog')).getByRole('status', { name: 'Lots' })
    ).toHaveTextContent('5')
    for (let i = 0; i < 3; i += 1) {
      fireEvent.click(
        within(screen.getByRole('dialog')).getByRole('button', { name: 'One lot fewer' })
      )
      await settle()
    }
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Done' }))
    await settle()
    expect(screen.queryByRole('dialog')).toBeNull()
    // What the sheet set is written once it has closed, however it closed.
    expect(picked()).toEqual(['Buy 1 x 25,900 CE', 'Sell 2 x 26,000 CE'])

    // The address holds them, so a reload keeps them.
    const legs = `NFO:${symbolOf(25_900, 'CE')}*1,NFO:${symbolOf(26_000, 'CE')}*-2`
    expect(where()).toBe(`/options/NFO/NIFTY?picks=${encodeURIComponent(legs)}`)
    expect(screen.getByRole('link', { name: 'Payoff' })).toHaveAttribute(
      'href',
      `/options?view=payoff&legs=${encodeURIComponent(legs)}`
    )
    fireEvent.click(screen.getByRole('button', { name: 'Chart together' }))
    await settle()
    expect(where()).toBe(`/chart?legs=${legs}`)
  })

  it('opens with the legs its address names, and Remove in the sheet lets one go', async () => {
    const legs = `NFO:${symbolOf(25_900, 'CE')}*1,NFO:${symbolOf(26_000, 'CE')}*-2`
    await open(`/options/NFO/NIFTY?picks=${encodeURIComponent(legs)}`)
    expect(picked()).toEqual(['Buy 1 x 25,900 CE', 'Sell 2 x 26,000 CE'])
    expect(document.querySelector('[data-strike="26000"] [data-leg="CE"]')).toHaveAttribute(
      'data-picked',
      'true'
    )
    fireEvent.click(screen.getByRole('button', { name: /26,000 CE, change side or lots/ }))
    await settle()
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Remove' }))
    await settle()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(picked()).toEqual(['Buy 1 x 25,900 CE'])
    // A leg of another chain in the address is not shown.
    cleanup()
    await open('/options/NFO/NIFTY?picks=NFO:BANKNIFTY24NOV2658000PE*1')
    expect(picked()).toEqual([])
  })

  it('lets every subscription go when the page is left', async () => {
    const view = await open()
    expect(feed.live()).toHaveLength(84)
    view.unmount()
    expect(feed.live()).toEqual([])
  })
})
