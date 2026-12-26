/**
 * M9.2 D4: giving a NIFTY list on a phone, in a real browser. From the preset that waits for it, the
 * owner chooses the file; the page says what the server found and what it did not, and what a screen
 * on it costs; it is kept with its day when he agrees. A file of something else says why.
 * At 360 x 800, 320 x 640 and with Larger text. Every request is answered here and the socket is
 * refused, so nothing reaches the screener service or Upstox; every share is invented.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-screener-lists.spec.ts
 */
import { expect, type Page, test } from '@playwright/test'
import { dashboard } from '../src/test/screener'
import { notHere, watchUnrouted } from './sd-routes'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

const NOW = Date.parse('2026-12-28T17:32:00+05:30')
const routes = watchUnrouted()

/** The service's sentences (words.py `list_line`, `list_found_lines`, `list_cost`). */
const NEW = '504 shares, list of 26 Dec 2026.'
const OLD =
  '201 shares, list of 1 May 2026. It is 241 days old, and NSE changes the index in March and September: give the new file.'
const FOUND = [
  "498 shares are on today's contract list.",
  'Not on it, so not looked at until they are: DUMMYABC01, DUMMYXYZ02, OLDNAME, M&MFIN-RE, SHARE001, SHARE002.',
  '2 lines without a readable symbol left out (lines 7, 212).',
  '1 line repeats a share; it counts once.',
]
const COST = [
  'A screen on this list checks once a day, after the close (16:05), on day and week candles. Its shares are not followed tick by tick: the screener follows 320 instruments at most, and your other screens need them.',
  "293 shares are no F&O stocks: while a screen uses the list, the evening's reading of earlier days takes up to half an hour longer. The first check that can judge them all is the day after.",
]
const STRANGE =
  'This file has 50 shares, and NIFTY 500 has about 500. Choose the file of the NIFTY 500.'
const WAITS =
  'Waits for the NIFTY 500 list of stocks: give its file below, under NIFTY lists. The same rule works on F&O stocks in a screen of your own.'
const SYMBOLS = Array.from({ length: 504 }, (_, n) => `SHARE${n}`)

const given = (kept: boolean) => [
  { id: 'NIFTY100', name: 'NIFTY 100', as_of: null, shares: null, old: false, line: 'No list yet.' },
  { id: 'NIFTY200', name: 'NIFTY 200', as_of: '2026-05-01', shares: 201, old: true, line: OLD },
  kept
    ? { id: 'NIFTY500', name: 'NIFTY 500', as_of: '2026-12-26', shares: 504, old: false, line: NEW }
    : { id: 'NIFTY500', name: 'NIFTY 500', as_of: null, shares: null, old: false, line: 'No list yet.' },
]

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const ok = (data: unknown) => json({ status: 'success', enabled: true, data })

/** What the page sent: the files looked at and the lists kept. */
const sent = { files: [] as Array<{ list: string | null; type: string; text: string }>, kept: [] as unknown[] }
test.beforeEach(() => {
  sent.files = []
  sent.kept = []
})

async function serve(page: Page, path: string, { larger = false } = {}) {
  await page.clock.install({ time: NOW })
  if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
  await routes.catchUnrouted(page)
  const answers: Record<string, () => ReturnType<typeof json>> = {
    '/auth/session-status': () =>
      json({
        status: 'success', authenticated: true, logged_in: true, broker: 'upstox', user: 'owner',
        api_key: 'test-key', broker_session_expired: false, active_sessions: 1,
      }),
    '/auth/csrf-token': () => json({ csrf_token: 'test' }),
    '/auth/app-info': () => json({ status: 'success', data: {} }),
    '/auth/analyzer-mode': () => json({ status: 'success', data: { analyze_mode: false } }),
    '/api/broker/capabilities': () =>
      json({ status: 'success', data: { broker_type: 'equity', leverage_config: false } }),
    '/api/master-contract/status': () => json({ status: 'success', total_symbols: 120345 }),
    '/sudarshan/risk/state': () => json({ status: 'success', data: { stage: 'off' } }),
    '/sudarshan/screener/api/state': () =>
      ok({
        enabled: true,
        engine: { state: 'closed', line: 'Market closed · next check tomorrow 09:20', real_time: false, next_at: null },
        screens: [],
        limits: { active: 12, active_used: 0, max_keys: 320 },
        last_run_id: 0,
        server_time: NOW,
      }),
    '/sudarshan/screener/api/dashboard': () => ok(dashboard([], { server_time: NOW })),
    '/sudarshan/screener/api/presets': () => {
      const kept = sent.kept.length > 0
      return ok({
        presets: [
          {
            key: 'volume_spike',
            name: 'Volume spike',
            about:
              'NIFTY 500 stocks whose volume for the day is at least twice its 20-day average and that closed above the previous close. Checked after the close.',
            usable: kept,
            where: 'NIFTY 500 · after the close',
            spec: null,
            reason: kept ? null : WAITS,
            list: kept ? null : 'NIFTY500',
          },
        ],
      })
    },
    '/sudarshan/screener/api/universes': () =>
      ok({
        universes: [{ kind: 'fno_stocks', label: 'F&O stocks', note: null }],
        given: given(sent.kept.length > 0),
      }),
    '/sudarshan/screener/api/breadth': () => ok({ at: null, line: null, figures: [] }),
    '/sudarshan/watchlists/api/lists': notHere,
    '/admin/api/holidays': notHere,
    '/admin/api/timings': notHere,
    '/api/websocket/config': notHere,
    '/api/v1/multiquotes': notHere,
    '/trading/api/watchlists': notHere,
  }
  await page.route(
    (url) => /^\/(api|auth|sudarshan|admin|trading\/api|socket\.io)\//.test(url.pathname),
    (route) => {
      const request = route.request()
      const { pathname, searchParams } = new URL(request.url())
      if (pathname.startsWith('/socket.io/')) return route.abort()
      if (pathname === '/sudarshan/screener/api/lists/check') {
        const text = request.postData() ?? ''
        sent.files.push({ list: searchParams.get('list'), type: request.headers()['content-type'], text })
        if (text.includes('SHORT'))
          return route.fulfill(json({ status: 'error', error: { code: 'bad_request', message: STRANGE } }, 400))
        return route.fulfill(
          ok({
            list: 'NIFTY500', name: 'NIFTY 500', symbols: SYMBOLS, found: 498, missing: ['DUMMYABC01'],
            lines: FOUND, cost: COST, today: '2026-12-28',
            kept: given(text.includes('OLDER'))[2],
          })
        )
      }
      if (pathname === '/sudarshan/screener/api/lists') {
        sent.kept.push(request.postDataJSON())
        return route.fulfill(ok({ given: given(true) }))
      }
      const found = answers[pathname]
      return found ? route.fulfill(found()) : routes.refuse(route)
    }
  )
  await page.goto(path)
  await page.clock.resume()
}

/** Sideways scroll, targets under 48 x 48, text cut off: in the page or in the sheet over it. */
const faults = (page: Page) =>
  page.evaluate(() => {
    const doc = document.documentElement
    const inSheet = document.querySelector<HTMLElement>('[role="dialog"]')
    const area = inSheet ?? document.querySelector<HTMLElement>('main') ?? doc
    const found: string[] = []
    if (doc.scrollWidth > doc.clientWidth) found.push(`sideways ${doc.scrollWidth} in ${doc.clientWidth}`)
    if (inSheet && inSheet.scrollWidth > inSheet.clientWidth) found.push('the sheet scrolls sideways')
    for (const el of area.querySelectorAll<HTMLElement>('button, select, input:not([type="file"])')) {
      const box = el.getBoundingClientRect()
      if (box.width === 0) continue
      if (box.width < 47.5 || box.height < 47.5)
        found.push(`small: ${el.textContent?.trim() || el.getAttribute('aria-label')} ${box.width}x${box.height}`)
      if (box.right > doc.clientWidth + 0.5) found.push(`past the edge: ${el.textContent?.trim()}`)
    }
    for (const el of area.querySelectorAll<HTMLElement>('p, li, dd, dt, span, h1, h2')) {
      if (el.clientWidth <= 1) continue // said to a screen reader alone
      if (el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).overflow !== 'visible')
        found.push(`cut: ${el.textContent?.trim().slice(0, 40)}`)
    }
    return found
  })

async function choose(page: Page, name: string, text: string) {
  const button = page.getByRole('button', { name: `Choose the file of ${name}` })
  await expect(button).toBeVisible()
  await page.waitForTimeout(600) // the sheet lets no tap through for half a second
  const chooser = page.waitForEvent('filechooser')
  await button.click()
  await (await chooser).setFiles({ name: 'list.csv', mimeType: 'text/csv', buffer: Buffer.from(text) })
}

const SCREENS = [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640', width: 320, height: 640, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]

for (const screen of SCREENS) {
  test.describe(`a NIFTY list at ${screen.name}`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      deviceScaleFactor: 2,
      hasTouch: true,
      isMobile: true,
    })

    test('is given from the preset that waits for it, and kept when he agrees', async ({ page }, info) => {
      await serve(page, '/screener?tab=library', screen)
      const card = page.locator('[data-nifty-lists]')
      await expect(card).toContainText(OLD)
      await card.scrollIntoViewIfNeeded()
      await page.screenshot({ path: info.outputPath('library.png') })
      expect(await faults(page)).toEqual([])

      await page.getByRole('button', { name: 'Give the list' }).click()
      await expect(page.getByRole('dialog')).toContainText('SUDARSHAN downloads none of these')
      await page.waitForTimeout(600)
      await page.screenshot({ path: info.outputPath('pick.png') })
      expect(await faults(page)).toEqual([])

      const text = 'Company Name,Industry,Symbol,Series,ISIN Code\nInvented Ltd.,Made up,SHARE0,EQ,INE000A01010\n'
      await choose(page, 'NIFTY 500', text)
      await expect(page.locator('[data-found]')).toContainText(FOUND[0])
      expect(sent.files).toEqual([{ list: 'NIFTY500', type: 'application/octet-stream', text }])
      expect(sent.kept).toEqual([])
      await page.waitForTimeout(600)
      await page.screenshot({ path: info.outputPath('found.png') })
      expect(await faults(page)).toEqual([])
      const keep = page.getByRole('button', { name: 'Keep this list' })
      await keep.scrollIntoViewIfNeeded()
      await expect(keep).toBeInViewport()
      await page.getByLabel('Downloaded on').fill('2026-12-26')
      await page.screenshot({ path: info.outputPath('keep.png') })
      await keep.click()

      await expect(page.getByRole('dialog')).toHaveCount(0)
      expect(sent.kept).toEqual([{ list: 'NIFTY500', symbols: SYMBOLS, as_of: '2026-12-26' }])
      await expect(card).toContainText(NEW)
      await expect(page.getByRole('button', { name: 'Give the list' })).toHaveCount(0)
      await expect(page.getByRole('button', { name: 'Use this' })).toBeVisible()
    })

    test('a file older than the list that is here says so before he agrees', async ({ page }, info) => {
      await serve(page, '/screener?tab=library&sheet=lists', screen)
      await choose(page, 'NIFTY 500', 'Symbol\nOLDER\n')
      await expect(page.locator('[data-found]')).toBeVisible()
      await page.getByLabel('Downloaded on').fill('2026-10-05')
      const older = page.locator('[data-older]')
      await expect(older).toContainText('This file is older than the list that is here')
      const keep = page.getByRole('button', { name: 'Keep the older list' })
      await keep.scrollIntoViewIfNeeded()
      await expect(older).toBeInViewport()
      await page.waitForTimeout(600)
      await page.screenshot({ path: info.outputPath('older.png') })
      expect(await faults(page)).toEqual([])
      expect(sent.kept).toEqual([])
    })

    test('the file of another index says so, with the ways on in sight', async ({ page }, info) => {
      await serve(page, '/screener?tab=library&sheet=lists', screen)
      await choose(page, 'NIFTY 500', 'Symbol\nSHORT\n')
      const alert = page.getByRole('dialog').getByRole('alert')
      await expect(alert).toHaveText(STRANGE)
      await expect(alert).toBeInViewport()
      await page.waitForTimeout(600)
      await page.screenshot({ path: info.outputPath('refused.png') })
      expect(await faults(page)).toEqual([])
      expect(sent.kept).toEqual([])
    })
  })
}
