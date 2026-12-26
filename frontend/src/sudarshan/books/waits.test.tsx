/**
 * v0.28.0, M6.9: an order the server keeps for the owner's approval (Semi-Auto) is said as waiting on
 * every screen that sends one, never as sent, placed, set or failed; no hold is left for it; and
 * the /trading chart's own buttons go by the app's own routes.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { AxiosError, AxiosHeaders } from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({
  placeOrder: vi.fn(),
  placeBasketOrder: vi.fn(),
  closePosition: vi.fn(),
  modifyGttOrder: vi.fn(),
  getGttOrderbook: vi.fn(),
}))
const web = vi.hoisted(() => ({ post: vi.fn() }))
const key = vi.hoisted(() => ({ post: vi.fn() }))
const toast = vi.hoisted(() => ({
  success: vi.fn(),
  warning: vi.fn(),
  error: vi.fn(),
  info: vi.fn(),
}))
vi.mock('@/api/trading', () => ({ tradingApi: api, SEND_TIMEOUT_MS: 45_000 }))
vi.mock('@/api/client', () => ({ webClient: web, apiClient: key }))
vi.mock('@/utils/toast', () => ({ showToast: toast }))
vi.mock('@/stores/authStore', () => {
  const state = { apiKey: 'test-key', user: { broker: 'upstox' } }
  const useAuthStore = (pick?: (s: typeof state) => unknown) => (pick ? pick(state) : state)
  return { useAuthStore: Object.assign(useAuthStore, { getState: () => state }) }
})
vi.mock('@/hooks/useLiveQuote', () => ({
  useLiveQuote: () => ({ data: { ltp: 100 }, isLoading: false, isConnected: true }),
}))

import { closeDockPosition } from '@/components/trading/dock/orderActions'
import { ExecuteBasketDialog } from '@/components/trading/ExecuteBasketDialog'
import { PlaceOrderDialog } from '@/components/trading/PlaceOrderDialog'
import { TradingTerminal } from '@/lib/trading/terminal'
import type { Holding, Position } from '@/types/trading'
import words from '../../../../sudarshan/books/tests/vectors/approval_words.json'
import vectors from '../../../../sudarshan/books/tests/vectors/queued_answers.json'
import { OrderWaits, WAITS, type WaitKind, waitKindOf, waitsNote } from './approvalWords'
import { chartFetch } from './chartFetch'
import { closePositionSend } from './orderSends'
import { changeProtect, placeProtect } from './protect/send'
import { NO_ANSWER, waitsForApproval } from './sendOutcome'

/** The server's answer to an order it keeps (services/order_router_service.py, queue_order). */
const KEPT = {
  status: 'success',
  message: 'Order queued for approval in Action Center',
  mode: 'semi_auto',
  pending_order_id: 7,
}
const HELD = {
  symbol: 'NIFTY29DEC2625900CE',
  exchange: 'NFO',
  product: 'MIS',
  quantity: 65,
} as Position

const said = () => [...toast.success.mock.calls, ...toast.error.mock.calls].map(([text]) => text)
function saysItWaits(words: string) {
  expect(toast.warning.mock.calls.map(([text]) => text)).toEqual([words])
  expect(said()).toEqual([])
}

beforeEach(() => {
  for (const each of [...Object.values(api), ...Object.values(toast), web.post, key.post]) {
    each.mockReset()
  }
})

describe('whether an answer waits for approval', () => {
  it.each(vectors.cases)('$name', ({ answer, waits }) => {
    expect(waitsForApproval(answer)).toBe(waits)
  })

  it('no sentence calls it sent, placed or failed, and each says where it waits', () => {
    for (const words of Object.values(WAITS)) {
      expect(words).toMatch(/Action Center/)
      expect(words).not.toMatch(/\b(sent|placed|failed|error|queued)\b/i)
    }
  })
})

/** v0.29.0: what the server found an order does to what is held, in its answer and in the row. */
describe('what an approval will do', () => {
  const placed = words.cases.filter((each) => each.toast && each.toast !== 'protectHeld')

  it.each(words.cases)('under the order in the Action Center: $name', (each) => {
    const order = { ...words.order, ...each.order }
    const row = {
      api_type: each.api_type ?? 'placeorder',
      price_type: order.pricetype,
      ...each.row,
    }
    expect(waitsNote({ ...(row as Parameters<typeof waitsNote>[0]), status: 'pending' })).toBe(
      each.says
    )
  })

  it('an order that was approved says only where it was placed', () => {
    const row = { placed_in: 'Live', closes: true as const, price_type: 'SL' }
    expect(waitsNote({ ...row, status: 'approved' })).toBe('Placed in Live.')
    expect(waitsNote({ closes: true, status: 'rejected' })).toBeNull()
  })

  it.each(placed)('as it is placed: $name', (each) => {
    const { pricetype } = { ...words.order, ...each.order }
    expect(waitKindOf({ ...KEPT, ...each.told }, pricetype)).toBe(each.toast)
  })

  it('an answer without a word of it is a plain order, whatever it is', () => {
    for (const answer of [KEPT, null, undefined, 'x', { ...KEPT, closes: 'yes', not_compared: 1 }])
      expect(waitKindOf(answer, 'MARKET')).toBe('order')
    expect(waitKindOf(KEPT, 'MARKET', 'orderNoStop')).toBe('orderNoStop')
    // Neither can leave a new position without its stop, so nothing is said of one.
    expect(waitKindOf({ ...KEPT, closes: true }, 'MARKET', 'orderNoStop')).toBe('close')
    expect(waitKindOf({ ...KEPT, not_compared: true }, 'MARKET', 'orderNoStop')).toBe('notCompared')
  })
})

describe('the app’s exits', () => {
  it('Positions, the watchlist and the phone chart let go at once and say it waits', async () => {
    api.closePosition.mockResolvedValue(KEPT)
    const refresh = vi.fn()
    expect(await closePositionSend(HELD, refresh)).toBe('refused')
    saysItWaits(WAITS.exit)
  })

  it.each([
    'live',
    'analyzer',
  ] as const)('the dock and the chart’s menu, in %s: it is not done, so Reverse opens no ticket', async (appMode) => {
    api.closePosition.mockResolvedValue(KEPT)
    const ctx = { appMode, refuse: () => false, refresh: vi.fn() }
    const row = { ...HELD, average_price: 100, ltp: 101, pnl: 65 }
    expect(await closeDockPosition(row, ctx)).toBe(false)
    saysItWaits(WAITS.exit)
  })
})

describe('the order ticket', () => {
  function open(extra: Partial<Parameters<typeof PlaceOrderDialog>[0]> = {}) {
    const calls = { onOpenChange: vi.fn(), onSuccess: vi.fn(), onError: vi.fn() }
    render(
      <PlaceOrderDialog
        open
        symbol="SBIN"
        exchange="NSE"
        action="BUY"
        quantity={1}
        lotSize={1}
        tickSize={0.05}
        product="CNC"
        priceType="MARKET"
        {...calls}
        {...extra}
      />
    )
    return calls
  }
  const place = async () => {
    vi.useFakeTimers({ now: Date.now() + 5_000, shouldAdvanceTime: true })
    fireEvent.click(screen.getByRole('button', { name: /^Place / }))
    vi.useRealTimers()
  }

  it('closes, so no second order is left there, and gives a caller’s hold back', async () => {
    api.placeOrder.mockResolvedValue(KEPT)
    const calls = open()
    await place()
    await waitFor(() => expect(calls.onOpenChange).toHaveBeenCalledWith(false))
    saysItWaits(WAITS.order)
    expect(calls.onError).toHaveBeenCalledWith(WAITS.order, 'refused')
    expect(calls.onSuccess).not.toHaveBeenCalled()
    expect(api.placeOrder).toHaveBeenCalledTimes(1)
  })

  it.each<[WaitKind, object, Partial<Parameters<typeof PlaceOrderDialog>[0]>]>([
    ['close', { closes: true }, {}],
    ['closeAtPrice', { closes: true }, { priceType: 'LIMIT', price: 810 }],
    ['notCompared', { not_compared: true }, {}],
  ])('says what its approval will do: %s', async (kind, told, ticket) => {
    api.placeOrder.mockResolvedValue({ ...KEPT, ...told })
    const calls = open({ action: 'SELL', ...ticket })
    await place()
    await waitFor(() => expect(calls.onOpenChange).toHaveBeenCalledWith(false))
    saysItWaits(WAITS[kind])
    expect(calls.onError).toHaveBeenCalledWith(WAITS[kind], 'refused')
  })

  it.each<WaitKind>([
    'order',
    'closeAtPrice',
  ])('opened from the /trading chart it says the same, by the chart’s own route: %s', async (kind) => {
    const calls = open({ place: () => Promise.reject(new OrderWaits(kind)) })
    await place()
    await waitFor(() => expect(calls.onOpenChange).toHaveBeenCalledWith(false))
    saysItWaits(WAITS[kind])
    expect(api.placeOrder).not.toHaveBeenCalled()
  })
})

describe('a basket', () => {
  it('is not "placed: 0/0 orders": it says it waits, and closes', async () => {
    api.placeBasketOrder.mockResolvedValue(KEPT)
    const onOpenChange = vi.fn()
    const leg = {
      id: 'a',
      segment: 'OPTION',
      side: 'BUY',
      lots: 1,
      lotSize: 65,
      expiry: '29DEC26',
      strike: 25900,
      optionType: 'CE',
      price: 10,
      iv: 12,
      active: true,
      exchange: 'NFO',
      symbol: HELD.symbol,
      tickSize: 0.05,
      contractValid: true,
    }
    render(
      <ExecuteBasketDialog
        open
        onOpenChange={onOpenChange}
        exchange="NFO"
        strategyName="One leg"
        apiKey="test-key"
        legs={[leg as never]}
      />
    )
    fireEvent.click(screen.getByRole('button', { name: /Execute \(1\)/ }))
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false))
    saysItWaits(WAITS.orders)
  })
})

describe('Protect', () => {
  const holding = { symbol: 'RELIANCE', exchange: 'NSE', quantity: 12, product: 'CNC' } as Holding

  it('is not called set, and nothing is held for it', async () => {
    api.getGttOrderbook.mockResolvedValue({ status: 'success', data: [] })
    key.post.mockResolvedValue({ data: { ...KEPT, closes: true } })
    expect(await placeProtect(holding, 12, 1400, 'falls')).toBe('refused')
    saysItWaits(WAITS.protectHeld)
  })

  it('nor a change of one', async () => {
    api.modifyGttOrder.mockResolvedValue(KEPT)
    expect(await changeProtect('G1', holding, 12, 1400, 'falls')).toBe('refused')
    saysItWaits(WAITS.protect)
  })
})

describe('the /trading chart’s own buttons', () => {
  const send = (route: string, body: object, mode: 'live' | 'analyzer' = 'live') =>
    chartFetch(() => mode)(route, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ apikey: 'test-key', strategy: 'chart-trading', ...body }),
    })
  const net = vi.fn()
  beforeEach(() => {
    net.mockReset()
    vi.stubGlobal('fetch', net)
    return () => vi.unstubAllGlobals()
  })
  const thrown = (status: number, data: unknown) =>
    new AxiosError('Request failed', 'ERR', undefined, undefined, {
      status,
      statusText: '',
      headers: {},
      config: { headers: new AxiosHeaders() },
      data,
    })

  it.each([
    ['cancelorder', '/cancel_order', { orderid: 'A1' }],
    [
      'modifyorder',
      '/modify_order',
      { orderid: 'A1', symbol: 'SBIN', price: 801, quantity: 1, trigger_price: 0 },
    ],
  ])('%s goes by the Orders page’s own route, at once in Semi-Auto', async (route, path, body) => {
    web.post.mockResolvedValue({ status: 200, data: { status: 'success', orderid: 'A1' } })
    const answer = await send(`/api/v1/${route}`, body, 'analyzer')
    expect(web.post).toHaveBeenCalledWith(
      path,
      { ...body, expected_mode: 'analyze' },
      { timeout: 45_000 }
    )
    expect(await answer.json()).toEqual({ status: 'success', orderid: 'A1' })
    expect(net).not.toHaveBeenCalled()
  })

  it('a refusal reaches the chart as the server’s answer; no answer is said as not known', async () => {
    const refusal = { status: 'error', message: 'Order is already complete.' }
    web.post.mockRejectedValueOnce(thrown(400, refusal))
    const answer = await send('/api/v1/cancelorder', { orderid: 'A1' })
    expect([answer.status, await answer.json()]).toEqual([400, refusal])
    web.post.mockRejectedValueOnce(new AxiosError('timeout of 45000ms exceeded', 'ECONNABORTED'))
    await expect(send('/api/v1/cancelorder', { orderid: 'A1' })).rejects.toThrow(NO_ANSWER.cancel)
  })

  it('an order goes as the feed wrote it, naming the chart’s mode, and one kept says it waits', async () => {
    const order = { symbol: 'SBIN', action: 'BUY', quantity: 1, pricetype: 'MARKET' }
    net.mockImplementation(
      async () => new Response(JSON.stringify({ status: 'success', orderid: 'L1' }))
    )
    const answer = await send('/api/v1/placeorder', order)
    expect(await answer.json()).toEqual({ status: 'success', orderid: 'L1' })
    const [route, init] = net.mock.calls[0]
    expect(route).toBe('/api/v1/placeorder')
    expect(JSON.parse(init.body)).toEqual({
      apikey: 'test-key',
      strategy: 'chart-trading',
      ...order,
      expected_mode: 'live',
    })
    net.mockImplementation(async () => new Response(JSON.stringify(KEPT)))
    await expect(send('/api/v1/placeorder', order)).rejects.toThrow(OrderWaits)
    net.mockImplementation(async () => new Response(JSON.stringify({ ...KEPT, closes: true })))
    await expect(send('/api/v1/placeorder', order)).rejects.toThrow(WAITS.close)
    const stop = { ...order, pricetype: 'SL-M', trigger_price: 790 }
    await expect(send('/api/v1/placeorder', stop)).rejects.toThrow(WAITS.closeAtPrice)
  })

  it('what the chart reads goes as it always did', async () => {
    net.mockResolvedValue(new Response('{}'))
    const init = { method: 'POST', body: '{"apikey":"test-key"}' }
    await chartFetch(() => 'live')('/api/v1/orderbook', init)
    expect(net).toHaveBeenCalledWith('/api/v1/orderbook', init)
  })

  it('the × on the position’s line is the app’s own Exit, sized by the server', async () => {
    api.closePosition.mockResolvedValue({ status: 'success', orderid: 'L1' })
    const pane = {
      refuseWhileReplaying: () => false,
      trade: { place: vi.fn() },
      position: { net: -130, avg: 101.5, product: 'NRML' },
      sym: { symbol: HELD.symbol, exchange: 'NFO' },
      product: 'MIS',
      tradeMode: () => 'live',
      pollBook: vi.fn(),
    }
    await TradingTerminal.prototype.exitPosition.call(pane as unknown as TradingTerminal)
    expect(api.closePosition.mock.calls[0].slice(0, 3)).toEqual([HELD.symbol, 'NFO', 'NRML'])
    expect(pane.trade.place).not.toHaveBeenCalled()
    expect(pane.pollBook).toHaveBeenCalled()
  })
})
