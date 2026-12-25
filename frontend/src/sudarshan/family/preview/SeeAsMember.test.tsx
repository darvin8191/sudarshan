// SUDARSHAN v0.28.0 (D33): the owner's look at what one member sees, on the phone's side. What it must
// never do is held here one by one: ask the family service as a phone would, open a member's
// socket, show another member's answer, carry what a tap would have written.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

const client = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('@/api/client', () => ({ webClient: client }))

import { MarketDataProvider } from '@/contexts/MarketDataContext'
import { MarketDataManager } from '@/lib/MarketDataManager'
import { familyApi, looking } from '../api'
import { resetFamilyManagerForTests } from '../familyManager'
import { familyBarItems, familyMoreItems } from '../navigation'
import { bookOf, FakeSocket, meOf, routeFetch } from '../testing/fixtures'
import type { Me } from '../types'
import SeeAsMember, { CHAIN_LEFT_OUT, LOOKING, THEIRS_ALONE } from './SeeAsMember'

const EVERYTHING: Me['shows'] = {
  own_list: true,
  chart: true,
  chain: ['NIFTY'],
  scans: true,
  journal: 'money',
  goals: true,
  regime: true,
  household: true,
}
const NAMES: Record<number, string> = { 7: 'Member A', 8: 'Member B' }
const memberOf = (id: number): Me => {
  const me = meOf('viewer', { shows: EVERYTHING })
  return { ...me, member: { ...me.member, id, handle: `member_${id}`, display_name: NAMES[id] } }
}

type Asked = { look: string; member: number; args: Record<string, unknown> }
let asked: Asked[] = []

/** The bridge: each look answered for the member it names. */
function bridge(over: Record<string, (asked: Asked) => unknown> = {}) {
  const answers: Record<string, (asked: Asked) => unknown> = {
    me: ({ member }) => memberOf(member),
    market: () => ({ feed: 'closed', since: 1, indices: [] }),
    book: ({ args }) => bookOf(args.part as 'positions', []),
    portfolio: ({ member }) => ({
      read_at: 1,
      state: 'ok',
      words: null,
      hidden: [],
      tabs: [],
      summary: {
        entries: [
          {
            tab: { id: 4, name: `Tab of ${NAMES[member]}` },
            live: { totals: { value_paise: 100 } },
          },
        ],
      },
    }),
    household: () => ({
      state: 'ok',
      day: 20261224,
      total_paise: 900,
      with_cash: true,
      hidden: [],
      at: 1,
    }),
    regime: () => ({ state: 'off', fresh: 'never', read_at: null, rows: [] }),
    watchlists: () => [],
    own_list: () => ({ rows: [{ symbol: 'ACC', exchange: 'NSE', name: 'ACC' }], most: 10 }),
    ...over,
  }
  client.post.mockImplementation(
    async (url: string, body: { look: string; member_id: number; args?: string }) => {
      expect(url).toBe('/sudarshan/family/api/preview')
      const one: Asked = {
        look: body.look,
        member: body.member_id,
        args: body.args ? JSON.parse(body.args) : {},
      }
      asked.push(one)
      const answer = answers[one.look]
      if (!answer)
        return { data: { status: 'error', code: 'forbidden', message: 'You are only looking.' } }
      const data = await answer(one)
      if (data && typeof data === 'object' && 'refused' in data) {
        return { data: { status: 'error', ...(data as { refused: object }).refused } }
      }
      return { data: { status: 'success', data: { member_id: one.member, data } } }
    }
  )
}

function open(path = '/family-members/see/7/', owner?: MarketDataManager) {
  const router = createMemoryRouter(
    [
      { path: '/family-members', element: <p>The Family page</p> },
      { path: '/family-members/see/:memberId/*', element: <SeeAsMember /> },
    ],
    { initialEntries: [path] }
  )
  const view = render(
    <QueryClientProvider client={new QueryClient()}>
      <MarketDataProvider manager={owner}>
        <RouterProvider router={router} />
      </MarketDataProvider>
    </QueryClientProvider>
  )
  return { router, ...view }
}

/** What each page of the menu asks first; the two that are left out ask nothing. */
const FIRST: Record<string, string | null> = {
  '/family/': 'book',
  '/family/positions': 'book',
  '/family/holdings': 'book',
  '/family/watchlist': 'watchlists',
  '/family/orders': 'book',
  '/family/trades': 'book',
  '/family/portfolio': 'portfolio',
  '/family/chart': 'chart',
  '/family/chain': null,
  '/family/scans': 'scans',
  '/family/journal': 'journal',
  '/family/goals': 'goals',
  '/family/settings': null,
}

// The pages are loaded when they are opened: loaded once here, so no test waits for a file.
beforeAll(async () => {
  await Promise.all(Object.values(import.meta.glob('../pages/*.tsx')).map((load) => load()))
})

let phone: ReturnType<typeof routeFetch>
beforeEach(() => {
  asked = []
  client.get.mockReset()
  client.post.mockReset()
  FakeSocket.reset()
  vi.stubGlobal('WebSocket', FakeSocket)
  phone = routeFetch({ '/family/api/me': { status: 'success', data: memberOf(8) } })
  bridge()
})
afterEach(() => {
  cleanup()
  resetFamilyManagerForTests()
  vi.unstubAllGlobals()
})
const familySockets = () => FakeSocket.instances.filter((s) => s.url.includes('/family/ws'))

describe('the look at one member', () => {
  it("stands in the member's own shell under a band that says whose view it is, with a way back", async () => {
    const { router } = open()
    const band = await screen.findByTestId('see-band')
    expect(band.textContent).toContain('What Member A sees')
    expect(band.textContent).toContain(LOOKING)
    expect(screen.getByTestId('family-badge')).toBeTruthy()
    expect(screen.queryByLabelText(/Signed in as/)).toBeNull() // nobody is
    const bar = screen.getByRole('navigation', { name: 'Family' })
    for (const link of within(bar).getAllByRole('link')) {
      expect(link.getAttribute('href')).toMatch(/^\/family-members\/see\/7\//)
    }
    await userEvent.click(within(band).getByRole('link', { name: 'Back' }))
    expect(router.state.location.pathname).toBe('/family-members')
    expect(screen.getByText('The Family page')).toBeTruthy()
  })

  it("asks everything as that member through the owner's bridge, and the family service nothing", async () => {
    const { router } = open('/family-members/see/7/settings')
    await screen.findByTestId('see-band')
    expect([...familyBarItems, ...familyMoreItems].map((item) => item.href)).toEqual(
      Object.keys(FIRST)
    )
    for (const [href, first] of Object.entries(FIRST)) {
      asked = []
      await act(() => router.navigate(href.replace('/family/', '/family-members/see/7/')))
      if (first) await waitFor(() => expect(asked.map((one) => one.look)).toContain(first))
      else expect(await screen.findByTestId('see-left-out')).toBeTruthy()
      expect(router.state.location.pathname).toBe(
        href.replace('/family/', '/family-members/see/7/')
      )
      for (const one of asked) expect(one.member).toBe(7)
    }
    // A family cookie on the owner's browser is somebody's sign-in: neither asked with, nor opened
    expect(phone.calls).toEqual([])
    expect(familySockets()).toEqual([])
    expect(client.get).not.toHaveBeenCalled() // each a POST: its first writes a line of the audit
  })

  it.each([
    ['settings', THEIRS_ALONE],
    ['chain', CHAIN_LEFT_OUT],
  ])('says what is not shown here: %s', async (page, words) => {
    open(`/family-members/see/7/${page}`)
    expect((await screen.findByTestId('see-left-out')).textContent).toBe(words)
    expect(asked.map((one) => one.look)).not.toContain(page)
  })

  it("follows no price: the owner's own live feed neither moves it nor calls it real-time", async () => {
    // The owner's app around it, connected and ticking, as when he comes from his Dashboard.
    const owner = MarketDataManager.create({
      url: () => 'ws://owner/proxy',
      authenticate: (socket) => socket.send(JSON.stringify({ action: 'authenticate' })),
      mode: () => 1,
    })
    void owner.connect()
    await waitFor(() => expect(FakeSocket.instances).toHaveLength(1))
    const [feed] = FakeSocket.instances
    feed.open()
    feed.say({ type: 'auth', status: 'success' })
    const row = {
      instrument_key: 'NSE_EQ|SYNTH1', exchange: 'NSE', symbol: 'SYNTH1', name: 'Synthetic One',
      product: 'I', qty_u: 1_000_000, avg_price_u: 1_000_000, last_price_u: 1_010_000,
      close_price_u: 1_005_000, multiplier: 1, pnl_paise: 100, realised_paise: 0,
      unrealised_paise: 100, value_paise: 10_100, side: 'long',
    } // biome-ignore format: one position
    bridge({
      market: () => ({ feed: 'realtime', since: 1, indices: [] }),
      book: ({ args }) => bookOf(args.part as 'positions', args.part === 'positions' ? [row] : []),
    })
    open('/family-members/see/7/positions', owner)
    expect((await screen.findAllByText('SYNTH1')).length).toBeGreaterThan(0)
    const tick = { ltp: 111.25, close: 100.5, timestamp: Date.now() }
    await act(async () => {
      feed.say({ type: 'market_data', symbol: 'SYNTH1', exchange: 'NSE', mode: 1, data: tick })
      await new Promise((done) => setTimeout(done, 60)) // past the frame a tick is drawn in
    })
    expect(document.body.textContent).toContain('101.00') // as it was read
    expect(document.body.textContent).not.toContain('111.25')
    expect(screen.queryByText('Real-time')).toBeNull()
    expect(screen.getAllByText('Not connected to prices').length).toBeGreaterThan(0)
    expect(feed.sent.filter((sent) => sent.includes('SYNTH1'))).toEqual([]) // nor asks his feed
    expect(FakeSocket.instances).toHaveLength(1) // and opens no other
    owner.disconnect()
  })

  it('a tap that would change something carries nothing and is refused in words', async () => {
    open('/family-members/see/7/watchlist')
    await userEvent.click(await screen.findByRole('button', { name: /Take ACC off/ }))
    expect(await screen.findByText('You are only looking.')).toBeTruthy()
    expect(asked.at(-1)).toEqual({ look: 'own_remove', member: 7, args: {} })
  })

  it("never shows an answer that names another member, nor one member's in another's look", async () => {
    let late: (view: unknown) => void = () => undefined
    bridge({
      portfolio: ({ member }) =>
        member === 7
          ? new Promise((done) => {
              late = done
            })
          : {
              read_at: 1,
              state: 'ok',
              words: null,
              hidden: [],
              tabs: [],
              summary: { entries: [] },
            },
    })
    const { router } = open('/family-members/see/7/portfolio')
    await waitFor(() => expect(asked.map((one) => one.look)).toContain('portfolio'))
    await act(() => router.navigate('/family-members/see/8/portfolio'))
    expect((await screen.findByTestId('see-band')).textContent).toContain('What Member B sees')
    await act(async () => {
      late({
        read_at: 1,
        state: 'ok',
        words: null,
        hidden: [],
        tabs: [],
        summary: { entries: [{ tab: { id: 4, name: 'Tab of Member A' }, live: null }] },
      })
    })
    expect(await screen.findByText('No shared portfolio figures to show yet.')).toBeTruthy()
    expect(screen.queryByText('Tab of Member A')).toBeNull()

    client.post.mockResolvedValue({
      data: { status: 'success', data: { member_id: 9, data: memberOf(7) } },
    })
    await act(() => router.navigate('/family-members/see/7/'))
    expect((await screen.findByRole('alert')).textContent).toContain('cannot read')
    expect(screen.getByTestId('see-band').textContent).toContain('What a member sees')
  })

  it('while the second member is still being read, nothing of the first is on the screen', async () => {
    let answer: (me: unknown) => void = () => undefined
    bridge({
      me: ({ member }) =>
        member === 7
          ? memberOf(7)
          : new Promise((done) => {
              answer = done
            }),
    })
    const { router } = open('/family-members/see/7/portfolio')
    expect(await screen.findByText('Tab of Member A')).toBeTruthy()
    await act(() => router.navigate('/family-members/see/8/portfolio'))
    expect(document.body.textContent).not.toContain('Member A')
    await act(async () => answer(memberOf(8)))
    expect(await screen.findByText('Tab of Member B')).toBeTruthy()
    expect(document.body.textContent).not.toContain('Member A')
  })

  it('ends with the page: the next call is a phone of its own again', async () => {
    const { unmount } = open()
    await screen.findByTestId('see-band')
    expect(looking()).toBe(true)
    unmount()
    expect(looking()).toBe(false)
    const before = asked.length
    expect((await familyApi.me()).member.id).toBe(8)
    expect(phone.urls()).toEqual(['/family/api/me'])
    expect(asked.length).toBe(before)
  })

  it('an answer with nothing in it is said in words, never a page that breaks', async () => {
    bridge({ portfolio: () => null })
    open('/family-members/see/7/portfolio')
    expect((await screen.findAllByText(/cannot read/)).length).toBeGreaterThan(0)
    expect(screen.getByTestId('see-band')).toBeTruthy()
  })

  it('a refusal is the whole page, in words, with the way back and a retry', async () => {
    const words = 'They are suspended, so they see nothing now. Resume them, then look again.'
    bridge({ me: () => ({ refused: { code: 'forbidden', message: words } }) })
    open()
    expect((await screen.findByRole('alert')).textContent).toContain(words)
    expect(screen.getByRole('link', { name: 'Back' })).toBeTruthy()
    expect(screen.queryByRole('navigation', { name: 'Family' })).toBeNull()
  })

  it.each([
    'x',
    '0',
    '7x',
    '99999999999',
  ])('an address that names no member goes back: %s', (raw) => {
    const { router } = open(`/family-members/see/${raw}/`)
    expect(router.state.location.pathname).toBe('/family-members')
    expect(asked).toEqual([])
  })
})
