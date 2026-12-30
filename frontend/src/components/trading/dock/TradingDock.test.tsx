/**
 * The dock's SUDARSHAN parts (v0.25.0): what its positions say is held, handed to the terminal's
 * tickets through the bridge (`sudarshan/ticket/held.ts`), with no read of its own; and its Modify,
 * sent through the modify hold (`sudarshan/books/modifyHold.ts`) as every other screen sends one.
 */
import { AxiosError } from 'axios'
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
const toast = vi.hoisted(() => ({
  success: vi.fn(),
  error: vi.fn(),
  warning: vi.fn(),
  info: vi.fn(),
}))
vi.mock('@/utils/toast', () => ({ showToast: toast }))

import { useThemeStore } from '@/stores/themeStore'
import { resetSentForTests } from '@/sudarshan/books/sent'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@/test/test-utils'
import type { ChartOrderBridge } from './chartOrderBridge'
import { TradingDock } from './TradingDock'

const CE = 'NIFTY22DEC2625900CE'

function mount() {
  const bridge: { current: ChartOrderBridge | null } = { current: null }
  const view = render(
    <TradingDock
      tab="orders"
      onTabChange={vi.fn()}
      apiKey="test-key"
      onPick={vi.fn()}
      activeSymbol={null}
      tradingLocked={() => false}
      bridge={bridge}
    />
  )
  return { view, bridge }
}

beforeEach(() => {
  resetSentForTests()
  for (const each of Object.values(toast)) each.mockClear()
  useThemeStore.setState({ appMode: 'live' })
  api.getOrders.mockReset().mockResolvedValue({ status: 'success', data: { orders: [] } })
  api.getTrades.mockReset().mockResolvedValue({ status: 'success', data: [] })
  api.getPositions.mockReset().mockResolvedValue({
    status: 'success',
    data: [{ symbol: CE, exchange: 'NFO', product: 'NRML', quantity: 65, average_price: 100 }],
  })
  api.modifyOrder.mockReset()
})
afterEach(cleanup)

describe('the dock’s positions, for the terminal’s tickets (v0.25.0)', () => {
  it('says the positions are being read until they answer, then what is held', async () => {
    let answer: (value: unknown) => void = () => {}
    api.getPositions.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    const { bridge } = mount()
    await waitFor(() => expect(bridge.current).not.toBeNull())
    expect(bridge.current?.held?.().unread).toBe('reading')
    await act(async () =>
      answer({
        status: 'success',
        data: [{ symbol: CE, exchange: 'NFO', product: 'NRML', quantity: 65 }],
      })
    )
    await waitFor(() => expect(bridge.current?.held?.().unread).toBe(false))
    expect(bridge.current?.held?.().marks.get(`NFO:${CE}`)).toEqual([
      { quantity: 65, product: 'NRML' },
    ])
    // The dock's own book: nothing was read for the tickets.
    expect(api.getPositions).toHaveBeenCalledTimes(1)
  })

  it('says the positions could not be read when the dock’s read failed', async () => {
    api.getPositions.mockResolvedValue({ status: 'error', message: 'down' })
    const { bridge } = mount()
    // The app's query client asks once more a second later before it calls the read failed.
    await waitFor(() => expect(bridge.current?.held?.().unread).toBe(true), { timeout: 4000 })
    expect(api.getPositions).toHaveBeenCalledTimes(2)
  })
})

// SUDARSHAN E53 (review of 30 Dec 2026, H1): the question named no mode, so asked of the sandbox and
// pressed in Live it squared off the real positions.
describe('"Close all positions?" and a switch of mode', () => {
  it('asked in one mode, it is gone in the other', async () => {
    useThemeStore.setState({ appMode: 'analyzer' })
    mount()
    const all = await screen.findByRole('button', { name: 'Close all' })
    await waitFor(() => expect(all).toBeEnabled())
    fireEvent.click(all)
    expect(await screen.findByText('Close all positions?')).toBeInTheDocument()
    act(() => useThemeStore.getState().setAppMode('live'))
    await waitFor(() => expect(screen.queryByText('Close all positions?')).toBeNull())
  })
})

// SUDARSHAN M6.9 (v0.25.0): the dock's Modify keeps the hold the phone's Modify sheet keeps.
describe('the dock’s Modify (v0.25.0)', () => {
  const working = (quantity = 65) => ({
    orderid: 'O1',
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
  const HELD_SENDING =
    'A change for this order is on its way: no answer yet. Wait for it before changing the order again.'

  /** Opens Modify on the working order and types a quantity; the dialog stays open. */
  async function change(to: string) {
    fireEvent.click(await screen.findByRole('button', { name: `Modify order O1 for ${CE}` }))
    const box = await screen.findByLabelText('Quantity')
    fireEvent.change(box, { target: { value: to } })
    return screen.getByRole('dialog')
  }

  beforeEach(() => {
    api.getOrders.mockResolvedValue({ status: 'success', data: { orders: [working()] } })
  })

  it('sends one change, the body as before, and none while it is held, saying why', async () => {
    let answer: (value: unknown) => void = () => {}
    api.modifyOrder.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    mount()
    const dialog = await change('130')
    fireEvent.click(screen.getByRole('button', { name: 'Modify' }))
    await waitFor(() => expect(api.modifyOrder).toHaveBeenCalledTimes(1))
    expect(JSON.stringify(api.modifyOrder.mock.calls[0])).toBe(
      `["O1",{"symbol":"${CE}","exchange":"NFO","action":"BUY","product":"MIS","pricetype":"LIMIT","quantity":130,"price":100}]`
    )
    expect(dialog).toHaveTextContent(HELD_SENDING)
    // Closed and opened again while the first change has no answer: said, and Modify is off.
    fireEvent.click(screen.getByRole('button', { name: 'Keep as is' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    const again = await change('195')
    expect(again).toHaveTextContent(HELD_SENDING)
    expect(screen.getByRole('button', { name: 'Modify' })).toBeDisabled()
    // Enter in the form sends nothing either, and says why.
    fireEvent.submit(again.querySelector('form') as HTMLFormElement)
    await waitFor(() => expect(toast.warning).toHaveBeenCalledWith(HELD_SENDING, 'orders'))
    expect(api.modifyOrder).toHaveBeenCalledTimes(1)

    // The answer comes and the book read after it shows the order changed: the hold lets go, and
    // the next change can be sent, from the form opened since (v0.26.0: the late answer closed it).
    api.getOrders.mockResolvedValue({ status: 'success', data: { orders: [working(130)] } })
    await act(async () => answer({ status: 'success', orderid: 'O1' }))
    await waitFor(() => expect(api.getOrders.mock.calls.length).toBeGreaterThan(1))
    await waitFor(() => expect(again.querySelector('[data-testid="dock-modify-held"]')).toBeNull())
    expect(screen.getByLabelText('Quantity')).toHaveValue(195)
    fireEvent.click(screen.getByRole('button', { name: 'Modify' }))
    await waitFor(() => expect(api.modifyOrder).toHaveBeenCalledTimes(2))
    expect(api.modifyOrder.mock.calls[1][1]).toMatchObject({ quantity: 195, price: 100 })
  })

  // v0.26.0: "Order modified: O1" before, and the answer closed whatever form was open.
  describe('its answer', () => {
    const other = { ...working(65), orderid: 'O2', price: 90 }
    let answer: (value: unknown) => void = () => {}
    beforeEach(() => {
      api.getOrders.mockResolvedValue({ status: 'success', data: { orders: [working(), other] } })
      api.modifyOrder.mockReturnValue(
        new Promise((resolve) => {
          answer = resolve
        })
      )
    })
    const openOn = async (id: string) => {
      fireEvent.click(await screen.findByRole('button', { name: `Modify order ${id} for ${CE}` }))
      return screen.findByLabelText('Quantity')
    }

    it('says the order as it now stands, never its id, and closes the form it came from', async () => {
      mount()
      await change('130')
      fireEvent.click(screen.getByRole('button', { name: 'Modify' }))
      await act(async () => answer({ status: 'success', orderid: 'O1' }))
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
      expect(toast.success.mock.calls).toEqual([
        [
          expect.stringMatching(
            /^Change sent: buy 130 NIFTY 25,900 CE · 22 Dec( 2026)?, limit 100\.00$/
          ),
          'orders',
        ],
      ])
    })

    it('coming late leaves another order’s form open, with what was typed in it', async () => {
      mount()
      await change('130')
      fireEvent.click(screen.getByRole('button', { name: 'Modify' }))
      fireEvent.click(screen.getByRole('button', { name: 'Keep as is' }))
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
      fireEvent.change(await openOn('O2'), { target: { value: '260' } })
      await act(async () => answer({ status: 'success', orderid: 'O1' }))
      await waitFor(() => expect(toast.success).toHaveBeenCalledTimes(1))
      expect(screen.getByRole('dialog')).toHaveTextContent('id O2')
      expect(screen.getByLabelText('Quantity')).toHaveValue(260)
      expect(screen.getByRole('button', { name: 'Modify' })).toBeEnabled()
    })

    it('lands in the boxes not typed in of a form opened since on the same order', async () => {
      mount()
      await openOn('O1')
      fireEvent.change(screen.getByLabelText('Price'), { target: { value: '104' } })
      fireEvent.click(screen.getByRole('button', { name: 'Modify' }))
      fireEvent.click(screen.getByRole('button', { name: 'Keep as is' }))
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
      // Opened again while the first change has no answer: its boxes hold the old figures.
      fireEvent.change(await openOn('O1'), { target: { value: '195' } })
      expect(screen.getByLabelText('Price')).toHaveValue(100)
      api.getOrders.mockResolvedValue({
        status: 'success',
        data: { orders: [{ ...working(), price: 104 }, other] },
      })
      await act(async () => answer({ status: 'success', orderid: 'O1' }))
      // The price nobody typed follows the book; the quantity typed stays.
      await waitFor(() => expect(screen.getByLabelText('Price')).toHaveValue(104))
      expect(screen.getByLabelText('Quantity')).toHaveValue(195)
    })
  })

  it('lets go at once after a refusal, said without its code', async () => {
    api.modifyOrder.mockResolvedValue({ status: 'error', message: 'UDAPI100: Price out of range' })
    mount()
    await change('130')
    fireEvent.click(screen.getByRole('button', { name: 'Modify' }))
    // v0.26.0: the cause, then what to do next.
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('Not changed: Price out of range.', 'orders', {
        description:
          'The order stands as it was. Correct the figures and send it again, or check it in Orders: it may have filled or ended already.',
        duration: 8_000,
      })
    )
    // The form stays for another try, which is sent.
    expect(screen.queryByTestId('dock-modify-held')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Modify' }))
    await waitFor(() => expect(api.modifyOrder).toHaveBeenCalledTimes(2))
  })

  it('holds a change that got no answer as not confirmed, says so, and closes the form', async () => {
    api.modifyOrder.mockRejectedValue(new AxiosError('timeout of 45000ms exceeded', 'ECONNABORTED'))
    mount()
    await change('130')
    fireEvent.click(screen.getByRole('button', { name: 'Modify' }))
    await waitFor(() =>
      expect(toast.warning).toHaveBeenCalledWith(
        'No answer came for this change: it may still be going through. Check the order in Orders before changing it again.',
        'orders'
      )
    )
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(toast.error).not.toHaveBeenCalled()
    const again = await change('195')
    expect(again).toHaveTextContent(
      'Change not confirmed: no answer came, and it may still be going through.'
    )
    expect(screen.getByRole('button', { name: 'Modify' })).toBeDisabled()
  })
})

// v0.25.0 phone review 2, L2: the reason came only with a pushed frame; a book read dropped it,
// so an order the sandbox ended at its session's close read "Cancelled" and nothing more.
describe('the dock’s Orders after a book read (phone review 2, L2)', () => {
  it('says why the sandbox ended an order, from the read alone', async () => {
    useThemeStore.setState({ appMode: 'analyzer' })
    const reason = 'Ended at the close: a day order does not carry to the next session.'
    api.getOrders.mockResolvedValue({
      status: 'success',
      data: {
        orders: [
          {
            orderid: 'E1',
            symbol: CE,
            exchange: 'NFO',
            action: 'BUY',
            product: 'NRML',
            pricetype: 'LIMIT',
            quantity: 65,
            price: 61,
            trigger_price: 0,
            order_status: 'cancelled',
            rejection_reason: reason,
            timestamp: '2026-12-07 09:25:00',
          },
        ],
      },
    })
    mount()
    expect(await screen.findByText(reason)).toBeInTheDocument()
  })
})
