/**
 * An order from the /trading chart, One-Click or by its ticket (v0.28.0, M6.9, D22): the chart library's
 * own feed, built as the terminal builds it, over a network that is caught. One whose answer never
 * came said "Check the connection, then try again", and the second press was a second order; and
 * with the app switched to Live on another phone the feed answered before the server did, in its own
 * words, and the chart stayed in Analyze.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { OpenAlgoTradeFeed } from 'openalgo-charts'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const toast = vi.hoisted(() => ({
  success: vi.fn(),
  warning: vi.fn(),
  error: vi.fn(),
  info: vi.fn(),
}))
vi.mock('@/utils/toast', () => ({ showToast: toast }))
vi.mock('@/stores/authStore', () => {
  const state = { apiKey: 'test-key', user: { broker: 'upstox' } }
  const useAuthStore = (pick?: (s: typeof state) => unknown) => (pick ? pick(state) : state)
  return { useAuthStore: Object.assign(useAuthStore, { getState: () => state }) }
})
vi.mock('@/hooks/useLiveQuote', () => ({
  useLiveQuote: () => ({ data: { ltp: 100 }, isLoading: false, isConnected: true }),
}))

import { PlaceOrderDialog } from '@/components/trading/PlaceOrderDialog'
import { TradingTerminal } from '@/lib/trading/terminal'
import { useThemeStore } from '@/stores/themeStore'
import { TICKET_NOT_SENT, ticketHeldText } from '@/sudarshan/ticket/ticketFailure'
import { OPEN_GUARD } from '@/sudarshan/watchlist/openGuard'
import { chartOrders } from './chartFetch'
import { forgetTurnForTests } from './namedMode'

const LIVE_NOW = 'The app was switched to Live meanwhile. Nothing was sent.'
const net = vi.fn()
const answers = (status: number, body: unknown) => async () =>
  new Response(typeof body === 'string' ? body : JSON.stringify(body), { status })
const lost = async () => {
  throw new TypeError('Failed to fetch')
}
/** Every order that left the chart: the mode it named. */
const placed = () =>
  net.mock.calls
    .filter(([path]) => path === '/api/v1/placeorder')
    .map(([, init]) => JSON.parse(init.body).expected_mode)

/** The terminal's own two ways to place, on a pane with one contract, One-Click on. */
function pane() {
  const mode = () => useThemeStore.getState().appMode
  const trade = new OpenAlgoTradeFeed({ baseUrl: '', apiKey: 'k', ...chartOrders(mode) })
  const sym = { symbol: 'NIFTY29DEC2625900CE', exchange: 'NFO', lots: true, lotsize: 65, freezeQty: 1800 } // biome-ignore format: one contract
  const said: string[] = []
  const made = Object.assign(Object.create(TradingTerminal.prototype), {
    trade,
    sym,
    said,
    armed: true,
    lastFireAt: 0,
    product: 'MIS',
    tradeMode: mode,
    pollBook: vi.fn(),
    tradingLocked: () => false,
    refuseWhileReplaying: () => false,
    orderQty: () => 65,
    snap: (price: number) => price,
    marketPrice: () => 100,
    fmt: String,
    cb: { onToast: (text: string) => said.push(text) },
  })
  return made as {
    said: string[]
    lastFireAt: number
    placeFromMenu: (side: string, type: string) => Promise<void>
    placeTicket: (order: unknown) => Promise<{ orderId: string }>
  }
}

beforeEach(() => {
  net.mockReset()
  for (const each of Object.values(toast)) each.mockReset()
  vi.stubGlobal('fetch', net)
  vi.spyOn(console, 'error').mockImplementation(() => {})
  forgetTurnForTests()
  useThemeStore.getState().setAppMode('live')
  return () => vi.unstubAllGlobals()
})

describe('One-Click on the chart', () => {
  it.each([
    ['the network dropped', lost, ticketHeldText('unanswered', false)],
    ['the web server gave up', answers(504, '<html>504</html>'), ticketHeldText('unanswered', false)], // biome-ignore format: a table
    ['a page came for an answer', answers(200, '<html></html>'), ticketHeldText('unanswered', false)], // biome-ignore format: a table
    ['the app cannot say', answers(502, { status: 'error', message: 'x' }), ticketHeldText('unconfirmed', false)], // biome-ignore format: a table
    ['a gate refused it', answers(403, '<html></html>'), TICKET_NOT_SENT],
    ['Upstox refused it', answers(400, { status: 'error', message: 'No margin.' }), 'No margin.'],
  ])('%s: what it says', async (_what, answer, words) => {
    net.mockImplementation(answer)
    const chart = pane()
    await chart.placeFromMenu('BUY', 'MARKET')
    expect(chart.said).toEqual([words])
    expect(placed()).toEqual(['live'])
  })

  it('switched to Live elsewhere: the server says it, the chart follows, a second press sends nothing', async () => {
    useThemeStore.getState().setAppMode('analyzer')
    net.mockImplementation(
      answers(412, {
        status: 'error',
        message: LIVE_NOW,
        mode_changed: true,
        platform_mode: 'live',
      })
    )
    const chart = pane()
    await chart.placeFromMenu('BUY', 'MARKET')
    expect(useThemeStore.getState().appMode).toBe('live')
    net.mockImplementation(answers(200, { status: 'success', orderid: 'REAL-1' }))
    chart.lastFireAt = 0 // past its own guard of 120 ms
    await chart.placeFromMenu('BUY', 'MARKET')
    expect(chart.said).toEqual([LIVE_NOW, LIVE_NOW])
    // One order left, and nothing else was asked: the feed's own look at the mode is off.
    expect(net.mock.calls.map(([path]) => path)).toEqual(['/api/v1/placeorder'])
    expect(placed()).toEqual(['analyze'])
  })
})

describe('the ticket opened from the chart', () => {
  const open = async () => {
    const chart = pane()
    const calls = { onOpenChange: vi.fn(), onError: vi.fn() }
    render(
      <PlaceOrderDialog
        open
        symbol="NIFTY29DEC2625900CE"
        exchange="NFO"
        action="BUY"
        quantity={65}
        lotSize={65}
        tickSize={0.05}
        product="MIS"
        priceType="MARKET"
        place={(order) => chart.placeTicket(order)}
        {...calls}
      />
    )
    const press = () => fireEvent.click(screen.getByRole('button', { name: /^Place / }))
    await new Promise((resolve) => setTimeout(resolve, OPEN_GUARD.ms + 20))
    press()
    return { ...calls, press }
  }

  it('with no answer it says that the order may have gone, and tells its caller so', async () => {
    net.mockImplementation(lost)
    const ticket = await open()
    const words = ticketHeldText('unanswered', false)
    await waitFor(() => expect(ticket.onError).toHaveBeenCalledWith(words, 'unanswered'))
    expect(toast.error.mock.calls.map(([text]) => text)).toEqual([words])
  })

  it('switched to Live elsewhere it says so and closes; a second tap sends nothing', async () => {
    useThemeStore.getState().setAppMode('analyzer')
    const data = { status: 'error', message: LIVE_NOW, mode_changed: true, platform_mode: 'live' }
    net.mockImplementation(answers(412, data))
    const ticket = await open()
    await waitFor(() => expect(ticket.onOpenChange).toHaveBeenCalledWith(false))
    net.mockImplementation(answers(200, { status: 'success', orderid: 'REAL-1' }))
    ticket.press() // still there for the moment it takes to close
    await waitFor(() => expect(toast.error).toHaveBeenCalledTimes(2))
    expect(toast.error.mock.calls.map(([text]) => text)).toEqual([LIVE_NOW, LIVE_NOW])
    expect(placed()).toEqual(['analyze'])
  })
})
