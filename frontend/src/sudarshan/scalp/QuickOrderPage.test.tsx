/**
 * The quick-order screen on the market-data harness: the reads answered by the test, real
 * subscriptions, ticks pushed by hand, and a clock that moves only when the test moves it.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  act,
  cleanup,
  createEvent,
  fireEvent,
  render,
  screen,
  within,
} from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
vi.mock('@/sudarshan/options/api', async (original) => ({
  ...(await original<typeof import('@/sudarshan/options/api')>()),
  readListing: vi.fn(),
  readChain: vi.fn(),
  readFallback: vi.fn(async () => null),
}))
const calendar = vi.hoisted(() => {
  const state = { open: true, known: true }
  return {
    state,
    get value() {
      return {
        isLoading: false,
        error: state.known ? null : 'not read',
        isMarketOpen: () => state.open,
        isAnyMarketOpen: () => state.open,
      }
    },
  }
})
vi.mock('@/hooks/useMarketStatus', () => ({ useMarketStatus: () => calendar.value }))
vi.mock('@/api/trading', () => ({
  SEND_TIMEOUT_MS: 45_000,
  tradingApi: {
    getPositions: vi.fn(),
    getOrders: vi.fn(),
    placeOrder: vi.fn(),
    closePosition: vi.fn(),
  },
}))
vi.mock('@/api/scalping', () => ({ scalpingApi: { closeLeg: vi.fn() } }))
vi.mock('@/api/client', () => ({
  webClient: { get: vi.fn() },
  apiClient: {
    post: vi.fn(async () => ({
      data: { status: 'success', data: { lotsize: 65, tick_size: 0.05, freeze_qty: 1800 } },
    })),
  },
}))
vi.mock('@/components/auth/AuthSync', () => ({ syncSession: vi.fn(async () => {}) }))

import { scalpingApi } from '@/api/scalping'
import { tradingApi } from '@/api/trading'
import { useAuthStore } from '@/stores/authStore'
import { useThemeStore } from '@/stores/themeStore'
import { resetSentForTests } from '@/sudarshan/books/sent'
import { readChain, readListing } from '@/sudarshan/options/api'
import { chainOf, EXPIRY, LISTING, NOW, STOPS_AT, symbolOf } from '@/sudarshan/options/fixtures'
import { noteKillSwitch, resetKillSwitchForTests } from '@/sudarshan/risk/killSwitch'
import { frames, manualClock } from '@/test/frames'
import { feed } from '@/test/marketDataHarness'
import type { Position } from '@/types/trading'
import { ANSWER_MS, QUIET_MS, resetBuysForTests } from './buys'
import { resetHalvesForTests } from './halves'
import { LINGER_MS } from './held'
import { RELEASE_MS } from './press'
import QuickOrderPage from './QuickOrderPage'
import { JUST_MOVED_MS } from './rules'
import { changeSettings, setAsksFirst, settingsNow } from './setting'

const listing = vi.mocked(readListing)
const chain = vi.mocked(readChain)
const place = vi.mocked(tradingApi.placeOrder)
const close = vi.mocked(tradingApi.closePosition)
const half = vi.mocked(scalpingApi.closeLeg)
const positions = vi.mocked(tradingApi.getPositions)
const orders = vi.mocked(tradingApi.getOrders)

function Where() {
  const location = useLocation()
  return <output data-testid="where">{location.pathname + location.search}</output>
}

const tick = (ms = 0) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
async function settle() {
  for (let turn = 0; turn < 6; turn += 1) await tick(1)
  act(() => frames.flush())
  await tick(1)
}

async function open(path = '/quick-order') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/before', path]} initialIndex={1}>
        <Routes>
          <Route path="/quick-order" element={<QuickOrderPage />} />
          <Route path="*" element={<p>another page</p>} />
        </Routes>
        <Where />
      </MemoryRouter>
    </QueryClientProvider>
  )
  await settle()
  return view
}

/** The index at `spot`, and a tick of every strike near it, so each price is of this moment. */
async function ticks(spot = 25_912.35) {
  act(() => {
    feed.push('NIFTY', 'NSE_INDEX', { ltp: spot, prev_close: 25_800 } as never)
    for (let strike = 25_700; strike <= 26_150; strike += 50)
      for (const side of ['CE', 'PE'] as const) {
        const ltp = side === 'CE' ? 102 : 98
        const line = {
          ltp,
          bid_price: ltp - 0.05,
          ask_price: ltp + 0.05,
          bid: ltp - 0.05,
          ask: ltp + 0.05,
        }
        feed.push(symbolOf(strike, side), 'NFO', line as never)
      }
    frames.flush()
  })
  await tick()
}

const buy = (side: 'ce' | 'pe') => document.querySelector(`[data-buy="${side}"]`) as HTMLElement
const cell = (name: string) => document.querySelector(`[data-cell="${name}"]`) as HTMLElement
/** A finger down, up, and the tap the browser makes of it. */
function press(target: HTMLElement) {
  fireEvent.pointerDown(target)
  fireEvent.pointerUp(target)
  fireEvent.click(target)
}
const dialog = () => screen.getByRole('dialog')
const news = () => screen.queryByTestId('quick-news')
const strikeSent = (call = 0) => (place.mock.calls[call][0] as { symbol: string }).symbol
const held = (over: Partial<Position> = {}): Position => ({
  symbol: symbolOf(25_900, 'CE'),
  exchange: 'NFO',
  product: 'MIS',
  quantity: 130,
  average_price: 100,
  ltp: 102,
  pnl: 260,
  pnlpercent: 2,
  ...over,
})
const holding = (...rows: Position[]) =>
  positions.mockResolvedValue({ status: 'success', data: rows } as never)
const orderRow = (over: object = {}) => ({
  symbol: symbolOf(25_900, 'CE'),
  exchange: 'NFO',
  action: 'BUY',
  quantity: 65,
  price: 102.55,
  trigger_price: 0,
  pricetype: 'LIMIT',
  product: 'MIS',
  orderid: 'A2',
  order_status: 'complete',
  average_price: 102.3,
  timestamp: '2026-11-16 10:42:07',
  ...over,
})
const ordersAre = (...rows: object[]) =>
  orders.mockResolvedValue({ status: 'success', data: { orders: rows } } as never)
/** One press sends, for the test's day and the mode it is in. */
const noQuestions = () => setAsksFirst(useThemeStore.getState().appMode, false)

let serverAnalyzes: boolean
vi.setConfig({ testTimeout: 30_000 })

beforeEach(() => {
  manualClock()
  vi.setSystemTime(NOW)
  localStorage.clear()
  sessionStorage.clear()
  feed.reset()
  frames.install()
  calendar.state.open = true
  calendar.state.known = true
  serverAnalyzes = false
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      const data =
        url === '/auth/analyzer-mode'
          ? { analyze_mode: serverAnalyzes }
          : {
              day: '2026-11-16',
              trading_day: true,
              note: null,
              occasion: null,
              exchanges: {
                NSE: { open: Date.UTC(2026, 10, 16, 3, 45), close: Date.UTC(2026, 10, 16, 10, 0) },
                NFO: { open: Date.UTC(2026, 10, 16, 3, 45), close: Date.UTC(2026, 10, 16, 10, 0) },
              },
              expiries: null,
              stock_expiries: null,
              next_open: Date.UTC(2026, 10, 17, 3, 45),
            }
      return new Response(JSON.stringify({ status: 'success', data }), { status: 200 })
    })
  )
  resetBuysForTests()
  resetSentForTests()
  resetHalvesForTests()
  resetKillSwitchForTests()
  useThemeStore.getState().setAppMode('live')
  useAuthStore.setState({ apiKey: 'test-key', sessionChecked: true, brokerSessionExpired: false })
  changeSettings({ reach: 'on', onePress: {}, kind: 'LIMIT', step: 0.5, sides: 1, index: 'NIFTY' })
  listing.mockReset().mockResolvedValue({ state: 'ok', words: null, listing: LISTING })
  chain.mockReset().mockResolvedValue({ state: 'ok', words: null, chain: chainOf() })
  for (const each of [place, close, half]) each.mockReset()
  place.mockResolvedValue({ status: 'success', orderid: 'A2' } as never)
  positions.mockReset()
  orders.mockReset()
  holding()
  ordersAre()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('as it ships', () => {
  it('is off: it says so, reads nothing and offers no Buy', async () => {
    changeSettings({ reach: 'off' })
    await open()
    expect(screen.getByText('Quick order is off')).toBeInTheDocument()
    expect(buy('ce')).toBeNull()
    expect(listing).not.toHaveBeenCalled()
    expect(positions).not.toHaveBeenCalled()
    expect(feed.live()).toEqual([])
  })

  it('is turned on for Analyze mode only: in Live its Buy is off and says why', async () => {
    changeSettings({ reach: 'off' })
    await open()
    fireEvent.click(screen.getByRole('button', { name: 'Turn on for Analyze mode' }))
    await settle()
    await ticks()
    expect(settingsNow().reach).toBe('analyze')
    expect(screen.getByTestId('quick-block')).toHaveTextContent('Analyze mode only')
    press(buy('ce'))
    await settle()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(place).not.toHaveBeenCalled()
  })
})

describe('what the screen shows', () => {
  it('the index, the nearest expiry, the ATM and a strike either side, each with its figures', async () => {
    await open()
    await ticks()
    expect(screen.getByTestId('quick-level')).toHaveTextContent('25,912.35')
    expect(screen.getByRole('button', { name: /Expiry 17 Nov/ })).toBeInTheDocument()
    expect(
      [...document.querySelectorAll('[data-strike][class*="grid"]')].map((each) =>
        each.getAttribute('data-strike')
      )
    ).toEqual(['25850', '25900', '25950'])
    expect(cell('ce:25900')).toHaveTextContent('102.00')
    expect(cell('ce:25900')).toHaveTextContent('spread0.10')
    expect(buy('ce')).toHaveTextContent('Buy 25,900 CE')
    expect(buy('ce')).toHaveTextContent('limit 102.55 · ATM')
    expect(buy('pe')).toHaveTextContent('Buy 25,900 PElimit 98.55 · ATM')
    expect(screen.getByTestId('quick-mode')).toHaveTextContent('Live')
    expect(screen.getByText('up to ₹32.50 more')).toBeInTheDocument()
  })

  // 28 Dec 2026: a call went from 90 to 95.90 with "limit 89.20" on its button all the while. No
  // tick had an ask then, and the last price ticking was taken for the ask being current.
  const [AT_THE_MONEY, AGO] = [symbolOf(25_900, 'CE'), 40_000]
  const goesTo = async (data: object, ms = 0) => {
    await tick(ms)
    act(() => {
      feed.push(AT_THE_MONEY, 'NFO', data as never)
      frames.flush()
    })
    await tick()
  }

  it('a limit that follows the ask, tick by tick', async () => {
    await open()
    await ticks()
    for (const [ask, limit] of [
      [107.95, '108.45'],
      [95.9, '96.40'],
    ] as const) {
      await goesTo({ ltp: ask - 0.05, bid_price: ask - 0.1, ask_price: ask }, 1_000)
      expect(buy('ce')).toHaveTextContent(`limit ${limit}`)
    }
  })

  // Before v0.29.1 went out: such a strike was followed, its ticks left aside and its price called
  // current for them, so a press sent the ask of the chain read up to a minute before.
  it('a limit that follows the ask of a picked strike the money has left far behind', async () => {
    noQuestions()
    await open()
    await ticks()
    press(cell('ce:25950'))
    await tick()
    const far = 25_950 - 8 * 50
    chain.mockImplementation(async () => {
      const read = chainOf({ spot: far, asOf: Date.now() })
      Object.assign(read.strikes.find((each) => each.strike === 25_950)?.ce ?? {}, { ask: 40 })
      return { state: 'ok', words: null, chain: read }
    })
    const PICKED = symbolOf(25_950, 'CE')
    const both = (ask: number) =>
      act(() => {
        feed.push('NIFTY', 'NSE_INDEX', { ltp: far, prev_close: 25_800 } as never)
        feed.push(PICKED, 'NFO', { ltp: ask - 0.1, bid_price: ask - 0.2, ask_price: ask } as never)
        frames.flush()
      })
    await tick(31_000)
    both(40)
    await settle()
    expect(cell('ce:25950')).toBeNull() // the ladder went with the money, the pick stays
    expect(buy('ce')).toHaveTextContent('Buy 25,950 CElimit 40.50')
    for (let s = 1; s <= 40; s += 1) {
      await tick(1_000)
      both(40 + s * 0.2)
    }
    expect(buy('ce')).toHaveTextContent('limit 48.50')
    await tick(JUST_MOVED_MS)
    press(buy('ce'))
    await settle()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(place.mock.calls[0][0]).toMatchObject({ symbol: PICKED, price: 48.5 })
  })

  it('asks first while the ask is from before the feed paused', async () => {
    noQuestions()
    await open()
    await ticks()
    expect(cell('ce:25900')).toHaveAttribute('data-price', 'ok')
    await tick(45_000)
    act(() => {
      feed.push('NIFTY', 'NSE_INDEX', { ltp: 25_912.35, prev_close: 25_800 } as never)
      frames.flush()
    })
    await tick()
    press(buy('ce'))
    await settle()
    expect(place).not.toHaveBeenCalled()
    expect(dialog()).toHaveTextContent('This price is from 10:42:05, not now.')
    fireEvent.click(within(dialog()).getByRole('button', { name: 'Cancel' }))
    await goesTo({ ltp: 108, bid_price: 107.9, ask_price: 108.1 }, RELEASE_MS)
    expect(cell('ce:25900')).toHaveAttribute('data-price', 'ok')
  })

  it('asks first when every tick comes late, as on a weak link', async () => {
    noQuestions()
    await open()
    const left = (ms: number, ask: number) => ({
      ltp: ask - 0.1,
      bid_price: ask - 0.2,
      ask_price: ask,
      timestamp: Date.now() - ms,
    })
    await goesTo(left(80, 102), 1_000)
    expect(cell('ce:25900')).toHaveAttribute('data-price', 'ok')
    for (let s = 1; s <= 25; s += 1) await goesTo(left(s * 1_000, 102 + s), 1_000)
    press(buy('ce'))
    await settle()
    expect(place).not.toHaveBeenCalled()
    expect(dialog()).toHaveTextContent('This price is from 10:42:05, not now.')
  })

  it('counts a chain that took long to come from when it was asked for', async () => {
    const answer = chainOf()
    chain.mockImplementation(
      () =>
        new Promise((answered) => {
          setTimeout(() => answered({ state: 'ok', words: null, chain: answer }), 12_000)
        })
    )
    await open()
    await tick(12_000)
    act(() => {
      feed.push('NIFTY', 'NSE_INDEX', { ltp: 25_912.35, prev_close: 25_800 } as never)
      frames.flush()
    })
    await settle()
    expect(cell('ce:25900')).toHaveAttribute('data-price', 'old')
  })

  it('asks first for a price no tick brought, whatever the last price does', async () => {
    noQuestions()
    await open()
    await goesTo({ ltp: 108 }, AGO)
    expect(cell('ce:25900')).toHaveTextContent('108.00')
    press(buy('ce'))
    await settle()
    expect(place).not.toHaveBeenCalled()
    expect(dialog()).toHaveTextContent('This price is from 10:42:05, not now.')
  })

  it('two strikes either side when that is chosen', async () => {
    changeSettings({ sides: 2 })
    await open()
    await ticks()
    expect(cell('ce:25800')).not.toBeNull()
    expect(cell('pe:26000')).not.toBeNull()
  })

  it('keeps its place in the address, and another index starts at one lot on its own ATM', async () => {
    await open()
    await ticks()
    expect(screen.getByTestId('where')).toHaveTextContent(`/quick-order?u=NIFTY&expiry=${EXPIRY}`)
    fireEvent.click(screen.getByRole('button', { name: 'One lot more' }))
    expect(screen.getByTestId('quick-lots')).toHaveTextContent('2 lots130')
    press(cell('ce:25950'))
    await tick(RELEASE_MS)
    listing.mockResolvedValue({
      state: 'ok',
      words: null,
      listing: { ...LISTING, underlying: 'BANKNIFTY' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Change the index/ }))
    await settle()
    fireEvent.click(within(dialog()).getByRole('button', { name: 'BANKNIFTY' }))
    await settle()
    expect(screen.getByTestId('quick-lots')).toHaveTextContent('1 lot65')
    expect(buy('ce')).toHaveTextContent('· ATM')
    expect(screen.getByTestId('where')).toHaveTextContent('u=BANKNIFTY')
    expect(settingsNow().index).toBe('BANKNIFTY')
  })

  it('opens the expiry the address names, and offers a farther one no market order', async () => {
    changeSettings({ kind: 'MARKET' })
    await open('/quick-order?u=NIFTY&expiry=2026-12-29')
    expect(screen.getByRole('button', { name: /Expiry 29 Dec/ })).toBeInTheDocument()
    expect(buy('ce')).toHaveTextContent(/limit/)
    cleanup()
    await open()
    expect(buy('ce')).toHaveTextContent('at market')
  })
})

describe('the strike under a finger', () => {
  it('is what a tap buys, whatever the index did before the finger came up', async () => {
    noQuestions()
    await open()
    await ticks()
    await tick(1_000)
    fireEvent.pointerDown(buy('ce'))
    await ticks(25_962) // the ATM is 25,950 now
    expect(buy('ce')).toHaveTextContent('Buy 25,900 CE')
    fireEvent.pointerUp(buy('ce'))
    fireEvent.click(buy('ce'))
    await tick(RELEASE_MS)
    expect(buy('ce')).toHaveTextContent('Buy 25,950 CE')
    await settle()
    expect(place).toHaveBeenCalledTimes(1)
    expect(strikeSent()).toBe(symbolOf(25_900, 'CE'))
  })

  it('is named in the question, and is what the question sends however far the index goes', async () => {
    await open()
    await ticks()
    await tick(1_000)
    fireEvent.pointerDown(buy('ce'))
    await ticks(25_962)
    fireEvent.pointerUp(buy('ce'))
    fireEvent.click(buy('ce'))
    await settle()
    await ticks(26_020)
    expect(dialog()).toHaveTextContent('Buy NIFTY 25,900 CE · 17 Nov?')
    expect(place).not.toHaveBeenCalled()
    press(within(dialog()).getByRole('button', { name: 'Buy 25,900 CE' }))
    await settle()
    expect(strikeSent()).toBe(symbolOf(25_900, 'CE'))
  })

  it('sends the limit the question named under it, however late the tap comes', async () => {
    await open()
    await ticks()
    await tick(1_000)
    press(buy('ce'))
    await settle()
    const yes = within(dialog()).getByRole('button', { name: 'Buy 25,900 CE' })
    fireEvent.pointerDown(yes)
    act(() => {
      const line = { ltp: 110, bid_price: 109.95, ask_price: 110.05, bid: 109.95, ask: 110.05 }
      feed.push(symbolOf(25_900, 'CE'), 'NFO', line as never)
      frames.flush()
    })
    fireEvent.pointerUp(yes)
    await tick(RELEASE_MS + 100)
    expect(dialog()).toHaveTextContent('limit 110.55')
    fireEvent.click(yes)
    await settle()
    expect(place).toHaveBeenCalledTimes(1)
    expect(place.mock.calls[0][0]).toMatchObject({ price: 102.55 })
  })

  it('that changed just before the finger landed is asked about, with the switch off too', async () => {
    noQuestions()
    await open()
    await ticks()
    await tick(1_000)
    await ticks(25_962)
    await tick(JUST_MOVED_MS - 50)
    press(buy('ce'))
    await settle()
    expect(place).not.toHaveBeenCalled()
    expect(dialog()).toHaveTextContent('changed just before your press: this is 25,950 CE')
  })

  it('is the trader’s own pick until he follows the ATM again', async () => {
    await open()
    await ticks()
    press(cell('pe:25850'))
    await tick(RELEASE_MS)
    await ticks(26_020)
    expect(buy('pe')).toHaveTextContent('Buy 25,850 PE')
    expect(buy('pe')).not.toHaveTextContent('ATM')
    expect(buy('ce')).toHaveTextContent('Buy 26,000 CE')
    press(screen.getByRole('button', { name: 'Follow the ATM' }))
    await tick(RELEASE_MS)
    expect(buy('pe')).toHaveTextContent('Buy 26,000 PE')
  })

  it('counts the lots on the screen, pressed as fast as they come', async () => {
    noQuestions()
    await open()
    await ticks()
    await tick(1_000)
    press(screen.getByRole('button', { name: 'One lot more' }))
    press(screen.getByRole('button', { name: 'One lot more' }))
    press(buy('ce'))
    await settle()
    expect(place.mock.calls[0][0]).toMatchObject({ quantity: 195 })
  })
})

describe('one press, one order', () => {
  it('asks first as it ships: nothing goes until the question is answered, and then once', async () => {
    await open()
    await ticks()
    await tick(1_000)
    press(buy('ce'))
    await settle()
    expect(dialog()).toHaveTextContent('65 (1 lot)')
    expect(dialog()).toHaveTextContent('real order at Upstox')
    expect(place).not.toHaveBeenCalled()
    const yes = within(dialog()).getByRole('button', { name: 'Buy 25,900 CE' })
    press(yes)
    press(yes)
    await settle()
    expect(place).toHaveBeenCalledTimes(1)
    expect(place.mock.calls[0][0]).toMatchObject({
      strategy: 'Quick order',
      action: 'BUY',
      quantity: 65,
      pricetype: 'LIMIT',
      price: 102.55,
      product: 'MIS',
    })
  })

  it('without the question, a double tap and the other button send nothing more', async () => {
    noQuestions()
    await open()
    await ticks()
    await tick(1_000)
    press(buy('ce'))
    press(buy('ce'))
    press(buy('pe'))
    await settle()
    press(buy('ce')) // answered already, and still inside the second
    await tick(QUIET_MS)
    expect(place).toHaveBeenCalledTimes(1)
    await settle()
    press(buy('pe'))
    await settle()
    expect(place).toHaveBeenCalledTimes(2)
  })

  it('no answer: both buttons are held, the order book is read, and nothing goes by itself', async () => {
    noQuestions()
    place.mockReturnValue(new Promise(() => {}) as never)
    await open()
    await ticks()
    await tick(1_000)
    press(buy('ce'))
    await settle()
    expect(news()).toHaveTextContent('Sending the buy')
    const reads = orders.mock.calls.length
    await tick(ANSWER_MS)
    await settle()
    expect(news()).toHaveTextContent('Not sure if it was placed')
    expect(news()).toHaveTextContent('Buy waits until it is known')
    expect(orders.mock.calls.length).toBeGreaterThan(reads)
    for (const side of ['ce', 'pe'] as const) {
      expect(buy(side)).toHaveAttribute('aria-disabled', 'true')
      press(buy(side))
    }
    await tick(20_000)
    expect(place).toHaveBeenCalledTimes(1)
    // The order book lists it: that is the word that was missing.
    ordersAre(orderRow())
    press(screen.getByRole('button', { name: 'Check Orders now' }))
    await settle()
    // Told by its likeness, with no answer: never called bought on that.
    expect(news()).toHaveTextContent('An order like it is in Orders')
    expect(news()).toHaveTextContent('It is filled')
    expect(news()).not.toHaveTextContent('Bought')
    expect(buy('ce')).not.toHaveAttribute('aria-disabled')
  })

  it('never confirmed: the next press asks and says so, with the switch off too', async () => {
    noQuestions()
    place.mockReturnValueOnce(new Promise(() => {}) as never)
    await open()
    await ticks()
    await tick(1_000)
    press(buy('ce'))
    await tick(151_000)
    await ticks()
    expect(news()).toHaveTextContent('was never confirmed')
    await tick(1_000)
    press(buy('ce'))
    await settle()
    expect(dialog()).toHaveTextContent('If Orders shows it, this buys a second time.')
    expect(place).toHaveBeenCalledTimes(1)
  })
})

describe('prices that are not of this moment', () => {
  it('say so and ask, with the switch off too, when the feed has gone', async () => {
    noQuestions()
    await open()
    await ticks()
    act(() =>
      feed.setState({ isConnected: false, isAuthenticated: false, connectionState: 'disconnected' })
    )
    await tick(12_000)
    expect(screen.getByTestId('quick-old')).toHaveTextContent('not now. A buy asks first.')
    expect(cell('ce:25900')).toHaveAttribute('data-price', 'old')
    press(buy('ce'))
    await settle()
    expect(place).not.toHaveBeenCalled()
    expect(dialog()).toHaveTextContent('This price is from 10:42:')
  })

  it('go bad under an open question, which then says so', async () => {
    await open()
    await ticks()
    await tick(1_000)
    press(buy('ce'))
    await settle()
    expect(dialog()).not.toHaveTextContent('This price is from')
    act(() =>
      feed.setState({ isConnected: false, isAuthenticated: false, connectionState: 'disconnected' })
    )
    await tick(2_000)
    expect(dialog()).toHaveTextContent('This price is from')
  })

  it('buy nothing in a shut market, and say when it opens', async () => {
    noQuestions()
    calendar.state.open = false
    vi.setSystemTime(Date.UTC(2026, 10, 16, 10, 30))
    await open()
    expect(screen.getByTestId('quick-block')).toHaveTextContent(
      'The market is closed, and opens Tue 09:15.'
    )
    press(buy('ce'))
    await settle()
    expect(place).not.toHaveBeenCalled()
  })

  it('stop with the contract: no silent step to the next expiry, but a way to it', async () => {
    noQuestions()
    vi.setSystemTime(STOPS_AT - 2_000)
    chain.mockImplementation(async () => ({
      state: 'ok',
      words: null,
      chain: chainOf({ asOf: Date.now() }),
    }))
    await open()
    await ticks()
    expect(screen.queryByTestId('quick-block')).toBeNull()
    await tick(3_000)
    expect(screen.getByTestId('quick-block')).toHaveTextContent('stopped trading at 15:40')
    press(buy('ce'))
    await settle()
    expect(place).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Next expiry' }))
    await settle()
    const days = within(dialog()).getAllByRole('button', { name: /Nov|Dec/ })
    expect(days.map((each) => each.textContent)).toEqual([
      '24 Nov7 days left',
      '29 Dec42 days left',
    ])
    fireEvent.click(days[0])
    await settle()
    await ticks()
    expect(screen.getByRole('button', { name: /Expiry 24 Nov/ })).toBeInTheDocument()
    expect(screen.queryByTestId('quick-block')).toBeNull()
  })
})

describe('the modes and the guard', () => {
  it('says the sandbox in Analyze mode, on the screen and in the question', async () => {
    serverAnalyzes = true
    useThemeStore.getState().setAppMode('analyzer')
    place.mockResolvedValue({ status: 'success', orderid: 'A2', mode: 'analyze' } as never)
    await open()
    await ticks()
    await tick(1_000)
    expect(screen.getByTestId('quick-mode')).toHaveTextContent('Analyze')
    press(buy('pe'))
    await settle()
    expect(dialog()).toHaveTextContent('nothing goes to Upstox')
    press(within(dialog()).getByRole('button', { name: 'Buy 25,900 PE' }))
    await settle()
    expect(place).toHaveBeenCalledTimes(1)
    expect(screen.getByTestId('quick-mode')).toHaveTextContent('Analyze')
  })

  it('a question asked in one mode is gone when the app goes to the other', async () => {
    await open()
    await ticks()
    await tick(1_000)
    press(buy('ce'))
    await settle()
    expect(dialog()).toBeInTheDocument()
    act(() => useThemeStore.getState().setAppMode('analyzer'))
    await settle()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(place).not.toHaveBeenCalled()
  })

  it('one press in Live is not one press in the sandbox, nor tomorrow', async () => {
    noQuestions()
    await open()
    expect(screen.getByText('One press sends')).toBeInTheDocument()
    act(() => useThemeStore.getState().setAppMode('analyzer'))
    await settle()
    expect(screen.getByText('Asks first')).toBeInTheDocument()
  })

  it('the kill switch stops Buy with the cause and the next step, and leaves the exits', async () => {
    holding(held())
    noteKillSwitch({ known: true, on: true } as never, 'on')
    noQuestions()
    await open()
    await ticks()
    expect(screen.getByTestId('quick-block')).toHaveTextContent('The kill switch is on')
    press(buy('ce'))
    await settle()
    expect(place).not.toHaveBeenCalled()
    close.mockResolvedValue({ status: 'success', orderid: 'B1' } as never)
    await tick(1_000) // the list has stood for a moment: an exit pressed as it moves asks first
    press(document.querySelector('[data-exit="all"]') as HTMLElement)
    await settle()
    expect(close).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByRole('button', { name: 'Open Risk' }))
    await settle()
    expect(screen.getByTestId('where')).toHaveTextContent('/risk')
  })

  it('a guard’s refusal is said in its own words, and Buy may be pressed again', async () => {
    noQuestions()
    place.mockResolvedValue({ status: 'error', message: 'This buy is too large.' } as never)
    await open()
    await ticks()
    await tick(1_000)
    press(buy('ce'))
    await settle()
    expect(news()).toHaveTextContent('Not placedThis buy is too large.')
    await tick(QUIET_MS)
    expect(buy('ce')).not.toHaveAttribute('aria-disabled')
  })
})

describe('what is held', () => {
  const row = (symbol = symbolOf(25_900, 'CE')) =>
    document.querySelector(`[data-held="NFO:${symbol}:MIS"]`) as HTMLElement
  const button = (what: 'all' | 'half', symbol?: string) =>
    row(symbol).querySelector(`[data-exit="${what}"]`) as HTMLElement

  it('is each option with its quantity, average and P&L; shares are on the Positions page', async () => {
    holding(
      held(),
      held({ symbol: symbolOf(25_900, 'PE'), quantity: 0, pnl: -100 }),
      held({ symbol: 'INFY', exchange: 'NSE', product: 'CNC', quantity: 10 })
    )
    await open()
    await ticks()
    expect(row()).toHaveTextContent('NIFTY 25,900 CE · 17 Nov')
    expect(row()).toHaveTextContent('+130LONG')
    expect(row()).toHaveTextContent('avg 100.00')
    expect(row(symbolOf(25_900, 'PE'))).toBeNull() // closed before the screen was opened
    expect(screen.getByText('P&L today').parentElement).toHaveTextContent('+₹160.00')
    expect(screen.getByRole('link', { name: /1 other position is/ })).toHaveAttribute(
      'href',
      '/positions'
    )
  })

  it('a buy the price ran away from is said under it, with the way to cancel it', async () => {
    holding(held({ quantity: 65 }))
    ordersAre(orderRow({ order_status: 'open', average_price: 0, orderid: 'A7' }))
    await open()
    await ticks()
    const link = screen.getByRole('link', { name: /Waiting to buy 65 NIFTY 25,900 CE/ })
    expect(link).toHaveTextContent('at 102.55: change or cancel it')
    expect(link.getAttribute('href')).toContain('/orderbook')
    press(button('all'))
    await settle()
    expect(dialog()).toHaveTextContent('A buy on it is still waiting to be filled, and stays.')
  })

  it('a buy of something already held goes in the product it is held in', async () => {
    noQuestions()
    holding(held({ product: 'NRML', quantity: 65 }))
    await open()
    await ticks()
    await tick(1_000)
    expect(screen.getByTestId('quick-buy-bar')).toHaveTextContent(
      'CE NRMLCarry forwardPE MISIntraday'
    )
    press(buy('ce'))
    await tick(QUIET_MS)
    press(buy('pe'))
    await settle()
    expect(place.mock.calls.map((call) => (call[0] as { product: string }).product)).toEqual([
      'NRML',
      'MIS',
    ])
  })

  it('Exit asks, sends once, and its row keeps its place when it has closed', async () => {
    holding(held(), held({ symbol: symbolOf(25_950, 'CE'), quantity: 65 }))
    close.mockResolvedValue({ status: 'success', orderid: 'B1' } as never)
    await open()
    await ticks()
    press(button('all'))
    await settle()
    expect(dialog()).toHaveTextContent('Exit NIFTY 25,900 CE · 17 Nov: sell 130 at market?')
    expect(close).not.toHaveBeenCalled()
    holding(held({ quantity: 0, pnl: 300 }), held({ symbol: symbolOf(25_950, 'CE'), quantity: 65 }))
    const yes = within(dialog()).getByRole('button', { name: 'Exit' })
    press(yes)
    press(yes)
    await settle()
    expect(close).toHaveBeenCalledTimes(1)
    const listed = [...document.querySelectorAll('[data-held]')]
    expect(listed[0]).toBe(row())
    expect(row()).toHaveTextContent('Closed')
    expect(button('all')).toBeNull()
    for (let waited = 0; row() !== null && waited < LINGER_MS + 2_000; waited += 100)
      await tick(100)
    expect(row()).toBeNull()
    // The one below has just moved up: a press that lands now asks, with the switch off too.
    act(() => noQuestions())
    await ticks()
    press(button('all', symbolOf(25_950, 'CE')))
    await settle()
    expect(close).toHaveBeenCalledTimes(1)
    expect(dialog()).toHaveTextContent('Exit NIFTY 25,950 CE · 17 Nov: sell 65 at market?')
    expect(dialog()).toHaveTextContent('changed just before your press')
  })

  it('one bought back while its closed row still stands: an exit pressed right after asks', async () => {
    noQuestions()
    const above = symbolOf(25_950, 'CE')
    holding(held(), held({ symbol: above, quantity: 65 }))
    close.mockResolvedValue({ status: 'success', orderid: 'B1' } as never)
    await open()
    await ticks()
    await tick(1_000)
    holding(held({ quantity: 0, pnl: 300 }), held({ symbol: above, quantity: 65 }))
    press(button('all'))
    await settle()
    await tick(2_000)
    await settle()
    expect(row()).toHaveTextContent('Closed')
    expect(close).toHaveBeenCalledTimes(1)
    await tick(1_000)
    await ticks()
    // Bought again: "Bought at" is said first, and the row, there all along, opens a second later
    // (E51 scrolls the page as it does).
    ordersAre(orderRow())
    const rows = [held({ quantity: 65 }), held({ symbol: above, quantity: 65 })]
    const slow = { status: 'success', data: rows } as never
    positions.mockImplementation(() => new Promise((go) => setTimeout(() => go(slow), 900)))
    press(buy('ce'))
    for (let waited = 0; !button('all') && waited < 6_000; waited += 20) {
      await tick(20)
      act(() => frames.flush())
    }
    press(button('all', above))
    await settle()
    expect(close).toHaveBeenCalledTimes(1)
    expect(dialog()).toHaveTextContent('changed just before your press')
  })

  it('Exit half sells half in whole lots, and the rest can go the moment half is left', async () => {
    noQuestions()
    holding(held())
    half.mockResolvedValue({ status: 'success', orderid: 'B1' })
    await open()
    await ticks()
    expect(button('half')).toHaveTextContent('Exit half 65')
    await tick(1_000)
    press(button('half'))
    press(button('half'))
    press(button('all'))
    await settle()
    press(button('all'))
    await settle()
    expect(half).toHaveBeenCalledTimes(1)
    expect(half.mock.calls[0][0]).toMatchObject({ action: 'SELL', quantity: 65 })
    expect(close).not.toHaveBeenCalled()
    holding(held({ quantity: 65 }))
    await tick(45_000) // the next read of the positions
    await settle()
    await ticks()
    expect(row()).toHaveTextContent('+65LONG')
    expect(button('all')).not.toHaveAttribute('aria-disabled')
    expect(button('half')).toHaveAttribute('aria-disabled', 'true')
    press(button('half'))
    expect(row()).toHaveTextContent('One lot cannot be halved.')
  })

  it('Exit half sells the half its button named, though more was bought under the finger', async () => {
    noQuestions()
    holding(held())
    half.mockResolvedValue({ status: 'success', orderid: 'B1' })
    await open()
    await ticks()
    await tick(38_000)
    await ticks()
    await tick(1_000) // the word of old prices has gone from over the row
    fireEvent.pointerDown(button('half'))
    holding(held({ quantity: 260 }))
    await tick(8_000) // the read of every 45 s
    await ticks()
    expect(button('half')).toHaveTextContent('Exit half 130')
    fireEvent.pointerUp(button('half'))
    fireEvent.click(button('half'))
    await settle()
    expect(half).toHaveBeenCalledTimes(1)
    expect(half.mock.calls[0][0]).toMatchObject({ action: 'SELL', quantity: 65 })
  })

  it('Exit all asks though the switch is off, and leaves shares alone', async () => {
    noQuestions()
    holding(
      held(),
      held({ symbol: symbolOf(25_900, 'PE'), quantity: 65 }),
      held({ symbol: 'INFY', exchange: 'NSE', product: 'CNC', quantity: 10 })
    )
    close.mockResolvedValue({ status: 'success', orderid: 'B1' } as never)
    await open()
    await ticks()
    press(document.querySelector('[data-exit="everything"]') as HTMLElement)
    await settle()
    expect(close).not.toHaveBeenCalled()
    expect(dialog()).toHaveTextContent('Exit all 2 options you hold?')
    expect(dialog()).toHaveTextContent('Sell 130 NIFTY 25,900 CE · 17 Nov (MIS)')
    expect(dialog()).toHaveTextContent('Your 1 other open position stays as it is.')
    press(within(dialog()).getByRole('button', { name: 'Exit all' }))
    await settle()
    expect(close.mock.calls.map((call) => call[0])).toEqual([
      symbolOf(25_900, 'CE'),
      symbolOf(25_900, 'PE'),
    ])
  })

  it('Exit all reads the books as it asks: what was closed elsewhere is not in the question', async () => {
    const put = held({ symbol: symbolOf(25_900, 'PE'), quantity: 65 })
    const far = held({ symbol: symbolOf(25_950, 'CE'), quantity: 65 })
    holding(held(), put, far)
    close.mockResolvedValue({ status: 'success', orderid: 'B1' } as never)
    await open()
    await ticks()
    holding(held(), { ...put, quantity: 0 }, far) // a stop filled, and no word of it came
    press(document.querySelector('[data-exit="everything"]') as HTMLElement)
    await settle()
    await ticks()
    expect(dialog()).toHaveTextContent('Exit all 2 options you hold?')
    expect(dialog()).not.toHaveTextContent('25,900 PE')
    press(within(dialog()).getByRole('button', { name: 'Exit all' }))
    await settle()
    expect(close.mock.calls.map((call) => call[0])).toEqual([held().symbol, far.symbol])
  })
})

describe('a second tap that lands on what lay beneath, with the switch off', () => {
  const exit = () => document.querySelector('[data-exit="all"]') as HTMLElement
  beforeEach(() => {
    noQuestions()
    holding(held())
    close.mockResolvedValue({ status: 'success', orderid: 'B1' } as never)
  })

  it('a question’s Buy tapped twice does not exit the position under it', async () => {
    await open()
    await ticks()
    await tick(1_000)
    await ticks(25_962) // the strike has just changed, so this press asks
    press(buy('ce'))
    await settle()
    await tick(1_000)
    press(within(dialog()).getByRole('button', { name: 'Buy 25,950 CE' }))
    await settle()
    await tick(250)
    press(exit())
    await settle()
    expect(place).toHaveBeenCalledTimes(1)
    expect(close).not.toHaveBeenCalled()
    expect(dialog()).toHaveTextContent('changed just before your press: this is NIFTY 25,900 CE')
  })

  it('an expiry tapped twice does not buy', async () => {
    await open()
    await ticks()
    await tick(1_000)
    fireEvent.click(screen.getByRole('button', { name: /Expiry 17 Nov/ }))
    await settle()
    await tick(1_000)
    press(within(dialog()).getByRole('button', { name: /17 Nov/ }))
    await settle()
    await tick(250)
    press(buy('ce'))
    await settle()
    expect(place).not.toHaveBeenCalled()
    expect(dialog()).toHaveTextContent('Buy NIFTY 25,900 CE · 17 Nov?')
  })

  it('the app’s own menu tapped away twice does not buy or exit', async () => {
    await open()
    await ticks()
    await tick(1_000)
    fireEvent.pointerDown(document.body) // beside the menu, which closes on it
    await tick(350)
    press(buy('pe'))
    await settle()
    expect(place).not.toHaveBeenCalled()
    expect(dialog()).toHaveTextContent('Buy NIFTY 25,900 PE · 17 Nov?')
    press(within(dialog()).getByRole('button', { name: 'Cancel' }))
    await settle()
    await tick(350)
    press(exit())
    await settle()
    expect(close).not.toHaveBeenCalled()
  })

  it('a note put away, or the bar grown lower, does not exit the row it uncovers', async () => {
    place.mockResolvedValue({ status: 'error', message: 'This buy is too large.' } as never)
    await open()
    await ticks()
    await tick(1_000)
    press(buy('ce'))
    await settle()
    await tick(1_000)
    press(screen.getByRole('button', { name: 'Put this away' }))
    await tick(250)
    press(exit())
    await settle()
    expect(close).not.toHaveBeenCalled()
    press(within(dialog()).getByRole('button', { name: 'Keep it' }))
    await settle()
    press(cell('pe:25850'))
    await tick(1_000)
    press(screen.getByRole('button', { name: 'Follow the ATM' })) // the bar gets lower without it
    await tick(250)
    press(exit())
    await settle()
    expect(close).not.toHaveBeenCalled()
    press(within(dialog()).getByRole('button', { name: 'Keep it' }))
    await settle()
    await tick(1_000)
    press(exit()) // well after: his own, and it goes
    await settle()
    expect(close).toHaveBeenCalledTimes(1)
  })
})

describe('review v0.27.0', () => {
  /** A finger down that the page comes to handle `late` ms after it touched the glass. */
  function pressLate(target: HTMLElement, late: number) {
    const down = createEvent.pointerDown(target)
    Object.defineProperty(down, 'timeStamp', { value: Date.now() - late })
    fireEvent(target, down)
    fireEvent.pointerUp(target)
    fireEvent.click(target)
  }

  it('on a slow phone, a strike that rolled in after the finger touched is asked about, not bought', async () => {
    noQuestions()
    await open()
    await ticks()
    await tick(1_000)
    expect(buy('ce')).toHaveTextContent('Buy 25,900 CE')
    // The finger touches "25,900 CE"; the busy page draws the roll to 25,950 before it handles
    // the touch, 0.45 s after the roll and 0.6 s after the touch.
    await ticks(25_962)
    await tick(JUST_MOVED_MS + 50)
    pressLate(buy('ce'), 600)
    await settle()
    expect(place).not.toHaveBeenCalled()
    expect(dialog()).toHaveTextContent('changed just before your press')
  })

  it('a strike that rolled well before the touch itself is bought on one press, as before', async () => {
    noQuestions()
    await open()
    await ticks()
    await tick(1_000)
    await ticks(25_962)
    await tick(JUST_MOVED_MS + 250)
    pressLate(buy('ce'), 200)
    await settle()
    expect(place).toHaveBeenCalledTimes(1)
    expect(strikeSent()).toBe(symbolOf(25_950, 'CE'))
  })

  it('"Analyze mode only" offers no Exit half in Live, only the app’s own Exit', async () => {
    changeSettings({ reach: 'analyze' })
    holding(held())
    half.mockResolvedValue({ status: 'success', orderid: 'B1' })
    close.mockResolvedValue({ status: 'success', orderid: 'B2' } as never)
    await open()
    await ticks()
    await tick(1_000)
    expect(document.querySelector('[data-exit="half"]')).toBeNull()
    press(document.querySelector('[data-exit="all"]') as HTMLElement)
    await settle()
    press(within(dialog()).getByRole('button', { name: 'Exit' }))
    await settle()
    expect(half).not.toHaveBeenCalled()
    expect(close).toHaveBeenCalledTimes(1)
  })

  it('offers Exit half in Live once the screen may buy in Live, and in Analyze mode either way', async () => {
    holding(held())
    await open()
    await ticks()
    expect(document.querySelector('[data-exit="half"]')).not.toBeNull()
    cleanup()
    changeSettings({ reach: 'analyze' })
    serverAnalyzes = true
    useThemeStore.getState().setAppMode('analyzer')
    await open()
    await ticks()
    expect(document.querySelector('[data-exit="half"]')).not.toBeNull()
  })

  it('an exit asked about while a buy of the same contract has no answer says the buy may still fill', async () => {
    holding(held({ quantity: 65 }))
    place.mockReturnValue(new Promise(() => {}) as never)
    await open()
    await ticks()
    await tick(1_000)
    press(buy('ce'))
    await settle()
    press(within(dialog()).getByRole('button', { name: 'Buy 25,900 CE' }))
    await settle()
    await tick(ANSWER_MS + 100)
    await ticks()
    expect(news()).toHaveTextContent('Not sure if it was placed')
    await tick(1_500)
    await ticks()
    press(document.querySelector('[data-exit="all"]') as HTMLElement)
    await settle()
    expect(dialog()).toHaveTextContent(
      'A buy of this contract may still be placed or filled. This exit closes only what is held now.'
    )
  })

  it('says nothing of a buy when none is on its way', async () => {
    holding(held({ quantity: 65 }))
    await open()
    await ticks()
    await tick(1_000)
    press(document.querySelector('[data-exit="all"]') as HTMLElement)
    await settle()
    expect(dialog()).not.toHaveTextContent('A buy of this contract')
  })

  it('a buy checked as Analyze that an older server took Live is shown where it is, not lost', async () => {
    changeSettings({ reach: 'analyze' })
    serverAnalyzes = true
    useThemeStore.getState().setAppMode('analyzer')
    noQuestions()
    place.mockResolvedValue({ status: 'success', orderid: 'L9' } as never) // Live's answer: no mode
    await open()
    await ticks()
    await tick(1_000)
    press(buy('ce'))
    await settle()
    expect(place).toHaveBeenCalledTimes(1)
    // The request named the mode it was decided in: a server that checks it sends nothing.
    expect(place.mock.calls[0][0]).toMatchObject({ expected_mode: 'analyze' })
    expect(screen.getByTestId('quick-mode')).toHaveTextContent(/live/i)
    expect(news()).toHaveTextContent('Buy sent')
  })
})
