/**
 * A position's Stop, Target and Exit part on the phone (M5.20 M6.9, N9.3), in a real browser:
 * the Positions page at 360 x 800, and at 320 x 640 with Larger text. The three actions sit in
 * one row, or wrap whole, clear of Exit and Add, each a 48 dp target; Stop opens the app's own
 * order ticket already filled in, with what the order would lose under it; and the second tap
 * of a double tap on Stop presses nothing in the ticket that opened under the finger.
 *
 * Modify stop, with one stop working, opens that stop's own modify sheet over the position
 * (N14.2): whole and on screen at both sizes, a double tap presses nothing in it, three quick taps
 * send one modify, and a modify whose answer is lost reads "not confirmed" on the stop's line.
 * Exit with a stop working says the stop stays working, and Exit all names what it closes and what
 * it leaves (N14.4), each question whole and on screen. The header above the first position takes
 * two rows (N14.5): the title with where the figures stand, Export and Refresh as named icons, and
 * the total with Exit all.
 *
 * Nothing reaches a server: every answer is a fixture here, an order address is counted and
 * refused, and no test presses Place but the three at the end (v0.23.0 review H2), whose Place
 * is answered by a fixture and counted; the N14.2 tests answer the modify address with a fake
 * that counts what it is sent. Every value is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-positions.spec.ts
 */
import { expect, type Locator, type Page, type Route, test } from '@playwright/test'
import { notHere, watchUnrouted } from './sd-routes'
import { ticketCuts } from './sd-ticket'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

/** 10:00 on Monday 7 December 2026 in India: a market open. */
const NOW = Date.UTC(2026, 11, 7, 4, 30, 0)
const CALL = 'NIFTY10DEC2625900CE'

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})

const POSITION = {
  symbol: CALL,
  exchange: 'NFO',
  product: 'MIS',
  quantity: 65,
  average_price: 110,
  ltp: 118,
  pnl: 520,
  pnlpercent: 7.27,
  day_buy_quantity: 65,
  day_sell_quantity: 0,
}
const BOUGHT = {
  symbol: CALL,
  exchange: 'NFO',
  action: 'BUY',
  quantity: 65,
  price: 0,
  trigger_price: 0,
  pricetype: 'MARKET',
  product: 'MIS',
  orderid: 'B1',
  order_status: 'complete',
  timestamp: '2026-12-07 09:20:00',
}
const STOP = {
  ...BOUGHT,
  action: 'SELL',
  pricetype: 'SL',
  price: 87.1,
  trigger_price: 88,
  orderid: 'S1',
  order_status: 'trigger pending',
  timestamp: '2026-12-07 09:21:00',
}

/** Every address that places, changes or cancels an order: counted, and refused. */
const ORDER_ADDRESSES =
  /(placeorder|placesmartorder|basketorder|splitorder|modifyorder|cancelorder|cancelallorder|closeposition|close_position|close_all_positions|cancel_order|cancel_all_orders|modify_order)$/

const routes = watchUnrouted()
/** Read by the page or its ticket and left unanswered here on purpose; a new read fails. */
const LEFT_UNANSWERED = [
  '/admin/api/holidays',
  '/sudarshan/journal/api/charges/estimate',
  '/sudarshan/risk/state',
]

let caught = { outside: [] as string[], sent: [] as string[], modifies: [] as unknown[] }
/** N14.2: how the fake modify address answers in this test; null refuses it like any order call. */
let answerModify: ((route: Route) => unknown) | null = null
/** v0.26.0: how the order book answers from now on in this test; null gives the page's own fixture. */
let answerOrders: ((route: Route) => unknown) | null = null
test.beforeEach(() => {
  caught = { outside: [], sent: [], modifies: [] }
  answerModify = null
  answerOrders = null
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
  expect(caught.sent, 'an order call: no test here sends one').toEqual([])
})

/** A Place the fixture answers (review H2): counted, and what the order book says after it. */
interface Placing {
  /** `placed`: answered with order S1. `cut`: no answer at all, as a timeout is. */
  answer: 'placed' | 'cut'
  /** The order book after the Place; null leaves it as it was (Upstox's book lagging). */
  bookAfter: unknown[] | null
  calls: number
  /** Order book reads asked after the Place. */
  readsAfter: number
}

/**
 * What the server answers at `/admin/api/timings` (blueprints/admin.py `api_timings_list`) on
 * Monday 7 December 2026: each exchange's admin row, and `market_status`, the day's session from
 * 09:15 to 15:30 in epoch milliseconds, which the screens read to say whether the market is open.
 */
function timingsAnswer() {
  const midnight = Date.UTC(2026, 11, 6, 18, 30) // 00:00 on 7 December in India
  const rows = ['NSE', 'BSE', 'NFO', 'BFO'].map((exchange) => ({
    exchange,
    start_time: '09:15',
    end_time: '15:30',
    start_offset: 33_300_000,
    end_offset: 55_800_000,
  }))
  return {
    status: 'success',
    data: rows,
    market_status: rows.map((row) => ({
      exchange: row.exchange,
      start_time: midnight + row.start_offset,
      end_time: midnight + row.end_offset,
    })),
    today_timings: rows.map(({ exchange, start_time, end_time }) => ({ exchange, start_time, end_time })),
    today: '2026-12-07',
    exchanges: rows.map((row) => row.exchange),
  }
}

async function serve(
  page: Page,
  orders: unknown[],
  position: unknown = POSITION,
  placing: Placing | null = null
) {
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => {
      caught.outside.push(route.request().url())
      return route.abort()
    }
  )
  await routes.catchUnrouted(page)
  for (const path of LEFT_UNANSWERED)
    await page.route(`**${path}*`, (route) => route.fulfill(notHere()))
  await page.route(
    (url) => ORDER_ADDRESSES.test(url.pathname),
    (route) => {
      const path = new URL(route.request().url()).pathname
      if (path === '/modify_order' && answerModify) {
        caught.modifies.push(route.request().postDataJSON())
        return answerModify(route)
      }
      caught.sent.push(path)
      return route.fulfill(json({ status: 'error', message: 'This is a test: no order was sent.' }, 400))
    }
  )
  await page.clock.install({ time: NOW })
  // The app's own push connection stays down here: the page reads its books once.
  await page.route('**/socket.io/**', (route) => route.abort())
  await page.route('**/auth/session-status*', (route) =>
    route.fulfill(
      json({
        status: 'success',
        authenticated: true,
        logged_in: true,
        user: 'owner',
        broker: 'upstox',
        api_key: 'test-key',
        broker_session_expired: false,
        active_sessions: 1,
      })
    )
  )
  await page.route('**/auth/csrf-token', (route) => route.fulfill(json({ csrf_token: 'token' })))
  await page.route('**/auth/app-info', (route) =>
    route.fulfill(json({ status: 'success', version: 'test' }))
  )
  await page.route('**/auth/analyzer-mode', (route) =>
    route.fulfill(json({ status: 'success', data: { analyze_mode: false, mode: 'live' } }))
  )
  await page.route('**/api/broker/capabilities', (route) =>
    route.fulfill(json({ status: 'success', data: { broker_type: 'stock', broker_name: 'upstox' } }))
  )
  await page.route('**/api/websocket/apikey', (route) =>
    route.fulfill(json({ status: 'success', api_key: 'test-key' }))
  )
  // A host that resolves nowhere: no market-data socket opens, and the page says so.
  await page.route('**/api/websocket/config', (route) =>
    route.fulfill(json({ status: 'success', websocket_url: 'ws://proxy.invalid/proxy' }))
  )
  // The server's own answer (blueprints/admin.py): the admin rows, and `market_status`, today's
  // sessions in epoch milliseconds, which is what tells a screen the market is open. Without it
  // every screen here read the market as closed at 10:00 (v0.24.0 phone review, fixture gap).
  await page.route('**/admin/api/timings', (route) => route.fulfill(json(timingsAnswer())))
  await page.route('**/sudarshan/session/instrument*', (route) =>
    route.fulfill(
      json({ status: 'success', data: { day: '2026-12-07', stops_at: null, closing: null } })
    )
  )
  await page.route('**/api/v1/**', (route) => {
    const path = new URL(route.request().url()).pathname.replace('/api/v1/', '')
    if (placing && path === 'placeorder') {
      placing.calls += 1
      if (placing.answer === 'cut') return route.abort('timedout')
      return route.fulfill(json({ status: 'success', orderid: 'S1' }))
    }
    if (placing && path === 'orderbook' && placing.calls > 0) {
      placing.readsAfter += 1
      return route.fulfill(
        json({ status: 'success', data: { orders: placing.bookAfter ?? orders, statistics: {} } })
      )
    }
    if (ORDER_ADDRESSES.test(path)) {
      caught.sent.push(path)
      return route.fulfill(json({ status: 'error', message: 'This is a test: no order was sent.' }, 400))
    }
    switch (path) {
      case 'positionbook':
        return route.fulfill(
          json({ status: 'success', data: Array.isArray(position) ? position : [position] })
        )
      case 'orderbook':
        if (answerOrders) return answerOrders(route)
        return route.fulfill(json({ status: 'success', data: { orders, statistics: {} } }))
      case 'symbol':
        return route.fulfill(
          json({ status: 'success', data: { name: 'NIFTY', lotsize: 65, tick_size: 0.05 } })
        )
      case 'multiquotes':
        return route.fulfill(
          json({
            status: 'success',
            results: [{ symbol: CALL, exchange: 'NFO', data: { ltp: 118, prev_close: 112 } }],
          })
        )
      case 'quotes':
        return route.fulfill(json({ status: 'success', data: { ltp: 118, prev_close: 112 } }))
      case 'depth':
        return route.fulfill(
          json({
            status: 'success',
            data: {
              ltp: 118,
              prev_close: 112,
              bids: [{ price: 117.95, quantity: 650 }],
              asks: [{ price: 118, quantity: 1300 }],
            },
          })
        )
      case 'funds':
      case 'margin':
      case 'market/holidays':
        return route.fulfill(json({ status: 'success', data: [] }))
      default:
        return routes.refuse(route)
    }
  })
  await page.routeWebSocket(/\/proxy$/, (ws) => {
    ws.onMessage((raw) => {
      const message = JSON.parse(String(raw)) as Record<string, unknown>
      if (message.action === 'authenticate') ws.send(JSON.stringify({ type: 'auth', status: 'success' }))
    })
  })
}

async function open(
  page: Page,
  larger: boolean,
  orders: unknown[] = [BOUGHT],
  position: unknown = POSITION,
  placing: Placing | null = null
) {
  if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
  await serve(page, orders, position, placing)
  await page.goto('/positions')
  await expect(page.locator(`li[data-position="NFO:${CALL}:MIS"]`)).toBeVisible()
  if (larger) await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
}

type Box = { x: number; y: number; width: number; height: number }
const card = (page: Page) => page.locator(`li[data-position="NFO:${CALL}:MIS"] button`)
const sheet = (page: Page) => page.getByRole('dialog', { name: /NIFTY 25,900 CE/ })
const ticket = (page: Page) => page.getByRole('dialog', { name: /Place Order|SELL/ })

async function openSheet(page: Page) {
  await card(page).tap()
  await expect(sheet(page)).toBeVisible()
  // The sheet takes no tap for its first half second.
  await page.clock.runFor(600)
}

/**
 * A finger's tap (v0.24.0 phone review M1): on what is under the target's centre, which must be
 * the target, on screen, with no scroll of Playwright's own first.
 */
async function fingerTap(page: Page, target: Locator) {
  await expect(target).toBeVisible()
  const box = (await target.boundingBox()) as Box
  const view = page.viewportSize() as { width: number; height: number }
  const at = { x: box.x + box.width / 2, y: box.y + box.height / 2 }
  expect(at.y > 0 && at.y < view.height && at.x > 0 && at.x < view.width, 'its centre is on screen').toBe(true)
  const under = await target.evaluate((el, point) => {
    const hit = document.elementFromPoint(point.x, point.y)
    return hit !== null && (hit === el || el.contains(hit))
  }, at)
  expect(under, 'the target is what is under the finger').toBe(true)
  await page.touchscreen.tap(at.x, at.y)
}

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`Stop, Target and Exit part on a position, ${screen.name} (M5.20)`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      hasTouch: true,
      isMobile: true,
    })

    test('the card says what protects the position, whole', async ({ page }) => {
      await open(page, screen.larger)
      const line = card(page).locator('[data-cover]')
      await expect(line).toHaveText('No stop')
      await expect(line.locator('svg')).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
    })

    test('a working stop is named on the card and offered as Modify, not as a second stop', async ({
      page,
    }) => {
      await open(page, screen.larger, [BOUGHT, STOP])
      await expect(card(page).locator('[data-cover]')).toHaveText('Stop ₹88.00 for 65')
      await openSheet(page)
      await expect(sheet(page).getByRole('button', { name: 'Stop', exact: true })).toHaveCount(0)
      // N14.2: it opens the stop's own modify sheet over the position, not Orders.
      await expect(sheet(page).getByRole('link', { name: 'Modify stop' })).toHaveCount(0)
      await expect(sheet(page).getByRole('button', { name: 'Modify stop' })).toBeEnabled()
      await expect(sheet(page)).toContainText('Stop: sell 65 if it falls to ₹88.00')
    })

    // N14.2 (design F1): moving a stop was four taps away, in Orders. One covering order now opens
    // its own modify sheet over the position: the Orders page's sheet, its call and its hold.
    const modifySheet = (page: Page) => page.getByRole('dialog', { name: 'Modify NIFTY 25,900 CE' })
    const openModify = async (page: Page) => {
      await sheet(page).getByRole('button', { name: 'Modify stop' }).tap()
      await expect(modifySheet(page)).toBeVisible()
      await page.clock.runFor(600)
      await expect(
        modifySheet(page).getByRole('button', { name: 'Trigger price up by 0.05' })
      ).toBeEnabled()
    }

    test('Modify stop opens the stop’s sheet over the position, whole, and three taps send one modify (N14.2)', async ({
      page,
    }) => {
      let release: () => void = () => {}
      const held = new Promise<void>((resolve) => (release = resolve))
      answerModify = async (route) => {
        await held
        return route.fulfill(json({ status: 'success', orderid: 'S1' }))
      }
      await open(page, screen.larger, [BOUGHT, STOP])
      await openSheet(page)
      // The second tap of a double tap on Modify stop presses nothing in the sheet it opened.
      const at = (await sheet(page).getByRole('button', { name: 'Modify stop' }).boundingBox()) as Box
      await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 5_000)
      await page.touchscreen.tap(at.x + at.width / 2, at.y + at.height / 2)
      const modify = modifySheet(page)
      await expect(modify).toBeVisible()
      const plus = modify.getByRole('button', { name: 'Trigger price up by 0.05' })
      await expect(plus).toBeEnabled()
      const under = (await plus.boundingBox()) as Box
      await page.clock.runFor(120)
      await page.touchscreen.tap(under.x + under.width / 2, under.y + under.height / 2)
      await page.clock.runFor(500)
      await expect(modify.getByRole('spinbutton', { name: 'Trigger price' })).toHaveValue('88')
      await expect(modify.getByTestId('ticket-outcome')).toHaveText(
        'At ₹88.00 this closes 65 for about ₹1,430 less than you paid.'
      )
      // Whole and on screen, its title too, every control a 48 dp target inside it.
      expect(await ticketCuts(modify)).toEqual([])
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
      const edge = (await modify.boundingBox()) as Box
      expect(edge.y).toBeGreaterThanOrEqual(0)
      expect(edge.y + edge.height).toBeLessThanOrEqual(screen.height + 0.5)
      const title = (await modify.getByRole('heading', { name: 'Modify NIFTY 25,900 CE' }).boundingBox()) as Box
      expect(title.y).toBeGreaterThanOrEqual(0)
      for (const control of await modify.locator('button, input').all()) {
        const box = (await control.boundingBox()) as Box
        expect(box.height).toBeGreaterThanOrEqual(48)
        expect(box.width).toBeGreaterThanOrEqual(48)
        expect(box.x).toBeGreaterThanOrEqual(edge.x - 0.5)
        expect(box.x + box.width).toBeLessThanOrEqual(edge.x + edge.width + 0.5)
      }
      // One tick up, then three quick taps: one modify, the body Modify in Orders sends.
      await plus.tap()
      const send = modify.getByRole('button', { name: 'Modify order' })
      await expect(send).toBeEnabled()
      const press = (await send.boundingBox()) as Box
      for (let i = 0; i < 3; i++)
        await page.touchscreen.tap(press.x + press.width / 2, press.y + press.height / 2)
      await expect.poll(() => caught.modifies.length).toBe(1)
      release()
      await expect(modify).toHaveCount(0)
      expect(caught.modifies).toEqual([
        {
          orderid: 'S1',
          symbol: CALL,
          exchange: 'NFO',
          action: 'SELL',
          product: 'MIS',
          pricetype: 'SL',
          quantity: 65,
          price: 87.1,
          trigger_price: 88.05,
          expected_mode: 'live', // the mode on the screen that sent it (D22)
        },
      ])
      // Back on the position's own sheet.
      await expect(sheet(page)).toBeVisible()
    })

    test('a modify from the position whose answer is lost reads "not confirmed" there and is not sent again (N14.2)', async ({
      page,
    }) => {
      answerModify = (route) => route.abort('connectionreset')
      await open(page, screen.larger, [BOUGHT, STOP])
      await openSheet(page)
      await openModify(page)
      await modifySheet(page).getByRole('button', { name: 'Trigger price down by 0.05' }).tap()
      await modifySheet(page).getByRole('button', { name: 'Modify order' }).tap()
      await expect(modifySheet(page)).toHaveCount(0)
      const note = sheet(page).locator('[data-sent="unconfirmed"]')
      await expect(note).toContainText('Change not confirmed: no answer came')
      await expect(page.getByText(/Failed to modify/)).toHaveCount(0)
      const edge = (await sheet(page).boundingBox()) as Box
      const words = (await note.boundingBox()) as Box
      expect(words.x).toBeGreaterThanOrEqual(edge.x)
      expect(words.x + words.width).toBeLessThanOrEqual(edge.x + edge.width + 0.5)
      // Opened again while it is held: the sheet says so and its button waits.
      await openModify(page)
      await modifySheet(page).getByRole('button', { name: 'Trigger price up by 0.05' }).tap()
      await expect(modifySheet(page).getByTestId('modify-unconfirmed')).toContainText(
        'Change not confirmed'
      )
      await expect(modifySheet(page).getByRole('button', { name: 'Modify order' })).toBeDisabled()
      expect(caught.modifies).toHaveLength(1)
    })

    // v0.24.0 phone review, fixture gap: with the server's `market_status` in the timings fake,
    // the Modify stop sheet says where its last price stands at 10:00, never "Market closed".
    test('Modify stop with the market open and no tick says the last price is stale, never Market closed', async ({
      page,
    }) => {
      await open(page, screen.larger, [BOUGHT, STOP])
      await openSheet(page)
      await openModify(page)
      const last = modifySheet(page).getByTestId('modify-last')
      await expect(last).toContainText('Last price 118.00')
      await expect(last.locator('[data-feed]')).toHaveCount(1)
      await expect(last).not.toContainText('Market closed')
      await expect(last.locator('[data-feed="live"]')).toHaveCount(0)
      await page.clock.fastForward(11_000)
      await page.clock.runFor(1_000)
      await expect(last.locator('[data-feed]')).toHaveText(/^Stale · updated \d+s ago$/)
      expect(caught.modifies).toEqual([])
    })

    // v0.24.0 phone review M1: closed while its change had no answer and opened again, Modify
    // stop's sheet sent a second, identical modify of the stop.
    test('Modify stop closed while its change has no answer and opened again sends nothing more (review M1)', async ({
      page,
    }) => {
      let release: () => void = () => {}
      const held = new Promise<void>((resolve) => (release = resolve))
      answerModify = async (route) => {
        await held
        await route.fulfill(json({ status: 'success', orderid: 'S1' })).catch(() => {})
      }
      await open(page, screen.larger, [BOUGHT, STOP])
      await openSheet(page)
      await openModify(page)
      await fingerTap(page, modifySheet(page).getByRole('button', { name: 'Trigger price up by 0.05' }))
      await fingerTap(page, modifySheet(page).getByRole('button', { name: 'Modify order' }))
      await expect.poll(() => caught.modifies.length).toBe(1)
      await fingerTap(page, modifySheet(page).getByRole('button', { name: 'Close' }))
      await expect(modifySheet(page)).toHaveCount(0)
      // Back on the position's sheet: its stop says the change is on its way.
      await expect(sheet(page).locator('[data-sent="unconfirmed"]')).toContainText(
        'A change for this order is on its way'
      )
      await openModify(page)
      await fingerTap(page, modifySheet(page).getByRole('button', { name: 'Trigger price up by 0.05' }))
      await expect(modifySheet(page).getByTestId('modify-unconfirmed')).toContainText(
        'A change for this order is on its way'
      )
      const send = modifySheet(page).getByRole('button', { name: 'Modify order' })
      await expect(send).toBeDisabled()
      const press = (await send.boundingBox()) as Box
      await page.touchscreen.tap(press.x + press.width / 2, press.y + press.height / 2)
      await page.clock.runFor(1_000)
      expect(caught.modifies).toHaveLength(1)
      release()
    })

    // N14.4 (design F4): Exit, and Exit all, say what they leave behind; nothing is sent here.
    const wholeOnScreen = async (dialog: Locator) => {
      // Measured once its opening animation (a small zoom) has finished.
      await dialog.evaluate((node) =>
        Promise.all(
          node
            .getAnimations({ subtree: true })
            .filter((each) => each.effect?.getComputedTiming().iterations !== Infinity)
            .map((each) => each.finished)
        )
      )
      const edge = (await dialog.boundingBox()) as Box
      expect(edge.x).toBeGreaterThanOrEqual(0)
      expect(edge.y).toBeGreaterThanOrEqual(0)
      expect(edge.x + edge.width).toBeLessThanOrEqual(screen.width + 0.5)
      expect(edge.y + edge.height).toBeLessThanOrEqual(screen.height + 0.5)
      const buttons = await dialog.getByRole('button').all()
      expect(buttons.length).toBeGreaterThanOrEqual(2)
      for (const button of buttons) {
        const box = (await button.boundingBox()) as Box
        expect(box.height).toBeGreaterThanOrEqual(48)
        expect(box.y + box.height).toBeLessThanOrEqual(edge.y + edge.height + 0.5)
      }
      for (const line of await dialog.locator('[data-stays]').all())
        expect(await line.evaluate((node) => node.scrollWidth <= node.clientWidth + 1)).toBe(true)
      expect(await dialog.page().evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
    }

    test('Exit says the stop stays working, and Exit all names what it closes and what stays (N14.4)', async ({
      page,
    }) => {
      const shares = {
        ...POSITION,
        symbol: 'RELIANCE',
        exchange: 'NSE',
        quantity: 20,
        average_price: 1400,
        ltp: 1410,
        pnl: 200,
        day_buy_quantity: 20,
      }
      await open(page, screen.larger, [BOUGHT, STOP], [POSITION, shares])
      await openSheet(page)
      await sheet(page).getByRole('button', { name: /^Exit(?! part)/ }).tap()
      const exit = page.getByRole('dialog', { name: 'Exit NIFTY 25,900 CE?' })
      await expect(exit.locator('[data-stays]')).toHaveText([
        'Your stop for 65 (trigger ₹88.00) stays working. Cancel it in Orders after.',
      ])
      await page.clock.runFor(600)
      await wholeOnScreen(exit)
      await exit.getByRole('button', { name: 'Keep it' }).tap()
      await expect(exit).toHaveCount(0)

      await page.getByRole('button', { name: 'Exit all' }).tap()
      const all = page.getByRole('dialog', { name: 'Exit all positions?' })
      await expect(all).toContainText(
        'This closes 1 of your 2 open positions at market price: sell 20 RELIANCE. This cannot be undone.'
      )
      await expect(all.locator('[data-stays]')).toHaveText([
        'NIFTY 25,900 CE stays open: an order is working to close it. Cancel that order in Orders first to close it here.',
        'Your working order is not cancelled.',
      ])
      await page.clock.runFor(600)
      await wholeOnScreen(all)
      await all.getByRole('button', { name: 'Cancel' }).tap()
      await expect(all).toHaveCount(0)
    })

    // v0.24.0 phone review L3: in Live, with the one position kept open by its stop, Exit all
    // closes nothing. The question said so, then "This cannot be undone.", and offered Exit all.
    test('Exit all that would close nothing says only that, and offers no Exit all (review L3)', async ({
      page,
    }) => {
      await open(page, screen.larger, [BOUGHT, STOP])
      const button = page.getByRole('button', { name: 'Exit all' })
      const at = (await button.boundingBox()) as Box
      await page.touchscreen.tap(at.x + at.width / 2, at.y + at.height / 2)
      const all = page.getByRole('dialog', { name: 'Exit all positions?' })
      await expect(all).toContainText(
        'This closes nothing: an order is working to close your open position. Cancel it in Orders first.'
      )
      await expect(all).not.toContainText('This cannot be undone.')
      await page.clock.runFor(600)
      await wholeOnScreen(all)
      const exitAll = all.getByRole('button', { name: 'Exit all' })
      await expect(exitAll).toBeDisabled()
      const press = (await exitAll.boundingBox()) as Box
      await page.touchscreen.tap(press.x + press.width / 2, press.y + press.height / 2)
      await expect(all).toBeVisible()
      const close = all.getByRole('button', { name: 'Close' })
      const shut = (await close.boundingBox()) as Box
      await page.touchscreen.tap(shut.x + shut.width / 2, shut.y + shut.height / 2)
      await expect(all).toHaveCount(0)
      // afterEach: no order call reached any address.
    })

    // v0.26.0: Exit all decided on the order book its cards last read, which nothing reads again by
    // the clock: after a stop cancelled in Upstox's own app with no push, "This closes nothing".
    test('Exit all reads the orders as its question opens, says so meanwhile, and closes what it can', async ({
      page,
    }) => {
      await open(page, screen.larger, [BOUGHT, STOP])
      await expect(card(page).locator('[data-cover]')).toHaveText('Stop ₹88.00 for 65')
      let release: () => void = () => {}
      const held = new Promise<void>((resolve) => (release = resolve))
      let reads = 0
      answerOrders = async (route) => {
        reads += 1
        await held
        return route.fulfill(json({ status: 'success', data: { orders: [BOUGHT], statistics: {} } }))
      }
      await fingerTap(page, page.getByRole('button', { name: 'Exit all' }))
      const all = page.getByRole('dialog', { name: 'Exit all positions?' })
      await expect(all.getByRole('status')).toHaveText(
        'Reading your orders now. A position with an order working to close it stays open: this will name it.'
      )
      await expect(all).not.toContainText('This closes nothing')
      await page.clock.runFor(600)
      await expect(all.getByRole('button', { name: 'Exit all' })).toBeEnabled()
      await wholeOnScreen(all)
      await page.screenshot({ path: test.info().outputPath(`exit-all-reading-${screen.width}.png`) })
      release()
      await expect(all.getByRole('status')).toHaveCount(0)
      await expect(all).toContainText(
        'This closes your open position at market price: sell 65 NIFTY 25,900 CE. This cannot be undone.'
      )
      await expect(all.getByRole('button', { name: 'Exit all' })).toBeEnabled()
      await wholeOnScreen(all)
      expect(reads, 'one read of the order book').toBe(1)
      await fingerTap(page, all.getByRole('button', { name: 'Cancel' }))
      await expect(all).toHaveCount(0)
      // The card follows the same read.
      await expect(card(page).locator('[data-cover]')).toHaveText('No stop')
    })

    test('Exit all whose orders cannot be read says so, whole, and stays on', async ({ page }) => {
      await open(page, screen.larger, [BOUGHT, STOP])
      answerOrders = (route) => route.fulfill(json({ status: 'error', message: 'no' }, 500))
      await fingerTap(page, page.getByRole('button', { name: 'Exit all' }))
      const all = page.getByRole('dialog', { name: 'Exit all positions?' })
      await expect(all.getByRole('status')).toHaveText(
        'Your orders could not be read just now, so this cannot say what stays open. Exit all reads them again before it sends anything, and names each position it leaves open.'
      )
      await expect(all).not.toContainText('This closes nothing')
      await page.clock.runFor(600)
      await expect(all.getByRole('button', { name: 'Exit all' })).toBeEnabled()
      await wholeOnScreen(all)
      await page.screenshot({ path: test.info().outputPath(`exit-all-failed-${screen.width}.png`) })
      await fingerTap(page, all.getByRole('button', { name: 'Cancel' }))
      await expect(all).toHaveCount(0)
    })

    // N14.5 (design F8 a): the title, the export and Refresh row and the total card took 216 px at
    // 360 x 800 and 299 px at 320 x 640 with Larger text between the title and the first position
    // (v0.24.0 before N14.5, this fixture). Two rows now, and nothing they showed is lost.
    test('the header takes two rows above the first position, and loses nothing (N14.5)', async ({ page }) => {
      const other = { ...POSITION, symbol: 'NIFTY10DEC2626000CE', quantity: -65, pnl: -1760.5 }
      await open(page, screen.larger, [BOUGHT], [POSITION, other])
      const title = page.getByRole('heading', { name: 'Positions', level: 1 })
      const first = page.locator('ul[aria-label="Open positions"] > li').first()
      const height = ((await first.boundingBox()) as Box).y - ((await title.boundingBox()) as Box).y
      test.info().annotations.push({ type: 'header height', description: `${Math.round(height)} px` })
      expect(height).toBeLessThanOrEqual(screen.larger ? 250 : 170)
      // Nothing lost: where the figures stand, the count, the total, Export, Refresh, Exit all.
      await expect(page.locator('[data-feed]')).toHaveCount(1)
      const summary = page.getByRole('region', { name: 'Total P&L' })
      await expect(summary).toContainText('2 open positions')
      await expect(page.getByTestId('positions-total')).toHaveText('−₹1,240.50')
      const controls = [
        page.getByRole('button', { name: 'Export positions' }),
        page.getByRole('button', { name: 'Refresh' }),
        summary.getByRole('button', { name: 'Exit all' }),
      ]
      for (const control of controls) {
        const box = (await control.boundingBox()) as Box
        expect(box.height).toBeGreaterThanOrEqual(48)
        expect(box.width).toBeGreaterThanOrEqual(48)
        expect(box.x + box.width).toBeLessThanOrEqual(screen.width + 0.5)
        expect(await control.evaluate((node) => node.scrollWidth <= node.clientWidth + 1)).toBe(true)
      }
      // Export and Refresh sit in the title's row.
      const top = (await title.boundingBox()) as Box
      for (const icon of controls.slice(0, 2)) {
        const box = (await icon.boundingBox()) as Box
        expect(box.y).toBeLessThan(top.y + top.height)
      }
      // Exit all never falls under the total (lane v0240-polish; at 320 x 640 with Larger text it
      // did): it stands at the card's top right, the figure beside it where it fits and under it,
      // at the card's whole width, where it does not. Nothing overlaps, and the figure is whole.
      const total = page.getByTestId('positions-total')
      const figure = (await total.locator('[data-figure]').boundingBox()) as Box
      const exit = (await controls[2].boundingBox()) as Box
      test.info().annotations.push({ type: 'total row', description: JSON.stringify({ figure, exit }) })
      expect(exit.y, 'Exit all beside or above the total, never under it').toBeLessThan(figure.y + figure.height)
      const apart =
        exit.x >= figure.x + figure.width - 0.5 ||
        exit.x + exit.width <= figure.x + 0.5 ||
        exit.y + exit.height <= figure.y + 0.5 ||
        exit.y >= figure.y + figure.height - 0.5
      expect(apart, 'Exit all and the total do not overlap').toBe(true)
      expect(await total.evaluate((node) => node.scrollWidth <= node.clientWidth + 1), 'the total whole').toBe(true)
      await page.screenshot({ path: test.info().outputPath(`header-${screen.width}.png`) })
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
    })

    test('the three actions are 48 dp targets in one row or wrapped whole, clear of Exit and Add', async ({
      page,
    }) => {
      await open(page, screen.larger)
      await openSheet(page)
      const boxes = await sheet(page).evaluate((dialog) => {
        const edge = dialog.getBoundingClientRect()
        const pick = (selector: string) =>
          [...dialog.querySelectorAll<HTMLElement>(selector)].map((el) => {
            const box = el.getBoundingClientRect()
            return {
              name: (el.textContent ?? '').trim(),
              left: box.left,
              right: box.right,
              top: box.top,
              bottom: box.bottom,
              inside: box.left >= edge.left - 0.5 && box.right <= edge.right + 0.5,
              cut: el.scrollWidth > el.clientWidth + 1,
            }
          })
        return {
          three: pick('[data-action]'),
          others: pick('button[aria-haspopup="dialog"]:not([data-action])'),
        }
      })
      expect(boxes.three.map((box) => box.name)).toEqual(['Stop', 'Target', 'Exit part'])
      for (const box of boxes.three) {
        expect(box.bottom - box.top, `${box.name} height`).toBeGreaterThanOrEqual(48)
        expect(box.right - box.left, `${box.name} width`).toBeGreaterThanOrEqual(48)
        expect(box.inside, `${box.name} inside the sheet`).toBe(true)
        expect(box.cut, `${box.name} whole`).toBe(false)
      }
      const overlap = (a: (typeof boxes.three)[number], b: (typeof boxes.three)[number]) =>
        a.left < b.right - 0.5 && b.left < a.right - 0.5 && a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5
      const all = [...boxes.three, ...boxes.others]
      expect(boxes.others.length, 'Exit and Add are there').toBeGreaterThanOrEqual(2)
      for (let i = 0; i < all.length; i++)
        for (let j = i + 1; j < all.length; j++)
          expect(overlap(all[i], all[j]), `${all[i].name} over ${all[j].name}`).toBe(false)
    })

    test('Stop opens the ticket filled in, with what it would lose under it, nothing cut', async ({
      page,
    }) => {
      await open(page, screen.larger)
      await openSheet(page)
      // v0.23.0 phone review L6: the sheet's title was cut to "NIFTY 259…" at 320 px, Larger text.
      const title = sheet(page).getByRole('heading', { name: 'NIFTY 25,900 CE' })
      expect(
        await title.evaluate((el) => el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1),
        'the title is whole'
      ).toBe(true)
      await sheet(page).getByRole('button', { name: 'Stop' }).tap()
      await expect(ticket(page)).toBeVisible()
      await expect(ticket(page).getByRole('spinbutton', { name: 'Trigger Price' })).toHaveValue('88')
      await expect(ticket(page).getByRole('spinbutton', { name: 'Price', exact: true })).toHaveValue(
        '87.1'
      )
      await expect(ticket(page).getByTestId('ticket-summary')).toContainText(
        /SELL\s*65 \(1 lot\).*SL-L 87\.10, trigger 88\.00 · MIS/
      )
      await expect(ticket(page).getByTestId('ticket-outcome')).toHaveText(
        'At ₹88.00 this closes 65 for about ₹1,430 less than you paid.'
      )
      expect(await ticketCuts(ticket(page))).toEqual([])
    })

    test('a stop left working after the position closed is said at the top, with Cancel (N10.3)', async ({
      page,
    }) => {
      const closed = { ...POSITION, quantity: 0, average_price: 0, pnl: 1430, day_sell_quantity: 65 }
      const sold = { ...BOUGHT, action: 'SELL', orderid: 'M1', timestamp: '2026-12-07 09:40:00' }
      await open(page, screen.larger, [BOUGHT, STOP, sold], closed)
      const shown = page.getByRole('region', { name: '1 order has no position behind it' })
      await expect(shown).toContainText(
        'NIFTY 25,900 CE is closed, but your SELL stop for 65 (trigger ₹88.00) is still working. If it triggers it opens a new short position.'
      )
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
      const edge = (await shown.boundingBox()) as Box
      for (const control of [
        shown.getByRole('button', { name: /^Cancel order/ }),
        shown.getByRole('link', { name: 'Open in Orders' }),
      ]) {
        const box = (await control.boundingBox()) as Box
        expect(box.height).toBeGreaterThanOrEqual(48)
        expect(box.x).toBeGreaterThanOrEqual(edge.x)
        expect(box.x + box.width).toBeLessThanOrEqual(edge.x + edge.width + 0.5)
      }
      await expect(shown.getByRole('link', { name: 'Open in Orders' })).toHaveAttribute(
        'href',
        '/orderbook?row=S1'
      )
      // Cancel asks first; the question is left unanswered here, so nothing is sent.
      await shown.getByRole('button', { name: /^Cancel order/ }).tap()
      await expect(page.getByRole('dialog', { name: 'Cancel this order?' })).toContainText('SELL')
    })

    test('two positions of one index sit under a header with their subtotal and Payoff (N11.5)', async ({
      page,
    }) => {
      const other = { ...POSITION, symbol: 'NIFTY10DEC2626000CE', quantity: -65, pnl: -1760.5 }
      await open(page, screen.larger, [BOUGHT], [POSITION, other])
      const header = page.locator('li[data-position-group="NIFTY"]')
      await expect(header.getByRole('heading')).toHaveText(/NIFTY · 2 positions · −₹1,240\.50/)
      // The header is the first row of the list, its two cards under it.
      const rows = page.locator('ul[aria-label="Open positions"] > li')
      await expect(rows).toHaveCount(3)
      await expect(rows.first()).toHaveAttribute('data-position-group', 'NIFTY')
      const payoff = header.getByRole('link', { name: 'Payoff of your NIFTY positions' })
      await expect(payoff).toHaveAttribute(
        'href',
        '/options?view=payoff&x=NFO&u=NIFTY&from=positions'
      )
      const edge = (await header.boundingBox()) as Box
      const link = (await payoff.boundingBox()) as Box
      expect(link.height).toBeGreaterThanOrEqual(48)
      expect(link.width).toBeGreaterThanOrEqual(48)
      expect(link.x + link.width).toBeLessThanOrEqual(edge.x + edge.width + 0.5)
      // The words and the figure are whole beside it: nothing under the link, nothing cut.
      const words = (await header.getByRole('heading').boundingBox()) as Box
      expect(words.x + words.width).toBeLessThanOrEqual(link.x + 0.5)
      expect(
        await header
          .getByRole('heading')
          .evaluate((node) => node.scrollWidth <= node.clientWidth + 1)
      ).toBe(true)
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
    })

    test('the second tap of a double tap on Stop presses nothing in the ticket', async ({ page }) => {
      await open(page, screen.larger)
      await openSheet(page)
      const stop = sheet(page).getByRole('button', { name: 'Stop' })
      const box = (await stop.boundingBox()) as Box
      // The page's clock stands still from here, so the half second is counted, not raced.
      await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 5_000)
      await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2)
      await expect(ticket(page)).toBeVisible()
      const place = ticket(page).getByRole('button', { name: 'Place SELL Order' })
      const target = (await place.boundingBox()) as Box
      await page.clock.runFor(120)
      // The second tap, where Place now is: swallowed, and the ticket stays as it opened.
      await page.touchscreen.tap(target.x + target.width / 2, target.y + target.height / 2)
      await page.clock.runFor(300)
      await expect(ticket(page)).toBeVisible()
      await expect(
        ticket(page).getByRole('group', { name: 'Action' }).getByRole('button', { pressed: true })
      ).toHaveText('SELL')
      // The afterEach fails on any order call: none was made.
    })

    // v0.23.0 review H2. The push connection is down in every test here (`socket.io` refused),
    // which is how the review staged it: nothing but a read tells the page about its own Place.
    const placeStop = async (page: Page, placing: Placing) => {
      await open(page, screen.larger, [BOUGHT], POSITION, placing)
      await openSheet(page)
      await sheet(page).getByRole('button', { name: 'Stop' }).tap()
      await expect(ticket(page)).toBeVisible()
      await page.clock.runFor(600)
      await ticket(page).getByRole('button', { name: 'Place SELL Order' }).tap()
      await expect(ticket(page)).toBeHidden()
    }
    const tapAt = async (page: Page, box: Box) =>
      page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2)

    test('a stop just placed is read from the order book at once and offered as Modify (review H2)', async ({
      page,
    }) => {
      const placing: Placing = { answer: 'placed', bookAfter: [BOUGHT, STOP], calls: 0, readsAfter: 0 }
      await placeStop(page, placing)
      const modify = sheet(page).getByRole('button', { name: 'Modify stop' })
      await expect(modify).toBeVisible()
      expect(placing.readsAfter, 'the order book was read after Place').toBeGreaterThanOrEqual(1)
      await expect(sheet(page).getByRole('button', { name: /^Stop/ })).toHaveCount(0)
      await expect(sheet(page).getByText('No stop')).toHaveCount(0)
      await page.clock.runFor(25_000)
      await expect(modify).toBeVisible()
      expect(placing.calls, 'one stop was sent').toBe(1)
    })

    test('Stop holds as sent while the order book does not show the order yet (review H2)', async ({
      page,
    }) => {
      const placing: Placing = { answer: 'placed', bookAfter: null, calls: 0, readsAfter: 0 }
      await placeStop(page, placing)
      const held = sheet(page).getByRole('button', { name: 'Stop sent' })
      await expect(held).toBeDisabled()
      await expect(sheet(page).getByText('Stop sent: waiting for your orders to show it.')).toBeVisible()
      expect(placing.readsAfter).toBeGreaterThanOrEqual(1)
      // The second read, a little later, and most of the hold: still held, and a tap opens nothing.
      await page.clock.runFor(10_000)
      expect(placing.readsAfter).toBeGreaterThanOrEqual(2)
      await expect(held).toBeDisabled()
      await tapAt(page, (await held.boundingBox()) as Box)
      await page.clock.runFor(700)
      await expect(ticket(page)).toHaveCount(0)
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
      expect(placing.calls, 'one stop was sent').toBe(1)
    })

    test('a Place that got no answer closes the ticket and holds Stop as not confirmed (review H2)', async ({
      page,
    }) => {
      const placing: Placing = { answer: 'cut', bookAfter: null, calls: 0, readsAfter: 0 }
      await placeStop(page, placing)
      const held = sheet(page).getByRole('button', { name: 'Stop sent' })
      await expect(held).toBeDisabled()
      await expect(
        sheet(page).getByText(
          'Stop not confirmed: it may have reached Upstox. Check Orders before placing another.'
        )
      ).toBeVisible()
      await expect(page.getByText('timeout exceeded')).toHaveCount(0)
      expect(placing.readsAfter).toBeGreaterThanOrEqual(1)
      // The review waited 25 s and was offered Stop again: it is still held.
      await page.clock.runFor(25_000)
      await expect(held).toBeDisabled()
      await tapAt(page, (await held.boundingBox()) as Box)
      await page.clock.runFor(700)
      await expect(ticket(page)).toHaveCount(0)
      expect(placing.calls, 'one stop was sent').toBe(1)
    })
  })
}

/**
 * v0.24.0 phone review M2: a long line under the title put Export and Refresh on a third row
 * ("Not connected to prices · figures read 10:00:13" at every size, "Stale · updated 13s ago" with
 * Larger text at 320 px; 153 px became 212 px at 360 x 800). The N14.5 check above measures at
 * first paint, before either line can appear. Here the header is measured once the line is there:
 * the icons keep the title's row and the line wraps under the title, whole, at 360 and 320 px at
 * both text sizes. The socket refused gives the first line; the quiet one, connected with no
 * tick, the second.
 */
for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false, limit: 170 },
  { name: '360 x 800 with Larger text', width: 360, height: 800, larger: true, limit: 250 },
  { name: '320 x 640', width: 320, height: 640, larger: false, limit: 210 },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true, limit: 250 },
]) {
  test.describe(`the Positions header with a long line under the title, ${screen.name} (review M2)`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      hasTouch: true,
      isMobile: true,
    })

    for (const feed of ['refused', 'quiet'] as const)
      test(`Export and Refresh keep the title's row, the ${feed === 'refused' ? 'not-connected' : 'stale'} line wrapped under the title`, async ({
        page,
      }, info) => {
        if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
        const other = { ...POSITION, symbol: 'NIFTY10DEC2626000CE', quantity: -65, pnl: -1760.5 }
        await serve(page, [BOUGHT], [POSITION, other])
        // The market open at 10:00, as the server's timings say it with today's epoch times (the
        // fixture above leaves them out, so every other test here reads the market as closed).
        await page.route('**/admin/api/timings', (route) =>
          route.fulfill(
            json({
              status: 'success',
              data: [],
              market_status: ['NSE', 'BSE', 'NFO', 'BFO'].map((exchange) => ({
                exchange,
                start_time: Date.UTC(2026, 11, 7, 3, 45),
                end_time: Date.UTC(2026, 11, 7, 10, 0),
              })),
            })
          )
        )
        if (feed === 'refused') {
          // The market-data socket is refused at every try: after ten seconds the line says so.
          await page.route('**/api/websocket/config', (route) =>
            route.fulfill(json({ status: 'success', websocket_url: 'ws://127.0.0.1:5591/feed-down' }))
          )
          await page.routeWebSocket(
            (url) => url.pathname === '/feed-down',
            (socket) => socket.close({ code: 1011, reason: 'feed down' })
          )
        }
        await page.goto('/positions')
        const first = page.locator('ul[aria-label="Open positions"] > li').first()
        await expect(first).toBeVisible()
        if (screen.larger) await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
        await page.clock.fastForward(12_000)
        await page.clock.runFor(1_200)
        // The line under the title (the order updates' own notice at the top has one too).
        const heading = page.getByRole('heading', { name: 'Positions', level: 1 })
        const line = heading.locator('xpath=..').locator('[data-feed]')
        await expect(line).toHaveCount(1)
        await expect(line).toHaveText(
          feed === 'refused'
            ? /^Not connected to prices · figures read \d{2}:\d{2}:\d{2}$/
            : /^Stale · updated \d+s ago$/
        )
        const title = (await heading.boundingBox()) as Box
        const height = ((await first.boundingBox()) as Box).y - title.y
        info.annotations.push({ type: 'header height', description: `${Math.round(height)} px` })
        await page.screenshot({ path: info.outputPath(`header-${feed}-${screen.width}.png`) })
        expect(height, 'from the title to the first row').toBeLessThanOrEqual(screen.limit)
        // Export and Refresh sit in the title's row, right of the line, which is whole.
        const words = (await line.boundingBox()) as Box
        for (const name of ['Export positions', 'Refresh']) {
          const icon = (await page.getByRole('button', { name }).boundingBox()) as Box
          expect(icon.y, `${name} in the title's row`).toBeLessThan(title.y + title.height)
          expect(words.x + words.width, `the line left of ${name}`).toBeLessThanOrEqual(icon.x + 0.5)
        }
        expect(await line.evaluate((node) => node.scrollWidth <= node.clientWidth + 1), 'the line whole').toBe(true)
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
      })
  })
}


/**
 * v0.25.0 (left by the v0.24.0 phone review): the total card is read as it reads. Its actions
 * float at its top right, and the float came first in the page, so a screen reader met "Kill
 * switch" and "Exit all" before "Total P&L". Now the label, the count and the figure come first
 * and the actions after, drawn exactly where the float stands: the look is unchanged, except
 * where the kill switch's button and Exit all left the label 9 px (320 px, and 360 px with Larger
 * text) and it ran under the button: there the two stack, as "Kill switch on" and Exit all do.
 */
for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '360 x 800 with Larger text', width: 360, height: 800, larger: true },
  { name: '320 x 640', width: 320, height: 640, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`the total card, ${screen.name} (N14.5)`, () => {
    test.use({ viewport: { width: screen.width, height: screen.height }, hasTouch: true, isMobile: true })
    for (const kill of ['none', 'off', 'on'] as const)
      test(`a screen reader reads the total first; the actions stand clear of the label${kill === 'none' ? '' : `, kill switch ${kill}`}`, async ({ page }, info) => {
        if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
        await serve(page, [BOUGHT], POSITION)
        // The guard's state, as the server words it: on the Live book, the switch off or on.
        if (kill !== 'none')
          await page.route('**/sudarshan/risk/state*', (route) =>
            route.fulfill(
              json({ status: 'success', data: { stage: 'on', kill_switch: { known: true, on: kill === 'on' }, daily: {} } })
            )
          )
        await page.goto('/positions')
        const summary = page.getByRole('region', { name: 'Total P&L' })
        const switchLine =
          kill === 'off' ? '- button "Kill switch"' : kill === 'on' ? '- link "Kill switch on"' : ''
        await expect(summary.getByRole('button', { name: 'Exit all' })).toBeVisible()
        if (kill === 'off') await expect(summary.getByRole('button', { name: 'Kill switch' })).toBeVisible()
        if (kill === 'on') await expect(summary.getByRole('link', { name: 'Kill switch on' })).toBeVisible()
        await expect(summary).toMatchAriaSnapshot(`
          - region "Total P&L":
            - heading "Total P&L" [level=2]
            - text: 1 open position
            - paragraph: +₹520.00
            ${switchLine}
            - button "Exit all"
        `)
        const found = await summary.evaluate((card) => {
          const box = (el: Element) => el.getBoundingClientRect()
          const real = box(card.querySelector('[data-actions]') as Element)
          const float = box(card.querySelector('[data-actions-float]') as Element)
          // The label's words as drawn (each run of text, line by line), and each action's box.
          const label = card.querySelector('h2')?.parentElement as HTMLElement
          const lines: DOMRect[] = []
          const words = document.createTreeWalker(label, NodeFilter.SHOW_TEXT)
          for (let text = words.nextNode(); text; text = words.nextNode()) {
            if (!(text.textContent ?? '').trim()) continue
            const range = document.createRange()
            range.selectNodeContents(text)
            lines.push(...[...range.getClientRects()].filter((r) => r.width > 0))
          }
          const edge = box(card)
          const actions = [...(card.querySelector('[data-actions]') as Element).querySelectorAll('a, button')].map((el) => ({
            name: (el.textContent ?? '').trim(),
            box: box(el),
            whole: (el as HTMLElement).scrollWidth <= (el as HTMLElement).clientWidth + 1,
          }))
          const cross = (a: DOMRect, b: DOMRect) =>
            a.left < b.right - 0.5 && b.left < a.right - 0.5 && a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5
          // Where an action is what a finger meets over the label's words: points across each run
          // of words, a pixel inside it, every 2 px along and at a quarter, half and three quarters
          // of its height. A button's round corner over a word's box covers nothing there.
          const covering = new Set<string>()
          for (const line of lines)
            for (let x = line.left + 1; x <= line.right - 1; x += 2)
              for (const y of [0.25, 0.5, 0.75].map((part) => line.top + line.height * part)) {
                const hit = document.elementFromPoint(x, y)?.closest('[data-actions] a, [data-actions] button')
                if (hit) covering.add((hit.textContent ?? '').trim())
              }
          const figure = box(card.querySelector('[data-figure]') as Element)
          return {
            placed: Math.max(
              Math.abs(real.left - float.left),
              Math.abs(real.top - float.top),
              Math.abs(real.width - float.width),
              Math.abs(real.height - float.height)
            ),
            under: [...covering],
            onFigure: actions.filter((each) => cross(figure, each.box)).map((each) => each.name),
            small: actions.filter((each) => each.box.width < 48 || each.box.height < 48).map((each) => each.name),
            cut: actions.filter((each) => !each.whole).map((each) => each.name),
            outside: actions
              .filter((each) => each.box.left < edge.left - 0.5 || each.box.right > edge.right + 0.5)
              .map((each) => each.name),
          }
        })
        info.annotations.push({ type: 'total card', description: JSON.stringify(found) })
        await page.screenshot({ path: info.outputPath(`total-${screen.width}${screen.larger ? 'L' : ''}-${kill}.png`) })
        expect(found.placed, 'the actions stand exactly where the float is').toBeLessThanOrEqual(0.5)
        expect(found.under, 'no action over the label').toEqual([])
        expect(found.onFigure, 'no action over the total').toEqual([])
        expect(found.small, '48 dp targets').toEqual([])
        expect(found.cut, 'their words whole').toEqual([])
        expect(found.outside, 'inside the card').toEqual([])
      })
  })
}

/**
 * Convert to NRML on a position's sheet (M6.9, v0.27.0), where the server's setting offers it. The
 * server's route is answered here with what it says of a conversion (sudarshan/books/convert.py);
 * no conversion is asked of anyone. Every value is synthetic.
 */
for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`Convert to NRML, ${screen.name} (M6.9)`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      hasTouch: true,
      isMobile: true,
    })
    const TWO_LOTS = { ...POSITION, quantity: 130, day_buy_quantity: 130 }
    const offer = (page: Page, stage: string) =>
      page.route('**/auth/session-status*', (route) =>
        route.fulfill(
          json({
            status: 'success',
            authenticated: true,
            logged_in: true,
            user: 'owner',
            broker: 'upstox',
            api_key: 'test-key',
            broker_session_expired: false,
            active_sessions: 1,
            order_features: { legs_together: 'off', convert_position: stage },
          })
        )
      )
    /** The page with two lots held and a stop for both; the book can change under it. */
    async function begin(page: Page, stage = 'on') {
      const book: Array<Record<string, unknown>> = [TWO_LOTS]
      if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page, [{ ...BOUGHT, quantity: 130 }, { ...STOP, quantity: 130 }], book)
      await offer(page, stage)
      await page.route('**/api/v1/margin', (route) => {
        const [row] = (route.request().postDataJSON() as { positions: Array<{ product: string; quantity: string }> }).positions
        const each = row.product === 'MIS' ? 100 : 150
        return route.fulfill(json({ status: 'success', data: { total_margin_required: each * Number(row.quantity) } }))
      })
      await page.route('**/api/v1/funds', (route) =>
        route.fulfill(json({ status: 'success', data: { availablecash: '5000.00', collateral: '0.00' } }))
      )
      await page.goto('/positions')
      await openSheet(page)
      return book
    }
    const convert = (page: Page) => page.getByRole('dialog', { name: 'Convert to NRML (carry forward)' })
    /** Its parts are whole and inside the screen, and each thing to tap is 48 dp. */
    async function whole(page: Page) {
      const found = await convert(page).evaluate((dialog) => {
        const shown = [...dialog.querySelectorAll<HTMLElement>('button, input, a[href]')].filter(
          (el) => el.getBoundingClientRect().width > 0
        )
        return {
          small: shown
            .filter((el) => el.getBoundingClientRect().height < 47.5 || el.getBoundingClientRect().width < 47.5)
            .map((el) => el.textContent || el.getAttribute('aria-label')),
          out: [...dialog.querySelectorAll<HTMLElement>('p, button, input, label')]
            .filter((el) => el.getBoundingClientRect().right > window.innerWidth + 0.5 || el.scrollWidth > el.clientWidth + 1)
            .map((el) => el.textContent),
          sideways: document.documentElement.scrollWidth > window.innerWidth,
        }
      })
      expect(found).toEqual({ small: [], out: [], sideways: false })
    }

    test('off, as it ships, the sheet has no Convert', async ({ page }) => {
      await begin(page, 'off')
      await expect(sheet(page).getByRole('button', { name: /Convert/ })).toHaveCount(0)
    })

    test('says the margin and the stop that stays first; three taps convert once, and the card reads NRML', async ({ page }, info) => {
      const book = await begin(page)
      const asked: Array<Record<string, unknown>> = []
      // The answer comes after the taps, as a server's does: one that came between two of them
      // closed the sheet, and the last tap opened Orders from the bar beneath it.
      let release = () => {}
      const tapped = new Promise<void>((done) => {
        release = done
      })
      await page.route('**/sudarshan/books/api/convert', async (route) => {
        asked.push(route.request().postDataJSON() as Record<string, unknown>)
        await tapped
        book[0] = { ...TWO_LOTS, product: 'NRML' }
        return route.fulfill(
          json({
            status: 'success',
            outcome: 'converted',
            message: 'Converted 130 NIFTY 25900 CE to NRML, carried forward. It stays open until you exit it or it expires.',
            left: [{ kind: 'stop', quantity: 130, trigger: 88, price: 87.1 }],
          })
        )
      })
      const entry = sheet(page).getByRole('button', { name: 'Convert to NRML' })
      await entry.scrollIntoViewIfNeeded()
      await page.screenshot({ path: info.outputPath(`convert-entry-${screen.width}.png`) })
      await fingerTap(page, entry)
      await expect(convert(page)).toBeVisible()
      await page.clock.runFor(600)
      await expect(convert(page).locator('[data-convert-margin="read"]')).toHaveText(
        'As NRML it needs ₹19,500.00. As MIS it needs ₹13,000.00, so about ₹6,500.00 more. Available ₹5,000.00.'
      )
      await expect(convert(page).locator('[data-convert-short]')).toContainText('more than is available')
      await expect(convert(page).locator('[data-convert-stays]')).toContainText(
        'This order stays in MIS and does not follow: sell 130 if it falls to ₹88.00.'
      )
      await whole(page)
      await page.screenshot({ path: info.outputPath(`convert-${screen.width}.png`) })
      // A part: one lot less, and back.
      await convert(page).getByRole('button', { name: 'Lower the quantity by one lot' }).tap()
      await expect(convert(page).getByRole('button', { name: 'Convert 65' })).toBeVisible()
      await convert(page).getByRole('button', { name: 'Raise the quantity by one lot' }).tap()
      const send = convert(page).getByRole('button', { name: 'Convert all 130' })
      await send.scrollIntoViewIfNeeded()
      expect(asked, 'nothing is asked before the tap').toEqual([])
      const box = (await send.boundingBox()) as Box
      for (let i = 0; i < 3; i += 1) await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2)
      await expect.poll(() => asked.length).toBe(1)
      release()
      await expect(page.getByText(/^Converted 130 NIFTY 25900 CE to NRML/)).toBeVisible()
      await expect(page.getByText('Your stop is still an MIS order. Cancel it in Orders and place a new one.')).toBeVisible()
      await expect(page.locator(`li[data-position="NFO:${CALL}:NRML"]`)).toBeVisible()
      await expect(page.locator(`li[data-position="NFO:${CALL}:MIS"]`)).toHaveCount(0)
      expect(asked).toHaveLength(1)
      expect(asked[0]).toMatchObject({ mode: 'live', exchange: 'NFO', symbol: CALL, side: 'LONG', quantity: 130 })
      await page.screenshot({ path: info.outputPath(`converted-${screen.width}.png`) })
    })

    test('an answer that never comes reads "not confirmed", and nothing is asked again', async ({ page }, info) => {
      await begin(page)
      let asked = 0
      await page.route('**/sudarshan/books/api/convert', (route) => {
        asked += 1
        return route.abort('timedout')
      })
      const entry = sheet(page).getByRole('button', { name: 'Convert to NRML' })
      await entry.scrollIntoViewIfNeeded()
      await entry.tap()
      await expect(convert(page)).toBeVisible()
      await page.clock.runFor(600)
      const send = convert(page).getByRole('button', { name: 'Convert all 130' })
      await send.scrollIntoViewIfNeeded()
      await send.tap()
      await expect(convert(page).locator('[data-convert-said="unconfirmed"]')).toContainText(
        'No answer came: this conversion may still be going through.'
      )
      await expect(convert(page).getByRole('button', { name: /^Convert/ })).toHaveCount(0)
      await whole(page)
      await page.screenshot({ path: info.outputPath(`convert-lost-${screen.width}.png`) })
      expect(asked).toBe(1)
    })
  })
}

// E47, E48: the owner's phone in its browser, bars and all (30 Dec 2026). "Modify target" ran past
// its button's edge, and the target's ticket showed no price box and said nothing of it.
const TARGET = {
  ...BOUGHT,
  action: 'SELL',
  pricetype: 'LIMIT',
  price: 132,
  orderid: 'T1',
  order_status: 'open',
  timestamp: '2026-12-07 09:22:00',
}

for (const width of [384, 360]) {
  test.describe(`a position in the phone's browser, ${width} x 636 (E47, E48)`, () => {
    test.use({ viewport: { width, height: 636 }, hasTouch: true, isMobile: true })

    test('Modify stop and Modify target keep their words inside their buttons', async ({ page }) => {
      await open(page, false, [BOUGHT, STOP, TARGET])
      await openSheet(page)
      for (const name of ['Modify stop', 'Modify target', 'Exit part']) {
        const button = sheet(page).getByRole('button', { name })
        await expect(button).toBeVisible()
        const room = await button.evaluate((el) => {
          const box = el.getBoundingClientRect()
          const ink = document.createRange()
          ink.selectNodeContents(el)
          const words = ink.getBoundingClientRect()
          return Math.min(words.left - box.left, box.right - words.right)
        })
        expect(room, `${name}: clear of its button's edge`).toBeGreaterThanOrEqual(4)
      }
    })

    test('the tickets of Stop, Target and Exit part open with their prices in sight', async ({
      page,
    }) => {
      await open(page)
      await openSheet(page)
      for (const [name, boxes] of [
        ['Stop', ['Trigger Price', 'Price']],
        ['Target', ['Price']],
        ['Exit part', ['Price']],
      ] as const) {
        await sheet(page).getByRole('button', { name, exact: true }).tap()
        await expect(ticket(page)).toBeVisible()
        await page.clock.runFor(600)
        for (const box of boxes)
          await expect(
            ticket(page).getByRole('spinbutton', { name: box, exact: true }),
            `${name}: ${box}`
          ).toBeInViewport({ ratio: 1 })
        await expect(ticket(page).getByTestId('ticket-more-below')).toHaveCount(0)
        expect(await ticketCuts(ticket(page))).toEqual([])
        await page.screenshot({
          path: test.info().outputPath(`${name.replace(' ', '-')}-${width}.png`),
        })
        await ticket(page).getByRole('button', { name: 'Cancel', exact: true }).tap()
        await expect(ticket(page)).toHaveCount(0)
      }
    })
  })
}
