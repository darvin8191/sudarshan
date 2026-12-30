/**
 * An alert on MCX and on a currency contract, set from a phone (M10.2, D10): the form's search says
 * each contract in words with nothing of it cut, the form says until when its market trades, and a
 * currency level is read back in its own steps; at 384 x 636, the owner's phone, and at 320 x 640 with
 * Larger text, in a real browser. Nothing reaches a server: the answers are fixtures here, the
 * market-data socket is played here, and any other request is refused and listed. The page's clock is
 * Wednesday 30 December 2026 in India, 20:00. Every figure is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-alerts-markets.spec.ts
 */
import { expect, type Page, test } from '@playwright/test'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')
// Each test opens the app once, which takes ten seconds and more on a busy machine.
test.describe.configure({ timeout: 120_000 })

const NOW = Date.parse('2026-12-30T20:00:00+05:30')
const SLOW = { timeout: 30_000 }
const WS_PATH = '/__sd_market'
const OPEN = { code: 'ok', line: 'Watching · Real-time', real_time: true }

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const found = (symbol: string, exchange: string, name: string, tick_size: number) => ({
  symbol,
  exchange,
  name,
  tick_size,
  lotsize: 1,
})
const SEARCH: Record<string, unknown[]> = {
  GOLD: [
    found('GOLDM05FEB27FUT', 'MCX', 'GOLDM', 1),
    found('GOLDPETAL29JAN27FUT', 'MCX', 'GOLDPETAL', 1),
    found('GOLDM29JAN27131000CE', 'MCX', 'GOLDM', 0.5),
    found('GOLDBEES', 'NSE', 'NIPPON INDIA ETF NIFTY INFRASTRUCTURE AND GOLD BEES', 0.01),
  ],
  USDINR: [found('USDINR27JAN27FUT', 'CDS', 'USDINR', 0.0025)],
}
const MARKETS = {
  MCX: { words: 'MCX trades until 23:55.', open: true, calendar: '', own: [] },
  CDS: {
    words: 'NSE’s currency market is closed now. It opens Thu 09:00 and trades until 17:00.',
    open: false,
    calendar: 'Its own holidays are read from Upstox once an alert is set there.',
    own: [],
  },
}
const GOLD_ROW = {
  id: 31,
  version: 1,
  status: 'active',
  status_reason: '',
  kind: 'price',
  symbol: 'GOLDM05FEB27FUT',
  exchange: 'MCX',
  instrument_key: 'MCX_FO|466029',
  tick_size: '1',
  expiry: '2027-02-05',
  params: { op: 'crosses_above', level: '131000', source: 'ltp' },
  frequency: 'once',
  candle_min: null,
  cooldown_s: 0,
  ends_at: null,
  note: '',
  channels: null,
  created_at: NOW,
  updated_at: NOW,
  group_id: null,
  words: { condition: 'Crosses above ₹1,31,000.00', meta: 'Once · until expiry 5 Feb', checks_at: null },
  check: null,
  fired_today: 0,
  auction: null,
}

const caught = { outside: [] as string[], unrouted: [] as string[], made: [] as unknown[] }
test.beforeEach(() => {
  for (const list of Object.values(caught)) list.length = 0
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
  const answers: Record<string, (body: never) => ReturnType<typeof json>> = {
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
    '/api/broker/capabilities': ok({
      broker_type: 'IN_stock',
      broker_name: 'upstox',
      supported_exchanges: ['NSE', 'BSE', 'NFO', 'BFO', 'CDS', 'BCD', 'MCX', 'NSE_INDEX', 'BSE_INDEX'],
      leverage_config: false,
    }),
    '/api/websocket/config': () =>
      json({ status: 'success', websocket_url: `ws://${new URL(page.url()).host}${WS_PATH}` }),
    '/api/websocket/apikey': () => json({ status: 'success', api_key: 'test-key' }),
    '/admin/api/timings': ok([]),
    '/admin/api/holidays': ok([]),
    '/sudarshan/risk/state': ok({ stage: 'off' }),
    '/sudarshan/alerts/api/state': ok({
      enabled: true,
      engine: OPEN,
      segments: { MCX_FO: OPEN },
      markets: MARKETS,
      limits: { instruments: 200, instruments_used: 1, active: 500, active_used: 1 },
      prefs: { telegram: true, app: true },
      alerts: [GOLD_ROW],
      groups: [],
      groups_by_ref: {},
      last_event_id: 0,
      server_time: NOW,
      iv: { ready: true, unit: 'fraction', reason: '' },
    }),
    '/sudarshan/alerts/api/prefs': ok({ telegram: true, app: true }),
    '/sudarshan/alerts/api/events': ok({ events: [], more: false }),
    '/api/v1/multiquotes': ok([]),
    '/api/v1/search': ({ query }: { query: string }) =>
      json({ status: 'success', data: SEARCH[query.toUpperCase()] ?? [] }),
    '/sudarshan/alerts/api/alerts': ({ alert }: { alert: Record<string, unknown> }) => {
      caught.made.push(alert)
      return json({ status: 'success', data: { ...GOLD_ROW, id: 99, ...alert } })
    },
  }
  await page.route(
    (url) => /^\/(api|auth|sudarshan|admin|socket\.io|custom-indicators)\//.test(url.pathname),
    (route) => {
      const path = new URL(route.request().url()).pathname
      if (path.startsWith('/socket.io/')) return route.abort()
      const answer = answers[path]
      if (answer) return route.fulfill(answer(route.request().postDataJSON() as never))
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

/** Past the half second in which an opened sheet takes no tap (openGuard.ts). */
async function settled(page: Page) {
  await page.clock.runFor(600)
  await expect(page.locator('[data-settling]')).toHaveCount(0)
}

/** What is wrong of the elements a selector names: under 48 px high, cut, or out of the screen. */
const wrong = (page: Page, selector: string) =>
  page.locator(selector).evaluateAll((all) => ({
    none: all.length === 0,
    sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth,
    bad: (all as HTMLElement[])
      .filter((el) => {
        const at = el.getBoundingClientRect()
        const texts = [el, ...el.querySelectorAll<HTMLElement>('span, p')].filter(
          (each) => !each.closest('.sr-only, [aria-hidden="true"]')
        )
        return (
          (el.tagName === 'BUTTON' && at.height < 47.5) ||
          at.left < 0 ||
          at.right > document.documentElement.clientWidth ||
          texts.some((each) => each.scrollWidth > each.clientWidth + 1 && each.clientWidth > 0)
        )
      })
      .map((el) => el.textContent),
  }))
const FINE = { none: false, sideways: false, bad: [] }

for (const size of [
  { width: 384, height: 636, large: false },
  { width: 320, height: 640, large: true },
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

    test('gold and the dollar, found in words and set', async ({ page }, info) => {
      await serve(page, '/market-alerts')
      await expect(page.locator('[data-alert="31"]')).toContainText('GOLDM FUT', SLOW)
      await page.getByRole('button', { name: 'New', exact: true }).click()
      const form = page.getByRole('dialog', { name: 'New alert' })
      await expect(form).toBeVisible(SLOW)
      await settled(page)

      const search = page.getByRole('dialog', { name: 'Instrument' })
      const find = async (text: string, opener: RegExp) => {
        await form.getByRole('button', { name: opener }).click()
        await expect(search).toBeVisible(SLOW)
        await page.clock.runFor(600)
        await search.getByLabel('Search symbol').fill(text)
        await page.clock.runFor(600)
      }
      await find('GOLD', /Pick an instrument/)
      const option = search.getByRole('button', { name: /GOLDM 131000 CE/ })
      await expect(option).toContainText('MCX · 29 Jan 2027')
      await expect(search.getByRole('button', { name: 'Commodity' })).toBeVisible()
      await expect(search.getByText(/and MCX and currency contracts\.$/)).toBeVisible()
      expect(await wrong(page, '[data-idx]'), 'the results').toEqual(FINE)
      await page.screenshot({ path: info.outputPath(`search-${name}.png`) })
      await option.click()

      await expect(form.getByText('GOLDM 131000 CE')).toBeVisible(SLOW)
      await expect(form.getByText('MCX · 29 Jan 2027')).toBeVisible()
      await expect(form.getByText('MCX trades until 23:55.')).toBeVisible()
      // The first fields are in sight above Save and Cancel as the form stands.
      const level = await form.getByLabel('Price level').boundingBox()
      const foot = await form.getByTestId('form-foot').boundingBox()
      expect(level && foot && level.y + level.height <= foot.y, 'the level in sight').toBe(true)
      expect(await wrong(page, '[role="dialog"] section'), 'the instrument').toEqual(FINE)
      await page.screenshot({ path: info.outputPath(`gold-${name}.png`) })

      await find('USDINR', /Change/)
      await search.getByRole('button', { name: /USDINR FUT/ }).click()
      await expect(form.getByText(MARKETS.CDS.words, { exact: false })).toBeVisible(SLOW)
      await form.getByLabel('Price level').fill('84.256')
      await expect(form.getByText('Checks at ₹84.2575 (nearest tick)')).toBeAttached()
      expect(await wrong(page, '[role="dialog"] section'), 'the dollar').toEqual(FINE)
      await page.screenshot({ path: info.outputPath(`dollar-${name}.png`) })
      await form.getByRole('button', { name: 'Save' }).click()
      await expect(page.getByRole('heading', { name: 'New alert' })).toHaveCount(0, SLOW)
      expect(caught.made).toMatchObject([
        { symbol: 'USDINR27JAN27FUT', exchange: 'CDS', params: { level: '84.256' } },
      ])
    })
  })
}
