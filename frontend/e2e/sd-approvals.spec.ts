/**
 * The Action Center on a phone (M6.9, D22, v0.28.0), at 360 x 800, at 320 x 640, and there with
 * Larger text: what an order that waits says of itself, an approval that names the mode on the page
 * and is refused when the app is in the other one, and an approved order that was not placed. And a
 * list that could not be read, here and on the scalping terminal, is said, never drawn as none
 * (M1.11). And the terminal's stops while Semi-Auto is on (v0.29.0): that the close of one waits, said
 * beside them and where one is set, and at once when one has started to wait.
 *
 * Nothing reaches a server: every answer is a fixture here. Every value is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-approvals.spec.ts
 */
import { expect, type Page, type Route, test } from '@playwright/test'
import { notHere, watchUnrouted } from './sd-routes'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

/** 10:00 on Monday 7 December 2026 in India: a market open. */
const NOW = Date.UTC(2026, 11, 7, 4, 30, 0)
const CALL = 'NIFTY10DEC2625900CE'
const PUT = 'NIFTY10DEC2625800PE'

const row = (more: Record<string, unknown>) => ({
  id: 7,
  strategy: 'Scalping',
  api_type: 'placeorder',
  symbol: CALL,
  exchange: 'NFO',
  action: 'SELL',
  quantity: 65,
  price: '0',
  price_type: 'MARKET',
  product_type: 'MIS',
  status: 'pending',
  created_at_ist: '2026-12-07 09:58:00 IST',
  raw_order_data: {},
  broker_order_id: null,
  broker_status: null,
  approved_age_seconds: null,
  ...more,
})
const CLOSE = row({ placed_in: 'Analyze mode', closes: true })
const ALERT = row({ id: 8, strategy: 'TradingView', symbol: PUT, action: 'BUY' })
/** v0.29.0: a stop, a Protect, and an order nobody could compare with what is held. */
const STOP = row({
  id: 9,
  strategy: 'Positions',
  price_type: 'SL-M',
  product_type: 'NRML',
  quantity: 130,
  placed_in: 'Live',
  closes: true,
})
const PROTECT = row({
  id: 10,
  strategy: 'Protect',
  api_type: 'placegttorder',
  symbol: 'RELIANCE',
  exchange: 'NSE',
  quantity: 40,
  price: '1240',
  price_type: 'LIMIT',
  product_type: 'CNC',
  placed_in: 'Live',
  closes: true,
})
const NOT_COMPARED = row({ id: 11, strategy: 'Watchlist', symbol: PUT, placed_in: 'Live', not_compared: true })
const APPROVED = { status: 'approved', approved_age_seconds: 600 }

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const routes = watchUnrouted()
let rows: Array<Record<string, unknown>> = []
let sent: Array<{ path: string; body: unknown }> = []
let says: { status: number; body: Record<string, unknown> }
const outside: string[] = []

test.beforeEach(() => {
  rows = [CLOSE, ALERT]
  sent = []
  outside.length = 0
  says = { status: 200, body: { status: 'success', message: 'Order approved' } }
})
test.afterEach(() => expect(outside, 'a request to another host').toEqual([]))

async function serve(page: Page) {
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => {
      outside.push(route.request().url())
      return route.abort()
    }
  )
  await routes.catchUnrouted(page)
  for (const path of ['/admin/api/holidays', '/admin/api/timings', '/sudarshan/risk/state'])
    await page.route(`**${path}*`, (route) => route.fulfill(notHere()))
  await page.clock.install({ time: NOW })
  await page.route('**/socket.io/**', (route) => route.abort())
  const answers: Record<string, unknown> = {
    '/auth/session-status': {
      status: 'success',
      authenticated: true,
      logged_in: true,
      user: 'owner',
      broker: 'upstox',
      api_key: 'test-key',
      broker_session_expired: false,
      active_sessions: 1,
    },
    '/auth/csrf-token': { csrf_token: 'token' },
    '/auth/app-info': { status: 'success', version: 'test' },
    '/auth/analyzer-mode': { status: 'success', data: { analyze_mode: true, mode: 'analyze' } },
    '/api/broker/capabilities': {
      status: 'success',
      data: { broker_type: 'stock', broker_name: 'upstox' },
    },
    '/api/websocket/apikey': { status: 'success', api_key: 'test-key' },
    '/api/websocket/config': { status: 'success', websocket_url: 'ws://proxy.invalid/proxy' },
  }
  for (const [path, body] of Object.entries(answers))
    await page.route(`**${path}*`, (route) => route.fulfill(json(body)))
  await page.route('**/action-center/api/data*', (route) => {
    const asked = new URL(route.request().url()).searchParams.get('status')
    const shown = rows.filter((each) => asked === 'all' || each.status === (asked ?? 'pending'))
    const statistics = {
      total_pending: rows.filter((each) => each.status === 'pending').length,
      total_approved: rows.filter((each) => each.status === 'approved').length,
      total_rejected: 0,
      total_buy_orders: 1,
      total_sell_orders: 1,
    }
    return route.fulfill(json({ status: 'success', data: { orders: shown, statistics } }))
  })
  await page.route(/\/action-center\/approve/, (route) => {
    const { pathname } = new URL(route.request().url())
    sent.push({ path: pathname, body: route.request().postDataJSON() })
    return route.fulfill(json(says.body, says.status))
  })
  await page.routeWebSocket(/\/proxy$/, () => {})
}

/** The app's server events, played over Socket.IO's own polling: call it to send the page one. */
async function serverEvents(page: Page) {
  let joined = false
  let asked: Route | null = null
  const due: string[] = []
  const say = async () => {
    if (!asked || due.length === 0) return
    const [route, body] = [asked, due.shift()]
    asked = null
    await route.fulfill({ contentType: 'text/plain', body })
  }
  await page.route('**/socket.io/**', async (route) => {
    const text = (body: string) => route.fulfill({ contentType: 'text/plain', body })
    if (route.request().method() === 'POST') return text('ok')
    if (!new URL(route.request().url()).searchParams.has('sid')) {
      const times = '"pingInterval":600000,"pingTimeout":600000,"maxPayload":1000000'
      return text(`0{"sid":"s","upgrades":[],${times}}`)
    }
    if (!joined) {
      joined = true
      return text('40{"sid":"c"}')
    }
    asked = route
    return say()
  })
  return (name: string, data: unknown) => {
    due.push(`42${JSON.stringify([name, data])}`)
    return say()
  }
}

/** Nothing wider than the screen, and no text of a row past its edge. */
async function fits(page: Page, width: number) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width)
  for (const cell of await page.locator('tbody td:visible, tbody td span:visible').all()) {
    const box = await cell.boundingBox()
    if (!box) continue
    expect(box.x, await cell.innerText()).toBeGreaterThanOrEqual(0)
    expect(box.x + box.width, await cell.innerText()).toBeLessThanOrEqual(width + 0.5)
  }
  // The column names, hidden from sight below 1280 px, are kept inside the screen too.
  const names = await page
    .locator('thead th')
    .evaluateAll((all) => all.map((th) => th.getBoundingClientRect().right))
  expect(names).toHaveLength(10)
  expect(Math.max(...names)).toBeLessThanOrEqual(width)
}

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640', width: 320, height: 640, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  const file = `${screen.width}${screen.larger ? 'L' : ''}`
  test.describe(`The Action Center, ${screen.name} (M6.9, D22)`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      hasTouch: true,
      isMobile: true,
    })
    const open = async (page: Page) => {
      if (screen.larger)
        await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page)
      await page.goto('/action-center')
      await expect(page.getByText(CALL).first()).toBeVisible()
    }
    const line = (page: Page, symbol: string) => page.locator('tr', { hasText: symbol }).first()

    test('a close that waits says its mode, and that it goes at what is still held', async ({
      page,
    }) => {
      await open(page)
      await expect(line(page, CALL)).toContainText('Placed in Analyze mode.')
      await expect(line(page, CALL)).toContainText('it goes at what you still hold when you approve it')
      await expect(line(page, PUT)).not.toContainText('Placed in')
      await fits(page, screen.width)
      await page.screenshot({ path: `test-results/sd-approvals-waiting-${file}.png` })
    })

    test('a stop, a Protect and an order not compared each say what an approval does', async ({
      page,
    }) => {
      rows = [STOP, PROTECT, NOT_COMPARED]
      await open(page)
      await expect(line(page, CALL)).toContainText(
        'Placed in Live. A close: approved, it waits at its price for no more than you still hold then.'
      )
      await expect(line(page, 'RELIANCE')).toContainText(
        'Approved, it is set for no more than you still hold in Holdings then.'
      )
      await expect(line(page, PUT)).toContainText(
        'Approved, it goes only if it closes what you hold then. If not, nothing goes out and it stays here.'
      )
      await fits(page, screen.width)
      await page.screenshot({ path: `test-results/sd-approvals-says-${file}.png`, fullPage: true })
      const why =
        'Nothing was sent, and this order still waits here. You hold no NIFTY 25800 PE as MIS now, so this would open a sell position. Reject it, or place it again if you mean to open one.'
      says = { status: 424, body: { status: 'error', message: why } }
      await line(page, PUT).getByRole('button', { name: /^Approve/ }).tap()
      await expect(page.getByText(why)).toBeInViewport({ ratio: 1 })
      await expect(line(page, PUT)).toBeVisible() // it waits on
      await page.screenshot({ path: `test-results/sd-approvals-waits-on-${file}.png` })
    })

    test('approved on a page in the other mode it says so, and the page takes the server’s', async ({
      page,
    }) => {
      const message = 'The app was switched to Live meanwhile. Nothing was sent.'
      says = {
        status: 412,
        body: { status: 'error', message, mode_changed: true, platform_mode: 'live' },
      }
      await open(page)
      await line(page, CALL).getByRole('button', { name: /^Approve/ }).tap()
      await expect(page.getByText(message)).toBeVisible()
      expect(sent).toEqual([{ path: '/action-center/approve/7', body: { expected_mode: 'analyze' } }])
      await fits(page, screen.width)
      await page.screenshot({ path: `test-results/sd-approvals-switched-${file}.png` })
      // Every order button rests for a second and a half after such a refusal (namedMode.ts); the
      // next press is made in the mode the page now shows.
      await page.waitForTimeout(1_600)
      says = { status: 200, body: { status: 'success', message: 'Order approved' } }
      await line(page, CALL).getByRole('button', { name: /^Approve/ }).tap()
      await expect.poll(() => sent.at(-1)?.body).toEqual({ expected_mode: 'live' })
    })

    test('a close that sent nothing says why, and is marked in the Approved list', async ({
      page,
    }) => {
      const message =
        'Approved, but nothing was sent. NIFTY 25900 CE is no longer held as MIS.'
      says = { status: 424, body: { status: 'warning', message, error: 'x' } }
      await open(page)
      rows = [
        row({ ...APPROVED, closes: true, placed_in: 'Live', broker_status: 'no_action' }),
        row({ ...APPROVED, id: 8, symbol: PUT, broker_status: 'rejected' }),
      ]
      await line(page, CALL).getByRole('button', { name: /^Approve/ }).tap()
      await expect(page.getByText(message)).toBeVisible()
      await page.screenshot({ path: `test-results/sd-approvals-nothing-${file}.png` })
      await page.getByRole('tab', { name: /Approved/ }).tap()
      await expect(line(page, CALL)).toContainText('Nothing sent')
      await expect(line(page, PUT)).toContainText('Not confirmed')
      await fits(page, screen.width)
      await page.screenshot({ path: `test-results/sd-approvals-approved-${file}.png` })
    })

    test('a list that could not be read is said, and Try again reads it', async ({ page }) => {
      await serve(page)
      let down = true
      await page.route('**/action-center/api/data*', (route) =>
        down ? route.fulfill({ status: 502, contentType: 'text/html', body: '<h1>502</h1>' }) : route.fallback()
      )
      if (screen.larger)
        await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await page.goto('/action-center')
      await expect(page.getByText(/^These orders could not be read just now/)).toBeVisible()
      await expect(page.getByText('No orders found')).toHaveCount(0)
      const again = page.getByRole('button', { name: 'Try again' })
      expect((await again.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(47.5)
      await fits(page, screen.width)
      await page.screenshot({ path: `test-results/sd-approvals-notread-${file}.png` })
      down = false
      await again.tap()
      await expect(page.getByText(CALL).first()).toBeVisible()
    })

    test('the scalping terminal says beside its stops that a close waits, and when one does', async ({
      page,
    }) => {
      if (screen.larger)
        await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page)
      const event = await serverEvents(page)
      const leg = { symbol: CALL, exchange: 'NFO', product: 'MIS' }
      const stop = {
        ...leg,
        side: 'BUY',
        entry_price: 100,
        quantity: 65,
        initial_sl: 95,
        current_sl: 95,
        trailing_enabled: true,
        trailing_step: 3,
        target: 120,
        is_active: true,
      }
      const none = { status: 'success', data: [] }
      const held = { ...leg, quantity: 65, average_price: 100, ltp: 101, pnl: 65 }
      const reads: Record<string, unknown> = {
        '/scalping/api/tracked': { status: 'success', data: [leg] },
        '/scalping/api/sl': { status: 'success', data: [stop], closes_wait: 'semi_auto' },
        '/api/v1/positionbook': { status: 'success', data: [held] },
        '/api/v1/orderbook': { status: 'success', data: { orders: [], statistics: {} } },
      }
      await page.route(/\/(scalping\/api|api\/v1|search\/api|sudarshan)\//, (route) =>
        route.fulfill(json(reads[new URL(route.request().url()).pathname] ?? none))
      )
      await page.goto('/scalping')
      const words = page.getByText(/^Semi-Auto is on: when a stop, a target or a trail set here is hit/)
      await words.scrollIntoViewIfNeeded()
      await expect(words).toBeInViewport({ ratio: 1 })
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
      await page.screenshot({ path: `test-results/sd-approvals-stops-${file}.png` })

      await page.getByRole('button', { name: 'Edit', exact: true }).tap()
      const dialog = page.getByRole('dialog')
      const inDialog = dialog.getByText(/its close waits for your approval in the Action Center/)
      await inDialog.scrollIntoViewIfNeeded()
      await expect(inDialog).toBeInViewport({ ratio: 1 })
      await expect(dialog.getByRole('button', { name: 'Save' })).toBeVisible()
      await page.screenshot({ path: `test-results/sd-approvals-stop-dialog-${file}.png` })
      await dialog.getByRole('button', { name: 'Cancel' }).tap()

      // Hit: the server's own sentence, on whatever page is open.
      const waits =
        'Your trailing stop on NIFTY 25900 CE as MIS was hit at 95.00 (10:00:05). Semi-Auto is on, so its close, sell 65, waits for your approval in the Action Center. Nothing has gone out yet, and the scalping terminal no longer watches this position. Approve it there, or use Exit in Positions to be out now.'
      reads['/scalping/api/sl'] = { ...none, closes_wait: 'semi_auto' }
      await event('scalping_sl_update', { ...leg, cleared: true, says: waits, tone: 'warning' })
      await expect(page.getByText(waits)).toBeInViewport({ ratio: 1 })
      await expect(words, 'no stop is set any more, so nothing is said beside one').toHaveCount(0)
      await page.screenshot({ path: `test-results/sd-approvals-stop-waits-${file}.png` })

      // The longest of them, of the same stop: in its place, whole on the screen too.
      const notRead =
        'Your trailing stop on NIFTY 25900 CE as MIS was hit at 95.00 (10:00:05), and its close is not done after 9 seconds: Upstox\'s positions could not be read, so how much you hold is not known. The position may still be open. The trailing stop stays set and tries again. If you want out now, close it in the Upstox app with a market order; SUDARSHAN then sends nothing. Do not leave a limit order waiting there: SUDARSHAN\'s exit can still go, and both would fill.'
      await event('scalping_sl_update', { ...leg, cleared: false, says: notRead, tone: 'warning' })
      await expect(page.getByText(notRead)).toBeInViewport({ ratio: 1 })
      await expect(page.getByText(waits)).toHaveCount(0)
      await page.screenshot({ path: `test-results/sd-approvals-stop-not-done-${file}.png` })
    })

    test('the scalping terminal says that it could not read the positions', async ({ page }) => {
      if (screen.larger)
        await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page)
      // Everything the terminal reads answers with the web server's error page.
      await page.route(/\/(scalping\/api|api\/v1|sudarshan)\//, (route) =>
        route.fulfill({ status: 502, contentType: 'text/html', body: '<h1>502</h1>' })
      )
      await page.goto('/scalping')
      const said = page.getByText(/^Your positions could not be read just now/)
      await said.scrollIntoViewIfNeeded()
      await expect(said).toBeVisible()
      await expect(page.getByText('No positions or trades today')).toHaveCount(0)
      const again = page.getByRole('button', { name: 'Try again' })
      expect((await again.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(47.5)
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
      await page.screenshot({ path: `test-results/sd-approvals-scalping-${file}.png` })
    })
  })
}
