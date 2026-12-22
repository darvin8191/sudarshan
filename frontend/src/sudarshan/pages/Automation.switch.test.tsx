/**
 * The Automation page's Log and its switch (M12.1, P3): the default Stop keeps the exit alert
 * (owner decision D6), Stop everything asks again, every button sends once, the phrase is asked
 * only where the server needs it, and Live has its own step in front of it
 * (Automation.live.test.tsx).
 */
import { fireEvent, screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({
  list: vi.fn(),
  others: vi.fn(),
  setState: vi.fn(),
  setMode: vi.fn(),
  alerts: vi.fn(),
  record: vi.fn(),
}))
vi.mock('@/sudarshan/automation/api', async (original) => ({
  ...(await original<typeof import('@/sudarshan/automation/api')>()),
  automationApi: api,
}))
vi.mock('@/sudarshan/journal/api', () => ({
  journalCall: vi.fn(async () => ({ enabled: false, data: null, message: 'off' })),
}))
vi.mock('@/sudarshan/automation/fence', async (original) => ({
  ...(await original<typeof import('@/sudarshan/automation/fence')>()),
  fenceState: vi.fn(async () => 'up' as const),
}))
const socket = vi.hoisted(() => ({ handlers: new Map<string, (event?: unknown) => void>() }))
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({
    playAlertSound: () => {},
    socket: {
      on: (event: string, handler: () => void) => socket.handlers.set(event, handler),
      off: (event: string) => socket.handlers.delete(event),
    },
  }),
}))

import { alertLine, listOf, recordOf, strategy } from '@/sudarshan/automation/fixtures'
import { waitText } from '@/sudarshan/automation/LogSheet'
import { settle as answered, pass, renderBook, where } from '@/test/bookPages'
import { fakeClock, frames } from '@/test/frames'
import Automation from './Automation'

async function settle() {
  await answered()
  await pass(10)
}
const tap = async (name: string | RegExp) => {
  fireEvent.click(screen.getByRole('button', { name }))
  await settle()
}
const done = (over = {}) => ({
  ok: true,
  status: 'success',
  strategy: strategy(over),
  messages: {},
})

beforeEach(() => {
  fakeClock()
  frames.install()
  socket.handlers.clear()
  vi.clearAllMocks()
  api.others.mockResolvedValue({ status: 'success', others: [] })
})

describe('the switch of a strategy', () => {
  it('stops new entries by default, once, and says the exit alert still closes the position', async () => {
    api.list.mockResolvedValue(
      listOf([strategy({ held_symbol: 'NIFTY24NOV26FUT', held_side: 'long' })])
    )
    api.setState.mockResolvedValue(done({ state: 'exits_only', version: 4 }))
    renderBook('/automation', <Automation />)
    await settle()
    await tap('Stop')
    expect(where()).toBe('/automation?sheet=switch&id=1')
    const sheet = within(screen.getByRole('dialog', { name: 'Stop ORB' }))
    expect(
      sheet.getByText(/Its exit alert still closes the position it holds, NIFTY 24 Nov FUT\./)
    ).toBeInTheDocument()
    const stop = sheet.getByRole('button', { name: 'Stop new entries' })
    api.list.mockResolvedValue(listOf([strategy({ state: 'exits_only', version: 4 })]))
    fireEvent.click(stop)
    fireEvent.click(stop)
    await settle()
    expect(api.setState).toHaveBeenCalledTimes(1)
    expect(api.setState).toHaveBeenCalledWith(1, 3, 'exits_only')
    expect(where()).toBe('/automation')
    expect(screen.getByTestId('auto-state')).toHaveTextContent('Stopped for new entries')
  })

  it("keeps the card's P&L through a change, whose answer reads no book", async () => {
    // v0.16.0 review M1: the server's answer to a change carries no book row (it never waits
    // on Upstox for one); the card keeps its row until the list is read again.
    const book = {
      quantity: 65,
      average_price: 25000,
      ltp: 25010,
      pnl: 650,
      today_realized_pnl: 0,
      priced_ms: Date.UTC(2026, 10, 16, 4, 45, 2),
    }
    const holding = { held_exchange: 'NFO', held_symbol: 'NIFTY24NOV26FUT', held_side: 'long' }
    api.list.mockResolvedValue(listOf([strategy({ ...holding, held_book: book })]))
    api.setState.mockResolvedValue(
      done({ ...holding, state: 'exits_only', version: 4, held_book: null })
    )
    renderBook('/automation', <Automation />)
    await settle()
    expect(screen.getByTestId('auto-pnl')).toHaveTextContent(/^Long 65/)
    await tap('Stop')
    api.list.mockReturnValue(new Promise(() => {})) // the list read after the change: not back yet
    await tap('Stop new entries')
    expect(api.setState).toHaveBeenCalledWith(1, 3, 'exits_only')
    expect(screen.getByTestId('auto-state')).toHaveTextContent('Stopped for new entries')
    expect(screen.getByTestId('auto-pnl')).toHaveTextContent(/^Long 65/)
    expect(screen.queryByText(/could not be read/)).toBeNull()
  })

  it('asks again before it stops everything, and names the position nothing will close', async () => {
    api.list.mockResolvedValue(
      listOf([strategy({ held_symbol: 'NIFTY24NOV26FUT', held_side: 'long' })])
    )
    api.setState.mockResolvedValue(done({ state: 'stopped' }))
    renderBook('/automation', <Automation />)
    await settle()
    await tap('Stop')
    await tap('Stop everything, exits too')
    expect(api.setState).not.toHaveBeenCalled()
    expect(screen.getByText(/ORB holds NIFTY 24 Nov FUT: nothing will close it\./)).toBeVisible()
    await tap('Stop everything')
    expect(api.setState).toHaveBeenCalledWith(1, 3, 'stopped')
  })

  it('starts a Sandbox strategy without a phrase, and shows a refusal as its sentence', async () => {
    api.list.mockResolvedValue(listOf([strategy({ state: 'stopped' })]))
    api.setState.mockResolvedValue({
      ok: false,
      message: 'ORB was not started: Swing already trades the same contract and product.',
    })
    renderBook('/automation', <Automation />)
    await settle()
    await tap('Start')
    const sheet = within(screen.getByRole('dialog', { name: 'Start ORB' }))
    expect(sheet.queryByLabelText('Confirm phrase')).toBeNull()
    fireEvent.click(sheet.getByRole('button', { name: 'Start' }))
    await settle()
    expect(api.setState).toHaveBeenCalledWith(1, 3, 'active', undefined)
    expect(screen.getByRole('alert')).toHaveTextContent('Swing already trades the same contract')
    expect(api.list).toHaveBeenCalledTimes(2) // read again: another screen may have changed it
  })

  it('says where its orders go, and opens the step before Live from there (C6)', async () => {
    api.list.mockResolvedValue(listOf([strategy()]))
    api.record.mockResolvedValue(recordOf())
    renderBook('/automation', <Automation />)
    await settle()
    await tap('Stop')
    expect(screen.queryByRole('button', { name: 'Set to Live' })).toBeNull() // not from here
    expect(screen.queryByLabelText('Confirm phrase')).toBeNull()
    expect(
      screen.getByText('To the Sandbox. See how it did there, and what is missing before Live.')
    ).toBeInTheDocument()
    await tap('Its record, before Live')
    expect(where()).toBe('/automation?sheet=live&id=1')
    expect(screen.getByRole('dialog', { name: 'Before Live' })).toBeInTheDocument()
    expect(api.setMode).not.toHaveBeenCalled()
  })

  it('names the button Set to Live once the server allows Live', async () => {
    api.list.mockResolvedValue(
      listOf([strategy()], { stage: 'on', live_allowed: true, live_blocked_why: null })
    )
    api.record.mockResolvedValue(recordOf({ live_allowed: true, live_blocked_why: null }))
    renderBook('/automation', <Automation />)
    await settle()
    await tap('Stop')
    await tap('Set to Live')
    expect(where()).toBe('/automation?sheet=live&id=1')
    expect(api.setMode).not.toHaveBeenCalled() // the step stands in front of it
  })

  it('sets a Live strategy back to the Sandbox in one tap, with no phrase', async () => {
    api.list.mockResolvedValue(listOf([strategy({ mode: 'live', state: 'stopped' })]))
    api.setMode.mockResolvedValue(done({ mode: 'sandbox', state: 'stopped' }))
    renderBook('/automation', <Automation />)
    await settle()
    await tap('Start')
    await tap('Set to Sandbox')
    expect(api.setMode).toHaveBeenCalledWith(1, 3, 'sandbox')
  })
})

describe('the Log of a strategy', () => {
  it('pages back through the alerts, and reads again when one arrives', async () => {
    api.list.mockResolvedValue(listOf([strategy()]))
    api.alerts.mockImplementation(async (_id: number, before?: number) =>
      before
        ? {
            status: 'success',
            alerts: [alertLine({ id: 5, verdict: 'late', sentence: 'ORB: late.' })],
            more: false,
          }
        : { status: 'success', alerts: [alertLine({ id: 7 })], more: true }
    )
    renderBook('/automation', <Automation />)
    await settle()
    await tap('Log')
    const sheet = within(screen.getByRole('dialog', { name: 'Log: ORB' }))
    expect(sheet.getByText(/order sent to be long 65/)).toBeInTheDocument()
    expect(
      sheet.getByText('Sandbox · TradingView took 1.2 s · SUDARSHAN answered in 310 ms')
    ).toBeInTheDocument()
    await tap('Earlier alerts')
    expect(api.alerts).toHaveBeenLastCalledWith(1, 7)
    expect(sheet.getByText('ORB: late.').closest('[data-verdict]')).toHaveAttribute(
      'data-verdict',
      'late'
    )
    expect(screen.queryByRole('button', { name: 'Earlier alerts' })).toBeNull()
    const reads = api.alerts.mock.calls.length
    socket.handlers.get('sudarshan_automation')?.({
      kind: 'alert',
      strategy_id: 1,
      name: 'ORB',
      verdict: 'sent',
      sentence: 'ORB: exit sent.',
      at_ms: Date.now(),
    })
    await settle()
    expect(api.alerts.mock.calls.length).toBeGreaterThan(reads)
  })

  it('says a wait as a trader does', () => {
    expect(waitText(310)).toBe('310 ms')
    expect(waitText(1200)).toBe('1.2 s')
    expect(waitText(130_000)).toBe('2 min 10 s')
  })
})
