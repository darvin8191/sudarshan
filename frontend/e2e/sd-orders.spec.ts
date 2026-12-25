/**
 * Orders on the phone (M5.7 M6.1 M6.9, N14.1 and N14.3), in a real browser: the Orders page at
 * 360 x 800, and at 320 x 640 with Larger text. Modify opens a sheet, not the wide dialog: the
 * order in words, the last price, minus and plus on each figure, what the new trigger would lose,
 * and one button. Nothing of it is cut, every control is a 48 dp target, and its title is on
 * screen. The second tap of a double tap presses nothing in it, three quick taps on its button
 * send one modify, and a modify whose answer is lost reads "not confirmed" on the order's card.
 * The cards put the working orders first with their count and say how far the last price stands
 * from a working stop; a count that has not been read is a dash. Cancel of a position's only stop
 * says the position is then left with none (N14.4), whole and on screen.
 *
 * Nothing reaches a server. Every answer is a fixture here; the modify address is a fake that
 * counts what it is sent and answers as each test says, and every other order address is
 * refused and fails the test. Every value is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-orders.spec.ts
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
const REFUSED = {
  ...BOUGHT,
  orderid: 'R1',
  order_status: 'rejected',
  rejection_reason: 'RMS: margin exceeds',
  timestamp: '2026-12-07 09:45:00',
}

/** Every address that places, changes or cancels an order. */
const ORDER_ADDRESSES =
  /(placeorder|placesmartorder|basketorder|splitorder|modifyorder|cancelorder|cancelallorder|closeposition|close_position|close_all_positions|cancel_order|cancel_all_orders|modify_order)$/

const routes = watchUnrouted()
/** Read by the page or its sheets and left unanswered here on purpose; a new read fails. */
const LEFT_UNANSWERED = ['/admin/api/holidays', '/sudarshan/risk/state']

/** What the fake modify address was sent, and any other order call (none is expected, ever). */
let caught = { outside: [] as string[], modifies: [] as unknown[], others: [] as string[] }
/** How the fake answers a modify in this test. */
let answerModify: (route: Route) => unknown = (route) =>
  route.fulfill(json({ status: 'error', message: 'This is a test: nothing was changed.' }, 400))
test.beforeEach(() => {
  caught = { outside: [], modifies: [], others: [] }
  answerModify = (route) =>
    route.fulfill(json({ status: 'error', message: 'This is a test: nothing was changed.' }, 400))
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
  expect(caught.others, 'an order call other than the fake modify').toEqual([])
})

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

async function serve(page: Page, lapsed = false) {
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
      if (path === '/modify_order') {
        caught.modifies.push(route.request().postDataJSON())
        return answerModify(route)
      }
      caught.others.push(path)
      return route.fulfill(json({ status: 'error', message: 'This is a test: no order was sent.' }, 400))
    }
  )
  await page.clock.install({ time: NOW })
  // The app's own push connection stays down here: the page reads its books itself.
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
        broker_session_expired: lapsed,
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
    if (ORDER_ADDRESSES.test(path)) {
      caught.others.push(path)
      return route.fulfill(json({ status: 'error', message: 'This is a test: no order was sent.' }, 400))
    }
    // With no Upstox login today the books cannot be read: the server says so.
    if (lapsed && (path === 'positionbook' || path === 'orderbook'))
      return route.fulfill(json({ status: 'error', message: 'Broker session expired' }, 403))
    switch (path) {
      case 'positionbook':
        return route.fulfill(json({ status: 'success', data: [POSITION] }))
      case 'orderbook':
        return route.fulfill(
          json({ status: 'success', data: { orders: [BOUGHT, STOP, REFUSED], statistics: {} } })
        )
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

type Box = { x: number; y: number; width: number; height: number }
const card = (page: Page, orderid = 'S1') => page.locator(`li[data-order="${orderid}"] button`)
const orderSheet = (page: Page) => page.getByRole('dialog', { name: 'NIFTY 25,900 CE', exact: true })
const modify = (page: Page) => page.getByRole('dialog', { name: 'Modify NIFTY 25,900 CE' })
const centre = (box: Box) => [box.x + box.width / 2, box.y + box.height / 2] as const

async function open(page: Page, larger: boolean, lapsed = false) {
  if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
  await serve(page, lapsed)
  await page.goto('/orderbook')
  if (!lapsed) await expect(card(page)).toBeVisible()
  if (larger) await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
}

/** The stop's own sheet, past its half second. */
async function openOrder(page: Page) {
  await card(page).tap()
  await expect(orderSheet(page)).toBeVisible()
  await page.clock.runFor(600)
}

/** The modify sheet, past its half second, with its minus and plus ready. */
async function openModify(page: Page) {
  await openOrder(page)
  await orderSheet(page).getByRole('button', { name: 'Modify' }).tap()
  await expect(modify(page)).toBeVisible()
  await page.clock.runFor(600)
  await expect(modify(page).getByRole('button', { name: 'Trigger price up by 0.05' })).toBeEnabled()
}

/**
 * A finger's tap: on what is under the target's centre, which must be the target, on screen. No
 * scroll of Playwright's own comes first, so a control under the sheet's foot or off the screen
 * fails here instead of being brought into view for the test.
 */
async function fingerTap(page: Page, target: Locator) {
  await expect(target).toBeVisible()
  const box = (await target.boundingBox()) as Box
  const view = page.viewportSize() as { width: number; height: number }
  const [x, y] = centre(box)
  expect(y > 0 && y < view.height && x > 0 && x < view.width, 'its centre is on screen').toBe(true)
  const under = await target.evaluate((el, at) => {
    const hit = document.elementFromPoint(at.x, at.y)
    return hit !== null && (hit === el || el.contains(hit))
  }, { x, y })
  expect(under, 'the target is what is under the finger').toBe(true)
  await page.touchscreen.tap(x, y)
}

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`Modify an order on the phone, ${screen.name} (N14.1)`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      hasTouch: true,
      isMobile: true,
    })

    test('the sheet says the order in words, whole, with 48 dp controls and its title on screen', async ({
      page,
    }) => {
      await open(page, screen.larger)
      await openModify(page)
      const sheet = modify(page)
      // The wide dialog is not what opened.
      await expect(page.getByRole('dialog', { name: /Modify Order/ })).toHaveCount(0)
      await expect(sheet).not.toContainText(CALL)
      await expect(sheet).toContainText('Stop-loss limit (SL) · MIS')
      await expect(sheet.getByTestId('modify-last')).toContainText('Last price 118.00')
      await expect(sheet.getByRole('spinbutton', { name: 'Trigger price' })).toHaveValue('88')
      await expect(sheet.getByRole('spinbutton', { name: 'Price', exact: true })).toHaveValue('87.1')
      await expect(sheet.getByTestId('ticket-outcome')).toHaveText(
        'At ₹88.00 this closes 65 for about ₹1,430 less than you paid.'
      )
      // The trigger and the price, the two a moved stop changes, are on screen above the foot.
      const foot = (await sheet.getByTestId('ticket-outcome').boundingBox()) as Box
      for (const name of ['Trigger price', 'Price']) {
        const field = (await sheet.getByRole('spinbutton', { name, exact: true }).boundingBox()) as Box
        expect(field.y + field.height, `${name} above the foot`).toBeLessThanOrEqual(foot.y)
      }

      expect(await ticketCuts(sheet)).toEqual([])
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
      const edge = (await sheet.boundingBox()) as Box
      expect(edge.x).toBeGreaterThanOrEqual(0)
      expect(edge.x + edge.width).toBeLessThanOrEqual(screen.width + 0.5)
      expect(edge.y).toBeGreaterThanOrEqual(0)
      expect(edge.y + edge.height).toBeLessThanOrEqual(screen.height + 0.5)
      // The title is on screen, whole.
      const title = (await sheet.getByRole('heading', { name: 'Modify NIFTY 25,900 CE' }).boundingBox()) as Box
      expect(title.y).toBeGreaterThanOrEqual(0)
      expect(title.y + title.height).toBeLessThanOrEqual(screen.height)

      // The button is on screen without scrolling the sheet, however short the phone.
      const send = (await sheet.getByRole('button', { name: 'Modify order' }).boundingBox()) as Box
      expect(send.y + send.height).toBeLessThanOrEqual(edge.y + edge.height + 0.5)
      expect(send.y).toBeGreaterThanOrEqual(title.y + title.height)

      // Every control: 48 dp high, the round ones 48 dp wide, inside the sheet, none over another.
      const controls = await sheet.evaluate((dialog) =>
        [...dialog.querySelectorAll<HTMLElement>('button, input')].map((el) => {
          const box = el.getBoundingClientRect()
          return {
            name: el.getAttribute('aria-label') || el.id || (el.textContent ?? '').trim(),
            left: box.left,
            right: box.right,
            top: box.top,
            bottom: box.bottom,
          }
        })
      )
      // Close, three boxes with a minus and a plus each, and the button.
      expect(controls).toHaveLength(11)
      for (const box of controls) {
        expect(box.bottom - box.top, `${box.name} height`).toBeGreaterThanOrEqual(48)
        expect(box.right - box.left, `${box.name} width`).toBeGreaterThanOrEqual(48)
        expect(box.left, `${box.name} inside`).toBeGreaterThanOrEqual(edge.x - 0.5)
        expect(box.right, `${box.name} inside`).toBeLessThanOrEqual(edge.x + edge.width + 0.5)
      }
      // The button's foot stays put while the boxes scroll under it, so it is left out here.
      const scrolled = controls.filter((box) => box.name !== 'Modify order')
      expect(scrolled).toHaveLength(10)
      for (let i = 0; i < scrolled.length; i++)
        for (let j = i + 1; j < scrolled.length; j++) {
          const [a, b] = [scrolled[i], scrolled[j]]
          const over =
            a.left < b.right - 0.5 && b.left < a.right - 0.5 && a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5
          expect(over, `${a.name} over ${b.name}`).toBe(false)
        }
      expect(caught.modifies).toEqual([])
    })

    test('a tap inside the sheet’s first half second presses nothing and sends nothing', async ({ page }) => {
      await open(page, screen.larger)
      await openOrder(page)
      const button = orderSheet(page).getByRole('button', { name: 'Modify' })
      const box = (await button.boundingBox()) as Box
      // The page's clock stands still from here, so the half second is counted, not raced.
      await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 5_000)
      await page.touchscreen.tap(...centre(box))
      await expect(modify(page)).toBeVisible()
      const plus = modify(page).getByRole('button', { name: /^Trigger price up by/ })
      // Its lot and tick size were read for the order's own sheet: the plus is live already.
      await expect(plus).toBeEnabled()
      const target = (await plus.boundingBox()) as Box
      await page.clock.runFor(120)
      // The second tap, where the trigger's plus now is: swallowed.
      await page.touchscreen.tap(...centre(target))
      await page.clock.runFor(300)
      await expect(modify(page)).toBeVisible()
      await expect(modify(page).getByRole('spinbutton', { name: 'Trigger price' })).toHaveValue('88')
      // And a tap where Modify order is, still inside the half second: nothing is sent.
      const send = (await modify(page).getByRole('button', { name: 'Modify order' }).boundingBox()) as Box
      await page.touchscreen.tap(...centre(send))
      await page.clock.runFor(50)
      expect(caught.modifies).toEqual([])
    })

    test('three quick taps on Modify order send one modify, with the stepped figures', async ({
      page,
    }) => {
      let release: () => void = () => {}
      const held = new Promise<void>((resolve) => (release = resolve))
      answerModify = async (route) => {
        await held
        return route.fulfill(json({ status: 'success', orderid: 'S1' }))
      }
      await open(page, screen.larger)
      await openModify(page)
      const sheet = modify(page)
      await sheet.getByRole('button', { name: 'Trigger price up by 0.05' }).tap()
      await sheet.getByRole('button', { name: 'Trigger price up by 0.05' }).tap()
      await expect(sheet.getByRole('spinbutton', { name: 'Trigger price' })).toHaveValue('88.1')
      await expect(sheet.getByTestId('ticket-outcome')).toHaveText(
        'At ₹88.10 this closes 65 for about ₹1,423.50 less than you paid.'
      )

      // Three quick taps, one modify, with the stepped trigger and nothing else changed.
      const send = sheet.getByRole('button', { name: 'Modify order' })
      await expect(send).toBeEnabled()
      const now = centre((await send.boundingBox()) as Box)
      await page.touchscreen.tap(...now)
      await page.touchscreen.tap(...now)
      await page.touchscreen.tap(...now)
      await expect.poll(() => caught.modifies.length).toBe(1)
      await expect(sheet.getByRole('button', { name: 'Modifying' })).toBeDisabled()
      release()
      await expect(sheet).toHaveCount(0)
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
          trigger_price: 88.1,
          expected_mode: 'live',
        },
      ])
    })

    // v0.25.0: an order change needs a tap on its button. The keypad's Enter or Go sends nothing.
    test('Enter or Go on the keypad sends nothing and puts the keypad away; the button still sends, once', async ({
      page,
    }) => {
      await open(page, screen.larger)
      await openModify(page)
      const sheet = modify(page)
      await sheet.getByRole('button', { name: 'Trigger price up by 0.05' }).tap()
      const box = sheet.getByRole('spinbutton', { name: 'Trigger price' })
      await expect(box).toHaveValue('88.05')
      const send = sheet.getByRole('button', { name: 'Modify order' })
      await expect(send).toBeEnabled()
      await expect(send).toHaveAttribute('type', 'button')
      await box.focus()
      await page.keyboard.press('Enter')
      await page.clock.runFor(200)
      expect(caught.modifies, 'Enter sends nothing').toEqual([])
      await expect(sheet, 'the sheet stays, with the edit').toBeVisible()
      await expect(box).toHaveValue('88.05')
      await expect(box, 'the keypad is put away').not.toBeFocused()
      // The quantity and price boxes too.
      for (const name of ['Quantity', 'Price']) {
        await sheet.getByRole('spinbutton', { name, exact: true }).focus()
        await page.keyboard.press('Enter')
      }
      await page.clock.runFor(200)
      expect(caught.modifies).toEqual([])
      // The tap on the button is what sends, once.
      await send.evaluate((el) => el.scrollIntoView({ block: 'nearest' }))
      await fingerTap(page, send)
      await expect.poll(() => caught.modifies.length).toBe(1)
      expect(caught.modifies[0]).toMatchObject({ orderid: 'S1', pricetype: 'SL', trigger_price: 88.05, price: 87.1 })
    })

    test('a modify whose answer is lost reads "not confirmed", never failed, and is not sent again', async ({
      page,
    }) => {
      answerModify = (route) => route.abort('connectionreset')
      await open(page, screen.larger)
      await openModify(page)
      const sheet = modify(page)
      await sheet.getByRole('button', { name: 'Trigger price down by 0.05' }).tap()
      await sheet.getByRole('button', { name: 'Modify order' }).tap()
      await expect(sheet).toHaveCount(0)
      const note = card(page).locator('[data-sent="unconfirmed"]')
      await expect(note).toContainText('Change not confirmed: no answer came')
      await expect(page.getByText(/Failed to modify/)).toHaveCount(0)
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
      // The note is whole on the card.
      const edge = (await card(page).boundingBox()) as Box
      const words = (await note.boundingBox()) as Box
      expect(words.x).toBeGreaterThanOrEqual(edge.x)
      expect(words.x + words.width).toBeLessThanOrEqual(edge.x + edge.width + 0.5)

      // Opened again while it is held: the sheet says so and its button waits.
      await openModify(page)
      await modify(page).getByRole('button', { name: 'Trigger price up by 0.05' }).tap()
      await expect(modify(page).getByTestId('modify-unconfirmed')).toContainText('Change not confirmed')
      await expect(modify(page).getByRole('button', { name: 'Modify order' })).toBeDisabled()
      expect(caught.modifies).toHaveLength(1)
    })

    test('a refusal keeps the sheet, in Upstox’s words without its code', async ({ page }) => {
      answerModify = (route) =>
        route.fulfill(
          json({ status: 'error', message: 'UDAPI100041: Price is out of the day range' }, 400)
        )
      await open(page, screen.larger)
      await openModify(page)
      const sheet = modify(page)
      await sheet.getByRole('button', { name: 'Trigger price up by 0.05' }).tap()
      await sheet.getByRole('button', { name: 'Modify order' }).tap()
      await expect(page.getByText('Price is out of the day range')).toBeVisible()
      await expect(page.getByText(/UDAPI100041/)).toHaveCount(0)
      await expect(sheet).toBeVisible()
      await expect(sheet.getByRole('spinbutton', { name: 'Trigger price' })).toHaveValue('88.05')
      await expect(card(page).locator('[data-sent]')).toHaveCount(0)
      expect(caught.modifies).toHaveLength(1)
    })

    // v0.24.0 phone review, fixture gap: the timings fake lacked the server's `market_status`, so
    // the sheet said "Market closed" at 10:00 on a trading day. With the server's shape it says
    // where the last price stands: no tick comes here, so never Real-time, and its age once old.
    test('with the market open and no tick, the last price says its state and age, never Market closed', async ({
      page,
    }) => {
      await open(page, screen.larger)
      await openModify(page)
      const last = modify(page).getByTestId('modify-last')
      await expect(last).toContainText('Last price 118.00')
      await expect(last.locator('[data-feed]')).toHaveCount(1)
      await expect(last).not.toContainText('Market closed')
      await expect(last.locator('[data-feed="live"]')).toHaveCount(0)
      await page.clock.fastForward(11_000)
      await page.clock.runFor(1_000)
      await expect(last.locator('[data-feed]')).toHaveText(/^Stale · updated \d+s ago$/)
      expect(caught.modifies).toEqual([])
    })

    // v0.24.0 phone review L1: at 320 x 640 with Larger text the Quantity row opened under the
    // sheet's sticky foot. Once the sheet has opened and read the lot and tick size, each of its
    // controls is the element under its own centre, as are the trigger's and the price's boxes.
    test('the Quantity row is clear of the foot as the sheet opens, each control under a finger (review L1)', async ({
      page,
    }, info) => {
      await open(page, screen.larger)
      await openModify(page)
      const sheet = modify(page)
      const parts = [
        sheet.getByRole('spinbutton', { name: 'Trigger price' }),
        sheet.getByRole('spinbutton', { name: 'Price', exact: true }),
        sheet.getByRole('button', { name: 'Quantity down by 1 lot (65)' }),
        sheet.getByRole('spinbutton', { name: 'Quantity' }),
        sheet.getByRole('button', { name: 'Quantity up by 1 lot (65)' }),
      ]
      const facts = []
      for (const part of parts) {
        const [x, y] = centre((await part.boundingBox()) as Box)
        facts.push(
          await part.evaluate(
            (el, at) => {
              const hit = document.elementFromPoint(at.x, at.y)
              const name = el.getAttribute('aria-label') ?? el.id
              return { name, under: hit !== null && (hit === el || el.contains(hit)), y: Math.round(at.y) }
            },
            { x, y }
          )
        )
      }
      const foot = (await sheet.getByRole('button', { name: 'Modify order' }).boundingBox()) as Box
      info.annotations.push({ type: 'L1', description: JSON.stringify({ facts, buttonTop: foot.y }) })
      for (const fact of facts) expect(fact.under, `${fact.name} under a finger at ${fact.y}`).toBe(true)
      // The last price, which a moved stop is judged by, stays on screen above them.
      const last = (await sheet.getByTestId('modify-last').boundingBox()) as Box
      expect(last.y, 'the last price on screen').toBeGreaterThanOrEqual(0)
      expect(
        await sheet.getByTestId('modify-last').evaluate((el) => {
          const box = el.getBoundingClientRect()
          const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2)
          return hit !== null && el.contains(hit)
        }),
        'the last price is not under the sheet’s top'
      ).toBe(true)
      // A finger on the quantity's plus moves it a lot, and sends nothing.
      await fingerTap(page, parts[4])
      await expect(parts[3]).toHaveValue('130')
      expect(caught.modifies).toEqual([])
    })

    // v0.24.0 phone review M1, L2: the sheet held its button for its own life only. Closed while
    // its change had no answer and opened again on the same order, a tap sent a second, identical
    // modify; and the hold of a change not confirmed was gone after a reload.
    test('closed while its change has no answer and opened again, a tap sends nothing more; a reload keeps it held (review M1, L2)', async ({
      page,
    }) => {
      let release: () => void = () => {}
      const held = new Promise<void>((resolve) => (release = resolve))
      answerModify = async (route) => {
        await held
        // The page that asked may be gone by then (the reload below): its answer reaches nobody.
        await route.fulfill(json({ status: 'success', orderid: 'S1' })).catch(() => {})
      }
      await open(page, screen.larger)
      await openModify(page)
      await fingerTap(page, modify(page).getByRole('button', { name: 'Trigger price up by 0.05' }))
      await fingerTap(page, modify(page).getByRole('button', { name: 'Modify order' }))
      await expect.poll(() => caught.modifies.length).toBe(1)
      await expect(modify(page).getByRole('button', { name: 'Modifying' })).toBeDisabled()

      // Closed while it has no answer: the order's card says the change is on its way.
      await fingerTap(page, modify(page).getByRole('button', { name: 'Close' }))
      await expect(modify(page)).toHaveCount(0)
      await expect(card(page).locator('[data-sent]')).toHaveText(
        'A change for this order is on its way: no answer yet. Wait for it before changing the order again.'
      )

      // Opened again on the same order: it says so, and a finger on its button sends nothing.
      await openModify(page)
      await fingerTap(page, modify(page).getByRole('button', { name: 'Trigger price up by 0.05' }))
      await expect(modify(page).getByTestId('modify-unconfirmed')).toContainText(
        'A change for this order is on its way'
      )
      const send = modify(page).getByRole('button', { name: 'Modify order' })
      await expect(send).toBeDisabled()
      await page.touchscreen.tap(...centre((await send.boundingBox()) as Box))
      await page.clock.runFor(1_000)
      expect(caught.modifies).toHaveLength(1)

      // A reload while it is held: still held, now as a change whose answer was lost.
      await page.reload()
      await expect(card(page)).toBeVisible()
      await expect(card(page).locator('[data-sent]')).toContainText(
        'Change not confirmed: no answer came, and it may still be going through.'
      )
      await openModify(page)
      await fingerTap(page, modify(page).getByRole('button', { name: 'Trigger price up by 0.05' }))
      await expect(modify(page).getByTestId('modify-unconfirmed')).toContainText('Change not confirmed')
      await expect(modify(page).getByRole('button', { name: 'Modify order' })).toBeDisabled()
      expect(caught.modifies).toHaveLength(1)
      release()
    })
  })
}

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`The order cards on the phone, ${screen.name} (N14.3)`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      hasTouch: true,
      isMobile: true,
    })

    test('the working order comes first under its count, with its distance to the last price, whole', async ({
      page,
    }) => {
      await open(page, screen.larger)
      // Newest first the stop would be last of three: it is first, in its own group.
      const order = await page
        .locator('li[data-order]')
        .evaluateAll((items) => items.map((item) => item.getAttribute('data-order')))
      expect(order).toEqual(['S1', 'R1', 'B1'])
      await expect(page.getByRole('region', { name: 'Working (1)' })).toBeVisible()
      await expect(page.getByRole('region', { name: 'Done today (2)' })).toBeVisible()
      const distance = card(page).locator('[data-distance]')
      await expect(distance).toHaveText('Last price ₹30.00 (25.4%) above the SELL trigger')
      await expect(card(page, 'B1').locator('[data-distance]')).toHaveCount(0)
      const edge = (await card(page).boundingBox()) as Box
      const words = (await distance.boundingBox()) as Box
      expect(words.x).toBeGreaterThanOrEqual(edge.x)
      expect(words.x + words.width).toBeLessThanOrEqual(edge.x + edge.width + 0.5)
      expect(await distance.evaluate((node) => node.scrollWidth <= node.clientWidth + 1)).toBe(true)
      // The filter chips stay, with their counts; the page's sentence under its title is gone.
      const chips = page.getByRole('group', { name: 'Show orders' })
      await expect(chips.getByRole('button', { name: /^All/ })).toHaveText('All3')
      await expect(chips.getByRole('button', { name: /^Open/ })).toHaveText('Open1')
      await expect(page.getByText('View and manage your orders')).toHaveCount(0)
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
      expect(caught.modifies).toEqual([])
    })

    // N14.4 (design F4): Cancel of a position's only stop says the position is then without one.
    test('Cancel of the only stop says the position is left with no stop, whole and on screen (N14.4)', async ({
      page,
    }) => {
      await open(page, screen.larger)
      await openOrder(page)
      await orderSheet(page).getByRole('button', { name: 'Cancel order' }).tap()
      const asked = page.getByRole('dialog', { name: 'Cancel this order?' })
      await expect(asked.locator('[data-stays]')).toHaveText([
        'This is the only stop on your +65 NIFTY 25,900 CE: once it is cancelled, the position has no stop.',
      ])
      await page.clock.runFor(600)
      // Measured once its opening animation (a small zoom, on the browser's own clock) has ended.
      await asked.evaluate((node) =>
        Promise.all(
          node
            .getAnimations({ subtree: true })
            .filter((each) => each.effect?.getComputedTiming().iterations !== Infinity)
            .map((each) => each.finished)
        )
      )
      const edge = (await asked.boundingBox()) as Box
      expect(edge.y).toBeGreaterThanOrEqual(0)
      expect(edge.y + edge.height).toBeLessThanOrEqual(screen.height + 0.5)
      expect(edge.x + edge.width).toBeLessThanOrEqual(screen.width + 0.5)
      for (const button of await asked.getByRole('button').all()) {
        const box = (await button.boundingBox()) as Box
        expect(box.height).toBeGreaterThanOrEqual(48)
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
      // Keep order: nothing is sent (the afterEach fails on any order call).
      await asked.getByRole('button', { name: 'Keep order' }).tap()
      await expect(asked).toHaveCount(0)
    })

    test('with no Upstox login the counts are dashes, never 0', async ({ page }) => {
      await open(page, screen.larger, true)
      await expect(page.getByText(/Upstox is not logged in today/)).toBeVisible()
      const chips = page.getByRole('group', { name: 'Show orders' }).getByRole('button')
      await expect(chips).toHaveCount(5)
      for (const chip of await chips.all()) {
        await expect(chip.locator('[data-count="unread"]')).toContainText('—')
        await expect(chip).not.toContainText('0')
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
    })
  })
}


/**
 * v0.25.0, what the v0.24.0 phone review's L1 left: as the Modify sheet opens, the line saying why
 * its button waits is whole above the foot (at 320 x 640 with Larger text its second line opened
 * under the foot, 499.9 to 535.9 px against the foot's top at 513.3), and the foot stands flush
 * with the sheet's own bottom edge as it opens and wherever its boxes are scrolled, so nothing of
 * them shows below it. At four sizes: 360 x 800 and 320 x 640, each with the usual and with
 * Larger text.
 */
for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '360 x 800 with Larger text', width: 360, height: 800, larger: true },
  { name: '320 x 640', width: 320, height: 640, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
  // A screen so short that the sheet scrolls, so the foot is seen stuck over the boxes too.
  { name: '360 x 560 with Larger text', width: 360, height: 560, larger: true, short: true },
]) {
  test.describe(`the Modify sheet's foot and the line over it, ${screen.name}`, () => {
    test.use({ viewport: { width: screen.width, height: screen.height }, hasTouch: true, isMobile: true })

    test(`${'short' in screen ? 'the boxes scroll under the foot' : 'the waiting line is whole above the foot as the sheet opens'}, and the foot is flush with the sheet’s edge wherever it is scrolled`, async ({
      page,
    }, info) => {
      await open(page, screen.larger)
      await openModify(page)
      const sheet = modify(page)
      const line = sheet.getByTestId('modify-hint')
      await expect(line).toHaveText('Change the trigger, price or quantity first.')
      // The part of the sheet that scrolls holds the form; the foot sticks inside it.
      const read = (scrollTo: 'open' | 'middle' | 'end') =>
        sheet.evaluate((dialog, where) => {
          const body = (dialog.querySelector('form') as HTMLElement).parentElement as HTMLElement
          const most = body.scrollHeight - body.clientHeight
          if (where !== 'open') body.scrollTop = where === 'end' ? most : most / 2
          const foot = (dialog.querySelector('[data-testid="modify-foot"]') as HTMLElement).getBoundingClientRect()
          const edge = body.getBoundingClientRect()
          const mine = (el: Element, x: number, y: number) => {
            const hit = document.elementFromPoint(x, y)
            return hit !== null && (hit === el || el.contains(hit))
          }
          const footEl = dialog.querySelector('[data-testid="modify-foot"]') as HTMLElement
          const hint = dialog.querySelector('[data-testid="modify-hint"]') as HTMLElement
          const said = hint.getBoundingClientRect()
          return {
            scrolls: most,
            scrollTop: body.scrollTop,
            footTop: foot.top,
            footBottom: foot.bottom,
            edge: edge.bottom,
            // A pixel above the sheet's edge, at either side and the middle, is the foot.
            footAtEdge: [edge.left + 2, edge.left + edge.width / 2, edge.right - 2].every((x) => mine(footEl, x, edge.bottom - 1)),
            line: { top: said.top, bottom: said.bottom },
            // Every corner of the line, a pixel inside, is the line: none of it is under the foot.
            lineWhole: [
              [said.left + 1, said.top + 1],
              [said.right - 1, said.top + 1],
              [said.left + 1, said.bottom - 1],
              [said.right - 1, said.bottom - 1],
            ].every(([x, y]) => mine(hint, x, y)),
          }
        }, scrollTo)
      const opened = await read('open')
      const middle = await read('middle')
      const end = await read('end')
      info.annotations.push({ type: 'foot', description: JSON.stringify({ opened, middle, end }) })
      await page.screenshot({ path: info.outputPath(`modify-foot-${screen.width}x${screen.height}${screen.larger ? 'L' : ''}.png`) })
      if ('short' in screen) {
        // There the boxes scroll under the foot by design, the line among them.
        expect(opened.scrolls, 'the sheet scrolls').toBeGreaterThan(0)
        expect(end.lineWhole, 'the line is whole once the sheet is scrolled to its end').toBe(true)
      } else {
        expect(opened.lineWhole, 'the waiting line is whole as the sheet opens').toBe(true)
        expect(opened.line.bottom, 'and above the foot').toBeLessThanOrEqual(opened.footTop + 0.5)
      }
      for (const [where, at] of Object.entries({ opened, middle, end })) {
        expect(Math.abs(at.footBottom - at.edge), `${where}: the foot is flush with the sheet's edge`).toBeLessThanOrEqual(0.5)
        expect(at.footAtEdge, `${where}: nothing shows below the foot`).toBe(true)
      }
      expect(caught.modifies).toEqual([])
    })
  })
}
