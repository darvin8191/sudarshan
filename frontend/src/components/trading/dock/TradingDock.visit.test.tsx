/**
 * The dock trusts only the books it has read on this visit to /trading, in the mode now on (v0.25.0
 * phone review H1, M1). The app keeps one query client for every page, with a minute's freshness:
 * a book read on an earlier visit, or before a switch of mode and back, is still in it when the
 * dock mounts again. A ticket must not open on what such a book says is held, and a modify hold
 * must not be let go on what such a book, or a pushed frame folded into it, says.
 */
import { QueryClientProvider } from '@tanstack/react-query'
import { render as plainRender } from '@testing-library/react'
import { BrowserRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({
  getOrders: vi.fn(),
  getPositions: vi.fn(),
  getTrades: vi.fn(),
  modifyOrder: vi.fn(),
}))
vi.mock('@/api/trading', () => ({ tradingApi: api }))
vi.mock('@/hooks/useLivePrice', () => ({
  useLivePrice: (items: unknown[]) => ({ data: items, isLive: false }),
}))
vi.mock('@/utils/toast', () => ({
  showToast: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))
const fake = vi.hoisted(() => {
  const handlers = new Map<string, Set<(payload: unknown) => void>>()
  const socket = {
    connected: true,
    on(event: string, handler: (payload: unknown) => void) {
      if (!handlers.has(event)) handlers.set(event, new Set())
      handlers.get(event)?.add(handler)
      return socket
    },
    off(event: string, handler: (payload: unknown) => void) {
      handlers.get(event)?.delete(handler)
      return socket
    },
    emit(event: string, payload: unknown) {
      for (const handler of handlers.get(event) ?? []) handler(payload)
    },
  }
  return { socket, handlers }
})
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ socket: fake.socket, playAlertSound: () => {} }),
}))

import { createQueryClient } from '@/app/providers'
import { useThemeStore } from '@/stores/themeStore'
import {
  beginSends,
  isHeld,
  modifyMark,
  resetSentForTests,
  sentMarksNow,
  settleSends,
} from '@/sudarshan/books/sent'
import { heldTicket } from '@/sudarshan/ticket/held'
import { act, cleanup, render, waitFor } from '@/test/test-utils'
import type { ChartOrderBridge } from './chartOrderBridge'
import type { DockTab } from './dockState'
import { TradingDock } from './TradingDock'

const CE = 'NIFTY22DEC2625900CE'
const HELD_NRML = [
  { symbol: CE, exchange: 'NFO', product: 'NRML', quantity: 65, average_price: 100 },
]
const READING = 'Your positions are still being read, so check the product in the ticket.'

/** A read that answers when the test says. */
function later<T>() {
  let answer: (value: T) => void = () => {}
  const promise = new Promise<T>((resolve) => {
    answer = resolve
  })
  return { promise, answer: (value: T) => act(async () => answer(value)) }
}

const settle = () =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 30))
  })

/** /trading opened with the app's one query client, as a page of the running app is. */
function visit(client: ReturnType<typeof createQueryClient>, tab: DockTab = 'positions') {
  const bridge: { current: ChartOrderBridge | null } = { current: null }
  const view = plainRender(
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <TradingDock
          tab={tab}
          onTabChange={vi.fn()}
          apiKey="test-key"
          onPick={vi.fn()}
          activeSymbol={null}
          tradingLocked={() => false}
          bridge={bridge}
        />
      </BrowserRouter>
    </QueryClientProvider>
  )
  /** What a Sell from the terminal's chain panel or chart would open with now. */
  const sell = () => heldTicket(bridge.current?.held?.() ?? null, CE, 'NFO')
  return { view, bridge, sell }
}

const order = (orderid: string, quantity = 65) => ({
  orderid,
  symbol: CE,
  exchange: 'NFO',
  action: 'BUY',
  product: 'MIS',
  pricetype: 'LIMIT',
  quantity,
  price: 100,
  trigger_price: 0,
  order_status: 'open',
  timestamp: '10:00:00',
})

/** A change of an order sent from another screen, its answer `outcome`. */
function heldChange(id: string, outcome: 'sent' | 'unconfirmed', sandbox = false) {
  const batch = beginSends('modify', sandbox, [
    { id, figures: { quantity: 65, price: 100, trigger_price: 0 } },
  ])
  settleSends(batch, outcome)
  return () => isHeld(modifyMark(sentMarksNow(), sandbox, id))
}

beforeEach(() => {
  resetSentForTests()
  fake.handlers.clear()
  useThemeStore.setState({ appMode: 'live' })
  api.getOrders.mockReset().mockResolvedValue({ status: 'success', data: { orders: [] } })
  api.getTrades.mockReset().mockResolvedValue({ status: 'success', data: [] })
  api.getPositions.mockReset().mockResolvedValue({ status: 'success', data: [] })
})
afterEach(cleanup)

describe('the positions a ticket in the terminal reads (v0.25.0 phone review H1)', () => {
  it('a position taken on another page since the dock last read its book is known before a ticket opens', async () => {
    const client = createQueryClient()
    // 1. /trading: nothing held.
    const first = visit(client)
    await waitFor(() => expect(first.bridge.current?.held?.().unread).toBe(false))
    expect(first.sell()).toEqual({ product: 'MIS', note: undefined })
    first.view.unmount()
    // 2. On the wide option chain, in the same tab: +65 NRML bought.
    const now = later<unknown>()
    api.getPositions.mockReturnValue(now.promise)
    // 3. Back to /trading within the minute: the book is read again, and until it answers the
    // ticket does not take the old one's word for what is held.
    const second = visit(client)
    await settle()
    expect(api.getPositions).toHaveBeenCalledTimes(2)
    expect(second.bridge.current?.held?.().unread).toBe('reading')
    expect(second.sell()).toEqual({ product: 'MIS', note: READING })
    await now.answer({ status: 'success', data: HELD_NRML })
    await waitFor(() => expect(second.bridge.current?.held?.().unread).toBe(false))
    expect(second.sell()).toEqual({
      product: 'NRML',
      note: 'You hold +65 (NRML): its ticket opens in NRML.',
    })
  })

  it('a book read on an earlier visit is not taken for what is held while this visit reads', async () => {
    const client = createQueryClient()
    api.getPositions.mockResolvedValue({ status: 'success', data: HELD_NRML })
    const first = visit(client)
    await waitFor(() => expect(first.bridge.current?.held?.().unread).toBe(false))
    first.view.unmount()
    // Closed in the Upstox app meanwhile.
    const now = later<unknown>()
    api.getPositions.mockReturnValue(now.promise)
    const second = visit(client)
    await settle()
    // The old book's +65 NRML is not said as held: what is held is not known yet.
    expect(second.sell()).toEqual({ product: 'MIS', note: READING })
    await now.answer({ status: 'success', data: [] })
    await waitFor(() => expect(second.sell()).toEqual({ product: 'MIS', note: undefined }))
  })

  it('a read still out when /trading was left answers nothing on the next visit', async () => {
    const client = createQueryClient()
    // 1. /trading opens; Upstox is slow and its positions read has not answered when it is left.
    const old = later<unknown>()
    api.getPositions.mockReturnValue(old.promise)
    const first = visit(client)
    await settle()
    first.view.unmount()
    // 2. +65 NRML bought elsewhere; 3. back on /trading: a read of its own is made.
    const now = later<unknown>()
    api.getPositions.mockReturnValue(now.promise)
    const second = visit(client)
    await settle()
    expect(api.getPositions).toHaveBeenCalledTimes(2)
    // The first visit's read answers with the book from before the buy: it is not this visit's.
    await old.answer({ status: 'success', data: [] })
    await settle()
    expect(second.bridge.current?.held?.().unread).toBe('reading')
    expect(second.sell()).toEqual({ product: 'MIS', note: READING })
    await now.answer({ status: 'success', data: HELD_NRML })
    await waitFor(() => expect(second.sell().product).toBe('NRML'))
  })

  it('after a switch to Analyze and back within the minute, the live book is read again first', async () => {
    const client = createQueryClient()
    const page = visit(client)
    await waitFor(() => expect(page.bridge.current?.held?.().unread).toBe(false))
    await act(async () => useThemeStore.setState({ appMode: 'analyzer' }))
    await waitFor(() => expect(page.bridge.current?.held?.().unread).toBe(false))
    const reads = api.getPositions.mock.calls.length
    // +65 NRML bought in the Upstox app while the sandbox was on.
    const now = later<unknown>()
    api.getPositions.mockReturnValue(now.promise)
    await act(async () => useThemeStore.setState({ appMode: 'live' }))
    await settle()
    expect(api.getPositions.mock.calls.length).toBe(reads + 1)
    expect(page.sell()).toEqual({ product: 'MIS', note: READING })
    await now.answer({ status: 'success', data: HELD_NRML })
    await waitFor(() => expect(page.sell().product).toBe('NRML'))
  })

  it('a failed read after one this visit made keeps what that one said, saying it is not current', async () => {
    const client = createQueryClient()
    api.getPositions.mockResolvedValue({ status: 'success', data: HELD_NRML })
    const page = visit(client)
    await waitFor(() => expect(page.sell().product).toBe('NRML'))
    api.getPositions.mockResolvedValue({ status: 'error', message: 'down' })
    await act(async () => {
      await client.refetchQueries({ queryKey: ['trading-dock', 'positions', 'live'] })
    })
    await waitFor(() => expect(page.bridge.current?.held?.().unread).toBe(true), { timeout: 4000 })
    expect(page.sell()).toEqual({
      product: 'NRML',
      note: 'You hold +65 (NRML): its ticket opens in NRML. Your positions could not be read just now, so check the product in the ticket.',
    })
  })
})

describe('the modify holds the dock lets go (v0.25.0 phone review M1)', () => {
  const frames = {
    'a frame for another order': {
      mode: 'live',
      orderid: 'O2',
      symbol: CE,
      exchange: 'NFO',
      action: 'SELL',
      quantity: 65,
      order_status: 'complete',
      filled_quantity: 65,
      average_price: 101,
    },
    'a bare status frame': { mode: 'live', orderid: 'O9', order_status: 'open' },
  }

  it('keeps a hold while its book is unread (the control)', async () => {
    const held = heldChange('O1', 'unconfirmed')
    api.getOrders.mockReturnValue(new Promise(() => {}))
    render(
      <TradingDock
        tab="orders"
        onTabChange={vi.fn()}
        apiKey="test-key"
        onPick={vi.fn()}
        activeSymbol={null}
        tradingLocked={() => false}
      />
    )
    await settle()
    expect(held()).toBe(true)
  })

  for (const [name, frame] of Object.entries(frames))
    it(`${name}, pushed before the dock's first read, keeps the hold of an order it does not name`, async () => {
      const held = heldChange('O1', 'unconfirmed')
      const read = later<unknown>()
      api.getOrders.mockReturnValue(read.promise)
      render(
        <TradingDock
          tab="orders"
          onTabChange={vi.fn()}
          apiKey="test-key"
          onPick={vi.fn()}
          activeSymbol={null}
          tradingLocked={() => false}
        />
      )
      await settle()
      expect(fake.handlers.get('order_update')?.size ?? 0).toBeGreaterThan(0)
      act(() => fake.socket.emit('order_update', frame))
      await settle()
      expect(held(), 'the dock has not read its order book').toBe(true)
      // The read answers and shows O1 as it was before the change: the change has not landed.
      await read.answer({ status: 'success', data: { orders: [order('O1')] } })
      await settle()
      expect(held(), 'the book shows the order as before the change').toBe(true)
      // A read that shows the change lets it go.
      api.getOrders.mockResolvedValue({
        status: 'success',
        data: { orders: [order('O1', 130)] },
      })
      act(() =>
        fake.socket.emit('order_update', { mode: 'live', orderid: 'O1', order_status: 'open' })
      )
      await waitFor(() => expect(held()).toBe(false))
    })

  it('a hold on an order placed since the dock last read its book is kept on a return within the minute', async () => {
    const client = createQueryClient()
    // 1. /trading: the dock reads the order book, O1 only.
    api.getOrders.mockResolvedValue({ status: 'success', data: { orders: [order('O1')] } })
    const first = visit(client, 'orders')
    await waitFor(() => expect(api.getOrders).toHaveBeenCalledTimes(1))
    await settle()
    first.view.unmount()
    // 2. On the Orders page: O5 placed and changed; the change sent, not shown yet.
    const held = heldChange('O5', 'sent')
    // 3. Back to /trading within the minute; its read of the book has not answered.
    const read = later<unknown>()
    api.getOrders.mockReturnValue(read.promise)
    visit(client, 'orders')
    await settle()
    expect(held(), 'the dock read no book with O5 in it on this visit').toBe(true)
    await read.answer({
      status: 'success',
      data: { orders: [order('O1'), order('O5', 130)] },
    })
    await waitFor(() => expect(held()).toBe(false))
  })

  it('a hold sent in Analyze is let go only by a sandbox book read since the switch', async () => {
    const client = createQueryClient()
    // The sandbox's book was read on this visit, before a switch to Live.
    useThemeStore.setState({ appMode: 'analyzer' })
    api.getOrders.mockResolvedValue({ status: 'success', data: { orders: [order('S1')] } })
    const page = visit(client, 'orders')
    await waitFor(() => expect(api.getOrders).toHaveBeenCalledTimes(1))
    await settle()
    await act(async () => useThemeStore.setState({ appMode: 'live' }))
    await settle()
    // A change of S3, placed in the sandbox from another screen, then back to Analyze within
    // the minute: the sandbox book in the client is from before S3.
    const held = heldChange('S3', 'sent', true)
    const read = later<unknown>()
    api.getOrders.mockReturnValue(read.promise)
    await act(async () => useThemeStore.setState({ appMode: 'analyzer' }))
    await settle()
    expect(held(), 'no sandbox book read since the switch shows S3').toBe(true)
    await read.answer({ status: 'success', data: { orders: [order('S1'), order('S3', 130)] } })
    await waitFor(() => expect(held()).toBe(false))
    page.view.unmount()
  })
})
