/**
 * The server watch on a position's sheet (M5.20), in a real browser at 360 x 800, and at
 * 320 x 640 with Larger text: the panel, its form and its question whole and on screen, every
 * control a 48 dp target, what will happen written out before it is asked, and three quick taps
 * that send one request. With the setting off nothing of it is on the page and nothing is asked.
 *
 * Nothing reaches a server: every answer is a fixture here, and an order address fails the test.
 * Every value is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-bracket.spec.ts
 */
import { expect, type Locator, type Page, type Route, test } from '@playwright/test'
import { notHere, watchUnrouted } from './sd-routes'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

/** 10:00 on Monday 7 December 2026 in India: a market open. */
const NOW = Date.UTC(2026, 11, 7, 4, 30, 0)
const CALL = 'NIFTY10DEC2625900CE'
const POSITION = {
  symbol: CALL,
  exchange: 'NFO',
  product: 'MIS',
  quantity: 65,
  average_price: 110,
  ltp: 118,
  pnl: 520,
  pnlpercent: 7.27,
  day_buy_quantity: 65,
  day_sell_quantity: 0,
}
const WATCH = {
  id: 7,
  version: 3,
  book: 'live',
  exchange: 'NFO',
  symbol: CALL,
  product: 'MIS',
  side: 'long',
  quantity: 65,
  tick: 0.05,
  average: 110,
  average_now: 110,
  stop: 90,
  target: 140,
  trail: { gap_value: 10, gap_unit: 'points', start_value: 5, start_unit: 'points', gap: 10, start: 5 },
  stop_now: 108,
  best: 118,
  trailing: true,
  starts_at: 115,
  state: 'watching',
  note: null,
  ended: null,
  happened: [{ at_ms: NOW - 60_000, text: 'The trail started: the stop is now ₹108.00.' }],
  status: { code: 'watching', ok: true, text: 'The server is watching.', do: '' },
}
const FAULT = {
  code: 'feed_down',
  ok: false,
  text: 'The server is not watching: the price feed is not connected since 09:58.',
  do: 'It connects again by itself. Until then set a stop order at Upstox (Stop on the position), or close the position from the Upstox app if you need to.',
}

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const ok = (data: unknown) => json({ status: 'success', data })
const routes = watchUnrouted()
const LEFT_UNANSWERED = [
  '/admin/api/holidays',
  '/admin/api/timings',
  '/sudarshan/journal/api/charges/estimate',
  '/sudarshan/risk/state',
  '/sudarshan/session/instrument',
]
const ORDER = /(placeorder|placesmartorder|closeposition|close_position|close_all_positions|modify_order|cancel_order)$/

let caught = { outside: [] as string[], orders: [] as string[], asked: [] as string[], sent: [] as unknown[] }
let watches: unknown[] = []
/** The GTT book: the panel names one that would close the position (v0.28.0). */
let gtts: unknown[] = []
test.beforeEach(() => {
  gtts = []
  caught = { outside: [], orders: [], asked: [], sent: [] }
  watches = []
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
  expect(caught.orders, 'an order call: the page sends none').toEqual([])
})

async function serve(page: Page, stage: string | undefined) {
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => {
      caught.outside.push(route.request().url())
      return route.abort()
    }
  )
  await routes.catchUnrouted(page)
  for (const path of LEFT_UNANSWERED)
    await page.route(`**${path}*`, (route) => route.fulfill(notHere()))
  await page.route(
    (url) => ORDER.test(url.pathname),
    (route) => {
      caught.orders.push(new URL(route.request().url()).pathname)
      return route.fulfill(json({ status: 'error', message: 'This is a test.' }, 400))
    }
  )
  await page.clock.install({ time: NOW })
  await page.route('**/socket.io/**', (route) => route.abort())
  const facts = {
    authenticated: true,
    logged_in: true,
    user: 'owner',
    broker: 'upstox',
    api_key: 'test-key',
    broker_session_expired: false,
    active_sessions: 1,
    ...(stage ? { server_watch: stage } : {}),
  }
  const answers: Record<string, unknown> = {
    '/auth/session-status': { status: 'success', ...facts },
    '/auth/csrf-token': { csrf_token: 'token' },
    '/auth/app-info': { status: 'success', version: 'test' },
    '/auth/analyzer-mode': { status: 'success', data: { analyze_mode: false, mode: 'live' } },
    '/api/broker/capabilities': {
      status: 'success',
      data: { broker_type: 'stock', broker_name: 'upstox' },
    },
    '/api/websocket/apikey': { status: 'success', api_key: 'test-key' },
    '/api/websocket/config': { status: 'success', websocket_url: 'ws://proxy.invalid/proxy' },
  }
  for (const [path, body] of Object.entries(answers))
    await page.route(`**${path}*`, (route) => route.fulfill(json(body)))
  await page.route('**/api/v1/**', (route) => {
    const path = new URL(route.request().url()).pathname.replace('/api/v1/', '')
    const quote = { ltp: 118, prev_close: 112 }
    const books: Record<string, unknown> = {
      positionbook: [POSITION],
      orderbook: { orders: [], statistics: {} },
      gttorderbook: gtts,
      symbol: { name: 'NIFTY', lotsize: 65, tick_size: 0.05 },
      quotes: quote,
      funds: [],
      margin: [],
      'market/holidays': [],
    }
    if (path === 'multiquotes')
      return route.fulfill(
        json({ status: 'success', results: [{ symbol: CALL, exchange: 'NFO', data: quote }] })
      )
    return path in books ? route.fulfill(ok(books[path])) : routes.refuse(route)
  })
  await page.route('**/sudarshan/bracket/api/**', (route: Route) => {
    const request = route.request()
    caught.asked.push(`${request.method()} ${new URL(request.url()).pathname}`)
    const answer = (data: unknown) => json({ status: 'success', enabled: true, data })
    if (request.method() === 'GET')
      return route.fulfill(answer({ stage, watches, ended: [], max: 40 }))
    caught.sent.push(request.postDataJSON())
    watches = [{ ...WATCH, trailing: false, stop_now: 90 }]
    return route.fulfill(answer(watches[0]))
  })
  await page.routeWebSocket(/\/proxy$/, () => {})
}

type Box = { x: number; y: number; width: number; height: number }
const card = (page: Page) => page.locator(`li[data-position="NFO:${CALL}:MIS"] button`)
const sheet = (page: Page) => page.getByRole('dialog', { name: /NIFTY 25,900 CE/ })
const panel = (page: Page) => sheet(page).getByRole('region', { name: 'Server watch' })
const form = (page: Page) => page.getByRole('dialog', { name: 'Server watch', exact: true })
const question = (page: Page) => page.getByRole('dialog', { name: 'Start the server watch?' })

async function open(page: Page, larger: boolean, stage: string | undefined = 'on') {
  if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
  await serve(page, stage)
  await page.goto('/positions')
  await expect(card(page)).toBeVisible()
  await card(page).tap()
  await expect(sheet(page)).toBeVisible()
  await page.clock.runFor(600) // the sheet takes no tap for its first half second
}

/** Every control whole inside its box, each a 48 dp target, and nothing wider than the screen. */
async function fits(page: Page, inside: Locator, width: number) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width)
  const edge = (await inside.boundingBox()) as Box
  for (const control of await inside.locator('button, input:not([type=checkbox]), summary').all()) {
    await control.scrollIntoViewIfNeeded()
    const box = (await control.boundingBox()) as Box
    const name = (await control.textContent()) || (await control.getAttribute('id')) || ''
    expect(box.height, name).toBeGreaterThanOrEqual(48)
    expect(box.x, name).toBeGreaterThanOrEqual(edge.x - 0.5)
    expect(box.x + box.width, name).toBeLessThanOrEqual(edge.x + edge.width + 0.5)
    const cut = await control.evaluate((el) => el.scrollWidth - el.clientWidth)
    expect(cut, `${name} is cut`).toBeLessThanOrEqual(1)
  }
}

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`The server watch on a position, ${screen.name} (M5.20)`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      hasTouch: true,
      isMobile: true,
    })

    test('switched off, nothing of it is on the page and nothing is asked', async ({ page }) => {
      await open(page, screen.larger, '')
      await page.clock.runFor(12_000)
      await expect(page.getByText(/server watch/i)).toHaveCount(0)
      expect(caught.asked).toEqual([])
    })

    test('set: the form whole, what will happen written out, three taps send one', async ({
      page,
    }) => {
      await open(page, screen.larger)
      const set = panel(page).getByRole('button', { name: 'Set stop, target or trail' })
      await expect(set).toBeEnabled()
      await fits(page, panel(page), screen.width)
      await set.tap()
      await expect(form(page)).toBeVisible()
      await page.clock.runFor(600)
      await form(page).getByLabel('Stop at').fill('90')
      await form(page).getByLabel('Target at').fill('140')
      await form(page).getByLabel('Trail the stop behind the best price').check()
      await form(page).getByLabel('How far behind', { exact: true }).fill('10')
      await form(page).getByLabel('From a profit of', { exact: true }).fill('5')
      const lines = form(page).getByRole('list', { name: 'What the server will do' })
      await expect(lines.getByRole('listitem')).toHaveText([
        'Sells all 65 at market if the price falls to ₹90.00.',
        'The stop follows ₹10.00 behind the best price from now: first at ₹108.00.',
        'Sells all 65 at market if the price rises to ₹140.00.',
      ])
      await fits(page, form(page), screen.width)
      await page.screenshot({ path: `test-results/sd-bracket-form-${screen.width}.png` })
      await form(page).getByRole('button', { name: 'Start watching' }).tap()
      await expect(question(page)).toBeVisible()
      await page.clock.runFor(600)
      await fits(page, question(page), screen.width)
      const yes = question(page).getByRole('button', { name: 'Start', exact: true })
      const at = (await yes.boundingBox()) as Box
      for (let tap = 0; tap < 3; tap++)
        await page.touchscreen.tap(at.x + at.width / 2, at.y + at.height / 2)
      await expect(form(page)).toHaveCount(0)
      expect(caught.sent).toEqual([
        {
          book: 'live',
          exchange: 'NFO',
          symbol: CALL,
          product: 'MIS',
          stop: 90,
          target: 140,
          trail: { gap_value: 10, gap_unit: 'points', start_value: 5, start_unit: 'points' },
        },
      ])
      await expect(panel(page)).toContainText('The server is watching.')
    })

    test('watched: the levels in force, and a server that is not watching says so', async ({
      page,
    }) => {
      watches = [WATCH]
      await open(page, screen.larger)
      await expect(panel(page).getByRole('status')).toHaveText('The server is watching.')
      await expect(panel(page)).toContainText('Trailing stop')
      await panel(page).getByText('What happened').tap()
      await fits(page, panel(page), screen.width)
      await panel(page).scrollIntoViewIfNeeded()
      await page.screenshot({ path: `test-results/sd-bracket-watched-${screen.width}.png` })
      watches = [{ ...WATCH, status: FAULT }]
      await page.clock.runFor(3_500)
      await expect(panel(page).getByRole('status')).toContainText('set a stop order at Upstox')
      await expect(page.getByText('The server is watching.')).toHaveCount(0)
      await fits(page, panel(page), screen.width)
      await page.screenshot({ path: `test-results/sd-bracket-fault-${screen.width}.png` })
    })

    test('a GTT of his that waits at Upstox is named, and what the server does with it', async ({
      page,
    }) => {
      watches = [WATCH]
      const leg = { action: 'SELL', quantity: 65, price: 88, pricetype: 'LIMIT', product: 'MIS' }
      const gtt = { trigger_type: 'single', status: 'active', symbol: CALL, exchange: 'NFO' }
      gtts = [
        { ...gtt, trigger_id: 'GTT-1', trigger_prices: [88], last_price: 0, legs: [leg] },
        {
          ...gtt,
          trigger_id: 'GTT-2',
          trigger_prices: [84.5],
          last_price: 0,
          legs: [{ ...leg, quantity: 130 }],
        },
      ]
      await open(page, screen.larger)
      const his = panel(page).getByText(/Your GTT to sell 65 at ₹88.00 also waits at Upstox/)
      await expect(his).toContainText('the server cancels your GTT and then closes the position')
      await expect(panel(page)).toContainText(
        'Your GTT to sell 130 at ₹84.50 is for more than you hold, so the server does not cancel it.'
      )
      await fits(page, panel(page), screen.width)
      await his.scrollIntoViewIfNeeded()
      await page.screenshot({ path: `test-results/sd-bracket-gtt-${screen.width}.png` })
    })
  })
}
