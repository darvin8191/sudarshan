/**
 * The journal's equity chart on the phone (v0.19.0 phone review M1), at 360 x 800 with touch, in a
 * real browser with the real chart engine: a thumb drag on it, the way the page is scrolled, leaves
 * its axis where it was; a single day draws a point in the middle of the card; and a few days
 * spread across the card. Nothing reaches a server: every answer is a fixture here, and every
 * address that places, changes or cancels an order is refused and counted, so a test that sent
 * one fails. Every value is synthetic.
 *
 * Chromium only, as the chart's own spec (touch goes through its DevTools protocol):
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-report-charts.spec.ts
 */
import { expect, type Page, test } from '@playwright/test'
import { analytics } from '../src/sudarshan/journal/fixtures'
import type { Equity } from '../src/sudarshan/journal/types'

test.skip(({ browserName }) => browserName !== 'chromium', 'touch goes through Chromium only')
test.use({ viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true })

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})

/** Every address that places, changes or cancels an order: answered with a refusal, counted. */
const ORDER_ADDRESSES = [
  'placeorder',
  'placesmartorder',
  'basketorder',
  'splitorder',
  'modifyorder',
  'cancelorder',
  'cancelallorder',
  'closeposition',
  'optionsorder',
  'optionsmultiorder',
  'placegttorder',
  'modifygttorder',
  'cancelgttorder',
  'close_all_positions',
  'cancel_all_orders',
  'close_position',
  'cancel_order',
  'modify_order',
]

/** Trading days of November and early December 2026. */
const DAYS = [
  20261102, 20261103, 20261104, 20261105, 20261106, 20261110, 20261111, 20261112, 20261113, 20261116,
  20261117, 20261118, 20261119, 20261120, 20261123, 20261124, 20261125, 20261126, 20261127, 20261130,
  20261201, 20261202, 20261203, 20261204,
]
const NETS = [48_800, -25_000, 31_000, -60_000, 42_000, 15_000, -9_000, 26_000]

/** The analytics answer's equity for the first `count` days: a walk with a drawdown in it. */
function equityOf(count: number): Equity {
  let equity = 0
  let peak = 0
  let deepest = 0
  let troughDay: number | null = null
  const points = DAYS.slice(0, count).map((day, i) => {
    const net = NETS[i % NETS.length]
    equity += net
    peak = Math.max(peak, equity)
    const drawdown = equity - peak
    if (drawdown < deepest) {
      deepest = drawdown
      troughDay = day
    }
    return { day, net_paise: net, equity_paise: equity, peak_paise: peak, drawdown_paise: drawdown }
  })
  return {
    points,
    drawdown: {
      max_drawdown_paise: deepest,
      max_drawdown_pct: deepest ? '-1.00' : null,
      peak_day: points[0]?.day ?? null,
      trough_day: troughDay,
      recovered_day: null,
      duration_days: null,
      duration_state: deepest ? 'still_in_drawdown' : 'none',
    },
  }
}

/** What the test in hand caught: order calls, requests to other hosts, unanswered requests. */
let caught = { orders: [] as string[], outside: [] as string[], unrouted: [] as string[] }
test.beforeEach(() => {
  caught = { orders: [], outside: [], unrouted: [] }
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
  expect(caught.orders, 'an order call').toEqual([])
  expect(caught.unrouted, 'a request no fixture answers').toEqual([])
})

/** The app's answers for the journal, with `equity` in its analytics and `reports` in its archive. */
async function serve(page: Page, equity: Equity, reports: unknown[] = []) {
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => {
      caught.outside.push(route.request().url())
      return route.abort()
    }
  )
  // Registered first, so every route below wins over it: nothing reaches the server.
  const appServer = /^\/(api|auth|sudarshan|socket\.io|custom-indicators|admin)\//
  await page.route((url) => appServer.test(url.pathname), (route) => {
    caught.unrouted.push(new URL(route.request().url()).pathname)
    return route.fulfill(json({ status: 'error', message: 'Not answered in this test.' }, 404))
  })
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
  await page.route('**/auth/app-info', (route) =>
    route.fulfill(json({ status: 'success', version: 'test' }))
  )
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
  await page.route('**/sudarshan/journal/api/**', (route) => {
    const path = new URL(route.request().url()).pathname.replace('/sudarshan/journal/api', '')
    if (path === '/analytics')
      return route.fulfill(json({ status: 'success', enabled: true, data: analytics({ equity }) }))
    if (path === '/reports') return route.fulfill(json({ status: 'success', enabled: true, data: reports }))
    if (path === '/settings')
      return route.fulfill(
        json({
          status: 'success',
          enabled: true,
          data: {
            desk_state: 'on',
            alerts_on: true,
            times: { brief: '08:45', eod: '15:45', check: '16:05', weekly: 'Sunday 18:00', monthly: null, fy: null },
          },
        })
      )
    if (path === '/state')
      return route.fulfill(
        json({
          status: 'success',
          enabled: true,
          data: { enabled: true, fills_today: 0, open_trips: 0, last_reconcile_ms: null, limits: {} },
        })
      )
    return route.fulfill(json({ status: 'success', enabled: true, data: [] }))
  })
  await page.route('**/api/v1/**', (route) => {
    const path = new URL(route.request().url()).pathname.replace('/api/v1/', '')
    if (ORDER_ADDRESSES.includes(path)) {
      caught.orders.push(path)
      return route.fulfill(json({ status: 'error', message: 'This is a test: no order was sent.' }, 400))
    }
    return route.fulfill(json({ status: 'success', data: [] }))
  })
  await page.routeWebSocket(/\/proxy$/, (ws) => {
    ws.onMessage((raw) => {
      const message = JSON.parse(String(raw)) as Record<string, unknown>
      if (message.action === 'authenticate') ws.send(JSON.stringify({ type: 'auth', status: 'success' }))
    })
  })
}

/** The Journal's Analytics with the equity chart drawn. */
async function openAnalytics(page: Page, days: number) {
  await serve(page, equityOf(days))
  await page.goto('/journal?view=analytics')
  await expect(page.getByTestId('equity-chart')).toBeVisible()
  await page.addStyleTag({ content: '.tsqd-parent-container { display: none !important; }' })
  // Drawn once its canvases carry the price axis: ink in the axis strip of the equity pane.
  await expect.poll(() => ink(page, AXIS_TEXT, { left: -60, top: 0, bottom: 170 }).then((i) => i.count)).toBeGreaterThan(0)
}

/** --brand, the equity line; the axis labels' ink (--muted-foreground on the app's theme). */
const BRAND = [0x0e, 0x5a, 0x73] as const
const AXIS_TEXT = 'dark' as const

interface Region {
  /** From the chart's left edge, in CSS px; negative counts from its right edge. */
  left?: number
  right?: number
  top?: number
  bottom?: number
}

/**
 * Where the equity chart's canvases are painted in a colour, within a region of the chart: how many
 * device pixels, and the left and right edge of them in CSS px from the chart's left edge. `dark`
 * counts any dark ink (axis labels).
 */
async function ink(page: Page, colour: readonly [number, number, number] | 'dark', region: Region) {
  return page.getByTestId('equity-chart').evaluate(
    (host, { colour, region }) => {
      const box = host.getBoundingClientRect()
      const edge = (v: number | undefined, fallback: number, size: number) =>
        v === undefined ? fallback : v < 0 ? size + v : v
      const left = edge(region.left, 0, box.width)
      const right = edge(region.right, box.width, box.width)
      const top = edge(region.top, 0, box.height)
      const bottom = edge(region.bottom, box.height, box.height)
      let count = 0
      let x0 = Number.POSITIVE_INFINITY
      let x1 = Number.NEGATIVE_INFINITY
      for (const canvas of host.querySelectorAll('canvas')) {
        const context = canvas.getContext('2d')
        if (!context || !canvas.width || !canvas.height) continue
        const rect = canvas.getBoundingClientRect()
        const scale = canvas.width / rect.width
        const { data } = context.getImageData(0, 0, canvas.width, canvas.height)
        for (let y = 0; y < canvas.height; y++) {
          const py = rect.top - box.top + y / scale
          if (py < top || py > bottom) continue
          for (let x = 0; x < canvas.width; x++) {
            const px = rect.left - box.left + x / scale
            if (px < left || px > right) continue
            const at = (y * canvas.width + x) * 4
            if (data[at + 3] < 250) continue
            const [r, g, b] = [data[at], data[at + 1], data[at + 2]]
            const hit =
              colour === 'dark'
                ? r + g + b < 3 * 140
                : Math.abs(r - colour[0]) <= 3 && Math.abs(g - colour[1]) <= 3 && Math.abs(b - colour[2]) <= 3
            if (!hit) continue
            count++
            x0 = Math.min(x0, px)
            x1 = Math.max(x1, px)
          }
        }
      }
      return { count, x0, x1, width: box.width }
    },
    { colour, region }
  )
}

/** Every canvas of the equity chart as a short digest of its image, to tell whether it moved. */
const picture = (page: Page) =>
  page.getByTestId('equity-chart').evaluate((host) =>
    [...host.querySelectorAll('canvas')].map((canvas) => {
      const image = canvas.toDataURL()
      let hash = 0x811c9dc5
      for (let i = 0; i < image.length; i++) hash = Math.imul(hash ^ image.charCodeAt(i), 0x01000193)
      return `${canvas.width}x${canvas.height}:${(hash >>> 0).toString(16)}`
    })
  )

/** A thumb laid on the chart and drawn up 160 px, as the page is scrolled on a phone. */
async function thumbDrag(page: Page) {
  // Touches land where the screen is: the chart is brought onto it first, below the figures.
  await page.getByTestId('equity-chart').scrollIntoViewIfNeeded()
  const box = (await page.getByTestId('equity-chart').boundingBox()) as DOMRect
  expect(box.y + box.height, 'the chart is on the screen').toBeLessThanOrEqual(800)
  const x = box.x + box.width * 0.4
  const y = box.y + box.height * 0.6
  const touch = await page.context().newCDPSession(page)
  await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] })
  for (let step = 1; step <= 16; step++) {
    await touch.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x, y: y - step * 10 }] })
    await page.waitForTimeout(16)
  }
  await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
  await touch.detach()
}

/** The plot's band in the equity pane: below its name, above the drawdown pane, left of the axis. */
const EQUITY_PLOT: Region = { left: 0, right: -60, top: 30, bottom: 165 }

test.describe('the journal equity chart on the phone, 360 x 800 (M14.3)', () => {
  test('a thumb drag on the chart leaves it as it was drawn', async ({ page }, info) => {
    await openAnalytics(page, 24)
    const before = await picture(page)
    await thumbDrag(page)
    await page.waitForTimeout(400)
    expect(await picture(page), 'the drag moved the chart').toEqual(before)
    await info.attach('equity-after-drag', {
      body: await page.getByTestId('equity-chart').screenshot(),
      contentType: 'image/png',
    })
  })

  test('a single day draws a point in the middle of the card', async ({ page }, info) => {
    await openAnalytics(page, 1)
    const line = await ink(page, BRAND, EQUITY_PLOT)
    expect(line.count, 'the day is drawn').toBeGreaterThan(20)
    const plot = line.width - 60
    expect(Math.abs((line.x0 + line.x1) / 2 - plot / 2), 'in the middle').toBeLessThan(plot * 0.15)
    await info.attach('equity-one-day', {
      body: await page.getByTestId('equity-chart').screenshot(),
      contentType: 'image/png',
    })
  })

  test('three days spread across the card', async ({ page }, info) => {
    await openAnalytics(page, 3)
    const line = await ink(page, BRAND, EQUITY_PLOT)
    const plot = line.width - 60
    expect(line.x1 - line.x0, 'the line spans most of the plot').toBeGreaterThan(plot * 0.5)
    await info.attach('equity-three-days', {
      body: await page.getByTestId('equity-chart').screenshot(),
      contentType: 'image/png',
    })
  })
})

/** N16.4: the archive's rows, Mon 7 Dec 2026 in India: today's day report and brief, Friday's report. */
const IST_DAY = (day: string, hhmm: string) => Date.parse(`${day}T${hhmm}:00+05:30`)
function reportRow(id: number, kind: 'eod' | 'brief', day: string, built: number) {
  return {
    id,
    kind,
    period_key: day.replaceAll('-', ''),
    built_ms: built,
    status: 'sent',
    text: 'Made-up report text.',
    file_name: `report-${id}.pdf`,
    file_mime: 'application/pdf',
    file_sha256: null,
    reconciled_at: null,
    version: 1,
    reason: null,
  }
}
const ARCHIVE = [
  reportRow(3, 'eod', '2026-12-04', IST_DAY('2026-12-04', '15:45')),
  reportRow(4, 'brief', '2026-12-07', IST_DAY('2026-12-07', '08:45')),
  reportRow(5, 'eod', '2026-12-07', IST_DAY('2026-12-07', '15:45')),
]

/**
 * N16.4 (F14): the Reports archive opens on today's report, the three builds on request wait under
 * one "Build a pack" row at the page's foot, and a day reads "Mon 7 Dec" as every other screen
 * writes one. Upright and at 320 x 640 with Larger text: whole, 48 dp, nothing sideways.
 */
for (const size of [
  { width: 360, height: 800, large: false },
  { width: 320, height: 640, large: true },
]) {
  test.describe(`the Reports archive at ${size.width} x ${size.height}${size.large ? ', Larger text' : ''} (N16.4)`, () => {
    test.use({ viewport: { width: size.width, height: size.height } })

    test("today's report first, the builds under one row at the foot, days in words", async ({ page }, info) => {
      if (size.large) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await page.clock.install({ time: IST_DAY('2026-12-07', '19:00') })
      await serve(page, equityOf(3), ARCHIVE)
      await page.goto('/reports')
      await page.clock.resume()
      const rows = page.getByTestId('report')
      await expect(rows).toHaveCount(3)
      await expect(rows.first()).toContainText('Day report')
      await expect(rows.first().getByText('Mon 7 Dec', { exact: true })).toBeVisible()
      await expect(rows.nth(2).getByText('Fri 4 Dec', { exact: true })).toBeVisible()
      await expect(page.getByText(/20261207|2026-12-07/)).toHaveCount(0)
      // Nothing to build stands above the reports: one row at the foot, and its buttons only when asked.
      const build = page.getByRole('button', { name: 'Build a pack' })
      await expect(build).toHaveAttribute('aria-expanded', 'false')
      await expect(page.getByRole('button', { name: 'Build the FY pack now' })).toHaveCount(0)
      const [first, last, foot] = await Promise.all([rows.first().boundingBox(), rows.nth(2).boundingBox(), build.boundingBox()])
      expect((first?.y ?? 0) < (foot?.y ?? 0), 'the first report above the build row').toBe(true)
      expect((last?.y ?? 0) < (foot?.y ?? 0), 'every report above the build row').toBe(true)
      await build.click()
      await expect(build).toHaveAttribute('aria-expanded', 'true')
      for (const name of ['Build the FY pack now', /Build this month.s statement now/, 'Build the records pack now']) {
        const box = await page.getByRole('button', { name }).boundingBox()
        expect(box?.height, `${name}: under 48 dp`).toBeGreaterThanOrEqual(47.5)
        expect((box?.x ?? 0) + (box?.width ?? 0), `${name}: off the screen`).toBeLessThanOrEqual(size.width + 0.5)
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth), 'sideways scroll').toBe(false)
      await page.screenshot({ path: info.outputPath(`reports-archive-${size.width}.png`), fullPage: true })
    })
  })
}
