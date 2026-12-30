/**
 * SUDARSHAN M5.11 M20.2 N17.4 (design F11): the order ticket's quantity steps and the contract in
 * words, on a phone upright (360 x 800) and on a small one with Larger text (320 x 640), opened
 * from the watchlist as the owner runs it (Watchlists v2 off). Every REST call is answered here
 * and the market-data socket says nothing: nothing reaches Upstox, NSE or Telegram, and no order
 * is sent anywhere (Place is pressed once, for the words that follow it in Semi-Auto, and answered
 * here; what Place sends is pinned against the golden bodies in `PlaceOrderDialog.title.test.tsx`).
 * Every name and figure is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-ticket.spec.ts
 *
 * Each screen asserts: a contract is named in words ("NIFTY 25,900 CE · 24 Nov") with its code
 * whole on a line of its own under them, a share keeps its symbol alone; minus and plus are 48 dp
 * either side of the box, step one lot on the contract (in Lots and in Shares) and one share in
 * cash, never below one; the line beside Place follows them; nothing of the ticket is cut. And
 * (E35, v0.29.2) a price or a quantity erased with the keyboard stays empty, with Place off, until
 * the next digit, and that digit stands alone. And (E47, v0.30.0) on a phone's browser with its
 * bars on, 384 x 636 as the owner's is, the price boxes of a limit and of a stop are in sight as
 * they come; where the screen is too small for them, the first one out of sight is named and a tap
 * brings it up.
 */
import { expect, type Locator, type Page, test } from '@playwright/test'
import { notHere, watchUnrouted } from './sd-routes'
import { ticketCuts } from './sd-ticket'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

const IST_MS = 5.5 * 3_600_000
const DAY = '2026-11-23'
const NOW = Date.parse(`${DAY}T11:20:00+05:30`)
const WS_PATH = '/__sd_market'
const ist = (hhmm: string) => {
  const [h, m] = hhmm.split(':').map(Number)
  return Date.parse(`${DAY}T00:00:00Z`) - IST_MS + (h * 60 + m) * 60_000
}

const ROWS = [
  { symbol: 'SBIN', exchange: 'NSE', ltp: 803.2, prev: 798.15, lot: 1 },
  { symbol: 'NIFTY24NOV2625900CE', exchange: 'NFO', ltp: 133.5, prev: 120.4, lot: 65 },
]

const { catchUnrouted } = watchUnrouted()

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})

const REFUSED = json({ status: 'error', message: 'Not in this test.' }, 400)

async function serve(page: Page, placed = REFUSED) {
  const orders: string[] = []
  await page.clock.install({ time: NOW })
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => route.abort()
  )
  await catchUnrouted(page)
  const timings = ['NSE', 'BSE', 'NFO', 'BFO'].map((exchange) => ({
    exchange,
    start_time: ist('09:15'),
    end_time: ist('15:30'),
  }))
  const row = (body: unknown) =>
    ROWS.find((each) => each.symbol === (body as { symbol?: string })?.symbol) ?? ROWS[0]
  const answers: Record<string, (body: unknown) => ReturnType<typeof json>> = {
    '/auth/session-status': () =>
      json({
        status: 'success',
        authenticated: true,
        logged_in: true,
        broker: 'upstox',
        user: 'owner',
        api_key: 'test-key',
        broker_session_expired: false,
        active_sessions: 1,
      }),
    '/auth/csrf-token': () => json({ csrf_token: 'test' }),
    '/auth/app-info': () => json({ status: 'success', data: {} }),
    '/auth/analyzer-mode': () => json({ status: 'success', data: { analyze_mode: true } }),
    '/api/broker/capabilities': () =>
      json({ status: 'success', data: { broker_type: 'equity', leverage_config: false } }),
    '/admin/api/timings': () => json({ status: 'success', data: [], market_status: timings }),
    '/admin/api/holidays': () => json({ status: 'success', data: [] }),
    '/api/websocket/config': () =>
      json({ status: 'success', websocket_url: `ws://${new URL(page.url()).host}${WS_PATH}` }),
    '/api/websocket/apikey': () => json({ status: 'success', api_key: 'test-key' }),
    '/sudarshan/risk/state': () => json({ status: 'success', data: { stage: 'off' } }),
    '/watchlist/api/lists': () =>
      json({
        status: 'success',
        data: [
          {
            id: 1,
            name: 'Core',
            position: 0,
            items: ROWS.map((each, index) => ({
              id: index + 1,
              symbol: each.symbol,
              exchange: each.exchange,
              position: index,
            })),
          },
        ],
      }),
    '/sudarshan/watchlists/api/state': () =>
      json({
        status: 'ok',
        data: {
          enabled: false,
          versions: { lists: 'a:1', favourites: 1, flags: 1 },
          flag_names: [],
          favourites: [],
        },
      }),
    '/api/v1/orderbook': () => json({ status: 'success', data: { orders: [], statistics: {} } }),
    '/api/v1/symbol': (body) => {
      const { symbol, exchange } = body as { symbol: string; exchange: string }
      return json({
        status: 'success',
        data: { symbol, exchange, name: symbol, lotsize: row(body).lot, tick_size: 0.05 },
      })
    },
    '/api/v1/depth': (body) =>
      json({
        status: 'success',
        data: {
          ltp: row(body).ltp,
          prev_close: row(body).prev,
          bids: [{ price: row(body).ltp - 0.05, quantity: 1_200 }],
          asks: [{ price: row(body).ltp + 0.05, quantity: 900 }],
        },
      }),
    '/api/v1/quotes': (body) =>
      json({
        status: 'success',
        data: { ltp: row(body).ltp, prev_close: row(body).prev, bid: 0, ask: 0 },
      }),
    '/api/v1/multiquotes': (body) => {
      const symbols = (body as { symbols: Array<{ symbol: string }> }).symbols
      return json({
        status: 'success',
        results: ROWS.filter((each) => symbols.some((s) => s.symbol === each.symbol)).map(
          (each) => ({
            symbol: each.symbol,
            exchange: each.exchange,
            data: { ltp: each.ltp, prev_close: each.prev, bid: 0, ask: 0 },
          })
        ),
      })
    },
    // v0.25.0: the page reads the positions once, for its sheets' ticket product: nothing held here.
    '/api/v1/positionbook': () => json({ status: 'success', data: [] }),
    '/api/v1/placeorder': () => {
      orders.push('placeorder')
      return placed
    },
  }
  await page.route(
    (url) => /^\/(api|auth|sudarshan|admin|watchlist)\//.test(url.pathname),
    async (route) => {
      const path = new URL(route.request().url()).pathname
      const answer = answers[path]
      if (answer) return route.fulfill(answer(route.request().postDataJSON()))
      return route.fallback()
    }
  )
  // Asked and left unanswered here on purpose, their words being other specs': the ticket's
  // margin, funds and charges lines, the instrument's own session, the day's facts (E42), the
  // watchlist's chain links and the screener's state.
  const elsewhere = [
    '/sudarshan/session/today',
    '/api/v1/margin',
    '/api/v1/funds',
    '/sudarshan/journal/api/charges/estimate',
    '/sudarshan/session/instrument',
    '/search/api/underlyings',
    '/sudarshan/screener/api/state',
  ]
  await page.route(
    (url) => elsewhere.includes(url.pathname),
    (route) => route.fulfill(notHere())
  )
  await page.route(
    (url) => url.pathname.startsWith('/socket.io/'),
    (route) => route.abort()
  )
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
  await page.goto('/watchlist')
  await page.clock.resume()
  // The first paint of the whole app: on a machine shared with other work it can take longer
  // than an expectation's five seconds; nothing after it waits longer than that.
  await expect(page.getByRole('button', { name: /^SBIN/ })).toBeVisible({ timeout: 20_000 })
  return { orders }
}

/** The ticket for a row, opened with BUY from its sheet, past its half second of no taps. */
async function openTicket(page: Page, row: RegExp): Promise<Locator> {
  await page.getByRole('button', { name: row }).click()
  await page.waitForTimeout(700) // the sheet's fade and its half-second guard
  await page.getByRole('dialog').getByRole('button', { name: 'BUY', exact: true }).click()
  const ticket = page.getByRole('dialog', { name: /^Place Order - ?BUY/ })
  await expect(ticket).toBeVisible()
  await page.waitForTimeout(700)
  return ticket
}

async function closeTicket(page: Page, ticket: Locator) {
  await ticket.getByRole('button', { name: 'Cancel', exact: true }).click()
  await expect(ticket).toHaveCount(0)
  await page.keyboard.press('Escape') // the symbol sheet, if it stayed under the ticket
  await expect(page.getByRole('dialog')).toHaveCount(0)
}

async function expectTarget(step: Locator, name: string) {
  const box = await step.boundingBox()
  expect(box, `${name} is drawn`).not.toBeNull()
  expect.soft((box as DOMRect).width, `${name} is a 48 dp target`).toBeGreaterThanOrEqual(47.5)
  expect.soft((box as DOMRect).height, `${name} is a 48 dp target`).toBeGreaterThanOrEqual(47.5)
}

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`the order ticket's quantity and contract, ${screen.name} (N17.4)`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      hasTouch: true,
      isMobile: true,
    })

    test('a contract in words over its code; one lot a step, never below one; nothing cut', async ({
      page,
    }, info) => {
      if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      const { orders } = await serve(page)
      const ticket = await openTicket(page, /^NIFTY 25900 CE/)
      await expect(ticket.getByTestId('ticket-contract')).toHaveText('NIFTY 25,900 CE · 24 Nov')
      const code = ticket.locator('h2 > span:last-of-type')
      await expect(code).toHaveText('NIFTY24NOV2625900CE')
      const [words, under] = await Promise.all([
        ticket.getByTestId('ticket-contract').boundingBox(),
        code.boundingBox(),
      ])
      // E47: a short screen gives the code's line to the order's boxes; it is still read.
      if (screen.height < 768) expect((under as DOMRect).height, 'the code is not drawn').toBe(1)
      else
        expect((under as DOMRect).y, 'the code is under the words').toBeGreaterThanOrEqual(
          (words as DOMRect).y + (words as DOMRect).height - 0.5
        )
      const lower = ticket.getByRole('button', { name: 'Lower the quantity by one lot' })
      const raise = ticket.getByRole('button', { name: 'Raise the quantity by one lot' })
      await expectTarget(lower, 'minus')
      await expectTarget(raise, 'plus')
      const box = ticket.getByRole('spinbutton', { name: 'Quantity' })
      const line = ticket.getByTestId('ticket-summary')
      await lower.click()
      await expect(box).toHaveValue('1')
      await raise.click()
      await expect(box).toHaveValue('2')
      await expect(ticket.getByText('Total qty: 130', { exact: true })).toBeVisible()
      await expect(line).toHaveText(/^BUY 130 \(2 lots\) NIFTY 25,900 CE · 24 Nov · /)
      await ticket.getByRole('button', { name: 'Shares', exact: true }).click()
      await expect(box).toHaveValue('130')
      await raise.click()
      await expect(box).toHaveValue('195')
      await expect(line).toHaveText(/^BUY 195 \(3 lots\) NIFTY 25,900 CE · 24 Nov · /)
      expect(await ticketCuts(ticket), 'parts of the ticket that are cut').toEqual([])
      await expect(line).toBeInViewport({ ratio: 1 })
      await info.attach(`ticket-contract-${screen.width}`, {
        body: await page.screenshot(),
        contentType: 'image/png',
      })
      await closeTicket(page, ticket)
      expect(orders, 'no order was sent').toEqual([])
    })

    test('its price and quantity are erased with the keyboard and hold what is typed next (E35)', async ({
      page,
    }, info) => {
      if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      const { orders } = await serve(page)
      const ticket = await openTicket(page, /^NIFTY 25900 CE/)
      const line = ticket.getByTestId('ticket-summary')
      const place = ticket.getByRole('button', { name: /^Place / })
      const erase = async (box: Locator) => {
        await box.click()
        await page.keyboard.press('End')
        for (let left = (await box.inputValue()).length; left > 0; left--)
          await page.keyboard.press('Backspace')
        await expect(box, 'an erased box stays empty').toHaveValue('')
        await expect(place, 'no order without it').toBeDisabled()
      }
      await ticket.getByRole('combobox', { name: 'Price Type' }).click()
      await page.getByRole('option', { name: 'Limit', exact: true }).click()
      const price = ticket.getByRole('spinbutton', { name: 'Price', exact: true })
      await expect(price).toHaveValue('133.5')
      await erase(price)
      await info.attach(`ticket-erased-${screen.width}`, {
        body: await page.screenshot(),
        contentType: 'image/png',
      })
      await page.keyboard.type('5')
      await expect(price).toHaveValue('5')
      await expect(line).toHaveText(/ · LIMIT 5\.00 · /)

      await ticket.getByRole('button', { name: 'Shares', exact: true }).click()
      const size = ticket.getByRole('spinbutton', { name: 'Quantity' })
      await erase(size)
      await page.keyboard.type('130')
      await expect(size).toHaveValue('130')
      await expect(line).toHaveText(/^BUY 130 \(2 lots\) NIFTY 25,900 CE · 24 Nov · LIMIT 5\.00 · /)
      await expect(place).toBeEnabled()
      expect(await ticketCuts(ticket), 'parts of the ticket that are cut').toEqual([])
      await closeTicket(page, ticket)
      expect(orders, 'no order was sent').toEqual([])
    })

    test('in Semi-Auto it says after Place that the order waits, and what its approval will do (M6.9)', async ({
      page,
    }, info) => {
      if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      const waits = { status: 'success', mode: 'semi_auto', pending_order_id: 7, not_compared: true }
      const { orders } = await serve(page, json(waits))
      const ticket = await openTicket(page, /^NIFTY 25900 CE/)
      await ticket.getByRole('button', { name: /^Place / }).tap()
      await expect(ticket).toHaveCount(0)
      const said = page.getByText(/^Nothing has gone out yet: this order waits for your approval/)
      await expect(said).toContainText('approved it goes only if it closes what you hold then')
      await expect(said, 'the whole sentence is on the screen').toBeInViewport({ ratio: 1 })
      await info.attach(`ticket-waits-${screen.width}`, {
        body: await page.screenshot({ path: `test-results/sd-ticket-waits-${screen.width}.png` }),
        contentType: 'image/png',
      })
      expect(orders, 'one press, one order').toEqual(['placeorder'])
    })

    test('a share keeps its symbol alone and steps one share at a time', async ({ page }, info) => {
      if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      const { orders } = await serve(page)
      const ticket = await openTicket(page, /^SBIN/)
      await expect(ticket.getByTestId('ticket-contract')).toHaveCount(0)
      await expect(ticket.locator('h2 > span:last-of-type')).toHaveText('SBIN')
      const raise = ticket.getByRole('button', { name: 'Raise the quantity by one share' })
      await expectTarget(raise, 'plus')
      await expectTarget(ticket.getByRole('button', { name: 'Lower the quantity by one share' }), 'minus')
      const box = ticket.getByRole('spinbutton', { name: 'Quantity' })
      const before = Number(await box.inputValue())
      await raise.click()
      await expect(box).toHaveValue(String(before + 1))
      await expect(ticket.getByTestId('ticket-summary')).toHaveText(new RegExp(`^BUY ${before + 1} SBIN · `))
      expect(await ticketCuts(ticket), 'parts of the ticket that are cut').toEqual([])
      await info.attach(`ticket-share-${screen.width}`, {
        body: await page.screenshot(),
        contentType: 'image/png',
      })
      await closeTicket(page, ticket)
      expect(orders, 'no order was sent').toEqual([])
    })
  })
}

// E47: on 30 Dec 2026 the owner placed a target at the price the ticket opened with. His phone's
// browser, with its bars, left the page 384 x 636; the ticket showed down to the price type, and
// nothing said that a price box followed.
for (const screen of [
  { name: '384 x 636', width: 384, height: 636, larger: false, both: true },
  { name: '360 x 636', width: 360, height: 636, larger: false, both: true },
  { name: '360 x 560 with Larger text', width: 360, height: 560, larger: true, both: false },
]) {
  test.describe(`the ticket's price boxes, ${screen.name} (E47)`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      hasTouch: true,
      isMobile: true,
    })

    test('a limit and a stop show theirs without a scroll, or name the one that is below', async ({
      page,
    }, info) => {
      if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      const { orders } = await serve(page)
      const ticket = await openTicket(page, /^NIFTY 25900 CE/)
      const type = async (name: string) => {
        await ticket.getByTestId('ticket-body').evaluate((body) => body.scrollTo(0, 0))
        await ticket.getByRole('combobox', { name: 'Price Type' }).click()
        await page.getByRole('option', { name, exact: true }).click()
        await ticket.getByTestId('ticket-body').evaluate((body) => body.scrollTo(0, 0))
      }
      const price = ticket.getByRole('spinbutton', { name: 'Price', exact: true })
      const trigger = ticket.getByRole('spinbutton', { name: 'Trigger Price' })
      const below = ticket.getByTestId('ticket-more-below')
      const seen = async (name: string) =>
        info.attach(`ticket-${name}-${screen.width}x${screen.height}`, {
          body: await page.screenshot(),
          contentType: 'image/png',
        })

      await type('Limit')
      if (screen.both) {
        await expect(price).toBeInViewport({ ratio: 1 })
        await expect(below).toHaveCount(0)
      } else {
        await expect(below).toHaveText('Price is below')
        await seen('below')
        await below.click()
        await expect(price).toBeInViewport({ ratio: 1 })
        await expect(below).toHaveCount(0)
      }
      await seen('limit')

      await type('SL-L')
      if (screen.both) {
        await expect(trigger).toBeInViewport({ ratio: 1 })
        await expect(price).toBeInViewport({ ratio: 1 })
        await expect(below).toHaveCount(0)
      } else {
        // The trigger is named before the price; brought up, it stands clear of the line.
        await expect(below).toHaveText('Trigger price is below')
        await below.click()
        await expect(trigger).toBeInViewport({ ratio: 1 })
        await expect(ticket.getByText('Trigger price is below')).toHaveCount(0)
      }
      const [first, second] = [await trigger.boundingBox(), await price.boundingBox()]
      expect((first as DOMRect).y, 'the trigger comes before the price').toBeLessThan((second as DOMRect).y)
      await seen('stop')
      expect(await ticketCuts(ticket), 'parts of the ticket that are cut').toEqual([])
      await expect(ticket.getByTestId('ticket-summary')).toBeInViewport({ ratio: 1 })
      await expect(ticket.getByRole('button', { name: 'Place BUY Order' })).toBeInViewport({ ratio: 1 })
      await closeTicket(page, ticket)
      expect(orders, 'no order was sent').toEqual([])
    })
  })
}
