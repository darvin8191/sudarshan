/**
 * A drafted screen on the Screener page (D35): the assistant's link fills in the rule builder from
 * what the service's compiler gives back, a draft can be pasted, one that does not fit says why, and
 * nothing is saved before Save.
 */
import { QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import {
  type InitialEntry,
  MemoryRouter,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import vectors from '../../../../sudarshan/assistant/tests/vectors/draft_links.json'

const api = vi.hoisted(() => ({
  state: vi.fn(),
  runsSince: vi.fn(),
  create: vi.fn(),
  change: vi.fn(),
  remove: vi.fn(),
  preview: vi.fn(),
  universes: vi.fn(),
  dashboard: vi.fn(),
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
import { resetScreenActionsForTests } from '@/sudarshan/screener/actions'
import { ScreenerError } from '@/sudarshan/screener/api'
import { LINK_DAMAGED, NOT_A_DRAFT } from '@/sudarshan/screener/draftLink'
import { resetScreenerPushForTests } from '@/sudarshan/screener/push'
import { WORDS } from '@/sudarshan/screener/types'
import { screenerState, screenRow } from '@/test/screener'
import Screener from './Screener'

vi.setConfig({ testTimeout: 20_000 })

const { letters, draft } = vectors.cases[0]
const LINK = `/screener?new=1#draft=${letters}`
/** What the service's compiler makes of the draft: complete, in its own form. */
const CHECKED = {
  schema: 1,
  name: 'Volume breakout',
  universe: { kind: 'fno_stocks' },
  run: { on: 'close', tf: 15 },
  where: {
    all: [
      {
        id: 'c1',
        on: true,
        left: { ind: 'rsi', p: { length: 14 }, out: 'value', tf: 15, at: 0 },
        op: 'gt',
        right: { num: '60' },
      },
    ],
  },
  rank: { by: null, order: 'desc' },
  target: null,
  alerts: {
    on: true,
    min_matches: 1,
    unique_per_day: true,
    skip_zero: true,
    tell_exits: false,
    after_trigger: 'continue',
    cooldown_runs: 0,
    max_per_day_per_symbol: 3,
    channels: null,
    columns: ['ltp', 'change_pct'],
  },
}
const preview = (spec: unknown = CHECKED) => ({
  label: 'Preview on the 10:15 to 10:30 candle, not saved',
  count: 2,
  first: [],
  not_checked: { count: 0, reasons: [] },
  spec,
})

const history = { go: (_delta: number) => {} }
function Nav() {
  const navigate = useNavigate()
  history.go = (delta) => navigate(delta)
  const location = useLocation()
  return <p data-testid="where">{`${location.pathname}${location.search}`}</p>
}
function renderPage(entries: InitialEntry[]) {
  const client = createQueryClient()
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={entries} initialIndex={entries.length - 1}>
        <Nav />
        <Routes>
          <Route path="/screener" element={<Screener />} />
          <Route path="/elsewhere" element={<p>Another page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>
  )
}
const nameBox = () => screen.getByLabelText('Name') as HTMLInputElement

beforeEach(() => {
  resetScreenActionsForTests()
  resetScreenerPushForTests()
  for (const fn of Object.values(api)) fn.mockReset()
  for (const fn of Object.values(toasts)) fn.mockReset()
  api.state.mockResolvedValue(screenerState([]))
  api.universes.mockResolvedValue({ universes: [] })
  api.runsSince.mockResolvedValue({ runs: [], more: false })
  api.preview.mockResolvedValue(preview())
})

describe('a draft in the link', () => {
  it('is checked by the service, fills in the builder from its answer, and is saved by Save alone', async () => {
    renderPage([LINK])
    expect(await screen.findByText(/Filled in from a draft/)).toBeVisible()
    expect(api.preview).toHaveBeenCalledTimes(1)
    expect(api.preview.mock.calls[0][0]).toEqual({ spec: draft })
    expect(nameBox().value).toBe('Volume breakout')
    // the service's one condition, not the three of the draft it was sent
    expect(document.querySelectorAll('[data-clause]')).toHaveLength(1)
    expect(screen.getByRole('button', { name: 'Value: RSI 14' })).toBeVisible()
    // the answer it has is the editor's own check: it is not asked a second time
    await act(() => new Promise((done) => setTimeout(done, 1_800)))
    expect(api.preview).toHaveBeenCalledTimes(1)
    expect(api.create).not.toHaveBeenCalled()

    api.create.mockResolvedValue(screenRow({ id: 9, name: 'Volume breakout' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(api.create).toHaveBeenCalledTimes(1))
    expect(api.create.mock.calls[0][0].spec).toEqual(CHECKED)
  })

  it('that does not fit says why, and a blank screen or another draft can be started', async () => {
    api.preview.mockRejectedValue(
      new ScreenerError({
        code: 'invalid',
        message:
          'Compare like with like: a price with a price, a volume with a volume, a % with a %.',
        field: 'c1.right',
      })
    )
    renderPage([LINK])
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'This draft does not fit: Compare like with like: a price with a price, a volume with a volume, a % with a %.'
    )
    expect(screen.queryByLabelText('Name')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Start with a blank one' }))
    expect(nameBox().value).toBe('')
    expect(screen.queryByText(/Filled in from a draft/)).toBeNull()
  })

  it('that was copied badly is not sent anywhere', async () => {
    renderPage([`/screener?new=1#draft=${letters.slice(0, -9)}`])
    expect(await screen.findByRole('alert')).toHaveTextContent(LINK_DAMAGED)
    expect(api.preview).not.toHaveBeenCalled()
  })

  it('is tried again when the service did not answer', async () => {
    api.preview.mockRejectedValueOnce(
      new ScreenerError({ code: 'unanswered', message: WORDS.unanswered, field: null })
    )
    renderPage([LINK])
    expect(await screen.findByRole('alert')).toHaveTextContent(WORDS.unanswered)
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText(/Filled in from a draft/)).toBeVisible()
    expect(api.preview.mock.calls[1][0]).toEqual({ spec: draft })
  })

  it('is taken once: closing a sheet over it keeps what was changed', async () => {
    renderPage(['/elsewhere', LINK])
    await screen.findByText(/Filled in from a draft/)
    await userEvent.type(nameBox(), ' two')
    await userEvent.click(screen.getByRole('button', { name: /^Alerts/ }))
    expect(screen.getByTestId('where').textContent).toBe('/screener?new=1&sheet=alerts')
    act(() => history.go(-1))
    await waitFor(() => expect(screen.getByTestId('where').textContent).toBe('/screener?new=1'))
    expect(nameBox().value).toBe('Volume breakout two')
    expect(api.preview.mock.calls.filter(([sent]) => sent.spec.name === draft.name)).toHaveLength(1)
  })

  it('from an app that gives no form back says that it was not checked', async () => {
    api.preview.mockResolvedValue({ ...preview(), spec: undefined })
    renderPage([LINK])
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The screener could not check this draft. Try again in a minute.'
    )
  })
})

describe('a pasted draft', () => {
  const open = async () => {
    renderPage(['/elsewhere', '/screener?new=1'])
    await userEvent.click(await screen.findByRole('button', { name: 'Paste a draft' }))
    // the sheet lets no tap through for half a second after it opens
    await act(() => new Promise((done) => setTimeout(done, 600)))
    return screen.getByLabelText('The draft')
  }
  const take = () =>
    userEvent.click(screen.getByRole('button', { name: 'Check it and fill it in' }))

  it('fills in the builder as the link does', async () => {
    const box = await open()
    expect(
      (screen.getByRole('button', { name: 'Check it and fill it in' }) as HTMLButtonElement)
        .disabled
    ).toBe(true)
    await userEvent.click(box)
    await userEvent.paste(`Here you go:\n${JSON.stringify(draft)}`)
    await take()
    expect(await screen.findByText(/Filled in from a draft/)).toBeVisible()
    expect(api.preview.mock.calls[0][0]).toEqual({ spec: draft })
    expect(nameBox().value).toBe('Volume breakout')
    await waitFor(() => expect(screen.queryByLabelText('The draft')).toBeNull())
  })

  it('that is none says so and sends nothing', async () => {
    const box = await open()
    await userEvent.click(box)
    await userEvent.paste('RSI above 60')
    await take()
    expect(await screen.findByRole('alert')).toHaveTextContent(NOT_A_DRAFT)
    expect(api.preview).not.toHaveBeenCalled()
  })
})
