/** Convert on a position's sheet (M6.9): where it stands, what it shows first, and one ask a tap. */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { AxiosError, type AxiosResponse } from 'axios'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const post = vi.hoisted(() => vi.fn())
const ask = vi.hoisted(() => vi.fn())
vi.mock('@/api/client', () => ({ apiClient: { post }, webClient: { post: ask } }))
const toast = vi.hoisted(() => ({
  success: vi.fn(),
  info: vi.fn(),
  warning: vi.fn(),
  error: vi.fn(),
}))
vi.mock('@/utils/toast', () => ({ showToast: toast }))

import { coverFromBooks } from '@/sudarshan/books/cards/PositionActions'
import { noteOrderFeatures } from '@/sudarshan/books/orderFeatures'
import { MARGIN_SETTLE_MS } from '@/sudarshan/ticket/MarginLine'
import type { Order, Position } from '@/types/trading'
import { CONVERTED_REREAD_MS, ConvertEntry } from './ConvertEntry'

const CE = 'NIFTY29DEC2625900CE'
const POSITION = {
  symbol: CE,
  exchange: 'NFO',
  product: 'MIS',
  quantity: 130,
  average_price: 102.4,
  ltp: 118,
  pnl: 0,
  pnlpercent: 0,
} as unknown as Position
const STOP = {
  orderid: 'S',
  symbol: CE,
  exchange: 'NFO',
  action: 'SELL',
  product: 'MIS',
  pricetype: 'SL',
  quantity: 130,
  price: 87.1,
  trigger_price: 88,
  order_status: 'trigger pending',
  timestamp: '23-Dec-2026 09:31:00',
} as unknown as Order
const ENTRY = {
  ...STOP,
  orderid: 'E',
  action: 'BUY',
  pricetype: 'MARKET',
  trigger_price: 0,
  order_status: 'complete',
  timestamp: '23-Dec-2026 09:20:00',
} as unknown as Order

const reread = vi.fn()
function show({
  position = POSITION,
  sandbox = false,
  orders = [ENTRY],
  exitHeld = false,
}: {
  position?: Position
  sandbox?: boolean
  orders?: Order[]
  exitHeld?: boolean
} = {}) {
  const cover = coverFromBooks({
    positions: [position],
    orders,
    at: 1,
    failed: false,
    refresh: async () => {},
  })
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <ConvertEntry
          position={position}
          apiKey="test-key"
          sandbox={sandbox}
          cover={cover}
          exitHeld={exitHeld}
          onConverted={reread}
        />
      </MemoryRouter>
    </QueryClientProvider>
  )
}
const settle = async (ms = 0) => {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}
async function sheet(options: Parameters<typeof show>[0] = {}, name = 'Convert to NRML') {
  show(options)
  fireEvent.click(screen.getByRole('button', { name: new RegExp(`^${name}`) }))
  await settle()
  await settle(MARGIN_SETTLE_MS)
  return screen.getByRole('dialog', { name: new RegExp(`^${name}|^Convert to Delivery`) })
}
const failed = (status: number | null, data?: unknown) =>
  new AxiosError(
    'test only',
    undefined,
    undefined,
    {},
    status === null ? undefined : ({ status, data } as AxiosResponse)
  )
const done = (outcome: string, left: unknown[] = []) => ({
  data: { status: 'success', outcome, message: `It is ${outcome}.`, left },
})

beforeEach(() => {
  vi.useFakeTimers()
  noteOrderFeatures({ convert_position: 'on' })
  reread.mockReset()
  ask.mockReset().mockResolvedValue(done('converted'))
  for (const each of Object.values(toast)) each.mockReset()
  post.mockReset().mockImplementation(async (path: string, body: { positions?: unknown[] }) => {
    if (path === '/symbol')
      return { data: { status: 'success', data: { lotsize: 65, tick_size: 0.05 } } }
    if (path === '/funds')
      return { data: { status: 'success', data: { availablecash: '120000.00', collateral: '0' } } }
    const [row] = body.positions as Array<{ product: string; quantity: string }>
    const each = row.product === 'MIS' ? 100 : 150
    return {
      data: { status: 'success', data: { total_margin_required: each * Number(row.quantity) } },
    }
  })
})
afterEach(() => {
  noteOrderFeatures(null)
  vi.useRealTimers()
})

describe('where it stands', () => {
  it.each([
    ['off', false, false],
    ['sandbox', false, false],
    ['sandbox', true, true],
    ['on', false, true],
    ['yes', true, false],
  ])('stage %s, sandbox %s: %s', (stage, sandbox, offered) => {
    noteOrderFeatures({ convert_position: stage })
    show({ sandbox })
    expect(screen.queryByRole('button', { name: /^Convert to NRML/ }) !== null).toBe(offered)
  })
  it('not on a position that is kept already, and it waits for an exit on its way', () => {
    const view = show({ position: { ...POSITION, product: 'NRML' } })
    expect(screen.queryByRole('button')).toBeNull()
    view.unmount()
    show({ exitHeld: true })
    expect(screen.getByRole('button', { name: 'Convert to NRML' })).toBeDisabled()
  })
})

describe('the sheet', () => {
  it('says what changes, the margin first, and the stop that stays, before anything is asked', async () => {
    const dialog = await sheet({ orders: [ENTRY, STOP] })
    expect(dialog).toHaveTextContent('Convert to NRML (carry forward)')
    expect(dialog).toHaveTextContent('As NRML it stays open overnight, until you exit it')
    expect(dialog.querySelector('[data-convert-margin="read"]')).toHaveTextContent(
      'As NRML it needs ₹19,500.00. As MIS it needs ₹13,000.00, so about ₹6,500.00 more. Available ₹1,20,000.00.'
    )
    expect(dialog.querySelector('[data-convert-stays]')).toHaveTextContent(
      'This order stays in MIS and does not follow: sell 130 if it falls to ₹88.00. After converting, cancel it and place a new one.'
    )
    expect(ask).not.toHaveBeenCalled()
  })

  it('a part goes by whole lots, and its margin is read again for it', async () => {
    const dialog = await sheet()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Lower the quantity by one lot' }))
    expect(within(dialog).getByLabelText(/Quantity to convert, of 130/)).toHaveValue('65')
    expect(dialog.querySelector('[data-convert-margin]')).toHaveAttribute(
      'data-convert-margin',
      'reading'
    )
    await settle(MARGIN_SETTLE_MS)
    expect(dialog.querySelector('[data-convert-margin]')).toHaveTextContent('₹9,750.00')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Lower the quantity by one lot' }))
    expect(within(dialog).getByLabelText(/Quantity to convert/)).toHaveValue('65')
    fireEvent.change(within(dialog).getByLabelText(/Quantity to convert/), {
      target: { value: '100' },
    })
    expect(dialog).toHaveTextContent('Enter whole lots of 65, 130 at most.')
    expect(within(dialog).getByRole('button', { name: 'Convert' })).toBeDisabled()
  })

  it('one tap asks once, with the mode and the position on screen', async () => {
    const dialog = await sheet()
    const button = within(dialog).getByRole('button', { name: 'Convert all 130' })
    fireEvent.click(button)
    fireEvent.click(button)
    fireEvent.click(button)
    await settle()
    expect(ask).toHaveBeenCalledTimes(1)
    const [path, body] = ask.mock.calls[0]
    expect(path).toBe('/sudarshan/books/api/convert')
    expect(body).toMatchObject({
      mode: 'live',
      exchange: 'NFO',
      symbol: CE,
      side: 'LONG',
      quantity: 130,
    })
    expect(body.request).toMatch(/^[A-Za-z0-9-]{8,64}$/)
    expect(toast.success).toHaveBeenCalledWith('It is converted.', 'positions', undefined)
    expect(screen.queryByRole('dialog')).toBeNull()
    // The positions are read at once and once more a moment later.
    expect(reread).toHaveBeenCalledTimes(1)
    await settle(CONVERTED_REREAD_MS)
    expect(reread).toHaveBeenCalledTimes(2)
  })

  it('shares become Delivery one by one, a short option is asked as a short, Analyze says so', async () => {
    noteOrderFeatures({ convert_position: 'sandbox' })
    const shares = { ...POSITION, symbol: 'SBIN', exchange: 'NSE', quantity: 40 } as Position
    const dialog = await sheet({ position: shares, sandbox: true }, 'Convert to Delivery')
    expect(dialog).toHaveTextContent('Analyze mode is on, so nothing goes to Upstox.')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Lower the quantity by one share' }))
    await settle(MARGIN_SETTLE_MS)
    fireEvent.click(within(dialog).getByRole('button', { name: /^Convert 39/ }))
    await settle()
    expect(ask.mock.calls[0][1]).toMatchObject({ mode: 'sandbox', quantity: 39, side: 'LONG' })
  })

  it('a short is asked as a short', async () => {
    const dialog = await sheet({ position: { ...POSITION, quantity: -65 } as Position })
    expect(dialog).toHaveTextContent('All of it: 65.')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Convert 65' }))
    await settle()
    expect(ask.mock.calls[0][1]).toMatchObject({ side: 'SHORT', quantity: 65 })
  })
})

describe('what became of it', () => {
  it('names the stop that did not follow where it stays on screen', async () => {
    ask.mockResolvedValue(done('accepted', [{ kind: 'stop', quantity: 130 }]))
    const dialog = await sheet()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Convert all 130' }))
    await settle()
    expect(toast.info).toHaveBeenCalledWith('It is accepted.', 'positions', {
      description: 'Your stop is still an MIS order. Cancel it in Orders and place a new one.',
      duration: 12_000,
    })
  })

  it('a refusal stays on the sheet in the server’s words and can be asked again', async () => {
    const body = { status: 'error', outcome: 'refused', message: 'Upstox did not convert it.' }
    ask.mockRejectedValueOnce(failed(409, body))
    const dialog = await sheet()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Convert all 130' }))
    await settle()
    expect(dialog.querySelector('[data-convert-said="refused"]')).toHaveTextContent(
      'Upstox did not convert it.'
    )
    expect(reread).not.toHaveBeenCalled()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Convert all 130' }))
    await settle()
    expect(ask).toHaveBeenCalledTimes(2)
    expect(ask.mock.calls[0][1].request).not.toBe(ask.mock.calls[1][1].request)
  })

  it('no answer is not confirmed: it is not offered again and the positions are read', async () => {
    ask.mockRejectedValue(failed(null))
    const dialog = await sheet()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Convert all 130' }))
    await settle()
    expect(dialog.querySelector('[data-convert-said="unconfirmed"]')).toHaveTextContent(
      /^No answer came: this conversion may still be going through\./
    )
    expect(within(dialog).queryByRole('button', { name: /^Convert/ })).toBeNull()
    expect(within(dialog).getAllByRole('button', { name: 'Close' }).length).toBeGreaterThan(0)
    expect(toast.warning).toHaveBeenCalledTimes(1)
    expect(reread).toHaveBeenCalledTimes(1)
  })
})
