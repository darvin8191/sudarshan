/**
 * The assistant's card (U8): on or off, connected or not, when it last read and what, what it may
 * read, and the way to connect it only while it is on and nothing is connected.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import type { AssistantState } from '@/api/system'
import { AssistantCard, connectionWords } from './AssistantCard'

vi.mock('@/api/system', () => ({ systemApi: { status: vi.fn(), disconnect: vi.fn() } }))

const HOUR = 3_600_000
const ON: AssistantState = {
  switched_on: true,
  read_only: true,
  write_scope_offered: false,
  approval_required: true,
  running: true,
  registered: true,
  address: 'https://app.example.invalid/mcp',
  words: 'The assistant is switched on, read-only. It cannot place, change or cancel orders.',
  connected: false,
  apps: [],
  last_read: null,
  reads: ["Today's books: orders, trades, positions, holdings and funds."],
}
const OFF: AssistantState = {
  ...ON,
  switched_on: false,
  running: false,
  address: '',
  words: 'The assistant is switched off.',
}

function show(assistant: AssistantState) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AssistantCard assistant={assistant} />
    </QueryClientProvider>
  )
  return screen.getByRole('region', { name: 'AI assistant' })
}

describe('the assistant card', () => {
  it('says which app is connected, since when, and what it last read', () => {
    const at = Date.now() - HOUR
    const card = show({
      ...ON,
      connected: true,
      apps: [{ name: 'Claude', since_ms: at - 48 * HOUR }],
      last_read: { at_ms: at, what: 'Journal: list trades' },
    })
    const line = within(card).getByTestId('connection')
    expect(line).toHaveTextContent(
      /^Connected: Claude \(since \d+ \w+, \d\d:\d\d\)\. Last read .*\d\d:\d\d: Journal: list trades\.$/
    )
    expect(card).not.toHaveTextContent('To connect Claude')
    expect(card).not.toHaveTextContent('https://app.example.invalid')
  })

  it('connected and quiet, not connected, not known: each its own sentence', () => {
    const apps = [{ name: 'Claude', since_ms: null }]
    expect(connectionWords({ ...ON, connected: true, apps })).toBe(
      'Connected: Claude. It has read nothing yet.'
    )
    expect(connectionWords(ON)).toBe('No AI app is connected.')
    expect(connectionWords({ ...ON, connected: null })).toBe(
      'Whether an AI app is connected could not be read just now.'
    )
    expect(connectionWords({ ...OFF, connected: true, apps })).toBe(
      'Signed in from before: Claude. It opens nothing while the assistant is off.'
    )
    const { connected: _, ...older } = ON
    expect(connectionWords(older)).toBe('') // a server that does not say
  })

  it('shows the address to add in Claude only while it is on and nothing is connected', async () => {
    const card = show(ON)
    expect(card).toHaveTextContent('add a custom connector with this address')
    expect(card).toHaveTextContent('https://app.example.invalid/mcp')
    const copied = vi.fn().mockResolvedValue(undefined)
    const user = userEvent.setup()
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: copied },
      configurable: true,
    })
    await user.click(within(card).getByRole('button', { name: 'Copy the address' }))
    expect(copied).toHaveBeenCalledWith('https://app.example.invalid/mcp')
  })

  it('lists what it can read, and that it can do nothing else', () => {
    const card = show(ON)
    expect(within(card).getByText('What it can read')).toBeInTheDocument()
    expect(card).toHaveTextContent("Today's books: orders, trades, positions, holdings and funds.")
    expect(card).toHaveTextContent('It has no way to place, change or cancel an order')
  })

  it('switched off: no address, no list, and Disconnect is still there', () => {
    const card = show(OFF)
    expect(card).toHaveTextContent('The assistant is switched off.')
    expect(card).not.toHaveTextContent('To connect Claude')
    expect(within(card).queryByText('What it can read')).toBeNull()
    expect(card.querySelector('[data-level="off"] svg')).not.toBeNull()
    expect(within(card).getByRole('button', { name: 'Disconnect the assistant' })).toBeEnabled()
  })
})
