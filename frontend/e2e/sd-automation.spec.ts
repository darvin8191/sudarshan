/**
 * Automation on the phone (M12.1, M12.11, C6), in a real browser: the step in front of "Set to
 * Live" at 360 x 800, at 320 x 640 with Larger text, and on its side. The strategy's Sandbox record
 * with the journal's result, what is missing for a sound decision, what its orders will be, and
 * the phrase: each whole and inside the sheet, every target 48 x 48, no sideways scroll, no
 * contrast finding. The second tap of a double tap does not close the step that opened under the
 * finger; three quick taps on Set to Live send one change; Back closes the step. The card says
 * what is left to do after an exit alert that came while the market was closed. Deleting a strategy,
 * from Edit: the question whole, one change for three quick taps, and its log still there to read.
 *
 * Nothing reaches a server: every answer is a fixture here, and the changes it makes (a
 * strategy's mode, a delete) are answered by a fixture and counted. No order address is ever asked. The page's
 * clock is Monday 16 November 2026, 10:20 in India. Every name and figure is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-automation.spec.ts
 */
import AxeBuilder from '@axe-core/playwright'
import { expect, type Locator, type Page, test } from '@playwright/test'
import { watchUnrouted } from './sd-routes'
import { ticketCuts } from './sd-ticket'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

const NOW = Date.parse('2026-11-16T10:20:00+05:30')
const FUTURE = 'NIFTY24NOV26FUT'
/** The longest name a strategy may have: 40 letters. */
const NAME = 'NIFTY opening range breakout 5m carry v2'
const NGINX =
  '<html>\r\n<head><title>404 Not Found</title></head>\r\n<body>\r\n<center><h1>404 Not Found</h1></center>\r\n<hr><center>nginx</center>\r\n</body>\r\n</html>'

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})

const strategy = (over: Record<string, unknown> = {}) => ({
  id: 1,
  name: NAME,
  state: 'active',
  stopped_why: null,
  mode: 'sandbox',
  chart: 'NSE:NIFTY1!',
  kind: 'future',
  exchange: 'NFO',
  underlying: 'NIFTY',
  expiry_rule: 'month',
  strike_offset: null,
  product: 'NRML',
  direction: 'both',
  size_mode: 'fixed',
  lots: 1,
  quantity: null,
  multiplier: null,
  max_lots: null,
  max_age_s: 30,
  max_alerts_day: 20,
  roll_on_expiry_day: true,
  no_entry_before_stop_min: 15,
  token_tail: 'Ab3x',
  created_ms: Date.parse('2026-11-02T18:00:00+05:30'),
  updated_ms: Date.parse('2026-11-02T18:00:00+05:30'),
  version: 3,
  trades: 'NIFTY future, this month · Carry · 1 lot',
  last_target: 0,
  held_exchange: null,
  held_symbol: null,
  held_side: null,
  held_since_ms: null,
  held_note: null,
  unsent_note: null,
  alerts_today: 2,
  last_alert: null,
  quiet_days: 0,
  held_book: null,
  ...over,
})

/** Everything missing at once: the longest the step can be. */
const RECORD = {
  status: 'success',
  record: {
    since_ms: Date.parse('2026-11-11T09:20:00+05:30'),
    since: 'changed',
    alerts: 31,
    days: 2,
    sent: 18,
    exits: 0,
    nothing: 6,
    not_confirmed: 1,
    refused: 6,
  },
  checks: [
    {
      key: 'days',
      ok: false,
      sentence:
        'It sent orders on 2 market days so far. Let it run there for 3 or more, an expiry day among them.',
    },
    {
      key: 'exits',
      ok: false,
      sentence:
        'No exit alert of it has closed a position yet. See one work first: an exit that does not come leaves a real position open.',
    },
    {
      key: 'refused',
      ok: false,
      sentence:
        '6 alerts sent nothing: 3 came late, 2 came while the market was closed, 1 could not be read. Read each in the Log.',
    },
    {
      key: 'not_confirmed',
      ok: false,
      sentence: '1 order was not confirmed. See in the Log what became of it.',
    },
    { key: 'stage', ok: false, sentence: 'Automation is in Sandbox only. Live comes in a later release.' },
    {
      key: 'guard',
      ok: false,
      sentence:
        'The risk guard does not cover Live orders yet, so no daily loss limit would stop this strategy. Live waits for it.',
    },
  ],
  orders: [
    'Each entry is 1 lot (65) of NIFTY 24 Nov FUT, Carry (NRML), at the market price.',
    'An alert that turns it the other way sends 130 in one order: 65 to close and 65 to open.',
    `Once Live, ${NAME} stays Active: its next alert in market hours goes to Upstox, with real money.`,
  ],
  live_allowed: false,
  live_blocked_why: 'Automation is in Sandbox only. Live comes in a later release.',
}
const READY = {
  ...RECORD,
  record: { ...RECORD.record, since: 'made', days: 5, exits: 9, not_confirmed: 0, refused: 0 },
  checks: [
    { key: 'days', ok: true, sentence: 'It sent orders on 5 market days.' },
    { key: 'exits', ok: true, sentence: 'Its exit alert works: 9 exits sent.' },
    { key: 'refused', ok: true, sentence: 'No alert was refused.' },
    {
      key: 'guard',
      ok: true,
      sentence: 'The risk guard covers Live orders: your limits and the kill switch apply to it.',
    },
  ],
  live_allowed: true,
  live_blocked_why: null,
}

const LINE = {
  id: 7,
  strategy_id: 1,
  received_ms: NOW - 3_600_000,
  fired_s: (NOW - 3_600_000) / 1000,
  verdict: 'sent',
  sentence: `${NAME}: exit sent for NIFTY 24 Nov FUT.`,
  exchange: 'NFO',
  symbol: FUTURE,
  action: 'SELL',
  quantity: 65,
  target: 0,
  mode: 'sandbox',
  order_id: '26111600000001',
  tv_delay_ms: 1200,
  answer_ms: 310,
}

const routes = watchUnrouted()
/** Every address that places, changes or cancels an order. */
const ORDER_ADDRESSES = /(order|closeposition|close_position|close_all_positions)$/
let caught = {
  outside: [] as string[],
  orders: [] as string[],
  modes: [] as unknown[],
  deletes: [] as unknown[],
}
test.beforeEach(() => {
  caught = { outside: [], orders: [], modes: [], deletes: [] }
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
  expect(caught.orders, 'an order call: this page sends none').toEqual([])
})

interface Fixture {
  strategies?: unknown[]
  live?: boolean
  fenced?: boolean
  /** Hold the answer to a change until this settles. */
  hold?: Promise<void>
}

async function serve(page: Page, path: string, fixture: Fixture = {}) {
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => {
      caught.outside.push(route.request().url())
      return route.abort()
    }
  )
  await routes.catchUnrouted(page)
  let strategies = fixture.strategies ?? [strategy()]
  let deleted: unknown[] = []
  const list = () => ({
    status: 'success',
    stage: fixture.live ? 'on' : 'sandbox',
    stage_words: fixture.live
      ? 'Automation may send Live orders for strategies you set to Live.'
      : 'Automation is in Sandbox only.',
    live_allowed: fixture.live === true,
    live_blocked_why: fixture.live
      ? null
      : 'Automation is in Sandbox only. Live comes in a later release.',
    kill_switch_on: false,
    notes: [],
    strategies,
    deleted,
  })
  const answers: Record<string, unknown> = {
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
    '/auth/analyzer-mode': { status: 'success', data: { analyze_mode: true, mode: 'analyze' } },
    '/api/broker/capabilities': {
      status: 'success',
      data: { broker_type: 'stock', broker_name: 'upstox' },
    },
    '/sudarshan/risk/state': { status: 'success', data: { stage: 'sandbox' } },
    '/sudarshan/automation/api/others': { status: 'success', others: [] },
    '/sudarshan/automation/api/record': fixture.live ? READY : RECORD,
    '/sudarshan/journal/api/analytics': {
      status: 'success',
      enabled: true,
      data: {
        metrics: { trips: 14, wins: 8, losses: 6, net_paise: -1_23_456_00, charges_paise: 4_820_35 },
      },
    },
  }
  await page.route(
    (url) => url.pathname in answers,
    (route) => route.fulfill(json(answers[new URL(route.request().url()).pathname]))
  )
  await page.route('**/sudarshan/automation/api/list', (route) => route.fulfill(json(list())))
  await page.route('**/admin/api/*', (route) =>
    route.fulfill(json({ status: 'error', message: 'not here' }, 404))
  )
  await page.route('**/socket.io/**', (route) => route.abort())
  // What a stranger is told at an alert link: nginx's own page, or the app's answer to a look.
  await page.route('**/sudarshan/tv/check', (route) =>
    route.fulfill(
      fixture.fenced
        ? { status: 404, contentType: 'text/html', body: NGINX }
        : { status: 405, contentType: 'text/html', body: '<h1>Method Not Allowed</h1>' }
    )
  )
  await page.route('**/sudarshan/automation/api/mode', async (route) => {
    caught.modes.push(route.request().postDataJSON())
    await fixture.hold
    strategies = [strategy({ mode: 'live', version: 4 })]
    return route.fulfill(json({ status: 'success', strategy: strategies[0], messages: {} }))
  })
  await page.route('**/sudarshan/automation/api/delete', async (route) => {
    caught.deletes.push(route.request().postDataJSON())
    await fixture.hold
    strategies = []
    deleted = [{ id: 1, name: NAME, deleted_ms: NOW }]
    return route.fulfill(
      json({
        status: 'success',
        message: `${NAME} is deleted. Its alert link no longer works, so remove its alert in TradingView too. Its log is kept.`,
      })
    )
  })
  await page.route('**/sudarshan/automation/api/alerts**', (route) =>
    route.fulfill(json({ status: 'success', alerts: [LINE], more: false }))
  )
  await page.route(
    (url) => ORDER_ADDRESSES.test(url.pathname),
    (route) => {
      caught.orders.push(new URL(route.request().url()).pathname)
      return route.fulfill(json({ status: 'error', message: 'No order in this test.' }, 403))
    }
  )
  await page.clock.install({ time: NOW })
  await page.goto(path)
  // Behind an open sheet the page's own heading is out of the accessibility tree: the card is asked.
  await expect(page.getByTestId('auto-card-1')).toBeVisible()
}

const stepOf = (page: Page) => page.getByRole('dialog', { name: 'Before Live' })

/** Each part of the step scrolled into view in turn, whole and inside the sheet's sides. */
async function whole(step: Locator) {
  const out: string[] = []
  for (const part of await step.locator('section, [data-testid^="auto-check-"], button').all()) {
    await part.scrollIntoViewIfNeeded()
    const box = await part.boundingBox()
    const sheet = await step.boundingBox()
    if (!box || !sheet) continue
    if (box.x < sheet.x - 0.5 || box.x + box.width > sheet.x + sheet.width + 0.5)
      out.push(`${(await part.textContent())?.slice(0, 40)} reaches past the sheet`)
  }
  return out
}

const smallTargets = (step: Locator) =>
  step.evaluate((dialog) =>
    [...dialog.querySelectorAll<HTMLElement>('button, a[href], input')]
      .map((el) => ({ el, box: el.getBoundingClientRect() }))
      .filter(({ box }) => box.width > 1 && (box.width < 47.5 || box.height < 47.5))
      .map(({ el, box }) => `${el.textContent || el.getAttribute('aria-label')} ${box.width}x${box.height}`)
  )

const sideways = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)

for (const screen of [
  { label: 'at 360 x 800', viewport: { width: 360, height: 800 }, text: 'usual' },
  { label: 'at 320 x 640 with Larger text', viewport: { width: 320, height: 640 }, text: 'large' },
  { label: 'on its side', viewport: { width: 800, height: 360 }, text: 'usual' },
] as const) {
  test.describe(`the step before Live ${screen.label}`, () => {
    test.use({ viewport: screen.viewport, hasTouch: true, isMobile: true })
    test.beforeEach(async ({ page }) => {
      if (screen.text === 'large')
        await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
    })

    test('everything missing: the record, what to look at, its orders and why it stays in the Sandbox', async ({
      page,
    }, info) => {
      await serve(page, '/automation?sheet=live&id=1')
      const step = stepOf(page)
      await expect(step.getByTestId('auto-record')).toBeVisible()
      await expect(step.getByTestId('auto-check-fence')).toHaveAttribute('data-ok', 'false')
      await expect(step.getByTestId('auto-missing')).toHaveText('7 to look at first.')
      await expect(step.getByTestId('auto-record')).toContainText('18 on 2 market days')
      await expect(step.getByTestId('auto-result')).toHaveText('−₹1,23,456.00')
      await expect(
        step.getByText('Since 11 Nov, when what it trades was last changed.')
      ).toBeVisible()
      await page.screenshot({ path: info.outputPath('step-top.png') })
      expect(await whole(step), 'a part past the sheet').toEqual([])
      expect(await ticketCuts(step), 'something cut').toEqual([])
      expect(await smallTargets(step), 'targets under 48 x 48').toEqual([])
      expect(await sideways(page), 'sideways scroll').toBe(false)
      const button = step.getByRole('button', { name: 'Set to Live' })
      await button.scrollIntoViewIfNeeded()
      await expect(button).toBeInViewport({ ratio: 0.99 })
      await expect(button).toBeDisabled()
      await expect(step.getByTestId('auto-live-blocked')).toContainText('stays in the Sandbox.')
      await expect(step.getByLabel('Confirm phrase', { exact: true })).toHaveCount(0)
      await page.screenshot({ path: info.outputPath('step-foot.png') })
      const scan = await new AxeBuilder({ page })
        .include('[role="dialog"]')
        .withRules(['color-contrast', 'link-in-text-block'])
        .analyze()
      expect(scan.violations.map((each) => each.id)).toEqual([])
      expect(caught.modes).toEqual([])
    })

    test('nothing missing: the phrase, three quick taps, one change, and the card says Live', async ({
      page,
    }, info) => {
      let answer = () => {}
      const hold = new Promise<void>((resolve) => {
        answer = resolve
      })
      await serve(page, '/automation?sheet=live&id=1', { live: true, fenced: true, hold })
      const step = stepOf(page)
      await expect(step.getByTestId('auto-check-fence')).toHaveAttribute('data-ok', 'true')
      await expect(step.getByTestId('auto-missing')).toHaveText('Nothing is missing.')
      const button = step.getByRole('button', { name: 'Set to Live' })
      await expect(button).toBeDisabled()
      await page.clock.runFor(600) // the sheet's half second against a double tap
      await step.getByLabel('Confirm phrase', { exact: true }).fill('STOP')
      await button.scrollIntoViewIfNeeded()
      await expect(button).toBeInViewport({ ratio: 0.99 })
      expect(await ticketCuts(step)).toEqual([])
      await page.screenshot({ path: info.outputPath('ready.png') })
      const at = await button.boundingBox()
      if (!at) throw new Error('the button is not on screen')
      for (let taps = 0; taps < 3; taps += 1)
        await page.touchscreen.tap(at.x + at.width / 2, at.y + at.height / 2)
      await expect.poll(() => caught.modes.length).toBe(1)
      answer()
      await expect(step).toHaveCount(0)
      expect(caught.modes).toEqual([{ id: 1, version: 3, mode: 'live', phrase: 'STOP' }])
      await expect(page.getByTestId('auto-mode')).toHaveText('Live')
    })
  })
}

for (const screen of [
  { label: 'at 360 x 800', viewport: { width: 360, height: 800 }, text: 'usual' },
  { label: 'at 320 x 640 with Larger text', viewport: { width: 320, height: 640 }, text: 'large' },
] as const) {
  test.describe(`deleting a strategy ${screen.label}`, () => {
    test.use({ viewport: screen.viewport, hasTouch: true, isMobile: true })

    test('Edit, the question, three quick taps, one delete, and its log can still be read', async ({
      page,
    }, info) => {
      if (screen.text === 'large')
        await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      let answer = () => {}
      const hold = new Promise<void>((resolve) => {
        answer = resolve
      })
      await serve(page, '/automation?sheet=edit&id=1', { hold })
      const way = page.getByRole('button', { name: 'Delete this strategy' })
      await page.clock.runFor(600) // the sheet's half second against a double tap
      await way.scrollIntoViewIfNeeded()
      await expect(way).toBeInViewport({ ratio: 0.99 })
      await page.screenshot({ path: info.outputPath('edit-foot.png') })
      await way.tap()
      const asked = page.getByRole('dialog', { name: 'Delete this strategy?' })
      await expect(asked.getByText(NAME, { exact: true })).toBeVisible()
      await page.clock.runFor(600)
      expect(await ticketCuts(asked), 'something cut').toEqual([])
      expect(await smallTargets(asked), 'targets under 48 x 48').toEqual([])
      expect(await sideways(page), 'sideways scroll').toBe(false)
      await page.screenshot({ path: info.outputPath('question.png') })
      const scan = await new AxeBuilder({ page })
        .include('[role="dialog"]')
        .withRules(['color-contrast', 'link-in-text-block'])
        .analyze()
      expect(scan.violations.map((each) => each.id)).toEqual([])
      const button = asked.getByRole('button', { name: 'Delete it' })
      const at = await button.boundingBox()
      if (!at) throw new Error('the button is not on screen')
      for (let taps = 0; taps < 3; taps += 1)
        await page.touchscreen.tap(at.x + at.width / 2, at.y + at.height / 2)
      await expect.poll(() => caught.deletes.length).toBe(1)
      answer()
      await expect(asked).toHaveCount(0)
      await expect(page.getByTestId('auto-card-1')).toHaveCount(0)
      expect(caught.deletes).toEqual([{ id: 1, version: 3 }])
      expect(new URL(page.url()).search).toBe('')
      const gone = page.getByRole('region', { name: 'Deleted strategies' }).getByRole('button')
      await gone.scrollIntoViewIfNeeded()
      expect((await gone.boundingBox())?.height).toBeGreaterThanOrEqual(47.5)
      expect(await sideways(page), 'sideways scroll').toBe(false)
      await page.screenshot({ path: info.outputPath('gone.png') })
      await gone.tap()
      const log = page.getByRole('dialog', { name: `Log: ${NAME}` })
      await expect(log.getByText(LINE.sentence)).toBeVisible()
    })
  })
}

test.describe('Automation on a 360 px phone', () => {
  test.use({ viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true })

  test('Stop, then the record: a double tap does not close the step it opened, and Back does', async ({
    page,
  }) => {
    await serve(page, '/automation')
    await page.getByRole('button', { name: 'Stop', exact: true }).tap()
    await page.clock.runFor(600)
    const open = page.getByRole('button', { name: 'Its record, before Live' })
    await open.scrollIntoViewIfNeeded()
    const at = await open.boundingBox()
    if (!at) throw new Error('the button is not on screen')
    // The page's clock stands still from here, so the half second is counted, not raced.
    await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 5_000)
    await page.touchscreen.tap(at.x + at.width / 2, at.y + at.height / 2)
    await expect(stepOf(page)).toBeVisible()
    await page.clock.runFor(120)
    // The second tap, on the step or on the dim around it: swallowed either way.
    await page.touchscreen.tap(at.x + at.width / 2, at.y + at.height / 2)
    await page.clock.runFor(300)
    await expect(stepOf(page)).toBeVisible()
    await page.clock.resume()
    await expect(stepOf(page).getByTestId('auto-record')).toBeVisible()
    expect(new URL(page.url()).search).toBe('?sheet=live&id=1')
    expect(caught.modes).toEqual([])
    await page.goBack()
    await expect(stepOf(page)).toHaveCount(0)
    expect(new URL(page.url()).pathname + new URL(page.url()).search).toBe('/automation')
  })

  test('a card with an exit left undone by a closed market says it whole, with its way to Positions', async ({
    page,
  }, info) => {
    await serve(page, '/automation', {
      strategies: [
        strategy({
          held_exchange: 'NFO',
          held_symbol: FUTURE,
          held_side: 'long',
          held_since_ms: NOW - 86_400_000,
          last_target: 1,
          unsent_note: `An exit alert came at 15:40 on Fri 13 Nov while the market was closed and was not sent. ${NAME} still holds long NIFTY 24 Nov FUT. Close it yourself in Positions.`,
        }),
      ],
    })
    const note = page.getByTestId('auto-unsent')
    await note.scrollIntoViewIfNeeded()
    await expect(note).toBeInViewport({ ratio: 0.99 }) // a hairline of the box is a rounding
    await expect(note.locator('svg')).toHaveCount(1)
    const way = await note.getByRole('link', { name: 'Open Positions' }).boundingBox()
    expect(way?.height).toBeGreaterThanOrEqual(47.5)
    expect(await sideways(page), 'sideways scroll').toBe(false)
    await page.screenshot({ path: info.outputPath('unsent.png') })
    const scan = await new AxeBuilder({ page })
      .include('main')
      .withRules(['color-contrast', 'link-in-text-block'])
      .analyze()
    expect(scan.violations.map((each) => each.id)).toEqual([])
  })
})
