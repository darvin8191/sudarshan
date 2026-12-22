/**
 * The GTT tab under a host that can refuse: the trading dock passes its
 * replay lock, and neither a cancel nor a modify may reach the broker while
 * it says no. The order book page passes nothing and is unchanged. Also the
 * empty book, whose line must stay on screen at a phone's width.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { tradingApi } from '@/api/trading'
import { useThemeStore } from '@/stores/themeStore'
import { fireEvent, render, screen, userEvent, waitFor } from '@/test/test-utils'
import type { GttOrder } from '@/types/trading'
import { showToast } from '@/utils/toast'
import GttTab from './GttTab'

vi.mock('@/api/trading', async () => {
  const actual = await vi.importActual<typeof import('@/api/trading')>('@/api/trading')
  return {
    ...actual,
    tradingApi: {
      ...actual.tradingApi,
      getGttOrderbook: vi.fn(),
      cancelGttOrder: vi.fn(),
      modifyGttOrder: vi.fn(),
    },
  }
})

vi.mock('@/utils/toast', () => ({
  showToast: { error: vi.fn(), success: vi.fn() },
}))

vi.mock('@/stores/authStore', () => ({
  useAuthStore: () => ({ apiKey: 'test-api-key', user: { broker: null } }),
}))

const getGttOrderbook = vi.mocked(tradingApi.getGttOrderbook)
const cancelGttOrder = vi.mocked(tradingApi.cancelGttOrder)
const modifyGttOrder = vi.mocked(tradingApi.modifyGttOrder)

const gtt: GttOrder = {
  trigger_id: 'T1',
  trigger_type: 'single',
  status: 'active',
  symbol: 'SBIN',
  exchange: 'NSE',
  trigger_prices: [800],
  last_price: 790,
  legs: [{ action: 'BUY', quantity: 10, price: 801, pricetype: 'LIMIT', product: 'CNC' }],
  created_at: '2026-09-04T09:30:00',
  expires_at: '2027-09-04T09:30:00',
}

describe('GttTab under a refusing host', () => {
  beforeEach(() => {
    getGttOrderbook.mockReset()
    cancelGttOrder.mockReset()
    getGttOrderbook.mockResolvedValue({ status: 'success', data: [gtt] } as never)
  })

  it('does not cancel while the host refuses', async () => {
    const refuse = vi.fn(() => true)
    render(<GttTab refuse={refuse} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel GTT T1' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel GTT' }))
    await waitFor(() => expect(refuse).toHaveBeenCalled())
    expect(cancelGttOrder).not.toHaveBeenCalled()
  })

  it('does not open the modify dialog while the host refuses', async () => {
    const refuse = vi.fn(() => true)
    render(<GttTab refuse={refuse} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Modify GTT T1' }))
    expect(refuse).toHaveBeenCalled()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('cancels as before once the host allows it', async () => {
    cancelGttOrder.mockResolvedValue({ status: 'success', data: { trigger_id: 'T1' } } as never)
    render(<GttTab refuse={() => false} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel GTT T1' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel GTT' }))
    await waitFor(() => expect(cancelGttOrder).toHaveBeenCalledWith('T1'))
  })
})
<<<<<<< ours

// SUDARSHAN v0.25.0: its toasts read "GTT cancelled: T1" and "GTT modified: T1", the trigger id
// and nothing else; the modify's checks named the request's fields ("triggerprice_sl").
describe('GttTab toasts in a trader words', () => {
  beforeEach(() => {
    getGttOrderbook.mockReset()
    cancelGttOrder.mockReset()
    modifyGttOrder.mockReset()
    vi.mocked(showToast.success).mockClear()
    vi.mocked(showToast.error).mockClear()
    getGttOrderbook.mockResolvedValue({ status: 'success', data: [gtt] } as never)
  })
  afterEach(() => useThemeStore.setState({ appMode: 'live' }))

  async function cancelT1() {
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel GTT T1' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel GTT' }))
  }

  /** Opens Modify on T1 and sets its trigger; the boxes are quantity, trigger and limit. */
  async function modifyT1(trigger: string) {
    await userEvent.click(await screen.findByRole('button', { name: 'Modify GTT T1' }))
    const boxes = await screen.findAllByRole('spinbutton')
    fireEvent.change(boxes[1], { target: { value: trigger } })
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
  }

  it('says which GTT was cancelled, by what it would have done, never by its id', async () => {
    cancelGttOrder.mockResolvedValue({ status: 'success', data: { trigger_id: 'T1' } } as never)
    render(<GttTab />)
    await cancelT1()
    await waitFor(() =>
      expect(showToast.success).toHaveBeenCalledWith(
        'GTT cancelled: BUY 10 SBIN when the price reaches 800.00. It will not fire.',
        'orders'
      )
    )
  })

  it('says a cancel in the sandbox is in the sandbox', async () => {
    useThemeStore.setState({ appMode: 'analyzer' })
    cancelGttOrder.mockResolvedValue({ status: 'success', data: { trigger_id: 'T1' } } as never)
    render(<GttTab />)
    await cancelT1()
    await waitFor(() =>
      expect(showToast.success).toHaveBeenCalledWith(
        'GTT cancelled in the sandbox: BUY 10 SBIN when the price reaches 800.00. It will not fire.',
        'orders'
      )
    )
  })

  it('says what a changed GTT now does', async () => {
    modifyGttOrder.mockResolvedValue({ status: 'success', data: { trigger_id: 'T1' } } as never)
    render(<GttTab />)
    await modifyT1('790')
    await waitFor(() =>
      expect(showToast.success).toHaveBeenCalledWith(
        'GTT changed: BUY 10 SBIN when the price reaches 790.00. No order is placed until then.',
        'orders'
      )
    )
  })

  it("shares one toast with the sandbox's own for a change in Analyze mode", async () => {
    useThemeStore.setState({ appMode: 'analyzer' })
    modifyGttOrder.mockResolvedValue({ status: 'success', data: { trigger_id: 'T1' } } as never)
    render(<GttTab />)
    await modifyT1('790')
    // The text and the id the sandbox's analyzer_update gives the same change (protect.gttToast).
    await waitFor(() =>
      expect(showToast.success).toHaveBeenCalledWith(
        'GTT changed in the sandbox: BUY 10 SBIN when the price reaches 790.00. No order is placed until then.',
        'orders',
        { id: 'gtt:T1' }
      )
    )
  })

  it("names the box to fill, never a field's name, and Upstox's refusal without its code", async () => {
    render(<GttTab />)
    await modifyT1('0')
    expect(showToast.error).toHaveBeenCalledWith('Enter a trigger price.', 'orders')
    expect(modifyGttOrder).not.toHaveBeenCalled()

    modifyGttOrder.mockResolvedValue({
      status: 'error',
      message: 'UDAPI1080: The trigger price is too close to the last price.',
    } as never)
    const boxes = screen.getAllByRole('spinbutton')
    fireEvent.change(boxes[1], { target: { value: '790' } })
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() =>
      expect(showToast.error).toHaveBeenLastCalledWith(
        'The trigger price is too close to the last price.',
        'orders'
      )
    )
    for (const [text] of vi.mocked(showToast.error).mock.calls) {
      expect(text).not.toMatch(/triggerprice|UDAPI/)
    }
  })
})
||||||| base
=======

describe('GttTab with an empty book', () => {
  beforeEach(() => {
    getGttOrderbook.mockReset()
    getGttOrderbook.mockResolvedValue({ status: 'success', data: [] } as never)
  })

  it('says the book is empty outside the table, which scrolls sideways on a phone', async () => {
    render(<GttTab />)
    const empty = await screen.findByText('No GTT orders')
    // Inside the twelve-column table the line is centred across its full
    // width and starts past the right edge of a 390 screen.
    expect(empty.closest('table')).toBeNull()
    expect(empty.closest('.overflow-x-auto')).toBeNull()
  })
})
>>>>>>> theirs
