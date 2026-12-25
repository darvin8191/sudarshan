/**
 * /trading on a tablet (M4.4, T10): 1024 x 768 and 768 x 1024 with a touch
 * pointer, on the live look and the analyzer look (this fork is light only, so
 * there is no dark one). A check list, not a build: nothing in /trading's
 * layout is changed for a tablet.
 *
 * At each size and look: the controls pinned at every width (Dashboard, the
 * mode switch and the profile menu; upstream's fourth, the theme toggle, does
 * not exist in a light-only fork and must not come back) are on screen in full
 * and outside the toolbar's scrolling part; the toolbar still carries
 * `data-toolbar-pane`; the layout menu's two and four chart grids can be picked
 * and draw that many panes; a drawing is placed by touch; and the page does not
 * scroll sideways. A screenshot of each is kept for the owner's eye.
 *
 * Nothing reaches a server: every REST answer is a fixture and the market-data
 * socket is answered here. Chromium only, run by hand:
 *   npx playwright test e2e/sd-trading-tablet.spec.ts --project=chromium
 */
import { expect, type Page, test } from '@playwright/test'
import { notHere, watchUnrouted } from './sd-routes'

test.skip(({ browserName }) => browserName !== 'chromium', 'touch goes through Chromium')

const NOW = Date.UTC(2026, 9, 20, 4, 30, 30)

/** GA12: a request to the app's server that no fixture here answers fails the test. */
const routes = watchUnrouted()

const json = (body: unknown) => ({
  status: 200,
  contentType: 'application/json',
  body: JSON.stringify(body),
})

/** Five-minute candles for the five sessions before the page's clock: a seeded walk. */
function history() {
  const rows: Array<Record<string, number>> = []
  let price = 812.4
  let seed = 812
  const random = () => {
    seed = (seed * 1_103_515_245 + 12_345) % 2_147_483_648
    return seed / 2_147_483_648
  }
  for (const day of [14, 15, 16, 19, 20])
    for (let i = 0; i < 75; i++) {
      const time = Date.UTC(2026, 9, day, 3, 45) / 1000 + i * 300
      if (time * 1000 > NOW) break
      const open = price
      price = Math.round((price + (random() - 0.5) * 2.4) * 20) / 20
      rows.push({
        timestamp: time,
        open,
        high: Math.max(open, price) + 0.4,
        low: Math.min(open, price) - 0.4,
        close: price,
        volume: 20_000 + Math.round(random() * 60_000),
      })
    }
  return rows
}

/** `held`: the positions book (empty unless a test holds something). Counts what is sent. */
async function serve(page: Page, analyze: boolean, held: Array<Record<string, unknown>> = []) {
  const seen = { orders: 0 }
  await page.clock.install({ time: NOW })
  // Registered first, so every route below wins over it.
  await routes.catchUnrouted(page)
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
  await page.route('**/auth/analyzer-mode', (route) =>
    route.fulfill(
      json({ status: 'success', data: { analyze_mode: analyze, mode: analyze ? 'analyze' : 'live' } })
    )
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
  await page.route('**/sudarshan/session/**', (route) =>
    route.fulfill(
      json({ status: 'success', data: { day: '2026-10-20', stops_at: null, closing: null } })
    )
  )
  // The owner's own chart indicators, which OpenAlgo lists from strategies/indicators: none here.
  await page.route('**/custom-indicators/**', (route) => route.fulfill(json([])))
  await page.route('**/api/v1/**', async (route) => {
    const path = new URL(route.request().url()).pathname.replace('/api/v1/', '')
    if (path === 'history') return route.fulfill(json({ status: 'success', data: history() }))
    if (path === 'intervals')
      return route.fulfill(
        json({
          status: 'success',
          data: { seconds: [], minutes: ['1m', '5m', '15m'], hours: ['1h'], days: ['D'], weeks: ['W'], months: ['M'] },
        })
      )
    if (path === 'symbol')
      return route.fulfill(
        json({ status: 'success', data: { name: 'STATE BANK OF INDIA', lotsize: 1, tick_size: 0.05 } })
      )
    if (path === 'quotes')
      return route.fulfill(json({ status: 'success', data: { ltp: 812.4, prev_close: 810, volume: 4_210_000 } }))
    // The master has SBIN and nothing else: a pane that asks for any other instrument stays empty.
    if (path === 'search') {
      const asked = (route.request().postDataJSON() ?? {}) as { query?: string }
      return route.fulfill(
        json({
          status: 'success',
          data:
            asked.query === 'SBIN'
              ? [{ symbol: 'SBIN', exchange: 'NSE', name: 'STATE BANK OF INDIA', lotsize: 1, tick_size: 0.05 }]
              : [],
        })
      )
    }
    if (path === 'positionbook') return route.fulfill(json({ status: 'success', data: held }))
    // The other books and the holiday list, empty: the terminal reads them and this account has none.
    if (['orderbook', 'tradebook', 'market/holidays'].includes(path))
      return route.fulfill(json({ status: 'success', data: [] }))
    if (path === 'placeorder' || path === 'placesmartorder') seen.orders += 1
    // An order ticket's own reads (its book, funds and margin lines), left unanswered here on
    // purpose: nothing is ordered.
    else if (['depth', 'funds', 'margin'].includes(path)) return route.fulfill(notHere())
    return routes.refuse(route)
  })
  // GA12: read by this screen and left unanswered here on purpose, as before; listed so a new read fails.
  // The ticket's charges line among them, asked for once the ticket has stood open a moment.
  for (const path of [
    '/admin/api/holidays',
    '/sudarshan/charts/api/state',
    '/sudarshan/risk/state',
    '/sudarshan/journal/api/charges/estimate',
  ])
    await page.route((url) => url.pathname === path, (route) => route.fulfill(notHere()))
  await page.routeWebSocket(/\/proxy$/, (ws) => {
    ws.onMessage((raw) => {
      const message = JSON.parse(String(raw)) as Record<string, unknown>
      if (message.action === 'authenticate') ws.send(JSON.stringify({ type: 'auth', status: 'success' }))
    })
  })
  return { seen }
}

test.use({
  hasTouch: true,
  serviceWorkers: 'block',
  contextOptions: { reducedMotion: 'reduce' },
})

for (const [name, viewport] of [
  ['on its side', { width: 1024, height: 768 }],
  ['upright', { width: 768, height: 1024 }],
] as const)
  for (const look of ['live', 'analyzer'] as const)
    test.describe(`/trading on a tablet ${name}, ${viewport.width} x ${viewport.height}, the ${look} look`, () => {
      test.use({ viewport })

      test('the pinned controls, a drawing by touch, and the grids of two and four', async ({ page }, info) => {
        await serve(page, look === 'analyzer')
        await page.goto('/trading?symbol=SBIN&exchange=NSE')
        await page.addStyleTag({ content: '.tsqd-parent-container { display: none !important; }' })
        await page.clock.runFor(3000)
        // The toolbar names the chart it drives; the browser harness reads this.
        await expect(page.locator('[data-toolbar-pane]').first()).toBeVisible()
        await expect(page.locator('[data-chart-pane]')).toHaveCount(1)

        // The controls pinned at every width, each on screen in full and outside the
        // toolbar's scrolling part. This fork is light only, so no theme toggle is among them.
        const analyze = look === 'analyzer'
        const pinned = [
          page.getByRole('link', { name: 'Dashboard' }),
          page.getByRole('button', { name: analyze ? 'Switch to Live mode' : 'Switch to Analyze mode' }),
          page.getByRole('button', { name: 'Open user menu' }),
        ]
        for (const control of pinned) {
          await expect(control).toBeVisible()
          const box = (await control.boundingBox()) as DOMRect
          expect(box.x).toBeGreaterThanOrEqual(0)
          expect(box.x + box.width).toBeLessThanOrEqual(viewport.width)
          expect(
            await control.evaluate((el) => el.closest('[data-workspace-toolbar]') === null)
          ).toBe(true)
        }
        await expect(page.getByRole('button', { name: /(dark|light) mode/i })).toHaveCount(0)
        const sideways = () =>
          page.evaluate(() => ({
            scroll: document.documentElement.scrollWidth,
            client: document.documentElement.clientWidth,
          }))
        expect((await sideways()).scroll, 'no sideways page scroll').toBeLessThanOrEqual(
          (await sideways()).client
        )
        expect(
          await page.evaluate(() => document.documentElement.classList.contains('analyzer'))
        ).toBe(analyze)
        await page.screenshot({ path: info.outputPath(`trading-${look}.png`) })

        // A drawing placed by touch: the first tool of the rail, then two taps on the chart.
        const pane = (await page.locator('[data-chart-pane]').first().boundingBox()) as DOMRect
        const undo = page.getByRole('button', { name: 'Undo chart change' }).first()
        await expect(undo).toBeDisabled()
        await page.getByRole('button', { name: 'Lines', exact: true }).first().tap()
        // A group with no tool used yet opens its list: the first of it is the trend line.
        const tools = page.getByRole('menu')
        await expect(tools).toBeVisible()
        await tools.getByRole('menuitem').first().tap()
        await expect(tools).toHaveCount(0)
        await expect(page.getByRole('button', { name: 'Lines', exact: true }).first()).toHaveAttribute(
          'aria-pressed',
          'true'
        )
        await page.touchscreen.tap(pane.x + pane.width * 0.35, pane.y + pane.height * 0.55)
        await page.clock.runFor(200)
        await page.touchscreen.tap(pane.x + pane.width * 0.6, pane.y + pane.height * 0.4)
        await page.clock.runFor(500)
        await expect(undo).toBeEnabled()
        await page.screenshot({ path: info.outputPath(`trading-${look}-drawn.png`) })

        // The layout menu's grids of two and four: picked by touch, and that many charts drawn.
        for (const charts of [2, 4]) {
          await page.getByRole('button', { name: /^Chart layout:/ }).tap()
          const menu = page.getByRole('menu')
          await expect(menu).toBeVisible()
          await menu.getByRole('menuitem').filter({ hasText: new RegExp(`^${charts}$`) }).first().tap()
          await page.clock.runFor(2000)
          await expect(page.locator('[data-chart-pane]')).toHaveCount(charts)
          for (const each of await page.locator('[data-chart-pane]').all()) {
            // A new pane opens on the focused pane's instrument, not empty (SCR-P item 9).
            await expect(each, 'each pane shows the instrument the grid was opened from').toContainText('SBIN')
            const box = (await each.boundingBox()) as DOMRect
            expect(box.width, 'a pane wide enough to read').toBeGreaterThan(200)
            expect(box.height, 'a pane tall enough to read').toBeGreaterThan(150)
          }
          for (const control of pinned) await expect(control).toBeVisible()
          expect((await sideways()).scroll).toBeLessThanOrEqual((await sideways()).client)
          await page.screenshot({ path: info.outputPath(`trading-${look}-${charts}.png`) })
        }
      })
    })

// v0.25.0 phone review M5 (owner's default, which he can reverse): One-Click and the pane's product
// switch are as they were, and the switch of a pane never switched shows MIS, which One-Click
// sends. A ticket opened there opens with the ticket rule (Delivery for a share), and where the two
// differ it says so in one line. One-Click is off here, as it is until the trader turns it on.
test.describe('/trading on a laptop, 1366 x 768: the ticket of a share pane never switched', () => {
  test.use({ viewport: { width: 1366, height: 768 } })

  const SBIN = (product: string, quantity: number) => ({
    symbol: 'SBIN',
    exchange: 'NSE',
    product,
    quantity,
    average_price: 810,
    ltp: 812.4,
    pnl: 24,
    pnlpercent: 0.3,
  })

  /** The chart's own menu, "Buy 1 Market": the ticket it opens, its summary and its line. */
  async function buyFromMenu(page: Page) {
    const pane = (await page.locator('[data-chart-pane]').first().boundingBox()) as DOMRect
    await page.mouse.click(pane.x + pane.width * 0.5, pane.y + pane.height * 0.5, { button: 'right' })
    const buy = page.getByRole('button', { name: /^Buy/ }).first()
    await expect(buy).toBeVisible()
    await buy.click()
    const dialog = page.getByRole('dialog')
    await expect(dialog).toBeVisible()
    const summary = (await dialog.getByTestId('ticket-summary').textContent())?.trim() ?? ''
    const note = dialog.getByTestId('ticket-held-note')
    return { dialog, summary, note }
  }

  for (const [name, held, opens, line] of [
    [
      'nothing held',
      [],
      'CNC',
      "Opens in CNC (Delivery), as usual for a share. The toolbar's MIS is what One-Click sends.",
    ],
    ['held +10 in MIS', [SBIN('MIS', 10)], 'MIS', 'You hold +10 (MIS): its ticket opens in MIS.'],
  ] as const)
    test(`${name}: the toolbar shows MIS, the ticket opens in ${opens} and says why`, async ({ page }, info) => {
      const { seen } = await serve(page, false, [...held])
      await page.goto('/trading?symbol=SBIN&exchange=NSE')
      await page.addStyleTag({ content: '.tsqd-parent-container { display: none !important; }' })
      await page.clock.runFor(3000)
      // The switch, as it always was: MIS on a pane never switched.
      await expect(page.getByRole('button', { name: 'Product MIS, click for CNC' })).toBeVisible()
      const ticket = await buyFromMenu(page)
      expect(ticket.summary).toMatch(new RegExp(`^BUY 1 SBIN · MARKET · ${opens}$`))
      await expect(ticket.note).toHaveText(line)
      // The line is whole on screen beside Place.
      const box = (await ticket.note.boundingBox()) as DOMRect
      expect(box.x).toBeGreaterThanOrEqual(0)
      expect(box.x + box.width).toBeLessThanOrEqual(1366)
      await page.screenshot({ path: info.outputPath(`trading-ticket-${name.replace(/[^a-z0-9]+/gi, '-')}.png`) })
      await page.keyboard.press('Escape')
      await expect(page.getByRole('dialog')).toHaveCount(0)
      expect(seen.orders, 'nothing was sent').toBe(0)
    })
})

// 1280 is the narrowest laptop: the row fitted a share from 1366, and scrolled below it (M4.1,
// v0.28.0). An option's name is the longest thing the row holds.
test.describe('/trading on a small laptop, 1280 x 800: every chart control is on the screen', () => {
  test.use({ viewport: { width: 1280, height: 800 }, hasTouch: false })

  for (const look of ['live', 'analyzer'] as const)
    for (const [symbol, exchange] of [
      ['SBIN', 'NSE'],
      ['NIFTY29DEC2625900CE', 'NFO'],
    ])
      test(`${symbol} in the ${look} look: the toolbar does not scroll`, async ({ page }, info) => {
        await serve(page, look === 'analyzer')
        await page.goto(`/trading?symbol=${symbol}&exchange=${exchange}`)
        await page.addStyleTag({ content: '.tsqd-parent-container { display: none !important; }' })
        await page.clock.runFor(3000)
        const bar = page.locator('[data-workspace-toolbar] > [role=toolbar]')
        await expect(bar.getByRole('button', { name: /^Product / })).toBeVisible({ timeout: 20_000 })
        await page.evaluate(() => document.fonts.ready)
        const room = await bar.evaluate((row) => ({
          shown: row.clientWidth,
          needed: row.scrollWidth,
          controls: [...row.querySelectorAll<HTMLElement>('button, input, a')].map(
            (each) =>
              `${each.getAttribute('aria-label') || each.innerText.trim() || each.id} ${Math.round(each.getBoundingClientRect().width)}`
          ),
        }))
        await page.screenshot({ path: info.outputPath('toolbar.png'), clip: { x: 0, y: 0, width: 1280, height: 60 } })
        expect(room.needed, room.controls.join(', ')).toBeLessThanOrEqual(room.shown)
      })
})
