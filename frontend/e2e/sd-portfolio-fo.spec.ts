/**
 * Futures and options in the owner's own tab, and the Risk view with the Upstox account in it
 * (v0.26.0, M7.20 and M7.32), on a phone at 360 x 800 and at 320 x 640 with Larger text, in a real
 * browser. Nothing reaches a server: every answer is a fixture here and every value is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-portfolio-fo.spec.ts
 *
 * Each screen asserts: no sideways scroll; every button of the card and its sheets at least 48 dp
 * high; what is not known is words, never a zero; the expired contract asks for its settlement and
 * opens the sheet on nothing filled in; and axe finds no contrast problem on the page.
 */
import AxeBuilder from '@axe-core/playwright'
import { expect, type Locator, type Page, test } from '@playwright/test'
import { row, view } from '../src/sudarshan/portfolio/tab/fixtures'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')
test.use({ hasTouch: true, isMobile: true })

const NOW = Date.parse('2026-12-22T10:30:00+05:30')
const READ_AT = NOW - 4_000
const P = 10_000
const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const ok = (data: unknown) => json({ status: 'success', enabled: true, data })

let caught = { outside: [] as string[], unrouted: [] as string[] }
test.beforeEach(() => {
  caught = { outside: [], unrouted: [] }
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
  expect(caught.unrouted, 'a request no fixture answers').toEqual([])
})

const tabOf = (id: number, name: string, more: object = {}) => ({
  id,
  name,
  name_alt: null,
  kind: 'stocks',
  icon: 'chart',
  colour: 'brand',
  position: id,
  pinned: false,
  archived: false,
  system: false,
  manual_old_days: 30,
  version: 1,
  ...more,
})
const contract = (id: number, name: string, more: object) => ({
  id,
  exchange: 'NFO',
  underlying: 'NIFTY',
  expiry: 20261229,
  strike_u: 24000 * P,
  option_type: 'CE',
  symbol: `X${id}`,
  name,
  lot_size: 65,
  listed: true,
  settle_price_u: null,
  settled_at: null,
  version: 1,
  ...more,
})
const price = (priceU: number | null) => ({
  price_u: priceU,
  prev_close_u: null,
  day: priceU === null ? null : 20261222,
  at: priceU === null ? null : READ_AT,
  source: priceU === null ? null : 'feed',
  basis: priceU === null ? null : 'last',
  late: false,
})
const position = (contractId: number, more: object) => ({
  contract_id: contractId,
  account_id: 4,
  side: 'long',
  qty_u: 65_000_000,
  lots: 1,
  opened_paise: 780_000,
  avg_price_u: 120 * P,
  since: 20261215,
  state: 'open',
  price: price(1_355_000),
  fresh: { state: 'fresh', words: null },
  pnl_paise: 100_750,
  suggested_u: null,
  ...more,
})
const trade = (id: number, contractId: number, more: object = {}) => ({
  id,
  contract_id: contractId,
  account_id: 4,
  side: 'BUY',
  trade_date: 20261215,
  lots: 1,
  qty_u: 65_000_000,
  price_u: 120 * P,
  amount_paise: 780_000,
  charges_paise: 4_000,
  note: null,
  version: 1,
  ...more,
})
const FO = {
  tab_id: 2,
  today: 20261222,
  read_at: READ_AT,
  contracts: [
    contract(1, 'NIFTY 15 Dec 2026 23,500 PE', { listed: false, expiry: 20261215 }),
    contract(2, 'NIFTY 29 Dec 2026 24,000 CE', {}),
    contract(3, 'BAJAJ-AUTO 29 Dec 2026 11,250.50 PE', { underlying: 'BAJAJ-AUTO', lot_size: 75 }),
    contract(4, 'RELIANCE 24 Nov 2026 FUT', { listed: false, settle_price_u: 1520 * P }),
  ],
  positions: [
    position(1, { state: 'to_settle', pnl_paise: null, suggested_u: 123_500, side: 'short' }),
    position(2, {}),
    position(3, {
      side: 'short',
      lots: 2,
      qty_u: 150_000_000,
      price: price(null),
      fresh: { state: 'old', words: 'No price yet' },
      pnl_paise: null,
    }),
  ],
  closed: [
    { contract_id: 4, account_id: 4, pnl_paise: -1_25_00_000, qty_u: 500_000_000, last_day: 20261124 },
  ],
  entries: [trade(3, 3, { side: 'SELL', lots: 2, note: 'hedge' }), trade(2, 2), trade(1, 1)],
  pnl_paise: 100_750,
  unpriced: 1,
  to_settle: 1,
  booked_paise: -1_25_00_000,
  charges_paise: 12_050,
}
const stat = (value: string | null, note: string | null = null) => ({ value, note })
const bar = (label: string, weight: string, over = false) => ({
  label,
  weight_pct: weight,
  over_limit: over,
})
const RISK = {
  tab_id: null,
  as_of_day: 20261221,
  basis: 'On closing values up to 21 Dec 2026.',
  words: [],
  upstox: {
    from_day: 20261116,
    as_of_day: 20261221,
    words: [
      'Your Upstox shares are those of its closing record of 21 Dec 2026; what you buy or sell after it shows from the next record.',
      'In the fall and the swings your Upstox shares count from 16 Nov 2026, the first day with a complete closing record.',
      'Alpha Industries and Beta Bank are in your own tabs and at Upstox: each is counted once, with the larger of the two quantities.',
    ],
  },
  risk: {
    days: 248,
    drawdown: {
      pct: '12.3456',
      peak_day: 20260812,
      trough_day: 20260903,
      recovered_day: null,
      note: null,
    },
    volatility: stat('18.2500'),
    sharpe: stat('0.4210'),
    sortino: stat(null, 'Not yet: needs a year of daily history.'),
    calmar: stat('1.0500'),
    concentration: {
      holdings: [bar('Alpha Industries', '41.2000', true), bar('Beta Bank', '9.5000')],
      sectors: [bar('Banks', '36.0000', true)],
      untagged_pct: '4.0000',
      flags: ['Alpha Industries is 41.20% of what is held here, above your 15% limit.'],
    },
    overlap: [],
    emergency: {
      months: '4.5000',
      target_months: 6,
      note: 'Covers 4.50 months of your expenses; your target is 6.',
    },
  },
}

const ANSWERS: Record<string, unknown> = {
  '/state': {
    service_version: 'test',
    schema_version: 7,
    now: NOW,
    today: 20261222,
    tabs: [
      tabOf(1, 'Upstox', { kind: 'upstox', system: true, icon: 'landmark', position: 0 }),
      tabOf(2, 'Long term'),
    ],
    members: [{ id: 1, name: 'Account owner', relation: null, version: 1 }],
    accounts: [
      { id: 3, member_id: 1, name: 'Upstox', kind: 'upstox', broker: null, note: null, system: true, version: 1 },
      { id: 4, member_id: 1, name: 'Demat', kind: 'demat', broker: null, note: null, system: false, version: 1 },
    ],
    jobs: [],
    amfi: { on: false, nav_day: null },
    switches: { tax: true, insights: true, goals: false },
  },
  '/summary': { read_at: READ_AT, entries: [] },
  '/tabs/2': view([row(1, 'Alpha Industries', { at: READ_AT, day: 20261222 })], {
    today: 20261222,
    read_at: READ_AT,
  }),
  '/tabs/2/fo': FO,
  '/risk': RISK,
}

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
  const answers: Record<string, unknown> = {
    '**/auth/session-status*': {
      status: 'success',
      authenticated: true,
      logged_in: true,
      user: 'owner',
      broker: 'upstox',
      api_key: 'test-key',
      broker_session_expired: false,
      active_sessions: 1,
    },
    '**/auth/csrf-token': { csrf_token: 'token' },
    '**/auth/app-info': { status: 'success', version: 'test' },
    '**/auth/analyzer-mode': { status: 'success', data: { analyze_mode: true, mode: 'analyze' } },
    '**/api/broker/capabilities': {
      status: 'success',
      data: { broker_type: 'stock', broker_name: 'upstox' },
    },
    '**/api/websocket/apikey': { status: 'success', api_key: 'test-key' },
    '**/api/websocket/config': { status: 'success', websocket_url: 'ws://proxy.invalid/proxy' },
    '**/admin/api/timings': {
      status: 'success',
      data: ['NSE', 'BSE', 'NFO', 'BFO'].map((exchange) => ({
        exchange,
        start_offset: 33_300_000,
        end_offset: 55_800_000,
      })),
    },
    '**/admin/api/holidays*': { status: 'success', data: [] },
    '**/sudarshan/alerts/api/state': {
      status: 'success',
      data: { enabled: true, alerts: [], groups: [] },
    },
    '**/api/v1/**': { status: 'success', data: [] },
  }
  for (const [path, body] of Object.entries(answers))
    await page.route(path, (route) => route.fulfill(json(body)))
  await page.route('**/sudarshan/risk/state', (route) =>
    route.fulfill(json({ status: 'error', message: 'Not read in this test.' }, 503))
  )
  await page.route('**/sudarshan/portfolio/api/**', (route) => {
    const path = new URL(route.request().url()).pathname.replace('/sudarshan/portfolio/api', '')
    if (route.request().method() === 'GET' && path in ANSWERS)
      return route.fulfill(ok(ANSWERS[path]))
    caught.unrouted.push(`${route.request().method()} ${path}`)
    return route.fulfill(json({ status: 'error', message: 'Not answered in this test.' }, 404))
  })
  await page.routeWebSocket(/\/proxy$/, (ws) => {
    ws.onMessage((raw) => {
      const message = JSON.parse(String(raw)) as Record<string, unknown>
      if (message.action === 'authenticate')
        ws.send(JSON.stringify({ type: 'auth', status: 'success' }))
    })
  })
}

async function open(page: Page, address: string, larger: boolean) {
  if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
  await page.clock.install({ time: NOW })
  await serve(page)
  await page.goto(address)
  await page.addStyleTag({ content: '.tsqd-parent-container { display: none !important; }' })
}

async function noSideways(page: Page) {
  const width = await page.evaluate(() => ({
    scroll: document.documentElement.scrollWidth,
    client: document.documentElement.clientWidth,
  }))
  expect(width.scroll, 'no sideways page scroll').toBeLessThanOrEqual(width.client)
}

async function targets(area: Locator) {
  for (const button of await area.getByRole('button').all()) {
    const box = await button.boundingBox()
    const name = (await button.getAttribute('aria-label')) ?? (await button.textContent())
    expect(box?.height ?? 0, `the height of ${name}`).toBeGreaterThanOrEqual(47.5)
  }
}

for (const screen of [
  { label: '360 x 800', viewport: { width: 360, height: 800 }, larger: false },
  { label: '320 x 640 with Larger text', viewport: { width: 320, height: 640 }, larger: true },
]) {
  test.describe(`the owner's Portfolio page at ${screen.label} (v0.26.0)`, () => {
    test.use({ viewport: screen.viewport })

    test('F&O: open, waiting for its settlement and closed, and never a zero for the unknown', async ({
      page,
    }, info) => {
      await open(page, '/portfolio?tab=2', screen.larger)
      const card = page.getByRole('region', { name: 'Futures and options' })
      await expect(card).toBeVisible()
      await expect(card.getByText('Long · 1 lot of 65')).toBeVisible()
      await expect(card.getByText('1 open position has no price yet and is not in that figure.')).toBeVisible()
      await expect(card.getByText('Not known yet')).toHaveCount(1)
      await expect(card.getByText('Real-time')).toHaveCount(0) // no tick has come
      await card.getByRole('button', { name: 'Closed contracts (1)' }).tap()
      await card.getByRole('button', { name: 'Trades (3)' }).tap()
      await targets(card)
      await noSideways(page)
      await card.scrollIntoViewIfNeeded()
      await card.screenshot({ path: info.outputPath('fo-card.png') })
      const axe = await new AxeBuilder({ page }).withRules(['color-contrast']).analyze()
      expect(axe.violations).toEqual([])

      await card.getByRole('button', { name: 'Enter the settlement' }).tap()
      const settle = page.getByRole('dialog', { name: 'Enter the settlement' })
      await expect(settle).toBeVisible()
      await page.clock.runFor(600)
      await expect(settle.getByLabel(/Settlement price/)).toHaveValue('')
      await expect(settle.getByRole('button', { name: 'Confirm' })).toBeDisabled()
      await targets(settle)
      await page.screenshot({ path: info.outputPath('fo-settle.png') })
      await noSideways(page)
    })

    test('F&O: a trade is entered on a sheet that says no order is placed', async ({
      page,
    }, info) => {
      await open(page, '/portfolio?tab=2', screen.larger)
      const card = page.getByRole('region', { name: 'Futures and options' })
      await card.getByRole('button', { name: 'Add an F&O trade' }).tap()
      const sheet = page.getByRole('dialog', { name: 'Add an F&O trade' })
      await expect(sheet).toContainText('No order is placed.')
      await page.clock.runFor(600)
      await targets(sheet)
      await page.screenshot({ path: info.outputPath('fo-add.png') })
      await sheet.getByRole('button', { name: 'Save' }).scrollIntoViewIfNeeded()
      await page.screenshot({ path: info.outputPath('fo-add-end.png') })
      await noSideways(page)
    })

    test('Risk: says since when the Upstox shares count and which are counted once', async ({
      page,
    }, info) => {
      await open(page, '/portfolio?view=risk', screen.larger)
      const said = page.getByRole('note', { name: 'Your Upstox shares' })
      await expect(said).toContainText('count from 16 Nov 2026')
      await expect(said).toContainText('each is counted once')
      await expect(page.getByRole('combobox', { name: 'Tab' })).toContainText('All together, Upstox included')
      await page.screenshot({ path: info.outputPath('risk.png'), fullPage: true })
      await noSideways(page)
    })
  })
}
