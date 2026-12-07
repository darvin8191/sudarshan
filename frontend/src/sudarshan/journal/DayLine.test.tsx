import { screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const journalCall = vi.hoisted(() => vi.fn())
vi.mock('./api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./api')>()),
  journalCall,
}))
const socket = vi.hoisted(() => ({ connected: true, on: () => socket, off: () => socket }))
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket }),
}))

import { render } from '@/test/test-utils'
import { DayLine } from './DayLine'
import type { DayCurve } from './types'

const AT_1042 = Date.UTC(2026, 11, 7, 5, 12, 30)
const AT_0931 = Date.UTC(2026, 11, 7, 4, 1, 0)
const AT_1100 = Date.UTC(2026, 11, 7, 5, 30, 0)

const curve = (over: Partial<DayCurve> = {}): DayCurve => ({
  day: 20261207,
  points: [
    { minute: 571, pnl_paise: -115_000, complete: true },
    { minute: 642, pnl_paise: 420_000, complete: true },
    { minute: 659, pnl_paise: 300_000, complete: true },
  ],
  best: { pnl_paise: 420_000, at_ms: AT_1042 },
  worst: { pnl_paise: -115_000, at_ms: AT_0931 },
  now: {
    pnl_paise: 300_000,
    open_trades: 1,
    closed_trades: 0,
    fresh: true,
    waiting: 0,
    approximate: false,
    at_ms: AT_1100,
  },
  ...over,
})

const answer = (data: DayCurve) => journalCall.mockResolvedValue({ enabled: true, data })
const paths = () => [...document.querySelectorAll('[data-testid="day-line"] path')]

describe('DayLine', () => {
  beforeEach(() => {
    journalCall.mockReset()
  })

  it('draws the recorded day with its best and worst in words, never by colour alone', async () => {
    answer(curve())
    render(<DayLine cardPnl={2900} ticking at={AT_1100} />)
    expect(await screen.findByText('Best +₹4,200.00 at 10:42')).toBeInTheDocument()
    expect(screen.getByText('worst −₹1,150.00 at 09:31')).toBeInTheDocument()
    expect(
      screen.getByText("From your fills, before charges. Upstox's own figure is the total above.")
    ).toBeInTheDocument()
    expect(screen.getByRole('img')).toHaveAccessibleName(/now \+₹3,000\.00, best \+₹4,200\.00/)
    // the best and the worst are different shapes as well as different colours
    expect(document.querySelector('circle[data-mark="best"]')).not.toBeNull()
    expect(document.querySelector('rect[data-mark="worst"]')).not.toBeNull()
    expect(document.body.textContent).not.toMatch(/Real-time|Live/)
  })

  it('moves its last point with the card total and asks the server nothing for it', async () => {
    answer(curve())
    const { rerender } = render(<DayLine cardPnl={2900} ticking at={AT_1100} />)
    await screen.findByText('Best +₹4,200.00 at 10:42')
    const before = paths()[0].getAttribute('d')
    // a tick: the card's total falls by 500.00 since the read
    rerender(<DayLine cardPnl={2400} ticking at={AT_1100 + 20_000} />)
    expect(paths()[0].getAttribute('d')).not.toBe(before)
    expect(screen.getByRole('img')).toHaveAccessibleName(/now \+₹2,500\.00/)
    expect(journalCall).toHaveBeenCalledTimes(1)
    expect(journalCall).toHaveBeenCalledWith('day_curve')
  })

  it('does not move the last point while ticks are not arriving', async () => {
    answer(curve())
    const { rerender } = render(<DayLine cardPnl={2900} ticking={false} at={AT_1100} />)
    await screen.findByText('Best +₹4,200.00 at 10:42')
    rerender(<DayLine cardPnl={2400} ticking={false} at={AT_1100} />)
    expect(screen.getByRole('img')).toHaveAccessibleName(/now \+₹3,000\.00/)
  })

  it('draws an incomplete minute as a gap, not a zero, and says how long', async () => {
    answer(
      curve({
        points: [
          { minute: 600, pnl_paise: 100_000, complete: true },
          { minute: 605, pnl_paise: 100_000, complete: false },
          { minute: 608, pnl_paise: 90_000, complete: true },
        ],
      })
    )
    render(<DayLine cardPnl={0} ticking at={AT_1100} />)
    expect(await screen.findByText('No price for 3 minutes from 10:05')).toBeInTheDocument()
    expect(paths()).toHaveLength(2)
  })

  it('says it is waiting for a price and stops the line there', async () => {
    const now = { ...curve().now, fresh: false, waiting: 1 } as DayCurve['now']
    answer(curve({ now }))
    render(<DayLine cardPnl={2900} ticking at={AT_1100 + 300_000} />)
    expect(
      await screen.findByText('Waiting for a price on 1 open position, so the line stops at 11:00.')
    ).toBeInTheDocument()
    expect(document.querySelector('circle[data-mark="now"]')).toBeNull()
  })

  it('draws nothing when nothing was recorded, or the journal is switched off', async () => {
    answer(curve({ points: [], best: null, worst: null, now: null }))
    const first = render(<DayLine cardPnl={0} ticking at={AT_1100} />)
    await waitFor(() => expect(journalCall).toHaveBeenCalledTimes(1))
    expect(screen.queryByTestId('day-line')).toBeNull()
    first.unmount()
    journalCall.mockResolvedValue({ enabled: false, data: null, message: 'off' })
    render(<DayLine cardPnl={0} ticking at={AT_1100} />)
    await waitFor(() => expect(journalCall).toHaveBeenCalledTimes(2))
    expect(screen.queryByTestId('day-line')).toBeNull()
  })

  it('stays quiet when the read fails', async () => {
    let asked = 0
    journalCall.mockImplementation(() => {
      asked += 1
      return Promise.reject(new Error('no answer'))
    })
    render(<DayLine cardPnl={0} ticking at={AT_1100} />)
    await waitFor(() => expect(asked).toBe(1))
    expect(screen.queryByTestId('day-line')).toBeNull()
  })
})
