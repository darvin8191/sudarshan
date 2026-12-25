/**
 * Deleting a strategy on the Automation page (M12.1, C6): from Edit, after a question that says what
 * goes and what stays; never while its book shows a position; sent once; the server's refusal read
 * out; and the log of a deleted strategy still there to read.
 */
import { fireEvent, screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({
  list: vi.fn(),
  others: vi.fn(),
  remove: vi.fn(),
  alerts: vi.fn(),
}))
vi.mock('@/sudarshan/automation/api', async (original) => ({
  ...(await original<typeof import('@/sudarshan/automation/api')>()),
  automationApi: api,
}))
vi.mock('@/sudarshan/journal/api', () => ({
  journalCall: vi.fn(async () => ({ enabled: false, data: null, message: 'off' })),
}))
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket: { on: () => {}, off: () => {} } }),
}))
const toast = vi.hoisted(() => ({ success: vi.fn() }))
vi.mock('@/utils/toast', () => ({ showToast: toast }))

import { alertLine, listOf, strategy } from '@/sudarshan/automation/fixtures'
import type { ListAnswer } from '@/sudarshan/automation/types'
import { settle as answered, pass, renderBook, where } from '@/test/bookPages'
import { fakeClock, frames } from '@/test/frames'
import Automation from './Automation'

const GONE = { id: 1, name: 'ORB', deleted_ms: Date.UTC(2026, 10, 16, 4, 50) }
const SAID =
  'ORB is deleted. Its alert link no longer works, so remove its alert in TradingView too. Its log is kept.'
const HOLDING = { held_exchange: 'NFO', held_symbol: 'NIFTY24NOV26FUT', held_side: 'long' }
const book = (quantity: number) => ({
  quantity,
  average_price: 25000,
  ltp: 25010,
  pnl: 0,
  today_realized_pnl: 0,
  priced_ms: Date.UTC(2026, 10, 16, 4, 45, 2),
})

async function settle() {
  await answered()
  await pass(10)
}
const tap = async (name: string | RegExp) => {
  fireEvent.click(screen.getByRole('button', { name }))
  await settle()
}
const question = () =>
  screen.getByRole('dialog', { name: 'Delete this strategy?', description: 'ORB' })
async function open(list: ListAnswer, path = '/automation?sheet=delete&id=1') {
  api.list.mockResolvedValue(list)
  renderBook(path, <Automation />)
  await settle()
}

beforeEach(() => {
  fakeClock()
  frames.install()
  vi.clearAllMocks()
  api.others.mockResolvedValue({ status: 'success', others: [] })
  api.alerts.mockResolvedValue({ status: 'success', alerts: [alertLine()], more: false })
})

describe('deleting a strategy', () => {
  it('asks first, from Edit, saying what goes and what stays, and Keep it changes nothing', async () => {
    await open(listOf([strategy()]), '/automation')
    expect(screen.queryByRole('button', { name: /Delete/ })).toBeNull() // not on the card
    await tap('Edit')
    await tap('Delete this strategy')
    expect(where()).toBe('/automation?sheet=delete&id=1')
    const asked = within(question())
    expect(asked.getByText(/Its alert link stops working at once\./)).toBeInTheDocument()
    expect(asked.getByText(/Remove its alert in TradingView too\./)).toBeInTheDocument()
    expect(asked.getByText(/Its log is kept, under Deleted strategies/)).toBeInTheDocument()
    await tap('Keep it')
    expect(where()).toBe('/automation')
    expect(screen.getByTestId('auto-card-1')).toBeInTheDocument()
    expect(api.remove).not.toHaveBeenCalled()
  })

  it('has no Delete on the form of a new strategy', async () => {
    await open(listOf([strategy()]), '/automation?sheet=new')
    expect(screen.getByRole('button', { name: 'Create strategy' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Delete/ })).toBeNull()
  })

  it('sends once however it is tapped, the card goes, and its log is there to read', async () => {
    await open(listOf([strategy(), strategy({ id: 2, name: 'Second' })]))
    let answer = (_: unknown) => {}
    api.remove.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    const button = within(question()).getByRole('button', { name: 'Delete it' })
    fireEvent.click(button)
    fireEvent.click(button)
    await settle()
    expect(button).toBeDisabled()
    expect(within(question()).getByRole('button', { name: 'Keep it' })).toBeDisabled()
    api.list.mockResolvedValue({
      ...listOf([strategy({ id: 2, name: 'Second' })]),
      deleted: [GONE],
    })
    answer({ ok: true, status: 'success', message: SAID })
    await settle()
    expect(api.remove).toHaveBeenCalledTimes(1)
    expect(api.remove).toHaveBeenCalledWith(1, 3)
    expect(toast.success).toHaveBeenCalledWith(SAID)
    expect(where()).toBe('/automation')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.queryByTestId('auto-card-1')).toBeNull()
    expect(screen.getByTestId('auto-card-2')).toBeInTheDocument()
    const gone = within(screen.getByRole('region', { name: 'Deleted strategies' }))
    fireEvent.click(gone.getByRole('button', { name: /^ORB/ }))
    await settle()
    expect(where()).toBe('/automation?sheet=log&id=1')
    const log = within(screen.getByRole('dialog', { name: 'Log: ORB' }))
    expect(log.getByText('ORB: order sent to be long 65 NIFTY 24 Nov FUT.')).toBeInTheDocument()
    expect(api.alerts).toHaveBeenCalledWith(1, undefined)
  })

  it('offers no Delete while its book shows the position, and says where to close it', async () => {
    await open(listOf([strategy({ ...HOLDING, held_book: book(65) })]))
    const asked = within(question())
    expect(asked.getByText(/ORB holds NIFTY 24 Nov FUT\./)).toBeInTheDocument()
    expect(asked.getByRole('link', { name: 'Open Positions' })).toHaveAttribute(
      'href',
      '/positions'
    )
    expect(asked.queryByRole('button', { name: 'Delete it' })).toBeNull()
  })

  it('offers no Delete while the book of a held position could not be read', async () => {
    await open(listOf([strategy({ ...HOLDING, held_book: null })]))
    expect(within(question()).queryByRole('button', { name: 'Delete it' })).toBeNull()
  })

  it('offers it once the position was closed by hand', async () => {
    await open(listOf([strategy({ ...HOLDING, held_book: book(0) })]))
    expect(within(question()).getByRole('button', { name: 'Delete it' })).toBeEnabled()
  })

  it("reads out the server's refusal, keeps the strategy, and can be tried again", async () => {
    await open(listOf([strategy()]))
    const why =
      'ORB was not deleted: its order for NIFTY 24 Nov FUT is still open and could fill, and with ORB gone no alert would close that position. Cancel it in Orders first.'
    api.remove.mockResolvedValueOnce({ ok: false, message: why })
    await tap('Delete it')
    expect(within(question()).getByRole('alert')).toHaveTextContent(why)
    expect(toast.success).not.toHaveBeenCalled()
    expect(api.list).toHaveBeenCalledTimes(2) // another screen may have changed it
    api.remove.mockResolvedValueOnce({ ok: true, status: 'success', message: SAID })
    api.list.mockResolvedValue(listOf([]))
    await tap('Delete it')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByTestId('auto-empty')).toBeInTheDocument()
  })

  it('shows no list of deleted strategies when there is none, nor from a server without one', async () => {
    const { deleted: _none, ...older } = listOf([strategy()])
    await open(older as ListAnswer, '/automation')
    expect(screen.queryByRole('region', { name: 'Deleted strategies' })).toBeNull()
    expect(screen.getByTestId('auto-card-1')).toBeInTheDocument()
  })
})
