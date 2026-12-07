/**
 * A time alert on the Alerts page (M10.2 type 9, GA10.6c), on a phone upright (360 x 800) and on
 * its side (800 x 360), in a real browser. Nothing reaches a server: the alert service's answers
 * are fixtures here, the market-data socket is played here, and every other request to the app's
 * server is refused and listed, so a test that made one fails. The page's clock is Monday
 * 23 November 2026 in India, 10:00. Every figure is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-alerts-time.spec.ts
 *
 * Each screen asserts: the card says the time alert's condition and when it is next sent, in the
 * service's words; the form opened from it has its time, its days and Once a day or Once, and no
 * candle or wait; Save sends kind time with its params; the service's refusal stands under the
 * time field; the phone's Back closes the form onto the cards; no sideways scroll; every target in
 * the form at least 48 x 48 CSS px; and nothing says "Real-time".
 */
import { expect, type Locator, type Page, test } from '@playwright/test'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

const NOW = Date.parse('2026-11-23T10:00:00+05:30')
const WS_PATH = '/__sd_market'

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})

const ROW = {
  id: 7,
  version: 2,
  status: 'active',
  status_reason: '',
  kind: 'time',
  symbol: 'NIFTY',
  exchange: 'NSE_INDEX',
  instrument_key: 'NSE_INDEX|Nifty 50',
  tick_size: '0.01',
  expiry: null,
  params: { at: '14:45', days: 'expiry' },
  frequency: 'per_candle',
  candle_min: 0,
  cooldown_s: 0,
  ends_at: Date.parse('2027-01-20T00:00:00+05:30'),
  note: 'Check positions that expire today',
  channels: null,
  created_at: NOW - 86_400_000,
  updated_at: NOW - 86_400_000,
  group_id: null,
  words: {
    condition: 'At 14:45 on expiry days',
    meta: 'Once a day · ends 19 Jan 2027',
    checks_at: null,
  },
  check: { code: 'note', line: 'Next: 14:45', real_time: false },
  fired_today: 0,
  auction: null,
}

const CLOSED = { code: 'outside_hours', line: 'Market closed · checks from 09:15', real_time: false }

/** Review L5: a price alert on a BANKNIFTY contract, whose name was cut on its card. */
const CONTRACT_ROW = {
  ...ROW,
  id: 8,
  kind: 'price',
  symbol: 'BANKNIFTY30DEC2658500PE',
  exchange: 'NFO',
  instrument_key: 'NSE_FO|67081',
  tick_size: '0.05',
  expiry: '2026-12-30',
  params: { op: 'crosses_above', level: '1100', source: 'ltp' },
  frequency: 'once',
  note: '',
  words: { condition: 'Crosses above ₹1,100.00', meta: 'Once · ends 30 Dec', checks_at: null },
  check: null,
}

interface Fixture {
  /** The answer to a change: the saved row, or a refusal. */
  refuse?: { message: string; field: string }
  /** Review L5: the BANKNIFTY contract's alert as well. */
  contract?: boolean
}

const caught = { outside: [] as string[], unrouted: [] as string[], changes: [] as unknown[] }
test.beforeEach(() => {
  caught.outside = []
  caught.unrouted = []
  caught.changes = []
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
  expect(caught.unrouted, 'a request no fixture answers').toEqual([])
})

async function serve(page: Page, fixture: Fixture = {}) {
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => {
      caught.outside.push(route.request().url())
      return route.abort()
    }
  )
  const answers: Record<string, (body: unknown) => ReturnType<typeof json>> = {
    '/auth/session-status': () =>
      json({
        status: 'success',
        authenticated: true,
        logged_in: true,
        user: 'owner',
        broker: 'upstox',
        api_key: 'test-key',
        broker_session_expired: false,
        active_sessions: 1,
      }),
    '/auth/csrf-token': () => json({ csrf_token: 'token' }),
    '/auth/app-info': () => json({ status: 'success', version: 'test' }),
    '/auth/analyzer-mode': () =>
      json({ status: 'success', data: { analyze_mode: true, mode: 'analyze' } }),
    '/api/broker/capabilities': () =>
      json({ status: 'success', data: { broker_type: 'stock', broker_name: 'upstox' } }),
    '/api/websocket/config': () =>
      json({ status: 'success', websocket_url: `ws://${new URL(page.url()).host}${WS_PATH}` }),
    '/api/websocket/apikey': () => json({ status: 'success', api_key: 'test-key' }),
    '/sudarshan/risk/state': () => json({ status: 'success', data: { stage: 'off' } }),
    '/sudarshan/alerts/api/state': () =>
      json({
        status: 'success',
        data: {
          enabled: true,
          engine: CLOSED,
          segments: { NSE_INDEX: CLOSED },
          limits: { instruments: 200, instruments_used: 1, active: 500, active_used: 1 },
          prefs: { telegram: true, app: true },
          alerts: fixture.contract ? [ROW, CONTRACT_ROW] : [ROW],
          groups: [],
          groups_by_ref: {},
          last_event_id: 0,
          server_time: NOW,
        },
      }),
    '/sudarshan/alerts/api/prefs': () => json({ status: 'success', data: { telegram: true, app: true } }),
    '/sudarshan/alerts/api/events': () =>
      json({ status: 'success', data: { events: [], more: false } }),
    '/sudarshan/alerts/api/alerts/7': (body) => {
      caught.changes.push(body)
      if (fixture.refuse)
        return json({ status: 'error', code: 'invalid', ...fixture.refuse }, 400)
      const params = (body as { alert: { params: unknown } }).alert.params
      return json({ status: 'success', data: { ...ROW, version: 3, params } })
    },
  }
  await page.route(
    (url) => /^\/(api|auth|sudarshan|admin|socket\.io|custom-indicators)\//.test(url.pathname),
    (route) => {
      const path = new URL(route.request().url()).pathname
      if (path.startsWith('/socket.io/')) return route.abort()
      const answer = answers[path]
      if (answer) return route.fulfill(answer(route.request().postDataJSON()))
      caught.unrouted.push(path)
      return route.fulfill(json({ status: 'error', message: 'Not answered in this test.' }, 404))
    }
  )
  // The page's own market-data socket: it signs in and subscribes; no tick comes (market closed).
  await page.routeWebSocket(
    (url) => url.pathname === WS_PATH,
    (socket) => {
      socket.onMessage((raw) => {
        const message = JSON.parse(String(raw))
        if (message.action === 'authenticate')
          socket.send(JSON.stringify({ type: 'auth', status: 'success' }))
        if (message.action === 'subscribe')
          socket.send(JSON.stringify({ type: 'subscribe', status: 'success' }))
      })
    }
  )
  await page.clock.install({ time: NOW })
  await page.goto('/market-alerts')
  await expect(page.getByRole('heading', { name: 'Market alerts', level: 1 })).toBeVisible()
}

/** Sideways scroll and every target in the open form under 48 x 48 CSS px. */
async function formChecks(page: Page) {
  return page.getByRole('dialog').evaluate((sheet) => {
    const small: string[] = []
    for (const el of sheet.querySelectorAll<HTMLElement>('button, input, select, a[href]')) {
      const box = el.getBoundingClientRect()
      // A switch's target is its whole 48 dp row; its own hidden form input is no target.
      if (box.width === 0 || box.height === 0 || el.closest('[role="switch"], [aria-hidden="true"]'))
        continue
      if (box.width < 47.5 || box.height < 47.5) {
        small.push(`${(el.textContent || el.getAttribute('aria-label') || el.id).trim()} ${box.width}x${box.height}`)
      }
    }
    const doc = document.documentElement
    return { sideways: doc.scrollWidth > doc.clientWidth, small }
  })
}

/** What just opened, past the half second in which a sheet takes no tap (`openGuard.ts`). */
async function settled(page: Page, opened: Locator) {
  await expect(opened).toBeVisible()
  await page.clock.runFor(600)
  await expect(page.locator('[data-settling]')).toHaveCount(0)
}

/** The card, its sheet and Edit: the form for the time alert, as the owner reaches it. */
async function openForm(page: Page) {
  const card = page.locator('[data-alert="7"]')
  await expect(card).toContainText('At 14:45 on expiry days')
  await expect(card).toContainText('Next: 14:45')
  await card.click()
  const edit = page.getByRole('dialog').getByRole('button', { name: 'Edit' })
  await settled(page, edit)
  await edit.click()
  const form = page.getByRole('dialog')
  await settled(page, form.getByRole('heading', { name: 'Edit alert' }))
  return form
}

for (const screen of [
  { label: 'upright', viewport: { width: 360, height: 800 } },
  { label: 'on its side', viewport: { width: 800, height: 360 } },
]) {
  test.describe(`a time alert ${screen.label}`, () => {
    test.use({ viewport: screen.viewport, hasTouch: true, isMobile: true })

    test('its form has a time, its days and Once a day or Once, and Save sends them', async ({
      page,
    }, info) => {
      await serve(page)
      const form = await openForm(page)
      const kinds = form.getByRole('group', { name: 'Alert when' })
      await expect(kinds.getByRole('button', { name: 'Time' })).toHaveAttribute('aria-pressed', 'true')
      await expect(form.getByLabel('At')).toHaveValue('14:45')
      const days = form.getByRole('group', { name: 'On' })
      await expect(days.getByRole('button', { name: 'Expiry days' })).toHaveAttribute('aria-pressed', 'true')
      const often = form.getByRole('group', { name: 'How often' })
      await expect(often.getByRole('button')).toHaveText(['Once a day', 'Once'])
      await expect(form.getByRole('group', { name: 'Candle' })).toHaveCount(0)
      await expect(form.getByLabel('Wait between alerts')).toHaveCount(0)
      await expect(form.getByText('For a contract, its own expiry day.')).toBeVisible()
      await expect(
        form.getByText(
          'Sends at 14:45 on NIFTY’s expiry days: its last price, the change on the day and today’s high and low.'
        )
      ).toBeVisible()
      await expect(page.locator('main')).not.toContainText(/Real-time/)
      const checks = await formChecks(page)
      expect(checks.sideways, 'sideways scroll').toBe(false)
      expect(checks.small, 'targets under 48 x 48').toEqual([])
      await page.screenshot({ path: info.outputPath(`time-form-${screen.viewport.width}.png`) })

      await form.getByLabel('At').fill('14:50')
      await form.getByRole('button', { name: 'Save' }).click()
      // Saved: the form gives way to the alert's own sheet.
      await expect(page.getByRole('heading', { name: 'Edit alert' })).toHaveCount(0)
      await expect(page.getByRole('dialog', { name: 'NIFTY' })).toBeVisible()
      expect(caught.changes).toEqual([
        {
          version: 2,
          action: 'edit',
          alert: {
            symbol: 'NIFTY',
            exchange: 'NSE_INDEX',
            kind: 'time',
            params: { at: '14:50', days: 'expiry' },
            frequency: 'per_candle',
            candle: 'day',
            cooldown_s: 0,
            note: 'Check positions that expire today',
            channels: null,
          },
        },
      ])
    })

    test('the service’s refusal stands under the time field, and Back closes the form', async ({
      page,
    }) => {
      const message = 'Pick a time between 09:16 and 15:29.'
      await serve(page, { refuse: { message, field: 'at' } })
      const form = await openForm(page)
      await form.getByLabel('At').fill('15:35')
      await form.getByRole('button', { name: 'Save' }).click()
      const at = form.getByLabel('At')
      await expect(at).toHaveAttribute('aria-invalid', 'true')
      const said = form.getByRole('alert').filter({ hasText: message })
      await expect(said).toBeVisible()
      expect(await at.getAttribute('aria-describedby')).toBe(await said.getAttribute('id'))
      expect((await formChecks(page)).sideways, 'sideways scroll').toBe(false)

      await page.goBack()
      await expect(page.getByRole('dialog')).toHaveCount(0)
      await expect(page.locator('[data-alert="7"]')).toBeVisible()
      expect(new URL(page.url()).pathname).toBe('/market-alerts')
    })
  })
}

/**
 * v0.18.0 review L5, from before this release: at 320 x 640 with Larger text the page scrolled
 * 11 px sideways (the Active, Stopped and History tabs on one row, History ending at 331 px) and
 * an alert card cut its option's name ("BANKNIFTY 5850..."). The tabs wrap onto a second row,
 * each whole on screen and 48 x 48 at least, and every card's name is whole, broken only
 * between its parts.
 */
test.describe('the Alerts page at 320 x 640 with Larger text (L5)', () => {
  test.use({ viewport: { width: 320, height: 640 }, hasTouch: true, isMobile: true })

  test('its tabs wrap without sideways scroll, and an option’s name is whole on its card', async ({
    page,
  }, info) => {
    await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
    await serve(page, { contract: true })
    await expect(page.locator('[data-alert="8"]')).toContainText('Crosses above ₹1,100.00')
    const found = await page.evaluate(() => {
      const doc = document.documentElement
      const tops = (range: Range) => new Set([...range.getClientRects()].map((at) => Math.round(at.top)))
      const tabs = [...document.querySelectorAll<HTMLElement>('[role="tablist"][aria-label="Alerts"] [role="tab"]')].map(
        (tab) => {
          const box = tab.getBoundingClientRect()
          return { name: tab.textContent?.trim(), right: box.right, width: box.width, height: box.height }
        }
      )
      const names = [...document.querySelectorAll<HTMLElement>('[data-alert]')].map((card) => {
        const title = card.querySelector('span > span > span') as HTMLElement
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
        return { name: title.textContent, cut: title.scrollWidth > title.clientWidth, split }
      })
      return { sideways: doc.scrollWidth > doc.clientWidth, width: doc.clientWidth, tabs, names }
    })
    info.annotations.push({ type: 'found', description: JSON.stringify(found) })
    // Soft, so the tabs and the names are each checked whatever the other says.
    expect.soft(found.sideways, 'sideways scroll').toBe(false)
    expect(found.tabs.map((tab) => tab.name)).toEqual(['Active (2)', 'Stopped (0)', 'History'])
    for (const tab of found.tabs) {
      expect.soft(tab.right, `${tab.name} reaches past the screen`).toBeLessThanOrEqual(found.width + 0.5)
      expect.soft(tab.width >= 47.5 && tab.height >= 47.5, `${tab.name} under 48 x 48`).toBe(true)
    }
    expect(found.names.map((each) => each.name).sort()).toEqual(['BANKNIFTY 58500 PE', 'NIFTY'])
    for (const each of found.names) {
      expect.soft(each.cut, `${each.name}: the name is cut`).toBe(false)
      expect.soft(each.split, `${each.name}: a part broken across lines`).toEqual([])
    }
    await page.screenshot({ path: info.outputPath('alerts-320-large.png') })
  })
})

/**
 * v0.21.0 alerts report, left open: at 320 x 640 the heading "Market alerts" took two lines beside
 * its two buttons ("Market" over "alerts"). It reads on one line: under 384 px a size smaller, so
 * at 360 px its buttons fit beside it; where they do not (320 px, Larger text) they go under it.
 * Each case: one line, never cut, no sideways scroll, both buttons whole, 48 x 48 at least and
 * never over the heading.
 */
for (const { width, height, text, beside } of [
  { width: 320, height: 640, text: 'plain', beside: false },
  { width: 320, height: 640, text: 'large', beside: false },
  { width: 360, height: 800, text: 'plain', beside: true },
] as const) {
  test.describe(`the Market alerts heading at ${width} x ${height}, ${text} text`, () => {
    test.use({ viewport: { width, height }, hasTouch: true, isMobile: true })

    test('reads on one line, its buttons whole, with no sideways scroll', async ({ page }, info) => {
      if (text === 'large') await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page)
      const found = await page.evaluate(() => {
        const doc = document.documentElement
        const heading = document.querySelector('h1') as HTMLElement
        const range = document.createRange()
        range.selectNodeContents(heading)
        const lines = new Set([...range.getClientRects()].map((at) => Math.round(at.top))).size
        const head = heading.getBoundingClientRect()
        const buttons = ['Alert settings', 'New'].map((name) => {
          const button = [...document.querySelectorAll('button')].find(
            (each) => (each.getAttribute('aria-label') ?? each.textContent?.trim()) === name
          ) as HTMLElement
          const box = button.getBoundingClientRect()
          return { name, left: box.left, right: box.right, top: box.top, width: box.width, height: box.height }
        })
        return {
          sideways: doc.scrollWidth > doc.clientWidth,
          width: doc.clientWidth,
          lines,
          cut: heading.scrollWidth > heading.clientWidth + 0.5,
          head: { left: head.left, right: head.right, bottom: head.bottom },
          buttons,
        }
      })
      info.annotations.push({ type: 'found', description: JSON.stringify(found) })
      expect.soft(found.sideways, 'sideways scroll').toBe(false)
      expect.soft(found.lines, 'lines the heading takes').toBe(1)
      expect.soft(found.cut, 'the heading is cut').toBe(false)
      for (const button of found.buttons) {
        expect.soft(button.right, `${button.name} reaches past the screen`).toBeLessThanOrEqual(found.width + 0.5)
        expect.soft(button.width >= 47.5 && button.height >= 47.5, `${button.name} under 48 x 48`).toBe(true)
        const besideIt = button.left >= found.head.right - 0.5
        expect.soft(besideIt || button.top >= found.head.bottom - 0.5, `${button.name} over the heading`).toBe(true)
        if (beside) expect.soft(besideIt, `${button.name} beside the heading`).toBe(true)
      }
      await page.screenshot({ path: info.outputPath(`alerts-heading-${width}-${text}.png`) })
    })
  })
}
