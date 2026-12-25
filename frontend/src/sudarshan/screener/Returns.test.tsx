/**
 * M9.20 GA7.8b: a screen's After entry tab. The HTTP client is replaced at the edge of api.ts
 * with the bridge's envelope, and the app's socket with a fake that plays the screener's pushes;
 * everything above them is the real code. Every name and figure is synthetic.
 */
import { act } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() }))
vi.mock('@/api/client', () => ({ webClient: http }))

const socket = vi.hoisted(() => {
  const handlers = new Map<string, Set<(...args: unknown[]) => void>>()
  return {
    on(event: string, handler: (...args: unknown[]) => void) {
      handlers.set(event, (handlers.get(event) ?? new Set()).add(handler))
    },
    off(event: string, handler: (...args: unknown[]) => void) {
      handlers.get(event)?.delete(handler)
    },
    fire(event: string, ...args: unknown[]) {
      for (const handler of [...(handlers.get(event) ?? [])]) handler(...args)
    },
    listeners: (event: string) => handlers.get(event)?.size ?? 0,
  }
})
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket }),
}))

import { fireEvent, render, screen, waitFor, within } from '@/test/test-utils'
import { Returns } from './Returns'
import type { MissedReason, ReturnsHorizon, ScreenRow } from './types'

const NOW = Date.parse('2026-11-25T14:02:00+05:30')
const ROW = { id: 4, name: 'Above hundred' } as ScreenRow
const NONE: Partial<Record<MissedReason, number>> = {
  late: 0,
  after_close: 0,
  paused: 0,
  no_price: 0,
  no_bars: 0,
  next_day: 0,
}

function horizon(key: ReturnsHorizon['key'], extra: Partial<ReturnsHorizon> = {}): ReturnsHorizon {
  const minutes = key === 'close' ? null : Number(key) * 15
  return {
    key,
    minutes,
    n: 0,
    rose: 0,
    fell: 0,
    flat: 0,
    average: null,
    median: null,
    p25: null,
    p75: null,
    missed: NONE,
    pending: 0,
    note: 'None measured.',
    ...extra,
  }
}

const BANDS = [
  horizon('1', {
    n: 30,
    rose: 20,
    fell: 9,
    flat: 1,
    average: '0.55',
    median: '0.55',
    p25: '-0.18',
    p75: '1.28',
    note: null,
  }),
  horizon('3', {
    n: 12,
    rose: 12,
    average: '0.65',
    median: '0.65',
    p25: '0.38',
    p75: '0.93',
    missed: { ...NONE, late: 10, paused: 8 },
    note: 'Few entries: a rough guide only.',
  }),
  horizon('5', {
    n: 6,
    rose: 3,
    fell: 2,
    flat: 1,
    missed: { ...NONE, after_close: 20, no_bars: 4 },
    note: '6 measured: too few to work out a rate.',
  }),
  horizon('10', { missed: { ...NONE, after_close: 30 }, pending: 2 }),
  horizon('close', {
    n: 30,
    rose: 30,
    average: '1.00',
    median: '1.00',
    p25: '1.00',
    p75: '1.00',
    note: null,
  }),
]

function answer(extra: Record<string, unknown> = {}) {
  return {
    screen_id: 4,
    days: 30,
    all: false,
    tf: '15',
    from_session: 20261120,
    to_session: 20261125,
    sessions: 3,
    entries: 30,
    counting_since: 20261101,
    rule_since: null,
    earlier: 0,
    horizons: BANDS,
    rows: [
      {
        entry_id: 30,
        session: 20261125,
        at: Date.parse('2026-11-25T10:15:05+05:30'),
        symbol: 'STOCKA',
        exchange: 'NSE',
        price: 142825,
        moves: { '1': '0.52', '3': '1.10', '5': '-0.20', '10': null, close: null },
        pending: ['close'],
      },
    ],
    words: {
      title: 'How entries moved after they entered',
      sample: 'From 30 entries on 3 sessions, 20 Nov to 25 Nov 2026.',
      caution:
        "Not a backtest: this screen's own entries as they happened, measured from the price at its check, before charges and slippage. Past moves do not say what comes next.",
      line: "Worked out at 14:02 on Wed 25 Nov from the screener's own prices.",
    },
    ...extra,
  }
}

const ok = (data: unknown) => Promise.resolve({ data: { status: 'success', enabled: true, data } })

beforeEach(() => {
  vi.useFakeTimers({ now: NOW, toFake: ['Date'], shouldAdvanceTime: true })
  http.get.mockImplementation(() => ok(answer()))
})

afterEach(() => {
  vi.useRealTimers()
  http.get.mockReset()
})

const reads = () =>
  http.get.mock.calls.filter(([url]) => String(url).endsWith('/screens/4/returns')).length

describe('the After entry tab', () => {
  it('keeps "(of 30)" on one line and gives an index its price in points (L6)', async () => {
    const index = {
      entry_id: 29,
      session: 20261125,
      at: Date.parse('2026-11-25T11:00:05+05:30'),
      symbol: 'NIFTY',
      exchange: 'NSE_INDEX',
      price: 2591235,
      moves: { '1': '0.10', '3': null, '5': null, '10': null, close: null },
      pending: [],
    }
    http.get.mockImplementation(() => ok(answer({ rows: [...answer().rows, index] })))
    render(<Returns screen={ROW} />)
    const plain = await screen.findByRole('region', { name: 'After 1 candle (15 min)' })
    expect(within(plain).getByText(/^Rose 20/).textContent).toBe(
      'Rose 20 · Fell 9 · Unchanged 1 (of\u00a030)'
    )
    const nifty = document.querySelector('[data-entry="29"]')
    expect(nifty).toHaveTextContent('25 Nov 11:00 · 25,912.35')
    expect(nifty?.textContent).not.toContain('₹')
    expect(document.querySelector('[data-entry="30"]')).toHaveTextContent('₹1,428.25')
  })

  it('shows each sample band in its own words, every figure with its sign and colour', async () => {
    render(<Returns screen={ROW} />)
    const plain = await screen.findByRole('region', { name: 'After 1 candle (15 min)' })
    expect(plain).toHaveTextContent('Rose 20 · Fell 9 · Unchanged 1 (of 30)')
    expect(plain).toHaveTextContent('Average +0.55% · Median +0.55%')
    expect(plain).toHaveTextContent('Middle half: −0.18% to +1.28%')
    expect(plain.querySelector('[data-note]')).toBeNull()
    const down = within(plain).getByText('−0.18%')
    expect(down).toHaveAttribute('data-direction', 'down')
    expect(down.className).toContain('var(--down)')
    const up = within(plain).getByText('+1.28%')
    expect(up).toHaveAttribute('data-direction', 'up')
    expect(up.className).toContain('var(--up)')

    const rough = screen.getByRole('region', { name: 'After 3 candles (45 min)' })
    expect(rough).toHaveTextContent('Few entries: a rough guide only.')
    expect(rough).toHaveTextContent('Average +0.65%')
    expect(rough).toHaveTextContent(
      'Not measured: 18 (10 checked late, 8 while the screener was not watching)'
    )

    const few = screen.getByRole('region', { name: 'After 5 candles (1 h 15 min)' })
    expect(few).toHaveTextContent('6 measured: too few to work out a rate.')
    expect(few).toHaveTextContent('Rose 3 · Fell 2 · Unchanged 1 (of 6)')
    expect(few).not.toHaveTextContent('Average')
    expect(few).toHaveTextContent('Not measured: 24 (20 after the close, 4 prices not kept)')

    const later = screen.getByRole('region', { name: 'After 10 candles (2 h 30 min)' })
    expect(later).toHaveTextContent('Not closed yet: 2')
    expect(later).toHaveTextContent('None measured.')
    expect(later).not.toHaveTextContent('Rose 0') // no count of nothing measured
    expect(screen.getByRole('region', { name: "To the day's close" })).toHaveTextContent(
      'Average +1.00%'
    )
    expect(screen.getByText('From 30 entries on 3 sessions, 20 Nov to 25 Nov 2026.')).toBeVisible()
    expect(screen.getByText(/^Not a backtest:/)).toBeVisible()
    expect(
      screen.getByText('A match that waited for room in the list is not counted.')
    ).toBeVisible()
  })

  it("lists each entry's moves, a horizon not measured and one whose candle is still open", async () => {
    render(<Returns screen={ROW} />)
    const list = await screen.findByRole('region', { name: 'Entries, newest first' })
    const entry = within(list).getAllByRole('listitem')[0]
    expect(entry).toHaveTextContent('STOCKA · 25 Nov 10:15 · ₹1,428.25')
    expect(entry).toHaveTextContent(
      '+1 +0.52% · +3 +1.10% · +5 −0.20% · +10 not measured · Close not yet'
    )
    expect(within(entry).getByText('−0.20%')).toHaveAttribute('data-direction', 'down')
  })

  it('never says Real-time, and every chip and switch is a 48 dp target', async () => {
    http.get.mockImplementation(() => ok(answer({ earlier: 3 })))
    const { container } = render(<Returns screen={ROW} />)
    await screen.findByRole('switch', { name: 'Show earlier entries too' })
    expect(container.textContent).not.toMatch(/real-time/i)
    expect(
      screen.getByText("Worked out at 14:02 on Wed 25 Nov from the screener's own prices.")
    ).toBeVisible()
    const targets = [...screen.getAllByRole('switch'), ...screen.getAllByRole('button')]
    expect(targets.map((button) => button.textContent)).toEqual([
      'Show earlier entries too',
      '10 sessions',
      '30 sessions',
      '100 sessions',
    ])
    for (const target of targets) expect(target.className).toContain('min-h-12')
    expect(screen.getByRole('button', { name: '30 sessions' })).toHaveAttribute(
      'aria-pressed',
      'true'
    )
  })

  it('reads its own figures for another period and with the earlier entries', async () => {
    http.get.mockImplementation((_url, config: { params: Record<string, number> }) =>
      ok(answer({ earlier: 2, days: config.params.days, all: config.params.all === 1 }))
    )
    render(<Returns screen={ROW} />)
    fireEvent.click(await screen.findByRole('button', { name: '100 sessions' }))
    await waitFor(() =>
      expect(http.get).toHaveBeenLastCalledWith(
        '/sudarshan/screener/api/screens/4/returns',
        expect.objectContaining({ params: { days: 100 } })
      )
    )
    fireEvent.click(await screen.findByRole('switch', { name: 'Show earlier entries too' }))
    await waitFor(() =>
      expect(http.get).toHaveBeenLastCalledWith(
        '/sudarshan/screener/api/screens/4/returns',
        expect.objectContaining({ params: { days: 100, all: 1 } })
      )
    )
    expect(await screen.findByRole('switch', { checked: true })).toBeVisible()
  })

  it('reads again 2 s after its own screen runs, and never on a timer', async () => {
    render(<Returns screen={ROW} />)
    await screen.findByRole('region', { name: 'After 1 candle (15 min)' })
    expect(reads()).toBe(1)
    expect(socket.listeners('sudarshan_screener_run')).toBe(1)

    vi.useFakeTimers({
      now: NOW,
      toFake: ['Date', 'setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'],
    })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30 * 60_000)
    })
    expect(reads()).toBe(1) // 30 minutes and no read: no timer reads it again

    act(() => socket.fire('sudarshan_screener_run', { screen_id: 9, run_id: 70 }))
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_000)
    })
    expect(reads()).toBe(1) // another screen's run

    for (let run = 71; run < 74; run += 1) {
      act(() => socket.fire('sudarshan_screener_run', { screen_id: 4, run_id: run }))
    }
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_999)
    })
    expect(reads()).toBe(1)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1)
    })
    vi.useFakeTimers({ now: NOW + 30 * 60_000, toFake: ['Date'], shouldAdvanceTime: true })
    await waitFor(() => expect(reads()).toBe(2)) // one read for the burst
  })

  it('a day screen says it waits for the next days, with no card of zeros', async () => {
    const sentence =
      'This screen checks once a day, after the close. Its entries need the days after them, and past days are switched off.'
    http.get.mockImplementation(() =>
      ok(answer({ tf: 'after_close', words: { ...answer().words, sample: sentence } }))
    )
    render(<Returns screen={ROW} />)
    expect(await screen.findByText(sentence)).toBeVisible()
    expect(screen.queryByRole('region', { name: /^After 1 candle/ })).toBeNull()
    expect(screen.queryByRole('region', { name: 'Entries, newest first' })).toBeNull()
  })

  /** The horizons past days add (M9.20 D4), as the service answers them. */
  const session = (n: 1 | 2 | 3 | 5, extra: Partial<ReturnsHorizon> = {}): ReturnsHorizon => ({
    ...horizon('close', extra),
    key: `s${n}`,
    sessions: n,
    missed: { no_price: 0, split: 0, no_days: 0, ...extra.missed },
  })
  const SESSIONS = [
    session(1, {
      n: 14,
      rose: 9,
      fell: 5,
      average: '0.61',
      median: '0.40',
      p25: '-0.35',
      p75: '1.20',
      note: 'Few entries: a rough guide only.',
      index: { n: 14, average: '-0.12', ahead: 11 },
    }),
    session(2, {
      n: 6,
      rose: 4,
      fell: 2,
      note: '6 measured: too few to work out a rate.',
      pending: 8,
      index: { n: 5, average: null, ahead: 3 },
    }),
    session(3, { missed: { split: 1, no_days: 2 }, pending: 11 }),
    session(5, { pending: 14 }),
  ]
  const SAID =
    'After 1, 2, 3 and 5 sessions: to that day’s close; a holiday is no session. NIFTY 50 is measured from the same moment to the same close.'

  it('says under the sessions what they leave out, in the server’s sentences', async () => {
    const notes = [
      'This screen checks after the close: its entries are measured from that day’s closing price, which could no longer be bought by then.',
      'A share that did not trade on a day is taken at its last close before it. Dividends are not added back.',
    ]
    http.get.mockImplementation(() =>
      ok(
        answer({
          tf: 'after_close',
          horizons: SESSIONS,
          words: { ...answer().words, sessions: SAID, notes },
        })
      )
    )
    render(<Returns screen={ROW} />)
    const later = await screen.findByRole('region', { name: 'In the sessions after' })
    for (const note of notes) expect(within(later).getByText(note)).toBeVisible()
    expect(later.querySelectorAll('[data-sessions-note]')).toHaveLength(2)
  })

  it('shows the sessions after an entry with NIFTY 50 beside them while past days are kept', async () => {
    const data = answer()
    const rows = [
      {
        ...data.rows[0],
        moves: { ...data.rows[0].moves, s1: '1.40', s2: null, s3: null, s5: null },
        index: { s1: '0.20' },
        pending: ['close', 's2', 's3', 's5'],
      },
    ]
    http.get.mockImplementation(() =>
      ok(
        answer({
          horizons: [...BANDS, ...SESSIONS],
          rows,
          words: { ...data.words, sessions: SAID },
        })
      )
    )
    render(<Returns screen={ROW} />)
    const later = await screen.findByRole('region', { name: 'In the sessions after' })
    expect(within(later).getByText(SAID)).toBeVisible()
    const first = within(later).getByRole('region', { name: 'After 1 session' })
    expect(first).toHaveTextContent(
      'NIFTY 50 over the same time: −0.12% on average · 11 of 14 did better'
    )
    const second = within(later).getByRole('region', { name: 'After 2 sessions' })
    expect(second).toHaveTextContent('NIFTY 50 over the same time: 3 of 5 did better')
    expect(second).toHaveTextContent('Not closed yet: 8')
    expect(within(later).getByRole('region', { name: 'After 3 sessions' })).toHaveTextContent(
      'Not measured: 3 (1 a split or a bonus came between, 2 no past days kept)'
    )
    // the day's own horizons stay where they were, with no index line when none is known
    const plain = screen.getByRole('region', { name: 'After 1 candle (15 min)' })
    expect(later).not.toContainElement(plain)
    expect(plain.querySelector('[data-index]')).toBeNull()
    const line = document.querySelector('[data-entry="30"]')
    expect(line).toHaveTextContent('Day 1 +1.40% · Day 2 not yet · Day 3 not yet · Day 5 not yet')
  })

  it('a day screen has the sessions after its entries alone', async () => {
    http.get.mockImplementation(() =>
      ok(
        answer({
          tf: 'after_close',
          horizons: SESSIONS,
          rows: [
            {
              ...answer().rows[0],
              moves: { s1: '1.40', s2: null, s3: null, s5: null },
              pending: ['s2'],
            },
          ],
        })
      )
    )
    render(<Returns screen={ROW} />)
    expect(await screen.findByRole('region', { name: 'After 5 sessions' })).toBeVisible()
    expect(screen.queryByRole('region', { name: /candle/ })).toBeNull()
    expect(document.querySelector('[data-entry="30"]')).toHaveTextContent(
      'Day 1 +1.40% · Day 2 not yet · Day 3 not measured · Day 5 not measured'
    )
  })

  it('shows no session, and no word of them, while past days are switched off', async () => {
    render(<Returns screen={ROW} />)
    await screen.findByRole('region', { name: 'After 1 candle (15 min)' })
    expect(screen.queryByRole('region', { name: 'In the sessions after' })).toBeNull()
    expect(document.body).not.toHaveTextContent('NIFTY 50')
  })

  it('says the screener is switched off or not answering in the sentences the page knows', async () => {
    http.get.mockImplementation(() =>
      Promise.resolve({
        data: {
          status: 'success',
          enabled: false,
          data: null,
          message: 'The screener is switched off on the server.',
        },
      })
    )
    render(<Returns screen={ROW} />)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The screener is switched off on the server.'
    )
    expect(screen.getByRole('button', { name: 'Try again' }).className).toContain('min-h-12')
  })
})
