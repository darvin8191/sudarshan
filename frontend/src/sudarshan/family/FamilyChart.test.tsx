// SUDARSHAN v0.27.0 (M4.17): the view-only chart through the real page, with a fake service and a
// fake socket: what it reads, how ticks move it, what it says when there is no history, and that
// there is nothing on it to order, draw or set.
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { resetFamilyManagerForTests } from './familyManager'
import { LINES } from './lang'
import { chartPath } from './navigation'
import { LINGER_MS } from './PhoneChart'
import FamilyChart from './pages/FamilyChart'
import FamilyDashboard from './pages/FamilyDashboard'
import FamilyWatchlist from './pages/FamilyWatchlist'
import { FamilyMeContext } from './session'
import { bookOf, FakeSocket, fail, meOf, ok, routeFetch } from './testing/fixtures'
import { mountFamily } from './testing/harness'
import type { ChartView, Me } from './types'

const EN = (key: string) => LINES[key][0]
const GU = (key: string) => LINES[key][1]
const ON: Me = meOf('viewer', { shows: { ...meOf().shows, chart: true } })
// 10:00:30 in India on a trading day; the candles start at 09:15
const NOW = Date.UTC(2026, 10, 16, 4, 30, 30)
const OPEN = Date.UTC(2026, 10, 16, 3, 45) / 1000

function viewOf(count: number, over: Partial<ChartView> = {}): ChartView {
  const step = over.span === 'months' ? 86_400 : 60
  const first = over.span === 'months' ? OPEN - count * step : OPEN
  const steps = Array.from({ length: count }, (_, n) => n)
  return {
    symbol: 'NIFTY',
    exchange: 'NSE_INDEX',
    name: 'NIFTY 50',
    span: 'day',
    minutes: 1,
    candles: {
      t: steps.map((n) => first + n * step),
      o: steps.map((n) => 24_000 + n),
      h: steps.map((n) => 24_006 + n),
      l: steps.map((n) => 23_995 + n),
      c: steps.map((n) => 24_001 + (n % 2 ? n : n - 3)),
    },
    source: 'history',
    since: null,
    note: null,
    at: NOW,
    ...over,
  }
}

const NONE = { t: [], o: [], h: [], l: [], c: [] }

function mount(me: Me, path = '/family/chart') {
  return mountFamily(
    path,
    <FamilyMeContext.Provider value={me}>
      <FamilyChart />
    </FamilyMeContext.Provider>,
    '/family/chart'
  )
}

const service = (view: unknown) =>
  routeFetch({ '/family/api/chart': typeof view === 'function' ? view : ok(view) })

async function live() {
  await waitFor(() => expect(FakeSocket.instances.length).toBeGreaterThan(0))
  act(() => {
    FakeSocket.last().open()
    FakeSocket.last().say({ type: 'auth', status: 'success' })
    FakeSocket.last().say({ type: 'feed_state', state: 'realtime', since: 1 })
  })
}
const tick = (ltp: number, close = 24_000) =>
  act(() =>
    FakeSocket.last().say({
      type: 'market_data',
      symbol: 'NIFTY',
      exchange: 'NSE_INDEX',
      mode: 1,
      data: { ltp, close, prev_close: close, timestamp: NOW },
    })
  )
const reading = () => screen.getByTestId('chart-reading').textContent ?? ''

beforeEach(() => {
  FakeSocket.reset()
  vi.stubGlobal('WebSocket', FakeSocket)
  vi.useFakeTimers({ now: NOW, toFake: ['Date'] })
})

afterEach(() => {
  cleanup()
  resetFamilyManagerForTests()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('what it shows', () => {
  it('opens on NIFTY 50 today as a line, and says the last candle in words', async () => {
    const router = service(viewOf(46))
    const { container } = mount(ON)
    expect(await screen.findByTestId('phone-chart')).toBeTruthy()
    expect(router.urls()).toEqual(['/family/api/chart?symbol=NIFTY&exchange=NSE_INDEX&span=day'])
    expect(container.querySelector('[data-mark="line"]')).not.toBeNull()
    expect(container.querySelector('[data-mark="up"]')).toBeNull()
    expect(reading()).toBe('10:00 · 24,046.00')
    expect(screen.getAllByText('NIFTY 50').length).toBeGreaterThan(0)
    expect(screen.queryByTestId('chart-note')).toBeNull()
  })

  it('as candles tells up from down by shape, and says how long each is', async () => {
    service(viewOf(46))
    const { container } = mount(ON)
    await screen.findByTestId('phone-chart')
    await userEvent.click(screen.getByRole('button', { name: EN('chartCandles') }))
    const up = container.querySelector('[data-mark="up"] rect')
    const down = container.querySelector('[data-mark="down"] rect')
    expect(up?.getAttribute('fill')).toBe('var(--card)') // hollow
    expect(down === null || down.getAttribute('fill') === 'var(--down)').toBe(true)
    expect(container.textContent).toContain('Each candle is 5 min.')
    expect(reading()).toContain('open')
  })

  it('reads six months once, week by week as candles', async () => {
    const router = service((url: string) =>
      ok(
        viewOf(
          url.includes('span=months') ? 120 : 46,
          url.includes('months') ? { span: 'months', minutes: 1440 } : {}
        )
      )
    )
    const { container } = mount(ON)
    await screen.findByTestId('phone-chart')
    await userEvent.click(screen.getByRole('button', { name: EN('chartMonths') }))
    await waitFor(() => expect(router.urls().at(-1)).toContain('span=months'))
    await userEvent.click(screen.getByRole('button', { name: EN('chartCandles') }))
    await waitFor(() => expect(container.textContent).toContain(EN('chartWeekly')))
    expect(container.querySelectorAll('[data-mark="up"], [data-mark="down"]').length).toBeLessThan(
      30
    )
  })

  it('follows a finger and the arrow keys, and lets go', async () => {
    service(viewOf(46))
    mount(ON)
    const chart = await screen.findByTestId('phone-chart')
    fireEvent.keyDown(chart, { key: 'Home' })
    expect(reading()).toMatch(/^09:15 · /)
    expect(chart).toHaveAttribute('aria-valuetext', reading())
    fireEvent.keyDown(chart, { key: 'ArrowRight' })
    expect(reading()).toMatch(/^09:16 · /)
    fireEvent.keyDown(chart, { key: 'Escape' })
    expect(reading()).toMatch(/^10:00 · /)
    fireEvent.pointerDown(chart, { clientX: 0 })
    expect(reading()).toMatch(/^09:15 · /)
    fireEvent.pointerLeave(chart)
    expect(reading()).toMatch(/^10:00 · /)
  })

  it('keeps what a finger read for a few seconds after it lifts, and nothing while scrolling', async () => {
    service(viewOf(46))
    mount(ON)
    const chart = await screen.findByTestId('phone-chart')
    vi.useFakeTimers()
    try {
      fireEvent.pointerDown(chart, { clientX: 0, pointerType: 'touch' })
      fireEvent.pointerLeave(chart, { pointerType: 'touch' })
      expect(reading()).toMatch(/^09:15 · /)
      act(() => vi.advanceTimersByTime(LINGER_MS))
      expect(reading()).toMatch(/^10:00 · /)
      fireEvent.pointerDown(chart, { clientX: 0, pointerType: 'touch' })
      fireEvent.pointerCancel(chart, { pointerType: 'touch' })
      expect(reading()).toMatch(/^10:00 · /)
    } finally {
      vi.useRealTimers()
    }
  })

  it('has the same prices as a table', async () => {
    service(viewOf(46))
    mount(ON)
    await screen.findByTestId('phone-chart')
    const table = screen.getByText(EN('chartTable')).closest('details') as HTMLElement
    expect(within(table).getByText('09:15')).toBeTruthy()
    expect(within(table).getAllByRole('row', { hidden: true }).length).toBeGreaterThan(5)
  })

  it("says when the prices are the last trading day's", async () => {
    vi.setSystemTime(NOW + 5 * 86_400_000)
    service(viewOf(46))
    const { container } = mount(ON)
    await screen.findByTestId('phone-chart')
    expect(container.textContent).toContain('Prices of 16 Nov, the last trading day.')
  })
})

describe('its live end', () => {
  it('moves the last candle with a tick, in the same minute, and never polls', async () => {
    const router = service(viewOf(46))
    mount(ON)
    await screen.findByTestId('phone-chart')
    await live()
    tick(24_100)
    await waitFor(() => expect(reading()).toBe('10:00 · 24,100.00'))
    expect(await screen.findByText(/Real-time/)).toBeTruthy()
    tick(24_090.5)
    await waitFor(() => expect(reading()).toBe('10:00 · 24,090.50'))
    expect(router.urls()).toHaveLength(1)
  })

  it('puts a tick on the server clock when the phone clock is minutes off', async () => {
    vi.setSystemTime(NOW - 7 * 60_000) // the phone is seven minutes slow; the answer says NOW
    service(viewOf(46))
    mount(ON)
    await screen.findByTestId('phone-chart')
    await live()
    tick(24_100)
    await waitFor(() => expect(reading()).toBe('10:00 · 24,100.00'))
  })

  it('reads the candles again, once, when the server feed comes back', async () => {
    const router = service(viewOf(46))
    mount(ON)
    await screen.findByTestId('phone-chart')
    await live()
    act(() => FakeSocket.last().say({ type: 'feed_state', state: 'reconnecting', since: 2 }))
    expect(router.urls()).toHaveLength(1)
    act(() => FakeSocket.last().say({ type: 'feed_state', state: 'realtime', since: 3 }))
    await waitFor(() => expect(router.urls()).toHaveLength(2))
  })
})

describe('what is not shown is said', () => {
  it('with the history switched off: from when the prices are', async () => {
    service(viewOf(20, { source: 'here', note: 'history_off', since: (OPEN + 26 * 60) * 1000 }))
    mount(ON)
    const note = await screen.findByTestId('chart-note')
    expect(note.textContent).toBe(
      'Older prices are switched off on the server. This chart starts at 09:41, when the family view began following this price.'
    )
    expect(screen.queryByRole('button', { name: EN('tryAgain') })).toBeNull()
  })

  it('and with no price yet: that it fills in from now, then the first tick draws it', async () => {
    service(viewOf(0, { candles: NONE, source: 'none', note: 'history_off' }))
    mount(ON)
    expect(await screen.findByText(EN('chartEmpty'))).toBeTruthy()
    expect(screen.getByTestId('chart-note').textContent).toContain(EN('chartFromNow'))
    await live()
    tick(24_010)
    expect(await screen.findByTestId('phone-chart')).toBeTruthy()
  })

  it('six months that are not there say so', async () => {
    service((url: string) =>
      ok(
        viewOf(0, {
          candles: NONE,
          source: 'none',
          note: 'history_off',
          span: url.includes('months') ? 'months' : 'day',
        })
      )
    )
    mount(ON)
    await userEvent.click(await screen.findByRole('button', { name: EN('chartMonths') }))
    await waitFor(() =>
      expect(screen.getByTestId('chart-note').textContent).toContain(EN('chartNoMonths'))
    )
  })

  it('a history that was not read just now can be tried again', async () => {
    const router = service(viewOf(20, { source: 'here', note: 'history_down', since: OPEN * 1000 }))
    mount(ON)
    await userEvent.click(await screen.findByRole('button', { name: EN('tryAgain') }))
    await waitFor(() => expect(router.urls()).toHaveLength(2))
  })

  it('a chart that is not theirs says so in the service words', async () => {
    routeFetch(
      { '/family/api/chart': fail('not_shared', 'Not shared with you.') },
      { '/family/api/chart': 403 }
    )
    mount(ON, '/family/chart?symbol=TCS&exchange=NSE')
    expect(await screen.findByText('Not shared with you.')).toBeTruthy()
    expect(screen.queryByTestId('phone-chart')).toBeNull()
  })
})

describe('what it never has', () => {
  it('no order, no drawing, no indicator, no setting', async () => {
    const router = service(viewOf(46))
    const { container } = mount(ON)
    await screen.findByTestId('phone-chart')
    const names = within(container)
      .getAllByRole('button')
      .map((button) => button.getAttribute('aria-label') ?? button.textContent)
    expect(names).toEqual([
      'NIFTY 50',
      'NIFTY BANK',
      'INDIA VIX',
      EN('chartDay'),
      EN('chartMonths'),
      EN('chartLine'),
      EN('chartCandles'),
    ])
    expect(router.calls.every((call) => call.method === 'GET')).toBe(true)
  })
})

describe('the ways to it', () => {
  const list = {
    '/family/api/watchlists/1': ok({
      id: 1,
      name: 'Swing',
      refreshed_at: 1,
      rows: [{ symbol: 'INFY', exchange: 'NSE', name: 'Infosys' }],
    }),
    '/family/api/watchlists': ok([{ id: 1, name: 'Swing', count: 1 }]),
  }

  it.each([
    [true],
    [false],
  ])('a watchlist row and an index lead to it only where it is on (%s)', async (on) => {
    const me = on ? ON : meOf()
    routeFetch({
      ...list,
      '/family/api/market': ok({
        feed: 'closed',
        since: null,
        indices: [
          {
            symbol: 'NIFTY',
            exchange: 'NSE_INDEX',
            name: 'NIFTY 50',
            ltp: 24_000,
            change: 1,
            change_percent: 1,
            close: 23_999,
            at: 1,
          },
        ],
      }),
      '/family/api/books': ok(bookOf('positions', [])),
    })
    mountFamily(
      '/family/watchlist',
      <FamilyMeContext.Provider value={me}>
        <FamilyWatchlist />
      </FamilyMeContext.Provider>
    )
    await screen.findByText('INFY')
    const row = screen.queryByRole('link', { name: 'Chart of INFY' })
    expect(row?.getAttribute('href') ?? null).toBe(
      on ? '/family/chart?symbol=INFY&exchange=NSE' : null
    )
    cleanup()
    mountFamily(
      '/family',
      <FamilyMeContext.Provider value={me}>
        <FamilyDashboard />
      </FamilyMeContext.Provider>
    )
    await screen.findByText('NIFTY 50')
    const tile = screen.queryByRole('link', { name: /^Chart of NIFTY 50/ })
    expect(tile?.getAttribute('href') ?? null).toBe(
      on ? chartPath({ symbol: 'NIFTY', exchange: 'NSE_INDEX' }) : null
    )
  })
})

describe('in Gujarati', () => {
  it('speaks it: the choices, the reading and the note', async () => {
    service(viewOf(20, { source: 'here', note: 'history_off', since: OPEN * 1000 }))
    mount({ ...ON, member: { ...ON.member, language: 'gu' } })
    expect((await screen.findByTestId('chart-note')).textContent).toContain(GU('chartHistoryOff'))
    await userEvent.click(screen.getByRole('button', { name: GU('chartCandles') }))
    expect(reading()).toContain('ખૂલ્યો')
  })
})
