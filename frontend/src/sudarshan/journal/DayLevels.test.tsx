import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const journalData = vi.hoisted(() => vi.fn())
vi.mock('./api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./api')>()),
  journalData,
}))

import { render } from '@/test/test-utils'
import { JournalError } from './api'
import { DayLevels } from './DayLevels'
import { WORDS } from './dayLevels'
import type { DayLevels as Levels } from './types'

const levels = (over: Partial<Levels> = {}): Levels => ({
  loss_paise: null,
  profit_paise: null,
  giveback_pct: null,
  giveback_floor_paise: null,
  version: 4,
  spoken: [],
  ...over,
})

function serve(read: Levels, write: () => unknown = () => ({ id: null, version: 5, words: null })) {
  journalData.mockImplementation(async (op: string) => (op === 'day_levels_get' ? read : write()))
}

describe('DayLevels', () => {
  beforeEach(() => {
    journalData.mockReset()
  })

  it('starts with nothing set and nothing to save', async () => {
    serve(levels())
    render(<DayLevels version={4} delivering onSaved={() => {}} />)
    expect(await screen.findByLabelText("Tell me when today's loss reaches (₹)")).toHaveValue('')
    expect(screen.getByRole('button', { name: 'No changes to save' })).toBeDisabled()
    expect(screen.getByText(WORDS.once)).toBeInTheDocument()
    expect(screen.getByText(WORDS.judged)).toBeInTheDocument()
    expect(screen.queryByText(/Will say/)).toBeNull()
  })

  it('saves a typed level from the version the page read, and asks for the settings again', async () => {
    serve(levels())
    const saved = vi.fn()
    const user = userEvent.setup()
    render(<DayLevels version={7} delivering onSaved={saved} />)
    await user.type(await screen.findByLabelText("Tell me when today's loss reaches (₹)"), '5,000')
    expect(screen.getByText(/Will say: "Today's P&L reached −₹5,000\.00/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Save levels' }))
    await waitFor(() => expect(saved).toHaveBeenCalledTimes(1))
    expect(journalData).toHaveBeenCalledWith('day_levels_set', { loss_paise: 500_000, version: 7 })
  })

  // v0.23.0 phone review L3: two taps in one task both saw "not saving" and each wrote, with
  // the same version.
  it('writes once for a double tap on Save', async () => {
    serve(levels())
    const saved = vi.fn()
    const user = userEvent.setup()
    render(<DayLevels version={7} delivering onSaved={saved} />)
    await user.type(await screen.findByLabelText("Tell me when today's loss reaches (₹)"), '5000')
    const button = screen.getByRole('button', { name: 'Save levels' })
    // Both clicks before React draws the button as saving.
    act(() => {
      fireEvent.click(button)
      fireEvent.click(button)
    })
    await waitFor(() => expect(saved).toHaveBeenCalledTimes(1))
    expect(journalData.mock.calls.filter(([op]) => op === 'day_levels_set')).toHaveLength(1)
  })

  it('does not save half of gave back, and says which box to fill', async () => {
    serve(levels())
    const user = userEvent.setup()
    render(<DayLevels version={4} delivering onSaved={() => {}} />)
    await user.type(await screen.findByLabelText('this share of its best (%)'), '40')
    expect(screen.getByText(`Check this: ${WORDS.both}`)).toBeInTheDocument()
    expect(screen.getByLabelText('once the best has passed (₹)')).toBeInvalid()
    expect(screen.getByRole('button', { name: 'Save levels' })).toBeDisabled()
    await user.type(screen.getByLabelText('once the best has passed (₹)'), '3000')
    expect(screen.getByRole('button', { name: 'Save levels' })).toBeEnabled()
  })

  it('shows what is set, what has spoken, and when nothing is being delivered', async () => {
    serve(levels({ loss_paise: 500_000, spoken: ['loss'] }))
    render(<DayLevels version={4} delivering={false} onSaved={() => {}} />)
    expect(await screen.findByLabelText("Tell me when today's loss reaches (₹)")).toHaveValue(
      '5000'
    )
    expect(screen.getByText(/The loss level has spoken today/)).toBeInTheDocument()
    expect(screen.getByText(WORDS.notDelivered)).toBeInTheDocument()
  })

  it("says the server's sentence when a save is refused", async () => {
    serve(levels(), () => {
      throw new JournalError({ code: 'conflict', message: 'This was changed on another screen.' })
    })
    const user = userEvent.setup()
    render(<DayLevels version={4} delivering onSaved={() => {}} />)
    await user.type(await screen.findByLabelText("Tell me when today's profit reaches (₹)"), '4000')
    await user.click(screen.getByRole('button', { name: 'Save levels' }))
    expect(await screen.findByText('This was changed on another screen.')).toBeInTheDocument()
  })

  it('every box and the button are at least 48 dp tall by their classes', async () => {
    serve(levels())
    render(<DayLevels version={4} delivering onSaved={() => {}} />)
    await screen.findByLabelText("Tell me when today's loss reaches (₹)")
    for (const el of [...screen.getAllByRole('textbox'), screen.getByRole('button')]) {
      expect(el.className).toContain('min-h-12')
    }
  })
})
