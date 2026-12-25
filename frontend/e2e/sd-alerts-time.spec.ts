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
 *
 * M10.2 types 5 to 7 (open interest, IV, delta) on an option, upright: each kind's fields, a
 * build-up's words, no candle close, a typed level read back as the service stores it, Save
 * sending the open interest alert's params, the IV kind off with the server's reason until the
 * feed's IV unit is set, and the same sideways and 48 x 48 checks on every form.
 *
 * M10.2 type 4 (a volume spike) on a share, upright: the card's condition with "Warming up until"
 * beside its mark, the form's two ways with their fields, the hour's window off with its reason,
 * Save sending each way's params, and the same sideways and 48 x 48 checks.
 *
 * M10.2 types 3 and 2b (an indicator on candles, and the previous day's high, low and close) on a
 * share, upright and at 320 x 640 with Larger text: the card's condition with its waiting words,
 * the form opening with its kind in sight, each choice's fields, Save sending its params and its
 * candle, and the same checks.
 *
 * M8.14 (an alert on a list): its eight kinds with their fields at both sizes, the rows it says are
 * left out, Save sending the group, and the service's own answer after it.
 */
import { expect, type Locator, type Page, test } from '@playwright/test'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

// The app's first draw takes ten seconds and more on a busy machine, and the list form has eight kinds.
test.describe.configure({ timeout: 120_000 })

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

/** M10.2 types 5 to 7: an open interest alert on a NIFTY call. */
const FIGURE_ROW = {
  ...ROW,
  id: 9,
  kind: 'oi',
  symbol: 'NIFTY15DEC2626000CE',
  exchange: 'NFO',
  instrument_key: 'NSE_FO|45450',
  tick_size: '0.05',
  expiry: '2026-12-15',
  params: { what: 'change', direction: 'up', percent: '10', contract: 'option' },
  frequency: 'per_candle',
  note: '',
  words: {
    condition: 'Open interest up 10% or more',
    meta: 'Once a day · until expiry 15 Dec',
    checks_at: null,
  },
  check: null,
}

/** M10.2 type 4: a volume spike alert on a share, still warming up. */
const VOLUME_ROW = {
  ...ROW,
  id: 11,
  kind: 'volume',
  symbol: 'TATAMOTORS',
  exchange: 'NSE',
  instrument_key: 'NSE_EQ|INE155A01022',
  tick_size: '0.05',
  params: { way: 'window', window: 5, times: '3', floor: 0 },
  frequency: 'every_time',
  candle_min: null,
  cooldown_s: 900,
  note: '',
  words: {
    condition: 'Volume in 5 minutes 3 times the usual',
    meta: 'Every time · wait 15 min · ends 19 Jan 2027',
    checks_at: null,
  },
  check: { code: 'waiting', line: 'Warming up until 10:35', real_time: false },
}

/** M10.2 type 3: an indicator alert on a share, whose earlier candles are still too few. */
const INDICATOR_ROW = {
  ...VOLUME_ROW,
  id: 13,
  kind: 'indicator',
  params: { what: 'ema_ema', direction: 'above', length: 9, slow: 21 },
  frequency: 'at_close',
  candle_min: 15,
  cooldown_s: 0,
  words: {
    condition: 'EMA 9 crosses above EMA 21 on 15-min candles',
    meta: 'At a 15-min candle’s close · ends 19 Jan 2027',
    checks_at: null,
  },
  check: {
    code: 'waiting',
    line: 'Waiting for enough candles: 40 of the 63 it needs so far',
    real_time: false,
  },
}

/** M10.2 type 2b: a break of the previous day's low, before that day's candle is read. */
const PREV_DAY_ROW = {
  ...VOLUME_ROW,
  id: 14,
  kind: 'prev_day',
  params: { what: 'low' },
  frequency: 'per_candle',
  candle_min: 0,
  cooldown_s: 0,
  words: {
    condition: 'Breaks the previous day’s low',
    meta: 'Once a day · ends 19 Jan 2027',
    checks_at: null,
  },
  check: { code: 'waiting', line: 'Waiting for the previous day’s candle', real_time: false },
}

const IV_WAITS =
  'IV alerts wait for one check of Upstox’s IV figures on a trading day. Price, OI and delta alerts work now.'

const OWN_ROWS = [INDICATOR_ROW, PREV_DAY_ROW]

/** M8.14: the list alert the service answers Save with. */
const GROUP_ANSWER = {
  id: 3,
  version: 1,
  ref: 'list:swing',
  name: 'Swing',
  frequency: 'per_candle',
  candle_min: 0,
  cooldown_s: 0,
  ends_at: null,
  status: 'active',
  status_reason: '',
  delivery: 'first_then_digest',
  digest_min: 5,
  note: '',
  covered: 3,
  left_out: ['Only futures and options have open interest; the other rows are left out: 21.'],
  synced_at: NOW,
  created_at: NOW,
  updated_at: NOW,
  members: 3,
  words: { title: 'Swing list', condition: 'Open interest up 10% or more', meta: 'Once a day' },
  follow: '',
}

interface Fixture {
  /** The answer to a change: the saved row, or a refusal. */
  refuse?: { message: string; field: string }
  /** Review L5: the BANKNIFTY contract's alert as well. */
  contract?: boolean
  /** M10.2: the open interest alert as well, and whether the server has the feed's IV unit. */
  figures?: { ivReady: boolean }
  /** M10.2 type 4: the volume spike alert as well. */
  volume?: boolean
  /** The kinds with a module of their own (M10.2 type 3) as well. */
  own?: boolean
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
          segments: { NSE_INDEX: CLOSED, NSE_FO: CLOSED },
          limits: { instruments: 200, instruments_used: 1, active: 500, active_used: 1 },
          prefs: { telegram: true, app: true },
          alerts: [ROW, ...(fixture.contract ? [CONTRACT_ROW] : []), ...(fixture.figures ? [FIGURE_ROW] : []), ...(fixture.volume ? [VOLUME_ROW] : []), ...(fixture.own ? OWN_ROWS : [])],
          ...(fixture.figures && {
            iv: fixture.figures.ivReady
              ? { ready: true, unit: 'percent', reason: '' }
              : { ready: false, unit: null, reason: IV_WAITS },
          }),
          groups: [],
          groups_by_ref: {},
          last_event_id: 0,
          server_time: NOW,
        },
      }),
    '/sudarshan/alerts/api/prefs': () => json({ status: 'success', data: { telegram: true, app: true } }),
    '/sudarshan/alerts/api/events': () =>
      json({ status: 'success', data: { events: [], more: false } }),
    '/sudarshan/alerts/api/alerts/9': (body) => {
      caught.changes.push(body)
      const params = (body as { alert: { params: unknown } }).alert.params
      return json({ status: 'success', data: { ...FIGURE_ROW, version: 3, params } })
    },
    '/sudarshan/alerts/api/alerts/11': (body) => {
      caught.changes.push(body)
      const params = (body as { alert: { params: unknown } }).alert.params
      return json({ status: 'success', data: { ...VOLUME_ROW, version: 3, params } })
    },
    ...Object.fromEntries(
      OWN_ROWS.map((row) => [
        `/sudarshan/alerts/api/alerts/${row.id}`,
        (body: unknown) => {
          caught.changes.push(body)
          const { params } = (body as { alert: { params: unknown } }).alert
          return json({ status: 'success', data: { ...row, version: 3, params } })
        },
      ])
    ),
    '/sudarshan/alerts/api/groups': (body) => {
      const { group } = body as { group: { kind: string; params: unknown } }
      caught.changes.push(group)
      return json({
        status: 'success',
        data: {
          group: { ...GROUP_ANSWER, kind: group.kind, params: group.params },
          fit: 'This alert needs 3 instruments and 3 alerts. In use now: 1 of 200 instruments and 1 of 500 Active alerts. It fits.',
        },
      })
    },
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
  // The first draw waits for the app's scripts, which can take seconds on a busy machine.
  const heading = page.getByRole('heading', { name: 'Market alerts', level: 1 })
  await expect(heading).toBeVisible({ timeout: 30_000 })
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
  // The first draw after a page load takes longer than 5 s on a machine that other tests share.
  await expect(opened).toBeVisible({ timeout: 30_000 })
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

/** The open interest alert's card, its sheet and Edit. */
async function openFigureForm(page: Page) {
  const card = page.locator('[data-alert="9"]')
  await expect(card).toContainText('Open interest up 10% or more')
  await card.click()
  const edit = page.getByRole('dialog').getByRole('button', { name: 'Edit' })
  await settled(page, edit)
  await edit.click()
  const form = page.getByRole('dialog')
  await settled(page, form.getByRole('heading', { name: 'Edit alert' }))
  return form
}

async function noSidewaysNoSmall(page: Page, what: string) {
  const checks = await formChecks(page)
  expect(checks.sideways, `${what}: sideways scroll`).toBe(false)
  expect(checks.small, `${what}: targets under 48 x 48`).toEqual([])
}

/**
 * v0.22.0 phone review M3: "IV" on the form's choice rows was 38 px wide at 320 px and 43 at 360
 * with Larger text, where the row wraps differently from 360 plain (the only size measured till
 * now). Each choice of each kind's form is measured by what a tap lands on.
 */
for (const screen of [
  { label: '320 x 640', viewport: { width: 320, height: 640 }, larger: false },
  { label: '320 x 640 with Larger text', viewport: { width: 320, height: 640 }, larger: true },
  { label: '360 x 800 with Larger text', viewport: { width: 360, height: 800 }, larger: true },
]) {
  test.describe(`the alert form's choices at ${screen.label} (v0.22.0 M3)`, () => {
    test.use({ viewport: screen.viewport, hasTouch: true, isMobile: true })

    test('each choice is 48 dp each way and takes a tap 23.5 px from its middle', async ({ page }, info) => {
      if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page, { figures: { ivReady: true } })
      const form = await openFigureForm(page)
      if (screen.larger) await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
      const kinds = form.getByRole('group', { name: 'Alert when' })
      for (const kind of ['Open interest', 'IV', 'Delta']) {
        await kinds.getByRole('button', { name: kind, exact: true }).click()
        const missed = await form.evaluate((sheet) => {
          const out: string[] = []
          for (const el of sheet.querySelectorAll<HTMLElement>('fieldset button[aria-pressed]')) {
            el.scrollIntoView({ block: 'center' })
            const box = el.getBoundingClientRect()
            const name = (el.textContent ?? '').trim()
            if (box.width < 47.5 || box.height < 47.5) out.push(`${name} is ${box.width} x ${box.height}`)
            const x = box.left + box.width / 2
            const y = box.top + box.height / 2
            for (const [dx, dy] of [[-23.5, 0], [23.5, 0], [0, -23.5], [0, 23.5]]) {
              const hit = document.elementFromPoint(x + dx, y + dy)
              if (!hit || !el.contains(hit))
                out.push(`${name}: a tap ${dx}, ${dy} from its middle lands on "${(hit?.textContent ?? '').trim().slice(0, 24)}"`)
            }
          }
          return out
        })
        expect(missed, `${kind}: choices a tap can miss`).toEqual([])
      }
      await noSidewaysNoSmall(page, 'the form')
      await page.screenshot({ path: info.outputPath('choices.png') })
    })
  })
}

test.describe('open interest, IV and delta on an option, upright (M10.2 types 5 to 7)', () => {
  test.use({ viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true })

  test('the open interest form: a change, a build-up, no candle close, and Save sends them', async ({
    page,
  }, info) => {
    await serve(page, { figures: { ivReady: true } })
    const form = await openFigureForm(page)
    const kinds = form.getByRole('group', { name: 'Alert when' })
    await expect(kinds.getByRole('button', { name: 'Open interest' })).toHaveAttribute('aria-pressed', 'true')
    const watch = form.getByRole('group', { name: 'Watch' })
    await expect(watch.getByRole('button', { name: 'OI change' })).toHaveAttribute('aria-pressed', 'true')
    await expect(form.getByRole('group', { name: 'Way' }).getByRole('button', { name: 'Up' })).toHaveAttribute(
      'aria-pressed',
      'true'
    )
    await expect(form.getByLabel('Open interest change, in %')).toHaveValue('10')
    await expect(form.getByRole('button', { name: 'At candle close' })).toBeDisabled()
    await expect(
      form.getByText(
        'Today this counts from the open interest at the moment you set it. From the next session it counts from the last figure of the session before.'
      )
    ).toBeVisible()
    await expect(page.locator('main')).not.toContainText(/Real-time/)
    await noSidewaysNoSmall(page, 'open interest')
    await page.screenshot({ path: info.outputPath('oi-form-360.png') })

    await watch.getByRole('button', { name: 'Long build-up' }).click()
    await expect(form.getByRole('group', { name: 'Way' })).toHaveCount(0)
    await expect(form.getByText('Price above the previous close and open interest up by:')).toBeVisible()
    await form.getByLabel('Open interest change, in %').fill('5')
    await noSidewaysNoSmall(page, 'build-up')
    await form.getByRole('button', { name: 'Save' }).click()
    await expect(page.getByRole('heading', { name: 'Edit alert' })).toHaveCount(0)
    expect(caught.changes).toHaveLength(1)
    expect(caught.changes[0]).toMatchObject({
      version: 2,
      action: 'edit',
      alert: {
        symbol: 'NIFTY15DEC2626000CE',
        exchange: 'NFO',
        kind: 'oi',
        params: { what: 'long_buildup', percent: '5' },
        frequency: 'per_candle',
        candle: 'day',
      },
    })
  })

  test('IV and delta: each its check and its level read back as the service stores it', async ({ page }, info) => {
    await serve(page, { figures: { ivReady: true } })
    const form = await openFigureForm(page)
    const kinds = form.getByRole('group', { name: 'Alert when' })
    await kinds.getByRole('button', { name: 'IV' }).click()
    await expect(form.getByRole('group', { name: 'How often' }).getByRole('button', { name: 'Once', exact: true })).toHaveAttribute(
      'aria-pressed',
      'true'
    )
    await form.getByLabel('IV level, in %').fill('18.55')
    await expect(form.getByText('Checks at 18.6%')).toBeVisible()
    await expect(form.getByText('IV is Upstox’s own figure for this option, in percent.')).toBeVisible()
    await noSidewaysNoSmall(page, 'IV')
    await page.screenshot({ path: info.outputPath('iv-form-360.png') })

    await kinds.getByRole('button', { name: 'Delta' }).click()
    await form.getByLabel('Delta level, without its sign').fill('0.3')
    await expect(form.getByText('Checks at 0.30')).toBeVisible()
    await expect(form.getByText('From 0.05 to 0.95. A put’s -0.30 is typed 0.30.')).toBeVisible()
    await noSidewaysNoSmall(page, 'delta')
    await page.screenshot({ path: info.outputPath('delta-form-360.png') })
  })

  test('the IV kind is off with the server’s reason until the feed’s IV unit is set', async ({ page }) => {
    await serve(page, { figures: { ivReady: false } })
    const form = await openFigureForm(page)
    const kinds = form.getByRole('group', { name: 'Alert when' })
    await expect(kinds.getByRole('button', { name: 'IV' })).toBeDisabled()
    await expect(kinds.getByText(IV_WAITS)).toBeVisible()
    await expect(kinds.getByRole('button', { name: 'Delta' })).toBeEnabled()
    await noSidewaysNoSmall(page, 'IV off')
  })
})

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

test.describe('a volume spike on a share, upright (M10.2 type 4)', () => {
  test.use({ viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true })

  async function openVolumeForm(page: Page) {
    const card = page.locator('[data-alert="11"]')
    await expect(card).toContainText('Volume in 5 minutes 3 times the usual')
    await expect(card.locator('[data-line="waiting"]')).toContainText('Warming up until 10:35')
    await expect(card.locator('[data-line="waiting"] svg')).toHaveCount(1) // never colour alone
    await card.click()
    const edit = page.getByRole('dialog').getByRole('button', { name: 'Edit' })
    await settled(page, edit)
    await edit.click()
    const form = page.getByRole('dialog')
    await settled(page, form.getByRole('heading', { name: 'Edit alert' }))
    return form
  }

  test('the last minutes: a window, how many times, a least volume, and Save sends them', async ({
    page,
  }, info) => {
    await serve(page, { volume: true })
    const form = await openVolumeForm(page)
    const kinds = form.getByRole('group', { name: 'Alert when' })
    await expect(kinds.getByRole('button', { name: 'Volume' })).toHaveAttribute('aria-pressed', 'true')
    const windows = form.getByRole('group', { name: 'Window' })
    await expect(windows.getByRole('button', { name: '5 min', exact: true })).toHaveAttribute('aria-pressed', 'true')
    await expect(windows.getByRole('button', { name: '60 min' })).toBeDisabled()
    await expect(
      form.getByText(
        'A 60-minute window needs 7 hours of trading before it can be checked, longer than a day’s session.'
      )
    ).toBeVisible()
    await expect(form.getByLabel('Times the usual volume')).toHaveValue('3')
    await expect(form.getByRole('button', { name: 'At candle close' })).toBeDisabled()
    await expect(page.locator('main')).not.toContainText(/Real-time/)
    await noSidewaysNoSmall(page, 'volume, the last minutes')
    await page.screenshot({ path: info.outputPath('volume-form-360.png') })

    await windows.getByRole('button', { name: '15 min' }).click()
    await form.getByLabel('Times the usual volume').fill('2.50')
    await form.getByLabel('At least this volume (optional)').fill('20000')
    await noSidewaysNoSmall(page, 'volume, filled in')
    await form.getByRole('button', { name: 'Save' }).click()
    await expect(page.getByRole('heading', { name: 'Edit alert' })).toHaveCount(0)
    expect(caught.changes).toHaveLength(1)
    expect(caught.changes[0]).toMatchObject({
      version: 2,
      action: 'edit',
      alert: {
        symbol: 'TATAMOTORS',
        exchange: 'NSE',
        kind: 'volume',
        params: { way: 'window', window: 15, times: '2.5', floor: 20000 },
        frequency: 'every_time',
        cooldown_s: 900,
      },
    })
  })

  test('the day’s volume: how many times its 20-day average, once a day, and Save sends it', async ({
    page,
  }) => {
    await serve(page, { volume: true })
    const form = await openVolumeForm(page)
    await form.getByRole('group', { name: 'Compare' }).getByRole('button', { name: 'Day’s volume' }).click()
    await expect(form.getByLabel('Times the 20-day average')).toHaveValue('1.5')
    await expect(form.getByRole('group', { name: 'Window' })).toHaveCount(0)
    await expect(form.getByRole('group', { name: 'Candle' })).toHaveCount(0)
    const often = form.getByRole('group', { name: 'How often' })
    await expect(often.getByRole('button')).toHaveText(['Once a day', 'Once'])
    await expect(often.getByRole('button', { name: 'Once a day' })).toHaveAttribute('aria-pressed', 'true')
    await expect(form.getByText(/read each trading day at 09:05/)).toBeVisible()
    await noSidewaysNoSmall(page, 'volume, the day')
    await form.getByRole('button', { name: 'Save' }).click()
    await expect(page.getByRole('heading', { name: 'Edit alert' })).toHaveCount(0)
    expect(caught.changes[0]).toMatchObject({
      alert: {
        kind: 'volume',
        params: { way: 'day', days: 20, times: '1.5' },
        frequency: 'per_candle',
        candle: 'day',
      },
    })
  })
})

/** One alert's card, its sheet and Edit. */
async function openOwnForm(page: Page, id: number, condition: string, waiting: string) {
  const card = page.locator(`[data-alert="${id}"]`)
  await expect(card).toContainText(condition)
  await expect(card.locator('[data-line="waiting"]')).toContainText(waiting)
  await expect(card.locator('[data-line="waiting"] svg')).toHaveCount(1) // never colour alone
  await card.click()
  const edit = page.getByRole('dialog').getByRole('button', { name: 'Edit' })
  await settled(page, edit)
  await edit.click()
  const form = page.getByRole('dialog')
  await settled(page, form.getByRole('heading', { name: 'Edit alert' }))
  return form
}

/** Whether a choice is whole inside its row, which scrolls sideways on a narrow form. */
const inItsRow = (choice: Locator) =>
  choice.evaluate((el) => {
    const [box, row] = [el.getBoundingClientRect(), (el.parentElement as HTMLElement).getBoundingClientRect()]
    return box.left >= row.left - 0.5 && box.right <= row.right + 0.5
  })

for (const screen of [
  { label: '360 x 800', viewport: { width: 360, height: 800 }, larger: false },
  { label: '320 x 640 with Larger text', viewport: { width: 320, height: 640 }, larger: true },
]) {
  test.describe(`an indicator on candles at ${screen.label} (M10.2 type 3)`, () => {
    test.use({ viewport: screen.viewport, hasTouch: true, isMobile: true })

    test('two EMAs, then the RSI on 60-minute candles, and Save sends them', async ({ page }, info) => {
      if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page, { own: true })
      const form = await openOwnForm(
        page,
        13,
        'EMA 9 crosses above EMA 21 on 15-min candles',
        'Waiting for enough candles: 40 of the 63 it needs so far'
      )
      const kind = form.getByRole('group', { name: 'Alert when' }).getByRole('button', { name: 'Indicator' })
      await expect(kind).toHaveAttribute('aria-pressed', 'true')
      expect(await inItsRow(kind), 'the kind in sight as the form opens').toBe(true)
      await expect(form.getByLabel('First EMA (shorter)')).toHaveValue('9')
      await expect(form.getByLabel('Second EMA (longer)')).toHaveValue('21')
      const candle = form.getByRole('group', { name: 'Candle' })
      await expect(candle.getByRole('button')).toHaveText(['5 min', '15 min', '60 min', 'Day'])
      await expect(candle.getByRole('button', { name: '15 min' })).toHaveAttribute('aria-pressed', 'true')
      await expect(form.getByText(/Checked when each 15-minute candle closes, never inside it/)).toBeVisible()
      await expect(page.locator('main')).not.toContainText(/Real-time/)
      await noSidewaysNoSmall(page, 'two EMAs')
      await page.screenshot({ path: info.outputPath(`indicator-ema-${screen.viewport.width}.png`) })

      // the first EMA longer than the second: refused under its field, nothing sent
      await form.getByLabel('First EMA (shorter)').fill('50')
      await form.getByLabel('Second EMA (longer)').blur()
      await form.getByRole('button', { name: 'Save' }).click()
      await expect(
        form.getByText('The first EMA must be the shorter one: give it a smaller length than the second.')
      ).toBeVisible()
      expect(caught.changes).toEqual([])
      await noSidewaysNoSmall(page, 'a refused length')
      await page.screenshot({ path: info.outputPath(`indicator-refused-${screen.viewport.width}.png`) })

      await form.getByRole('group', { name: 'Watch' }).getByRole('button', { name: 'RSI' }).click()
      await form.getByLabel('RSI level').fill('62.50')
      await form.getByRole('group', { name: 'RSI crosses the level' }).getByRole('button', { name: 'Below' }).click()
      await candle.getByRole('button', { name: '60 min' }).click()
      await noSidewaysNoSmall(page, 'the RSI')
      await page.screenshot({ path: info.outputPath(`indicator-rsi-${screen.viewport.width}.png`) })
      await form.getByRole('button', { name: 'Save' }).click()
      await expect(page.getByRole('heading', { name: 'Edit alert' })).toHaveCount(0)
      expect(caught.changes).toHaveLength(1)
      expect(caught.changes[0]).toMatchObject({
        version: 2,
        action: 'edit',
        alert: {
          symbol: 'TATAMOTORS',
          kind: 'indicator',
          params: { what: 'rsi', direction: 'below', length: 14, level: '62.5' },
          frequency: 'at_close',
          candle: 60,
        },
      })
    })
  })
}

for (const screen of [
  { label: '360 x 800', viewport: { width: 360, height: 800 }, larger: false },
  { label: '320 x 640 with Larger text', viewport: { width: 320, height: 640 }, larger: true },
]) {
  test.describe(`the previous day at ${screen.label} (M10.2 type 2b)`, () => {
    test.use({ viewport: screen.viewport, hasTouch: true, isMobile: true })

    test('its low, then its close with a way, and Save sends them', async ({ page }, info) => {
      if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page, { own: true })
      const form = await openOwnForm(
        page,
        14,
        'Breaks the previous day’s low',
        'Waiting for the previous day’s candle'
      )
      const kind = form.getByRole('group', { name: 'Alert when' }).getByRole('button', { name: 'Previous day' })
      await expect(kind).toHaveAttribute('aria-pressed', 'true')
      expect(await inItsRow(kind), 'the kind in sight as the form opens').toBe(true)
      const what = form.getByRole('group', { name: 'Previous day’s' })
      await expect(what.getByRole('button')).toHaveText(['High broken', 'Low broken', 'Close crossed'])
      await expect(what.getByRole('button', { name: 'Low broken' })).toHaveAttribute('aria-pressed', 'true')
      await expect(form.getByText(/on a Monday it is Friday’s/)).toBeVisible()
      await noSidewaysNoSmall(page, 'the low')
      await page.screenshot({ path: info.outputPath(`prev-day-low-${screen.viewport.width}.png`) })

      await what.getByRole('button', { name: 'Close crossed' }).click()
      const way = form.getByRole('group', { name: 'Crosses the previous close' })
      await way.getByRole('button', { name: 'Either way' }).click()
      await noSidewaysNoSmall(page, 'the close')
      await page.screenshot({ path: info.outputPath(`prev-day-close-${screen.viewport.width}.png`) })
      await form.getByRole('button', { name: 'Save' }).click()
      await expect(page.getByRole('heading', { name: 'Edit alert' })).toHaveCount(0)
      expect(caught.changes).toHaveLength(1)
      expect(caught.changes[0]).toMatchObject({
        alert: {
          kind: 'prev_day',
          params: { what: 'close', direction: 'either' },
          frequency: 'per_candle',
          candle: 'day',
        },
      })
    })
  })
}

for (const screen of [
  { label: '360 x 800', viewport: { width: 360, height: 800 }, larger: false },
  { label: '320 x 640 with Larger text', viewport: { width: 320, height: 640 }, larger: true },
]) {
  test.describe(`an alert on a list at ${screen.label} (M8.14)`, () => {
    test.use({ viewport: screen.viewport, hasTouch: true, isMobile: true })

    test('each of its kinds fits, says what is left out, and Save says what the service answered', async ({
      page,
    }, info) => {
      if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page)
      await page.goto('/market-alerts?sheet=list&ref=list:swing&name=Swing&count=24')
      const form = page.getByRole('dialog')
      await settled(page, form.getByRole('heading', { name: 'Alert on a list' }))
      await expect(form.getByText('Every symbol of Swing (24)')).toBeVisible()
      const kinds = form.getByRole('group', { name: 'Alert when' })
      const names = [
        '% move',
        'Day high/low',
        'VWAP',
        'Volume',
        'Open interest',
        'IV',
        'Delta',
        'Previous day',
      ]
      await expect(kinds.getByRole('button')).toHaveText(names)
      for (const name of [...names.slice(1), 'Open interest']) {
        const kind = kinds.getByRole('button', { name })
        await kind.click()
        await expect(kind).toHaveAttribute('aria-pressed', 'true')
        await noSidewaysNoSmall(page, `the list form, ${name}`)
        await page.screenshot({
          path: info.outputPath(`list-${name.replace(/\W+/g, '-')}-${screen.viewport.width}.png`),
        })
      }
      await expect(form.getByText(/Only futures and options have open interest/)).toBeVisible()
      await form.getByRole('button', { name: 'Save' }).click()
      await expect(form.getByText('List alert set')).toBeVisible()
      await expect(form.getByText(/It fits\./)).toBeVisible()
      await expect(form.getByText(/the other rows are left out: 21\./)).toBeVisible()
      expect(caught.changes).toHaveLength(1)
      expect(caught.changes[0]).toMatchObject({
        ref: 'list:swing',
        name: 'Swing',
        kind: 'oi',
        params: { what: 'change', direction: 'up', percent: '10' },
        delivery: 'first_then_digest',
      })
    })
  })
}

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

/**
 * N16.3 (decision O12): the New alert form saves from where you are, upright and at 320 x 640 with
 * Larger text. Save and Cancel stay at the sheet's foot as it opens and when it is scrolled to its
 * end; How often, Wait, Ends, Send to and Note fold under one "More choices" row that says what is
 * set; the keyboard opens the row and Tab goes on into the choices it folds; every target 48 dp.
 */
for (const size of [
  { width: 360, height: 800, large: false },
  { width: 320, height: 640, large: true },
]) {
  test.describe(`the New alert form at ${size.width} x ${size.height}${size.large ? ', Larger text' : ''} (N16.3)`, () => {
    test.use({ viewport: { width: size.width, height: size.height }, hasTouch: true, isMobile: true })

    test('Save and Cancel at the foot, the less-used choices folded under one row', async ({ page }, info) => {
      if (size.large) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page)
      await page.getByRole('button', { name: 'New', exact: true }).click()
      const form = page.getByRole('dialog')
      await settled(page, form.getByRole('heading', { name: 'New alert' }))
      const onScreen = async (name: string) => {
        const box = await form.getByRole('button', { name, exact: true }).boundingBox()
        return box !== null && box.y >= 0 && box.y + box.height <= size.height + 0.5
      }
      expect(await onScreen('Save'), 'Save on screen as the form opens').toBe(true)
      expect(await onScreen('Cancel'), 'Cancel on screen as the form opens').toBe(true)

      const more = form.getByRole('button', { name: /^More choices/ })
      await expect(more).toHaveAttribute('aria-expanded', 'false')
      await expect(more).toContainText('Once · ends in 60 days · Telegram and app')
      await expect(form.getByRole('group', { name: 'How often' })).toHaveCount(0)
      await page.screenshot({ path: info.outputPath(`new-alert-folded-${size.width}.png`) })

      // The keyboard opens the row, and Tab goes on into the choices it folds.
      await more.focus()
      await page.keyboard.press('Enter')
      await expect(more).toHaveAttribute('aria-expanded', 'true')
      await page.keyboard.press('Tab')
      await expect(
        form.getByRole('group', { name: 'How often' }).getByRole('button', { name: 'Once', exact: true })
      ).toBeFocused()
      for (const name of ['How often', 'Ends', 'Send to']) await expect(form.getByRole('group', { name })).toBeVisible()
      await expect(form.getByLabel('Wait between alerts')).toBeVisible()
      const note = form.getByLabel('Note (optional)')
      await note.scrollIntoViewIfNeeded()
      await expect(note).toBeInViewport()
      expect(await onScreen('Save'), 'Save on screen at the end of the form').toBe(true)
      const checks = await formChecks(page)
      expect(checks.sideways, 'sideways scroll').toBe(false)
      expect(checks.small, 'targets under 48 x 48').toEqual([])
      await page.screenshot({ path: info.outputPath(`new-alert-open-${size.width}.png`) })
    })
  })
}

/**
 * v0.24.0 phone review L4: as the New alert form opens, its first fields are on the screen above
 * the foot (at 320 x 640 the Price level box was under Save and Cancel, at 360 x 800 with Larger
 * text the Watch choices were), and nothing of the form shows under the foot (a 12 to 18 px strip
 * scrolled past below it at every size). At 360 x 800 and 320 x 640, each at both text sizes.
 */
type Box = { x: number; y: number; width: number; height: number }
for (const size of [
  { width: 360, height: 800, large: false },
  { width: 360, height: 800, large: true },
  { width: 320, height: 640, large: false },
  { width: 320, height: 640, large: true },
]) {
  test.describe(`the New alert form as it opens at ${size.width} x ${size.height}${size.large ? ', Larger text' : ''} (review L4)`, () => {
    // The sheet's fade runs on the browser's own clock: settled at once, so the shot is the form.
    test.use({
      viewport: { width: size.width, height: size.height },
      hasTouch: true,
      isMobile: true,
      contextOptions: { reducedMotion: 'reduce' },
    })

    test('the level and what it watches show above the foot, and nothing shows under the foot', async ({ page }, info) => {
      if (size.large) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page)
      await page.getByRole('button', { name: 'New', exact: true }).click()
      const form = page.getByRole('dialog')
      await settled(page, form.getByRole('heading', { name: 'New alert' }))
      const foot = form.getByTestId('form-foot')
      const scroller = form.locator('form').locator('xpath=..')
      const top = (await foot.boundingBox()) as Box
      const parts = { level: form.getByLabel('Price level'), watch: form.getByRole('group', { name: 'Watch' }) }
      const boxes: Record<string, Box> = {}
      for (const [name, part] of Object.entries(parts)) boxes[name] = (await part.boundingBox()) as Box
      info.annotations.push({ type: 'as it opens', description: JSON.stringify({ foot: top, ...boxes }) })
      await page.screenshot({ path: info.outputPath(`new-alert-opens-${size.width}${size.large ? 'L' : ''}.png`) })
      for (const [name, box] of Object.entries(boxes)) {
        expect(box.y, `${name} starts on the screen`).toBeGreaterThanOrEqual(0)
        expect(box.y + box.height, `${name} ends above the foot`).toBeLessThanOrEqual(top.y + 0.5)
      }
      // The foot ends where the sheet's scrolling part ends: no strip of the form under it, as
      // the form opens, scrolled part way and scrolled to its end.
      const strip = () =>
        scroller.evaluate((node) => {
          const foot = node.querySelector('[data-testid="form-foot"]') as HTMLElement
          return node.getBoundingClientRect().bottom - foot.getBoundingClientRect().bottom
        })
      expect(await strip(), 'what shows under the foot as it opens, px').toBeLessThanOrEqual(0.5)
      await scroller.evaluate((node) => node.scrollTo({ top: node.scrollHeight / 3 }))
      expect(await strip(), 'what shows under the foot scrolled part way, px').toBeLessThanOrEqual(0.5)
      await scroller.evaluate((node) => node.scrollTo({ top: node.scrollHeight }))
      expect(await strip(), 'what shows under the foot at the end, px').toBeLessThanOrEqual(0.5)
      const end = await scroller.evaluate((node) => {
        const last = node.querySelector('[data-testid="form-foot"]') as HTMLElement
        return { scrolled: node.scrollTop + node.clientHeight >= node.scrollHeight - 1, footBottom: last.getBoundingClientRect().bottom }
      })
      expect(end.scrolled, 'scrolled to the end').toBe(true)
      const checks = await formChecks(page)
      expect(checks.sideways, 'sideways scroll').toBe(false)
      expect(checks.small, 'targets under 48 x 48').toEqual([])
      // Nor does the sheet scroll sideways: a row of kinds too long for it scrolls inside itself.
      const wide = await scroller.evaluate((node) => {
        const kinds = node.querySelector('fieldset') as HTMLElement
        return {
          sheet: node.scrollWidth - node.clientWidth,
          kinds: kinds.getBoundingClientRect().right - (node.querySelector('form') as HTMLElement).getBoundingClientRect().right,
        }
      })
      expect(wide.sheet, 'the sheet scrolls sideways, px').toBeLessThanOrEqual(1)
      expect(wide.kinds, 'the kinds reach past the form, px').toBeLessThanOrEqual(0.5)
    })
  })
}
