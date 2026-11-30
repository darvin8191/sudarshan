/**
 * M9.20 GA7.8b: a screen's After entry tab on a phone upright (360 x 800) and on its side
 * (800 x 360), in a real browser. Every REST call is answered here and the socket is refused, so
 * nothing reaches the screener service, Upstox, NSE or Telegram. Every name and figure is
 * synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-screener-returns.spec.ts
 *
 * Each screen asserts: the four tabs fit, no sideways scroll; every chip, switch and tab at least
 * 48 x 48 CSS px; every up or down figure carries its sign, never colour alone; the tab never says
 * "Real-time"; the warning that this is not a backtest; the cards one under another upright and
 * two side by side on its side; and the earlier entries' switch reading its own figures.
 */
import { expect, type Page, test } from '@playwright/test'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

const DAY = '2026-11-25'
const NOW = Date.parse(`${DAY}T14:02:00+05:30`)
const at = (hhmm: string) => Date.parse(`${DAY}T${hhmm}:05+05:30`)

const NONE = { late: 0, after_close: 0, paused: 0, no_price: 0, no_bars: 0, next_day: 0 }
const SPEC = {
  schema: 1,
  name: 'Above hundred',
  universe: { kind: 'fno_stocks' },
  run: { on: 'close', tf: 15 },
  where: { id: 'c1', left: { field: 'close', tf: 15 }, op: 'gt', right: { num: '100' } },
}
const SCREEN = {
  id: 4,
  version: 3,
  name: 'Above hundred',
  status: 'active',
  status_reason: null,
  where: 'F&O stocks · 15-min',
  spec: SPEC,
  matches: 6,
  entered_today: 2,
  added_count: 4,
  target_name: null,
  next_check: 'next check 14:15',
  list_id: null,
  last_run_id: 70,
  updated_at: NOW - 86_400_000,
  alerts: 'Alerts on',
  alerts_paused: false,
  unseen_alerts: 0,
}

function horizon(key: string, minutes: number | null, extra: Record<string, unknown>) {
  return {
    key, minutes, n: 0, rose: 0, fell: 0, flat: 0, average: null, median: null, p25: null,
    p75: null, missed: NONE, pending: 0, note: 'None measured.', ...extra,
  }
}

function answer(all: boolean) {
  const rows = [
    ['STOCKA', '10:15', 142825, ['0.52', '1.10', '-0.20', null, null], ['close']],
    ['STOCKB', '11:00', 98510, ['-0.35', '0.00', '0.85', '1.40', '-0.62'], []],
    ['NIFTY24NOV2625900CE', '13:30', 13350, ['2.25', null, null, null, null], ['3', '5', '10', 'close']],
  ] as const
  return {
    screen_id: 4,
    days: 30,
    all,
    tf: '15',
    from_session: 20261103,
    to_session: 20261125,
    sessions: all ? 15 : 12,
    entries: all ? 27 : 18,
    counting_since: 20261101,
    rule_since: 20261112,
    earlier: 9,
    horizons: [
      horizon('1', 15, { n: 18, rose: 12, fell: 5, flat: 1, average: '0.42', median: '0.31', p25: '-0.20', p75: '0.95', note: 'Few entries: a rough guide only.' }),
      horizon('3', 45, { n: 16, rose: 9, fell: 6, flat: 1, average: '0.18', median: '0.12', p25: '-0.41', p75: '0.77', missed: { ...NONE, late: 1, after_close: 1 }, note: 'Few entries: a rough guide only.' }),
      horizon('5', 75, { n: 6, rose: 3, fell: 2, flat: 1, missed: { ...NONE, after_close: 11, paused: 1 }, note: '6 measured: too few to work out a rate.' }),
      horizon('10', 150, { n: 0, missed: { ...NONE, after_close: 16 }, pending: 2 }),
      horizon('close', null, { n: 15, rose: 7, fell: 8, average: '-0.08', median: '-0.11', p25: '-0.66', p75: '0.53', pending: 3, note: 'Few entries: a rough guide only.' }),
    ],
    rows: rows.map(([symbol, hhmm, price, moves, pending], index) => ({
      entry_id: 30 - index,
      session: 20261125,
      at: at(hhmm),
      symbol,
      exchange: symbol.startsWith('NIFTY') ? 'NFO' : 'NSE',
      price,
      moves: { '1': moves[0], '3': moves[1], '5': moves[2], '10': moves[3], close: moves[4] },
      pending,
    })),
    words: {
      title: 'How entries moved after they entered',
      sample: all
        ? 'From 27 entries on 15 sessions, 3 Nov to 25 Nov 2026.'
        : 'From 18 entries since its conditions changed (12 Nov). Earlier: 9 more.',
      caution:
        "Not a backtest: this screen's own entries as they happened, measured from the price at its check, before charges and slippage. Past moves do not say what comes next.",
      line: "Worked out at 14:02 from the screener's own prices.",
    },
  }
}

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const ok = (data: unknown) => json({ status: 'success', enabled: true, data })

const caught = { outside: [] as string[], asked: [] as string[] }
test.beforeEach(() => {
  caught.outside = []
  caught.asked = []
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
})

async function serve(page: Page) {
  await page.clock.install({ time: NOW })
  page.on('request', (request) => {
    const url = new URL(request.url())
    if (url.hostname !== '127.0.0.1') caught.outside.push(url.href)
  })
  const answers: Record<string, (url: URL) => ReturnType<typeof json>> = {
    '/auth/session-status': () =>
      json({
        status: 'success', authenticated: true, logged_in: true, broker: 'upstox', user: 'owner',
        api_key: 'test-key', broker_session_expired: false, active_sessions: 1,
      }),
    '/auth/csrf-token': () => json({ csrf_token: 'test' }),
    '/auth/app-info': () => json({ status: 'success', data: {} }),
    '/auth/analyzer-mode': () => json({ status: 'success', data: { analyze_mode: true } }),
    '/api/broker/capabilities': () =>
      json({ status: 'success', data: { broker_type: 'equity', leverage_config: false } }),
    '/api/master-contract/status': () => json({ status: 'success', total_symbols: 120345 }),
    '/sudarshan/risk/state': () => json({ status: 'success', data: { stage: 'off' } }),
    '/sudarshan/screener/api/state': () =>
      ok({
        enabled: true,
        engine: { state: 'closed', line: 'Market closed', real_time: false, next_at: null },
        screens: [SCREEN],
        limits: { active: 12, active_used: 1, max_keys: 320 },
        last_run_id: 70,
        server_time: NOW,
      }),
    '/sudarshan/screener/api/screens/4/returns': (url) => {
      caught.asked.push(url.search)
      return ok(answer(url.searchParams.get('all') === '1'))
    },
    '/sudarshan/screener/api/alerts/seen': () => ok({ seen: 0, unseen_alerts: 0 }),
  }
  await page.route(
    (url) => /^\/(api|auth|sudarshan|admin|socket\.io)\//.test(url.pathname),
    (route) => {
      const url = new URL(route.request().url())
      if (url.pathname.startsWith('/socket.io/')) return route.abort()
      const found = answers[url.pathname]
      return route.fulfill(found ? found(url) : json({ status: 'error', message: 'not here' }, 404))
    }
  )
  await page.goto('/screener?screen=4&tab=returns')
  await page.clock.resume()
  await expect(page.getByRole('heading', { name: 'How entries moved after they entered' })).toBeVisible()
}

/** Sideways scroll, small targets and figures in colour alone, as the phone draws them. */
async function checks(page: Page) {
  return page.evaluate(() => {
    const panel = document.querySelector('[data-returns]') as HTMLElement
    const small: string[] = []
    for (const el of document.querySelectorAll<HTMLElement>(
      '[data-returns] button, [role="tablist"][aria-label="Screen"] button'
    )) {
      const box = el.getBoundingClientRect()
      if (box.width < 47.5 || box.height < 47.5) {
        small.push(`${el.textContent?.trim()} ${box.width}x${box.height}`)
      }
    }
    const figures = [
      ...panel.querySelectorAll<HTMLElement>('[class*="--up)"], [class*="--down)"]'),
    ].filter((el) => el.textContent?.trim())
    const doc = document.documentElement
    const tabs = document.querySelector('[role="tablist"][aria-label="Screen"]') as HTMLElement
    return {
      sideways: doc.scrollWidth > doc.clientWidth,
      tabsFit: tabs.scrollWidth <= tabs.clientWidth && tabs.getBoundingClientRect().right <= doc.clientWidth,
      small,
      figures: figures.length,
      colourOnly: figures.filter((el) => !/^[+−]/.test(el.textContent ?? '')).map((el) => el.textContent),
      realTime: /real-time/i.test(panel.textContent ?? ''),
      columns: [...panel.querySelectorAll<HTMLElement>('[data-horizon]')].map((card) =>
        Math.round(card.getBoundingClientRect().left)
      ),
    }
  })
}

for (const shape of [
  { name: 'a phone upright', width: 360, height: 800, columns: 1 },
  { name: 'a phone on its side', width: 800, height: 360, columns: 2 },
]) {
  test.describe(`the After entry tab on ${shape.name}`, () => {
    test.use({
      viewport: { width: shape.width, height: shape.height },
      deviceScaleFactor: 3,
      hasTouch: true,
      isMobile: true,
    })

    test('fits, says what it is and is not, and signs every figure', async ({ page }) => {
      await serve(page)
      const tabs = page.getByRole('tablist', { name: 'Screen' }).getByRole('tab')
      await expect(tabs).toHaveText(['Results', 'History', 'After entry', 'Edit'])
      await expect(page.getByRole('tab', { name: 'After entry' })).toHaveAttribute(
        'aria-selected',
        'true'
      )
      await expect(
        page.getByText('From 18 entries since its conditions changed (12 Nov). Earlier: 9 more.')
      ).toBeVisible()
      await expect(page.getByText(/^Not a backtest:/)).toBeVisible()
      const first = page.getByRole('region', { name: 'After 1 candle (15 min)' })
      await expect(first).toContainText('Rose 12 · Fell 5 · Unchanged 1 (of 18)')
      await expect(first).toContainText('Middle half: −0.20% to +0.95%')
      await expect(page.getByRole('region', { name: 'After 5 candles (1 h 15 min)' })).toContainText(
        '6 measured: too few to work out a rate.'
      )
      await expect(page.locator('[data-entry="30"]')).toContainText('STOCKA · 25 Nov 10:15 · ₹1,428.25')

      const found = await checks(page)
      expect(found.sideways, 'the page scrolls sideways').toBe(false)
      expect(found.tabsFit, 'the four tabs do not fit').toBe(true)
      expect(found.small, 'a target under 48 x 48').toEqual([])
      expect(found.figures).toBeGreaterThan(10)
      expect(found.colourOnly, 'a figure in colour alone').toEqual([])
      expect(found.realTime, 'the tab says Real-time').toBe(false)
      expect(new Set(found.columns).size).toBe(shape.columns)
      await page.screenshot({ path: test.info().outputPath(`returns-${shape.width}.png`), fullPage: true })
    })

    test('shows the earlier entries too when asked, with its own figures', async ({ page }) => {
      await serve(page)
      const earlier = page.getByRole('switch', { name: 'Show earlier entries too' })
      await expect(earlier).toHaveAttribute('aria-checked', 'false')
      await earlier.click()
      await expect(earlier).toHaveAttribute('aria-checked', 'true')
      await expect(page.getByText('From 27 entries on 15 sessions, 3 Nov to 25 Nov 2026.')).toBeVisible()
      expect(caught.asked).toEqual(['?days=30', '?days=30&all=1'])
      const found = await checks(page)
      expect(found.sideways).toBe(false)
    })
  })
}
