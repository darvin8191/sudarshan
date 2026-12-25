// SUDARSHAN v0.27.0 (M8.15): the member's own small list on the Watchlist screen, through the real
// components with a fake service and a fake socket. It exists only while the owner has switched it
// on, it holds names and prices and nothing to order with, and it speaks the member's language.
import { act, cleanup, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { resetFamilyManagerForTests } from './familyManager'
import { LINES } from './lang'
import FamilyWatchlist from './pages/FamilyWatchlist'
import { FamilyMeContext } from './session'
import { FakeSocket, fail, meOf, ok, routeFetch } from './testing/fixtures'
import { mountFamily, stubCookies } from './testing/harness'
import type { ListRow, Me } from './types'

const EN = (key: string) => LINES[key][0]
const GU = (key: string) => LINES[key][1]
const row = (symbol: string, name = `${symbol} Limited`, exchange = 'NSE'): ListRow => ({
  symbol,
  exchange,
  name,
})
const own = (...rows: ListRow[]) => ok({ rows, most: 10 })
const ON = { shows: { ...meOf().shows, own_list: true } }

function mount(me: Me, children: ReactNode = <FamilyWatchlist />) {
  return mountFamily(
    '/family/watchlist',
    <FamilyMeContext.Provider value={me}>{children}</FamilyMeContext.Provider>
  )
}

/** The service with one list of the member's own that the two writes change. */
function service(start: ListRow[] = [], extra: Record<string, unknown> = {}) {
  let rows = [...start]
  const change = (_url: string, init?: RequestInit) => {
    const sent = init?.body ? (JSON.parse(String(init.body)) as ListRow) : null
    if (init?.method === 'POST' && sent) {
      const at = rows.findIndex((r) => r.symbol === sent.symbol && r.exchange === sent.exchange)
      if (at < 0) rows = [...rows, row(sent.symbol)]
    }
    return own(...rows)
  }
  const take = (_url: string, init?: RequestInit) => {
    const sent = JSON.parse(String(init?.body)) as ListRow
    rows = rows.filter((r) => r.symbol !== sent.symbol)
    return own(...rows)
  }
  return routeFetch({
    '/family/api/watchlists': ok([]),
    '/family/api/own_list/remove': take,
    '/family/api/own_list': change,
    '/family/api/symbols': ok({ hits: [row('INFY', 'Infosys Limited'), row('INFIBEAM')] }),
    ...extra,
  })
}

beforeEach(() => {
  FakeSocket.reset()
  vi.stubGlobal('WebSocket', FakeSocket)
  stubCookies('__Host-sudarshan_family_csrf=test-csrf')
})

afterEach(() => {
  cleanup()
  resetFamilyManagerForTests()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('off until the owner switches it on', () => {
  it('a member without the switch has no trace of it, and nothing asks for it', async () => {
    const router = service([row('INFY')])
    mount(meOf())
    expect(await screen.findByText(EN('noLists'))).toBeTruthy()
    expect(screen.queryByText(EN('ownTitle'))).toBeNull()
    expect(screen.queryByRole('button', { name: EN('ownAdd') })).toBeNull()
    expect(router.urls().every((url) => !/own_list|symbols/.test(url))).toBe(true)
  })

  it('switched on with no shared list it is the screen, empty, with the one thing to do', async () => {
    service()
    mount(meOf('viewer', ON))
    expect(await screen.findByText(EN('ownEmpty'))).toBeTruthy()
    expect(screen.getByRole('button', { name: EN('ownAdd') }).className).toContain('min-h-12')
  })

  it('beside shared lists it is one more chip, and the shared list stays first', async () => {
    service([row('INFY')], {
      '/family/api/watchlists/1': ok({
        id: 1,
        name: 'Swing',
        refreshed_at: 1,
        rows: [row('SBIN')],
      }),
      '/family/api/watchlists': ok([{ id: 1, name: 'Swing', count: 1 }]),
    })
    mount(meOf('viewer', ON))
    expect(await screen.findByText('SBIN')).toBeTruthy()
    expect(screen.queryByRole('button', { name: EN('ownAdd') })).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: /^My list/ }))
    expect(await screen.findByText('INFY')).toBeTruthy()
    expect(screen.queryByText('SBIN')).toBeNull()
  })
})

describe('putting a symbol on and taking it off', () => {
  it('searches after the typing stops, adds what is picked and marks it as on the list', async () => {
    const router = service()
    mount(meOf('viewer', ON))
    await userEvent.click(await screen.findByRole('button', { name: EN('ownAdd') }))
    const sheet = await screen.findByRole('dialog')
    await userEvent.type(within(sheet).getByRole('searchbox'), 'infy')
    const pick = await within(sheet).findByRole('button', { name: 'Add INFY, NSE' })
    expect(router.urls().filter((url) => url.startsWith('/family/api/symbols'))).toEqual([
      '/family/api/symbols?q=infy',
    ])
    await waitFor(() => expect(sheet).not.toHaveAttribute('data-settling'), { timeout: 2000 })
    await userEvent.click(pick)
    const there = await within(sheet).findByRole('button', { name: `INFY, NSE: ${EN('findOn')}` })
    expect(there).toBeDisabled()
    const sent = router.calls.find((call) => call.method === 'POST')
    expect(sent).toMatchObject({
      url: '/family/api/own_list',
      body: { symbol: 'INFY', exchange: 'NSE' },
      headers: { 'X-Family-CSRF': 'test-csrf' },
    })
  })

  it('takes a row off with one tap, says so, and puts it back', async () => {
    const router = service([row('INFY'), row('SBIN')])
    mount(meOf('viewer', ON))
    await screen.findByText('INFY')
    const off = screen.getByRole('button', { name: 'Take INFY off your list' })
    expect(off.className.split(/\s+/)).toContain('size-12')
    await userEvent.dblClick(off) // two taps in one breath send once
    expect(await screen.findByText('INFY was taken off your list.')).toBeTruthy()
    expect(screen.queryByText('INFY')).toBeNull()
    expect(router.calls.filter((call) => call.url.endsWith('/remove'))).toHaveLength(1)
    await userEvent.click(screen.getByRole('button', { name: EN('ownPutBack') }))
    expect(await screen.findByText('INFY')).toBeTruthy()
  })

  it('full, it says what to do and offers no more', async () => {
    service(Array.from({ length: 10 }, (_, n) => row(`OWN${n}`)))
    mount(meOf('viewer', ON))
    await screen.findByText('OWN9')
    expect(
      screen.getByText('Your list holds 10 symbols. Take one off to add another.')
    ).toBeTruthy()
    expect(screen.queryByRole('button', { name: EN('ownAdd') })).toBeNull()
  })

  it("shows the service's sentence when a symbol is refused", async () => {
    const refused = 'That symbol could not be found. Search again and pick it from the results.'
    service([], {
      '/family/api/own_list': (_url: string, init?: RequestInit) =>
        init?.method === 'POST' ? fail('invalid', refused, 'symbol') : own(),
    })
    mount(meOf('viewer', ON))
    await userEvent.click(await screen.findByRole('button', { name: EN('ownAdd') }))
    const sheet = await screen.findByRole('dialog')
    await userEvent.type(within(sheet).getByRole('searchbox'), 'infy')
    const pick = await within(sheet).findByRole('button', { name: 'Add INFY, NSE' })
    await waitFor(() => expect(sheet).not.toHaveAttribute('data-settling'), { timeout: 2000 })
    await userEvent.click(pick)
    expect(await within(sheet).findByText(refused)).toBeTruthy()
  })
})

describe('what it never is', () => {
  it('has no order, quantity or money on it, in the list or the search', async () => {
    const router = service([row('INFY')])
    const { container } = mount(meOf('viewer', ON))
    await screen.findByText('INFY')
    await userEvent.click(screen.getByRole('button', { name: EN('ownAdd') }))
    const sheet = await screen.findByRole('dialog')
    for (const root of [container, sheet]) {
      for (const button of within(root).queryAllByRole('button', { hidden: true })) {
        const name = button.getAttribute('aria-label') ?? button.textContent ?? ''
        expect(name).not.toMatch(/\b(buy|sell|exit|order|modify|cancel|square|quantity|lots?)\b/i)
      }
      expect(within(root).queryAllByRole('spinbutton', { hidden: true })).toHaveLength(0)
    }
    expect(router.urls().every((url) => url.startsWith('/family/api/'))).toBe(true)
  })
})

describe('its prices', () => {
  it('shows the last price sent when it was followed, never as real-time, then the ticks', async () => {
    service([row('INFY')])
    mount(meOf('viewer', ON))
    const cell = await screen.findByText('INFY')
    await waitFor(() => expect(FakeSocket.instances.length).toBeGreaterThan(0))
    act(() => {
      FakeSocket.last().open()
      FakeSocket.last().say({ type: 'auth', status: 'success' })
      FakeSocket.last().say({ type: 'feed_state', state: 'closed', since: Date.now() })
      FakeSocket.last().say({
        type: 'quotes',
        quotes: [
          {
            ...row('INFY'),
            ltp: 1500,
            change: 15,
            change_percent: 1,
            close: 1485,
            at: 1_731_500_000_000,
          },
        ],
        capped: [],
      })
    })
    await waitFor(() => expect(cell.closest('li')?.textContent).toMatch(/1,?500\.00/))
    expect(cell.closest('li')?.textContent).toContain('1.01%')
    expect(screen.queryByText(/Real-time/)).toBeNull()
    expect(screen.getByText(/market closed/i)).toBeTruthy()
  })

  it("labels a row past the feed's own limit instead of leaving it without a word", async () => {
    service([row('INFY'), row('SBIN')])
    mount(meOf('viewer', ON))
    const cell = await screen.findByText('SBIN')
    await waitFor(() => expect(FakeSocket.instances.length).toBeGreaterThan(0))
    act(() => {
      FakeSocket.last().open()
      FakeSocket.last().say({ type: 'auth', status: 'success' })
      FakeSocket.last().say({
        type: 'quotes',
        quotes: [],
        capped: [{ symbol: 'SBIN', exchange: 'NSE' }],
      })
    })
    const label = 'Not real-time · too many symbols open'
    await waitFor(() => expect(cell.closest('li')?.textContent).toContain(label))
    expect(screen.getByText('INFY').closest('li')?.textContent).not.toContain(label)
    act(() => FakeSocket.last().say({ type: 'quotes', quotes: [], capped: [] }))
    await waitFor(() => expect(cell.closest('li')?.textContent).not.toContain(label))
  })
})

describe('in Gujarati', () => {
  it('speaks the language on the member card', async () => {
    service([row('INFY')])
    const me = meOf('viewer', ON)
    mount({ ...me, member: { ...me.member, language: 'gu' } })
    await screen.findByText('INFY')
    expect(screen.getByText(GU('ownLine').replace('{most}', '10'))).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: GU('ownAdd') }))
    const sheet = await screen.findByRole('dialog')
    expect(within(sheet).getByText(GU('findTitle'))).toBeTruthy()
    expect(within(sheet).getByLabelText(GU('findLabel'))).toBeTruthy()
  })
})
