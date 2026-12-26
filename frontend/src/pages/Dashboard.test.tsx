/**
 * The D home, wired to the data the page loads: the funds summary
 * (/auth/dashboard-data), the position book that lets the P&L move tick by
 * tick between reads, and the master contract state. These pin where every
 * figure comes from, when the broker is read again, and the ways it can fail.
 */
import { act } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))

const getPositions = vi.fn()
vi.mock('@/api/trading', () => ({
  tradingApi: {
    getMultiQuotes: vi.fn().mockResolvedValue({ status: 'success', results: [] }),
    getHoldings: vi.fn().mockResolvedValue({ status: 'success', data: { holdings: [] } }),
    getPositions: (...args: unknown[]) => getPositions(...args),
  },
}))

/** The app-wide Socket.IO connection, reduced to what the order-event hook uses. */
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
    listeners: (event: string) => handlers.get(event)?.size ?? 0,
  }
})
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket }),
}))

let marketOpen = false
/** One object, as the real hook keeps its answers stable between renders. */
const calendar = {
  isMarketOpen: () => marketOpen,
  isAnyMarketOpen: () => marketOpen,
  isLoading: false,
  error: null,
}
/** Whether each mount reads the calendar first (loading, then read), as the real hook does. */
let calendarLoads = false
vi.mock('@/hooks/useMarketStatus', async () => {
  const { useEffect, useState } = await import('react')
  return {
    useMarketStatus: () => {
      const [isLoading, setLoading] = useState(calendarLoads)
      useEffect(() => setLoading(false), [])
      return isLoading ? { ...calendar, isLoading } : calendar
    },
  }
})
const portfolio = vi.hoisted(() => ({ calls: 0 }))
// SUDARSHAN N12.4: the P&L card's day line reads the journal's record; none is kept here.
vi.mock('@/sudarshan/journal/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/journal/api')>()),
  journalCall: vi.fn(async () => ({ enabled: false, data: null, message: 'off' })),
}))
vi.mock('@/sudarshan/portfolio/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/portfolio/api')>()),
  portfolioCall: async () => {
    portfolio.calls += 1
    return {
      enabled: true,
      data: {
        read_at: Date.now(),
        today: 20261104,
        entries: [
          {
            tab: { id: 1, name: 'Upstox', system: true, pinned: false, archived: false },
            live: null,
            upstox: { state: 'ok', read_at: Date.now(), note: null, holdings: [] },
          },
        ],
      },
    }
  },
}))
const portfolioCalls = () => portfolio.calls

import { useAuthStore } from '@/stores/authStore'
import { useThemeStore } from '@/stores/themeStore'
import { FUNDS_CLOSED, NOT_FROM_SANDBOX, NOT_FROM_UPSTOX } from '@/sudarshan/dashboard/fundsWords'
import { RESYNC_MS } from '@/sudarshan/dashboard/live'
import { setPortfolioCard } from '@/sudarshan/dashboard/portfolioCard'
import { NO_ANSWER, NOT_ANSWERING, TOO_MANY } from '@/sudarshan/plainWords'
import { serverFacts } from '@/test/dayFacts'
import { feed } from '@/test/marketDataHarness'
import { render, screen, userEvent, waitFor } from '@/test/test-utils'
import Dashboard from './Dashboard'

const FUNDS = {
  availablecash: '48320.50',
  collateral: '0.00',
  m2munrealized: '650.75',
  m2mrealized: '1800.00',
  utiliseddebits: '12400.00',
}

const CALL = 'NIFTY28OCT2525900CE'
const BOOK = [
  {
    symbol: CALL,
    exchange: 'NFO',
    product: 'NRML',
    quantity: 65,
    average_price: 120,
    ltp: 130,
    pnl: 650.75,
    pnlpercent: 8.34,
  },
]

type Answer = { status: number; body: unknown }

/** How long the funds call takes to answer, in fake-clock milliseconds. */
let latency = 0
/** What the master contract's state answers: ready unless a test says otherwise. */
let contractStatus = 'success'

/** Every request in the order it was made: the funds, the book and the contract state. */
function server(...answers: Answer[]) {
  const calls: string[] = []
  let next = 0
  getPositions.mockImplementation(async () => {
    calls.push('positionbook')
    return { status: 'success', data: BOOK }
  })
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      calls.push(url)
      if (url === '/auth/dashboard-data') {
        const funds = answers[Math.min(next, answers.length - 1)]
        next += 1
        if (latency > 0) await new Promise((resolve) => setTimeout(resolve, latency))
        return { ok: funds.status === 200, status: funds.status, json: async () => funds.body }
      }
      if (url === '/api/master-contract/status') {
        return {
          ok: true,
          status: 200,
          json: async () => ({ status: contractStatus, total_symbols: 118432 }),
        }
      }
      if (url === '/sudarshan/session/today') {
        return {
          ok: true,
          status: 200,
          json: async () => ({ status: 'success', data: serverFacts('2026-11-17') }),
        }
      }
      return { ok: false, status: 404, json: async () => ({}) }
    })
  )
  return calls
}

const OK = { status: 200, body: { status: 'success', data: FUNDS } }
const reads = (calls: string[]) => calls.filter((url) => url === '/auth/dashboard-data').length

/** Run whatever is due on the fake clock, and the promises it settles. */
async function pass(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

/** Tue 17 Nov 2026, 11:00 in India: hours from midnight on either side. */
const MID_SESSION = Date.UTC(2026, 10, 17, 5, 30)

/**
 * The fake clock every timed test here runs on, set to a moment the test names. A bare
 * `vi.useFakeTimers()` starts on the real time, and the page reads the date in India from it: a
 * calendar read on one day says nothing about the next (`useMarketOpen`), so "every market is
 * shut" stops holding the 45 second read once the fake clock passes midnight. Started from the
 * real time, these tests counted one read too many on a run in the 90 seconds before 00:00 IST.
 */
function fakeClock(at: number = MID_SESSION) {
  vi.useFakeTimers({ now: at })
}

beforeEach(() => {
  marketOpen = false
  latency = 0
  contractStatus = 'success'
  feed.reset()
  getPositions.mockReset()
  useAuthStore.setState({ apiKey: 'key' })
})

afterEach(() => {
  vi.useRealTimers()
  calendarLoads = false
  vi.unstubAllGlobals()
  useAuthStore.setState({ apiKey: null })
})

describe('Dashboard', () => {
  it("shows today's P&L, the funds and the master contract state from the server", async () => {
    server(OK)
    render(<Dashboard />)

    expect(await screen.findByTestId('pnl-total')).toHaveTextContent('+₹2,450.75')
    expect(screen.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeInTheDocument()
    expect(screen.getByText('₹48,320.50')).toBeInTheDocument()
    // SUDARSHAN D2: the status row; a ready master contract needs no chip there.
    expect(await screen.findByTestId('status-row')).toHaveAttribute('data-ready', 'true')
    expect(screen.queryByRole('link', { name: /master contract/i })).toBeNull()
    expect(screen.getByRole('region', { name: 'Indices' })).toBeInTheDocument()
  })

  it('says the pre-open under the index tiles from 09:00 to 09:15, as the status row does (v0.25.0)', async () => {
    fakeClock(Date.UTC(2026, 10, 17, 3, 35)) // 09:05 in India, Tue 17 Nov
    server(OK)
    render(<Dashboard />)
    await pass(0)
    await pass(1000)
    expect(screen.getByTestId('pnl-total')).toBeVisible()
    expect(screen.getByTestId('status-row')).toHaveTextContent('Pre-open · opens 09:15')
    const indices = screen.getByRole('region', { name: 'Indices' })
    expect(indices.querySelector('[data-feed]')).toHaveTextContent('Pre-open · opens 09:15')
    // Phone review L3: the P&L card holds an option, and F&O has no pre-open.
    const pnl = screen.getByRole('region', { name: "Today's P&L" })
    expect(pnl.querySelector('[data-feed]')).toHaveTextContent('Market closed')
    expect(pnl).not.toHaveTextContent('Pre-open')
  })

  it('puts the Screener, Shortcuts and System in place of Quick Access, the contract under System (D7)', async () => {
    server(OK)
    const user = userEvent.setup()
    render(<Dashboard />)
    await screen.findByTestId('pnl-total')
    expect(screen.queryByRole('heading', { name: 'Quick Access' })).toBeNull()
    expect(screen.getByRole('link', { name: 'Chart' })).toHaveAttribute('href', '/chart')
    await user.click(screen.getByRole('button', { name: 'System' }))
    expect(
      await screen.findByRole('link', { name: /Master contract\s*Ready · 1,18,432 symbols/ })
    ).toHaveAttribute('href', '/master-contract')
    expect(screen.queryByRole('link', { name: /Documentation/ })).toBeNull()
  })

  it('shows the master contract in the status row while it downloads (M3.2)', async () => {
    contractStatus = 'downloading'
    server(OK)
    render(<Dashboard />)
    expect(
      await screen.findByRole('link', { name: 'Downloading master contract' })
    ).toHaveAttribute('href', '/master-contract')
  })

  it('shows the Portfolio card only when its switch is on, beside the Holdings card (M3.11)', async () => {
    server(OK)
    const { unmount } = render(<Dashboard />)
    await screen.findByTestId('pnl-total')
    expect(screen.queryByRole('region', { name: 'Portfolio' })).toBeNull()
    expect(portfolioCalls()).toBe(0) // off: nothing is read
    unmount()

    setPortfolioCard(true)
    render(<Dashboard />)
    await screen.findByTestId('pnl-total')
    expect(await screen.findByRole('region', { name: 'Portfolio' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /See all/ })).toHaveAttribute('href', '/portfolio')
    setPortfolioCard(false)
  })

  it('reads the position book before the funds, then moves the P&L with each tick', async () => {
    const calls = server(OK)
    render(<Dashboard />)

    // v0.26.0: the row opens the position's own sheet (Dashboard.position.test.tsx).
    expect(
      await screen.findByRole('button', { name: /NIFTY 25,900 CE,\s*28 Oct · \+65 · NRML,\s*Buy/ })
    ).toBeVisible()
    const book = calls.indexOf('positionbook')
    expect(book).toBeGreaterThanOrEqual(0)
    expect(book).toBeLessThan(calls.indexOf('/auth/dashboard-data'))
    expect(getPositions).toHaveBeenCalledWith('key')

    // The P&L card subscribes in an effect, which can run after the text above
    // is on the page: a tick pushed before it reaches no one. Wait for it.
    await waitFor(() => expect(feed.live()).toContain(`NFO:${CALL}:LTP`))
    act(() => feed.push(CALL, 'NFO', { ltp: 134 }))
    expect(screen.getByTestId('pnl-total')).toHaveTextContent('+₹2,710.75')
  })

  it('reads the broker again every 45 seconds while a market is open, never while all are shut', async () => {
    fakeClock()
    const calls = server(OK)
    render(<Dashboard />)
    await pass(0)
    expect(reads(calls)).toBe(1)

    await pass(RESYNC_MS * 2)
    expect(reads(calls)).toBe(1)

    marketOpen = true
    await pass(RESYNC_MS)
    expect(reads(calls)).toBe(2)
    expect(calls.filter((url) => url === 'positionbook')).toHaveLength(2)
  })

  it("across midnight in India: one read while yesterday's calendar says nothing, none once today's says shut", async () => {
    // Sat 14 Nov 2026, 23:58:54 IST, where the test above, on the real clock, once counted a
    // second read. That read is the rule, not a fault: shut was said by yesterday's calendar.
    calendarLoads = true
    fakeClock(Date.UTC(2026, 10, 14, 18, 28, 54))
    const calls = server(OK)
    render(<Dashboard />)
    await pass(0)
    expect(reads(calls)).toBe(1)

    await pass(RESYNC_MS) // 23:59:39, every market shut: held
    expect(reads(calls)).toBe(1)
    await pass(RESYNC_MS) // 00:00:24, shut not known for the new day: read
    expect(reads(calls)).toBe(2)
    await pass(30_000) // 00:00:54, the page's once a minute look at the date: the calendar is read again
    await pass(RESYNC_MS * 2) // 00:02:24, shut is known for the new day: held again
    expect(reads(calls)).toBe(2)
  })

  it('reads the broker again when it reports a fill, a rejection or a square-off', async () => {
    fakeClock()
    const calls = server(OK)
    render(<Dashboard />)
    await pass(0)
    expect(reads(calls)).toBe(1)
    // Three listeners: the P&L's, the holdings card's (which answers only an update that can
    // change the holdings), and the day line's (N12.4: it reads the journal's record again a
    // few seconds after a fill, never the broker).
    expect(socket.listeners('order_update')).toBe(3)

    act(() => socket.fire('order_update', { orderid: '251020000598204', status: 'complete' }))
    await pass(600)
    expect(reads(calls)).toBe(2)
    expect(calls.filter((url) => url === 'positionbook')).toHaveLength(2)
  })

  it('answers a burst of order updates with one read, and one more once the broker has caught up', async () => {
    fakeClock()
    latency = 300
    const calls = server(OK)
    render(<Dashboard />)
    await pass(400)
    expect(reads(calls)).toBe(1)

    // One order passing through four states inside a second.
    for (const status of ['open pending', 'open', 'trigger pending', 'complete']) {
      act(() => socket.fire('order_update', { status }))
      await pass(100)
    }
    await pass(2000)
    // One read for the burst, not one per update...
    expect(reads(calls)).toBe(2)
    // ...and one more when Upstox's books have caught up with its push.
    await pass(2000)
    expect(reads(calls)).toBe(3)
    await pass(30_000)
    expect(reads(calls)).toBe(3)
  })

  it('reads nothing while the page is hidden, and once when it is seen again', async () => {
    fakeClock()
    marketOpen = true
    const calls = server(OK)
    render(<Dashboard />)
    await pass(0)
    expect(reads(calls)).toBe(1)

    Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true })
    document.dispatchEvent(new Event('visibilitychange'))
    act(() => socket.fire('order_update', { orderid: '1', order_status: 'complete' }))
    await pass(RESYNC_MS)
    expect(reads(calls)).toBe(1)

    Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true })
    document.dispatchEvent(new Event('visibilitychange'))
    await pass(0)
    expect(reads(calls)).toBe(2)
  })

  it('keeps the last figures and says so when a later read fails', async () => {
    fakeClock()
    marketOpen = true
    server(OK, { status: 200, body: { status: 'error', message: 'Failed to get funds' } })
    render(<Dashboard />)
    await pass(0)
    expect(screen.getByTestId('pnl-total')).toHaveTextContent('+₹2,450.75')

    await pass(RESYNC_MS)
    expect(screen.getByTestId('pnl-total')).toHaveTextContent('+₹2,450.75')
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByRole('status')).toHaveTextContent('Could not read the broker · last read')
  })

  it('answers an expired broker session with Reconnect in place of the prices, not with login (D3)', async () => {
    server({ status: 401, body: { status: 'error', code: 'BROKER_SESSION_EXPIRED' } })
    render(<Dashboard />)

    expect(await screen.findByRole('link', { name: 'Reconnect' })).toHaveAttribute(
      'href',
      '/broker'
    )
    expect(screen.getByRole('link', { name: 'Upstox login needed' })).toHaveAttribute(
      'href',
      '/broker'
    )
    // No dead end: the page and its title stay; only the prices and the P&L give way.
    expect(screen.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible()
    expect(screen.queryByTestId('pnl-total')).toBeNull()
    expect(screen.queryByRole('region', { name: 'Indices' })).toBeNull()
    expect(screen.getByRole('heading', { name: 'Shortcuts' })).toBeVisible()
  })

  it('says what failed and offers to try again when the funds cannot be loaded', async () => {
    const calls = server({ status: 200, body: { status: 'error', message: 'Failed to get funds' } })
    const user = userEvent.setup()
    render(<Dashboard />)

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Funds and P&L could not be loaded')
    expect(alert).toHaveTextContent(NOT_FROM_UPSTOX)
    expect(alert).not.toHaveTextContent(/Failed/) // the server's own text stays in its log

    const before = reads(calls)
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(reads(calls)).toBe(before + 1))
  })

  it.each([
    [
      'a fault of the server',
      500,
      { status: 'error', message: "'NoneType' object" },
      NOT_FROM_UPSTOX,
    ],
    ['the pace of the broker', 429, { status: 'error', message: 'busy' }, TOO_MANY],
    ["the web server's page, in place of figures", 502, new SyntaxError('<html>'), NOT_ANSWERING],
    ['no answer at all', 0, new TypeError('Failed to fetch'), NO_ANSWER],
  ])('says it in words a trader can act on: %s (M3.1)', async (_what, status, body, words) => {
    server(OK)
    const answered = vi.mocked(fetch).getMockImplementation() as typeof fetch
    vi.mocked(fetch).mockImplementation(async (url, init) => {
      if (url !== '/auth/dashboard-data') return answered(url, init)
      if (body instanceof TypeError) throw body
      const json = async () => {
        if (body instanceof SyntaxError) throw body
        return body
      }
      return { ok: false, status, json } as Response
    })
    render(<Dashboard />)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(words)
    expect(alert).not.toHaveTextContent(/NoneType|busy|html|Failed|margin/)
    expect(screen.getByRole('button', { name: 'Try again' })).toBeVisible()
  })

  it('says the closed hours of Upstox in place of every figure, those read before too (M3.1)', async () => {
    fakeClock()
    marketOpen = true
    const zeros = Object.fromEntries(Object.keys(FUNDS).map((name) => [name, '0.00']))
    server(OK, {
      status: 200,
      body: { status: 'success', data: { ...zeros, service_closed: true } },
    })
    render(<Dashboard />)
    await pass(0)
    expect(screen.getByTestId('pnl-total')).toHaveTextContent('+₹2,450.75')

    await pass(RESYNC_MS)
    expect(screen.getByRole('alert')).toHaveTextContent(FUNDS_CLOSED)
    expect(screen.queryByTestId('pnl-total')).toBeNull()
    expect(screen.queryByText('Funds available')).toBeNull()
    expect(document.body).not.toHaveTextContent('₹0.00')
  })

  it.each([
    'availablecash',
    'm2mrealized',
    'm2munrealized',
    'utiliseddebits',
  ])('draws no ₹0.00 for a figure the answer lacks: %s (M3.1)', async (missing) => {
    server({
      status: 200,
      body: { status: 'success', data: { ...FUNDS, [missing]: undefined } },
    })
    render(<Dashboard />)
    expect(await screen.findByRole('alert')).toHaveTextContent(NOT_FROM_UPSTOX)
    expect(document.body).not.toHaveTextContent('₹0.00')
  })

  it('names the Sandbox, not Upstox, while the app is in Analyze (M3.1)', async () => {
    useThemeStore.setState({ appMode: 'analyzer' })
    server({ status: 500, body: { status: 'error', message: 'Failed to get funds' } })
    render(<Dashboard />)
    expect(await screen.findByRole('alert')).toHaveTextContent(NOT_FROM_SANDBOX)
    useThemeStore.setState({ appMode: 'live' })
  })
})

describe('Dashboard access to prices', () => {
  afterEach(() => {
    useAuthStore.setState({ sessionChecked: false, brokerSessionExpired: false })
  })

  it('still checking: a quiet line, never the API key message', async () => {
    server(OK)
    useAuthStore.setState({ apiKey: null, sessionChecked: false })
    render(<Dashboard />)
    expect(await screen.findByText('Checking your login')).toBeInTheDocument()
    expect(screen.queryByText(/API key/)).toBeNull()
  })

  it('Upstox not logged in today: Reconnect in place of the prices, the rest of the page kept', async () => {
    const calls = server(OK)
    useAuthStore.setState({ apiKey: 'key', sessionChecked: true, brokerSessionExpired: true })
    render(<Dashboard />)
    expect(await screen.findByRole('link', { name: 'Reconnect' })).toHaveAttribute(
      'href',
      '/broker'
    )
    expect(screen.queryByText(/API key/)).toBeNull()
    expect(screen.queryByTestId('pnl-total')).toBeNull()
    expect(screen.getByTestId('status-row')).toBeVisible()
    expect(calls).not.toContain('positionbook') // no key to read the book with
  })

  it('logged in again elsewhere: the prices and the P&L come back by themselves', async () => {
    server(OK)
    useAuthStore.setState({ apiKey: null, sessionChecked: true, brokerSessionExpired: true })
    render(<Dashboard />)
    expect(await screen.findByRole('link', { name: 'Reconnect' })).toBeVisible()

    act(() => useAuthStore.setState({ apiKey: 'key', brokerSessionExpired: false }))
    expect(await screen.findByTestId('pnl-total')).toHaveTextContent('+₹2,450.75')
    expect(screen.queryByRole('link', { name: 'Reconnect' })).toBeNull()
  })

  it('no API key: a card to make one in place of the prices', async () => {
    server(OK)
    useAuthStore.setState({ apiKey: null, sessionChecked: true, brokerSessionExpired: false })
    render(<Dashboard />)
    expect(await screen.findByRole('link', { name: 'Create an API key' })).toHaveAttribute(
      'href',
      '/apikey'
    )
    expect(screen.getByRole('link', { name: 'No API key' })).toHaveAttribute('href', '/apikey')
  })

  it('ready: no notice', async () => {
    server(OK)
    useAuthStore.setState({ apiKey: 'key', sessionChecked: true, brokerSessionExpired: false })
    render(<Dashboard />)
    expect(await screen.findByTestId('pnl-total')).toBeInTheDocument()
    expect(document.querySelector('[data-access]')).toBeNull()
  })
})
