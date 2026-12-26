/**
 * NIFTY 100, 200 and 500 from the owner's own file on the Screener page (M9.2 D4): the card in the
 * Library, the two steps of the sheet, what is refused, and that nothing is kept before he agrees.
 */
import { QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes, useNavigate } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({
  state: vi.fn(),
  runsSince: vi.fn(),
  preview: vi.fn(),
  universes: vi.fn(),
  presets: vi.fn(),
  dashboard: vi.fn(),
  listCheck: vi.fn(),
  listKeep: vi.fn(),
}))
vi.mock('@/sudarshan/screener/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/screener/api')>()),
  screenerApi: api,
}))
const toasts = vi.hoisted(() => ({
  success: vi.fn(),
  error: vi.fn(),
  warning: vi.fn(),
  info: vi.fn(),
}))
vi.mock('@/utils/toast', () => ({ toast: toasts, showToast: toasts }))
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ socket: null }),
}))

import { createQueryClient } from '@/app/providers'
import { ScreenerError } from '@/sudarshan/screener/api'
import { MOST_BYTES, savedOn } from '@/sudarshan/screener/NiftyLists'
import { resetScreenerPushForTests } from '@/sudarshan/screener/push'
import type { GivenList, ListCheck } from '@/sudarshan/screener/types'
import { screenerState } from '@/test/screener'
import Screener from './Screener'

vi.setConfig({ testTimeout: 20_000 })

const none = (id: string, name: string): GivenList => ({
  id,
  name,
  as_of: null,
  shares: null,
  old: false,
  line: 'No list yet.',
})
const OLD: GivenList = {
  id: 'NIFTY200',
  name: 'NIFTY 200',
  as_of: '2026-05-01',
  shares: 200,
  old: true,
  line: '200 shares, list of 1 May 2026. It is 241 days old: give the new file.',
}
const GIVEN = [none('NIFTY100', 'NIFTY 100'), OLD, none('NIFTY500', 'NIFTY 500')]
const FOUND: ListCheck = {
  list: 'NIFTY500',
  name: 'NIFTY 500',
  symbols: ['AAA', 'BBB'],
  found: 499,
  missing: ['DUMMY1'],
  lines: ["499 shares are on today's contract list.", 'Not on it: DUMMY1.'],
  cost: ['A screen on this list checks once a day.'],
  today: '2026-12-28',
  kept: GIVEN[2],
}
const SPIKE = {
  key: 'volume_spike',
  name: 'Volume spike',
  about: 'Twice its usual volume.',
  usable: false,
  where: 'NIFTY 500 · after the close',
  spec: null,
  reason: 'Waits for the NIFTY 500 list of stocks: give its file below, under NIFTY lists.',
  list: 'NIFTY500',
}
const file = (size = 30_000, at = Date.parse('2026-12-26T23:50:00+05:30')) =>
  new File(['x'.repeat(size)], 'list.csv', { type: 'text/csv', lastModified: at })

let back: () => void
function Shown() {
  const go = useNavigate()
  back = () => void go(-1)
  return <Screener />
}
function open(at = '/screener?tab=library') {
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[at]}>
        <Routes>
          <Route path="*" element={<Shown />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>
  )
  return userEvent.setup({ applyAccept: false })
}
const sheet = () => screen.findByRole('dialog')
/** The half second in which a sheet takes no tap (openGuard.ts), waited out. */
const settled = () => waitFor(() => expect(document.querySelector('[data-settling]')).toBeNull())
async function choose(user: ReturnType<typeof userEvent.setup>, name: string, chosen: File) {
  await settled()
  await user.click(await screen.findByRole('button', { name: `Choose the file of ${name}` }))
  await user.upload(screen.getByTestId('list-file'), chosen)
}

beforeEach(() => {
  resetScreenerPushForTests()
  for (const mock of [...Object.values(api), ...Object.values(toasts)]) mock.mockReset()
  api.state.mockResolvedValue(screenerState())
  api.runsSince.mockResolvedValue({ runs: [], more: false })
  api.dashboard.mockResolvedValue({ version: 1, widgets: [] })
  api.presets.mockResolvedValue({ presets: [SPIKE] })
  api.universes.mockResolvedValue({
    universes: [{ kind: 'fno_stocks', label: 'F&O stocks', note: null }],
    given: GIVEN,
  })
  api.listCheck.mockResolvedValue(FOUND)
  api.listKeep.mockResolvedValue({ given: GIVEN })
})

describe('the day a list is of', () => {
  it.each([
    ['2026-12-26T23:50:00+05:30', '2026-12-26'],
    ['2026-12-27T00:10:00+05:30', '2026-12-27'],
    ['2026-12-30T10:00:00+05:30', '2026-12-28'],
    ['2001-01-01T10:00:00+05:30', '2026-12-28'],
  ])('of a file saved at %s is %s', (at, day) => {
    expect(savedOn(Date.parse(at), '2026-12-28')).toBe(day)
  })
  it('is today when the phone gives no time', () => {
    expect(savedOn(0, '2026-12-28')).toBe('2026-12-28')
    expect(savedOn(Number.NaN, '2026-12-28')).toBe('2026-12-28')
  })
})

describe('giving a NIFTY list', () => {
  it('says which lists are here, and opens from the preset that waits for one', async () => {
    const user = open()
    const card = await waitFor(() => {
      const found = document.querySelector<HTMLElement>('[data-nifty-lists]')
      expect(found).not.toBeNull()
      return found as HTMLElement
    })
    expect(card).toHaveTextContent('NIFTY 500')
    expect(card).toHaveTextContent('It is 241 days old: give the new file.')
    await user.click(screen.getByRole('button', { name: 'Give the list' }))
    expect(await sheet()).toHaveTextContent('SUDARSHAN downloads none of these.')
  })

  it('shows what the server found, and keeps it with its day only when he agrees', async () => {
    const user = open('/screener?tab=library&sheet=lists')
    const chosen = file()
    await choose(user, 'NIFTY 500', chosen)
    expect(await screen.findByText("499 shares are on today's contract list.")).toBeVisible()
    expect(api.listCheck).toHaveBeenCalledExactlyOnceWith('NIFTY500', chosen)
    expect(api.listKeep).not.toHaveBeenCalled()
    expect(screen.getByLabelText('Downloaded on')).toHaveValue('2026-12-26')
    await settled()
    const reads = api.presets.mock.calls.length
    await user.click(screen.getByRole('button', { name: 'Keep this list' }))
    await waitFor(() => expect(toasts.success).toHaveBeenCalledOnce())
    expect(api.listKeep).toHaveBeenCalledExactlyOnceWith({
      list: 'NIFTY500',
      symbols: ['AAA', 'BBB'],
      as_of: '2026-12-26',
    })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    await waitFor(() => expect(api.presets.mock.calls.length).toBeGreaterThan(reads))
  })

  it('says why a file cannot be used, and takes another one', async () => {
    const user = open('/screener?tab=library&sheet=lists')
    const words = 'This file has 50 shares, and NIFTY 100 has about 100.'
    api.listCheck.mockRejectedValueOnce(
      new ScreenerError({ code: 'bad_request', message: words, field: null })
    )
    await choose(user, 'NIFTY 100', file())
    expect(await screen.findByRole('alert')).toHaveTextContent(words)
    await choose(user, 'NIFTY 100', file())
    expect(await screen.findByRole('button', { name: 'Keep this list' })).toBeVisible()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('never sends a file larger than the server takes', async () => {
    const user = open('/screener?tab=library&sheet=lists')
    await choose(user, 'NIFTY 200', file(MOST_BYTES + 1))
    expect(await screen.findByRole('alert')).toHaveTextContent('larger than 200 KB')
    expect(api.listCheck).not.toHaveBeenCalled()
  })

  it('says before he agrees that the file is older than the list that is here', async () => {
    const user = open('/screener?tab=library&sheet=lists')
    api.listCheck.mockResolvedValue({
      ...FOUND,
      kept: { ...FOUND.kept, as_of: '2026-12-27', shares: 501, line: '501 shares.' },
    })
    await choose(user, 'NIFTY 500', file()) // saved on the 26th
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'This file is older than the list that is here'
    )
    expect(screen.queryByRole('button', { name: 'Keep this list' })).toBeNull()
    // the day is his to put right: of the same day, or a later one, it is not older
    fireEvent.change(screen.getByLabelText('Downloaded on'), { target: { value: '2026-12-27' } })
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByRole('button', { name: 'Keep this list' })).toBeEnabled()
    fireEvent.change(screen.getByLabelText('Downloaded on'), { target: { value: '2026-12-20' } })
    await settled()
    await user.click(screen.getByRole('button', { name: 'Keep the older list' }))
    await waitFor(() => expect(api.listKeep).toHaveBeenCalledOnce())
    expect(api.listKeep.mock.calls[0][0].as_of).toBe('2026-12-20')
  })

  it('says so when a list could not be kept, and keeps the sheet open', async () => {
    const user = open('/screener?tab=library&sheet=lists')
    api.listKeep.mockRejectedValueOnce(
      new ScreenerError({ code: 'unanswered', message: 'x', field: null })
    )
    await choose(user, 'NIFTY 500', file())
    await screen.findByRole('button', { name: 'Keep this list' })
    await settled()
    await user.click(screen.getByRole('button', { name: 'Keep this list' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Not confirmed.')
    expect(toasts.success).not.toHaveBeenCalled()
  })

  it('an answer that comes after the sheet was closed changes nothing', async () => {
    const user = open()
    await user.click(await screen.findByRole('button', { name: 'Give the list' }))
    let answer: (found: ListCheck) => void = () => {}
    api.listCheck.mockReturnValueOnce(
      new Promise((resolve) => {
        answer = resolve
      })
    )
    await choose(user, 'NIFTY 500', file())
    expect(await screen.findByText('Reading the NIFTY 500 file')).toBeVisible()
    act(() => back())
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    await act(async () => answer(FOUND))
    await user.click(screen.getByRole('button', { name: 'Give the list' }))
    expect(await sheet()).toHaveTextContent('SUDARSHAN downloads none of these.')
    expect(screen.queryByRole('button', { name: 'Keep this list' })).toBeNull()
  })

  it('asks for nothing while the page shows neither the Library nor the sheet', async () => {
    open('/screener?tab=screens')
    expect(await screen.findByRole('tab', { name: 'Screens' })).toBeVisible()
    await waitFor(() => expect(api.state).toHaveBeenCalled())
    await act(async () => {})
    expect(api.universes).not.toHaveBeenCalled()
  })

  it('is offered where a screen says where it looks, while a list is missing or old', async () => {
    const user = open('/screener?new=1')
    await user.click(await screen.findByRole('button', { name: 'Give a NIFTY list' }))
    expect(await sheet()).toHaveTextContent('NIFTY 100')
  })
})
