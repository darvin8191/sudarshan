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
import type { WidgetCard } from '../src/sudarshan/screener/types'
import { dashboard, resultRow, runRow, widgetCard } from '../src/test/screener'
import { notHere, watchUnrouted } from './sd-routes'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

const DAY = '2026-11-25'
const NOW = Date.parse(`${DAY}T14:02:00+05:30`)

/** GA12: a request to the app's server that no fixture here answers fails the test. */
const routes = watchUnrouted()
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
      line: "Worked out at 14:02 on Wed 25 Nov from the screener's own prices.",
    },
  }
}

/** The answer while past days are kept (M9.20 D4): the sessions after each entry, and NIFTY 50. */
function withSessions() {
  const base = answer(false)
  const none = { no_price: 0, split: 0, no_days: 0 }
  const later = [
    { sessions: 1, n: 17, rose: 11, fell: 6, average: '0.74', median: '0.55', p25: '-0.62', p75: '1.85',
      note: 'Few entries: a rough guide only.', index: { n: 17, average: '-0.18', ahead: 12 } },
    { sessions: 2, n: 14, rose: 8, fell: 6, average: '0.91', median: '0.66', p25: '-1.10', p75: '2.40', pending: 3,
      note: 'Few entries: a rough guide only.', index: { n: 14, average: '0.22', ahead: 9 } },
    { sessions: 3, n: 9, rose: 5, fell: 4, pending: 8, note: '9 measured: too few to work out a rate.',
      index: { n: 9, average: null, ahead: 5 } },
    { sessions: 5, n: 0, pending: 16, missed: { ...none, split: 1, no_days: 1 } },
  ]
  return {
    ...base,
    horizons: [
      ...base.horizons,
      ...later.map((each) => horizon(`s${each.sessions}`, null, { missed: none, ...each })),
    ],
    rows: base.rows.map((row) => ({
      ...row,
      moves: { ...row.moves, s1: '1.40', s2: '-0.85', s3: null, s5: null },
      pending: [...row.pending, 's3', 's5'],
    })),
    words: {
      ...base.words,
      sessions:
        "After 1, 2, 3 and 5 sessions: to that day's close; a holiday is no session. NIFTY 50 is measured from the same moment to the same close.",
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
/** What the page's home says of the F&O stocks (words.py `breadth_line`), both halves counted. */
const BREADTH_LINE =
  "F&O breadth at 14:01: 128 of 205 above VWAP, 117 above yesterday's close · 34 of 207 in long build-up, 22 in short build-up"
test.beforeEach(() => {
  caught.outside = []
  caught.asked = []
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
})

/**
 * Review L5: the Results tab's rows, two long share names with a chip and two options, priced at
 * the run (in paise, as results come) since no tick comes here.
 */
const NEW_CHIP = { kind: 'new', text: 'New', icon: 'circle-plus', tone: 'brand', name: 'New in this run', note: '' }
function results() {
  const rows = [
    ['BAJAJ-AUTO', 'NSE', NEW_CHIP, 'RSI 61.2 · OI +4.1%', 941_250, 1.84],
    ['BAJAJFINSV', 'NSE', NEW_CHIP, 'RSI 58.7 · OI +2.9%', 201_135, -0.62],
    ['BANKNIFTY30DEC2658500PE', 'NFO', null, 'OI +12.4%', 104_825, 4.55],
    ['NIFTY24NOV2625900CE', 'NFO', null, 'OI +8.0%', 13_350, 10.88],
  ] as const
  return {
    screen_id: 4,
    run: {
      id: 70, screen_id: 4, at: NOW - 120_000, candle: '13:45 to 14:00', matches: 4, entered: 2,
      exited: 0, marks: [],
    },
    rows: rows.map(([symbol, exchange, chip, values, ltp, change], index) => ({
      member_id: 100 + index, symbol, exchange, rank: index + 1, values, forming: false, chip,
      ltp, change_pct: change,
    })),
    not_checked: { count: 0, reasons: [] },
    ex_dates: null,
  }
}

async function serve(
  page: Page,
  {
    tab = 'returns',
    widgets = [],
    past = false,
  }: {
    tab?: 'returns' | 'results' | 'run' | 'home'
    /** M9.20 D4: past days are switched on. */
    past?: boolean
    /** N16.4: the widgets the dashboard holds, for the home. */
    widgets?: WidgetCard[]
  } = {}
) {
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
      return ok(past ? withSessions() : answer(url.searchParams.get('all') === '1'))
    },
    '/sudarshan/screener/api/alerts/seen': () => ok({ seen: 0, unseen_alerts: 0 }),
    '/sudarshan/screener/api/screens/4/results': () => ok(results()),
    '/sudarshan/screener/api/screens/4/runs': () => ok({ runs: [results().run], more: false }),
    '/sudarshan/screener/api/runs/70': () => ok({ ...results(), values_note: null }),
    '/sudarshan/screener/api/dashboard': () =>
      ok(dashboard(widgets, { version: widgets.length > 0 ? 3 : 0, suggested: false, server_time: NOW })),
    // SUDARSHAN M9.9: the F&O breadth, at its longest, on the page's home.
    '/sudarshan/screener/api/breadth': () => ok({ at: NOW - 60_000, line: BREADTH_LINE, figures: [] }),
    // GA12: read by this screen and left unanswered here on purpose, as before; listed so a new read fails.
    '/admin/api/holidays': notHere,
    '/admin/api/timings': notHere,
    '/api/websocket/config': notHere,
    '/api/v1/multiquotes': notHere,
  }
  await page.route(
    (url) => /^\/(api|auth|sudarshan|admin|socket\.io)\//.test(url.pathname),
    (route) => {
      const url = new URL(route.request().url())
      if (url.pathname.startsWith('/socket.io/')) return route.abort()
      const found = answers[url.pathname]
      return found ? route.fulfill(found(url)) : routes.refuse(route)
    }
  )
  await page.goto(
    tab === 'home'
      ? '/screener'
      : tab === 'results'
        ? '/screener?screen=4'
        : tab === 'run'
          ? '/screener?screen=4&tab=history&sheet=run&run=70'
          : '/screener?screen=4&tab=returns'
  )
  await page.clock.resume()
  if (tab === 'home') await expect(page.getByRole('tablist', { name: 'Screener' })).toBeVisible()
  else if (tab === 'results') await expect(page.locator('[data-result]').first()).toBeVisible()
  else if (tab === 'run') await expect(page.locator('[data-run-name]').first()).toBeVisible()
  else await expect(page.getByRole('heading', { name: 'How entries moved after they entered' })).toBeVisible()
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

    test('adds the sessions after an entry and NIFTY 50 while past days are kept', async ({ page }) => {
      await serve(page, { past: true })
      const later = page.getByRole('region', { name: 'In the sessions after' })
      await expect(later).toContainText('a holiday is no session')
      await expect(later.getByRole('region', { name: 'After 1 session' })).toContainText(
        'NIFTY 50 over the same time: −0.18% on average · 12 of 17 did better'
      )
      await expect(later.getByRole('region', { name: 'After 3 sessions' })).toContainText('5 of 9 did better')
      await expect(page.locator('[data-entry="30"]')).toContainText('Day 1 +1.40% · Day 2 −0.85% · Day 3 not yet')
      const found = await checks(page)
      expect(found.sideways, 'the page scrolls sideways').toBe(false)
      expect(found.small, 'a target under 48 x 48').toEqual([])
      expect(found.colourOnly, 'a figure in colour alone').toEqual([])
      expect(found.columns).toHaveLength(9)
      expect(new Set(found.columns).size).toBe(shape.columns)
      await page.screenshot({ path: test.info().outputPath(`sessions-${shape.width}.png`), fullPage: true })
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

/**
 * v0.18.0 review L5, from before this release: at 320 x 640 with Larger text a Results row cut a
 * share's name beside its chip ("BAJAJ..."). Every name is whole, broken only between its parts,
 * its chip and figures inside the row, and nothing scrolls sideways.
 */
test.describe('the Results rows at 320 x 640 with Larger text (L5)', () => {
  test.use({ viewport: { width: 320, height: 640 }, hasTouch: true, isMobile: true })

  test('show every name whole beside its chip and its figures', async ({ page }, info) => {
    await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
    await serve(page, { tab: 'results' })
    await expect(page.locator('[data-result]')).toHaveCount(4)
    const found = await page.evaluate(() => {
      const doc = document.documentElement
      const tops = (range: Range) => new Set([...range.getClientRects()].map((at) => Math.round(at.top)))
      const rows = [...document.querySelectorAll<HTMLElement>('[data-result] > button')].map((button) => {
        const edge = button.getBoundingClientRect()
        const title = button.querySelector('span[title]') as HTMLElement
        const text = title.firstChild as Text
        const split: string[] = []
        let from = 0
        for (const word of (title.textContent ?? '').split(' ')) {
          const range = document.createRange()
          range.setStart(text, from)
          range.setEnd(text, from + word.length)
          if (tops(range).size > 1) split.push(word)
          from += word.length + 1
        }
        const outside = [...button.querySelectorAll<HTMLElement>('span')].filter((part) => {
          const box = part.getBoundingClientRect()
          return box.width > 0 && (box.left < edge.left - 0.5 || box.right > edge.right + 0.5)
        }).length
        const figures = button.lastElementChild as HTMLElement
        return {
          name: title.textContent,
          cut: title.scrollWidth > title.clientWidth,
          split,
          outside,
          crowded: title.getBoundingClientRect().right > figures.getBoundingClientRect().left + 0.5,
        }
      })
      return { sideways: doc.scrollWidth > doc.clientWidth, rows }
    })
    info.annotations.push({ type: 'rows', description: JSON.stringify(found.rows) })
    expect(found.sideways, 'sideways scroll').toBe(false)
    expect(found.rows.map((row) => row.name)).toEqual(
      expect.arrayContaining(['BAJAJ-AUTO', 'BAJAJFINSV', 'BANKNIFTY 58500 PE'])
    )
    for (const row of found.rows) {
      expect.soft(row.cut, `${row.name}: the name is cut`).toBe(false)
      expect.soft(row.split, `${row.name}: a part broken across lines`).toEqual([])
      expect.soft(row.outside, `${row.name}: parts past the row`).toBe(0)
      expect.soft(row.crowded, `${row.name}: the name runs into the figures`).toBe(false)
    }
    await page.locator('[data-result]').last().scrollIntoViewIfNeeded()
    await page.screenshot({ path: info.outputPath('results-320-large.png') })
  })
})

/**
 * A past run's list under History (RunSheet) cut a long name with an ellipsis at 320 px (the
 * v0.18.0 verifier's note): its rows take the Results row's shape, so every name is whole.
 */
test.describe("a past run's list at 320 x 640 with Larger text", () => {
  test.use({ viewport: { width: 320, height: 640 }, hasTouch: true, isMobile: true })

  test('shows every name whole beside its chip and its figures', async ({ page }, info) => {
    await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
    await serve(page, { tab: 'run' })
    await expect(page.locator('[role="dialog"] [data-result]')).toHaveCount(4)
    const found = await page.evaluate(() => {
      const doc = document.documentElement
      const rows = [...document.querySelectorAll<HTMLElement>('[role="dialog"] [data-result]')].map(
        (row) => {
          const edge = row.getBoundingClientRect()
          const title = row.querySelector('[data-run-name]') as HTMLElement
          const outside = [...row.querySelectorAll<HTMLElement>('span')].filter((part) => {
            const box = part.getBoundingClientRect()
            return box.width > 0 && (box.left < edge.left - 0.5 || box.right > edge.right + 0.5)
          }).length
          const figures = row.lastElementChild as HTMLElement
          return {
            name: title.textContent,
            cut: title.scrollWidth > title.clientWidth,
            ellipsis: getComputedStyle(title).textOverflow === 'ellipsis',
            outside,
            crowded: title.getBoundingClientRect().right > figures.getBoundingClientRect().left + 0.5,
          }
        }
      )
      return { sideways: doc.scrollWidth > doc.clientWidth, rows }
    })
    info.annotations.push({ type: 'rows', description: JSON.stringify(found.rows) })
    expect(found.sideways, 'sideways scroll').toBe(false)
    expect(found.rows.map((row) => row.name)).toEqual(
      expect.arrayContaining(['BAJAJ-AUTO', 'BAJAJFINSV', 'BANKNIFTY 58500 PE'])
    )
    for (const row of found.rows) {
      expect.soft(row.cut, `${row.name}: the name is cut`).toBe(false)
      expect.soft(row.ellipsis, `${row.name}: the name ends in an ellipsis`).toBe(false)
      expect.soft(row.outside, `${row.name}: parts past the row`).toBe(0)
      expect.soft(row.crowded, `${row.name}: the name runs into the figures`).toBe(false)
    }
    await page.screenshot({ path: info.outputPath('run-sheet-320-large.png') })
  })
})

/**
 * N16.4 (F13): the Screener's home opens on Screens while the dashboard holds no widget, never on
 * "Nothing on the dashboard yet" with a screen's matches one tab away; the Dashboard tab still
 * opens the empty dashboard; with a widget saved it opens on the Dashboard as before. Upright and
 * at 320 x 640 with Larger text.
 */
for (const size of [
  { width: 360, height: 800, large: false },
  { width: 320, height: 640, large: true },
]) {
  test.describe(`the Screener's home at ${size.width} x ${size.height}${size.large ? ', Larger text' : ''} (N16.4)`, () => {
    test.use({ viewport: { width: size.width, height: size.height }, hasTouch: true, isMobile: true })

    test('opens on Screens with no widget saved; the Dashboard tab still opens it', async ({ page }, info) => {
      if (size.large) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page, { tab: 'home' })
      await expect(page.getByRole('tab', { name: 'Screens' })).toHaveAttribute('aria-selected', 'true')
      await expect(page.getByText('Above hundred').first()).toBeVisible()
      await expect(page.getByText('Nothing on the dashboard yet')).toHaveCount(0)
      await expect(page).toHaveURL(/[?&]tab=screens/)
      await expect(page.locator('[data-breadth]')).toHaveText(BREADTH_LINE)
      expect(await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth), 'sideways scroll').toBe(false)
      for (const tab of await page.getByRole('tab').all()) {
        const box = await tab.boundingBox()
        expect(box?.height, 'a tab under 48 dp').toBeGreaterThanOrEqual(47.5)
      }
      await page.screenshot({ path: info.outputPath(`screener-home-empty-${size.width}.png`) })
      await page.getByRole('tab', { name: 'Dashboard' }).tap()
      await expect(page.getByRole('tab', { name: 'Dashboard' })).toHaveAttribute('aria-selected', 'true')
      await expect(page.getByText('Nothing on the dashboard yet')).toBeVisible()
    })

    test('opens on the Dashboard with a widget saved', async ({ page }) => {
      if (size.large) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      const card = widgetCard({
        screen_id: 4,
        name: 'Above hundred',
        run: runRow(70, { screen_id: 4 }),
        rows_shown: [resultRow('STOCKA', { rank: 1 })],
        matches: 1,
        list: null,
      })
      await serve(page, { tab: 'home', widgets: [card] })
      await expect(page.getByRole('tab', { name: 'Dashboard' })).toHaveAttribute('aria-selected', 'true')
      await expect(page.getByText('Nothing on the dashboard yet')).toHaveCount(0)
      await expect(page).not.toHaveURL(/tab=screens/)
    })
  })
}
