// SUDARSHAN v0.26.0: the owner's switches for one member. Each is off until it is tapped, is made
// for that member alone (never a role, never everyone), and is taken away at its own version.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ shareList: vi.fn(), shareSet: vi.fn(), shareRemove: vi.fn() }))
vi.mock('../ownerApi', async () => ({
  ...(await vi.importActual<typeof import('../ownerApi')>('../ownerApi')),
  ownerApi: api,
}))

import { OwnerError } from '../ownerApi'
import type { Share } from '../types'
import { cardOf, shareOf } from './fixtures'
import { MemberSwitches } from './MemberSwitches'
import { MEMBER_PARTS, PARTS_NOTE } from './memberParts'

function mount(shares: Share[] | Error = [], card = cardOf()) {
  let rows = shares instanceof Error ? [] : [...shares]
  api.shareList.mockImplementation(async () => {
    if (shares instanceof Error) throw shares
    return rows
  })
  api.shareSet.mockImplementation(async (sent: Partial<Share>) => {
    const made = shareOf({ ...sent, id: 40 + rows.length, version: 1 })
    rows = [...rows, made]
    return made
  })
  api.shareRemove.mockImplementation(async ({ id }: { id: number }) => {
    rows = rows.filter((row) => row.id !== id)
    return { ok: true, words: null }
  })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <MemberSwitches card={card} />
    </QueryClientProvider>
  )
}

const part = (kind: string) =>
  MEMBER_PARTS.find((each) => each.kind === kind) as (typeof MEMBER_PARTS)[number]
const ready = async () => waitFor(() => expect(screen.getAllByRole('switch')[0]).toBeEnabled())

beforeEach(() => {
  for (const fn of Object.values(api)) fn.mockReset()
})

describe('the parts a member can be given', () => {
  it('are all off for a member the owner gave nothing to, and the page says so', async () => {
    mount()
    await ready()
    expect(screen.getByText(PARTS_NOTE)).toBeTruthy()
    const switches = screen.getAllByRole('switch')
    expect(switches.length).toBeGreaterThanOrEqual(MEMBER_PARTS.length)
    for (const each of switches) expect(each.getAttribute('aria-checked')).toBe('false')
  })

  it.each(
    MEMBER_PARTS.map((each) => [each.name, each] as const)
  )('%s: one tap makes one share for this member alone, and the next takes it away', async (name, {
    kind,
    ref,
  }) => {
    mount([shareOf({ id: 7, kind, ref, member_id: 2 })]) // another member's own switch
    await ready()
    const toggle = screen.getByRole('switch', { name })
    expect(toggle.getAttribute('aria-checked')).toBe('false')
    await userEvent.click(toggle)
    expect(api.shareSet).toHaveBeenCalledTimes(1)
    expect(api.shareSet.mock.calls[0][0]).toMatchObject({
      kind,
      ref,
      member_id: 1,
      role: null,
      expires_at: null,
    })
    await waitFor(() => expect(toggle.getAttribute('aria-checked')).toBe('true'))
    await userEvent.click(toggle)
    expect(api.shareRemove).toHaveBeenCalledWith({ id: 41, version: 1 })
    await waitFor(() => expect(toggle.getAttribute('aria-checked')).toBe('false'))
  })

  it('shows the sentence of a refusal, and reads the switches again after a conflict', async () => {
    mount()
    await ready()
    api.shareSet.mockRejectedValue(
      new OwnerError('conflict', 'This was changed on another screen. Reload and try again.')
    )
    const reads = api.shareList.mock.calls.length
    await userEvent.click(screen.getByRole('switch', { name: part('own_list').name }))
    expect(await screen.findByText(/changed on another screen/)).toBeTruthy()
    await waitFor(() => expect(api.shareList.mock.calls.length).toBeGreaterThan(reads))
  })

  it('says so when they could not be read, and offers no switch that would guess', async () => {
    mount(new OwnerError('unavailable', 'The family service is not answering.'))
    expect(await screen.findByText(/could not be read just now/)).toBeTruthy()
    expect(screen.queryAllByRole('switch')).toHaveLength(0)
  })
})
