/**
 * Settings > Risk on the phone, the sandbox's limits and Live's own under them (v0.26.0), in a
 * real browser at 360 x 800, and at 320 x 640 with Larger text: each card says what Live's limit
 * stands at, its form opens empty, nothing on the page scrolls sideways, and every button, box and
 * switch is a 48 dp target. Nothing reaches a server: every answer is a fixture here, and every
 * figure is invented.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-risk-limits.spec.ts
 */
import { expect, type Page, test } from '@playwright/test'
import { watchUnrouted } from './sd-routes'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

const { catchUnrouted } = watchUnrouted()

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})

const SETTINGS = {
  daily_loss_limit: 4000,
  band_on: true,
  band_opt_pct: 20,
  band_opt_min_rs: 2,
  band_fut_pct: 1,
  band_cash_pct: 5,
  band_both_sides: false,
  size_on: true,
  max_lots_fo: 5,
  max_qty_cash: 1000,
  burst_on: false,
  burst_n: 10,
  burst_window_s: 60,
  revoke_mcp: true,
  live_daily_loss_limit: null,
  live_band_on: null,
  live_band_opt_pct: null,
  live_band_opt_min_rs: null,
  live_band_fut_pct: null,
  live_band_cash_pct: null,
  live_band_both_sides: null,
  live_size_on: null,
  live_max_lots_fo: null,
  live_max_qty_cash: null,
  phrase_set: true,
  updated_at: '2026-12-22T04:00:00+00:00',
  updated_by: 'owner',
}

const LIVE = {
  live_daily_loss_limit: 10000,
  live_band_on: true,
  live_band_opt_pct: 15,
  live_band_opt_min_rs: 2,
  live_band_fut_pct: 0.5,
  live_band_cash_pct: 2.5,
  live_band_both_sides: true,
  live_size_on: true,
  live_max_lots_fo: 2,
  live_max_qty_cash: 500,
}

function status(settings: object) {
  return {
    stage: 'sandbox',
    kill_switch: { known: true, on: false, running: false, report: null },
    settings,
    gate: { orders: 0, p50_ms: null, p95_ms: null, max_ms: null, last_problem: null },
    daily: {
      sandbox: {
        figure: -1250.5,
        approximate: false,
        read_at: '2026-12-23T05:12:07+00:00',
        in_session: true,
        opens_at: null,
        reached: false,
        lock: null,
        unchecked: false,
        paused: false,
      },
    },
    pacing: { per_second: 5 },
    upstox_kill_switch: null,
    broker: 'upstox',
    server_time: new Date().toISOString(),
  }
}

async function serve(page: Page, settings: object, saved: unknown[]) {
  await catchUnrouted(page)
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => route.abort()
  )
  await page.route('**/socket.io/**', (route) => route.abort())
  const answers: Record<string, unknown> = {
    '/sudarshan/risk/status': { status: 'success', data: status(settings) },
    '/sudarshan/risk/state': {
      status: 'success',
      data: { stage: 'sandbox', kill_switch: { known: true, on: false }, daily: {} },
    },
    '/sudarshan/risk/audit': { status: 'success', data: [] },
    '/auth/session-status': {
      status: 'success',
      authenticated: true,
      logged_in: true,
      user: 'owner',
      broker: 'upstox',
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
  }
  for (const [path, body] of Object.entries(answers)) {
    await page.route(
      (url) => url.pathname === path,
      (route) => route.fulfill(json(body))
    )
  }
  await page.route(
    (url) => url.pathname === '/sudarshan/risk/settings',
    (route) => {
      saved.push(route.request().postDataJSON())
      return route.fulfill(json({ status: 'success', message: 'Saved.', data: settings }))
    }
  )
}

const card = (page: Page, title: string) => page.getByRole('region', { name: title, exact: true })
const live = (page: Page, title: string) =>
  card(page, title).getByRole('region', { name: 'Live', exact: true })

/** How far the page's own width goes past the screen. */
const overrun = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)

/** Every control inside `testId` with a side under 48 dp, by its name. */
async function small(page: Page, testId: string) {
  return page.getByTestId(testId).evaluate((box) =>
    [...box.querySelectorAll('button:not([role=switch]), input, [role=switch]')]
      .map((control) => {
        // A switch's target is its whole row.
        const target =
          control.getAttribute('role') === 'switch' ? (control.parentElement ?? control) : control
        const { width, height } = target.getBoundingClientRect()
        const name = control.getAttribute('aria-label') ?? control.textContent ?? control.id
        return { name, width: Math.round(width), height: Math.round(height) }
      })
      .filter(({ width, height }) => width < 48 || height < 48)
  )
}

const SCREENS = [
  { name: 'at 360 x 800', width: 360, height: 800, larger: false },
  { name: 'at 320 x 640 with Larger text', width: 320, height: 640, larger: true },
]

for (const { name, width, height, larger } of SCREENS) {
  test(`Live's own limits, not set yet, ${name}`, async ({ page }, info) => {
    await page.setViewportSize({ width, height })
    if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
    const saved: unknown[] = []
    await serve(page, SETTINGS, saved)
    await page.goto('/risk')
    await expect(page.getByRole('heading', { level: 1, name: 'Risk' })).toBeVisible()

    for (const title of ['Daily loss limit', 'Price band', 'Order size']) {
      await expect(live(page, title)).toContainText('Live: not set yet')
      await expect(live(page, title)).toContainText('This server checks sandbox orders only for now')
      await expect(card(page, title).getByRole('region', { name: 'Sandbox', exact: true })).toBeVisible()
      await live(page, title).getByRole('button', { name: 'Set for Live' }).click()
    }
    // The sandbox's numbers stay in their own boxes and Live's start empty.
    const size = live(page, 'Order size')
    await expect(size.getByLabel('F&O order')).toHaveValue('')
    await expect(size.getByLabel('Cash order')).toHaveValue('')
    await expect(
      card(page, 'Order size')
        .getByRole('region', { name: 'Sandbox', exact: true })
        .getByLabel('F&O order')
    ).toHaveValue('5')
    expect(await overrun(page), 'the page scrolls sideways').toBeLessThanOrEqual(0)
    for (const kind of ['daily', 'band', 'size']) {
      expect(await small(page, `live-${kind}`), `targets under 48 dp in ${kind}`).toEqual([])
    }

    await size.getByLabel('F&O order').fill('2')
    await size.getByLabel('Cash order').fill('500')
    await size.getByRole('button', { name: 'Save the Live size limit' }).click()
    await expect(size.getByText('Saved.')).toBeVisible()
    expect(saved).toEqual([
      { settings: { live_size_on: true, live_max_lots_fo: 2, live_max_qty_cash: 500 } },
    ])
    await info.attach('risk', {
      body: await page.screenshot({ fullPage: true }),
      contentType: 'image/png',
    })
  })

  test(`Live's own limits in words once set, ${name}`, async ({ page }, info) => {
    await page.setViewportSize({ width, height })
    if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
    await serve(page, { ...SETTINGS, ...LIVE }, [])
    await page.goto('/risk')
    await expect(live(page, 'Daily loss limit')).toContainText('Live: ₹10,000 of loss a day')
    await expect(live(page, 'Price band')).toContainText(
      'Live: options 15% (at least ₹2), futures 0.5%, cash 2.5%, on both sides'
    )
    await expect(live(page, 'Order size')).toContainText(
      'Live: 2 lots an F&O order, 500 shares a cash order'
    )
    expect(await overrun(page), 'the page scrolls sideways').toBeLessThanOrEqual(0)
    await info.attach('risk', {
      body: await page.screenshot({ fullPage: true }),
      contentType: 'image/png',
    })
  })
}
