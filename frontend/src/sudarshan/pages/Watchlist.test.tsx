/**
 * The phone watchlist, end to end in jsdom. The lists API is an in-memory
 * stand-in for blueprints/watchlist.py, the market-data manager is the shared
 * test harness (so subscriptions are real, and a line is emptied once nothing
 * subscribes to it, as the manager does), frames run by hand, and the order
 * ticket is a stub that shows what it was opened with. The query client is the
 * app's own (`createQueryClient`), so cache ages are the ones the owner gets.
 * What is pinned is what the owner sees and what the page asks of the server.
 */
import { QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Profiler } from 'react'
import {
  type InitialEntry,
  MemoryRouter,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useParams,
} from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))

interface Item {
  id: number
  symbol: string
  exchange: string
  position: number
}
interface List {
  id: number
  name: string
  position: number
  items: Item[]
}

const server = vi.hoisted(() => {
  const state = {
    lists: [] as List[],
    nextId: 1000,
    /**
     * While set, a move is taken but not answered until the test resolves it. A gate the test
     * opens, not a delay: on a busy machine a timer can run out before the next tap is in.
     */
    reorderGate: null as Promise<void> | null,
  }
  /** What the server did, in order. */
  const log: string[] = []
  const copy = <T,>(value: T): T => JSON.parse(JSON.stringify(value))
  const refuse = (message: string) =>
    Object.assign(new Error(message), { response: { data: { message } } })
  const find = (id: number) => {
    const list = state.lists.find((each) => each.id === id)
    if (!list) throw refuse('List not found')
    return list
  }
  const api = {
    list: vi.fn(async () => copy(state.lists)),
    create: vi.fn(async (name: string) => {
      if (state.lists.some((list) => list.name === name)) {
        throw refuse(`A list named "${name}" already exists`)
      }
      const list = { id: state.nextId++, name, position: state.lists.length, items: [] }
      state.lists.push(list)
      return copy(list)
    }),
    rename: vi.fn(async (id: number, name: string) => {
      find(id).name = name
    }),
    remove: vi.fn(async (id: number) => {
      state.lists = state.lists.filter((list) => list.id !== id)
    }),
    clear: vi.fn(),
    addItem: vi.fn(async (id: number, symbol: string, exchange: string) => {
      const list = find(id)
      const item = { id: state.nextId++, symbol, exchange, position: list.items.length }
      list.items.push(item)
      return copy(item)
    }),
    removeItem: vi.fn(async (id: number, itemId: number) => {
      log.push(`remove ${itemId}`)
      const list = find(id)
      list.items = list.items.filter((item) => item.id !== itemId)
    }),
    reorderItems: vi.fn(async (id: number, order: number[]) => {
      log.push(`reorder ${order.join(',')} sent`)
      if (state.reorderGate) await state.reorderGate
      const list = find(id)
      list.items = order
        .map((itemId) => list.items.find((item) => item.id === itemId))
        .filter((item): item is Item => item !== undefined)
        .map((item, position) => ({ ...item, position }))
      log.push(`reorder ${order.join(',')} saved`)
    }),
  }
  return { state, api, log, refuse }
})

vi.mock('@/api/watchlist', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/watchlist')>()),
  watchlistApi: server.api,
}))

const calendar = vi.hoisted(() => {
  const state = { open: true }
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

// SUDARSHAN M10.2: the market alert form the sheet's Set alert opens, and its toast.
const alerting = vi.hoisted(() => ({
  create: vi.fn(),
  prefs: vi.fn(async () => ({ telegram: true, app: true })),
  toasts: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))
vi.mock('@/api/marketAlerts', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/marketAlerts')>()),
  marketAlertsApi: { create: alerting.create, prefs: alerting.prefs },
}))
vi.mock('@/utils/toast', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/utils/toast')>()),
  toast: alerting.toasts,
}))

const remote = vi.hoisted(() => ({
  getMultiQuotes: vi.fn(),
  searchSymbols: vi.fn(),
  contractOf: vi.fn(),
  getUnderlyings: vi.fn(),
  getPositions: vi.fn(),
}))
vi.mock('@/api/trading', () => ({
  tradingApi: {
    getMultiQuotes: (...args: unknown[]) => remote.getMultiQuotes(...args),
    getPositions: (...args: unknown[]) => remote.getPositions(...args),
  },
}))
vi.mock('@/sudarshan/watchlist/api', () => ({
  searchSymbols: (...args: unknown[]) => remote.searchSymbols(...args),
  contractOf: (...args: unknown[]) => remote.contractOf(...args),
}))
vi.mock('@/api/oi-profile', () => ({
  oiProfileApi: { getUnderlyings: (...args: unknown[]) => remote.getUnderlyings(...args) },
}))

// The real ticket streams its own quote and posts orders; what matters here is
// that the sheet opens it, for the right instrument, side, contract and product.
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
              'Cancel order'
            ),
            createElement(
              'button',
              {
                type: 'button',
                onClick: () => (props.onSuccess as ((id: string) => void) | undefined)?.('P1'),
              },
              'Order placed'
            ),
            createElement(
              'button',
              {
                type: 'button',
                onClick: () =>
                  (props.onError as ((m: string, o?: string) => void) | undefined)?.(
                    'No funds',
                    'refused'
                  ),
              },
              'Order refused'
            )
          )
        : null,
  }
})

// The list tabs render with the page and not with its live part: how often
// they render is how often the page around the list does.
const shell = vi.hoisted(() => ({ renders: 0 }))
vi.mock('@/sudarshan/watchlist/ListTabs', async (importOriginal) => {
  const real = await importOriginal<typeof import('@/sudarshan/watchlist/ListTabs')>()
  return {
    ...real,
    ListTabs: (props: Parameters<typeof real.ListTabs>[0]) => {
      shell.renders += 1
      return real.ListTabs(props)
    },
  }
})

import { createQueryClient } from '@/app/providers'
import { useAuthStore } from '@/stores/authStore'
import { STALE_MS } from '@/sudarshan/dashboard/live'
import { sessionBases } from '@/sudarshan/live/sessionBase'
import { STORAGE_KEY as PRODUCT_KEY } from '@/sudarshan/ticket/productPref'
import { LISTS_FULL } from '@/sudarshan/watchlist/ListTabs'
import { OPEN_GUARD } from '@/sudarshan/watchlist/openGuard'
import { LIFT_MS } from '@/sudarshan/watchlist/useDragArrange'
import { fakeClock, frames } from '@/test/frames'
import { feed } from '@/test/marketDataHarness'
import Watchlist, { LIST_FULL, OPEN_LIST_KEY } from './Watchlist'

// Each test here is a whole flow in jsdom (a sheet, a search, a ticket, a list
// of 250 rows); on a busy machine one can pass five seconds with nothing wrong.
vi.setConfig({ testTimeout: 15_000 })

const MINUS = '−'

const MAIN: List = {
  id: 1,
  name: 'Main',
  position: 0,
  items: [
    { id: 11, symbol: 'SBIN', exchange: 'NSE', position: 0 },
    { id: 12, symbol: 'NIFTY', exchange: 'NSE_INDEX', position: 1 },
  ],
}
// The contracts here expire far ahead: one whose day has passed reads as expired, unread (M8.2 TD1).
const OPTIONS: List = {
  id: 2,
  name: 'Options',
  position: 1,
  items: [{ id: 21, symbol: 'NIFTY28OCT3625000CE', exchange: 'NFO', position: 0 }],
}

/** Last price and previous close, as the snapshot reads them. */
const QUOTES: Record<string, [number, number]> = {
  'NSE:SBIN': [812.4, 800],
  'NSE_INDEX:NIFTY': [25874.3, 25714.85],
  'NFO:NIFTY28OCT3625000CE': [125.4, 112.95],
  'NSE:HDFCBANK': [1640, 1650],
  'NSE:ICICIBANK': [1420, 1410],
  'NSE:INFY': [1500, 1490],
  'CDS:USDINR28OCT36FUT': [83.2525, 83.1],
}

function answer(_apiKey: string, symbols: Array<{ symbol: string; exchange: string }>) {
  return Promise.resolve({
    status: 'success',
    results: symbols.map(({ symbol, exchange }) => {
      const [ltp, prev_close] = QUOTES[`${exchange}:${symbol}`] ?? [0, 0]
      return {
        symbol,
        exchange,
        data: { ltp, prev_close, open: 0, high: 0, low: 0, volume: 0, oi: 0, bid: 0, ask: 0 },
      }
    }),
  })
}

/** Where the router is: path and query. */
function Where() {
  const location = useLocation()
  return <p data-testid="where">{`${location.pathname}${location.search}`}</p>
}

/** The phone's Back, as the router has it. */
const history = { go: (_delta: number) => {} }
function Nav() {
  const navigate = useNavigate()
  history.go = (delta) => navigate(delta)
  return null
}

function ChartProbe() {
  const { exchange, symbol } = useParams()
  return <p>{`Chart of ${symbol} on ${exchange}`}</p>
}

/** Commits of the page's tree, from React's own profiler. */
let commits = 0

function renderPage(entries: InitialEntry[] = ['/watchlist']) {
  const client = createQueryClient()
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={entries} initialIndex={entries.length - 1}>
        <Nav />
        <Profiler
          id="page"
          onRender={() => {
            commits += 1
          }}
        >
          <Routes>
            <Route path="/watchlist" element={<Watchlist />} />
            <Route path="/dashboard" element={<p>Dashboard page</p>} />
            <Route path="/chart/:exchange/:symbol" element={<ChartProbe />} />
            <Route path="*" element={null} />
          </Routes>
        </Profiler>
        <Where />
      </MemoryRouter>
    </QueryClientProvider>
  )
}

/** Run one animation frame. */
function frame() {
  act(() => frames.flush())
}

/** Let promises settle inside React's act, and draw what they brought. */
async function settle() {
  await act(async () => {
    for (let i = 0; i < 10; i += 1) await Promise.resolve()
  })
  frame()
}

/** Move the fake clock on, running every timer due on the way, then draw. */
async function pass(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
  frame()
}

/** One tick, drawn on the next frame. */
function tick(
  symbol: string,
  exchange: string,
  data: Record<string, unknown>,
  source: 'websocket' | 'rest' = 'websocket'
) {
  act(() => {
    feed.push(symbol, exchange, data, source)
    frames.flush()
  })
}

function back() {
  act(() => history.go(-1))
}

const row = (name: RegExp) => screen.getByRole('button', { name })
const arrow = (name: RegExp) => row(name).querySelector('[data-tick]')
const statusLine = (container: HTMLElement) => container.querySelector('[data-feed]')
const where = () => screen.getByTestId('where')
const socketDown = () =>
  act(() =>
    feed.setState({ connectionState: 'disconnected', isConnected: false, isAuthenticated: false })
  )

function setVisibility(state: 'visible' | 'hidden') {
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => state })
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'))
  })
}

async function openMenu(user: ReturnType<typeof userEvent.setup>, item: string) {
  await user.click(screen.getByRole('button', { name: 'List options' }))
  await user.click(await screen.findByRole('menuitem', { name: item }))
}

/** The sheet of a row, opened by a tap. */
async function openSheet(user: ReturnType<typeof userEvent.setup>, name: RegExp, title: string) {
  await user.click(await screen.findByRole('button', { name }))
  return screen.getByRole('dialog', { name: title })
}

const DEPTH = {
  buy: [
    { price: 812.45, quantity: 1200 },
    { price: 812.4, quantity: 300 },
  ],
  sell: [{ price: 812.55, quantity: 45000 }],
}

beforeEach(() => {
  feed.reset()
  frames.install()
  commits = 0
  shell.renders = 0
  localStorage.clear()
  sessionBases.reset() // v0.26.0: the previous closes a test's ticks gave are its own
  server.state.lists = JSON.parse(JSON.stringify([MAIN, OPTIONS]))
  server.state.nextId = 1000
  server.state.reorderGate = null
  server.log.length = 0
  for (const fn of Object.values(server.api)) fn.mockClear()
  calendar.state.open = true
  remote.getMultiQuotes.mockReset()
  remote.getMultiQuotes.mockImplementation(answer)
  remote.searchSymbols.mockReset()
  remote.contractOf.mockReset()
  remote.contractOf.mockResolvedValue({ lotSize: 750, tickSize: 0.05 })
  remote.getUnderlyings.mockReset()
  remote.getUnderlyings.mockResolvedValue({ status: 'success', underlyings: ['NIFTY', 'SBIN'] })
  remote.getPositions.mockReset()
  remote.getPositions.mockResolvedValue({ status: 'success', data: [] })
  useAuthStore.setState({ apiKey: 'key' })
  setVisibility('visible')
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('Watchlist lists', () => {
  it('shows no All lists button and ignores its address while v2 is off (M8.5)', async () => {
    renderPage(['/watchlist?sheet=lists'])
    await screen.findAllByRole('tab')
    expect(screen.queryByRole('button', { name: 'All lists' })).toBeNull()
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('shows each list as a tab and opens the one last used on this device', async () => {
    localStorage.setItem(OPEN_LIST_KEY, '2')
    renderPage()

    const tabs = await screen.findAllByRole('tab')
    expect(tabs.map((tab) => tab.textContent)).toEqual(['Main2', 'Options1'])
    expect(screen.getByRole('tab', { name: /Options/ })).toHaveAttribute('aria-selected', 'true')
    expect(await screen.findByRole('button', { name: /^NIFTY 25000 CE/ })).toHaveTextContent(
      'NFO · 28 Oct 2036'
    )
  })

  it('moves between lists with the arrow keys, as tabs do', async () => {
    const user = userEvent.setup()
    renderPage()
    const main = await screen.findByRole('tab', { name: /Main/ })
    expect(main).toHaveAttribute('tabindex', '0')

    main.focus()
    await user.keyboard('{ArrowRight}')
    const options = screen.getByRole('tab', { name: /Options/ })
    expect(options).toHaveAttribute('aria-selected', 'true')
    expect(options).toHaveFocus()
    await user.keyboard('{ArrowRight}')
    expect(screen.getByRole('tab', { name: /Main/ })).toHaveAttribute('aria-selected', 'true')
  })

  it('makes the first list when there is none, as the terminal does', async () => {
    server.state.lists = []
    renderPage()

    expect(await screen.findByRole('tab', { name: /Watchlist/ })).toBeInTheDocument()
    expect(server.api.create).toHaveBeenCalledWith('Watchlist')
    expect(screen.getByText('This list is empty')).toBeInTheDocument()
  })

  it('makes a list and opens it', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByRole('tab', { name: /Main/ })

    await openMenu(user, 'New list')
    expect(where()).toHaveTextContent('/watchlist?sheet=new')
    await user.type(screen.getByRole('textbox', { name: 'List name' }), 'Banks')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(server.api.create).toHaveBeenCalledWith('Banks')
    expect(await screen.findByRole('tab', { name: /Banks/ })).toHaveAttribute(
      'aria-selected',
      'true'
    )
    expect(localStorage.getItem(OPEN_LIST_KEY)).toBe('1000')
    await waitFor(() => expect(where()).toHaveTextContent(/^\/watchlist$/))
  })

  it('keeps the dialog open with the server reason when a name is in use', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByRole('tab', { name: /Main/ })

    await openMenu(user, 'New list')
    await user.type(screen.getByRole('textbox', { name: 'List name' }), 'Options')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'A list named "Options" already exists'
    )
    expect(screen.getByRole('dialog', { name: 'New list' })).toBeInTheDocument()
  })

  it('renames the open list', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByRole('tab', { name: /Main/ })

    await openMenu(user, 'Rename list')
    const name = screen.getByRole('textbox', { name: 'List name' })
    expect(name).toHaveValue('Main')
    await user.clear(name)
    await user.type(name, 'Core')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(server.api.rename).toHaveBeenCalledWith(1, 'Core')
    expect(await screen.findByRole('tab', { name: /Core/ })).toHaveAttribute(
      'aria-selected',
      'true'
    )
  })

  it("deletes the open list after saying what goes with it, on the app's own cache ages", async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByRole('tab', { name: /Main/ })

    await openMenu(user, 'Delete list')
    const dialog = screen.getByRole('dialog', { name: 'Delete “Main”?' })
    expect(dialog).toHaveTextContent('Its 2 symbols go with it.')
    await user.click(within(dialog).getByRole('button', { name: 'Delete' }))
    expect(server.api.remove).toHaveBeenCalledWith(1)
    // While the dialog is open the tabs are hidden from these queries: wait for it first.
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    await waitFor(() =>
      expect(screen.getAllByRole('tab').map((tab) => tab.textContent)).toEqual(['Options1'])
    )
    expect(screen.getByRole('tab', { name: /Options/ })).toHaveAttribute('aria-selected', 'true')
    // The dialog leaves with the list (the read after the delete), and the confirmation leaves
    // the address after that, as a navigation the router commits as a React transition: on a
    // busy machine it lands after the tabs, so it is waited for, not read at once.
    await waitFor(() => expect(where()).toHaveTextContent(/^\/watchlist$/))
  })

  it('adds symbols from the search, marks one already in the list, and removes one', async () => {
    const user = userEvent.setup()
    remote.searchSymbols.mockResolvedValue([
      { symbol: 'HDFCBANK', exchange: 'NSE', name: 'HDFC BANK LTD' },
      { symbol: 'SBIN', exchange: 'NSE', name: 'STATE BANK OF INDIA' },
    ])
    renderPage()
    await screen.findByRole('tab', { name: /Main/ })

    await user.click(screen.getByRole('button', { name: 'Add' }))
    const sheet = screen.getByRole('dialog', { name: 'Add to Main' })
    await user.type(within(sheet).getByRole('searchbox', { name: 'Search symbols' }), 'BANK')
    const add = await within(sheet).findByRole('button', { name: 'Add HDFCBANK, NSE' })
    expect(remote.searchSymbols).toHaveBeenCalledWith('key', 'BANK')
    expect(within(sheet).getByRole('button', { name: 'SBIN, NSE, in the list' })).toBeDisabled()

    await user.click(add)
    expect(server.api.addItem).toHaveBeenCalledWith(1, 'HDFCBANK', 'NSE')
    expect(
      await within(sheet).findByRole('button', { name: 'HDFCBANK, NSE, in the list' })
    ).toBeDisabled()

    await user.click(within(sheet).getByRole('button', { name: 'Close' }))
    await screen.findByRole('button', { name: /^HDFCBANK/ })
    await waitFor(() => expect(row(/^HDFCBANK/)).toHaveTextContent('1,640.00'))

    await openMenu(user, 'Reorder or remove')
    await user.click(screen.getByRole('button', { name: 'Remove HDFCBANK' }))
    expect(server.api.removeItem).toHaveBeenCalledWith(1, 1000)
    await waitFor(() => expect(screen.queryByText('HDFCBANK')).toBeNull())
  })

  it("keeps every other row's level when a symbol is added", async () => {
    const user = userEvent.setup()
    remote.searchSymbols.mockResolvedValue([{ symbol: 'HDFCBANK', exchange: 'NSE', name: '' }])
    renderPage()
    await screen.findByRole('button', { name: /^SBIN/ })
    tick('SBIN', 'NSE', { ltp: 820 })
    expect(row(/^SBIN/)).toHaveTextContent('820.00')

    await user.click(screen.getByRole('button', { name: 'Add' }))
    const sheet = screen.getByRole('dialog', { name: 'Add to Main' })
    await user.type(within(sheet).getByRole('searchbox', { name: 'Search symbols' }), 'HDFC')
    await user.click(await within(sheet).findByRole('button', { name: 'Add HDFCBANK, NSE' }))
    await user.click(within(sheet).getByRole('button', { name: 'Close' }))
    await screen.findByRole('button', { name: /^HDFCBANK/ })
    frame()

    // SBIN was not subscribed again (that would have emptied its line), and
    // its level is the tick's, not the snapshot's 812.40.
    expect(feed.opened.filter((key) => key === 'NSE:SBIN:LTP')).toHaveLength(1)
    expect(row(/^SBIN/)).toHaveTextContent('820.00')
  })

  it('moves a symbol a place down and saves the whole order', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByRole('tab', { name: /Main/ })

    await openMenu(user, 'Reorder or remove')
    expect(screen.getByRole('button', { name: 'Move SBIN up' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Move SBIN down' }))
    expect(server.api.reorderItems).toHaveBeenCalledWith(1, [12, 11])
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Move SBIN down' })).toBeDisabled()
    )

    await user.click(screen.getByRole('button', { name: 'Done' }))
    const rows = screen.getAllByRole('button', { name: /^(SBIN|NIFTY)/ })
    expect(rows[0]).toHaveTextContent(/^NIFTYNSE INDEX/)
    expect(rows[1]).toHaveTextContent(/^SBINNSE/)
  })

  it('drags a symbol by its handle to its place and saves the whole order once (M8.3 N4.2)', async () => {
    const user = userEvent.setup()
    server.state.lists[0].items.push({ id: 13, symbol: 'INFY', exchange: 'NSE', position: 2 })
    renderPage()
    await screen.findByRole('tab', { name: /Main/ })
    await openMenu(user, 'Reorder or remove')
    const handle = screen.getByRole('button', { name: 'Drag SBIN' })
    expect(handle).toHaveClass('size-12', 'touch-none')
    // jsdom draws nothing: each row of the list 56 px tall, the list 200 px down the screen.
    const boxes = vi
      .spyOn(HTMLElement.prototype, 'getBoundingClientRect')
      .mockImplementation(function (this: HTMLElement) {
        const list = this.closest('ul')
        const at = (top: number, height: number) =>
          ({
            top,
            height,
            bottom: top + height,
            left: 0,
            right: 360,
            width: 360,
            x: 0,
            y: top,
          }) as DOMRect
        if (this.tagName === 'LI' && list)
          return at(200 + [...list.children].indexOf(this) * 56, 56)
        if (this.tagName === 'UL') return at(200, this.children.length * 56)
        return at(0, 0)
      })
    try {
      fireEvent.pointerDown(handle, { pointerId: 1, clientY: 228, button: 0, isPrimary: true })
      await act(() => new Promise((done) => setTimeout(done, LIFT_MS + 50)))
      fireEvent.pointerMove(document.body, { pointerId: 1, clientY: 290, isPrimary: true })
      fireEvent.pointerUp(document.body, { pointerId: 1, clientY: 290, isPrimary: true })
    } finally {
      boxes.mockRestore()
    }
    await waitFor(() => expect(server.api.reorderItems).toHaveBeenCalledTimes(1))
    expect(server.api.reorderItems).toHaveBeenCalledWith(1, [12, 11, 13])
    await waitFor(() =>
      expect(editOrder()).toEqual(['Move NIFTY up', 'Move SBIN up', 'Move INFY up'])
    )
    expect(screen.getByText('SBIN moved to 2nd.')).toBeInTheDocument()
    // The arrows stay beside the handle, and still move a place.
    await user.click(screen.getByRole('button', { name: 'Move INFY up' }))
    expect(server.api.reorderItems).toHaveBeenLastCalledWith(1, [12, 13, 11])
    await settle()
    expect(server.state.lists[0].items.map((item) => item.symbol)).toEqual([
      'NIFTY',
      'INFY',
      'SBIN',
    ])
  })

  /** The rows of the open list in edit mode, top first, by their Move up buttons. */
  const editOrder = () =>
    screen
      .getAllByRole('button', { name: /^Move .* up$/ })
      .map((button) => button.getAttribute('aria-label'))

  it('saves edits one after another, so the screen ends as the server does', async () => {
    const user = userEvent.setup()
    server.state.lists[0].items.push({ id: 13, symbol: 'INFY', exchange: 'NSE', position: 2 })
    renderPage()
    await screen.findByRole('tab', { name: /Main/ })
    await openMenu(user, 'Reorder or remove')

    // A remove tapped while a move is still being saved. The move is answered only when the
    // test says so: with a timer, a slow machine let it finish before the remove was tapped,
    // and the read after the remove had already happened when the reads were counted.
    let answerMove = () => {}
    server.state.reorderGate = new Promise<void>((done) => {
      answerMove = done
    })
    await user.click(screen.getByRole('button', { name: 'Move SBIN down' }))
    await user.click(screen.getByRole('button', { name: 'Remove INFY' }))
    // Both show at once; the remove waits for the move, and nothing is read while one is out.
    expect(editOrder()).toEqual(['Move NIFTY up', 'Move SBIN up'])
    expect(server.log).toEqual(['reorder 12,11,13 sent'])
    const reads = server.api.list.mock.calls.length

    await act(async () => answerMove())
    await waitFor(() => expect(server.log).toContain('remove 13'))
    expect(server.log).toEqual(['reorder 12,11,13 sent', 'reorder 12,11,13 saved', 'remove 13'])
    await waitFor(() => expect(server.api.list).toHaveBeenCalledTimes(reads + 1))
    await settle()
    expect(server.api.list).toHaveBeenCalledTimes(reads + 1)
    expect(editOrder()).toEqual(['Move NIFTY up', 'Move SBIN up'])
    expect(server.state.lists[0].items.map((item) => item.symbol)).toEqual(['NIFTY', 'SBIN'])
  })

  it('reads the lists once after each save when a remove comes after the move is saved', async () => {
    // The other order of the two taps: the move is saved and read back before the remove.
    const user = userEvent.setup()
    server.state.lists[0].items.push({ id: 13, symbol: 'INFY', exchange: 'NSE', position: 2 })
    renderPage()
    await screen.findByRole('tab', { name: /Main/ })
    await openMenu(user, 'Reorder or remove')
    const reads = server.api.list.mock.calls.length

    await user.click(screen.getByRole('button', { name: 'Move SBIN down' }))
    await waitFor(() => expect(server.api.list).toHaveBeenCalledTimes(reads + 1))
    await user.click(screen.getByRole('button', { name: 'Remove INFY' }))
    await waitFor(() => expect(server.api.list).toHaveBeenCalledTimes(reads + 2))
    await settle()

    expect(server.log).toEqual(['reorder 12,11,13 sent', 'reorder 12,11,13 saved', 'remove 13'])
    expect(server.api.list).toHaveBeenCalledTimes(reads + 2)
    expect(editOrder()).toEqual(['Move NIFTY up', 'Move SBIN up'])
    expect(server.state.lists[0].items.map((item) => item.symbol)).toEqual(['NIFTY', 'SBIN'])
  })

  it('puts a removed symbol back when the server refuses', async () => {
    const user = userEvent.setup()
    let refuse = () => {}
    server.api.removeItem.mockImplementationOnce(
      () =>
        new Promise((_, reject) => {
          refuse = () => reject(server.refuse('List not found'))
        })
    )
    renderPage()
    await screen.findByRole('tab', { name: /Main/ })
    await openMenu(user, 'Reorder or remove')

    await user.click(screen.getByRole('button', { name: 'Remove SBIN' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Remove SBIN' })).toBeNull())
    await act(async () => refuse())
    expect(await screen.findByRole('button', { name: 'Remove SBIN' })).toBeInTheDocument()
  })

  it('puts the order back when a move is refused', async () => {
    const user = userEvent.setup()
    let refuse = () => {}
    server.api.reorderItems.mockImplementationOnce(
      () =>
        new Promise((_, reject) => {
          refuse = () => reject(new Error('offline'))
        })
    )
    renderPage()
    await screen.findByRole('tab', { name: /Main/ })
    await openMenu(user, 'Reorder or remove')
    const first = () => screen.getAllByRole('button', { name: /^Move .* down$/ })[0]

    await user.click(screen.getByRole('button', { name: 'Move SBIN down' }))
    await waitFor(() => expect(first()).toHaveAccessibleName('Move NIFTY down'))
    await act(async () => refuse())
    await waitFor(() => expect(first()).toHaveAccessibleName('Move SBIN down'))
  })

  it('turns New list off at the cap of lists, and says why', async () => {
    const user = userEvent.setup()
    server.state.lists = Array.from({ length: 50 }, (_, index) => ({
      id: index + 1,
      name: `List ${index + 1}`,
      position: index,
      items: [],
    }))
    renderPage()
    expect(await screen.findAllByRole('tab')).toHaveLength(50)

    await user.click(screen.getByRole('button', { name: 'List options' }))
    const item = await screen.findByRole('menuitem', { name: 'New list' })
    expect(item).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getByText(LISTS_FULL)).toBeInTheDocument()
  })

  // The two below hold a full list of 250 rows: they find things by text, a
  // role query over that many rows costs a second or more each time it polls.
  it('turns Add off for a full list, and says why', async () => {
    server.state.lists[0].items = Array.from({ length: 250 }, (_, index) => ({
      id: 5000 + index,
      symbol: `S${index}`,
      exchange: 'NSE',
      position: index,
    }))
    renderPage()

    const reason = await screen.findByText(LIST_FULL)
    const add = screen.getByText('Add', { selector: 'button' })
    expect(add).toBeDisabled()
    expect(add).toHaveAttribute('aria-describedby', reason.id)
  })

  it('stops taking symbols in the search once the list is full', async () => {
    const user = userEvent.setup()
    server.state.lists[0].items = Array.from({ length: 249 }, (_, index) => ({
      id: 5000 + index,
      symbol: `S${index}`,
      exchange: 'NSE',
      position: index,
    }))
    remote.searchSymbols.mockResolvedValue([
      { symbol: 'HDFCBANK', exchange: 'NSE', name: '' },
      { symbol: 'ICICIBANK', exchange: 'NSE', name: '' },
    ])
    renderPage()
    await screen.findByText('249')

    await user.click(screen.getByText('Add', { selector: 'button' }))
    const sheet = screen.getByText('Add to Main').closest('[role="dialog"]') as HTMLElement
    await user.type(within(sheet).getByLabelText('Search symbols'), 'BANK')
    await user.click(await within(sheet).findByRole('button', { name: 'Add HDFCBANK, NSE' }))

    expect(await within(sheet).findByText(/Main holds 250 symbols/)).toBeInTheDocument()
    expect(within(sheet).getByRole('button', { name: 'Add ICICIBANK, NSE' })).toBeDisabled()
  })

  it('offers to add symbols to an empty list', async () => {
    const user = userEvent.setup()
    server.state.lists[0].items = []
    renderPage()

    expect(await screen.findByText('This list is empty')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Add symbols' }))
    expect(screen.getByRole('dialog', { name: 'Add to Main' })).toBeInTheDocument()
  })
})

describe('Watchlist prices', () => {
  it('starts from one snapshot, then moves each row with its ticks', async () => {
    const { container } = renderPage()
    await screen.findByRole('button', { name: /^SBIN/ })
    await waitFor(() => expect(row(/^SBIN/)).toHaveTextContent('812.40+12.40 (+1.55%)'))
    expect(remote.getMultiQuotes).toHaveBeenCalledWith('key', [
      { symbol: 'SBIN', exchange: 'NSE' },
      { symbol: 'NIFTY', exchange: 'NSE_INDEX' },
    ])

    tick('SBIN', 'NSE', { ltp: 820 })
    expect(row(/^SBIN/)).toHaveTextContent('820.00+20.00 (+2.50%)')
    // The first tick is a level; a direction needs a move between two ticks.
    expect(arrow(/^SBIN/)).toBeNull()
    expect(statusLine(container)).toHaveTextContent('Real-time')

    tick('SBIN', 'NSE', { ltp: 825 })
    expect(arrow(/^SBIN/)).toHaveAttribute('data-tick', 'up')

    tick('SBIN', 'NSE', { ltp: 815.5 })
    expect(row(/^SBIN/)).toHaveTextContent('815.50+15.50 (+1.94%)')
    expect(arrow(/^SBIN/)).toHaveAttribute('data-tick', 'down')

    // A tick at the same price keeps the last direction.
    tick('SBIN', 'NSE', { ltp: 815.5 })
    expect(arrow(/^SBIN/)).toHaveAttribute('data-tick', 'down')

    tick('SBIN', 'NSE', { ltp: 795 })
    expect(row(/^SBIN/)).toHaveTextContent(`795.00${MINUS}5.00 (${MINUS}0.63%)`)
    // One read for the snapshot; the ticks did the rest.
    expect(remote.getMultiQuotes).toHaveBeenCalledTimes(1)
  })

  it("measures the change from a tick's prev_close once ticks carry one", async () => {
    renderPage()
    await screen.findByRole('button', { name: /^SBIN/ })

    // The completed LTP payload (M11.3): prev_close and last_trade_time ride along.
    tick('SBIN', 'NSE', { ltp: 820, prev_close: 805, last_trade_time: Date.now() - 400 })
    expect(row(/^SBIN/)).toHaveTextContent('820.00+15.00 (+1.86%)')

    // A frame that leaves prev_close out does not undo it: the manager keeps
    // the last value of every field, and the row never falls back to zero.
    tick('SBIN', 'NSE', { ltp: 821 })
    expect(row(/^SBIN/)).toHaveTextContent('821.00+16.00 (+1.99%)')
  })

  it('shows a currency contract to four decimals', async () => {
    server.state.lists.push({
      id: 3,
      name: 'FX',
      position: 2,
      items: [{ id: 31, symbol: 'USDINR28OCT36FUT', exchange: 'CDS', position: 0 }],
    })
    localStorage.setItem(OPEN_LIST_KEY, '3')
    renderPage()

    // The row is drawn before its first price is read (the page reads the positions too now, so
    // the two no longer land in one turn): wait for the price, as a trader would see it come.
    await screen.findByRole('button', { name: /^USDINR FUT/ })
    await waitFor(() => expect(row(/^USDINR FUT/)).toHaveTextContent('83.2525+0.1525 (+0.18%)'))
    tick('USDINR28OCT36FUT', 'CDS', { ltp: 83.255 })
    expect(row(/^USDINR FUT/)).toHaveTextContent('83.2550+0.1550 (+0.19%)')
  })

  it('greys a row whose level has stopped while the socket is down, keeping sign and arrow', async () => {
    fakeClock()
    const { container } = renderPage()
    await screen.findByText('812.40')
    tick('SBIN', 'NSE', { ltp: 815 })
    tick('SBIN', 'NSE', { ltp: 820 })
    expect(container.querySelector('[data-stale]')).toBeNull()

    socketDown()
    await pass(STALE_MS + 1500)
    const stale = row(/^SBIN/)
    expect(stale.closest('li')).toHaveAttribute('data-stale', 'true')
    expect(stale).toHaveTextContent('+20.00 (+2.50%)')
    expect(stale.querySelector('[data-tick]')).toHaveAttribute('data-tick', 'up')
    expect(within(stale).getByText('Stale')).toHaveClass('sr-only')
    expect(statusLine(container)).toHaveAttribute('data-feed', 'connecting')
    expect(statusLine(container)).toHaveTextContent(/^Reconnecting · updated \d+s ago$/)
  })

  it('keeps a quiet row out of Stale while the socket is up, and reads it again after a minute', async () => {
    fakeClock()
    const { container } = renderPage()
    await screen.findByText('812.40')
    expect(remote.getMultiQuotes).toHaveBeenCalledTimes(1)

    // SBIN trades every second; NIFTY, read once, never ticks.
    for (let second = 0; second < 65; second += 1) {
      tick('SBIN', 'NSE', { ltp: 815 + (second % 2) / 20 })
      await pass(1000)
    }
    expect(row(/^NIFTY/).closest('li')).not.toHaveAttribute('data-stale')
    expect(statusLine(container)).toHaveTextContent('Real-time')
    // One REST read for the quiet row alone, about a minute in.
    expect(remote.getMultiQuotes).toHaveBeenCalledTimes(2)
    expect(remote.getMultiQuotes).toHaveBeenLastCalledWith('key', [
      { symbol: 'NIFTY', exchange: 'NSE_INDEX' },
    ])

    // Then the whole list goes quiet: its age, not Stale, and no row grey.
    await pass(20_000)
    expect(statusLine(container)).toHaveAttribute('data-feed', 'delayed')
    expect(statusLine(container)).toHaveTextContent(/^Updated \d+s ago$/)
    expect(container.querySelector('[data-stale]')).toBeNull()
  })

  it('says the market is closed, and marks nothing stale, when it is', async () => {
    fakeClock()
    calendar.state.open = false
    const { container } = renderPage()
    await screen.findByText('812.40')

    socketDown()
    await pass(STALE_MS + 5000)
    expect(container.querySelector('[data-stale]')).toBeNull()
    expect(statusLine(container)).toHaveTextContent('Market closed')
  })

  it('says Delayed with the age of the figures while the REST fallback stands in, never Real-time', async () => {
    const { container } = renderPage()
    await screen.findByRole('button', { name: /^SBIN/ })
    tick('SBIN', 'NSE', { ltp: 820 })
    expect(statusLine(container)).toHaveTextContent('Real-time')

    act(() =>
      feed.setState({
        connectionState: 'disconnected',
        isConnected: false,
        isAuthenticated: false,
        isFallbackMode: true,
      })
    )
    tick('SBIN', 'NSE', { ltp: 821 }, 'rest')
    expect(row(/^SBIN/)).toHaveTextContent('821.00')
    expect(statusLine(container)).toHaveAttribute('data-feed', 'polling')
    expect(statusLine(container)).toHaveTextContent(/^Delayed · updated \d+s ago$/)
  })

  it('subscribes only the open list in LTP mode, and closes it on a tab switch and on leaving', async () => {
    const user = userEvent.setup()
    const { unmount } = renderPage()
    await waitFor(() => expect(feed.live()).toEqual(['NSE:SBIN:LTP', 'NSE_INDEX:NIFTY:LTP']))

    await user.click(screen.getByRole('tab', { name: /Options/ }))
    await waitFor(() => expect(feed.live()).toEqual(['NFO:NIFTY28OCT3625000CE:LTP']))
    expect(feed.closed).toEqual(['NSE:SBIN:LTP', 'NSE_INDEX:NIFTY:LTP'])
    expect(localStorage.getItem(OPEN_LIST_KEY)).toBe('2')

    unmount()
    expect(feed.live()).toEqual([])
  })

  it('never re-reads a list whose ticks are coming; reads again on a reconnect or a return after 15 s', async () => {
    fakeClock()
    renderPage()
    await screen.findByText('812.40')
    expect(remote.getMultiQuotes).toHaveBeenCalledTimes(1)

    for (let second = 0; second < 130; second += 1) {
      tick('SBIN', 'NSE', { ltp: 815 + (second % 2) / 20 })
      tick('NIFTY', 'NSE_INDEX', { ltp: 25_880 + (second % 2) })
      await pass(1000)
    }
    expect(remote.getMultiQuotes).toHaveBeenCalledTimes(1)

    act(() => feed.setState({ connectionEpoch: 2 }))
    await settle()
    expect(remote.getMultiQuotes).toHaveBeenCalledTimes(2)

    setVisibility('hidden')
    await pass(5000)
    setVisibility('visible')
    await settle()
    expect(remote.getMultiQuotes).toHaveBeenCalledTimes(2)

    setVisibility('hidden')
    await pass(20_000)
    setVisibility('visible')
    await settle()
    expect(remote.getMultiQuotes).toHaveBeenCalledTimes(3)
  })

  it('reads the snapshot again when a market opens or closes', async () => {
    fakeClock()
    const { container } = renderPage()
    await screen.findByText('812.40')
    expect(remote.getMultiQuotes).toHaveBeenCalledTimes(1)

    calendar.state.open = false
    await pass(1500)
    await settle()
    expect(statusLine(container)).toHaveTextContent('Market closed')
    expect(remote.getMultiQuotes).toHaveBeenCalledTimes(2)

    calendar.state.open = true
    await pass(1500)
    await settle()
    expect(remote.getMultiQuotes).toHaveBeenCalledTimes(3)
  })

  it('says a failed read failed, with Try again, even after an earlier one worked', async () => {
    fakeClock()
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderPage()
    await screen.findByText('812.40')

    remote.getMultiQuotes.mockRejectedValueOnce(new Error('offline'))
    await pass(6000)
    act(() => feed.setState({ connectionEpoch: 2 }))
    await settle()
    expect(remote.getMultiQuotes).toHaveBeenCalledTimes(2)
    const notice = await screen.findByText('Prices could not be refreshed just now.')
    // The levels already on screen stay.
    expect(row(/^SBIN/)).toHaveTextContent('812.40')

    await user.click(within(notice).getByRole('button', { name: 'Try again' }))
    await settle()
    expect(remote.getMultiQuotes).toHaveBeenCalledTimes(3)
    expect(screen.queryByText('Prices could not be refreshed just now.')).toBeNull()
  })

  it('draws a burst of ticks once per frame, and leaves the page around the list alone', async () => {
    renderPage()
    await screen.findByText('812.40')
    frame()
    const page = shell.renders
    const before = commits

    act(() => {
      for (let i = 0; i < 30; i += 1) {
        if (i % 2 === 0) feed.push('NIFTY', 'NSE_INDEX', { ltp: 25_800 + i })
        else feed.push('SBIN', 'NSE', { ltp: 800 + i })
      }
    })
    expect(commits).toBe(before)

    frame()
    expect(commits).toBe(before + 1)
    expect(shell.renders).toBe(page)
    expect(row(/^SBIN/)).toHaveTextContent('829.00')
    expect(row(/^NIFTY/)).toHaveTextContent('25,828.00')
  })
})

describe('Watchlist sheet', () => {
  it('keeps Buy and Sell shut until the lot size is read, then opens the ticket with it', async () => {
    const user = userEvent.setup()
    let read = (_contract: { lotSize: number; tickSize: number }) => {}
    remote.contractOf.mockReturnValue(
      new Promise((done) => {
        read = done
      })
    )
    renderPage()
    const sheet = await openSheet(user, /^SBIN/, 'SBIN')
    expect(where()).toHaveTextContent('/watchlist?item=11')

    const buy = within(sheet).getByRole('button', { name: 'BUY' })
    const sell = within(sheet).getByRole('button', { name: 'SELL' })
    expect(buy).toBeDisabled()
    expect(sell).toBeDisabled()
    expect(within(sheet).getByText('Reading the lot size.')).toBeInTheDocument()
    await user.click(buy)
    expect(screen.queryByRole('region', { name: 'Order ticket' })).toBeNull()

    await act(async () => read({ lotSize: 750, tickSize: 0.05 }))
    await waitFor(() => expect(buy).toBeEnabled())
    expect(remote.contractOf).toHaveBeenCalledWith('key', 'SBIN', 'NSE')
    await user.click(buy)

    expect(screen.queryByRole('dialog', { name: 'SBIN' })).toBeNull()
    expect(screen.getByRole('region', { name: 'Order ticket' })).toHaveTextContent(
      'BUY SBIN NSE lot 750 tick 0.05 product CNC Watchlist'
    )
    expect(where()).toHaveTextContent('/watchlist?sheet=order')
  })

  it('keeps the ticket shut when the lot size cannot be read, and offers to try again', async () => {
    const user = userEvent.setup()
    remote.contractOf.mockRejectedValueOnce(new Error('offline'))
    renderPage()
    const sheet = await openSheet(user, /^SBIN/, 'SBIN')

    expect(await within(sheet).findByText(/The lot size could not be read/)).toBeInTheDocument()
    expect(within(sheet).getByRole('button', { name: 'BUY' })).toBeDisabled()
    await user.click(within(sheet).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(within(sheet).getByRole('button', { name: 'BUY' })).toBeEnabled())
  })

  it('opens the ticket with the product last picked for that segment on this device', async () => {
    const user = userEvent.setup()
    renderPage()
    let sheet = await openSheet(user, /^SBIN/, 'SBIN')
    let pick = within(sheet).getByRole('group', { name: 'The ticket opens with' })
    expect(within(pick).getByRole('button', { name: /^CNC/ })).toHaveAttribute(
      'aria-pressed',
      'true'
    )
    await user.click(within(pick).getByRole('button', { name: /^MIS/ }))
    expect(within(pick).getByRole('button', { name: /^MIS/ })).toHaveAttribute(
      'aria-pressed',
      'true'
    )
    const buy = within(sheet).getByRole('button', { name: 'BUY' })
    await waitFor(() => expect(buy).toBeEnabled())
    await user.click(buy)
    expect(screen.getByRole('region', { name: 'Order ticket' })).toHaveTextContent('product MIS')
    expect(JSON.parse(localStorage.getItem(PRODUCT_KEY) ?? '{}')).toEqual({ cash: 'MIS' })
    await user.click(screen.getByRole('button', { name: 'Cancel order' }))

    // The cash pick is the cash segment's; F&O opens on its own first-time product, Intraday.
    await user.click(await screen.findByRole('tab', { name: /Options/ }))
    sheet = await openSheet(user, /^NIFTY 25000 CE/, 'NIFTY 25000 CE')
    pick = within(sheet).getByRole('group', { name: 'The ticket opens with' })
    expect(within(pick).getByRole('button', { name: /^MIS/ })).toHaveAttribute(
      'aria-pressed',
      'true'
    )
    const sell = within(sheet).getByRole('button', { name: 'SELL' })
    await waitFor(() => expect(sell).toBeEnabled())
    await user.click(sell)
    expect(screen.getByRole('region', { name: 'Order ticket' })).toHaveTextContent(
      'SELL NIFTY28OCT3625000CE NFO lot 750 tick 0.05 product MIS Watchlist'
    )
  })

  // v0.25.0: an order on something already held uses its product, on every sheet.
  it('opens a contract held in NRML in NRML, says so, and reads the positions again after a Place', async () => {
    const user = userEvent.setup()
    remote.getPositions.mockResolvedValue({
      status: 'success',
      data: [{ symbol: 'NIFTY28OCT3625000CE', exchange: 'NFO', product: 'NRML', quantity: 750 }],
    })
    renderPage()
    await waitFor(() => expect(remote.getPositions).toHaveBeenCalledTimes(1))
    await user.click(await screen.findByRole('tab', { name: /Options/ }))
    const sheet = await openSheet(user, /^NIFTY 25000 CE/, 'NIFTY 25000 CE')
    expect(sheet).toHaveTextContent('You hold CE +750 (NRML): its ticket opens in NRML.')
    const pick = within(sheet).getByRole('group', { name: 'The ticket opens with' })
    expect(within(pick).getByRole('button', { name: /^NRML/ })).toHaveAttribute(
      'aria-pressed',
      'true'
    )
    const sell = within(sheet).getByRole('button', { name: 'SELL' })
    await waitFor(() => expect(sell).toBeEnabled())
    await user.click(sell)
    expect(screen.getByRole('region', { name: 'Order ticket' })).toHaveTextContent(
      'SELL NIFTY28OCT3625000CE NFO lot 750 tick 0.05 product NRML Watchlist'
    )
    // Starting on the held product is not a pick: nothing is remembered for the segment.
    expect(localStorage.getItem(PRODUCT_KEY)).toBeNull()

    // A refusal reached no broker: nothing is read. A Place is read back 2.5 s later, once.
    vi.useFakeTimers({ shouldAdvanceTime: true })
    fireEvent.click(screen.getByRole('button', { name: 'Order refused' }))
    await pass(3000)
    expect(remote.getPositions).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByRole('button', { name: 'Order placed' }))
    await pass(2400)
    expect(remote.getPositions).toHaveBeenCalledTimes(1)
    await pass(200)
    expect(remote.getPositions).toHaveBeenCalledTimes(2)
  })

  // v0.26.0 (F6): bought outside SUDARSHAN with the order stream down, nothing told the page.
  it('takes a contract bought elsewhere at the books’ 45 s re-read, and reads none of it once shut', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    renderPage()
    await waitFor(() => expect(remote.getPositions).toHaveBeenCalledTimes(1))
    await pass(45_000)
    expect(remote.getPositions).toHaveBeenCalledTimes(2)
    calendar.state.open = false
    await pass(180_000)
    expect(remote.getPositions).toHaveBeenCalledTimes(2)
  })

  it('reads no positions without the key, and a sheet then says nothing of holdings', async () => {
    useAuthStore.setState({ apiKey: null })
    renderPage()
    await screen.findByRole('tab', { name: /Main/ })
    await settle()
    expect(remote.getPositions).not.toHaveBeenCalled()
  })

  it('links the chart and the option chain, and streams five levels of depth while open', async () => {
    const user = userEvent.setup()
    renderPage()
    const sheet = await openSheet(user, /^SBIN/, 'SBIN')

    expect(within(sheet).getByRole('link', { name: 'Chart' })).toHaveAttribute(
      'href',
      '/chart/NSE/SBIN'
    )
    expect(await within(sheet).findByRole('link', { name: 'Option chain' })).toHaveAttribute(
      'href',
      '/optionchain?exchange=NFO&underlying=SBIN'
    )
    expect(remote.getUnderlyings).toHaveBeenCalledWith('NFO')

    expect(feed.live()).toContain('NSE:SBIN:Depth')
    expect(within(sheet).getByText('Waiting for market depth.')).toBeInTheDocument()
    tick('SBIN', 'NSE', { ltp: 812.5, depth: DEPTH })
    const depth = within(sheet).getByRole('table')
    expect(within(depth).getAllByRole('row')[1]).toHaveTextContent('1,200812.45812.5545,000')

    // A frame with only the last price keeps the book it does not mention.
    tick('SBIN', 'NSE', { ltp: 812.55 })
    expect(within(depth).getAllByRole('row')[1]).toHaveTextContent('1,200812.45812.5545,000')

    await user.click(within(sheet).getByRole('button', { name: 'Close' }))
    expect(feed.closed).toContain('NSE:SBIN:Depth')
    expect(feed.live()).toContain('NSE:SBIN:LTP')
  })

  it('asks for 30 levels only while its button is on and the sheet is open (M8.2)', async () => {
    const user = userEvent.setup()
    renderPage()
    const depths = () => feed.live().filter((key) => key === 'NSE:SBIN:Depth').length
    const deep = () => screen.getByRole('button', { name: '30 levels' })
    await openSheet(user, /^SBIN/, 'SBIN')
    expect(depths()).toBe(1) // five levels, until asked for more
    await user.click(deep())
    expect(depths()).toBe(2)
    await user.click(screen.getByRole('button', { name: '5 levels' }))
    expect(depths()).toBe(1)
    await user.click(deep())
    await user.click(screen.getByRole('button', { name: 'Close' }))
    expect(depths()).toBe(0)
    await openSheet(user, /^SBIN/, 'SBIN')
    expect(deep()).toHaveAttribute('aria-pressed', 'false') // it opens on five again
    expect(depths()).toBe(1)
  })

  it('shows a book from an earlier visit only once a new one arrives', async () => {
    const user = userEvent.setup()
    renderPage()
    let sheet = await openSheet(user, /^SBIN/, 'SBIN')
    tick('SBIN', 'NSE', { ltp: 812.5, depth: DEPTH })
    expect(within(sheet).getByRole('table')).toHaveTextContent('812.45')
    await user.click(within(sheet).getByRole('button', { name: 'Close' }))

    // The row keeps the line streaming in LTP; its old book stays on it.
    tick('SBIN', 'NSE', { ltp: 830 })
    sheet = await openSheet(user, /^SBIN/, 'SBIN')
    // A frame passes: the sheet has the line, old book and all, and still waits.
    frame()
    expect(feed.cache.get('NSE:SBIN')?.data.depth).toBe(DEPTH)
    expect(within(sheet).queryByRole('table')).toBeNull()
    expect(within(sheet).getByText('Waiting for market depth.')).toBeInTheDocument()

    tick('SBIN', 'NSE', {
      ltp: 830.05,
      depth: { buy: [{ price: 830, quantity: 75 }], sell: [{ price: 830.1, quantity: 150 }] },
    })
    expect(within(within(sheet).getByRole('table')).getAllByRole('row')[1]).toHaveTextContent(
      '75830.00830.10150'
    )
  })

  it('says the market is closed instead of waiting for a book', async () => {
    const user = userEvent.setup()
    calendar.state.open = false
    renderPage()
    const sheet = await openSheet(user, /^SBIN/, 'SBIN')
    expect(within(sheet).getByText('Market closed. Depth shows when it opens.')).toBeInTheDocument()

    // A book that does come (the broker's snapshot on subscribing) is shown.
    tick('SBIN', 'NSE', { ltp: 812.5, depth: DEPTH })
    expect(within(sheet).getByRole('table')).toHaveTextContent('812.45')
  })

  it('ages the book from its last change, and calls it stale once the socket is down', async () => {
    fakeClock()
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderPage()
    const sheet = await openSheet(user, /^SBIN/, 'SBIN')
    tick('SBIN', 'NSE', { ltp: 812.5, depth: DEPTH })

    // The last price keeps moving; the book does not.
    for (let second = 0; second < 12; second += 1) {
      await pass(1000)
      tick('SBIN', 'NSE', { ltp: 812.5 + (second % 2) / 20 })
    }
    const age = () => sheet.querySelector('[data-depth-age]')
    expect(age()).toHaveAttribute('data-depth-age', 'old')
    expect(age()).toHaveTextContent(/^Updated 1[12]s ago$/)
    expect(within(sheet).getByRole('table')).not.toHaveAttribute('data-stale')

    socketDown()
    frame()
    expect(age()).toHaveAttribute('data-depth-age', 'stale')
    expect(age()).toHaveTextContent(/^Stale · updated 1[12]s ago$/)
    expect(within(sheet).getByRole('table')).toHaveAttribute('data-stale', 'true')
  })

  it("says how the sheet's own instrument stands, not the list's", async () => {
    const user = userEvent.setup()
    const { container } = renderPage()
    await screen.findByRole('button', { name: /^NIFTY/ })
    tick('SBIN', 'NSE', { ltp: 815 })
    expect(statusLine(container)).toHaveTextContent('Real-time')

    const sheet = await openSheet(user, /^NIFTY/, 'NIFTY')
    // NIFTY has its snapshot and no tick yet.
    expect(sheet.querySelector('[data-feed]')).toHaveTextContent(/^Updated \d+s ago$/)
  })

  it('opens the chart screen for the instrument', async () => {
    const user = userEvent.setup()
    renderPage()
    await openSheet(user, /^SBIN/, 'SBIN')
    await user.click(screen.getByRole('link', { name: 'Chart' }))
    expect(await screen.findByText('Chart of SBIN on NSE')).toBeInTheDocument()
    expect(where()).toHaveTextContent('/chart/NSE/SBIN')
  })

  it('gives an index its chart and option chain, but no ticket and no depth', async () => {
    const user = userEvent.setup()
    renderPage()
    const sheet = await openSheet(user, /^NIFTY/, 'NIFTY')

    expect(await within(sheet).findByRole('link', { name: 'Option chain' })).toHaveAttribute(
      'href',
      '/optionchain?exchange=NFO&underlying=NIFTY'
    )
    expect(within(sheet).queryByRole('button', { name: 'BUY' })).toBeNull()
    expect(within(sheet).queryByRole('table')).toBeNull()
    expect(within(sheet).queryByRole('group', { name: 'The ticket opens with' })).toBeNull()
    expect(feed.live()).not.toContain('NSE_INDEX:NIFTY:Depth')
  })

  it('has no option chain for a share without options', async () => {
    const user = userEvent.setup()
    remote.getUnderlyings.mockResolvedValue({ status: 'success', underlyings: ['NIFTY'] })
    renderPage()
    const sheet = await openSheet(user, /^SBIN/, 'SBIN')

    await waitFor(() => expect(remote.getUnderlyings).toHaveBeenCalled())
    await settle()
    expect(within(sheet).queryByRole('link', { name: 'Option chain' })).toBeNull()
  })

  it('takes the instrument out of the list', async () => {
    const user = userEvent.setup()
    renderPage(['/dashboard', '/watchlist'])
    await openSheet(user, /^SBIN/, 'SBIN')
    await user.click(screen.getByRole('button', { name: 'Remove from Main' }))

    expect(server.api.removeItem).toHaveBeenCalledWith(1, 11)
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'SBIN' })).toBeNull())
    await waitFor(() => expect(screen.queryByRole('button', { name: /^SBIN/ })).toBeNull())
    expect(where()).toHaveTextContent(/^\/watchlist$/)
    back()
    expect(await screen.findByText('Dashboard page')).toBeInTheDocument()
  })
})

describe('Watchlist and the Back button', () => {
  it('closes the sheet on Back and stays on the watchlist', async () => {
    const user = userEvent.setup()
    renderPage(['/dashboard', '/watchlist'])
    await openSheet(user, /^SBIN/, 'SBIN')

    back()
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'SBIN' })).toBeNull())
    expect(where()).toHaveTextContent(/^\/watchlist$/)
    // The rows stream on; only the sheet's depth was let go.
    expect(feed.live()).toEqual(['NSE:SBIN:LTP', 'NSE_INDEX:NIFTY:LTP'])

    back()
    expect(await screen.findByText('Dashboard page')).toBeInTheDocument()
  })

  it('leaves the same history when the sheet is closed by its button', async () => {
    const user = userEvent.setup()
    renderPage(['/dashboard', '/watchlist'])
    const sheet = await openSheet(user, /^SBIN/, 'SBIN')

    await user.click(within(sheet).getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(where()).toHaveTextContent(/^\/watchlist$/))
    back()
    expect(await screen.findByText('Dashboard page')).toBeInTheDocument()
  })

  it('cancels the ticket on Back, back to the list rather than the sheet', async () => {
    const user = userEvent.setup()
    renderPage(['/dashboard', '/watchlist'])
    const sheet = await openSheet(user, /^SBIN/, 'SBIN')
    const buy = within(sheet).getByRole('button', { name: 'BUY' })
    await waitFor(() => expect(buy).toBeEnabled())
    await user.click(buy)
    expect(screen.getByRole('region', { name: 'Order ticket' })).toBeInTheDocument()

    back()
    await waitFor(() => expect(screen.queryByRole('region', { name: 'Order ticket' })).toBeNull())
    expect(screen.queryByRole('dialog', { name: 'SBIN' })).toBeNull()
    expect(where()).toHaveTextContent(/^\/watchlist$/)
    back()
    expect(await screen.findByText('Dashboard page')).toBeInTheDocument()
  })

  it('closes the search and a list dialog on Back', async () => {
    const user = userEvent.setup()
    renderPage(['/dashboard', '/watchlist'])
    await screen.findByRole('tab', { name: /Main/ })

    await user.click(screen.getByRole('button', { name: 'Add' }))
    expect(screen.getByRole('dialog', { name: 'Add to Main' })).toBeInTheDocument()
    back()
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Add to Main' })).toBeNull())

    await openMenu(user, 'Delete list')
    expect(screen.getByRole('dialog', { name: 'Delete “Main”?' })).toBeInTheDocument()
    back()
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(server.api.remove).not.toHaveBeenCalled()
    expect(where()).toHaveTextContent(/^\/watchlist$/)
  })

  it('closes a sheet it was linked to in place, so Back still leaves for the page before', async () => {
    const user = userEvent.setup()
    renderPage(['/dashboard', '/watchlist?item=11'])
    const sheet = await screen.findByRole('dialog', { name: 'SBIN' })

    await user.click(within(sheet).getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(where()).toHaveTextContent(/^\/watchlist$/))
    back()
    expect(await screen.findByText('Dashboard page')).toBeInTheDocument()
  })

  it('drops what it cannot show: a symbol not in the list, a ticket with no order', async () => {
    renderPage(['/watchlist?item=999'])
    await screen.findByRole('tab', { name: /Main/ })
    await waitFor(() => expect(where()).toHaveTextContent(/^\/watchlist$/))
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('does not reopen a ticket with the page: a ticket opens only from a tap', async () => {
    const order = {
      item: MAIN.items[0],
      action: 'BUY',
      contract: { lotSize: 750, tickSize: 0.05 },
      product: 'MIS',
    }
    renderPage([
      '/watchlist',
      { pathname: '/watchlist', search: '?sheet=order', state: { sdOverlay: true, order } },
    ])
    await screen.findByRole('tab', { name: /Main/ })
    await waitFor(() => expect(where()).toHaveTextContent(/^\/watchlist$/))
    expect(screen.queryByRole('region', { name: 'Order ticket' })).toBeNull()
  })
})

describe('Watchlist access to prices', () => {
  afterEach(() => {
    useAuthStore.setState({ apiKey: 'key', sessionChecked: true, brokerSessionExpired: false })
  })

  it('still checking: a quiet line, never the API key message', async () => {
    useAuthStore.setState({ apiKey: null, sessionChecked: false, brokerSessionExpired: false })
    renderPage()
    expect(await screen.findByText('Checking your login')).toBeInTheDocument()
    expect(screen.queryByText(/API key/)).toBeNull()
  })

  it('Upstox not logged in today: says so, with Auto login and Dashboard', async () => {
    useAuthStore.setState({ apiKey: null, sessionChecked: true, brokerSessionExpired: true })
    renderPage()
    expect(await screen.findByText(/Upstox is not logged in today/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Auto login' })).toBeInTheDocument()
    expect(screen.queryByText(/API key/)).toBeNull()
  })

  it('no API key: the existing message and link', async () => {
    useAuthStore.setState({ apiKey: null, sessionChecked: true, brokerSessionExpired: false })
    renderPage()
    expect(await screen.findByText('Prices and search need an API key.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Create one under API Key' })).toBeInTheDocument()
  })

  it('ready: no notice', async () => {
    useAuthStore.setState({ apiKey: 'key', sessionChecked: true, brokerSessionExpired: false })
    renderPage()
    expect(await screen.findByRole('heading', { level: 1 })).toBeInTheDocument()
    expect(document.querySelector('[data-access]')).toBeNull()
  })
})

describe('Watchlist market alerts (M10.2)', () => {
  it('swaps the sheet for the alert form, the snapped live price its hint; Back returns to the list', async () => {
    const user = userEvent.setup()
    renderPage(['/dashboard', '/watchlist'])
    const sheet = await openSheet(user, /^SBIN/, 'SBIN')
    await waitFor(() => expect(remote.contractOf).toHaveBeenCalled())

    await user.click(within(sheet).getByRole('button', { name: 'Set alert' }))
    const form = await screen.findByRole('dialog', { name: 'New alert' })
    expect(where()).toHaveTextContent('/watchlist?sheet=alert')
    expect(screen.queryByRole('dialog', { name: 'SBIN' })).toBeNull()
    // Decision O12: the level starts empty, from a list as from the Alerts page.
    expect(within(form).getByLabelText('Price level')).toHaveValue('')
    expect(within(form).getByLabelText('Price level')).toHaveAttribute('placeholder', '812.40')
    expect(within(form).getByLabelText('Check')).toHaveValue('crosses_above')

    back()
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'New alert' })).toBeNull())
    expect(where()).toHaveTextContent(/^\/watchlist$/)
    back()
    expect(await screen.findByText('Dashboard page')).toBeInTheDocument()
  })

  it('gives the form the contract’s tick, so a level off it says where it is met', async () => {
    const user = userEvent.setup()
    renderPage(['/dashboard', '/watchlist'])
    const sheet = await openSheet(user, /^SBIN/, 'SBIN')
    await waitFor(() => expect(remote.contractOf).toHaveBeenCalled())
    await user.click(within(sheet).getByRole('button', { name: 'Set alert' }))
    const form = await screen.findByRole('dialog', { name: 'New alert' })

    await user.clear(within(form).getByLabelText('Price level'))
    await user.type(within(form).getByLabelText('Price level'), '812.43')
    expect(within(form).getByText('Checks at ₹812.45 (nearest tick)')).toBeInTheDocument()
  })

  it('sets one on a currency contract as on any other', async () => {
    server.state.lists.push({
      id: 3,
      name: 'FX',
      position: 2,
      items: [{ id: 31, symbol: 'USDINR28OCT36FUT', exchange: 'CDS', position: 0 }],
    })
    localStorage.setItem(OPEN_LIST_KEY, '3')
    const user = userEvent.setup()
    renderPage()
    await user.click(await screen.findByRole('button', { name: /^USDINR FUT/ }))

    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Set alert' }))
    const form = await screen.findByRole('dialog', { name: 'New alert' })
    expect(within(form).getByText('USDINR FUT')).toBeInTheDocument()
    expect(within(form).queryByRole('alert')).toBeNull()
  })

  it('offers no alert on an exchange market alerts do not cover, and says why', async () => {
    server.state.lists.push({
      id: 3,
      name: 'Spices',
      position: 2,
      items: [{ id: 31, symbol: 'JEERAUNJHA20OCT36FUT', exchange: 'NCDEX', position: 0 }],
    })
    localStorage.setItem(OPEN_LIST_KEY, '3')
    const user = userEvent.setup()
    renderPage()
    await user.click(await screen.findByRole('button', { name: /^JEERAUNJHA FUT/ }))
    const sheet = screen.getByRole('dialog')

    const set = within(sheet).getByRole('button', { name: 'Set alert' })
    expect(set).toHaveAttribute('aria-disabled', 'true')
    await user.click(set)
    expect(screen.queryByRole('dialog', { name: 'New alert' })).toBeNull()
    expect(
      within(sheet).getByText(
        'Market alerts work on NSE and BSE shares, indices, futures and options, and on MCX and currency contracts.'
      )
    ).toBeVisible()
  })

  it('saves once, then says the alert is set, with View to it', async () => {
    alerting.create.mockReset().mockResolvedValue({
      id: 77,
      symbol: 'SBIN',
      exchange: 'NSE',
      words: { condition: 'Crosses above ₹812.40', meta: 'Once', checks_at: null },
    })
    for (const fn of Object.values(alerting.toasts)) fn.mockReset()
    const user = userEvent.setup()
    renderPage(['/dashboard', '/watchlist'])
    const sheet = await openSheet(user, /^SBIN/, 'SBIN')
    await user.click(within(sheet).getByRole('button', { name: 'Set alert' }))
    const form = await screen.findByRole('dialog', { name: 'New alert' })

    // O12: the level starts empty; he types the price the hint shows.
    await user.type(within(form).getByLabelText('Price level'), '812.40')
    await user.dblClick(within(form).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(alerting.toasts.success).toHaveBeenCalledTimes(1))
    expect(alerting.create).toHaveBeenCalledTimes(1)
    expect(alerting.create.mock.calls[0][0]).toMatchObject({
      symbol: 'SBIN',
      exchange: 'NSE',
      params: { op: 'crosses_above', level: '812.40', source: 'ltp' },
    })
    const [title, options] = alerting.toasts.success.mock.calls[0]
    expect(title).toBe('Alert set: SBIN')
    expect(options.description).toBe('Crosses above ₹812.40')
    await waitFor(() => expect(where()).toHaveTextContent(/^\/watchlist$/))

    act(() => options.action.onClick())
    expect(where()).toHaveTextContent('/market-alerts?alert=77')
  })

  it('takes no tap in the first half second the form is open', async () => {
    alerting.create.mockReset().mockResolvedValue({
      id: 78,
      symbol: 'SBIN',
      exchange: 'NSE',
      words: { condition: '', meta: '', checks_at: null },
    })
    const user = userEvent.setup()
    renderPage()
    const sheet = await openSheet(user, /^SBIN/, 'SBIN')
    // The guard reads the clock: hold it still, so a slow machine cannot end the half second early.
    OPEN_GUARD.ms = 500
    vi.useFakeTimers({ toFake: ['Date'] })
    const opened = Date.now()
    await user.click(within(sheet).getByRole('button', { name: 'Set alert' }))
    const form = await screen.findByRole('dialog', { name: 'New alert' })

    await user.click(within(form).getByRole('button', { name: 'Save' }))
    expect(alerting.create).not.toHaveBeenCalled()

    vi.setSystemTime(opened + 600)
    await user.click(within(form).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(alerting.create).toHaveBeenCalledTimes(1))
  })

  it('does not reopen an alert form with the page: it opens only from a tap', async () => {
    const alert = { symbol: 'SBIN', exchange: 'NSE', tick: 0.05, price: 812.4 }
    renderPage([
      '/watchlist',
      { pathname: '/watchlist', search: '?sheet=alert', state: { sdOverlay: true, alert } },
    ])
    await screen.findByRole('tab', { name: /Main/ })
    await waitFor(() => expect(where()).toHaveTextContent(/^\/watchlist$/))
    expect(screen.queryByRole('dialog', { name: 'New alert' })).toBeNull()
  })
})

describe('an expired contract in a list (M8.2 TD1)', () => {
  // 23 Nov 2026: the put expired on 3 Nov and the master no longer lists it.
  const TODAY = Date.parse('2026-11-23T11:20:00+05:30')
  const EXPIRED = { id: 13, symbol: 'NIFTY03NOV2622700PE', exchange: 'NFO', position: 2 }
  /** What the server's master does not list. */
  const unlisted = new Set<string>()
  /** Every symbol the page asked a quote for, in order. */
  const asked = () =>
    remote.getMultiQuotes.mock.calls.flatMap(([, symbols]) =>
      (symbols as Array<{ symbol: string }>).map((each) => each.symbol)
    )

  beforeEach(() => {
    server.state.lists[0].items.push({ ...EXPIRED })
    unlisted.clear()
    unlisted.add(EXPIRED.symbol)
    // The server, as `get_multiquotes_with_auth` answers: an error entry for a symbol its master
    // lacks, and 400 naming them when it lists none of the call.
    remote.getMultiQuotes.mockImplementation(
      (key: string, symbols: Array<{ symbol: string; exchange: string }>) => {
        const listed = symbols.filter((each) => !unlisted.has(each.symbol))
        if (listed.length === 0)
          return Promise.reject(
            Object.assign(new Error('Request failed with status code 400'), {
              response: { status: 400, data: { status: 'error', invalid_symbols: symbols } },
            })
          )
        return answer(key, listed)
      }
    )
    fakeClock()
    vi.setSystemTime(TODAY)
  })

  it('says when it expired, is never read or followed, and never raises the notice', async () => {
    renderPage()
    const row = await screen.findByRole('button', { name: /^NIFTY 22700 PE/ })
    await screen.findByText('812.40')
    expect(row).toHaveTextContent('Expired on 3 Nov 2026')
    expect(row).not.toHaveTextContent('No price yet')
    // v0.17.0 review L2: its name and date wrap rather than being cut, and "3 Nov 2026" stays whole.
    expect(within(row).getByText('3 Nov 2026')).toHaveClass('whitespace-nowrap')
    expect(within(row).getByText('NIFTY 22700 PE')).toHaveClass('break-words')
    expect(within(row).getByText('NIFTY 22700 PE')).not.toHaveClass('truncate')
    // The other rows tick, so the expired one would be the only quiet row a re-sync asks for.
    for (let i = 0; i < 8; i += 1) {
      tick('SBIN', 'NSE', { ltp: 812 + i })
      tick('NIFTY', 'NSE_INDEX', { ltp: 25_874 + i })
      await pass(20_000)
    }
    expect(screen.queryByText(/Prices could not be refreshed/)).toBeNull()
    act(() => feed.setState({ connectionEpoch: 2 }))
    await settle()
    expect(asked()).toContain('SBIN')
    expect(asked()).not.toContain(EXPIRED.symbol)
    expect(feed.live().some((key) => key.includes(EXPIRED.symbol))).toBe(false)
    expect(screen.queryByText(/Prices could not be refreshed/)).toBeNull()
    expect(screen.queryByText(/Prices are not available/)).toBeNull()
  })

  it('follows a contract on its expiry day until the server says its master no longer lists it', async () => {
    const DUE = { id: 14, symbol: 'NIFTY23NOV2625900CE', exchange: 'NFO', position: 3 }
    server.state.lists[0].items.push({ ...DUE })
    unlisted.add(DUE.symbol)
    renderPage()
    const row = await screen.findByRole('button', { name: /^NIFTY 25900 CE/ })
    await screen.findByText('812.40')
    expect(feed.live()).toContain(`NFO:${DUE.symbol}:LTP`)
    for (let i = 0; i < 8; i += 1) {
      tick('SBIN', 'NSE', { ltp: 812 + i })
      tick('NIFTY', 'NSE_INDEX', { ltp: 25_874 + i })
      await pass(20_000)
    }
    // The quiet re-sync asked for it alone and the server refused it: it has expired today.
    expect(row).toHaveTextContent('Expired on 23 Nov 2026')
    expect(feed.live().some((key) => key.includes(DUE.symbol))).toBe(false)
    expect(screen.queryByText(/Prices could not be refreshed/)).toBeNull()
    // v0.17.0 review M2: refused on its own expiry day, it may only have been missing while the
    // morning login replaced the contract list, so it is asked again two minutes after the
    // refusal (about 60 s in) and every two minutes after that, never sooner; a reconnect does not
    // ask for it, and while the server still refuses it, it stays expired.
    const asks = () => asked().filter((symbol) => symbol === DUE.symbol).length
    act(() => feed.setState({ connectionEpoch: 2 }))
    await settle()
    let seen = asks()
    const times: number[] = []
    for (let step = 0; step < 60; step += 1) {
      await pass(5_000)
      if (asks() > seen) times.push(Date.now())
      seen = asks()
    }
    expect(times.length).toBeGreaterThanOrEqual(2)
    for (let i = 1; i < times.length; i += 1) {
      expect(times[i] - times[i - 1]).toBeGreaterThanOrEqual(120_000)
      expect(times[i] - times[i - 1]).toBeLessThanOrEqual(125_000)
    }
    expect(row).toHaveTextContent('Expired on 23 Nov 2026')
    expect(screen.queryByText(/Prices could not be refreshed/)).toBeNull()
  })

  it('reads a contract on its expiry day again once the contract list is back (review M2)', async () => {
    const DUE = { id: 14, symbol: 'NIFTY23NOV2625900CE', exchange: 'NFO', position: 3 }
    server.state.lists[0].items.push({ ...DUE })
    unlisted.add(DUE.symbol)
    renderPage()
    const row = await screen.findByRole('button', { name: /^NIFTY 25900 CE/ })
    await screen.findByText('812.40')
    for (let i = 0; i < 4; i += 1) {
      tick('SBIN', 'NSE', { ltp: 812 + i })
      tick('NIFTY', 'NSE_INDEX', { ltp: 25_874 + i })
      await pass(20_000)
    }
    // Refused while the list was being replaced: it reads expired for now.
    expect(row).toHaveTextContent('Expired on 23 Nov 2026')
    unlisted.delete(DUE.symbol)
    for (let i = 0; i < 6; i += 1) {
      tick('SBIN', 'NSE', { ltp: 812 + i })
      tick('NIFTY', 'NSE_INDEX', { ltp: 25_874 + i })
      await pass(20_000)
    }
    expect(row).not.toHaveTextContent('Expired')
    expect(feed.live()).toContain(`NFO:${DUE.symbol}:LTP`)
  })

  it('opens a sheet that says so and asks before it removes the row', async () => {
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    renderPage()
    const sheet = await openSheet(user, /^NIFTY 22700 PE/, 'NIFTY 22700 PE')
    expect(sheet).toHaveTextContent('Expired on 3 Nov 2026')
    expect(sheet).toHaveTextContent('It is no longer quoted or traded. Remove it from Main?')
    expect(within(sheet).queryByRole('button', { name: /^(Buy|Sell)/ })).toBeNull()
    await user.click(within(sheet).getByRole('button', { name: 'Keep it' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(server.api.removeItem).not.toHaveBeenCalled()

    const again = await openSheet(user, /^NIFTY 22700 PE/, 'NIFTY 22700 PE')
    await user.click(within(again).getByRole('button', { name: 'Remove' }))
    await settle()
    expect(server.api.removeItem).toHaveBeenCalledTimes(1)
    expect(server.api.removeItem).toHaveBeenCalledWith(1, EXPIRED.id)
  })
})
