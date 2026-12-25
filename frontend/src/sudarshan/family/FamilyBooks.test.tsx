// SUDARSHAN P6 D4: the viewer's Dashboard, Positions and Holdings screens, through the real
// components with a fake service. Synthetic rows only.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MarketDataProvider } from '@/contexts/MarketDataContext'
import { PRICE_SCALE, QTY_SCALE } from '@/sudarshan/portfolio/types'
import { getFamilyManager, resetFamilyManagerForTests } from './familyManager'
import FamilyDashboard from './pages/FamilyDashboard'
import FamilyHoldings from './pages/FamilyHoldings'
import FamilyPositions from './pages/FamilyPositions'
import { bookOf, FakeSocket, ok, routeFetch } from './testing/fixtures'

const px = (rupees: number) => Math.round(rupees * PRICE_SCALE)
const qty = (units: number) => Math.round(units * QTY_SCALE)

const FULL_POSITION = {
  exchange: 'NSE',
  symbol: 'SYNTH',
  product: 'MIS',
  qty_u: qty(10),
  avg_price_u: px(100),
  last_price_u: px(105),
  pnl_paise: 5_000,
  multiplier: 1,
}
const MASKED_POSITION = {
  exchange: 'NSE',
  symbol: 'MASKD',
  product: 'MIS',
  side: 'long',
  last_price_u: px(205),
  close_price_u: px(200),
}
const FULL_HOLDING = {
  exchange: 'NSE',
  symbol: 'HELDX',
  qty_u: qty(4),
  avg_price_u: px(50),
  last_price_u: px(55),
  close_price_u: px(54),
  pnl_paise: 2_000,
}
const MASKED_HOLDING = {
  exchange: 'NSE',
  symbol: 'HIDDX',
  last_price_u: px(80),
  close_price_u: px(79),
}

function mount(path: string, element: React.ReactNode, route = '/family/positions') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MarketDataProvider manager={getFamilyManager()}>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path={route} element={element} />
          </Routes>
        </MemoryRouter>
      </MarketDataProvider>
    </QueryClientProvider>
  )
}

beforeEach(() => {
  FakeSocket.reset()
  vi.stubGlobal('WebSocket', FakeSocket)
  window.localStorage.clear()
})

afterEach(() => {
  cleanup()
  resetFamilyManagerForTests()
  vi.unstubAllGlobals()
})

const FORBIDDEN = /^(exit|exit all|add|buy|buy more|sell|place|cancel|modify|square)/i

describe('Positions', () => {
  it('shows a masked row as Hidden, never as 0, and keeps its price', async () => {
    routeFetch({
      '/family/api/books/positions': ok(
        bookOf('positions', [MASKED_POSITION], { hidden: ['pnl', 'qty'] })
      ),
    })
    mount('/family/positions', <FamilyPositions />)
    const total = await screen.findByTestId('positions-total')
    expect(total.textContent).toContain('Hidden')
    const card = await screen.findByRole('button', { name: /MASKD/ })
    expect(card.textContent).toContain('Hidden')
    expect(card.textContent).toContain('205')
    expect(card.textContent).not.toMatch(/(^|[^\d.,])0(\.00)?($|[^\d])/)
    expect(card.textContent).toContain('LONG')
  })

  // SUDARSHAN M2.8 (GA10.7): without quantities a member still sees which way each position
  // faces, as a word and a sign, never the colour alone, and still no quantity.
  it('says long or short with a sign where the quantity is hidden', async () => {
    const short = { ...MASKED_POSITION, symbol: 'SHRTX', side: 'short' }
    routeFetch({
      '/family/api/books/positions': ok(
        bookOf('positions', [MASKED_POSITION, short], { hidden: ['pnl', 'qty'] })
      ),
    })
    mount('/family/positions', <FamilyPositions />)
    const long = await screen.findByRole('button', { name: /MASKD/ })
    const longSide = long.querySelector('[data-side]')
    expect(longSide?.getAttribute('data-side')).toBe('LONG')
    expect(longSide?.textContent).toBe('+LONG')
    const shortCard = await screen.findByRole('button', { name: /SHRTX/ })
    const shortSide = shortCard.querySelector('[data-side]')
    expect(shortSide?.getAttribute('data-side')).toBe('SHORT')
    expect(shortSide?.textContent).toBe('\u2212SHORT')
    for (const card of [long, shortCard]) expect(card.textContent).not.toMatch(/\d+\s*(LONG|SHORT)/)
  })

  it('shows figures for a row the mask leaves', async () => {
    routeFetch({ '/family/api/books/positions': ok(bookOf('positions', [FULL_POSITION])) })
    mount('/family/positions', <FamilyPositions />)
    const total = await screen.findByTestId('positions-total')
    expect(total.textContent).toContain('50.00')
    expect(total.querySelector('[data-hidden]')).toBeNull()
  })

  it('has no action by accessible name, and no link out to an owner page', async () => {
    routeFetch({ '/family/api/books/positions': ok(bookOf('positions', [FULL_POSITION])) })
    mount('/family/positions', <FamilyPositions />)
    await screen.findByRole('button', { name: /SYNTH/ })
    for (const button of screen.getAllByRole('button')) {
      expect(button.getAttribute('aria-label') ?? button.textContent ?? '').not.toMatch(FORBIDDEN)
    }
    expect(screen.queryAllByRole('link')).toHaveLength(0)
    // and the sheet it opens has none either
    await userEvent.click(screen.getByRole('button', { name: /SYNTH/ }))
    const sheet = await screen.findByRole('dialog')
    for (const button of within(sheet).getAllByRole('button')) {
      expect(button.getAttribute('aria-label') ?? button.textContent ?? '').not.toMatch(FORBIDDEN)
    }
    expect(within(sheet).queryAllByRole('link')).toHaveLength(0)
  })

  // N17.3 (design F15): the card says what protects it, from the orders the member may see,
  // read through the viewer's own route and never sent anywhere. Fails on the old card.
  const STOP = {
    order_id: '261208000000041',
    exchange: 'NSE',
    symbol: 'SYNTH',
    product: 'MIS',
    order_type: 'SL',
    transaction_type: 'SELL',
    status: 'trigger pending',
    qty_u: qty(10),
    filled_qty_u: 0,
    pending_qty_u: qty(10),
    trigger_price_u: px(95),
    price_u: px(94.5),
    placed_at: Date.now() - 60_000,
  }

  it("says each position's stop from the member's orders, and reads them with a GET only", async () => {
    const router = routeFetch({
      '/family/api/books/positions': ok(bookOf('positions', [FULL_POSITION])),
      '/family/api/books/orders': ok(bookOf('orders', [STOP])),
    })
    mount('/family/positions', <FamilyPositions />)
    const card = await screen.findByRole('button', { name: /SYNTH/ })
    await waitFor(() =>
      expect(card.querySelector('[data-cover]')?.textContent).toBe('Stop ₹95.00 for 10')
    )
    expect(card.querySelector('[data-cover] svg')).not.toBeNull() // a sign beside the words
    expect(router.calls.every((call) => call.method === 'GET')).toBe(true)
    expect(router.urls().filter((url) => !url.startsWith('/family/api/'))).toEqual([])
    for (const button of screen.getAllByRole('button')) {
      expect(button.getAttribute('aria-label') ?? button.textContent ?? '').not.toMatch(FORBIDDEN)
    }
  })

  it('says No stop when none works, and nothing where orders are not shared', async () => {
    routeFetch({
      '/family/api/books/positions': ok(bookOf('positions', [FULL_POSITION])),
      '/family/api/books/orders': ok(bookOf('orders', [{ ...STOP, status: 'cancelled' }])),
    })
    const first = mount('/family/positions', <FamilyPositions />)
    const card = await screen.findByRole('button', { name: /SYNTH/ })
    await waitFor(() => expect(card.querySelector('[data-cover]')?.textContent).toBe('No stop'))
    first.unmount()
    const router = routeFetch({
      '/family/api/books/positions': ok(
        bookOf('positions', [FULL_POSITION], { hidden: ['orders'] })
      ),
      '/family/api/books/orders': ok(bookOf('orders', [STOP])),
    })
    mount('/family/positions', <FamilyPositions />)
    const hidden = await screen.findByRole('button', { name: /SYNTH/ })
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(hidden.querySelector('[data-cover]')).toBeNull()
    expect(router.urls().some((url) => url.includes('/books/orders'))).toBe(false)
  })

  it('ignores ?act=exit in the address: no sheet, nothing sent', async () => {
    const router = routeFetch({
      '/family/api/books/positions': ok(bookOf('positions', [FULL_POSITION])),
    })
    mount('/family/positions?act=exit&row=NSE:SYNTH:MIS', <FamilyPositions />)
    await screen.findByRole('button', { name: /SYNTH/ })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(router.calls.every((call) => call.method === 'GET')).toBe(true)
    expect(router.urls().every((url) => url.startsWith('/family/api/'))).toBe(true)
  })

  it('reads nothing from an owner endpoint', async () => {
    const router = routeFetch({
      '/family/api/books/positions': ok(bookOf('positions', [FULL_POSITION])),
    })
    mount('/family/positions', <FamilyPositions />)
    await screen.findByRole('button', { name: /SYNTH/ })
    expect(router.urls().filter((url) => !url.startsWith('/family/api/'))).toEqual([])
  })

  it('says so, in the service words, when the read is not fresh', async () => {
    routeFetch({
      '/family/api/books/positions': ok(
        bookOf('positions', [FULL_POSITION], {
          state: 'unreachable',
          words: 'The account cannot be read right now; prices still move.',
        })
      ),
    })
    mount('/family/positions', <FamilyPositions />)
    expect(await screen.findByText(/cannot be read right now/)).toBeTruthy()
  })

  it('never says Live for a feed that is not delivering', async () => {
    routeFetch({ '/family/api/books/positions': ok(bookOf('positions', [FULL_POSITION])) })
    mount('/family/positions', <FamilyPositions />)
    await screen.findByRole('button', { name: /SYNTH/ })
    expect(screen.queryByText(/^Live$/)).toBeNull()
  })

  it('refetches the part when the service says it read it again', async () => {
    const router = routeFetch({
      '/family/api/books/positions': ok(bookOf('positions', [FULL_POSITION])),
    })
    mount('/family/positions', <FamilyPositions />)
    await screen.findByRole('button', { name: /SYNTH/ })
    const before = router.urls().filter((url) => url.includes('/books/positions')).length
    await waitFor(() => expect(FakeSocket.instances.length).toBeGreaterThan(0))
    act(() => {
      FakeSocket.last().open()
      FakeSocket.last().say({ type: 'book', part: 'positions', read_at: Date.now() })
    })
    await waitFor(() =>
      expect(router.urls().filter((url) => url.includes('/books/positions')).length).toBe(
        before + 1
      )
    )
  })

  it('labels a stopped feed instead of showing old prices as current', async () => {
    routeFetch({ '/family/api/books/positions': ok(bookOf('positions', [FULL_POSITION])) })
    mount('/family/positions', <FamilyPositions />)
    await screen.findByRole('button', { name: /SYNTH/ })
    await waitFor(() => expect(FakeSocket.instances.length).toBeGreaterThan(0))
    act(() => {
      FakeSocket.last().open()
      FakeSocket.last().say({ type: 'feed_state', state: 'closed', since: Date.now() })
    })
    // the status line says it, and (review L4) so does the read stamp
    await waitFor(() =>
      expect(screen.getAllByText(/market closed|not real-time|closed/i).length).toBeGreaterThan(0)
    )
    expect(screen.queryByText(/^Live$/)).toBeNull()
  })

  it('past the symbol cap a row says it is not real-time', async () => {
    const rows = Array.from({ length: 151 }, (_, i) => ({
      ...FULL_POSITION,
      symbol: `SYN${String(i).padStart(3, '0')}`,
    }))
    routeFetch({ '/family/api/books/positions': ok(bookOf('positions', rows)) })
    const { container } = mount('/family/positions', <FamilyPositions />)
    await waitFor(() => expect(container.querySelectorAll('[data-position]').length).toBe(151), {
      timeout: 10_000,
    })
    const rowOf = (symbol: string) =>
      container.querySelector(`[data-position="NSE:${symbol}:MIS"]`)?.textContent ?? ''
    expect(rowOf('SYN150')).toContain('Not real-time')
    expect(rowOf('SYN149')).not.toContain('Not real-time')
    expect(rowOf('SYN000')).not.toContain('Not real-time')
  }, 20_000)
})

describe('Holdings', () => {
  it('shows a masked holding as Hidden and never as 0', async () => {
    routeFetch({
      '/family/api/books/holdings': ok(
        bookOf('holdings', [MASKED_HOLDING], { hidden: ['pnl', 'qty'] })
      ),
    })
    mount('/family/holdings', <FamilyHoldings />, '/family/holdings')
    const card = await screen.findByRole('button', { name: /HIDDX/ })
    expect(card.textContent).toContain('Hidden')
    expect(card.textContent).toContain('80')
    expect(screen.getByTestId('holdings-value').textContent).toContain('Hidden')
  })

  it('with quantities shown and P&L hidden, shows no value, invested or day change (H1)', async () => {
    // As an older server would leave it: the average is still in the row.
    const costly = { ...FULL_HOLDING, symbol: 'COSTX', pnl_paise: undefined }
    routeFetch({
      '/family/api/books/holdings': ok(bookOf('holdings', [costly], { hidden: ['pnl'] })),
    })
    mount('/family/holdings', <FamilyHoldings />, '/family/holdings')
    const card = await screen.findByRole('button', { name: /COSTX/ })
    expect(card.textContent).toContain('Qty 4')
    expect(card.textContent).toMatch(/Avg\s*Hidden/)
    expect(card.textContent).toMatch(/Value\s*Hidden/)
    expect(screen.getByTestId('holdings-value').textContent).toContain('Hidden')
    const header = screen.getByTestId('holdings-value').closest('section') as HTMLElement
    for (const label of ['Invested', 'Overall P&L', "Day's change"]) {
      const term = within(header).getByText(label)
      expect(term.nextElementSibling?.textContent).toContain('Hidden')
    }
    // 4 x 55 = 220 now, 4 x 50 = 200 invested, 4 x (55 - 54) = 4 today: none of them anywhere
    expect(document.body.textContent).not.toMatch(/220\.00|200\.00|₹4\.00/)
    await userEvent.click(card)
    const sheet = await screen.findByRole('dialog')
    for (const label of ['Average price', 'Invested', 'Current value', 'Day’s change']) {
      const term = within(sheet).getByText(label)
      expect(term.parentElement?.textContent).toContain('Hidden')
    }
  })

  it('shows value, invested and P&L where the mask leaves them', async () => {
    routeFetch({ '/family/api/books/holdings': ok(bookOf('holdings', [FULL_HOLDING])) })
    mount('/family/holdings', <FamilyHoldings />, '/family/holdings')
    await screen.findByRole('button', { name: /HELDX/ })
    expect(screen.getByTestId('holdings-value').textContent).toContain('220.00')
  })

  it('says that an average is not known, and leaves the holding out of what went in', async () => {
    const received = { ...FULL_HOLDING, symbol: 'GIFTX', avg_price_u: 0, pnl_paise: 0 }
    routeFetch({
      '/family/api/books/holdings': ok(bookOf('holdings', [FULL_HOLDING, received])),
    })
    mount('/family/holdings', <FamilyHoldings />, '/family/holdings')
    const card = (await screen.findByText('GIFTX')).closest('li') as HTMLElement
    expect(card.textContent).toContain('Avg not known')
    expect(card.textContent).toContain('P&L not known')
    expect(card.textContent).not.toContain('Avg 0.00')
    const header = screen.getByTestId('holdings-value').closest('section') as HTMLElement
    expect(header.textContent).toContain('without 1 holding the broker gives no buying price for')
    await userEvent.click(within(card).getByRole('button'))
    const sheet = await screen.findByRole('dialog')
    expect(within(sheet).getAllByText('Not known')).toHaveLength(3)
  })

  it('has no Buy more and no Sell, in the list or the sheet', async () => {
    routeFetch({ '/family/api/books/holdings': ok(bookOf('holdings', [FULL_HOLDING])) })
    mount('/family/holdings?act=buy&row=NSE:HELDX', <FamilyHoldings />, '/family/holdings')
    await screen.findByRole('button', { name: /HELDX/ })
    expect(screen.queryByRole('dialog')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: /HELDX/ }))
    const sheet = await screen.findByRole('dialog')
    for (const button of within(sheet).getAllByRole('button')) {
      expect(button.getAttribute('aria-label') ?? button.textContent ?? '').not.toMatch(FORBIDDEN)
    }
    expect(within(sheet).queryAllByRole('link')).toHaveLength(0)
  })
})

describe('Dashboard', () => {
  const market = {
    feed: 'closed',
    since: null,
    indices: [
      {
        symbol: 'SYNIDX',
        exchange: 'NSE_INDEX',
        name: 'Synthetic Index',
        ltp: 1000,
        change: 1,
        change_percent: 0.1,
        close: 999,
        at: Date.now() - 60_000,
      },
    ],
  }

  it('shows the market strip and a hidden total for a masked member', async () => {
    routeFetch({
      '/family/api/market': ok(market),
      '/family/api/books/positions': ok(
        bookOf('positions', [MASKED_POSITION], { hidden: ['pnl', 'qty'] })
      ),
    })
    mount('/family', <FamilyDashboard />, '/family')
    expect(await screen.findByText('Synthetic Index')).toBeTruthy()
    const total = await screen.findByTestId('glance-total')
    expect(total.textContent).toContain('Hidden')
    expect(screen.queryByText(/^Live$/)).toBeNull()
  })

  it('shows the total for a member who may see it', async () => {
    routeFetch({
      '/family/api/market': ok(market),
      '/family/api/books/positions': ok(bookOf('positions', [FULL_POSITION])),
    })
    mount('/family', <FamilyDashboard />, '/family')
    const total = await screen.findByTestId('glance-total')
    await waitFor(() => expect(total.textContent).toContain('50.00'))
  })

  // Review M3 (v0.12.0): the glance was worked out from the read alone and never moved between
  // reads, under a Real-time line. Fails on the old screen: it never asked for SYNTH's ticks.
  it('moves the glance total with a tick newer than the read', async () => {
    routeFetch({
      '/family/api/market': ok({ ...market, feed: 'realtime' }),
      '/family/api/books/positions': ok(bookOf('positions', [FULL_POSITION])),
    })
    mount('/family', <FamilyDashboard />, '/family')
    const total = await screen.findByTestId('glance-total')
    await waitFor(() => expect(total.textContent).toContain('50.00'))
    await waitFor(() => expect(FakeSocket.instances.length).toBeGreaterThan(0))
    act(() => {
      FakeSocket.last().open()
      FakeSocket.last().say({ type: 'auth', status: 'success' })
    })
    // the screen follows the open position, not the indices alone
    await waitFor(() =>
      expect(FakeSocket.last().sent.some((sent) => sent.includes('"SYNTH"'))).toBe(true)
    )
    act(() => {
      FakeSocket.last().say({
        type: 'market_data',
        symbol: 'SYNTH',
        exchange: 'NSE',
        mode: 1,
        data: { ltp: 107, close: 100, ltt: Date.now(), timestamp: Date.now() },
      })
    })
    // 10 held at 100, read at 105 (P&L 50.00); a tick at 107 makes it 70.00
    await waitFor(() => expect(total.textContent).toContain('70.00'))
    expect(total.textContent).not.toContain('50.00')
  })

  it('does not follow a closed position, whose P&L is booked', async () => {
    routeFetch({
      '/family/api/market': ok(market),
      '/family/api/books/positions': ok(
        bookOf('positions', [{ ...FULL_POSITION, symbol: 'SHUTX', qty_u: 0, pnl_paise: 1_200 }])
      ),
    })
    mount('/family', <FamilyDashboard />, '/family')
    const total = await screen.findByTestId('glance-total')
    await waitFor(() => expect(total.textContent).toContain('12.00'))
    await waitFor(() => expect(FakeSocket.instances.length).toBeGreaterThan(0))
    act(() => {
      FakeSocket.last().open()
      FakeSocket.last().say({ type: 'auth', status: 'success' })
    })
    await waitFor(() =>
      expect(FakeSocket.last().sent.some((sent) => sent.includes('"SYNIDX"'))).toBe(true)
    )
    expect(FakeSocket.last().sent.some((sent) => sent.includes('"SHUTX"'))).toBe(false)
  })
})

// Review M4 (v0.12.0): "not shared", "portfolio off" and "cannot be read" came with no rows, and
// the screens said "No open positions", "No holdings" and "₹0.00": a zero that is not a zero. Each
// case fails on the old screens.
describe('a part that was not read is not an empty account', () => {
  const market = { feed: 'closed', since: null, indices: [] }
  const CASES = [
    ['not_shared', 'Not shared with you.'],
    ['portfolio_off', 'The portfolio service is switched off on the server.'],
    ['unreachable', 'The account cannot be read right now; prices still move.'],
  ] as const
  const unread = (part: 'positions' | 'holdings', state: string, words: string | null) =>
    ok(bookOf(part, [], { state: state as never, words, read_at: null }))
  const noZero = () => {
    const text = document.body.textContent ?? ''
    expect(text).not.toContain('No open positions')
    expect(text).not.toContain('No holdings')
    expect(text).not.toMatch(/₹\s?0(\.00)?/)
    expect(text).not.toMatch(/\b0 open/)
  }

  it.each(CASES)('Positions, %s: the service sentence is the card', async (state, words) => {
    routeFetch({ '/family/api/books/positions': unread('positions', state, words) })
    mount('/family/positions', <FamilyPositions />)
    expect((await screen.findByTestId('book-unread')).textContent).toBe(words)
    noZero()
  })

  it.each(CASES)('Holdings, %s: the service sentence is the card', async (state, words) => {
    routeFetch({ '/family/api/books/holdings': unread('holdings', state, words) })
    mount('/family/holdings', <FamilyHoldings />, '/family/holdings')
    expect((await screen.findByTestId('book-unread')).textContent).toBe(words)
    noZero()
  })

  it.each(
    CASES
  )('Dashboard, %s: no figure and no count, the sentence once', async (state, words) => {
    routeFetch({
      '/family/api/market': ok(market),
      '/family/api/books/positions': unread('positions', state, words),
    })
    mount('/family', <FamilyDashboard />, '/family')
    expect((await screen.findByTestId('glance-unread')).textContent).toBe(words)
    expect(screen.queryByTestId('glance-total')).toBeNull()
    expect(screen.getAllByText(words)).toHaveLength(1)
    noZero()
  })

  it('has a plain sentence where the service sent none', async () => {
    routeFetch({ '/family/api/books/positions': unread('positions', 'not_shared', null) })
    mount('/family/positions', <FamilyPositions />)
    expect((await screen.findByTestId('book-unread')).textContent).toBe('Not shared with you.')
  })

  it('still says No open positions for a read that found none', async () => {
    routeFetch({ '/family/api/books/positions': ok(bookOf('positions', [])) })
    mount('/family/positions', <FamilyPositions />)
    expect(await screen.findByText('No open positions')).toBeInTheDocument()
    expect(screen.queryByTestId('book-unread')).toBeNull()
    // v0.25.0 phone review L6: no tick promised over a shut market, no carried position left out.
    expect(screen.getByText('Open positions show here.')).toBeInTheDocument()
    expect(screen.queryByText(/today|tick/i)).toBeNull()
  })

  it('still says No open positions when the market is closed and the last read found none', async () => {
    routeFetch({
      '/family/api/books/positions': ok(
        bookOf('positions', [], { state: 'closed', words: 'Market closed · figures from 15:40:12' })
      ),
    })
    mount('/family/positions', <FamilyPositions />)
    expect(await screen.findByText('No open positions')).toBeInTheDocument()
  })
})

// Review L4 (v0.12.0): "refresh on every order and every 45 s" was said while the market was
// closed, when no timed read runs. Fails on the old stamp.
describe('the read stamp', () => {
  // N17.3 (design F15): under the positions, a member's words and not the machine's schedule;
  // and still (review L4) no promise of a read while the market is closed. Fails on the old line.
  it('says when the positions were read and that they update when an order changes', async () => {
    routeFetch({ '/family/api/books/positions': ok(bookOf('positions', [FULL_POSITION])) })
    mount('/family/positions', <FamilyPositions />)
    expect(
      await screen.findByText(/^Read at \d{2}:\d{2}:\d{2}\. It updates when an order changes\.$/)
    ).toBeTruthy()
    expect(screen.queryByText(/every 45 s|Positions from/)).toBeNull()
    await waitFor(() => expect(FakeSocket.instances.length).toBeGreaterThan(0))
    act(() => {
      FakeSocket.last().open()
      FakeSocket.last().say({ type: 'feed_state', state: 'closed', since: Date.now() })
    })
    expect(await screen.findByText(/^Read at \d{2}:\d{2}:\d{2}\. Market closed\.$/)).toBeTruthy()
    expect(screen.queryByText(/It updates when an order changes/)).toBeNull()
  })

  it('says market closed for a read the service marks closed', async () => {
    routeFetch({
      '/family/api/books/holdings': ok(
        bookOf('holdings', [FULL_HOLDING], {
          state: 'closed',
          words: 'Market closed · figures from 15:40:12',
        })
      ),
    })
    mount('/family/holdings', <FamilyHoldings />, '/family/holdings')
    expect(await screen.findByText(/Holdings from .* · market closed/)).toBeTruthy()
    expect(screen.queryByText(/every 45 s/)).toBeNull()
  })

  // The dashboard's stamp is the positions read: read again after every order (nudge.py). Fails
  // on the old stamp.
  it('says on the dashboard when the positions were read and that they update when an order changes', async () => {
    routeFetch({
      '/family/api/market': ok({ feed: 'open', since: null, indices: [] }),
      '/family/api/books/positions': ok(bookOf('positions', [FULL_POSITION])),
    })
    mount('/family', <FamilyDashboard />, '/family')
    expect(
      await screen.findByText(/^Read at \d{2}:\d{2}:\d{2}\. It updates when an order changes\.$/)
    ).toBeTruthy()
    expect(screen.queryByText(/Positions from|every 45 s/)).toBeNull()
  })

  // Holdings are read again only after a delivery fill and every 5 minutes, not after every order:
  // their stamp keeps the schedule's words.
  it('keeps Holdings on their own words, since an order does not read them again', async () => {
    routeFetch({ '/family/api/books/holdings': ok(bookOf('holdings', [FULL_HOLDING])) })
    mount('/family/holdings', <FamilyHoldings />, '/family/holdings')
    expect(await screen.findByText(/^Holdings from \d{2}:\d{2}:\d{2}/)).toBeTruthy()
    expect(screen.queryByText(/It updates when an order changes/)).toBeNull()
  })
})
