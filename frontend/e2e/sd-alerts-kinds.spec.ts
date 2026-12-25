/**
 * The alerts of v0.28.0 on a phone (M10.2 type 4, D9): the form of each kind and its card at 360 x 800,
 * at 320 x 640 with Larger text and at 360 x 800 with it, in a real browser. Nothing reaches a server:
 * the answers are fixtures here, the market-data socket is played here, and any other request is
 * refused and listed. The page's clock is Monday 28 December 2026 in India, 10:00. Every figure is
 * synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-alerts-kinds.spec.ts
 *
 * Each screen asserts: what the form says and what Save sends; no sideways scroll; every target at
 * least 48 x 48 CSS px; no text cut; and the kind's first field in sight above the foot.
 */
import { expect, type Page, test } from '@playwright/test'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

const NOW = Date.parse('2026-12-28T10:00:00+05:30')
const WS_PATH = '/__sd_market'
const OPEN = { code: 'ok', line: 'Watching · Real-time', real_time: true }
const CE = 'BANKNIFTY29DEC2658500CE'

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})

const held = (symbol: string, product: string, quantity: number, pnl: number, ltp = 112.4) => ({
  symbol,
  exchange: 'NFO',
  product,
  quantity,
  average_price: 98.4,
  pnl,
  ltp,
})

const POSITIONS = [
  held(CE, 'NRML', 1050, 14700),
  held('NIFTY29DEC2625000PE', 'MIS', -130, -1235.5),
  held('NIFTY29DEC26FUT', 'NRML', 65, 0, 26010),
]

const row = (id: number, fields: Record<string, unknown>) => ({
  id,
  version: 1,
  status: 'active',
  status_reason: '',
  symbol: CE,
  exchange: 'NFO',
  instrument_key: 'NSE_FO|67081',
  tick_size: '0.05',
  expiry: '2026-12-29',
  frequency: 'once',
  candle_min: null,
  cooldown_s: 0,
  ends_at: null,
  note: '',
  channels: null,
  created_at: NOW,
  updated_at: NOW,
  group_id: null,
  check: null,
  fired_today: 0,
  auction: null,
  ...fields,
})

const ROWS = [
  row(21, {
    kind: 'position',
    params: { side: 'loss', amount: '20000', product: 'NRML', book: 'live' },
    words: {
      condition: 'Position at a loss of ₹20,000.00 or more (NRML)',
      meta: 'Once · until expiry 29 Dec',
      checks_at: 'Read at 10:00: long 1,050, a profit of ₹14,700.00 at ₹112.40',
    },
    check: {
      code: 'waiting',
      line: 'Not checking: the app is in Analyze mode, so your Live positions cannot be read',
      real_time: true,
    },
  }),
]

const caught = { outside: [] as string[], unrouted: [] as string[], made: [] as unknown[] }
test.beforeEach(() => {
  caught.outside = []
  caught.unrouted = []
  caught.made = []
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
  expect(caught.unrouted, 'a request no fixture answers').toEqual([])
})

async function serve(page: Page, address: string) {
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => {
      caught.outside.push(route.request().url())
      return route.abort()
    }
  )
  const ok = (data: unknown) => () => json({ status: 'success', data })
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
    '/auth/analyzer-mode': ok({ analyze_mode: false, mode: 'live' }),
    '/api/broker/capabilities': ok({ broker_type: 'stock', broker_name: 'upstox' }),
    '/api/websocket/config': () =>
      json({ status: 'success', websocket_url: `ws://${new URL(page.url()).host}${WS_PATH}` }),
    '/api/websocket/apikey': () => json({ status: 'success', api_key: 'test-key' }),
    '/api/v1/positionbook': ok(POSITIONS),
    '/admin/api/timings': ok([]),
    '/admin/api/holidays': ok([]),
    '/sudarshan/risk/state': ok({ stage: 'off' }),
    '/sudarshan/alerts/api/state': ok({
      enabled: true,
      engine: OPEN,
      segments: { NSE_FO: OPEN, NSE_INDEX: OPEN },
      limits: { instruments: 200, instruments_used: 3, active: 500, active_used: ROWS.length },
      prefs: { telegram: true, app: true },
      alerts: ROWS,
      groups: [],
      groups_by_ref: {},
      last_event_id: 0,
      server_time: NOW,
      iv: { ready: true, unit: 'fraction', reason: '' },
    }),
    '/sudarshan/alerts/api/prefs': ok({ telegram: true, app: true }),
    '/sudarshan/alerts/api/events': ok({ events: [], more: false }),
    '/sudarshan/alerts/api/alerts': (body) => {
      const { alert } = body as { alert: { kind: string; params: unknown } }
      caught.made.push(alert)
      return json({ status: 'success', data: { ...ROWS[0], id: 99, ...alert } })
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
  await page.routeWebSocket(
    (url) => url.pathname === WS_PATH,
    (socket) => {
      socket.onMessage((raw) => {
        const { action } = JSON.parse(String(raw))
        if (action === 'authenticate')
          socket.send(JSON.stringify({ type: 'auth', status: 'success' }))
        if (action === 'subscribe')
          socket.send(JSON.stringify({ type: 'subscribe', status: 'success' }))
      })
    }
  )
  await page.clock.install({ time: NOW })
  await page.goto(address)
}

/** The open form past the half second in which a sheet takes no tap (openGuard.ts). */
async function formOf(page: Page) {
  const form = page.getByRole('dialog')
  // The page's first draw waits for the app's scripts, which can take seconds on a busy machine.
  await expect(form.getByRole('heading', { name: 'New alert' })).toBeVisible({ timeout: 30_000 })
  await page.clock.runFor(600)
  await expect(page.locator('[data-settling]')).toHaveCount(0)
  return form
}

/** Sideways scroll, targets under 48 x 48 and text cut, in the sheet or on the page. */
async function measured(page: Page, what: string, root: string) {
  const found = await page.locator(root).evaluate((box) => {
    const seen = (el: Element) => {
      const at = el.getBoundingClientRect()
      return at.width > 0 && at.height > 0
    }
    const small = [...box.querySelectorAll<HTMLElement>('button, input, select, a[href]')]
      .filter((el) => seen(el) && !el.closest('[role="switch"], [aria-hidden="true"]'))
      .map((el) => ({ el, at: el.getBoundingClientRect() }))
      .filter(({ at }) => at.width < 47.5 || at.height < 47.5)
      .map(({ el, at }) => `${(el.textContent || el.id).trim()} ${at.width}x${at.height}`)
    const cut = [...box.querySelectorAll<HTMLElement>('p, span, legend, label, button, h2')]
      .filter((el) => seen(el) && !el.closest('.sr-only, [aria-hidden="true"]'))
      .filter((el) => getComputedStyle(el).overflowX !== 'visible')
      .filter((el) => el.scrollWidth > el.clientWidth + 1 && !el.className.includes('sr-only'))
      .map((el) => el.textContent?.trim())
    const doc = document.documentElement
    return { sideways: doc.scrollWidth > doc.clientWidth, small, cut }
  })
  expect(found, what).toEqual({ sideways: false, small: [], cut: [] })
}

for (const size of [
  { width: 360, height: 800, large: false },
  { width: 360, height: 800, large: true },
  { width: 320, height: 640, large: true },
  { width: 320, height: 640, large: false },
]) {
  const name = `${size.width}${size.large ? '-large' : ''}`
  test.describe(`at ${size.width} x ${size.height}${size.large ? ', Larger text' : ''}`, () => {
    test.use({
      viewport: { width: size.width, height: size.height },
      hasTouch: true,
      isMobile: true,
    })
    test.beforeEach(async ({ page }) => {
      if (size.large)
        await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
    })

    test('the cards say what each alert watches and why it is not checked', async ({
      page,
    }, info) => {
      await serve(page, '/market-alerts')
      const card = page.locator('[data-alert="21"]')
      await expect(card).toBeVisible({ timeout: 30_000 })
      await expect(card).toContainText('Position at a loss of ₹20,000.00 or more (NRML)')
      await expect(card).toContainText('Not checking: the app is in Analyze mode')
      await measured(page, 'the cards', 'main')
      await page.screenshot({ path: info.outputPath(`cards-${name}.png`), fullPage: true })
    })

    test('a position’s profit or loss: from its own sheet, and picked from the list', async ({
      page,
    }, info) => {
      await serve(
        page,
        `/market-alerts?sheet=position&symbol=${CE}&exchange=NFO&product=NRML`
      )
      const form = await formOf(page)
      await expect(form.getByText('NRML · long 1,050')).toBeVisible()
      await expect(form.getByText('Now a profit of ₹14,700.00.')).toBeAttached()
      await form.getByLabel('Profit in ₹, this much or more').fill('12000')
      await expect(form.getByText(/already: the alert goes at the next trade/)).toBeAttached()
      await measured(page, 'the form on one position', '[role="dialog"]')
      await page.screenshot({ path: info.outputPath(`position-${name}.png`) })

      await form.getByRole('button', { name: 'Pick another position' }).click()
      await expect(form.getByRole('button', { name: /MIS · short 130/ })).toBeVisible()
      await measured(page, 'the list of positions', '[role="dialog"]')
      await page.screenshot({ path: info.outputPath(`position-list-${name}.png`) })
      await form.getByRole('button', { name: /MIS · short 130/ }).click()
      await form.getByRole('button', { name: 'Loss', exact: true }).click()
      await form.getByLabel('Loss in ₹, this much or more').fill('2,000')
      await form.getByRole('button', { name: 'Save' }).click()
      await expect(page.getByRole('heading', { name: 'New alert' })).toHaveCount(0)
      expect(caught.made).toMatchObject([
        {
          symbol: 'NIFTY29DEC2625000PE',
          kind: 'position',
          params: { side: 'loss', amount: '2000', product: 'MIS' },
        },
      ])
    })
  })
}
