/**
 * The alerts of v0.28.0 on a phone (M10.2, D9): the form of each kind, its card and its line in
 * History at 360 x 800,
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
import { expect, type Locator, type Page, test } from '@playwright/test'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')
// Each test opens the app once or twice, which takes ten seconds and more on a busy machine.
test.describe.configure({ timeout: 120_000 })

const NOW = Date.parse('2026-12-28T10:00:00+05:30')
const SLOW = { timeout: 30_000 }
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

const NIFTY = { symbol: 'NIFTY', exchange: 'NSE_INDEX', instrument_key: 'NSE_INDEX|Nifty 50' }
const index = { tick_size: '0.01', expiry: null }
ROWS.push(
  row(22, {
    ...index,
    ...NIFTY,
    kind: 'pcr',
    params: { direction: 'above', level: '1.20' },
    words: {
      condition: 'Put-call ratio of the 21 strikes nearest the money crosses above 1.20',
      meta: 'Once · ends 26 Feb 2027',
      checks_at: 'Put-call ratio 1.12 at 10:00, strikes 25,500 to 26,500 (followed from 09:42), expiry 29 Dec',
    },
    check: {
      code: 'waiting',
      line: 'Not checking: 2 of the 42 options nearest the money have sent nothing for 10 minutes',
      real_time: true,
    },
  }),
  row(25, {
    ...index,
    symbol: 'BANKNIFTY',
    exchange: 'NSE_INDEX',
    instrument_key: 'NSE_INDEX|Nifty Bank',
    kind: 'pcr',
    params: { direction: 'above', level: '1.20' },
    words: {
      condition: 'Put-call ratio of the 21 strikes nearest the money crosses above 1.20',
      meta: 'Once · ends 26 Feb 2027',
      checks_at: 'Put-call ratio 1.34 at 10:00, strikes 58,000 to 60,000, expiry 29 Dec',
    },
    check: {
      code: 'note',
      line: 'Above 1.20 since these strikes were first read at 09:15: that is not told. It alerts when it comes back and crosses again',
      real_time: true,
    },
  }),
  row(23, {
    ...index,
    symbol: 'SENSEX',
    exchange: 'BSE_INDEX',
    instrument_key: 'BSE_INDEX|SENSEX',
    status: 'paused',
    kind: 'max_pain',
    params: {},
    frequency: 'every_time',
    cooldown_s: 60,
    words: {
      condition:
        'Max pain of the 21 strikes nearest the money moves to another strike and stays there for 3 minutes',
      meta: 'Every time · wait 1 min · ends 26 Feb 2027',
      checks_at: null,
    },
  }),
  row(24, {
    ...index,
    symbol: 'INDIAVIX',
    exchange: 'NSE_INDEX',
    instrument_key: 'NSE_INDEX|India VIX',
    kind: 'vix_rank',
    params: { what: 'percentile', direction: 'below', level: 20 },
    words: {
      condition: 'Percentile in its last year crosses below 20',
      meta: 'Once · ends 26 Feb 2027',
      checks_at: 'Percentile 20 today: 10.64 or less · of its last 252 sessions (10.12 to 22.40)',
    },
  })
)

const fired = (id: number, symbol: string, kind: string, title: string, detail: string) => ({
  id,
  alert_id: id - 100,
  at: NOW - 60_000,
  trade_time: NOW - 60_000,
  symbol,
  exchange: kind === 'position' ? 'NFO' : symbol === 'SENSEX' ? 'BSE_INDEX' : 'NSE_INDEX',
  kind,
  title,
  detail,
  note: '',
  line: `Alert: ${title}: ${detail} (index)`,
  value: null,
  level: null,
  found_later: false,
  opening: false,
  test: false,
  deliveries: {},
})
const EVENTS = [
  fired(
    122,
    'NIFTY',
    'pcr',
    'NIFTY put-call ratio crossed above 1.20',
    'now 1.21, NIFTY at 26,012.35 · of the 21 strikes nearest the money, expiry 29 Dec'
  ),
  fired(
    123,
    'SENSEX',
    'max_pain',
    'SENSEX max pain moved from 84,700 to 84,900',
    'it has stood there since 09:52, SENSEX at 84,872.10 · of 20 of the 21 strikes nearest the money (the other has no open interest), expiry 31 Dec'
  ),
  fired(
    124,
    'INDIAVIX',
    'vix_rank',
    'INDIAVIX rank opened above 80',
    'first 86 at 18.60 · of its last 252 sessions (10.00 to 20.00)'
  ),
  fired(
    121,
    CE,
    'position',
    'BANKNIFTY 29 DEC 58500 CE position reached your loss level',
    'a loss of ₹20,130.00, your level is ₹20,000.00 · long 1,050 (NRML), last price ₹79.20'
  ),
]
/** 252 sessions of India VIX: 126 closes at 10 and 126 at 20, up to the Thursday before. */
const VIX_YEAR = Array.from({ length: 252 }, (_, n) => ({
  timestamp: Date.parse('2026-12-24T00:00:00Z') / 1000 - n * 86_400,
  open: 15,
  high: 15,
  low: 15,
  close: n % 2 ? 10 : 20,
  volume: 0,
}))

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
      limits: { instruments: 200, instruments_used: 45, active: 500, active_used: 3 },
      prefs: { telegram: true, app: true },
      alerts: ROWS,
      groups: [],
      groups_by_ref: {},
      last_event_id: 0,
      server_time: NOW,
      iv: { ready: true, unit: 'fraction', reason: '' },
    }),
    '/sudarshan/alerts/api/prefs': ok({ telegram: true, app: true }),
    '/sudarshan/alerts/api/events': ok({ events: EVENTS, more: false }),
    '/api/v1/history': ok(VIX_YEAR),
    '/api/v1/multiquotes': ok([]),
    '/sudarshan/alerts/api/alerts': (body) => {
      const { alert } = body as { alert: { kind: string; params: unknown } }
      caught.made.push(alert)
      return json({ status: 'success', data: { ...ROWS[0], id: 99, ...alert } })
    },
    '/sudarshan/alerts/api/groups': (body) => {
      const { group } = body as { group: Record<string, unknown> }
      caught.made.push(group)
      const words = { title: 'Options list · IV', condition: 'IV crosses above 25.0%', meta: 'Once' }
      const left = ['Only options have IV and delta; the other rows are left out: 4.']
      const made = { id: 3, version: 1, status: 'active', status_reason: '', members: 8 }
      return json({
        status: 'success',
        data: {
          group: { ...group, ...made, covered: 8, left_out: left, words, ends_at: null, note: '' },
          fit: 'This alert needs 8 instruments and 8 alerts. In use now: 45 of 200 instruments and 3 of 500 Active alerts. It fits.',
        },
      })
    },
    ...Object.fromEntries(
      ROWS.map((each) => [
        `/sudarshan/alerts/api/alerts/${each.id}`,
        (body: unknown) => {
          const { alert } = body as { alert: { params: unknown } }
          caught.made.push(alert)
          return json({ status: 'success', data: { ...each, version: 2, params: alert.params } })
        },
      ])
    ),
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

/** The open form, ready for a tap. */
async function formOf(page: Page, heading = 'New alert') {
  const form = page.getByRole('dialog')
  // The page's first draw waits for the app's scripts, which can take seconds on a busy machine.
  await expect(form.getByRole('heading', { name: heading })).toBeVisible(SLOW)
  await settled(page)
  return form
}

/** Past the half second in which an opened sheet takes no tap (openGuard.ts). */
async function settled(page: Page) {
  await page.clock.runFor(600)
  await expect(page.locator('[data-settling]')).toHaveCount(0)
}

/** As the form opens, the picked kind's first field is on the screen, whole, above Save and Cancel. */
async function inSight(form: Locator, field: Locator, what: string) {
  const at = await field.boundingBox()
  const foot = await form.getByRole('button', { name: 'Save' }).boundingBox()
  expect(at && foot && at.y + at.height <= foot.y, what).toBe(true)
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
      await expect(page.locator('[data-alert="22"]')).toContainText('2 of the 42 options')
      await expect(page.locator('[data-alert="25"]')).toContainText('that is not told')
      await expect(page.locator('[data-alert="23"]')).toContainText('stays there for 3 minutes')
      await expect(page.locator('[data-alert="24"]')).toContainText('its last year crosses below 20')
      await measured(page, 'the cards', 'main')
      await page.screenshot({ path: info.outputPath(`cards-${name}.png`), fullPage: true })
      for (const [id, today] of [
        [22, 'strikes 25,500 to 26,500 (followed from 09:42), expiry 29 Dec'],
        [24, 'Percentile 20 today: 10.64 or less'],
      ] as const) {
        await page.locator(`[data-alert="${id}"]`).click()
        const sheet = page.getByRole('dialog')
        await expect(sheet.getByText(today)).toBeVisible(SLOW)
        await settled(page)
        await measured(page, `the sheet of alert ${id}`, '[role="dialog"]')
        await page.screenshot({ path: info.outputPath(`sheet-${id}-${name}.png`) })
        await sheet.getByRole('button', { name: 'Close' }).click()
        await page.clock.runFor(600)
        await expect(sheet).toHaveCount(0, SLOW)
      }
      await page.getByRole('tab', { name: 'History' }).click()
      await expect(page.getByText('SENSEX max pain moved from 84,700 to 84,900')).toBeVisible(SLOW)
      await measured(page, 'the history', 'main')
      await page.screenshot({ path: info.outputPath(`history-${name}.png`), fullPage: true })
    })

    test('an index’s put-call ratio and max pain, with the instruments they follow', async ({
      page,
    }, info) => {
      await serve(page, '/market-alerts?sheet=edit&alert=22')
      let form = await formOf(page, 'Edit alert')
      const ways = form.getByRole('group', { name: 'Put-call ratio crosses' })
      await inSight(form, ways, 'the ways of the put-call ratio')
      await expect(form.getByText(/NIFTY’s options are followed already/)).toBeAttached()
      const level = form.getByLabel('Ratio', { exact: true })
      await level.fill('12')
      await expect(form.getByText('Enter the put-call ratio, from 0.10 to 10.')).toBeAttached()
      await measured(page, 'the put-call ratio, refused', '[role="dialog"]')
      await level.fill('1.3')
      await level.scrollIntoViewIfNeeded()
      await page.screenshot({ path: info.outputPath(`pcr-${name}.png`) })
      await form.getByRole('button', { name: 'Save' }).click()
      await expect(page.getByRole('heading', { name: 'Edit alert' })).toHaveCount(0, SLOW)
      expect(caught.made).toMatchObject([{ params: { direction: 'above', level: '1.30' } }])

      await page.goto('/market-alerts?sheet=edit&alert=23')
      form = await formOf(page, 'Edit alert')
      const follows = form.getByText(/^Follows 43 instruments: SENSEX and the 42 options/)
      await inSight(form, follows, 'what max pain follows')
      await expect(follows).toContainText('45 of the 200 that alerts can follow at once are in use')
      await measured(page, 'max pain', '[role="dialog"]')
      await follows.scrollIntoViewIfNeeded()
      await page.screenshot({ path: info.outputPath(`max-pain-${name}.png`) })
    })

    test('India VIX’s place in its last year, and where it stands now', async ({ page }, info) => {
      await serve(page, '/market-alerts?sheet=edit&alert=24')
      const form = await formOf(page, 'Edit alert')
      const places = form.getByRole('group', { name: 'India VIX in its last year' })
      await inSight(form, places, 'the rank or the percentile')
      await form.getByRole('button', { name: 'Rank', exact: true }).click()
      const level = form.getByLabel('Rank, 1 to 99')
      await level.fill('80')
      await measured(page, 'the IV rank', '[role="dialog"]')
      await level.scrollIntoViewIfNeeded()
      await page.screenshot({ path: info.outputPath(`vix-rank-${name}.png`) })
      await form.getByRole('button', { name: 'Save' }).click()
      await expect(page.getByRole('heading', { name: 'Edit alert' })).toHaveCount(0, SLOW)
      expect(caught.made).toMatchObject([
        { kind: 'vix_rank', params: { what: 'rank', direction: 'below', level: 80 } },
      ])
    })

    test('IV and delta for the options of a list', async ({ page }, info) => {
      await serve(page, '/market-alerts?sheet=list&ref=list:7&name=Options&count=12')
      const form = await formOf(page, 'Alert on a list')
      await form.getByRole('button', { name: 'Delta', exact: true }).click()
      const level = form.getByLabel('Delta level, without its sign')
      await inSight(form, level, 'the delta’s level')
      await expect(form.getByText(/^Only options have IV and delta/)).toBeAttached()
      await form.getByRole('button', { name: 'IV', exact: true }).click()
      await form.getByLabel('IV level, in %').fill('25')
      await measured(page, 'the list alert on IV', '[role="dialog"]')
      await page.screenshot({ path: info.outputPath(`list-iv-${name}.png`) })
      await form.getByRole('button', { name: 'Save' }).click()
      await expect(form.getByText(/It fits\./)).toBeVisible(SLOW)
      expect(caught.made).toMatchObject([
        { ref: 'list:7', kind: 'iv', params: { op: 'crosses_above', level: '25.0' } },
      ])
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
      await expect(form.getByText(/already: the alert goes at once, or at the next trade/)).toBeAttached()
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
      await expect(page.getByRole('heading', { name: 'New alert' })).toHaveCount(0, SLOW)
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
