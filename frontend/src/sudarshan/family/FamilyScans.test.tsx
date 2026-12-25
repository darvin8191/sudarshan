// SUDARSHAN v0.26.0 (M9.27): the shared scans through the real page, with a fake service and a fake
// socket: a scan says when it was made, what it found, the price then and now, and what it could
// not check; it is read only, and says in words when the screener is off.
import { act, cleanup, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { resetFamilyManagerForTests } from './familyManager'
import { LINES } from './lang'
import FamilyScans, { FOLLOWED } from './pages/FamilyScans'
import { FamilyMeContext } from './session'
import { FakeSocket, fail, meOf, ok, routeFetch } from './testing/fixtures'
import { mountFamily } from './testing/harness'
import type { Me, Scan, ScanView } from './types'

const EN = (key: string) => LINES[key][0]
const GU = (key: string) => LINES[key][1]
const ON: Me = meOf('viewer', { shows: { ...meOf().shows, scans: true } })
const NOW = Date.UTC(2026, 11, 16, 6, 30) // Wednesday 12:00 in India
const MADE = Date.UTC(2026, 11, 16, 5, 0) // 10:30

function scanOf(over: Partial<Scan> = {}): Scan {
  return {
    id: 7,
    name: 'Morning breakout',
    where: 'F&O stocks · 15-min',
    active: true,
    run: { at: MADE, candle: '10:15 to 10:30', matches: 2, entered: 1, exited: 0, not_checked: 3 },
    ...over,
  }
}

function viewOf(over: Partial<ScanView> = {}): ScanView {
  return {
    state: 'ok',
    scan: scanOf(),
    rows: [
      { rank: 1, symbol: 'HITA', exchange: 'NSE', ltp: 100.5, change_percent: 1.25 },
      { rank: 2, symbol: 'HITB', exchange: 'NSE', ltp: null, change_percent: null },
    ],
    not_checked: {
      count: 3,
      groups: [{ reason: 'Not checked: warming up', count: 3, symbols: ['ACC', 'BEL'] }],
    },
    ...over,
  }
}

function mount(me: Me = ON, path = '/family/scans') {
  return mountFamily(
    path,
    <FamilyMeContext.Provider value={me}>
      <FamilyScans />
    </FamilyMeContext.Provider>,
    '/family/scans'
  )
}

const service = (view: ScanView = viewOf(), scans: Scan[] = [scanOf()]) =>
  routeFetch({ '/family/api/scans/': ok(view), '/family/api/scans': ok({ state: 'ok', scans }) })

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

describe('the list', () => {
  it('names each scan, where it looks, when it was made and its counts', async () => {
    const router = service(viewOf(), [
      scanOf(),
      scanOf({
        id: 8,
        name: 'Friday list',
        active: false,
        run: { ...(scanOf().run as never), at: MADE - 5 * 86_400_000, not_checked: 0 },
      }),
      scanOf({ id: 9, name: 'New one', run: null }),
    ])
    mount()
    const card = async (name: string) => (await screen.findByText(name)).closest('a') as HTMLElement
    expect((await card('Morning breakout')).textContent).toContain(
      'Made today at 10:30 · 2 found · 3 not checked'
    )
    expect((await card('Friday list')).textContent).toMatch(
      /Made on Fri,? 11 Dec at 10:30 · 2 found · Paused/
    )
    expect((await card('New one')).textContent).toContain(EN('scanNever'))
    expect(router.urls()).toEqual(['/family/api/scans'])
  })

  it.each([
    ['off', 'scansOff'],
    ['down', 'scansDown'],
  ] as const)('says when the screener is %s', async (state, key) => {
    routeFetch({ '/family/api/scans': ok({ state, scans: [] }) })
    mount()
    expect((await screen.findByTestId('scans-note')).textContent).toBe(EN(key))
    expect(screen.queryByText(EN('scansNone'))).toBeNull() // not known is not none
  })

  it('says when none is shared, and when it is not theirs at all', async () => {
    routeFetch({ '/family/api/scans': ok({ state: 'ok', scans: [] }) })
    mount()
    expect(await screen.findByText(EN('scansNone'))).toBeTruthy()
    cleanup()
    routeFetch(
      { '/family/api/scans': fail('not_shared', 'Not shared with you.') },
      { '/family/api/scans': 403 }
    )
    mount()
    expect(await screen.findByText('Not shared with you.')).toBeTruthy()
  })
})

describe('one scan', () => {
  it('opens from its card, with the price then, and what it could not check kept as such', async () => {
    const router = service()
    mount()
    await userEvent.click((await screen.findByText('Morning breakout')).closest('a') as HTMLElement)
    const row = (await screen.findByText('HITA')).closest('li') as HTMLElement
    expect(router.urls().at(-1)).toBe('/family/api/scans/7')
    expect(row.textContent).toContain('Then 100.50 (+1.25%)')
    expect((screen.getByText('HITB').closest('li') as HTMLElement).textContent).toContain(
      EN('scanThenUnknown')
    )
    expect(screen.getByTestId('scan-facts').textContent).toContain('Made today at 10:30')
    const unchecked = screen.getByTestId('not-checked')
    expect(within(unchecked).getByText('Not checked (3)')).toBeTruthy()
    expect(unchecked.textContent).toContain('Not checked: warming up')
    expect(unchecked.textContent).toContain('ACC, BEL, ...')
    expect(unchecked.textContent).toContain(EN('scanNotMiss'))
    await userEvent.click(screen.getByRole('link', { name: EN('scanBack') }))
    expect(await screen.findByText(EN('scansLine'))).toBeTruthy()
  })

  it('shows the price now beside the price then, only once it ticks', async () => {
    service()
    mount(ON, '/family/scans?id=7')
    const row = (await screen.findByText('HITA')).closest('li') as HTMLElement
    expect(row.querySelector('[data-tick], [data-stale]')).toBeNull()
    await waitFor(() => expect(FakeSocket.instances.length).toBeGreaterThan(0))
    act(() => {
      FakeSocket.last().open()
      FakeSocket.last().say({ type: 'auth', status: 'success' })
      FakeSocket.last().say({
        type: 'market_data',
        symbol: 'HITA',
        exchange: 'NSE',
        mode: 1,
        data: { ltp: 104, close: 100, prev_close: 100, timestamp: NOW },
      })
    })
    await waitFor(() => expect(row.textContent).toContain('104.00'))
    expect(row.textContent).toContain('+4.00%')
    expect(row.textContent).toContain('Then 100.50')
  })

  it('follows the first rows only, and says how many of the matches are shown', async () => {
    const rows = Array.from({ length: 60 }, (_, n) => ({
      rank: n + 1,
      symbol: `HIT${n}`,
      exchange: 'NSE',
      ltp: 10,
      change_percent: 0,
    }))
    const run = { ...(scanOf().run as NonNullable<Scan['run']>), matches: 180 }
    service(viewOf({ rows, scan: scanOf({ run }) }))
    mount(ON, '/family/scans?id=7')
    await screen.findByText('HIT59')
    expect(screen.getByText('The first 60 of 180 are shown.')).toBeTruthy()
    await waitFor(() => expect(FakeSocket.instances.length).toBeGreaterThan(0))
    act(() => {
      FakeSocket.last().open()
      FakeSocket.last().say({ type: 'auth', status: 'success' })
    })
    await waitFor(() => {
      const sent = FakeSocket.last().sent.map((text) => JSON.parse(text))
      const followed = sent.flatMap((m) => (m.action === 'subscribe' ? m.symbols : []))
      expect(followed).toHaveLength(FOLLOWED)
    })
  })

  it('says nothing matched, that it is gone, or that the screener is off', async () => {
    service(viewOf({ rows: [], scan: scanOf({ run: { ...(scanOf().run as never), matches: 0 } }) }))
    mount(ON, '/family/scans?id=7')
    expect(await screen.findByText(EN('scanEmpty'))).toBeTruthy()
    expect(screen.getByTestId('not-checked')).toBeTruthy() // nothing matched, and three not checked
    cleanup()
    service(viewOf({ rows: [], scan: null, not_checked: null }))
    mount(ON, '/family/scans?id=7')
    expect(await screen.findByText(EN('scanGone'))).toBeTruthy()
    cleanup()
    service(viewOf({ state: 'off', rows: [], scan: null, not_checked: null }))
    mount(ON, '/family/scans?id=7')
    expect((await screen.findByTestId('scans-note')).textContent).toBe(EN('scansOff'))
  })
})

describe('what it never has', () => {
  it('no edit, no run, no add to a list, no order', async () => {
    const router = service()
    const { container } = mount(ON, '/family/scans?id=7')
    await screen.findByText('HITA')
    expect(within(container).queryAllByRole('button')).toHaveLength(0)
    expect(
      within(container)
        .getAllByRole('link')
        .map((link) => link.textContent)
    ).toEqual([EN('scanBack')])
    expect(router.calls.every((call) => call.method === 'GET')).toBe(true)
  })
})

describe('in Gujarati', () => {
  it('speaks it', async () => {
    service()
    mount({ ...ON, member: { ...ON.member, language: 'gu' } }, '/family/scans?id=7')
    await screen.findByText('HITA')
    expect(screen.getByTestId('scan-facts').textContent).toContain('આજે 10:30 વાગ્યે બનેલું')
    expect(screen.getByRole('link', { name: GU('scanBack') })).toBeTruthy()
    expect(screen.getByTestId('not-checked').textContent).toContain(GU('scanNotMiss'))
  })
})
