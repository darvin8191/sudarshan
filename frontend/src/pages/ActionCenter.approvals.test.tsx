/**
 * SUDARSHAN D22 and M6.9, v0.28.0: an approval names the mode this page shows, says why nothing was
 * placed, and an approved order that was not placed never reads as one that was.
 */
import { AxiosError } from 'axios'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@/test/test-utils'

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
const toast = vi.hoisted(() => ({
  success: vi.fn(),
  warning: vi.fn(),
  error: vi.fn(),
  info: vi.fn(),
}))
vi.mock('@/api/client', () => ({
  webClient: { get: http.get, post: http.post, delete: vi.fn() },
  apiClient: { post: vi.fn(), get: vi.fn() },
  authClient: { post: vi.fn() },
  fetchCSRFToken: vi.fn(),
  default: { post: vi.fn(), get: vi.fn() },
}))
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket: null }),
}))
vi.mock('@/utils/toast', () => ({ showToast: toast }))

import { useThemeStore } from '@/stores/themeStore'
import { forgetTurnForTests } from '@/sudarshan/books/namedMode'
import ActionCenterPage from './ActionCenter'

const waiting = { id: 7, symbol: 'SBIN', status: 'pending', broker_status: null }

function lists(...rows: Array<Record<string, unknown>>) {
  http.get.mockImplementation(async () => ({
    data: {
      status: 'success',
      data: {
        orders: rows.map((row) => ({
          strategy: 'Scalping',
          api_type: 'placeorder',
          exchange: 'NSE',
          action: 'SELL',
          quantity: 10,
          price: 0,
          price_type: 'MARKET',
          product_type: 'MIS',
          created_at_ist: '2026-12-28 10:15:00 IST',
          raw_order_data: {},
          broker_order_id: null,
          approved_age_seconds: row.status === 'approved' ? 600 : null,
          ...row,
        })),
        statistics: {
          total_pending: rows.filter((row) => row.status === 'pending').length,
          total_approved: rows.filter((row) => row.status === 'approved').length,
          total_rejected: 0,
          total_buy_orders: 0,
          total_sell_orders: rows.length,
        },
      },
    },
  }))
}

const rowOf = (symbol: string) => screen.getByText(symbol).closest('tr') as HTMLElement
const refusal = (status: number, data: unknown) =>
  new AxiosError('Request failed', '', undefined, undefined, { status, data } as never)

beforeEach(() => {
  vi.clearAllMocks()
  forgetTurnForTests()
  useThemeStore.getState().setAppMode('analyzer')
  lists(waiting)
})
afterEach(() => useThemeStore.getState().setAppMode('live'))

async function press(name: RegExp) {
  render(<ActionCenterPage />)
  await screen.findByText('SBIN')
  const reads = http.get.mock.calls.length
  fireEvent.click(screen.getAllByRole('button', { name })[0])
  await waitFor(() => expect(http.post).toHaveBeenCalledTimes(1))
  // Whatever became of it, the list is read again: the order may wait no longer, or wait again.
  await waitFor(() => expect(http.get.mock.calls.length).toBeGreaterThan(reads))
}

describe('an approval on the Action Center’s page', () => {
  it.each([
    ['one order', /^Approve(?! All)/, '/action-center/approve/7'],
    ['all of them', /^Approve All/, '/action-center/approve-all'],
  ])('of %s names the mode on the page', async (_what, button, path) => {
    http.post.mockResolvedValue({ data: { status: 'success', message: 'Approved' } })
    await press(button)
    expect(http.post).toHaveBeenCalledWith(path, { expected_mode: 'analyze' })
    expect(toast.success).toHaveBeenCalledTimes(1)
  })

  it.each([
    /^Approve(?! All)/,
    /^Approve All/,
  ])('pressed in the other mode, it says so and takes the server’s (%s)', async (button) => {
    const message = 'The app was switched to Live meanwhile. Nothing was sent.'
    http.post.mockRejectedValue(
      refusal(412, { status: 'error', message, mode_changed: true, platform_mode: 'live' })
    )
    await press(button)
    expect(toast.error.mock.calls[0][0]).toBe(message)
    expect(toast.success).not.toHaveBeenCalled()
    expect(useThemeStore.getState().appMode).toBe('live')
  })

  it('pressed twice around that switch, it approves nothing into the other mode', async () => {
    const message = 'The app was switched to Live meanwhile. Nothing was sent.'
    http.post.mockRejectedValueOnce(
      refusal(412, { status: 'error', message, mode_changed: true, platform_mode: 'live' })
    )
    http.post.mockResolvedValue({ data: { status: 'success', message: 'Approved' } })
    await press(/^Approve(?! All)/)
    fireEvent.click(screen.getAllByRole('button', { name: /^Approve(?! All)/ })[0])
    await waitFor(() => expect(toast.error).toHaveBeenCalledTimes(2))
    expect(toast.error.mock.calls[1][0]).toBe(message)
    expect(http.post).toHaveBeenCalledTimes(1)
  })

  // It read "Failed to approve order", of an order that may have gone: approved or placed again, two.
  it.each([
    [/^Approve(?! All)/, /^No answer came for this approval: it may still be going through\./],
    [/^Approve All/, /^No answer came for Approve All: its orders may still be going through\./],
  ])('with no answer it says that it may have gone (%s)', async (button, words) => {
    for (const lost of [
      () => http.post.mockRejectedValue(new AxiosError('Network Error', 'ERR_NETWORK')),
      () => http.post.mockRejectedValue(refusal(504, '<html>504 Gateway Time-out</html>')),
      () => http.post.mockResolvedValue({ data: '<!doctype html><title>OpenAlgo</title>' }),
    ]) {
      vi.clearAllMocks()
      lost()
      await press(button)
      expect(toast.warning.mock.calls[0][0]).toMatch(words)
      expect(toast.warning.mock.calls[0][0]).toMatch(/Look at Orders before you approve or place/)
      expect(toast.error).not.toHaveBeenCalled()
      cleanup()
    }
  })

  it('an answer that cannot say is said in the server’s own words', async () => {
    const message = 'The order was approved, but it is not confirmed: it may have gone through.'
    http.post.mockRejectedValue(refusal(502, { status: 'warning', message }))
    await press(/^Approve(?! All)/)
    expect(toast.error.mock.calls[0][0]).toBe(message)
  })

  it('says why an approved order was not placed, long enough to read', async () => {
    const message = 'The order was approved, but it was not placed. Insufficient funds.'
    http.post.mockRejectedValue(refusal(400, { status: 'warning', message }))
    await press(/^Approve(?! All)/)
    expect(toast.error).toHaveBeenCalledWith(message, 'actionCenter', { duration: 12_000 })
  })
})

describe('a list that could not be read (M1.11)', () => {
  const SAID = /These orders could not be read just now. Any that wait for your approval still wait/

  it.each([
    ['no answer', () => http.get.mockRejectedValue(new Error('Network Error'))],
    ['a refusal', () => http.get.mockResolvedValue({ data: { status: 'error', message: 'x' } })],
  ])('is said, never drawn as none, and Try again reads it (%s)', async (_what, fails) => {
    fails()
    render(<ActionCenterPage />)
    await screen.findByText(SAID)
    expect(screen.queryByText('No orders found')).toBeNull()
    expect(screen.queryByText('0 orders')).toBeNull()
    // The counts are not known either: none of the five is a 0.
    expect(screen.getAllByText('--').length).toBeGreaterThanOrEqual(5)
    lists(waiting)
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await screen.findByText('SBIN')
    expect(screen.queryByText(SAID)).toBeNull()
  })

  it('of another tab never shows the orders of the tab before under its name', async () => {
    render(<ActionCenterPage />)
    await screen.findByText('SBIN')
    http.get.mockRejectedValue(new Error('Network Error'))
    fireEvent.mouseDown(screen.getByRole('tab', { name: /Approved/ }), { button: 0 })
    await screen.findByText(SAID)
    expect(screen.queryByText('SBIN')).toBeNull()
  })

  it('once read, stays on the page when a later read of it fails', async () => {
    render(<ActionCenterPage />)
    await screen.findByText('SBIN')
    http.get.mockRejectedValue(new Error('Network Error'))
    const reads = http.get.mock.calls.length
    fireEvent.click(screen.getByRole('button', { name: /Refresh/ }))
    await waitFor(() => expect(http.get.mock.calls.length).toBeGreaterThan(reads))
    await waitFor(() => expect(toast.error).toHaveBeenCalled())
    expect(screen.getByText('SBIN')).toBeInTheDocument()
    expect(screen.queryByText(SAID)).toBeNull()
  })
})

describe('the lists', () => {
  it('names the mode an order of the app’s own was placed in, and nothing for an alert’s', async () => {
    lists({ ...waiting, placed_in: 'Analyze mode' }, { ...waiting, id: 8, symbol: 'INFY' })
    render(<ActionCenterPage />)
    await screen.findByText('SBIN')
    expect(rowOf('SBIN')).toHaveTextContent('Placed in Analyze mode.')
    expect(rowOf('INFY')).not.toHaveTextContent('Placed in')
  })

  it('says of a close that it goes at what is still held, and of an order nothing', async () => {
    lists({ ...waiting, closes: true }, { ...waiting, id: 8, symbol: 'INFY' })
    render(<ActionCenterPage />)
    await screen.findByText('SBIN')
    expect(rowOf('SBIN')).toHaveTextContent('A close: it goes at what you still hold when you')
    expect(rowOf('INFY')).not.toHaveTextContent('A close')
  })

  it('an approved order that was not placed says so; one that was says nothing more', async () => {
    const approved = { status: 'approved' }
    lists(
      { ...approved, id: 1, symbol: 'SBIN', broker_status: 'no_action' },
      { ...approved, id: 2, symbol: 'INFY', broker_status: 'rejected' },
      { ...approved, id: 3, symbol: 'TCS', broker_status: 'complete', broker_order_id: '1' },
      { ...approved, id: 4, symbol: 'ITC', broker_status: 'rejected', broker_order_id: '2' }
    )
    render(<ActionCenterPage />)
    await screen.findByText('SBIN')
    expect(within(rowOf('SBIN')).getByText('Nothing sent')).toBeInTheDocument()
    expect(within(rowOf('INFY')).getByText('Not confirmed')).toBeInTheDocument()
    for (const symbol of ['TCS', 'ITC']) {
      expect(rowOf(symbol)).not.toHaveTextContent(/Nothing sent|Not confirmed/)
    }
  })
})
