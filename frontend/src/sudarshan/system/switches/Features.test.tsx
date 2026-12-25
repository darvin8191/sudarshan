/**
 * The Features page (M20.8, D25): each feature with its state in a word, one password a change, the
 * steps of a change until the server's answer (also while the app itself restarts), and no button
 * for what is changed on the server or on a server that cannot do it yet.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { FeatureSwitch, FeaturesState, PastChange } from '@/api/switches'

const api = vi.hoisted(() => ({ state: vi.fn(), change: vi.fn() }))
vi.mock('@/api/switches', () => ({ switchesApi: api }))

import { NO_ANSWER } from './ChangeSheet'
import Features, { FEATURES_KEY } from './Features'
import { RESTARTING } from './progress'

const MARKET = 'It can be turned on after 15:45.'
const README =
  'https://github.com/example/sudarshan/blob/v0.27.0/sudarshan/switches/README.md#installing-it-once'
const PASSWORD = 'Fake-Pass-123!' // pragma: allowlist secret

function feature(id: string, over: Partial<FeatureSwitch> = {}): FeatureSwitch {
  return {
    id,
    group: 'Alerts',
    title: id,
    what: `What ${id} does.`,
    note: '',
    off_note: '',
    state: 'off',
    restarts: ['The alerts service restarts.'],
    restarts_app: false,
    why_not: { on: '', off: '' },
    waits: '',
    ...over,
  }
}
const ALERTS = feature('market_alerts', { title: 'Market alerts', note: 'Good to know.' })
const JOURNAL = feature('journal', {
  title: 'Journal and reports',
  group: 'Portfolio and journal',
  state: 'on',
  off_note: 'No report is made while it is off.',
})
const TAX = feature('tax', {
  title: 'Tax view',
  group: 'Portfolio and journal',
  why_not: { on: 'Turn on Portfolio first.', off: '' },
})

function state(over: Partial<FeaturesState> = {}): FeaturesState {
  return {
    ready: true,
    installed: true,
    guide: { release: 'v0.27.0', url: README },
    market_until: '',
    switches: [ALERTS, JOURNAL, TAX],
    fixed: [
      { id: 'risk_guard', title: 'Risk guard', state: 'Sandbox only', why: 'It is the guard.' },
      { id: 'protect', title: 'Protect on a holding', state: 'Off', why: '' },
    ],
    change: null,
    last: [],
    ...over,
  }
}
const past = (over: Partial<PastChange>): PastChange => ({
  id: 'a1',
  switch: 'tax',
  to: 'on',
  ok: true,
  waits: false,
  text: '',
  at: 1e9,
  ...over,
})
const run = (text: string) => ({
  id: 'a1',
  switch: 'market_alerts',
  to: 'on' as const,
  title: 'Market alerts',
  step: 'restarting',
  text,
  at: 1,
})

let client: QueryClient
function show() {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/system/switches']}>
        <Features />
      </MemoryRouter>
    </QueryClientProvider>
  )
}
const card = (name: string) => screen.findByRole('region', { name })
/** The next read of the state, now rather than when its two seconds are over. */
const readAgain = () => act(() => client.refetchQueries({ queryKey: FEATURES_KEY }))

async function ask(name = 'Turn on Market alerts', password = PASSWORD) {
  const user = userEvent.setup({ delay: null })
  await user.click(await screen.findByRole('button', { name }))
  const sheet = await screen.findByRole('dialog', { name })
  if (password) {
    await user.click(within(sheet).getByLabelText('Your SUDARSHAN password'))
    await user.paste(password)
  }
  return { user, sheet }
}

beforeEach(() => {
  api.state.mockReset().mockResolvedValue(state())
  api.change.mockReset().mockResolvedValue({ id: 'a1' })
})

describe('what the page shows', () => {
  it('has a card a feature under its heading, with its state in a word and one button', async () => {
    show()
    const alerts = await card('Market alerts')
    expect(within(alerts).getByText('Off')).toBeInTheDocument()
    expect(alerts).toHaveTextContent('What market_alerts does.')
    expect(alerts).toHaveTextContent('Good to know.')
    expect(within(alerts).getAllByRole('button')).toHaveLength(1)
    const journal = await card('Journal and reports')
    expect(within(journal).getByText('On')).toBeInTheDocument()
    expect(
      within(journal).getByRole('button', { name: 'Turn off Journal and reports' })
    ).toBeEnabled()
    const group = await card('Portfolio and journal')
    expect(group).toContainElement(journal)
    expect(group).not.toContainElement(alerts)
  })

  it('says what a feature needs first instead of offering a button', async () => {
    show()
    const tax = await card('Tax view')
    expect(tax).toHaveTextContent('Turn on Portfolio first.')
    expect(within(tax).queryByRole('button')).toBeNull()
  })

  it('says in market hours what waits, and until when', async () => {
    const waits = { ...ALERTS, why_not: { on: MARKET, off: '' } }
    api.state.mockResolvedValue(state({ market_until: '15:45', switches: [waits, JOURNAL] }))
    show()
    expect(await card('Market alerts')).toHaveTextContent(MARKET)
    expect(screen.getByText(/Nothing can be turned on before 15:45/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Turn off Journal and reports' })).toBeEnabled()
  })

  it('offers both ways when the server does not know which it is', async () => {
    api.state.mockResolvedValue(state({ switches: [{ ...ALERTS, state: null }] }))
    show()
    const alerts = await card('Market alerts')
    expect(within(alerts).getByText('Not clear')).toBeInTheDocument()
    expect(
      within(alerts)
        .getAllByRole('button')
        .map((one) => one.textContent)
    ).toEqual(['Turn on', 'Turn off'])
  })

  it('shows what is changed on the server with its state, and no button', async () => {
    show()
    const fixed = await card('Changed on the server')
    expect(fixed).toHaveTextContent('Risk guard')
    expect(within(fixed).getByText('Sandbox only')).toBeInTheDocument()
    expect(fixed).toHaveTextContent('never changed from a phone')
    expect(within(fixed).queryByRole('button')).toBeNull()
  })

  it('lists the last changes, the failed ones too', async () => {
    api.state.mockResolvedValue(
      state({
        last: [
          past({ id: 'x', ok: false, text: 'Could not be turned on.' }),
          past({ id: 'y', to: 'off', text: 'Tax view is off.' }),
          past({ id: 'z', ok: false, waits: true, text: 'It waits.' }),
        ],
      })
    )
    show()
    const last = await card('Last changes')
    const lines = within(last).getAllByRole('listitem')
    expect(lines.map((one) => one.querySelector('svg')?.classList[1])).toEqual([
      'lucide-triangle-alert',
      'lucide-circle-check',
      'lucide-clock',
    ])
    expect(last).toHaveTextContent('Could not be turned on.')
  })

  it('says on top and on its card that a change waits for the close, and offers no button for it', async () => {
    const waits = 'Tax view: the server stopped half way. It finishes this by itself after 15:45.'
    api.state.mockResolvedValue(
      state({
        switches: [ALERTS, JOURNAL, { ...TAX, state: 'on', why_not: { on: '', off: '' }, waits }],
        last: [past({ id: 'z', ok: false, waits: true, text: waits })],
      })
    )
    show()
    const tax = await card('Tax view')
    expect(within(tax).getByText('Waiting')).toBeInTheDocument()
    expect(tax).toHaveTextContent(waits)
    expect(within(tax).queryByText('On')).toBeNull()
    expect(within(tax).queryByRole('button')).toBeNull()
    expect(screen.getByText(/^A change waits for the market's close: Tax view\./)).toBeVisible()
    expect(screen.getByRole('button', { name: 'Turn off Journal and reports' })).toBeEnabled()
  })

  it.each([
    [false, 'This server cannot change settings from the phone yet', 'four commands'],
    [true, 'This server takes no changes from the phone now', 'has stopped'],
  ])('names the README and shows no command and no button when it is not ready (installed: %s)', async (installed, title, says) => {
    api.state.mockResolvedValue(state({ ready: false, installed }))
    const { container } = show()
    const install = await card(title)
    expect(install).toHaveTextContent(says)
    const link = within(install).getByRole('link', {
      name: 'Open the README at GitHub, release v0.27.0',
    })
    expect(link).toHaveAttribute('href', README)
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
    expect(install).toHaveTextContent('never from a page of the app')
    expect(container.textContent).not.toMatch(/sudo|systemctl|curl /)
    expect(container.querySelector('pre, code')).toBeNull()
    expect(within(await card('Market alerts')).getByText('Off')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^(Turn|Copy)/ })).toBeNull()
  })

  it('says where the README is when the server cannot tell its address', async () => {
    api.state.mockResolvedValue(
      state({ ready: false, installed: false, guide: { release: '', url: '' } })
    )
    show()
    const install = await card('This server cannot change settings from the phone yet')
    expect(install).toHaveTextContent('The README is at GitHub: sudarshan/switches')
    expect(within(install).queryByRole('link')).toBeNull()
  })

  it('says so when it cannot be read at all, and reads again', async () => {
    api.state.mockRejectedValueOnce(new Error('down'))
    show()
    expect(await screen.findByRole('alert')).toHaveTextContent('could not be read')
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await card('Market alerts')).toBeInTheDocument()
  })
})

describe('a change', () => {
  it('asks for the password, is sent once, and is followed to the answer', async () => {
    show()
    const { user, sheet } = await ask()
    expect(sheet).toHaveTextContent('The alerts service restarts.')
    expect(sheet).toHaveTextContent('Good to know.')
    expect(within(sheet).getByLabelText('Your SUDARSHAN password')).toHaveAttribute(
      'autocomplete',
      'current-password'
    )
    api.state.mockResolvedValue(
      state({
        switches: [{ ...ALERTS, state: 'on' }, JOURNAL], // the file has it before it is over
        change: run('Restarting the alerts service.'),
      })
    )
    await user.dblClick(within(sheet).getByRole('button', { name: 'Turn on' }))
    expect(api.change.mock.calls).toEqual([['market_alerts', 'on', PASSWORD]])
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    const alerts = await card('Market alerts')
    await waitFor(() =>
      expect(alerts).toHaveTextContent('Turning on. Restarting the alerts service.')
    )
    expect(within(alerts).queryByRole('button')).toBeNull()
    expect(within(alerts).getByText('Changing')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Turn off Journal and reports' })).toBeDisabled()

    api.state.mockRejectedValue(new Error('502')) // the change took the app away with it
    await readAgain()
    await waitFor(() => expect(alerts).toHaveTextContent(RESTARTING))

    api.state.mockResolvedValue(
      state({
        switches: [{ ...ALERTS, state: 'on' }, JOURNAL],
        last: [past({ switch: 'market_alerts', text: 'It is on.' })],
      })
    )
    await readAgain()
    await waitFor(() => expect(within(alerts).getByRole('status')).toHaveTextContent('It is on.'))
    expect(within(alerts).getByText('On')).toBeInTheDocument()
    expect(within(alerts).getByRole('button', { name: 'Turn off Market alerts' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Turn off Journal and reports' })).toBeEnabled()
  })

  it('that was put back is an alert with the reason, and may be tried again', async () => {
    api.state.mockResolvedValue(state({ change: run('Restarting.') }))
    show()
    const alerts = await card('Market alerts')
    await waitFor(() => expect(alerts).toHaveTextContent('Turning on.'))
    const text = 'Market alerts could not be turned on, so it is off as before.'
    api.state.mockResolvedValue(
      state({ last: [past({ switch: 'market_alerts', ok: false, text })] })
    )
    await readAgain()
    expect(await within(alerts).findByRole('alert')).toHaveTextContent(text)
    expect(within(alerts).getByRole('button', { name: 'Turn on Market alerts' })).toBeEnabled()
  })

  it('refused stays in the sheet with its reason, and the password is gone', async () => {
    api.change.mockResolvedValue({ refused: 'That is not the password. Nothing was changed.' })
    show()
    const { user, sheet } = await ask()
    await user.click(within(sheet).getByRole('button', { name: 'Turn on' }))
    expect(await within(sheet).findByRole('alert')).toHaveTextContent('That is not the password.')
    expect(within(sheet).getByLabelText('Your SUDARSHAN password')).toHaveValue('')
    expect(within(sheet).getByRole('button', { name: 'Turn on' })).toBeDisabled()
    expect(screen.queryByText('Turning on.')).toBeNull()
  })

  it('whose answer was lost says to look at the card, never that it failed', async () => {
    api.change.mockRejectedValue(new Error('network'))
    show()
    const { user, sheet } = await ask()
    await user.click(within(sheet).getByRole('button', { name: 'Turn on' }))
    expect(await within(sheet).findByRole('alert')).toHaveTextContent(NO_ANSWER)
  })

  it('sends nothing without a password, and forgets one that was typed and not sent', async () => {
    show()
    const { user, sheet } = await ask('Turn on Market alerts', '')
    expect(within(sheet).getByRole('button', { name: 'Turn on' })).toBeDisabled()
    await user.type(within(sheet).getByLabelText('Your SUDARSHAN password'), 'half')
    await user.click(within(sheet).getByRole('button', { name: 'Close' }))
    const again = await ask('Turn on Market alerts', '')
    expect(within(again.sheet).getByLabelText('Your SUDARSHAN password')).toHaveValue('')
    expect(api.change).not.toHaveBeenCalled()
  })

  it('off says what else stops', async () => {
    show()
    const { sheet } = await ask('Turn off Journal and reports')
    expect(sheet).toHaveTextContent('No report is made while it is off.')
  })
})
