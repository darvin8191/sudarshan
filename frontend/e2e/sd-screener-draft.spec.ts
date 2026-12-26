/**
 * D35: a drafted screen on a phone, in a real browser: the assistant's link opens the Screener page
 * with the rule builder filled in, a draft can be pasted, one that does not fit says why, and nothing
 * is saved before Save. And D4: under the candle chips the builder says what minute candles rest on.
 * At 360 x 800, 320 x 640 and with Larger text. Every request is answered here and the socket is
 * refused, so nothing reaches the screener service, Upstox or Telegram; every screen is invented.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-screener-draft.spec.ts
 */
import { readFileSync } from 'node:fs'
import { expect, type Page, test } from '@playwright/test'
import { dashboard } from '../src/test/screener'
import { notHere, watchUnrouted } from './sd-routes'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

const NOW = Date.parse('2026-12-28T10:32:00+05:30')
const routes = watchUnrouted()
/** The link's letters as the server packs them (sudarshan/assistant/draftlink.py). */
const { letters, draft } = JSON.parse(
  readFileSync('../sudarshan/assistant/tests/vectors/draft_links.json', 'utf-8')
).cases[0] as { letters: string; draft: { name: string } }

const value = (extra: object) => ({ tf: 15, at: 0, ...extra })
/** The draft as the service's compiler gives it back. */
const CHECKED = {
  schema: 1,
  name: draft.name,
  universe: { kind: 'fno_stocks' },
  run: { on: 'close', tf: 15 },
  where: {
    all: [
      {
        id: 'c1', on: true, left: value({ field: 'close' }), op: 'crosses_above',
        right: value({ ind: 'highest', p: { length: 20, source: 'high' }, out: 'value', at: { ago: 1 } }),
      },
      {
        id: 'c2', on: true, left: value({ field: 'volume' }), op: 'gt',
        right: { math: 'mul', args: [value({ ind: 'sma', p: { length: 20, source: 'volume' }, out: 'value' }), { num: '2' }] },
      },
      {
        id: 'c3', on: true, left: value({ ind: 'rsi', p: { length: 14 }, out: 'value' }), op: 'between',
        args: { low: '50', high: '75' },
      },
    ],
  },
  rank: { by: { field: 'change_pct', tf: 'D', at: 0 }, order: 'desc' },
  target: null,
  alerts: {
    on: true, min_matches: 1, unique_per_day: true, skip_zero: true, tell_exits: false,
    after_trigger: 'continue', cooldown_runs: 0, max_per_day_per_symbol: 3, channels: null,
    columns: ['ltp', 'change_pct'],
  },
}
const REFUSAL =
  'EMA 500 on 240-min candles needs 1500 candles of history before it is ready; the screener keeps 180. Use a shorter length or a smaller timeframe.'
/** The service's longest sentences (words.py `rests_words`). */
const PAST = {
  on: true,
  sessions_15: 90,
  words: {
    quarter:
      "For shares and indices it goes on from the 15-minute candles of the last 90 sessions, so it is ready at the day's first candle. A share first followed during the day starts from that day's own candles.",
    other:
      "Candles of this size start afresh each morning: earlier days are kept in candles of 15 minutes. For a line that is ready at the day's first candle, pick 15, 30 or 60 minutes.",
  },
}

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const ok = (data: unknown) => json({ status: 'success', enabled: true, data })

/** What the page sent: the drafts checked, and every address it asked for. */
const sent = { previews: [] as unknown[], saves: [] as unknown[], urls: [] as string[] }
test.beforeEach(() => {
  sent.previews = []
  sent.saves = []
  sent.urls = []
})

async function serve(page: Page, path: string, { larger = false, refused = false } = {}) {
  await page.clock.install({ time: NOW })
  page.on('request', (request) => sent.urls.push(request.url()))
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
        engine: { state: 'real_time', line: 'Real-time · next check 10:45', real_time: true, next_at: null },
        screens: [],
        limits: { active: 12, active_used: 0, max_keys: 320 },
        last_run_id: 0,
        server_time: NOW,
        past: PAST,
      }),
    '/sudarshan/screener/api/dashboard': () => ok(dashboard([], { server_time: NOW })),
    '/sudarshan/screener/api/universes': () =>
      ok({ universes: [{ kind: 'fno_stocks', label: 'F&O stocks', note: null }] }),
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
      const { pathname } = new URL(request.url())
      if (pathname.startsWith('/socket.io/')) return route.abort()
      if (pathname === '/sudarshan/screener/api/preview') {
        sent.previews.push(request.postDataJSON())
        if (refused)
          return route.fulfill(
            json({ status: 'error', error: { code: 'refused', message: REFUSAL, field: 'c1.left' } }, 422)
          )
        return route.fulfill(
          ok({
            label: 'Preview on the 10:15 to 10:30 candle, not saved', count: 3, first: [],
            not_checked: { count: 0, reasons: [] }, spec: CHECKED,
          })
        )
      }
      if (pathname === '/sudarshan/screener/api/screens') sent.saves.push(request.postDataJSON())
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
    for (const el of area.querySelectorAll<HTMLElement>('button, textarea, select, input[type="text"]')) {
      const box = el.getBoundingClientRect()
      if (box.width === 0) continue
      if (box.width < 47.5 || box.height < 47.5)
        found.push(`small: ${el.textContent?.trim() || el.getAttribute('aria-label')} ${box.width}x${box.height}`)
      if (box.right > doc.clientWidth + 0.5) found.push(`past the edge: ${el.textContent?.trim()}`)
    }
    for (const el of area.querySelectorAll<HTMLElement>('p, output, h1, h2')) {
      if (el.clientWidth <= 1) continue // said to a screen reader alone
      if (el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).overflow !== 'visible')
        found.push(`cut: ${el.textContent?.trim().slice(0, 40)}`)
    }
    return found
  })

const SCREENS = [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640', width: 320, height: 640, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]

for (const screen of SCREENS) {
  test.describe(`a drafted screen at ${screen.name}`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      deviceScaleFactor: 2,
      hasTouch: true,
      isMobile: true,
    })

    test('the link fills in the builder; the draft is in no address asked for, and is not saved', async ({
      page,
    }, info) => {
      await serve(page, `/screener?new=1#draft=${letters}`, screen)
      await expect(page.locator('[data-from-draft]')).toBeInViewport()
      await expect(page.locator('[data-from-draft]')).toContainText('nothing is saved until you press Save')
      await expect(page.getByLabel('Name')).toHaveValue(draft.name)
      await expect(page.locator('[data-clause]')).toHaveCount(3)
      expect(sent.previews).toEqual([{ spec: draft }])
      expect(sent.saves).toEqual([])
      expect(sent.urls.filter((url) => url.includes(letters.slice(0, 30)))).toEqual([])
      await page.screenshot({ path: info.outputPath('link.png') })
      await page.screenshot({ path: info.outputPath('link-page.png'), fullPage: true })
      expect(await faults(page)).toEqual([])

      // what a condition on 15-minute candles rests on, where it is built
      await page.locator('[data-clause="c3"]').getByRole('button', { name: /^Value: RSI/ }).click()
      const note = page.locator('[data-past-note]')
      await expect(note).toHaveText(PAST.words.quarter)
      await note.scrollIntoViewIfNeeded()
      await page.waitForTimeout(600) // the sheet lets no tap through for half a second
      await page.screenshot({ path: info.outputPath('note.png') })
      expect(await faults(page)).toEqual([])
      await page.getByRole('button', { name: '5 min', exact: true }).click()
      await expect(note).toHaveText(PAST.words.other)
      expect(await faults(page)).toEqual([])
    })

    test('a draft that does not fit says why, with the ways on in sight', async ({ page }, info) => {
      await serve(page, `/screener?new=1#draft=${letters}`, { ...screen, refused: true })
      const alert = page.getByRole('alert').filter({ hasText: 'This draft does not fit' })
      await expect(alert).toContainText(REFUSAL)
      await expect(page.getByLabel('Name')).toHaveCount(0)
      await expect(page.getByRole('button', { name: 'Paste a draft' })).toBeInViewport()
      await expect(page.getByRole('button', { name: 'Start with a blank one' })).toBeInViewport()
      await page.screenshot({ path: info.outputPath('refused.png') })
      expect(await faults(page)).toEqual([])
    })

    test('a draft is pasted into the new screen, over whatever was there', async ({ page }, info) => {
      await serve(page, '/screener?new=1', screen)
      await page.getByRole('button', { name: 'Paste a draft' }).click()
      const box = page.getByLabel('The draft')
      await expect(box).toBeVisible()
      await page.waitForTimeout(600)
      await box.fill(`Here is your screen:\n${JSON.stringify(draft)}`)
      await expect(page.getByRole('button', { name: 'Check it and fill it in' })).toBeInViewport()
      await page.screenshot({ path: info.outputPath('paste.png') })
      expect(await faults(page)).toEqual([])
      await page.getByRole('button', { name: 'Check it and fill it in' }).click()
      await expect(page.locator('[data-from-draft]')).toBeVisible()
      await expect(page.getByLabel('Name')).toHaveValue(draft.name)
      expect(sent.previews.at(-1)).toEqual({ spec: draft })
      expect(sent.saves).toEqual([])
    })
  })
}
