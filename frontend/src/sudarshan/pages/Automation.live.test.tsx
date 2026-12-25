/**
 * The step in front of "Set to Live" (C6, M12.11): the strategy's Sandbox record with the journal's
 * result beside it, what is missing for a sound decision, what its orders will be, and the phrase.
 * It informs: only what the server refuses holds the button back.
 */
import { fireEvent, screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({
  list: vi.fn(),
  others: vi.fn(),
  setMode: vi.fn(),
  record: vi.fn(),
}))
vi.mock('@/sudarshan/automation/api', async (original) => ({
  ...(await original<typeof import('@/sudarshan/automation/api')>()),
  automationApi: api,
}))
const journal = vi.hoisted(() => ({ call: vi.fn() }))
vi.mock('@/sudarshan/journal/api', () => ({ journalCall: journal.call }))
const fence = vi.hoisted(() => ({ state: vi.fn() }))
vi.mock('@/sudarshan/automation/fence', async (original) => ({
  ...(await original<typeof import('@/sudarshan/automation/fence')>()),
  fenceState: fence.state,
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

import { listOf, recordOf, strategy } from '@/sudarshan/automation/fixtures'
import type { RecordAnswer } from '@/sudarshan/automation/types'
import { settle as answered, pass, renderBook, where } from '@/test/bookPages'
import { fakeClock, frames } from '@/test/frames'
import Automation from './Automation'

const ALLOWED = { live_allowed: true, live_blocked_why: null } as const

async function settle() {
  await answered()
  await pass(10)
}

const metrics = (over = {}) => ({
  enabled: true,
  data: {
    metrics: {
      trips: 6,
      wins: 4,
      losses: 2,
      net_paise: 124000,
      charges_paise: 9640,
      ...over,
    },
  },
})

/** The step open from its own address, as a link or a reload opens it. */
async function openStep(record: Partial<RecordAnswer> = {}, listed = {}) {
  api.list.mockResolvedValue(
    listOf([strategy()], record.live_allowed ? { stage: 'on', ...ALLOWED, ...listed } : listed)
  )
  api.record.mockResolvedValue(recordOf(record))
  renderBook('/automation?sheet=live&id=1', <Automation />)
  await settle()
  return within(screen.getByRole('dialog', { name: 'Before Live' }))
}

beforeEach(() => {
  fakeClock()
  frames.install()
  socket.handlers.clear()
  vi.clearAllMocks()
  api.others.mockResolvedValue({ status: 'success', others: [] })
  journal.call.mockResolvedValue(metrics())
  fence.state.mockResolvedValue('open')
})

describe('the record', () => {
  it('shows the counts, from when they count, and the journal’s result beside them', async () => {
    const sheet = await openStep()
    expect(api.record).toHaveBeenCalledWith(1)
    const record = sheet.getByTestId('auto-record')
    expect(record).toHaveTextContent('Orders sent9 on 4 market days')
    expect(record).toHaveTextContent('Exits among them4')
    expect(record).toHaveTextContent('Alerts with nothing to do2')
    expect(record).toHaveTextContent('Alerts that sent nothing3')
    expect(record).not.toHaveTextContent('not confirmed')
    expect(sheet.getByText('Since 10 Nov, when it was made.')).toBeInTheDocument()
    expect(sheet.getByTestId('auto-result')).toHaveTextContent('+₹1,240.00')
    expect(record).toHaveTextContent('6 trades closed, 4 won, 2 lost, after est. charges ₹96.40')
    // the same strategy, the Sandbox's journal, from the day the record starts
    expect(journal.call).toHaveBeenCalledWith('analytics', {
      mode: 'sandbox',
      strategy: 'ORB',
      from: 20261110,
    })
    expect(sheet.getByText(/The Sandbox fills every order at once/)).toBeInTheDocument()
  })

  it('says why it counts from a later day, and one order in the singular', async () => {
    const record = { ...recordOf().record, since: 'changed' as const, sent: 1, days: 1, exits: 0 }
    const sheet = await openStep({ record: { ...record, not_confirmed: 1 } })
    expect(
      sheet.getByText('Since 10 Nov, when what it trades was last changed.')
    ).toBeInTheDocument()
    expect(sheet.getByTestId('auto-record')).toHaveTextContent('Orders sent1 on 1 market day')
    expect(sheet.getByTestId('auto-record')).toHaveTextContent('Orders not confirmed1')
  })

  it.each([
    ['a loss with its sign', metrics({ net_paise: -80000, wins: 1, losses: 5 }), /−₹800\.00/],
    ['no trade closed yet', metrics({ trips: 0 }), /No trade closed yet/],
    ['the journal is off', { enabled: false, data: null, message: 'off' }, /Journal is off/],
  ])('says %s', async (_what, answer, said) => {
    journal.call.mockResolvedValue(answer)
    const sheet = await openStep()
    expect(sheet.getByTestId('auto-record')).toHaveTextContent(said)
  })

  it('says when the journal did not answer, and still shows the counts', async () => {
    journal.call.mockRejectedValue(new Error('no'))
    const sheet = await openStep()
    expect(sheet.getByTestId('auto-record')).toHaveTextContent('The journal did not answer')
    expect(sheet.getByTestId('auto-record')).toHaveTextContent('9 on 4 market days')
  })

  it('says a record that could not be read, and reads it again when asked', async () => {
    api.list.mockResolvedValue(listOf([strategy()]))
    api.record.mockRejectedValue(new Error('No answer came from SUDARSHAN.'))
    renderBook('/automation?sheet=live&id=1', <Automation />)
    await settle()
    for (let tries = 0; tries < 4; tries += 1) await pass(20_000) // the client's own tries
    expect(screen.getByRole('alert')).toHaveTextContent('No answer came from SUDARSHAN.')
    api.record.mockResolvedValue(recordOf())
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await settle()
    expect(screen.getByTestId('auto-record')).toBeInTheDocument()
  })
})

describe('what is missing', () => {
  it('lists it first with its count, the fence among it, each with its icon', async () => {
    const sheet = await openStep()
    expect(sheet.getByTestId('auto-missing')).toHaveTextContent('4 to look at first.')
    const checks = sheet.getAllByTestId(/^auto-check-/)
    expect(checks.map((each) => [each.dataset.testid, each.dataset.ok])).toEqual([
      ['auto-check-refused', 'false'],
      ['auto-check-stage', 'false'],
      ['auto-check-guard', 'false'],
      ['auto-check-fence', 'false'],
      ['auto-check-days', 'true'],
      ['auto-check-exits', 'true'],
    ])
    expect(checks.every((each) => each.querySelector('svg'))).toBe(true)
    expect(checks[0]).toHaveTextContent('To look at: 3 alerts sent nothing: 2 came late')
    expect(checks[3]).toHaveTextContent(/The alert links are not fenced/)
    expect(checks[4]).toHaveTextContent('In order: It sent orders on 4 market days.')
  })

  it('says the fence is being looked at until it is known, then moves it to what is in order', async () => {
    let answer: (state: 'up') => void = () => {}
    fence.state.mockReturnValue(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    const sheet = await openStep()
    expect(sheet.getByTestId('auto-missing')).toHaveTextContent('3 to look at first.')
    expect(sheet.getByText('Checking whether the alert links are fenced')).toBeInTheDocument()
    answer('up')
    await settle()
    expect(sheet.getByTestId('auto-check-fence')).toHaveAttribute('data-ok', 'true')
    expect(sheet.queryByText('Checking whether the alert links are fenced')).toBeNull()
    expect(sheet.getByTestId('auto-missing')).toHaveTextContent('3 to look at first.')
  })
})

describe('what it will trade, and the button', () => {
  it('says the size, the product and what changes at once', async () => {
    const sheet = await openStep()
    for (const said of recordOf().orders) expect(sheet.getByText(said)).toBeInTheDocument()
  })

  it('is off with the server’s own reason while the server does not allow Live', async () => {
    const sheet = await openStep()
    expect(sheet.getByTestId('auto-live-blocked')).toHaveTextContent(
      'Automation is in Sandbox only. Live comes in a later release. ORB stays in the Sandbox.'
    )
    expect(sheet.getByRole('button', { name: 'Set to Live' })).toBeDisabled()
    expect(sheet.queryByLabelText('Confirm phrase')).toBeNull()
  })

  it('holds nothing back for what is missing: the phrase, one tap, one change', async () => {
    const sheet = await openStep(ALLOWED) // everything of the fixture still missing
    expect(sheet.getByTestId('auto-missing')).toHaveTextContent('4 to look at first.')
    const button = sheet.getByRole('button', { name: 'Set to Live' })
    expect(button).toBeDisabled()
    fireEvent.change(sheet.getByLabelText('Confirm phrase'), { target: { value: 'STOP' } })
    expect(button).toBeEnabled()
    api.setMode.mockResolvedValue({
      ok: true,
      status: 'success',
      strategy: strategy({ mode: 'live', version: 4 }),
      messages: {},
    })
    api.list.mockResolvedValue(
      listOf([strategy({ mode: 'live', version: 4 })], { stage: 'on', ...ALLOWED })
    )
    fireEvent.click(button)
    fireEvent.click(button)
    await settle()
    expect(api.setMode).toHaveBeenCalledTimes(1)
    expect(api.setMode).toHaveBeenCalledWith(1, 3, 'live', 'STOP')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(where()).toBe('/automation')
    expect(screen.getByTestId('auto-mode')).toHaveTextContent('Live')
  })

  it('shows a refusal as its sentence, empties the box and reads the record again', async () => {
    const sheet = await openStep(ALLOWED)
    api.setMode.mockResolvedValue({
      ok: false,
      message: 'That is not your confirm phrase. Nothing was changed.',
    })
    fireEvent.change(sheet.getByLabelText('Confirm phrase'), { target: { value: 'nope' } })
    fireEvent.click(sheet.getByRole('button', { name: 'Set to Live' }))
    await settle()
    expect(sheet.getByRole('alert')).toHaveTextContent('That is not your confirm phrase.')
    expect(sheet.getByLabelText('Confirm phrase')).toHaveValue('')
    expect(api.record).toHaveBeenCalledTimes(2)
    expect(screen.getByTestId('auto-mode')).toHaveTextContent('Sandbox')
  })

  it('reads the record again when an alert of the strategy arrives while it is open', async () => {
    await openStep()
    socket.handlers.get('sudarshan_automation')?.({
      kind: 'alert',
      strategy_id: 1,
      name: 'ORB',
      verdict: 'sent',
      sentence: 'ORB: exit sent.',
      at_ms: Date.now(),
    })
    await settle()
    expect(api.record).toHaveBeenCalledTimes(2)
  })
})
