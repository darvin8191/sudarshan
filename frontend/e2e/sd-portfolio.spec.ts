/**
 * The owner's Portfolio page on the phone (v0.22.0 phone review L5): the Upstox tab's Allocation
 * and Performance, which had unit tests only. At 360 x 800, and at 320 x 640 with Larger text:
 * no sideways scroll; Allocation's classify sheet is titled with the holding's symbol, whole
 * (M7); Performance's value line carries a figure at each end and never says Real-time (L4).
 * M7.41: the Net worth view is whole at both sizes and its figure moves with a tick.
 * Nothing reaches a server: every answer is a fixture here, the one write (a class saved) is
 * answered here, and every value is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-portfolio.spec.ts
 */
import { expect, type Locator, type Page, test } from '@playwright/test'
import { REPORT as NETWORTH } from '../src/sudarshan/portfolio/networth/fixtures'
import { holding } from '../src/sudarshan/portfolio/upstox/fixtures'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')
test.use({ hasTouch: true, isMobile: true })

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const ok = (data: unknown) => json({ status: 'success', enabled: true, data })

/** What the test in hand caught: requests to other hosts, unanswered requests, writes. */
let caught = { outside: [] as string[], unrouted: [] as string[], writes: [] as string[] }
test.beforeEach(() => {
  caught = { outside: [], unrouted: [], writes: [] }
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
  expect(caught.unrouted, 'a request no fixture answers').toEqual([])
})

const NOW = Date.parse('2026-12-07T10:30:00+05:30')
const READ_AT = NOW - 4_000
// A long symbol: "Class and sector of GOLDBEESNIFTY50ETF" was cut at 360 px.
const FIRST = holding({ symbol: 'GOLDBEESNIFTY50ETF', name: 'A Long Named Exchange Traded Fund' })
const SECOND = holding({
  instrument_key: 'NSE_EQ|INE000B00002',
  symbol: 'SYNTHB',
  name: 'Synthetic B Limited',
  isin: 'INE000B00002',
  qty_u: 5_000_000,
  avg_price_u: 9_000_000,
  last_price_u: 10_000_000,
  close_price_u: 10_000_000,
  pnl_paise: 50_000,
})
const part = (data: unknown) => ({ state: 'ok', read_at: READ_AT, note: null, data })
const closing = (day: number, value: number, cost: number) => ({
  day,
  read_at: READ_AT,
  holdings_value_paise: value,
  holdings_cost_paise: cost,
  positions_pnl_paise: 0,
  not_read: [],
  provisional: false,
  late: false,
})
const figure = { beta: null, correlation: null, excess_pct: null, stat_days: 0, stat_note: null }

const ANSWERS: Record<string, unknown> = {
  '/state': {
    service_version: 'test',
    schema_version: 1,
    now: NOW,
    today: 20261207,
    tabs: [],
    members: [],
    accounts: [],
    jobs: [],
    amfi: { on: false, nav_day: null },
  },
  '/summary': { read_at: READ_AT, entries: [] },
  '/upstox': {
    holdings: part([FIRST, SECOND]),
    positions: part([]),
    funds: { state: 'unavailable', read_at: null, note: 'Funds are not read in this test.', data: null },
  },
  '/networth': NETWORTH,
  '/upstox/allocation': {
    state: 'ok',
    read_at: READ_AT,
    note: null,
    classes: [
      { instrument_key: SECOND.instrument_key, asset_class: 'equity', sector: 'IT' },
      { instrument_key: FIRST.instrument_key, asset_class: null, sector: null },
    ],
    allocation: { class: [], sector: [] },
  },
  '/upstox/performance': {
    state: 'ok',
    note: null,
    from: 20240401,
    read_at: READ_AT,
    data: {
      valuation_day: 20261204,
      first_flow_day: 20251023,
      value_paise: 2_100_000,
      money_in_paise: 1_800_000,
      money_out_paise: 0,
      fee_paise: 0,
      net_put_in_paise: 1_800_000,
      total_gain_paise: 300_000,
      absolute_return_pct: '16.6667',
      xirr: { state: 'shown', pct: '14.2500', from_day: null, words: null },
      twr: { start_day: 20261022, pct: '-1.2500', annualised_pct: null, words: 'TWR since 22 Oct 2026' },
      benchmarks: [
        {
          benchmark: 'nifty50',
          label: 'NIFTY 50',
          value_paise: 1_950_000,
          xirr_pct: '5.0000',
          twr_pct: null,
          flagged: false,
          words: ['Dividends not included'],
          ...figure,
        },
      ],
    },
    uncounted: [],
    uncounted_value_paise: 0,
    words: ['Shares and ETFs only, from Upstox’s trade history since 1 Apr 2024.'],
  },
  '/upstox/history': {
    days: [
      closing(20261204, 2_100_000, 1_800_000),
      closing(20261203, 2_050_000, 1_800_000),
      closing(20261202, 1_900_000, 1_800_000),
    ],
    note: null,
  },
}

/** Set once the page follows a price: sends one message of the market-data socket. */
const feed: { send: ((data: unknown) => void) | null } = { send: null }

async function serve(page: Page) {
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => {
      caught.outside.push(route.request().url())
      return route.abort()
    }
  )
  // Registered first, so every route below wins over it: nothing reaches the server.
  const appServer = /^\/(api|auth|sudarshan|socket\.io|custom-indicators|admin)\//
  await page.route(
    (url) => appServer.test(url.pathname),
    (route) => {
      caught.unrouted.push(`${route.request().method()} ${new URL(route.request().url()).pathname}`)
      return route.fulfill(json({ status: 'error', message: 'Not answered in this test.' }, 404))
    }
  )
  // The app's connection opens and then waits: nothing is pushed in these tests.
  let polls = 0
  await page.route('**/socket.io/**', async (route) => {
    const url = new URL(route.request().url())
    if (route.request().method() === 'POST') return route.fulfill({ body: 'ok' })
    if (!url.searchParams.get('sid'))
      return route.fulfill({
        body: `0${JSON.stringify({ sid: 's1', upgrades: [], pingInterval: 600_000, pingTimeout: 600_000, maxPayload: 1_000_000 })}`,
      })
    if (polls++ === 0) return route.fulfill({ body: '40{"sid":"n1"}' })
  })
  await page.route('**/auth/session-status*', (route) =>
    route.fulfill(
      json({
        status: 'success',
        authenticated: true,
        logged_in: true,
        user: 'owner',
        broker: 'upstox',
        api_key: 'test-key',
        broker_session_expired: false,
        active_sessions: 1,
      })
    )
  )
  await page.route('**/auth/csrf-token', (route) => route.fulfill(json({ csrf_token: 'token' })))
  await page.route('**/auth/app-info', (route) => route.fulfill(json({ status: 'success', version: 'test' })))
  await page.route('**/auth/analyzer-mode', (route) =>
    route.fulfill(json({ status: 'success', data: { analyze_mode: true, mode: 'analyze' } }))
  )
  await page.route('**/sudarshan/risk/state', (route) =>
    route.fulfill(json({ status: 'error', message: 'Not read in this test.' }, 503))
  )
  await page.route('**/api/broker/capabilities', (route) =>
    route.fulfill(json({ status: 'success', data: { broker_type: 'stock', broker_name: 'upstox' } }))
  )
  await page.route('**/api/websocket/apikey', (route) =>
    route.fulfill(json({ status: 'success', api_key: 'test-key' }))
  )
  await page.route('**/api/websocket/config', (route) =>
    route.fulfill(json({ status: 'success', websocket_url: 'ws://proxy.invalid/proxy' }))
  )
  await page.route('**/admin/api/timings', (route) =>
    route.fulfill(
      json({
        status: 'success',
        data: ['NSE', 'BSE', 'NFO', 'BFO'].map((exchange) => ({
          exchange,
          start_offset: 33_300_000,
          end_offset: 55_800_000,
        })),
      })
    )
  )
  await page.route('**/admin/api/holidays*', (route) => route.fulfill(json({ status: 'success', data: [] })))
  await page.route('**/sudarshan/alerts/api/state', (route) =>
    route.fulfill(json({ status: 'success', data: { enabled: true, alerts: [], groups: [] } }))
  )
  await page.route('**/api/v1/**', (route) => route.fulfill(json({ status: 'success', data: [] })))
  await page.route('**/sudarshan/portfolio/api/**', (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname.replace('/sudarshan/portfolio/api', '')
    if (request.method() === 'PUT' && path === '/upstox/classes') {
      caught.writes.push(JSON.stringify(request.postDataJSON()))
      return route.fulfill(ok({ saved: true }))
    }
    if (request.method() === 'GET' && path in ANSWERS) return route.fulfill(ok(ANSWERS[path]))
    caught.unrouted.push(`${request.method()} ${new URL(request.url()).pathname}`)
    return route.fulfill(json({ status: 'error', message: 'Not answered in this test.' }, 404))
  })
  // The market-data socket signs in and sends nothing by itself: figures stay as the book read
  // them until a test sends a tick.
  await page.routeWebSocket(/\/proxy$/, (ws) => {
    ws.onMessage((raw) => {
      const message = JSON.parse(String(raw)) as Record<string, unknown>
      if (message.action === 'authenticate') ws.send(JSON.stringify({ type: 'auth', status: 'success' }))
      if (message.action === 'subscribe') feed.send = (data) => ws.send(JSON.stringify(data))
    })
  })
}

async function open(page: Page, view: 'allocation' | 'performance', larger: boolean) {
  if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
  await page.clock.install({ time: NOW })
  await serve(page)
  await page.goto(`/portfolio?view=${view}`)
  await expect(page.getByRole('tab', { name: 'Allocation' })).toBeVisible()
  await page.addStyleTag({ content: '.tsqd-parent-container { display: none !important; }' })
  if (larger) await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
}

/** No sideways scroll of the page. */
async function noSideways(page: Page) {
  const width = await page.evaluate(() => ({
    scroll: document.documentElement.scrollWidth,
    client: document.documentElement.clientWidth,
  }))
  expect(width.scroll, 'no sideways page scroll').toBeLessThanOrEqual(width.client)
}

/** Text of an element drawn inside its own box: nothing cut on the right or below. */
async function whole(target: Locator) {
  return target.evaluate((el) => {
    const range = document.createRange()
    range.selectNodeContents(el)
    const box = el.getBoundingClientRect()
    return [...range.getClientRects()].filter(
      (each) => each.right > box.right + 1 || each.bottom > box.bottom + 2
    ).length
  })
}

for (const screen of [
  { label: '360 x 800', viewport: { width: 360, height: 800 }, larger: false },
  { label: '320 x 640 with Larger text', viewport: { width: 320, height: 640 }, larger: true },
]) {
  test.describe(`the owner's Portfolio page at ${screen.label} (v0.22.0 L5)`, () => {
    test.use({ viewport: screen.viewport })

    test('Allocation: each holding with its class, and a classify sheet titled with the holding', async ({
      page,
    }, info) => {
      await open(page, 'allocation', screen.larger)
      const each = page.getByRole('region', { name: 'Class and sector of each holding' })
      await expect(each.getByRole('button', { name: /^GOLDBEESNIFTY50ETF/ })).toContainText('Not classified')
      await expect(each.getByRole('button', { name: /^SYNTHB/ })).toContainText('Equity · IT')
      await noSideways(page)
      for (const row of await each.getByRole('button').all()) {
        const box = (await row.boundingBox()) as DOMRect
        expect(box.height, 'a holding row is a 48 dp target').toBeGreaterThanOrEqual(47.5)
      }
      await each.getByRole('button', { name: /^GOLDBEESNIFTY50ETF/ }).tap()
      const sheet = page.getByRole('dialog', { name: 'GOLDBEESNIFTY50ETF' })
      await expect(sheet).toBeVisible()
      await page.clock.runFor(600)
      await expect(page.locator('[data-settling]')).toHaveCount(0)
      const title = sheet.getByRole('heading', { name: 'GOLDBEESNIFTY50ETF' })
      expect(await whole(title), 'parts of the symbol cut by the title').toBe(0)
      expect(
        await title.evaluate((el) => getComputedStyle(el).whiteSpace),
        'the title may take a second line'
      ).not.toBe('nowrap')
      await expect(sheet).toContainText('Class and sector')
      await page.screenshot({ path: info.outputPath('classify.png') })
      await noSideways(page)
      // The sheet asks for a class before it saves: nothing is written by opening it.
      await sheet.getByRole('button', { name: 'Save' }).tap()
      await expect(sheet.getByRole('alert')).toContainText('Pick a class from the list.')
      expect(caught.writes).toEqual([])
    })

    test('Performance: the return, and the value line with a figure at each end, never Real-time', async ({
      page,
    }, info) => {
      await open(page, 'performance', screen.larger)
      await expect(page.getByRole('region', { name: 'Return' })).toBeVisible()
      const line = page.getByRole('region', { name: 'Value at each close' })
      await expect(line.getByRole('img', { name: /Value of your holdings/ })).toBeVisible()
      await expect(line).toContainText('Closing records, not real-time. Last: 4 Dec 2026.')
      const ends = line.locator('[data-value-ends]')
      await expect(ends).toContainText('Value at the close of 2 Dec 2026')
      await expect(ends).toContainText('₹19,000.00')
      await expect(ends).toContainText('Value at the close of 4 Dec 2026')
      await expect(ends).toContainText('₹21,000.00')
      for (const figure of await ends.locator('dd').all())
        expect(await whole(figure), 'a figure cut by its box').toBe(0)
      await expect(line.getByText('Real-time', { exact: true })).toHaveCount(0)
      await page.screenshot({ path: info.outputPath('performance.png'), fullPage: true })
      await noSideways(page)
      expect(caught.writes).toEqual([])
    })
  })
}

// ---- M7.41: the household's net worth ------------------------------------------------------------
for (const size of [
  { width: 360, height: 800, larger: false },
  { width: 320, height: 640, larger: true },
]) {
  test.describe(`net worth at ${size.width} x ${size.height}${size.larger ? ', Larger text' : ''}`, () => {
    test.use({ viewport: { width: size.width, height: size.height } })

    test('is whole on the phone, and moves with a tick', async ({ page }) => {
      feed.send = null
      if (size.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await page.clock.install({ time: NOW })
      await serve(page)
      await page.goto('/portfolio')
      await page.getByRole('tab', { name: 'Net worth' }).click()
      await page.addStyleTag({ content: '.tsqd-parent-container { display: none !important; }' })
      const top = page.getByRole('region', { name: 'Net worth' })
      await expect(top).toContainText('₹21,49,500.00')
      await noSideways(page)
      for (const name of ['Net worth', 'By kind', 'By member', 'Over time', 'Parts', 'Not counted']) {
        const card = page.getByRole('region', { name })
        expect(await whole(card), `${name}: nothing cut`).toBe(0)
      }
      const small = await page
        .locator('main button:visible, main select:visible, main a:visible')
        .evaluateAll((all) =>
          all.filter((el) => el.getBoundingClientRect().height < 47.5).map((el) => el.textContent)
        )
      expect(small, 'targets under 48 dp').toEqual([])
      if (process.env.SD_SHOTS)
        await page.screenshot({ path: `${process.env.SD_SHOTS}/networth-${size.width}.png`, fullPage: true })

      // 10 shares from 3,500 to 3,600: a thousand rupees more, with no read in between.
      await expect.poll(() => feed.send !== null).toBe(true)
      feed.send?.({
        type: 'market_data',
        symbol: 'SYNTHA',
        exchange: 'NSE',
        mode: 1,
        data: { ltp: 3600, timestamp: NOW + 1_000 },
      })
      await page.clock.runFor(1_500)
      await expect(top).toContainText('₹21,50,500.00')
      await expect(page.getByRole('region', { name: 'Parts' })).toContainText('Shares at prices of 10:30:')
    })
  })
}
