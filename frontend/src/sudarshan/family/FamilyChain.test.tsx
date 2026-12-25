// SUDARSHAN v0.27.0 (M11.12): the read-only option chain through the real page, with a fake
// service and a fake socket: which chains a member sees, what the figures are, how they tick, when
// other strikes are asked for, what is said when something is missing, and nothing to order with.
import { act, cleanup, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { resetFamilyManagerForTests } from './familyManager'
import { LINES } from './lang'
import FamilyChain from './pages/FamilyChain'
import { FamilyMeContext } from './session'
import { FakeSocket, fail, meOf, ok, routeFetch } from './testing/fixtures'
import { mountFamily } from './testing/harness'
import type { ChainIndex, ChainLeg, ChainView, Me } from './types'

const EN = (key: string) => LINES[key][0]
const GU = (key: string) => LINES[key][1]
const withChains = (...chain: ChainIndex[]): Me =>
  meOf('viewer', { shows: { ...meOf().shows, chain } })
const NOW = Date.UTC(2026, 11, 16, 5, 12) // 10:42 in India
const NEAR = '2026-12-22'
const NEXT = '2026-12-29'

function leg(strike: number, side: 'CE' | 'PE', over: Partial<ChainLeg> = {}): ChainLeg {
  return {
    symbol: `NIFTY22DEC26${strike}${side}`,
    ltp: 100,
    close: 80,
    oi: side === 'CE' ? 200_000 : 150_000,
    before: 100_000,
    ...over,
  }
}

function viewOf(over: Partial<ChainView> = {}, middle = 24_000): ChainView {
  return {
    index: 'NIFTY',
    name: 'NIFTY 50',
    exchange: 'NFO',
    spot: { symbol: 'NIFTY', exchange: 'NSE_INDEX', name: 'NIFTY 50' },
    spot_price: 24_010,
    lot_size: 65,
    expiries: [
      { date: NEAR, stops_at: 1 },
      { date: NEXT, stops_at: 2 },
    ],
    expiry: NEAR,
    rows: Array.from({ length: 15 }, (_, n) => {
      const strike = middle + (n - 7) * 50
      return { strike, call: leg(strike, 'CE'), put: leg(strike, 'PE') }
    }),
    listed: 101,
    base: 'seen',
    since: NOW - 60 * 60_000,
    note: null,
    at: NOW,
    ...over,
  }
}

const service = (view: unknown) =>
  routeFetch({ '/family/api/chain': typeof view === 'function' ? view : ok(view) })

const mount = (me: Me) =>
  mountFamily(
    '/family/chain',
    <FamilyMeContext.Provider value={me}>
      <FamilyChain />
    </FamilyMeContext.Provider>
  )

async function live() {
  await waitFor(() => expect(FakeSocket.instances.length).toBeGreaterThan(0))
  act(() => {
    FakeSocket.last().open()
    FakeSocket.last().say({ type: 'auth', status: 'success' })
    FakeSocket.last().say({ type: 'feed_state', state: 'realtime', since: 1 })
  })
}
const tick = (symbol: string, exchange: string, data: Record<string, unknown>) =>
  act(() =>
    FakeSocket.last().say({
      type: 'market_data',
      symbol,
      exchange,
      mode: 1,
      data: { timestamp: NOW, ...data },
    })
  )
const rowAt = (strike: number) => document.querySelector(`[data-strike="${strike}"]`) as HTMLElement
const followed = () => {
  const now = new Set<string>()
  for (const text of FakeSocket.last().sent) {
    const message = JSON.parse(text) as { action: string; symbols?: Array<{ symbol: string }> }
    for (const { symbol } of message.symbols ?? []) {
      if (message.action === 'subscribe') now.add(symbol)
      if (message.action === 'unsubscribe') now.delete(symbol)
    }
  }
  return now
}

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

describe('which chains', () => {
  it('opens on the first the owner shares, and offers only those', async () => {
    const router = service(viewOf())
    mount(withChains('NIFTY', 'SENSEX'))
    await waitFor(() => expect(rowAt(24_000)).not.toBeNull())
    expect(router.urls()).toEqual(['/family/api/chain?index=NIFTY'])
    const chips = within(screen.getByRole('group', { name: EN('chainIndices') }))
    expect(chips.getAllByRole('button').map((chip) => chip.textContent)).toEqual([
      'NIFTY 50',
      'SENSEX',
    ])
    await userEvent.click(chips.getByRole('button', { name: 'SENSEX' }))
    await waitFor(() => expect(router.urls().at(-1)).toBe('/family/api/chain?index=SENSEX'))
  })

  it('with none shared it says so and asks for nothing', async () => {
    const router = service(viewOf())
    mount(meOf())
    expect(await screen.findByText(EN('notShared'))).toBeTruthy()
    expect(router.urls()).toEqual([])
  })

  it('another expiry is one more read', async () => {
    const router = service((url: string) =>
      ok(viewOf({ expiry: url.includes(NEXT) ? NEXT : NEAR }))
    )
    mount(withChains('NIFTY'))
    await userEvent.click(await screen.findByRole('button', { name: '29 Dec' }))
    await waitFor(() => expect(router.urls()).toHaveLength(2))
    expect(router.urls()[1]).toBe(`/family/api/chain?index=NIFTY&expiry=${NEXT}`)
    await waitFor(() =>
      expect(screen.getByRole('button', { name: '29 Dec' })).toHaveAttribute('aria-pressed', 'true')
    )
  })
})

describe('what a row says', () => {
  it('the price with its change, and the open interest with its change, on both sides', async () => {
    service(viewOf())
    mount(withChains('NIFTY'))
    await waitFor(() => expect(rowAt(24_000)).not.toBeNull())
    const row = rowAt(24_000)
    expect(row.querySelector('[data-price="call"]')?.textContent).toBe('100.00+25.0%')
    expect(row.querySelector('[data-oi="call"]')?.textContent).toBe('2L+1L')
    expect(row.querySelector('[data-oi="put"]')?.textContent).toBe('1.5L+50k')
    expect(row).toHaveAttribute('data-nearest', 'true')
    expect(row.textContent).toContain(EN('chainNearest'))
    expect(document.querySelectorAll('[data-nearest]')).toHaveLength(1)
    expect(screen.getByTestId('chain-pcr').textContent).toBe(
      'PCR 0.75, of these 15 strikes · Lot of 65'
    )
  })

  it('says what the change in open interest is counted from', async () => {
    service(viewOf())
    mount(withChains('NIFTY'))
    expect((await screen.findByTestId('chain-base')).textContent).toContain(
      'its change since 09:42'
    )
    cleanup()
    service(viewOf({ base: 'close', since: null }))
    mount(withChains('NIFTY'))
    expect((await screen.findByTestId('chain-base')).textContent).toBe(EN('chainSinceClose'))
  })

  it('a figure that is not known is a dash, never 0, and the ratio waits for it', async () => {
    const empty = { ltp: null, close: null, oi: null, before: null }
    service(
      viewOf({
        rows: [
          { strike: 24_000, call: leg(24_000, 'CE', empty), put: leg(24_000, 'PE', empty) },
          { strike: 24_050, call: null, put: leg(24_050, 'PE') },
        ],
      })
    )
    mount(withChains('NIFTY'))
    await waitFor(() => expect(rowAt(24_000)).not.toBeNull())
    expect(rowAt(24_000).querySelector('[data-price="call"]')?.textContent?.trim()).toBe('-')
    expect(rowAt(24_000).querySelector('[data-oi="put"]')?.textContent?.trim()).toBe('-')
    expect(rowAt(24_050).querySelector('[data-price="call"]')?.textContent?.trim()).toBe('-')
    expect(screen.getByTestId('chain-pcr').textContent).toContain(EN('chainPcrNone'))
  })
})

describe('its live figures', () => {
  it('follows the index and the legs in one message, and ticks move price, OI and the ratio', async () => {
    const router = service(viewOf())
    mount(withChains('NIFTY'))
    await waitFor(() => expect(rowAt(24_000)).not.toBeNull())
    await live()
    await waitFor(() => expect(followed().size).toBe(31))
    const subscribes = FakeSocket.last().sent.filter((text) => text.includes('"subscribe"'))
    expect(subscribes).toHaveLength(1)
    tick('NIFTY22DEC2624000CE', 'NFO', { ltp: 120, close: 80, prev_close: 80, oi: 350_000 })
    const row = rowAt(24_000)
    await waitFor(() =>
      expect(row.querySelector('[data-price="call"]')?.textContent).toBe('120.00+50.0%')
    )
    expect(row.querySelector('[data-oi="call"]')?.textContent).toBe('3.5L+2.5L')
    expect(screen.getByTestId('chain-pcr').textContent).toContain('PCR 0.71')
    tick('NIFTY', 'NSE_INDEX', { ltp: 24_055, close: 24_000, prev_close: 24_000 })
    await waitFor(() => expect(rowAt(24_050)).toHaveAttribute('data-nearest', 'true'))
    expect(router.urls()).toHaveLength(1) // nothing polls
  })

  it('asks for other strikes when the index has left the middle, and not again at once', async () => {
    const router = service(viewOf())
    mount(withChains('NIFTY'))
    await waitFor(() => expect(rowAt(24_000)).not.toBeNull())
    await live()
    tick('NIFTY', 'NSE_INDEX', { ltp: 24_290, close: 24_000, prev_close: 24_000 })
    await waitFor(() => expect(router.urls()).toHaveLength(2))
    tick('NIFTY', 'NSE_INDEX', { ltp: 24_291, close: 24_000, prev_close: 24_000 })
    await new Promise((done) => setTimeout(done, 50))
    expect(router.urls()).toHaveLength(2)
  })

  it('with no price of the index yet it waits for one, then asks for the strikes', async () => {
    let answered = 0
    const router = service(() => {
      answered += 1
      return ok(answered === 1 ? viewOf({ rows: [], spot_price: null, note: 'no_spot' }) : viewOf())
    })
    mount(withChains('NIFTY'))
    expect((await screen.findByTestId('chain-note')).textContent).toBe(EN('chainNoSpot'))
    await live()
    await waitFor(() => expect([...followed()]).toEqual(['NIFTY']))
    tick('NIFTY', 'NSE_INDEX', { ltp: 24_010, close: 24_000, prev_close: 24_000 })
    await waitFor(() => expect(rowAt(24_000)).not.toBeNull())
    expect(router.urls()).toHaveLength(2)
  })

  it('after a lost socket it asks first and follows the legs again after the answer', async () => {
    const router = service(viewOf())
    mount(withChains('NIFTY'))
    await waitFor(() => expect(rowAt(24_000)).not.toBeNull())
    await live()
    await waitFor(() => expect(followed().size).toBe(31))
    const lost = FakeSocket.instances.length
    act(() => FakeSocket.last().close(1006))
    await waitFor(() => expect(FakeSocket.instances.length).toBeGreaterThan(lost), {
      timeout: 5_000,
    })
    await live()
    await waitFor(() => expect(router.urls()).toHaveLength(2))
    await waitFor(() => {
      const actions = FakeSocket.last().sent.map((text) => JSON.parse(text).action)
      expect(actions.lastIndexOf('subscribe')).toBeGreaterThan(actions.lastIndexOf('unsubscribe'))
    })
    expect(followed().size).toBe(31)
  }, 15_000)
})

describe('what is missing is said', () => {
  it.each([
    ['not_loaded', 'chainNotLoaded'],
    ['none_listed', 'chainNoneListed'],
  ] as const)('%s', async (note, key) => {
    service(viewOf({ note, rows: [], spot: null, expiries: [], expiry: null, spot_price: null }))
    mount(withChains('NIFTY'))
    expect((await screen.findByTestId('chain-note')).textContent).toBe(EN(key))
    expect(screen.queryByRole('table')).toBeNull()
  })

  it('a chain that could not be read is said in the service words', async () => {
    const said = 'The option chain cannot be read just now. Try again in a minute.'
    routeFetch({ '/family/api/chain': fail('busy', said) }, { '/family/api/chain': 503 })
    mount(withChains('NIFTY'))
    expect(await screen.findByText(said)).toBeTruthy()
  })
})

describe('what it never has', () => {
  it('nothing to order with: no Buy, no Sell, no basket, no greek, only reads', async () => {
    const router = service(viewOf())
    const { container } = mount(withChains('NIFTY', 'BANKNIFTY'))
    await waitFor(() => expect(rowAt(24_000)).not.toBeNull())
    const names = within(container)
      .getAllByRole('button')
      .map((button) => button.textContent)
    expect(names).toEqual(['NIFTY 50', 'NIFTY BANK', '22 Dec', '29 Dec'])
    expect(within(container).queryAllByRole('link')).toHaveLength(0)
    expect(container.textContent).not.toMatch(/\b(delta|theta|iv|buy|sell|basket|order)\b/i)
    expect(router.calls.every((call) => call.method === 'GET')).toBe(true)
  })
})

describe('in Gujarati', () => {
  it('speaks it, with the figures in the same digits', async () => {
    service(viewOf())
    const me = withChains('NIFTY')
    mount({ ...me, member: { ...me.member, language: 'gu' } })
    expect((await screen.findByTestId('chain-base')).textContent).toContain('09:42 પછીનો ફેરફાર')
    expect(screen.getByRole('columnheader', { name: GU('chainStrike') })).toBeTruthy()
    expect(rowAt(24_000).querySelector('[data-oi="put"]')?.textContent).toBe('1.5L+50k')
  })
})
