/**
 * OpenAlgo's pages on the phone (M11.5, M1.11), in a real browser, at 360 x 800 and at 320 x 640
 * with Larger text. Sector Rotation and Strike Profile with figures: the page does not scroll
 * sideways, every control is a 48 dp target that stands on the screen from edge to edge, and a
 * sector's day count stays on one line. Seven more with nothing in them: no sideways scroll, a
 * switch or a box has a name and 48 dp around it, and what they cut can be read. The Agent's
 * automations with none in them: every control is 48 dp, whatever its word. Every value is
 * synthetic, and nothing reaches a server.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-tools-fit.spec.ts
 */
import { expect, type Page, test } from '@playwright/test'
import EMPTY from '../src/test/emptyAnswers.json' with { type: 'json' }
import { notHere, watchUnrouted } from './sd-routes'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')
const routes = watchUnrouted()

const json = (body: unknown) => ({
  status: 200,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const FRAME: Record<string, unknown> = {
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
  '/auth/analyzer-mode': { status: 'success', data: { analyze_mode: false, mode: 'live' } },
  '/api/broker/capabilities': { status: 'success', data: { broker_type: 'stock', broker_name: 'upstox' } },
  '/api/websocket/apikey': { status: 'success', api_key: 'test-key' },
  '/api/websocket/config': { status: 'success', websocket_url: 'ws://127.0.0.1:1/prices' },
  // The frame's own reads, none of which these pages show.
  '/admin/api/timings': { status: 'success', data: [] },
  '/admin/api/holidays': { status: 'success', data: [] },
}

const SECTORS = [
  ['NIFTYIT', 'IT'],
  ['NIFTYBANK', 'Bank'],
  ['NIFTYFINSERVICE', 'Financial Services'],
  ['NIFTYCONSRDURBL', 'Consumer Durables'],
  ['NIFTYHEALTHCARE', 'Healthcare'],
].map(([symbol, label]) => ({ symbol, exchange: 'NSE_INDEX', label }))

const sector = (which: (typeof SECTORS)[number], n: number) => {
  const rs = 105.4 - n * 2.7
  const mom = 104.3 - n * 1.9
  return {
    ...which,
    quadrant: rs >= 100 ? (mom >= 100 ? 'leading' : 'weakening') : mom >= 100 ? 'improving' : 'lagging',
    rs_ratio: rs,
    rs_momentum: mom,
    bars_in_quadrant: 4 + n * 7,
    tail: Array.from({ length: 12 }, (_, k) => ({
      date: `2026-10-${12 + k}`,
      rs_ratio: rs - (11 - k) * 0.2,
      rs_momentum: mom - (11 - k) * 0.15,
    })),
  }
}

const STRIKES = Array.from({ length: 21 }, (_, k) => 25_000 + k * 50)
const EXPIRIES = ['29-DEC-26', '05-JAN-27', '12-JAN-27', '27-JAN-27', '24-FEB-27']
const profile = (asked: { underlying: string; exchange: string; range_pct: number; expiry_dates: string[] }) => ({
  status: 'success',
  underlying: asked.underlying,
  exchange: asked.exchange,
  spot_price: 25_498.35,
  as_of: 1_797_900_000,
  range_pct: asked.range_pct,
  strikes: STRIKES,
  flip: 25_420,
  call_wall: 25_800,
  put_wall: 25_200,
  expiries: asked.expiry_dates.map((expiry, e) => ({
    expiry,
    expiry_ts: 1_798_000_000 + e * 604_800,
    dte: 3 + e * 7,
    years: 0.01,
    forward: 25_510.2,
    lot_size: 65,
    available: true,
    net_gex: 1234.5 - e * 2000,
    net_dex: -2345.6 + e * 900,
    cells: STRIKES.map((_, n) => ({
      ce_oi: 1_200_000 + n * 31_000,
      pe_oi: 900_000 + n * 12_000,
      ce_gex: 812.4 - n * 20,
      pe_gex: -640.2 + n * 11,
      ce_dex: 2210.5,
      pe_dex: -1310.7,
      gex: 172.2 - n * 9 - e * 30,
      dex: 899.8 - n * 70,
      unpriced: false,
    })),
  })),
})

async function serve(page: Page) {
  await routes.catchUnrouted(page)
  // Last registered is asked first: the app's own files go on to the server that has them.
  await page.route(
    (url) => !/\.\w+$/.test(url.pathname) && !url.pathname.startsWith('/@'),
    (route) => {
      const request = route.request()
      if (request.resourceType() === 'document') return route.fallback()
      const { pathname } = new URL(request.url())
      if (pathname.startsWith('/socket.io')) return route.abort()
      if (pathname in FRAME) return route.fulfill(json(FRAME[pathname]))
      // The bar's own read, left unanswered on purpose: neither page shows it.
      if (pathname === '/sudarshan/risk/state') return route.fulfill(notHere())
      if (pathname === '/api/v1/sectorrotation/options')
        return route.fulfill(
          json({
            status: 'success',
            data: {
              benchmarks: [{ symbol: 'NIFTY', exchange: 'NSE_INDEX', label: 'Nifty 50' }],
              timeframes: ['daily', 'weekly'],
              exchanges: ['NSE', 'BSE', 'NSE_INDEX', 'BSE_INDEX'],
              max_instruments: 40,
              sectors: SECTORS,
              max_tail: 30,
            },
          })
        )
      if (pathname === '/api/v1/sectorrotation')
        return route.fulfill(
          json({
            status: 'success',
            data: {
              benchmark: 'NIFTY',
              benchmark_exchange: 'NSE_INDEX',
              benchmark_label: 'Nifty 50',
              timeframe: 'daily',
              source: 'db',
              as_of: '2026-10-27',
              max_tail: 30,
              instruments: SECTORS.map(sector),
              unavailable: [],
            },
          })
        )
      if (pathname === '/strikeprofile/api/profile-data')
        return route.fulfill(json(profile(request.postDataJSON())))
      if (pathname.endsWith('/expiries'))
        return route.fulfill(json({ status: 'success', expiries: EXPIRIES }))
      if (pathname.endsWith('/underlyings'))
        return route.fulfill(json({ status: 'success', underlyings: ['NIFTY', 'BANKNIFTY'] }))
      return route.fallback()
    }
  )
}

/** The page's controls under 48 dp, with the area drawn around a small one, or cut by an edge. */
const misfits = (page: Page) =>
  page.evaluate(() => {
    const beyond = (value: string) => (value.endsWith('px') ? Math.max(0, -Number.parseFloat(value)) : 0)
    const found: string[] = []
    const main = document.querySelector('main') as HTMLElement
    for (const el of main.querySelectorAll<HTMLElement>('a[href], button, input, [role=combobox]')) {
      const box = el.getBoundingClientRect()
      if (box.width < 2) continue
      const area = getComputedStyle(el, '::after')
      const drawn = area.content !== 'none' && area.position === 'absolute'
      const width = box.width + (drawn ? beyond(area.left) + beyond(area.right) : 0)
      const height = box.height + (drawn ? beyond(area.top) + beyond(area.bottom) : 0)
      const name = (el.getAttribute('aria-label') || el.innerText || el.id).trim()
      if (Math.min(width, height) < 47.5) found.push(`${name}: ${Math.round(width)} x ${Math.round(height)}`)
      if (box.left < 0 || box.right > document.documentElement.clientWidth)
        found.push(`${name}: from ${Math.round(box.left)} to ${Math.round(box.right)}`)
    }
    return found
  })

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
])
  test.describe(`a tool's figures on the phone, ${screen.name}`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      deviceScaleFactor: 2,
      hasTouch: true,
      isMobile: true,
    })
    for (const { path, ready } of [
      { path: '/sector-rotation', ready: 'Remove Healthcare' },
      { path: '/strikeprofile', ready: /^Copy/ },
    ])
      test(`${path} fits, and a thumb can press all of it`, async ({ page }, info) => {
        if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
        await serve(page)
        await page.goto(path)
        await expect(page.getByRole('main').getByRole('button', { name: ready }).first()).toBeVisible({
          timeout: 20_000,
        })
        await info.attach('page', { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' })
        expect(await misfits(page)).toEqual([])
        expect(
          await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth),
          'sideways scroll'
        ).toBeLessThanOrEqual(0)
        if (path === '/sector-rotation') {
          const days = page.getByRole('main').locator('td span', { hasText: /^Days \d+$/ })
          await expect(days).toHaveCount(SECTORS.length)
          for (const day of await days.all())
            expect((await day.boundingBox())?.height, 'on one line').toBeLessThan(screen.larger ? 27 : 24)
        }
      })
  })

/** OpenAlgo with nothing in it: the answer of the longest address a request begins with. */
async function serveEmpty(page: Page) {
  await page.route(
    (url) => !/\.\w+$/.test(url.pathname) && !url.pathname.startsWith('/@'),
    (route) => {
      const request = route.request()
      if (request.resourceType() === 'document') return route.fallback()
      const { pathname } = new URL(request.url())
      if (pathname.startsWith('/socket.io')) return route.abort()
      const [, answer] =
        Object.entries({ ...EMPTY, ...FRAME })
          .filter(([each]) => pathname === each || pathname.startsWith(each))
          .sort(([a], [b]) => b.length - a.length)[0] ?? []
      return route.fulfill(answer === undefined ? notHere() : json(answer))
    }
  )
}

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
])
  test.describe(`a page with nothing in it, ${screen.name}`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      deviceScaleFactor: 2,
      hasTouch: true,
      isMobile: true,
    })
    // Its buttons were as wide as their word, and one that opens a menu kept its 32 px.
    test("the Agent's automations: every control is 48 dp, whatever its word", async ({ page }) => {
      if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serveEmpty(page)
      await page.goto('/agent/automations')
      await expect(page.getByRole('button', { name: 'New automation' })).toBeVisible({ timeout: 20_000 })
      expect(await misfits(page)).toEqual([])
      // Next to nothing is written on them now: CI's narrower letters had made Retry 47 px wide.
      await page.addStyleTag({ content: '[data-agent-page] :is(button, a) { font-size: 1px !important; }' })
      expect(await misfits(page), 'as wide as its word').toEqual([])
    })

    for (const [path, ready, whole] of [
      ['/logs/security', 'No banned IPs', '[role=tab]'],
      ['/logs/traffic', 'No traffic logs found', 'span:text-is("Total Requests")'],
      ['/admin/diagnostics', 'No errors recorded', 'button:has-text("Download")'],
      ['/admin/remote-mcp', 'Remote MCP enabled', ''],
      ['/historify', 'No symbols in the download list', ''],
      ['/portfolio-backtester', 'Portfolio Holdings', 'input[value="NIFTYBEES"]'],
      ['/oirange', 'Min Strike', 'input[type=number]'],
    ])
      test(`${path} fits`, async ({ page }, info) => {
        if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
        await serveEmpty(page)
        await page.goto(path)
        await expect(page.getByText(ready, { exact: false }).first()).toBeAttached({ timeout: 20_000 })
        await info.attach('page', { body: await page.screenshot(), contentType: 'image/png' })
        expect(
          await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth),
          'sideways scroll'
        ).toBeLessThanOrEqual(0)
        const boxes = await page.locator('[role=switch]:visible, [role=checkbox]:visible').evaluateAll((all) =>
          all.map((el) => {
            const box = el.getBoundingClientRect()
            const area = getComputedStyle(el, '::after')
            const grown = area.content === 'none' ? 0 : -Number.parseFloat(area.top) - Number.parseFloat(area.bottom)
            const named = el.getAttribute('aria-label') || (el as HTMLButtonElement).labels?.[0]?.textContent
            return { name: named || 'no name', high: Math.round(box.height + grown) }
          })
        )
        expect(boxes.filter(({ name, high }) => name === 'no name' || high < 48)).toEqual([])
        // Nothing of these is cut: a tab, a label, a button on the edge, a name of nine letters.
        if (whole)
          expect(
            await page.locator(whole).evaluateAll((all) =>
              all
                .filter((el) => {
                  const { left, right, width } = el.getBoundingClientRect()
                  const narrow = el instanceof HTMLInputElement && width < 60
                  return el.scrollWidth > el.clientWidth + 1 || left < 0 || right > innerWidth + 1 || narrow
                })
                .map((el) => el.textContent || (el as HTMLInputElement).value || el.tagName)
            )
          ).toEqual([])
      })
  })
