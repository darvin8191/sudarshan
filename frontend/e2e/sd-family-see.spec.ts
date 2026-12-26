/**
 * The owner looks at what one member sees (v0.28.0, D33), in a real browser: from the member's sheet
 * on the Family page into the family view as that member has it, and back. At 360 x 800, and at
 * 320 x 640 with Larger text: no sideways scroll, the band that says whose view it is stays on the
 * screen with its way back, and nothing asks the family service or opens a member's socket, even
 * with a family sign-in kept on this browser. On the way: what the household's total would tell the
 * member is said under its switch (M7.41). Nothing reaches a server; every value is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-family-see.spec.ts
 */
import { expect, type Locator, type Page, test } from '@playwright/test'
import { cardOf, shareOf } from '../src/sudarshan/family/owner/fixtures'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')
test.use({ hasTouch: true, isMobile: true })

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const ok = (data: unknown) => json({ status: 'success', data })

const NOW = Date.parse('2026-12-07T10:30:00+05:30')
const PRIVACY = { pnl: true, qty: true, funds: false, orders: true }
const CARD = cardOf({ id: 7, display_name: 'Member A', handle: 'member_a', created_at: NOW - 9e8 })
/** A name as long as the form takes and the longest sign-in name, for what the page does with them. */
const LONG = cardOf({ id: 8, display_name: 'Member B with a name of forty characters', handle: 'member_b_twenty_char', role: 'child', status: 'invited', devices: 0, last_seen_at: null, language: 'hi', created_at: NOW - 9e8 })
const TOTAL = shareOf({ id: 9, kind: 'household', ref: 'total', member_id: 7, level: 'view' })

const OWNER_OPS: Record<string, unknown> = {
  state: { enabled: true, message: null, store_version: 5, members: 1, sessions: 1, sockets: 0 },
  member_list: [CARD],
  share_list: [TOTAL],
  audit_list: { lines: [], older: null },
  device_list: [],
}
const part = (key: string, name: string, seen: boolean, net_paise: number) => ({
  key,
  tab_id: key === 'tab' ? 4 : null,
  name,
  net_paise,
  loans_paise: 0,
  seen,
})
const PORTFOLIO: Record<string, unknown> = {
  '/state': { service_version: 'test', schema_version: 1, now: NOW, today: 20261207, tabs: [], members: [], accounts: [], jobs: [], amfi: { on: false, nav_day: null } },
  '/family/shares': { shares: [], privacy: [{ member: '7', role: 'viewer', shown: PRIVACY, version: 1 }] },
  '/goals': { as_of: NOW, goals: [] },
  '/networth/close': {
    day: 20261204,
    net_paise: 5_00_000_00,
    parts: [part('shares', 'Upstox shares', true, 1_00_000_00), part('cash', 'Cash in the trading account', false, 50_000_00), part('tab', 'A long named tab of property and gold', false, 3_50_000_00)],
  },
}
const base = (name: string, over: Record<string, unknown> = {}) => ({
  part: name,
  read_at: NOW - 4_000,
  state: 'ok',
  words: null,
  hidden: ['funds'],
  rows: [],
  ...over,
})
const POSITION = {
  instrument_key: 'NSE_EQ|SYNTH1', exchange: 'NSE', symbol: 'SYNTH1', name: 'Synthetic One', product: 'I',
  qty_u: 1_000_000, avg_price_u: 1_000_000, last_price_u: 1_010_000, close_price_u: 1_005_000, multiplier: 1,
  pnl_paise: 10_000, realised_paise: 0, unrealised_paise: 10_000, value_paise: 1_010_000, side: 'long',
}
/** What the server answers for Member A, by the read (`look`). */
const LOOKS: Record<string, (args: Record<string, unknown>) => unknown> = {
  me: () => ({
    member: { id: 7, handle: 'member_a', display_name: 'Member A', role: 'viewer', language: 'en' },
    privacy: PRIVACY,
    hidden: ['funds'],
    limited: false,
    device: { id: 'preview', label: '', created_at: NOW, last_seen_at: NOW, place: null, current: true, notifications: null },
    expires_at: NOW,
    shows: { own_list: true, chart: false, chain: ['NIFTY'], scans: false, journal: 'none', goals: false, regime: false, household: true },
  }),
  market: () => ({ feed: 'realtime', since: NOW - 60_000, indices: [{ symbol: 'NIFTY', exchange: 'NSE_INDEX', name: 'NIFTY 50', ltp: 24_512.35, close: 24_480, ts: NOW, stale: false }] }),
  book: ({ part: name }) => base(String(name), name === 'positions' ? { rows: [POSITION] } : {}),
  summary: () => ({ read_at: NOW, state: 'ok', words: null, hidden: ['funds'], positions: { open: 1, long: 1, short: 0 }, pnl: null, funds: null }),
  portfolio: () => ({ read_at: NOW, state: 'ok', words: null, hidden: ['funds'], tabs: [], summary: { entries: [] } }),
  household: () => ({ state: 'ok', day: 20261204, total_paise: 4_50_000_00, with_cash: false, hidden: ['funds'], at: NOW }),
  watchlists: () => [],
  own_list: () => ({ rows: [{ symbol: 'SYNTH1', exchange: 'NSE', name: 'Synthetic One' }], most: 10 }),
}
const REFUSED = 'You are only looking at what they see. This part works on their own phone alone, and nothing can be changed from here.'

let caught = { outside: [] as string[], unrouted: [] as string[], family: [] as string[], looks: [] as string[] }
const feed: { send: ((data: unknown) => void) | null } = { send: null }
test.beforeEach(() => {
  caught = { outside: [], unrouted: [], family: [], looks: [] }
  feed.send = null
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
  expect(caught.unrouted, 'a request no fixture answers').toEqual([])
  expect(caught.family, 'a call to the family service, or a socket of a member').toEqual([])
})

async function serve(page: Page, ops: Record<string, unknown> = {}) {
  const owner = { ...OWNER_OPS, ...ops }
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => {
      caught.outside.push(route.request().url())
      return route.abort()
    }
  )
  const answers: Array<[RegExp, unknown]> = [
    [/^\/auth\/session-status/, { status: 'success', authenticated: true, logged_in: true, user: 'owner', broker: 'upstox', api_key: 'test-key', broker_session_expired: false, active_sessions: 1 }],
    [/^\/auth\/csrf-token/, { csrf_token: 'token' }],
    [/^\/auth\/app-info/, { status: 'success', version: 'test' }],
    [/^\/auth\/analyzer-mode/, { status: 'success', data: { analyze_mode: true, mode: 'analyze' } }],
    [/^\/api\/broker\/capabilities/, { status: 'success', data: { broker_type: 'stock', broker_name: 'upstox' } }],
    [/^\/api\/websocket\/apikey/, { status: 'success', api_key: 'test-key' }],
    [/^\/api\/websocket\/config/, { status: 'success', websocket_url: 'ws://proxy.invalid/proxy' }],
    [/^\/admin\/api\/timings/, { status: 'success', data: ['NSE', 'BSE', 'NFO', 'BFO'].map((exchange) => ({ exchange, start_offset: 33_300_000, end_offset: 55_800_000 })) }],
    [/^\/admin\/api\/holidays/, { status: 'success', data: [] }],
    [/^\/sudarshan\/alerts\/api\/state/, { status: 'success', data: { enabled: true, alerts: [], groups: [] } }],
    [/^\/sudarshan\/screener\/api\//, { status: 'success', data: { enabled: true, screens: [] } }],
    [/^\/api\/v1\//, { status: 'success', data: [] }],
  ]
  let polls = 0
  await page.route(
    (url) => /^\/(api|auth|sudarshan|socket\.io|custom-indicators|admin|family\/api)\//.test(url.pathname),
    async (route) => {
      const request = route.request()
      const url = new URL(request.url())
      const path = url.pathname
      if (path.startsWith('/family/api/')) {
        caught.family.push(path)
        return route.abort()
      }
      if (path.startsWith('/socket.io/')) {
        if (request.method() === 'POST') return route.fulfill({ body: 'ok' })
        if (!url.searchParams.get('sid'))
          return route.fulfill({ body: `0${JSON.stringify({ sid: 's1', upgrades: [], pingInterval: 600_000, pingTimeout: 600_000, maxPayload: 1_000_000 })}` })
        if (polls++ === 0) return route.fulfill({ body: '40{"sid":"n1"}' })
        return undefined // held open: nothing is pushed here
      }
      if (path === '/sudarshan/risk/state') return route.fulfill(json({ status: 'error', message: 'Not read in this test.' }, 503))
      if (path === '/sudarshan/family/api/preview') {
        expect(request.method(), 'a look is a POST with the app\'s own token').toBe('POST')
        expect(request.headers()['x-csrftoken']).toBe('token')
        const asked = request.postDataJSON() as { member_id: number; look: string; args?: string }
        const { look } = asked
        expect(asked.member_id).toBe(7)
        caught.looks.push(look)
        const answer = LOOKS[look]
        if (!answer) return route.fulfill(json({ status: 'error', code: 'forbidden', message: REFUSED }, 403))
        return route.fulfill(ok({ member_id: 7, data: answer(JSON.parse(asked.args ?? '{}')) }))
      }
      const op = path.match(/^\/sudarshan\/family\/api\/(\w+)$/)?.[1]
      if (op && op in owner) return route.fulfill(ok(owner[op]))
      const mine = path.match(/^\/sudarshan\/portfolio\/api(\/.*)$/)?.[1]
      if (mine && mine in PORTFOLIO)
        return route.fulfill(json({ status: 'success', enabled: true, data: PORTFOLIO[mine] }))
      const known = answers.find(([pattern]) => pattern.test(path))
      if (known) return route.fulfill(json(known[1]))
      caught.unrouted.push(`${request.method()} ${path}`)
      return route.fulfill(json({ status: 'error', message: 'Not answered in this test.' }, 404))
    }
  )
  await page.routeWebSocket(/\/family\/ws/, () => {
    caught.family.push('/family/ws')
  })
  await page.routeWebSocket(/\/proxy$/, (ws) => {
    ws.onMessage((raw) => {
      const message = JSON.parse(String(raw)) as Record<string, unknown>
      if (message.action === 'authenticate') ws.send(JSON.stringify({ type: 'auth', status: 'success' }))
      if (message.action === 'subscribe') feed.send = (data) => ws.send(JSON.stringify(data))
    })
  })
}

async function noSideways(page: Page, where: string) {
  const at = await page.evaluate(() => {
    const client = document.documentElement.clientWidth
    const past = [...document.querySelectorAll('main *, header *, [role="dialog"] *')]
      .filter((el) => el.children.length === 0 && (el.textContent ?? '').trim() !== '')
      .filter((el) => !el.closest('[data-scrolls], .sr-only') && getComputedStyle(el).position !== 'absolute')
      .filter((el) => el.getBoundingClientRect().right > client + 0.5)
      .map((el) => el.textContent)
    return { scroll: document.documentElement.scrollWidth, client, past }
  })
  expect.soft(at.scroll, `${where}: no sideways scroll`).toBeLessThanOrEqual(at.client)
  expect.soft(at.past, `${where}: nothing runs off the right edge`).toEqual([])
}

for (const [size, viewport, larger] of [
  ['360 x 800', { width: 360, height: 800 }, false],
  ['320 x 640 with Larger text', { width: 320, height: 640 }, true],
] as const) {
  test.describe(size, () => {
    test.use({ viewport })

    test('the Family page keeps the phone\'s width on every tab, and cuts no name (M20.6)', async ({ page }) => {
      if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await page.clock.install({ time: NOW })
      await serve(page, { member_list: [CARD, LONG] })
      const whole = async (words: Locator, where: string) => {
        await expect(words.first(), where).toBeVisible()
        const cut = await words.first().evaluate((el) => el.scrollWidth > el.clientWidth + 1)
        expect.soft(cut, `${where}: the words are whole`).toBe(false)
      }
      await page.goto('/family-members')
      await whole(page.getByText(LONG.display_name), 'the card')
      await whole(page.getByText(`Sign-in name ${LONG.handle}`), 'the card')
      await noSideways(page, 'Members')
      for (const tab of ['Shares', 'Audit', 'Service', 'Members']) {
        await page.getByRole('tab', { name: tab }).click()
        await noSideways(page, tab)
        if (tab === 'Shares') await whole(page.locator('ul span', { hasText: LONG.display_name }), tab)
      }

      // the form of a new member: its line is whole, and the three languages stand in one row
      await page.getByRole('button', { name: 'Add member' }).click()
      const sheet = page.getByRole('dialog')
      await whole(sheet.getByText('Up to 4 members can see the family view'), 'the form')
      const names = ['English', 'ગુજરાતી', 'Hinglish']
      // measured at rest and in one look: its words are there while the sheet still slides in
      await expect(sheet).not.toHaveAttribute('data-settling')
      const boxes = await sheet.evaluate(
        (el, wanted) =>
          wanted.map((name) => {
            const label = [...el.querySelectorAll('label')].find((each) => each.textContent?.includes(name))
            const box = label?.getBoundingClientRect()
            return { y: box?.y, height: box?.height ?? 0 }
          }),
        names
      )
      expect(new Set(boxes.map((box) => box.y)).size, 'one row').toBe(1)
      for (const box of boxes) expect(box.height).toBeGreaterThanOrEqual(47.5)
      await noSideways(page, 'the form')
    })

    test('from the member\'s sheet into what they see, and back (D33, M7.41)', async ({ page, context }, info) => {
      const shot = (name: string) => page.screenshot({ path: info.outputPath(`${name}-${viewport.width}.png`) })
      await context.addCookies([{ name: '__Host-sudarshan_family', value: 'kept', url: 'https://localhost', secure: true, httpOnly: true }])
      if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await page.clock.install({ time: NOW })
      await serve(page)
      await page.goto('/family-members')
      await page.addStyleTag({ content: '.tsqd-parent-container { display: none !important; }' })
      await page.getByRole('button', { name: /Member A/ }).first().click()

      // what the household's total tells them, under its switch: the one part they are not shown, and
      // not the cash, which is out of their total while funds are hidden from them
      const tells = page.getByTestId('total-tells')
      await tells.scrollIntoViewIfNeeded()
      await expect(tells).toContainText('work out A long named tab of property and gold to the rupee')
      await expect(tells).not.toContainText('Cash')
      await noSideways(page, 'the sheet')
      await shot('see-switch')

      const link = page.getByRole('link', { name: 'See what they see' })
      await link.scrollIntoViewIfNeeded()
      expect((await link.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(47.5)
      await shot('see-sheet')
      // a sheet takes no tap in its first half second (a double tap's second one)
      await expect(page.getByRole('dialog')).not.toHaveAttribute('data-settling')
      await link.click()

      const band = page.getByTestId('see-band')
      await expect(band).toContainText('What Member A sees')
      await expect(page).toHaveURL(/\/family-members\/see\/7\/$/)
      await expect(page.getByText('NIFTY 50').first()).toBeVisible()
      await noSideways(page, 'the Dashboard')
      await shot('see-dashboard')

      // prices are as they were read, whatever the owner's own feed does: the member's phone has
      // another feed, and the look never says Real-time
      await page.getByRole('link', { name: 'Positions' }).first().click()
      await expect(page.getByText('SYNTH1').first()).toBeVisible()
      feed.send?.({ type: 'market_data', symbol: 'SYNTH1', exchange: 'NSE', mode: 1, data: { ltp: 111.25, close: 100.5, timestamp: NOW } })
      await expect(page.getByText('Not connected to prices').first()).toBeVisible()
      await expect(page.getByText(/101\.00/).first()).toBeVisible()
      await expect(page.getByText(/111\.25/)).toHaveCount(0)
      await expect(page.getByText('Real-time')).toHaveCount(0)
      await page.mouse.wheel(0, 400)
      await expect(band, 'the band stays while the screen scrolls').toBeInViewport()
      await noSideways(page, 'Positions')
      await shot('see-positions')

      // a tap that would change something is refused in words
      await page.getByRole('link', { name: 'Watchlist' }).click()
      await page.getByRole('button', { name: /Take SYNTH1 off/ }).click()
      await expect(page.getByText(REFUSED)).toBeVisible()
      await noSideways(page, 'the Watchlist')

      await page.getByRole('button', { name: 'More' }).click()
      await expect(page.getByRole('dialog')).not.toHaveAttribute('data-settling')
      await page.getByRole('link', { name: 'Settings' }).click()
      await expect(page.getByTestId('see-left-out')).toBeVisible()
      await shot('see-settings')

      const back = band.getByRole('link', { name: 'Back' })
      expect((await back.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(47.5)
      await back.click()
      await expect(page).toHaveURL(/\/family-members$/)
      expect(caught.looks).toContain('own_remove')
    })
  })
}
