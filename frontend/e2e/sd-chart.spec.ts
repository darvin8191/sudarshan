/**
 * The phone chart at 360 x 800, and on its side at 800 x 360 (M4.15, C14),
 * in a real browser with the real chart engine. Nothing reaches a server:
 * every REST answer is a fixture here, and OpenAlgo's market-data proxy is
 * played from frames built with the tick tape's builders
 * (`src/test/tickTape.ts`), all synthesised, none recorded. The page's clock
 * is Tuesday 20 October 2026 in India, a trading day.
 *
 * Each state of the screen (open, closed, reconnecting, lapsed login, and the
 * sheets) asserts what the design asks of every phone screen: no sideways
 * page scroll; every control at least 48 x 48 CSS px; the freshness words for
 * the state, and "Real-time" never without ticks; up and down told by a sign
 * or an arrow and not by colour alone, and text that keeps its contrast. A
 * screenshot of each is kept for the owner's eye.
 *
 * The cost run plays ticks every 250 ms into as many studies as the phone
 * chart takes (`MAX_STUDIES`), the costliest of them, two in panes of their
 * own, with the CPU throttled four times, upright and on its side: no long
 * task over 50 ms after load, and the frame interval's p95 under 34 ms. A
 * tripwire, not the truth: the truth is the owner's phone. It failed at five,
 * which is why the cap is three. On a busy machine it fails with no studies
 * at all; SD_COST_STUDIES=0 runs that baseline to compare.
 *
 * Chromium only (touch and throttling go through its DevTools protocol):
 *   npx playwright test e2e/sd-chart.spec.ts --project=chromium
 * Measure the cost run on a production build, not the development server,
 * which draws every component twice and checks as it goes: `npm run build`,
 * then `npx vite preview --port 5173`, which Playwright then uses as it is.
 */
import AxeBuilder from '@axe-core/playwright'
import { expect, type Locator, type Page, test, type WebSocketRoute } from '@playwright/test'
import { MAX_STUDIES } from '../src/sudarshan/chart/phoneStudies'
import { textHash } from '../src/sudarshan/charts/docSync'
import { depthFrame } from '../src/test/tickTape'
import { notHere, watchUnrouted } from './sd-routes'
import { ticketCuts } from './sd-ticket'

test.skip(({ browserName }) => browserName !== 'chromium', 'touch and throttling are Chromium only')

/** Epoch milliseconds for a time of day in India on Tuesday 20 October 2026. */
const ist = (h: number, m: number, s = 0, day = 20) =>
  Date.UTC(2026, 9, day, h, m, 0) + Math.round(s * 1000) - 19_800_000

const SYMBOL = 'SBIN'
const EXCHANGE = 'NSE'

/** A seeded walk, so every run draws the same candles. */
function walk(seed: number) {
  let state = seed >>> 0
  return () => {
    state = (state + 0x6d2b79f5) >>> 0
    let t = state
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4_294_967_296
  }
}

const TRADING_DAYS = [13, 14, 15, 16, 19, 20]

/** History as the exchange would hold it up to `untilMs`: five sessions and today. */
function history(interval: string, untilMs: number) {
  const step = { '1m': 60, '3m': 180, '5m': 300, '15m': 900, '1h': 3600 }[interval]
  const random = walk(812)
  let price = 812.4
  const rows: Array<Record<string, number>> = []
  const push = (time: number) => {
    const open = price
    const move = (random() - 0.5) * 2.4
    const close = Math.round((open + move) * 20) / 20
    const high = Math.max(open, close) + Math.round(random() * 0.8 * 20) / 20
    const low = Math.min(open, close) - Math.round(random() * 0.8 * 20) / 20
    price = close
    rows.push({
      timestamp: time,
      open,
      high,
      low,
      close,
      volume: 20_000 + Math.round(random() * 60_000),
    })
  }
  if (!step) {
    for (let d = 1; d <= 20; d++) {
      const weekday = new Date(Date.UTC(2026, 9, d)).getUTCDay()
      if (weekday !== 0 && weekday !== 6) push(Date.UTC(2026, 9, d) / 1000 - 19_800)
    }
    return rows
  }
  for (const day of TRADING_DAYS)
    for (let t = ist(9, 15, 0, day) / 1000; t < ist(15, 30, 0, day) / 1000; t += step) {
      if (t * 1000 > untilMs) return rows
      push(t)
    }
  return rows
}

const json = (body: unknown) => ({
  status: 200,
  contentType: 'application/json',
  body: JSON.stringify(body),
})

interface Fixture {
  /** The page's clock when it opens. */
  now: number
  /** Today's Upstox login has lapsed. */
  lapsed?: boolean
  /**
   * `fake` (the default): Playwright's clock, which the test runs. `shifted`:
   * only the date is moved to `now`, and timers, frames and paints run in real
   * time, as the cost run needs.
   */
  clock?: 'fake' | 'shifted'
  /** The books and alerts the chart's lines are read from (C5); empty books when left out. */
  books?: { positions: unknown[]; orders: unknown[]; alerts?: unknown[] }
  /** Analyze mode is on: the books are the sandbox's. */
  analyze?: boolean
}

/** A request an action of a chart line made: its path and what it carried. */
interface Sent {
  path: string
  body: Record<string, unknown>
}

/** The page's date moved to `target`, with every timer left real. */
function shiftDate(target: number) {
  const RealDate = Date
  const delta = target - RealDate.now()
  class ShiftedDate extends RealDate {
    constructor(...args: unknown[]) {
      super(...((args.length ? args : [RealDate.now() + delta]) as [number]))
    }
    static now() {
      return RealDate.now() + delta
    }
  }
  globalThis.Date = ShiftedDate as DateConstructor
}

/**
 * Every address that places, changes or cancels an order (v0.13.0 review L9): each call to one is
 * counted in `sent`, and none is ever answered with success by a default. The three the chart's
 * line sheet sends on purpose have their own answers below.
 */
const ORDER_ADDRESSES = [
  'placeorder',
  'placesmartorder',
  'basketorder',
  'splitorder',
  'modifyorder',
  'cancelorder',
  'cancelallorder',
  'closeposition',
  'optionsorder',
  'optionsmultiorder',
  'placegttorder',
  'modifygttorder',
  'cancelgttorder',
  'close_all_positions',
  'cancel_all_orders',
]
/** The line sheet's own calls, which the tests of the sheet expect and count themselves. */
const SHEET_ADDRESSES = ['close_position', 'cancel_order', 'modify_order']

/** GA12: a request to the app's server that no fixture here answers fails the test. */
const routes = watchUnrouted()

/**
 * Read by the phone chart or its order ticket and left unanswered here on purpose, as before;
 * listed so that a new read fails. A test that serves one of them itself registers after this.
 */
const LEFT_UNANSWERED = [
  '/admin/api/holidays',
  '/sudarshan/charts/api/state',
  '/sudarshan/journal/api/charges/estimate',
  '/sudarshan/risk/state',
  '/sudarshan/signals/api/state',
]
/** The catch-all and the paths above, before every other route of a page, once. */
async function lastResort(page: Page) {
  if (!(await routes.catchUnrouted(page))) return
  for (const path of LEFT_UNANSWERED)
    await page.route(`**${path}*`, (route) => route.fulfill(notHere()))
}

/** What the test in hand caught: order calls, and requests to any host but this machine. */
let caught: { sent: Sent[]; outside: string[] } = { sent: [], outside: [] }
test.beforeEach(() => {
  caught = { sent: [], outside: [] }
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
  expect(
    caught.sent.filter((call) => !SHEET_ADDRESSES.includes(call.path)).map((call) => call.path),
    'an order call no test asked for'
  ).toEqual([])
})

/** Every request the phone chart makes, answered here; the proxy's socket handed back. */
async function serve(
  page: Page,
  fixture: Fixture
): Promise<{ proxy: () => WebSocketRoute; sockets: () => number; sent: Sent[] }> {
  const sockets: WebSocketRoute[] = []
  const sent = caught.sent
  const outside = caught.outside
  // Nothing leaves this machine: any other host is refused and listed.
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => {
      outside.push(route.request().url())
      return route.abort()
    }
  )
  // Registered before every route below, so each of them wins over it.
  await lastResort(page)
  // The pages' own exit, cancel and modify calls: answered here, never sent anywhere (C6).
  for (const path of SHEET_ADDRESSES)
    await page.route(`**/${path}`, (route) => {
      sent.push({ path, body: route.request().postDataJSON() as Record<string, unknown> })
      return route.fulfill(json({ status: 'success', orderid: 'X9', data: { orderid: 'X9' } }))
    })
  for (const path of ['close_all_positions', 'cancel_all_orders'])
    await page.route(`**/${path}`, (route) => {
      sent.push({ path, body: (route.request().postDataJSON() ?? {}) as Record<string, unknown> })
      return route.fulfill({
        ...json({ status: 'error', message: 'This is a test: no order was sent.' }),
        status: 400,
      })
    })
  await page.route('**/sudarshan/alerts/api/state', (route) =>
    route.fulfill(
      json({
        status: 'success',
        data: { enabled: true, alerts: fixture.books?.alerts ?? [], groups: [] },
      })
    )
  )
  // The owner's own chart indicators, which OpenAlgo lists from strategies/indicators: none here.
  await page.route('**/custom-indicators/**', (route) => route.fulfill(json([])))
  if (fixture.clock === 'shifted') await page.addInitScript(shiftDate, fixture.now)
  else await page.clock.install({ time: fixture.now })
  // The app's own push connection (order updates), long-polling: a handshake,
  // the namespace joined, then a poll the server simply holds.
  let polls = 0
  await page.route('**/socket.io/**', async (route) => {
    const url = new URL(route.request().url())
    if (route.request().method() === 'POST') return route.fulfill({ body: 'ok' })
    if (!url.searchParams.get('sid'))
      return route.fulfill({
        body: `0${JSON.stringify({ sid: 's1', upgrades: [], pingInterval: 600_000, pingTimeout: 600_000, maxPayload: 1_000_000 })}`,
      })
    if (polls++ === 0) return route.fulfill({ body: '40{"sid":"n1"}' })
    // Held, as a server holds a poll with nothing to say.
  })
  await page.route('**/auth/session-status*', (route) =>
    route.fulfill(
      json({
        status: 'success',
        authenticated: true,
        logged_in: true,
        user: 'owner',
        broker: 'upstox',
        api_key: 'test-key',
        broker_session_expired: fixture.lapsed === true,
        active_sessions: 1,
      })
    )
  )
  await page.route('**/auth/csrf-token', (route) => route.fulfill(json({ csrf_token: 'token' })))
  await page.route('**/auth/analyzer-mode', (route) =>
    route.fulfill(
      json({
        status: 'success',
        data: {
          analyze_mode: fixture.analyze === true,
          mode: fixture.analyze ? 'analyze' : 'live',
        },
      })
    )
  )
  await page.route('**/api/broker/capabilities', (route) =>
    route.fulfill(json({ status: 'success', data: { broker_type: 'stock', broker_name: 'upstox' } }))
  )
  await page.route('**/api/websocket/apikey', (route) =>
    route.fulfill(json({ status: 'success', api_key: 'test-key' }))
  )
  // A host that resolves nowhere: the socket is answered here and never leaves the browser.
  await page.route('**/api/websocket/config', (route) =>
    route.fulfill(json({ status: 'success', websocket_url: 'ws://proxy.invalid/proxy' }))
  )
  await page.route('**/admin/api/timings', (route) =>
    route.fulfill(
      json({
        status: 'success',
        data: ['NSE', 'BSE', 'NFO', 'BFO'].map((exchange) => ({
          exchange,
          start_offset: 33_300_000,
          end_offset: 55_800_000,
        })),
      })
    )
  )
  await page.route('**/sudarshan/session/instrument*', (route) =>
    route.fulfill(
      json({ status: 'success', data: { day: '2026-10-20', stops_at: null, closing: null } })
    )
  )
  await page.route('**/api/v1/**', async (route) => {
    const path = new URL(route.request().url()).pathname.replace('/api/v1/', '')
    const body = (route.request().postDataJSON() ?? {}) as Record<string, string>
    // An order address: counted, and refused in a trader's words, never answered as placed.
    if (ORDER_ADDRESSES.includes(path)) {
      sent.push({ path, body })
      return route.fulfill({
        ...json({ status: 'error', message: 'This is a test: no order was sent.' }),
        status: 400,
      })
    }
    switch (path) {
      case 'positionbook':
        return route.fulfill(json({ status: 'success', data: fixture.books?.positions ?? [] }))
      case 'orderbook':
        return route.fulfill(
          json({ status: 'success', data: { orders: fixture.books?.orders ?? [], statistics: {} } })
        )
      // TD2: the expiry days the master lists, nearest first (an expired contract's offer).
      case 'expiry':
        return route.fulfill(json({ status: 'success', data: ['27-OCT-26', '03-NOV-26'] }))
      case 'symbol':
        return route.fulfill(
          json({
            status: 'success',
            data: { name: 'STATE BANK OF INDIA', lotsize: 1, tick_size: 0.05 },
          })
        )
      case 'intervals':
        return route.fulfill(
          json({
            status: 'success',
            data: {
              seconds: [],
              minutes: ['1m', '2m', '3m', '5m', '10m', '15m', '30m'],
              hours: ['1h', '2h', '3h', '4h'],
              days: ['D'],
              weeks: ['W'],
              months: ['M'],
            },
          })
        )
      case 'history': {
        const rows = history(body.interval, fixture.now)
        // A contract's history carries its open interest.
        const oi = body.exchange === 'NFO'
        return route.fulfill(
          json({ status: 'success', data: oi ? rows.map((r, i) => ({ ...r, oi: 1_100_000 + i * 650 })) : rows })
        )
      }
      case 'quotes':
        // The last trade the history holds at the page's time, as Upstox's quote would say.
        return route.fulfill(
          json({
            status: 'success',
            data: { ltp: Number(history('5m', fixture.now).at(-1)?.close), prev_close: PREV_CLOSE, volume: 4_210_000 },
          })
        )
      case 'depth':
        // The order ticket's own snapshot of the book.
        return route.fulfill(
          json({
            status: 'success',
            data: {
              ltp: LAST,
              prev_close: PREV_CLOSE,
              bids: [{ price: LAST - 0.05, quantity: 1_240 }],
              asks: [{ price: LAST, quantity: 860 }],
            },
          })
        )
      // Read by the chart or its ticket; this account has no funds line, margin or holiday here.
      case 'funds':
      case 'margin':
      case 'market/holidays':
        return route.fulfill(json({ status: 'success', data: [] }))
      default:
        return routes.refuse(route)
    }
  })
  /** The levels of depth of each subscribe, in order. */
  const asked: number[] = []
  await page.routeWebSocket(/\/proxy$/, (ws) => {
    sockets.push(ws)
    ws.onMessage((raw) => {
      const message = JSON.parse(String(raw)) as Record<string, unknown>
      if (message.action === 'subscribe') asked.push(Number(message.depth))
      if (message.action === 'authenticate') ws.send(JSON.stringify({ type: 'auth', status: 'success' }))
      else if (message.action === 'ping')
        // The server's clock agrees with the page's.
        ws.send(
          JSON.stringify({
            type: 'pong',
            status: 'success',
            server_timestamp: Number(message.timestamp),
            client_timestamp: message.timestamp,
            _pingId: message._pingId,
          })
        )
    })
  })
  return {
    proxy: () => {
      const socket = sockets.at(-1)
      if (!socket) throw new Error('the page has not opened the proxy socket')
      return socket
    },
    sockets: () => sockets.length,
    sent,
    asked,
  }
}

/** Where the five-minute history leaves the price when the page opens, and yesterday's close. */
const LAST = Number(history('5m', ist(10, 0, 30)).at(-1)?.close)
const PREV_CLOSE = Number(history('D', ist(10, 0, 30)).at(-2)?.close)

interface Instrument {
  symbol: string
  exchange: string
  oi?: number
}

/** One frame from the exchange at `at` (the page's milliseconds), the i-th of a run. */
function frame(i: number, at: number, instrument: Instrument) {
  const price = Math.round((LAST + [0.05, -0.1, 0.15][i % 3] * Math.min(i, 9)) * 100) / 100
  return JSON.stringify(
    depthFrame(instrument.symbol, instrument.exchange, {
      ltp: price,
      at,
      tradeAt: at - 120,
      volume: 4_210_000 + i * 150,
      ltq: 150,
      prevClose: PREV_CLOSE,
      bid: { price: Math.round((price - 0.05) * 100) / 100, quantity: 1_240 },
      ask: { price, quantity: 860 },
      ...(instrument.oi ? { oi: instrument.oi + i * 650 } : {}),
    })
  )
}

const STOCK: Instrument = { symbol: SYMBOL, exchange: EXCHANGE }

/** Ticks from the exchange, one every `every` ms of the page's fake clock. */
async function tick(
  page: Page,
  proxy: WebSocketRoute,
  from: number,
  count: number,
  every = 1000,
  instrument = STOCK
) {
  for (let i = 0; i < count; i++) {
    proxy.send(frame(i, from + i * every, instrument))
    await page.clock.runFor(every)
  }
}

/** The price header, or the strip on its side. */
const price = (page: Page) => page.getByRole('region', { name: 'Price' })

/** Open the chart and hide the development build's query devtools, which are not the app. */
async function open(page: Page, path = `/chart/${EXCHANGE}/${SYMBOL}`) {
  await page.goto(path)
  await expect(page.getByTestId('phone-chart')).toBeVisible()
  await page.addStyleTag({ content: '.tsqd-parent-container { display: none !important; }' })
}

/**
 * The proxy socket once the page has opened it. The chart opens it only after its two settings
 * reads come back, in real time whatever the page's clock says, so a test that waited on
 * something drawn from local storage alone (the indicators button) must wait for the socket too.
 */
async function socketOpened(served: { proxy: () => WebSocketRoute; sockets: () => number }) {
  await expect.poll(served.sockets, { message: 'the page opened the proxy socket' }).toBeGreaterThan(0)
  return served.proxy()
}

/**
 * What every phone screen promises, checked in one state of the chart. `apart`: a part whose
 * colour the test has checked itself against its own words and mark (a ticket's outcome line).
 */
async function checkScreen(page: Page, apart: string | null = null) {
  const width = await page.evaluate(() => ({
    scroll: document.documentElement.scrollWidth,
    client: document.documentElement.clientWidth,
  }))
  expect(width.scroll, 'no sideways page scroll').toBeLessThanOrEqual(width.client)
  const small = await page.evaluate(() =>
    [...document.querySelectorAll('button, a[href], [role="switch"], input, select')]
      .filter((el) => {
        const box = el.getBoundingClientRect()
        const style = getComputedStyle(el)
        if (box.width === 0 && box.height === 0) return false
        if (style.visibility === 'hidden' || style.display === 'none') return false
        if (el.closest('.tsqd-parent-container')) return false
        // A control inside a 48 px label row counts by the row it sits in.
        const row = el.closest('label')?.getBoundingClientRect()
        const w = Math.max(box.width, row?.width ?? 0)
        const h = Math.max(box.height, row?.height ?? 0)
        return w < 47.5 || h < 47.5
      })
      .map((el) => `${el.tagName} "${(el.getAttribute('aria-label') ?? el.textContent ?? '').trim()}"`)
  )
  expect(small, 'every control at least 48 x 48').toEqual([])
  // Up and down are told by a sign or an arrow as well as by colour.
  const bare = await page.evaluate((apart) =>
    [...document.querySelectorAll('[class*="var(--up)"], [class*="var(--down)"]')]
      .filter((el) => !(apart && el.closest(apart)))
      .filter((el) => /\d/.test(el.textContent ?? ''))
      .filter((el) => !/[+−]/.test(el.textContent ?? '') && !el.querySelector('svg[data-direction]'))
      .map((el) => (el.textContent ?? '').trim()),
    apart
  )
  expect(bare, 'an up or down figure with neither a sign nor an arrow').toEqual([])
  // Text keeps its contrast in every state, a grey price and a quiet book included.
  const contrast = await new AxeBuilder({ page })
    .withRules(['color-contrast', 'link-in-text-block'])
    .exclude('.tsqd-parent-container')
    .analyze()
  expect(
    contrast.violations.flatMap((v) => v.nodes.map((n) => `${v.id}: ${n.target.join(' ')}`)),
    'text that loses its contrast, or a link told by colour alone'
  ).toEqual([])
}

/**
 * The order ticket held to the phone rules (v0.13.0 review H1 and M2): the order said in one line
 * beside Place, on screen whatever the body has scrolled to; every control 48 x 48, named, with
 * its contrast; the side from the buy and sell tokens, and a word beside it.
 */
async function checkTicket(page: Page, ticket: Locator, held: string, tag: string) {
  // v0.16.0 phone review H2: nothing in it is cut, at either text size.
  expect(await ticketCuts(ticket), `${tag}: parts of the ticket that are cut`).toEqual([])
  const priceText = Number(held.replaceAll(',', '')).toFixed(2)
  const side = (await ticket.getByRole('button', { name: /^Place (BUY|SELL) Order$/ }).textContent())?.split(' ')[1]
  const line = ticket.getByTestId('ticket-summary')
  await expect(line).toHaveText(`${side} 1 SBIN · LIMIT ${priceText} · CNC`)
  await expect(line).toBeInViewport({ ratio: 1 })
  const place = ticket.getByRole('button', { name: `Place ${side} Order` })
  await expect(place).toBeInViewport({ ratio: 1 })
  await expect(ticket.getByRole('button', { name: 'Cancel' })).toBeInViewport({ ratio: 1 })
  const fill = await place.evaluate((el, token) => {
    const probe = document.createElement('i')
    probe.style.backgroundColor = `var(${token})`
    el.append(probe)
    const wanted = getComputedStyle(probe).backgroundColor
    probe.remove()
    return { got: getComputedStyle(el).backgroundColor, wanted }
  }, side === 'BUY' ? '--buy-solid' : '--sell-solid')
  expect(fill.got, `${tag}: Place takes the side's token`).toBe(fill.wanted)
  for (const name of ['Price Type', 'Product', 'Exchange'])
    await expect(ticket.getByRole('combobox', { name })).toHaveCount(1)
  await expect(ticket.getByRole('group', { name: 'Action' })).toHaveCount(1)
  await expect(ticket.getByRole('button', { name: 'Close' })).toHaveCount(1)
  // The price is reachable, and the line stays where it is while the body scrolls to it.
  await ticket.getByRole('spinbutton', { name: 'Price', exact: true }).scrollIntoViewIfNeeded()
  await expect(ticket.getByRole('spinbutton', { name: 'Price', exact: true })).toBeInViewport({ ratio: 1 })
  await expect(line).toBeInViewport({ ratio: 1 })
  const controls = await ticket.evaluate((dialog) =>
    [...dialog.querySelectorAll('button, a[href], [role="switch"], [role="combobox"], input, select')]
      .filter((el) => {
        const box = el.getBoundingClientRect()
        if (box.width === 0 && box.height === 0) return false
        return box.width < 47.5 || box.height < 47.5
      })
      .map((el) => `${el.tagName} "${(el.getAttribute('aria-label') ?? el.textContent ?? '').trim()}"`)
  )
  expect(controls, `${tag}: every control of the ticket at least 48 x 48`).toEqual([])
  await checkScreen(page)
}

/**
 * The ticket's first fields on its first screen, upright, in their order: side, quantity, price
 * type, product, price. As many as the screen holds (v0.16.0 phone review H2): all five on a
 * 360 x 800 phone at either text size, and since E47 on a 320 x 640 one, where the title lets its
 * "Place Order -" go and the rows stand closer. With Larger text there the first four are whole
 * (v0.17.0 verification V5, test day V5): the price is reached by scrolling or by its pill, and the
 * line beside Place says every one of them.
 */
async function checkFirstScreen(page: Page, ticket: Locator) {
  const height = page.viewportSize()?.height ?? 800
  const width = page.viewportSize()?.width ?? 360
  const larger = await page.evaluate(() => document.documentElement.dataset.text === 'large')
  // V5, E47: the lead is read, not shown, on a screen below 48rem in width and height, and below
  // 360 px with Larger text.
  const lead = (await ticket.locator('.sd-ticket-lead').boundingBox()) as DOMRect
  if (height < 768 || (larger && width < 360))
    expect(lead.width, 'the title lead is off the screen').toBeLessThanOrEqual(1)
  else expect(lead.width, 'the title lead is shown').toBeGreaterThan(1)
  const body = (await ticket.getByTestId('ticket-body').boundingBox()) as DOMRect
  const end = body.y + body.height
  const fields = [
    ticket.getByRole('button', { name: 'SELL', exact: true }),
    ticket.getByRole('spinbutton', { name: 'Quantity' }),
    ticket.getByRole('combobox', { name: 'Price Type' }),
    ticket.getByRole('combobox', { name: 'Product' }),
    ticket.getByRole('spinbutton', { name: 'Price', exact: true }),
  ]
  const whole = height >= 800 || !larger ? 5 : 4
  for (const field of fields.slice(0, whole)) {
    const box = (await field.boundingBox()) as DOMRect
    expect(box.y, 'starts inside the body').toBeGreaterThanOrEqual(body.y - 0.5)
    expect(box.y + box.height, 'ends inside the body').toBeLessThanOrEqual(end + 0.5)
  }
}

/** The chart's freshness words, and "Real-time" nowhere unless ticks are arriving. */
async function checkFresh(page: Page, words: string | RegExp, ticking = false) {
  await expect(page.getByTestId('phone-chart').locator('[data-feed]').first()).toHaveText(words)
  if (!ticking) await expect(page.getByText('Real-time', { exact: true })).toHaveCount(0)
}

/**
 * What just opened, past the half second it takes no tap (`openGuard.ts`) and
 * looks it. The page draws it on the browser's own clock, so the test's clock
 * runs on only once it is there.
 */
async function settled(page: Page, opened: Locator) {
  await expect(opened).toBeVisible()
  await page.clock.runFor(600)
  await expect(page.locator('[data-settling]')).toHaveCount(0)
}

/**
 * N15.1: the chart's settings sheet, opened by a tap at the settings button's own centre with
 * nothing scrolled for it, and past its first half second.
 */
async function openSettings(page: Page) {
  const button = page.getByRole('button', { name: 'Chart settings' })
  const box = (await button.boundingBox()) as DOMRect
  const centre = { x: box.x + box.width / 2, y: box.y + box.height / 2 }
  expect(
    await button.evaluate((el, at) => {
      const hit = document.elementFromPoint(at.x, at.y)
      return hit !== null && (hit === el || el.contains(hit))
    }, centre),
    'what is at the settings button\'s centre is the button'
  ).toBe(true)
  await page.touchscreen.tap(centre.x, centre.y)
  const sheet = page.getByRole('dialog', { name: 'Chart settings' })
  await settled(page, sheet)
  return sheet
}

/** Press and hold a finger at a point of the page until the chart reads the candle under it. */
async function holdAt(page: Page, x: number, y: number) {
  const touch = await page.context().newCDPSession(page)
  await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] })
  // The hold is a timer the press starts (`HOLD_MS`): the step runs it, and the finger stays
  // down until the reading is up, however late the press reached the page.
  await page.clock.runFor(600)
  await expect(page.getByTestId('chart-readout')).toBeVisible()
  await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
  await touch.detach()
}

/** As many studies as the phone chart takes (three), two in panes of their own. */
const FULL = [
  { id: 'ema', settings: { length: 21 } },
  { id: 'rsi', settings: {} },
  { id: 'macd', settings: {} },
].slice(0, MAX_STUDIES)

/** What the phone keeps, put in its storage before the page loads. */
async function keep(page: Page, values: Record<string, unknown>) {
  await page.addInitScript((entries) => {
    for (const [key, value] of entries) localStorage.setItem(key, value)
  }, Object.entries(values).map(([key, value]) => [key, typeof value === 'string' ? value : JSON.stringify(value)]))
}

test.use({
  viewport: { width: 360, height: 800 },
  deviceScaleFactor: 3,
  hasTouch: true,
  isMobile: true,
  // A production build registers a service worker, which would answer requests before the fixtures.
  serviceWorkers: 'block',
  // Fades run on the browser's own clock, not the test's: settled at once, as the app does for
  // a phone set to reduce motion, so a check never reads a sheet half faded in.
  contextOptions: { reducedMotion: 'reduce' },
})

test.describe('the phone chart at 360 x 800', () => {
  test('in a market that is open, ticks arriving; a held price offers Buy and Sell at it', async ({ page }, info) => {
    const served = await serve(page, { now: ist(10, 0, 30) })
    await open(page)
    await expect(page.getByRole('button', { name: 'BUY' })).toBeEnabled()
    // Before the first tick, no word says the prices are live.
    await expect(page.getByText('Real-time', { exact: true })).toHaveCount(0)
    await page.clock.runFor(500)
    await tick(page, await socketOpened(served), ist(10, 0, 31), 6)
    await expect(price(page).locator('[data-feed]')).toHaveText('Real-time')
    await expect(page.getByTestId('chart-change')).toHaveText(/^[+−]₹[\d,.]+ \([+−][\d.]+%\)$/)
    await expect(page.getByTestId('chart-change').locator('[data-direction]')).toHaveCount(1)
    await page.screenshot({ path: info.outputPath('open.png') })
    await checkScreen(page)
    // Hold to read a candle (C10): Buy and Sell at the price under the finger.
    const surface = (await page.getByTestId('chart-surface').boundingBox()) as DOMRect
    await holdAt(page, surface.x + surface.width * 0.5, surface.y + surface.height * 0.55)
    await settled(page, page.getByRole('button', { name: /^Sell at [\d,]+\.\d{2}$/ }))
    await page.screenshot({ path: info.outputPath('held.png') })
    await checkScreen(page)
  })

  test('Sell at a held price: the ticket shows the whole order without scrolling (review H1, M1, M2)', async ({ page }, info) => {
    const served = await serve(page, { now: ist(10, 0, 30) })
    await open(page)
    await expect(page.getByRole('button', { name: 'BUY' })).toBeEnabled()
    await page.clock.runFor(500)
    await tick(page, await socketOpened(served), ist(10, 0, 31), 6)
    const surface = (await page.getByTestId('chart-surface').boundingBox()) as DOMRect
    await holdAt(page, surface.x + surface.width * 0.5, surface.y + surface.height * 0.55)
    const sell = page.getByRole('button', { name: /^Sell at [\d,]+\.\d{2}$/ })
    await settled(page, sell)
    const held = (await sell.textContent())?.replace('Sell at ', '') ?? ''
    await sell.click()
    const ticket = page.getByRole('dialog', { name: 'Place Order - SELL SBIN' })
    // Inside its first half second a press of Place sends nothing. The press is made in the
    // page, in the same turn that sees the ticket still settling, so a slow machine cannot
    // turn it into a press after the half second (which would be an order placed on purpose).
    await expect(ticket).toBeVisible()
    await page.evaluate(() => {
      if (!document.querySelector('[data-settling]')) return
      for (const button of document.querySelectorAll('button'))
        if (button.textContent === 'Place SELL Order') button.click()
    })
    await settled(page, ticket)
    await page.screenshot({ path: info.outputPath('ticket.png') })
    // Upright, the fields themselves are on the first screen, in the body as it opened: as many
    // as the screen holds (all five here; v0.16.0 phone review H2 for smaller screens).
    const body = (await ticket.getByTestId('ticket-body').boundingBox()) as DOMRect
    expect(await ticket.getByTestId('ticket-body').evaluate((el) => el.scrollTop)).toBe(0)
    await checkFirstScreen(page, ticket)
    await checkTicket(page, ticket, held, 'upright')
    // A stop-loss limit adds its trigger: still on the first screen, and in the line.
    await ticket.getByRole('combobox', { name: 'Price Type' }).click()
    await page.getByRole('option', { name: 'SL-L' }).click()
    const trigger = ticket.getByRole('spinbutton', { name: 'Trigger Price' })
    await trigger.fill('800')
    const triggerBox = (await trigger.boundingBox()) as DOMRect
    expect(triggerBox.y + triggerBox.height).toBeLessThanOrEqual(body.y + body.height + 0.5)
    await expect(ticket.getByTestId('ticket-summary')).toContainText(', trigger 800.00 · CNC')
    await page.screenshot({ path: info.outputPath('ticket-sl.png') })
    // A reload does not bring the ticket back: it opens only from a tap (M1).
    await page.reload()
    await expect(page.getByTestId('phone-chart')).toBeVisible()
    await expect(page.getByRole('button', { name: 'BUY' })).toBeEnabled()
    await expect(page.getByRole('dialog')).toHaveCount(0)
  })

  test('in a closed market: closed, when it opens, and the book as the session left it', async ({ page }, info) => {
    await serve(page, { now: ist(16, 30) })
    await open(page)
    await expect(page.getByRole('button', { name: 'BUY' })).toBeEnabled()
    await page.clock.runFor(1500)
    await checkFresh(page, 'Market closed')
    await expect(page.getByTestId('chart-last-tick')).toHaveText(/^Opens /)
    await page.screenshot({ path: info.outputPath('closed.png') })
    await checkScreen(page)
  })

  test('reconnecting when the stream drops, then Real-time again with the next ticks', async ({ page }, info) => {
    const served = await serve(page, { now: ist(10, 0, 30) })
    await open(page)
    await page.clock.runFor(500)
    const first = await socketOpened(served)
    await tick(page, first, ist(10, 0, 31), 3)
    await expect(price(page).locator('[data-feed]')).toHaveText('Real-time')
    await first.close()
    await page.clock.runFor(200)
    await checkFresh(page, /^Reconnecting/)
    await expect(page.getByTestId('depth-strip')).toHaveAttribute('aria-label', /Reconnecting: the book is not current/)
    await page.screenshot({ path: info.outputPath('reconnecting.png') })
    await checkScreen(page)
    // The stream client opens a new socket within a second of the page's clock, and the ticks
    // bring the word back.
    await page.clock.runFor(1_000)
    await expect.poll(served.sockets, { message: 'a new socket after the drop' }).toBe(2)
    await page.clock.runFor(500)
    await tick(page, served.proxy(), await page.evaluate(() => Date.now()), 3)
    await expect(price(page).locator('[data-feed]')).toHaveText('Real-time')
  })

  test("today's Upstox login has lapsed: says so, with no chart and no live word", async ({ page }, info) => {
    await serve(page, { now: ist(10, 0, 30), lapsed: true })
    await page.goto(`/chart/${EXCHANGE}/${SYMBOL}`)
    await page.addStyleTag({ content: '.tsqd-parent-container { display: none !important; }' })
    await expect(page.getByText(/Upstox is not logged in today, so there are no prices/)).toBeVisible()
    await expect(page.getByTestId('chart-surface')).toHaveCount(0)
    await expect(page.getByText('Real-time', { exact: true })).toHaveCount(0)
    await page.screenshot({ path: info.outputPath('lapsed.png') })
    await checkScreen(page)
  })

  test('with the most indicators it takes, two in their own panes, the sheet, search and settings', async ({ page }, info) => {
    await keep(page, { 'sudarshan-chart-studies': FULL })
    const served = await serve(page, { now: ist(10, 0, 30) })
    await open(page)
    await expect(page.getByRole('button', { name: `Indicators ${FULL.length} on the chart` })).toBeVisible()
    await page.clock.runFor(500)
    await tick(page, await socketOpened(served), ist(10, 0, 31), 4)
    await expect(page.getByTestId('study-legend')).toContainText('RSI')
    await page.screenshot({ path: info.outputPath('full.png') })
    await checkScreen(page)
    await page.getByRole('button', { name: `Indicators ${FULL.length} on the chart` }).click()
    await settled(page, page.getByRole('dialog', { name: 'Indicators' }))
    await page.screenshot({ path: info.outputPath('sheet.png') })
    await checkScreen(page)
    await page.getByRole('searchbox').fill('mov')
    await page.screenshot({ path: info.outputPath('search.png') })
    await checkScreen(page)
    await page.getByRole('button', { name: 'Settings for EMA 21 close' }).click()
    const form = page.getByRole('dialog', { name: 'EMA' })
    await settled(page, form)
    await expect(form.getByRole('textbox', { name: 'Length' })).toHaveValue('21')
    await page.screenshot({ path: info.outputPath('settings.png') })
    await checkScreen(page)
  })

  test('a contract: open interest and its change, and the book strip and sheet', async ({ page }, info) => {
    const contract = { symbol: 'NIFTY27OCT2625900CE', exchange: 'NFO', oi: 1_206_500 }
    const served = await serve(page, { now: ist(10, 0, 30) })
    await open(page, `/chart/${contract.exchange}/${contract.symbol}`)
    await page.clock.runFor(500)
    await tick(page, await socketOpened(served), ist(10, 0, 31), 4, 1000, contract)
    await expect(page.getByTestId('chart-oi')).toContainText('since the previous session')
    await expect(page.getByTestId('depth-strip')).toContainText('Bid')
    await page.screenshot({ path: info.outputPath('contract.png') })
    await checkScreen(page)
    await page.getByTestId('depth-strip').click()
    await settled(page, page.getByRole('dialog', { name: 'Market depth' }))
    await page.screenshot({ path: info.outputPath('depth.png') })
    await checkScreen(page)
  })

  test('a contract after its stop on its expiry day: Buy and Sell off, one line says why (v0.25.0)', async ({ page }, info) => {
    // Tue 27 Oct 2026 at 15:35 in India: NIFTY's contract of the day stopped trading at 15:30.
    await serve(page, { now: ist(15, 35, 0, 27) })
    await page.route('**/sudarshan/session/instrument*', (route) =>
      route.fulfill(
        json({ status: 'success', data: { day: '2026-10-27', stops_at: ist(15, 30, 0, 27), closing: null } })
      )
    )
    await open(page, '/chart/NFO/NIFTY27OCT2625900CE')
    await page.clock.runFor(1500)
    await expect(page.getByText('Stopped trading at 15:30', { exact: true })).toBeVisible()
    await expect(page.getByRole('button', { name: 'BUY' })).toBeDisabled()
    await expect(page.getByRole('button', { name: 'SELL' })).toBeDisabled()
    await expect(page.getByTestId('chart-orders-off')).toHaveText(
      'Stopped trading at 15:30 (expiry). Pick a later expiry.'
    )
    await page.screenshot({ path: info.outputPath('stopped.png') })
    await checkScreen(page)
  })

  test('an expired contract: says it expired, builds no chart, and opens the nearest expiry (TD2)', async ({ page }, info) => {
    await serve(page, { now: ist(10, 0, 30) })
    await open(page, '/chart/NFO/NIFTY13OCT2625900CE')
    await expect(page.getByRole('heading', { name: 'Expired on 13 Oct 2026' })).toBeVisible()
    const next = page.getByRole('button', { name: 'NIFTY 27 OCT 25900 CE, Same strike and side, nearest expiry' })
    await expect(next).toBeVisible()
    await expect(page.getByRole('button', { name: 'NIFTY, The index' })).toBeVisible()
    await expect(page.getByText(/Try again|No price yet|ordering is off/)).toHaveCount(0)
    await expect(page.getByTestId('chart-surface')).toHaveCount(0)
    await page.screenshot({ path: info.outputPath('expired.png') })
    await checkScreen(page)
    await next.tap()
    await expect(page).toHaveURL(/\/chart\/NFO\/NIFTY27OCT2625900CE$/)
    await expect(page.getByTestId('chart-surface')).toBeVisible()
  })

  test('keeping the screen on where the phone will not: the switch goes off and says why', async ({ page }, info) => {
    // A browser with the wake lock that refuses it, as one in battery saver does.
    await page.addInitScript(() => {
      Object.defineProperty(navigator, 'wakeLock', {
        configurable: true,
        value: { request: () => Promise.reject(new DOMException('refused', 'NotAllowedError')) },
      })
    })
    await serve(page, { now: ist(10, 0, 30) })
    await open(page)
    const sheet = await openSettings(page)
    const toggle = sheet.getByRole('switch', { name: 'Keep screen on' })
    await toggle.click()
    await expect(toggle).toHaveAttribute('aria-checked', 'false')
    await expect(sheet.getByText('The phone would not keep the screen on.')).toBeVisible()
    await page.screenshot({ path: info.outputPath('wake-refused.png') })
    await checkScreen(page)
  })
})

test.describe('the phone chart on its side, 800 x 360', () => {
  test.use({ viewport: { width: 800, height: 360 } })

  test('one strip, the chart the rest; Buy at a held price opens the ticket at it', async ({ page }, info) => {
    const served = await serve(page, { now: ist(10, 0, 30) })
    await open(page)
    const strip = page.getByTestId('chart-strip')
    await expect(strip.getByRole('button', { name: 'BUY' })).toBeEnabled()
    await expect(page.getByText('Real-time', { exact: true })).toHaveCount(0)
    await page.clock.runFor(500)
    await tick(page, await socketOpened(served), ist(10, 0, 31), 6)
    await expect(strip.locator('[data-feed]')).toHaveText('Real-time')
    await expect(strip.getByTestId('chart-change')).toHaveText(/^[+−]₹[\d,.]+ \([+−][\d.]+%\)$/)
    // The strip is the 48 dp the design gives it, and the chart takes the rest of the height.
    // At least 48: with Larger text its targets grow to 54 (v0.16.0 phone review L6).
    const stripBox = await strip.boundingBox()
    const surfaceBox = await page.getByTestId('chart-surface').boundingBox()
    expect(stripBox?.height ?? 0).toBeGreaterThanOrEqual(48)
    expect(Math.round((surfaceBox?.height ?? 0) + (stripBox?.height ?? 0))).toBe(360)
    await page.screenshot({ path: info.outputPath('sideways.png') })
    await checkScreen(page)

    const surface = surfaceBox as { x: number; y: number; width: number; height: number }
    // Low on the candles, clear of where the reading opens at the top.
    await holdAt(page, surface.x + surface.width * 0.6, surface.y + surface.height * 0.6)
    const buy = page.getByRole('button', { name: /^Buy at [\d,]+\.\d{2}$/ })
    await expect(buy).toBeVisible()
    const held = (await buy.textContent())?.replace('Buy at ', '') ?? ''
    await expect(page.getByTestId('chart-held-price')).toHaveText(held)
    // For its first half second the reading takes no tap: the tail of the hold is not a press.
    await settled(page, buy)
    await page.screenshot({ path: info.outputPath('sideways-held.png') })
    await checkScreen(page)
    await buy.click()
    // The app's own ticket: a limit at the price held, on the product the ticket picks.
    const ticket = page.getByRole('dialog', { name: 'Place Order - BUY SBIN' })
    await settled(page, ticket)
    await expect(ticket.getByRole('combobox', { name: 'Price Type' })).toHaveText('Limit')
    await expect(ticket.getByRole('combobox', { name: 'Product' })).toHaveText('CNC')
    await expect(ticket.getByRole('spinbutton', { name: 'Quantity' })).toBeVisible()
    await expect(ticket.getByRole('spinbutton', { name: 'Price', exact: true })).toHaveValue(
      String(Number(held.replaceAll(',', '')))
    )
    await page.screenshot({ path: info.outputPath('sideways-ticket.png') })
    await checkTicket(page, ticket, held, 'sideways')
  })

  test('with the most indicators it takes, two in their own panes', async ({ page }, info) => {
    await keep(page, { 'sudarshan-chart-studies': FULL })
    const served = await serve(page, { now: ist(10, 0, 30) })
    await open(page)
    await expect(page.getByRole('button', { name: `Indicators, ${FULL.length} on the chart` })).toBeVisible()
    await page.clock.runFor(500)
    await tick(page, await socketOpened(served), ist(10, 0, 31), 4)
    await expect(page.getByTestId('study-legend')).toContainText('MACD')
    await page.screenshot({ path: info.outputPath('sideways-full.png') })
    await checkScreen(page)
  })
})

/**
 * v0.16.0 phone review H2: the ticket on the narrowest phone, and with Larger text, upright and on
 * its side. Larger text cut figures on the right, the title's symbol and Place's label; nothing is
 * cut now, every control stays 48 dp, and the line beside Place, which says the side, quantity,
 * type, price and product, is whole and in view whatever the body has scrolled to. Upright, the
 * fields come first in their order, as many on the first screen as it holds: all five at 360 x
 * 800 at either text size; at 320 x 640 the side, quantity, type and product, whole, with Larger
 * text once the title has let its "Place Order -" go (v0.17.0 verification V5) and the body its
 * top padding (test day V5). The price is reached by scrolling (`checkTicket`).
 */
const LARGER = { 'sudarshan-text': 'large', 'sudarshan-density': 'compact' }
for (const { viewport, larger } of [
  { viewport: { width: 320, height: 640 }, larger: false },
  { viewport: { width: 320, height: 640 }, larger: true },
  { viewport: { width: 640, height: 320 }, larger: false },
  { viewport: { width: 640, height: 320 }, larger: true },
  { viewport: { width: 360, height: 800 }, larger: true },
  { viewport: { width: 800, height: 360 }, larger: true },
]) {
  const upright = viewport.width < viewport.height
  const size = `${viewport.width} x ${viewport.height}${larger ? ', Larger text' : ''}`
  test.describe(`the order ticket at ${size}`, () => {
    test.use({ viewport })

    test('every part of it whole, the order said beside Place', async ({ page }, info) => {
      if (larger) await keep(page, LARGER)
      const served = await serve(page, { now: ist(10, 0, 30) })
      await open(page)
      await expect(page.getByRole('button', { name: 'BUY' }).first()).toBeEnabled()
      await page.clock.runFor(500)
      await tick(page, await socketOpened(served), ist(10, 0, 31), 6)
      const surface = (await page.getByTestId('chart-surface').boundingBox()) as DOMRect
      if (!upright) {
        // L6: the strip is at least 48 dp at either text size, and the chart takes the rest.
        const strip = (await page.getByTestId('chart-strip').boundingBox()) as DOMRect
        expect(strip.height).toBeGreaterThanOrEqual(48)
        expect(Math.round(surface.height + strip.height)).toBe(viewport.height)
      }
      await holdAt(page, surface.x + surface.width * 0.5, surface.y + surface.height * (upright ? 0.55 : 0.6))
      const side = upright ? 'Sell' : 'Buy'
      const at = page.getByRole('button', { name: new RegExp(`^${side} at [\\d,]+\\.\\d{2}$`) })
      await settled(page, at)
      const held = (await at.textContent())?.replace(`${side} at `, '') ?? ''
      await at.click()
      const ticket = page.getByRole('dialog', { name: `Place Order - ${side.toUpperCase()} SBIN` })
      await settled(page, ticket)
      await page.screenshot({ path: info.outputPath('ticket.png') })
      if (upright) await checkFirstScreen(page, ticket)
      await checkTicket(page, ticket, held, size)
    })
  })
}

/**
 * The cost run's studies: the costliest the common list offers, in the order
 * of their cost per tick (measured: VWAP, RSI and MACD, then Supertrend and
 * EMA), as many as the phone chart takes, or the first SD_COST_STUDIES of
 * them (0 is the same run with none, the baseline to compare with).
 */
const COSTLIEST = ['vwap', 'rsi', 'macd', 'supertrend', 'ema'].map((id) => ({ id, settings: {} }))
const COST_STUDIES = COSTLIEST.slice(0, Number(process.env.SD_COST_STUDIES ?? MAX_STUDIES))

/** The 95th percentile of a list of numbers. */
const p95 = (values: number[]) => {
  const sorted = [...values].sort((a, b) => a - b)
  return sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))] ?? 0
}


/**
 * Lines and their sheet (M4.7, C5 and C6): a long position, its stop below and a price alert
 * above, read from fixtures. Every exit, cancel and modify the sheet sends is caught by `serve`
 * and counted: nothing leaves the browser.
 */
const HELD = {
  symbol: SYMBOL,
  exchange: EXCHANGE,
  product: 'MIS',
  quantity: 10,
  average_price: Math.round((LAST - 2) * 20) / 20,
  ltp: LAST,
  pnl: 20,
  pnlpercent: 0.25,
}
const STOP = {
  symbol: SYMBOL,
  exchange: EXCHANGE,
  action: 'SELL',
  quantity: 10,
  price: Math.round((LAST - 5.5) * 20) / 20,
  trigger_price: Math.round((LAST - 5) * 20) / 20,
  pricetype: 'SL',
  product: 'MIS',
  orderid: '261020000000017',
  order_status: 'trigger pending',
  timestamp: '2026-10-20 09:41:51',
}
const WATCH = {
  id: 7,
  version: 2,
  status: 'active',
  status_reason: '',
  kind: 'price',
  symbol: SYMBOL,
  exchange: EXCHANGE,
  instrument_key: 'NSE_EQ|INE062A01020',
  tick_size: '0.05',
  expiry: null,
  params: { op: 'at_or_above', level: String(Math.round((LAST + 4) * 20) / 20) },
  frequency: 'once',
  candle_min: null,
  cooldown_s: 0,
  ends_at: null,
  note: '',
  channels: null,
  created_at: 0,
  updated_at: 0,
  words: { condition: '', meta: '', checks_at: null },
  group_id: null,
  check: null,
  fired_today: 0,
  auction: null,
}
const BOOKS = { positions: [HELD], orders: [STOP], alerts: [WATCH] }

const money = /[+−]₹[\d,]+\.\d{2}/
const label = (page: Page, words: RegExp) =>
  page.getByTestId('chart-lines').getByRole('button', { name: words })

/**
 * Tap the label of the line with these words and wait for its sheet. Lines nearer than a
 * touch target share one, which opens a list first: the line is then picked from it.
 */
async function openLine(page: Page, words: RegExp) {
  await label(page, words).click()
  const sheet = page.getByRole('dialog', { name: SYMBOL })
  await settled(page, sheet)
  const pick = sheet.getByRole('list', { name: 'Lines near this price' })
  if (await pick.count()) {
    await pick.getByRole('button', { name: words }).click()
    await expect(pick).toHaveCount(0)
    await page.clock.runFor(600)
    await expect(page.locator('[data-settling]')).toHaveCount(0)
  }
  return sheet
}

for (const [layout, viewport] of [
  ['upright', { width: 360, height: 800 }],
  ['on its side', { width: 800, height: 360 }],
] as const)
  test.describe(`lines on the phone chart ${layout}, ${viewport.width} x ${viewport.height}`, () => {
    test.use({ viewport })

    test('a position, its stop and an alert as lines with words; Exit and Add from the position', async ({ page }, info) => {
      const served = await serve(page, { now: ist(10, 0, 30), books: BOOKS })
      const { sent } = served
      await open(page)
      await page.clock.runFor(500)
      await tick(page, await socketOpened(served), ist(10, 0, 31), 4)
      const lines = page.getByTestId('chart-lines')
      // Every line says its side or what it is in words, and each kind has its own mark.
      await expect(lines.locator('[data-line]')).toHaveCount(3)
      await expect(lines).toContainText(/Buy 10 @ [\d,]+\.\d{2}/)
      // The stop's trigger and limit are half a rupee apart: one label, the other counted on it.
      await expect(lines).toContainText(/SELL 10 SL trigger [\d,]+\.\d{2}\+1/)
      await expect(lines).toContainText(/Alert ≥ [\d,]+\.\d{2}/)
      // The position's P&L has its sign and its arrow, and has moved off the book's with the ticks.
      const held = lines.locator('[data-line="position:MIS"]')
      await expect(held).toContainText(money)
      await expect(held.locator('svg[data-direction]')).toHaveCount(1)
      // A label stands on its line: higher price, higher on the screen.
      const y = async (id: string) =>
        ((await lines.locator(`[data-line="${id}"]`).boundingBox()) as DOMRect).y
      expect(await y('alert:7')).toBeLessThan(await y('position:MIS'))
      expect(await y('position:MIS')).toBeLessThan(await y(`order:${STOP.orderid}:trigger`))
      await page.screenshot({ path: info.outputPath('lines.png') })
      await checkScreen(page)

      const sheet = await openLine(page, /Buy 10 @/)
      await expect(sheet.getByRole('button', { name: /^Exit(?! part)/ })).toContainText('Sell 10 at market')
      await page.screenshot({ path: info.outputPath('position-sheet.png') })
      await checkScreen(page)
      await sheet.getByRole('button', { name: /^Exit(?! part)/ }).click()
      const confirm = page.getByRole('dialog', { name: /^Exit .*: sell 10 at market\?$/ })
      await settled(page, confirm)
      await page.screenshot({ path: info.outputPath('exit-confirm.png') })
      await checkScreen(page)
      expect(sent, 'nothing is sent before the confirmation').toEqual([])
      await confirm.getByRole('button', { name: 'Exit' }).dblclick()
      await expect(sheet.getByRole('button', { name: /^Exit(?! part)/ })).toContainText('Exit sent')
      await expect(sheet.getByRole('button', { name: /^Exit(?! part)/ })).toBeDisabled()
      expect(sent).toEqual([
        {
          path: 'close_position',
          body: { symbol: SYMBOL, exchange: EXCHANGE, product: 'MIS', expected_mode: 'live' },
        },
      ])

      // Add: the app's own ticket, on the position's side and in its product.
      await sheet.getByRole('button', { name: /^Add/ }).click()
      const ticket = page.getByRole('dialog', { name: `Place Order - BUY ${SYMBOL}` })
      await settled(page, ticket)
      await expect(ticket.getByRole('combobox', { name: 'Product' })).toHaveText('MIS')
      expect(sent).toHaveLength(1)
    })

    test('Stop, Target and Exit part from the position line: the ticket filled in, nothing sent (N9.4)', async ({ page }, info) => {
      // No stop is working: all three are offered.
      const served = await serve(page, { now: ist(10, 0, 30), books: { ...BOOKS, orders: [] } })
      const { sent } = served
      await open(page)
      await page.clock.runFor(500)
      await tick(page, await socketOpened(served), ist(10, 0, 31), 4)
      const sheet = await openLine(page, /Buy 10 @/)
      const three = sheet.locator('[data-action]')
      await expect(three).toHaveText(['Stop', 'Target', 'Exit part'])
      await expect(sheet.getByRole('button', { name: 'Stop' })).toBeEnabled()
      await expect(sheet.locator('[data-cover]')).toHaveText('No stop')
      await page.screenshot({ path: info.outputPath('position-actions.png') })
      await checkScreen(page)
      // Clear of Exit and Add, and of each other.
      const boxes = await sheet
        .locator('[data-action], button[aria-haspopup="dialog"]:not([data-action])')
        .evaluateAll((all) => all.map((el) => ({ name: el.textContent, ...el.getBoundingClientRect().toJSON() })))
      expect(boxes.length).toBeGreaterThanOrEqual(5)
      for (let i = 0; i < boxes.length; i++)
        for (let j = i + 1; j < boxes.length; j++) {
          const [a, b] = [boxes[i], boxes[j]]
          const over = a.left < b.right - 0.5 && b.left < a.right - 0.5 && a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5
          expect(over, `${a.name} over ${b.name}`).toBe(false)
        }

      // A share: the stop is SL-M, 1% under the average, on the tick.
      await sheet.getByRole('button', { name: 'Stop' }).click()
      const ticket = page.getByRole('dialog', { name: `Place Order - SELL ${SYMBOL}` })
      await settled(page, ticket)
      const trigger = Math.floor((HELD.average_price * 0.99) / 0.05 + 1e-6) * 0.05
      await expect(ticket.getByRole('spinbutton', { name: 'Trigger Price' })).toHaveValue(
        String(Number(trigger.toFixed(2)))
      )
      await expect(ticket.getByRole('combobox', { name: 'Price Type' })).toHaveText('SL-M')
      await expect(ticket.getByRole('combobox', { name: 'Product' })).toHaveText('MIS')
      await expect(ticket.getByTestId('ticket-outcome')).toContainText(/this closes 10 for about ₹[\d,.]+ less than you paid\./)
      await page.screenshot({ path: info.outputPath('stop-ticket.png') })
      expect(await ticketCuts(ticket)).toEqual([])
      expect(sent, 'nothing is sent by opening a ticket').toEqual([])
    })

    test('Modify and Cancel from an order line, each sent once', async ({ page }, info) => {
      const served = await serve(page, { now: ist(10, 0, 30), books: BOOKS })
      const { sent } = served
      await open(page)
      await page.clock.runFor(500)
      await tick(page, await socketOpened(served), ist(10, 0, 31), 2)
      // The stop's trigger and limit are half a rupee apart: one target, and a list to pick from.
      await label(page, /SELL 10 SL trigger/).click()
      const sheet = page.getByRole('dialog', { name: SYMBOL })
      await settled(page, sheet)
      await page.screenshot({ path: info.outputPath('pick.png') })
      await checkScreen(page)
      await sheet.getByRole('button', { name: /SELL 10 SL limit/ }).click()
      await settled(page, sheet.getByRole('button', { name: 'Modify' }))
      await sheet.getByRole('button', { name: 'Modify' }).click()
      await settled(page, sheet.getByRole('spinbutton', { name: 'Price', exact: true }))
      await page.screenshot({ path: info.outputPath('modify.png') })
      await checkScreen(page)
      const lower = String(Math.round((STOP.price - 0.5) * 20) / 20)
      await sheet.getByRole('spinbutton', { name: 'Price', exact: true }).fill(lower)
      await sheet.getByRole('button', { name: 'Modify order' }).dblclick()
      await expect(sheet).toHaveCount(0)
      expect(sent).toEqual([
        {
          path: 'modify_order',
          body: {
            orderid: STOP.orderid,
            symbol: SYMBOL,
            exchange: EXCHANGE,
            action: 'SELL',
            product: 'MIS',
            pricetype: 'SL',
            quantity: 10,
            price: Number(lower),
            trigger_price: STOP.trigger_price,
            expected_mode: 'live',
          },
        },
      ])

      await openLine(page, /SELL 10 SL trigger/)
      await sheet.getByRole('button', { name: 'Cancel order' }).click()
      const confirm = page.getByRole('dialog', { name: 'Cancel this order?' })
      await settled(page, confirm)
      await expect(confirm).toContainText('The order stops working at the exchange.')
      await page.screenshot({ path: info.outputPath('cancel-confirm.png') })
      await checkScreen(page)
      await confirm.getByRole('button', { name: 'Cancel order' }).dblclick()
      await expect(sheet.getByRole('button', { name: 'Cancel sent' })).toBeDisabled()
      expect(sent.map((one) => [one.path, one.body.orderid])).toEqual([
        ['modify_order', STOP.orderid],
        ['cancel_order', STOP.orderid],
      ])
    })

    test('in Analyze mode the sheet says its orders go to the sandbox', async ({ page }, info) => {
      const served = await serve(page, { now: ist(10, 0, 30), books: BOOKS, analyze: true })
      await open(page)
      await page.clock.runFor(500)
      await tick(page, await socketOpened(served), ist(10, 0, 31), 2)
      const sheet = await openLine(page, /Buy 10 @/)
      await expect(sheet.getByRole('button', { name: /^Exit(?! part)/ })).toContainText('Sell 10 in the sandbox')
      await expect(sheet.getByRole('button', { name: /^Add/ })).toContainText('in the sandbox')
      await page.screenshot({ path: info.outputPath('analyze-sheet.png') })
      await checkScreen(page)
      await sheet.getByRole('button', { name: /^Exit(?! part)/ }).click()
      const confirm = page.getByRole('dialog', { name: /^Exit .*: sell 10 at market\?$/ })
      await settled(page, confirm)
      await expect(confirm).toContainText('Analyze mode is on, so nothing goes to Upstox.')
    })
  })

/**
 * A position line's stop on the narrowest phones (lane v0240-polish). N14.2 on the chart: with one
 * stop working, Modify stop opens that stop's own modify sheet over the line's sheet (the Orders
 * page's sheet and its call), whole and on screen, and three quick taps send one modify, the body
 * Modify in Orders sends. N14.4 on the chart: Exit with the stop working says the stop stays, and
 * Cancel of the only stop says the position is left with none; each sends what it sent before.
 * Every tap lands at the control's measured centre, with nothing scrolled for it.
 */
const inRupees = (value: number) =>
  `₹${new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value)}`
for (const { viewport, larger } of [
  { viewport: { width: 360, height: 800 }, larger: false },
  { viewport: { width: 320, height: 640 }, larger: true },
]) {
  const size = `${viewport.width} x ${viewport.height}${larger ? ', Larger text' : ''}`
  test.describe(`a position line's stop at ${size} (N14.2, N14.4)`, () => {
    test.use({ viewport })

    /** A tap at a control's centre, as a finger lands: what is there must be the control. */
    async function tapAt(page: Page, control: Locator) {
      const box = (await control.boundingBox()) as DOMRect
      const centre = { x: box.x + box.width / 2, y: box.y + box.height / 2 }
      expect(centre.y, 'the control is on the screen').toBeLessThanOrEqual(viewport.height)
      expect(
        await control.evaluate((el, at) => {
          const hit = document.elementFromPoint(at.x, at.y)
          return hit !== null && (hit === el || el.contains(hit))
        }, centre),
        'what is at the control\'s centre is the control'
      ).toBe(true)
      await page.touchscreen.tap(centre.x, centre.y)
    }

    /** The chart with a long position and its one stop, ticking, the books read. */
    async function chartWithStop(page: Page) {
      if (larger) await keep(page, LARGER)
      const served = await serve(page, { now: ist(10, 0, 30), books: BOOKS })
      await open(page)
      if (larger) await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
      await page.clock.runFor(500)
      await tick(page, await socketOpened(served), ist(10, 0, 31), 2)
      return served
    }

    /** A question whole on the screen, every button 48 dp in it, its lines on what stays uncut. */
    async function wholeOnScreen(page: Page, dialog: Locator) {
      const edge = (await dialog.boundingBox()) as DOMRect
      expect(edge.x).toBeGreaterThanOrEqual(0)
      expect(edge.y).toBeGreaterThanOrEqual(0)
      expect(edge.x + edge.width).toBeLessThanOrEqual(viewport.width + 0.5)
      expect(edge.y + edge.height).toBeLessThanOrEqual(viewport.height + 0.5)
      for (const button of await dialog.getByRole('button').all()) {
        const box = (await button.boundingBox()) as DOMRect
        expect(box.height).toBeGreaterThanOrEqual(48)
        expect(box.y + box.height).toBeLessThanOrEqual(edge.y + edge.height + 0.5)
      }
      for (const line of await dialog.locator('[data-stays]').all())
        expect(await line.evaluate((node) => node.scrollWidth <= node.clientWidth + 1)).toBe(true)
      await checkScreen(page)
    }

    test('Modify stop opens the stop\'s own sheet over the line, whole, and three taps send one modify (N14.2)', async ({ page }, info) => {
      const { sent } = await chartWithStop(page)
      const sheet = await openLine(page, /Buy 10 @/)
      await expect(sheet.getByRole('link', { name: 'Modify stop' })).toHaveCount(0)
      await expect(sheet.getByRole('button', { name: 'Modify stop' })).toBeEnabled()
      await tapAt(page, sheet.getByRole('button', { name: 'Modify stop' }))
      const modify = page.getByRole('dialog', { name: `Modify ${SYMBOL}`, exact: true })
      await settled(page, modify)
      const plus = modify.getByRole('button', { name: 'Trigger price up by 0.05' })
      await expect(plus).toBeEnabled()
      await expect(modify.getByRole('spinbutton', { name: 'Trigger price' })).toHaveValue(String(STOP.trigger_price))
      // Whole and on screen, its title too, every control a 48 dp target inside it.
      expect(await ticketCuts(modify)).toEqual([])
      const edge = (await modify.boundingBox()) as DOMRect
      expect(edge.y).toBeGreaterThanOrEqual(0)
      expect(edge.y + edge.height).toBeLessThanOrEqual(viewport.height + 0.5)
      const title = (await modify.getByRole('heading', { name: `Modify ${SYMBOL}` }).boundingBox()) as DOMRect
      expect(title.y).toBeGreaterThanOrEqual(0)
      for (const control of await modify.locator('button, input').all()) {
        const box = (await control.boundingBox()) as DOMRect
        expect(box.height).toBeGreaterThanOrEqual(48)
        expect(box.width).toBeGreaterThanOrEqual(48)
        expect(box.x).toBeGreaterThanOrEqual(edge.x - 0.5)
        expect(box.x + box.width).toBeLessThanOrEqual(edge.x + edge.width + 0.5)
      }
      // What the new stop would lose is told by its arrow and its words beside the colour. (The
      // whole-screen check below asks every coloured figure for a sign or a chart arrow: this
      // line's arrow is the ticket's own, so the line is checked here and the rest there.)
      const outcome = modify.getByTestId('ticket-outcome')
      await expect(outcome).toHaveText(/^At ₹[\d,]+\.\d{2} this closes 10 for about ₹[\d,]+ less than you paid\.$/)
      await expect(outcome.locator('svg')).toHaveCount(1)
      await page.screenshot({ path: info.outputPath('modify-stop-sheet.png') })
      await checkScreen(page, '[data-testid="ticket-outcome"]')
      // One tick up, then three quick taps with the answer held meanwhile: one modify.
      let release: () => void = () => {}
      const held = new Promise<void>((resolve) => {
        release = resolve
      })
      await page.route('**/modify_order', async (route) => {
        sent.push({ path: 'modify_order', body: route.request().postDataJSON() as Record<string, unknown> })
        await held
        return route.fulfill(json({ status: 'success', orderid: STOP.orderid, data: { orderid: STOP.orderid } }))
      })
      await tapAt(page, plus)
      const send = modify.getByRole('button', { name: 'Modify order' })
      await expect(send).toBeEnabled()
      // Measured before the first tap: the button then reads "Modifying" until the answer.
      const press = (await send.boundingBox()) as DOMRect
      await tapAt(page, send)
      for (let i = 0; i < 2; i++) await page.touchscreen.tap(press.x + press.width / 2, press.y + press.height / 2)
      await expect.poll(() => sent.length).toBe(1)
      release()
      await expect(modify).toHaveCount(0)
      expect(sent).toEqual([
        {
          path: 'modify_order',
          body: {
            orderid: STOP.orderid,
            symbol: SYMBOL,
            exchange: EXCHANGE,
            action: 'SELL',
            product: 'MIS',
            pricetype: 'SL',
            quantity: 10,
            price: STOP.price,
            trigger_price: Number((STOP.trigger_price + 0.05).toFixed(2)),
            expected_mode: 'live',
          },
        },
      ])
      // Back on the position's own sheet, the line still there.
      await expect(page.getByRole('dialog', { name: SYMBOL, exact: true })).toBeVisible()
    })

    test('Exit with the stop working says the stop stays, and sends the same close (N14.4)', async ({ page }, info) => {
      const { sent } = await chartWithStop(page)
      const sheet = await openLine(page, /Buy 10 @/)
      await tapAt(page, sheet.getByRole('button', { name: /^Exit(?! part)/ }))
      const confirm = page.getByRole('dialog', { name: /^Exit .*: sell 10 at market\?$/ })
      await settled(page, confirm)
      await expect(confirm.locator('[data-stays]')).toHaveText(
        `Your stop for 10 (trigger ${inRupees(STOP.trigger_price)}) stays working. Cancel it in Orders after.`
      )
      await page.screenshot({ path: info.outputPath('exit-stop-stays.png') })
      await wholeOnScreen(page, confirm)
      expect(sent, 'nothing is sent before the confirmation').toEqual([])
      await tapAt(page, confirm.getByRole('button', { name: 'Exit' }))
      await expect.poll(() => sent.length).toBe(1)
      expect(sent).toEqual([
        {
          path: 'close_position',
          body: { symbol: SYMBOL, exchange: EXCHANGE, product: 'MIS', expected_mode: 'live' },
        },
      ])
    })

    test('Cancel of the only stop says the position is left with none, and sends the same cancel (N14.4)', async ({ page }, info) => {
      const { sent } = await chartWithStop(page)
      const sheet = await openLine(page, /SELL 10 SL trigger/)
      await tapAt(page, sheet.getByRole('button', { name: 'Cancel order' }))
      const confirm = page.getByRole('dialog', { name: 'Cancel this order?' })
      await settled(page, confirm)
      await expect(confirm.locator('[data-stays]')).toHaveText(
        `This is the only stop on your +10 ${SYMBOL}: once it is cancelled, the position has no stop.`
      )
      await page.screenshot({ path: info.outputPath('cancel-only-stop.png') })
      await wholeOnScreen(page, confirm)
      expect(sent, 'nothing is sent before the confirmation').toEqual([])
      await tapAt(page, confirm.getByRole('button', { name: 'Cancel order' }))
      await expect.poll(() => sent.length).toBe(1)
      expect(sent.map((one) => [one.path, one.body.orderid])).toEqual([['cancel_order', STOP.orderid]])
    })
  })
}

/** A working buy limit three rupees under the last price, with a label to itself (N7). */
const RESTING = {
  symbol: SYMBOL,
  exchange: EXCHANGE,
  action: 'BUY',
  quantity: 10,
  price: Math.round((LAST - 3) * 20) / 20,
  trigger_price: 0,
  pricetype: 'LIMIT',
  product: 'MIS',
  orderid: '261020000000021',
  order_status: 'open',
  timestamp: '2026-10-20 09:52:10',
}
const DRAG_ON = { 'sudarshan-chart-drag-orders': 'on' }
const rupees = (text: string) => [...text.matchAll(/₹([\d,]+\.\d{2})/g)].map((m) => Number(m[1].replace(/,/g, '')))

/**
 * Press a line's label with one finger for longer than the press takes, slide it `dy` pixels
 * and keep the finger down; the caller lifts it. While it is down the page must not scroll.
 */
async function slideLabel(page: Page, target: Locator, dy: number) {
  const box = (await target.boundingBox()) as DOMRect
  const x = box.x + Math.min(box.width / 2, 40)
  const y = box.y + box.height / 2
  const touch = await page.context().newCDPSession(page)
  await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] })
  await page.clock.runFor(300)
  await expect(page.locator('[data-dragging]')).toHaveCount(1)
  for (let step = 1; step <= 5; step++) {
    await touch.send('Input.dispatchTouchEvent', {
      type: 'touchMove',
      touchPoints: [{ x, y: y + (dy * step) / 5 }],
    })
    await page.clock.runFor(50)
  }
  expect(
    await page.evaluate(() => [window.scrollX, window.scrollY, document.documentElement.scrollTop]),
    'the page does not scroll under a sliding finger'
  ).toEqual([0, 0, 0])
  return {
    lift: async () => {
      await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
      await touch.detach()
    },
    cancel: async () => {
      await touch.send('Input.dispatchTouchEvent', { type: 'touchCancel', touchPoints: [] })
      await touch.detach()
    },
  }
}

/** Until a label that was slid stands on its own line again (within 3 px of `y`). */
async function backAt(target: Locator, y: number) {
  await expect
    .poll(async () => Math.abs(((await target.boundingBox()) as DOMRect).y - y), {
      message: 'the label goes back to its line',
    })
    .toBeLessThan(3)
}

for (const [layout, viewport] of [
  ['upright', { width: 360, height: 800 }],
  ['on its side', { width: 800, height: 360 }],
] as const)
  test.describe(`moving an order by sliding its label ${layout}, ${viewport.width} x ${viewport.height} (N7)`, () => {
    test.use({ viewport })

    test('off until turned on: a long press that slides moves nothing and asks nothing', async ({ page }) => {
      const served = await serve(page, { now: ist(10, 0, 30), books: { positions: [], orders: [RESTING] } })
      await open(page)
      await page.clock.runFor(500)
      await tick(page, await socketOpened(served), ist(10, 0, 31), 2)
      const resting = label(page, /BUY 10 LIMIT/)
      await expect(resting).not.toHaveAttribute('data-movable')
      const before = (await resting.boundingBox()) as DOMRect
      const touch = await page.context().newCDPSession(page)
      const at = { x: before.x + 30, y: before.y + before.height / 2 }
      await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [at] })
      await page.clock.runFor(300)
      await touch.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: at.x, y: at.y - 40 }] })
      await page.clock.runFor(100)
      await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
      await touch.detach()
      await page.clock.runFor(600)
      await expect(page.locator('[data-dragging]')).toHaveCount(0)
      await expect(page.getByTestId('move-sheet')).toHaveCount(0)
      expect(served.sent).toEqual([])
      if (layout === 'upright') {
        const sheet = await openSettings(page)
        const toggle = sheet.getByRole('switch', { name: /Move orders by dragging/ })
        await expect(toggle).not.toBeChecked()
        await toggle.click()
        await expect(toggle).toBeChecked()
        await page.goBack()
        await expect(page.getByRole('dialog')).toHaveCount(0)
        await expect(resting).toHaveAttribute('data-movable')
        await expect(resting).toHaveAccessibleName(/press and drag to move the order/)
        expect(await page.evaluate(() => localStorage.getItem('sudarshan-chart-drag-orders'))).toBe('on')
        await checkScreen(page)
      }
    })

    test('a slide asks first; Put back and a cancelled touch send nothing; Modify order sends once', async ({ page }, info) => {
      const fixture: Fixture = { now: ist(10, 0, 30), books: { positions: [], orders: [RESTING] } }
      const served = await serve(page, fixture)
      const { sent } = served
      await keep(page, DRAG_ON)
      await open(page)
      await page.clock.runFor(500)
      await tick(page, await socketOpened(served), ist(10, 0, 31), 2)
      const resting = label(page, /BUY 10 LIMIT/)
      await expect(resting).toHaveAttribute('data-movable')
      await checkScreen(page)
      const start = (await resting.boundingBox()) as DOMRect

      // A cancelled touch: the line goes back, nothing is asked.
      const lost = await slideLabel(page, resting, -30)
      await lost.cancel()
      await page.clock.runFor(400)
      await expect(page.locator('[data-dragging]')).toHaveCount(0)
      await expect(page.getByTestId('move-sheet')).toHaveCount(0)
      // The label is back on its line before the next press reads where it is: read while the
      // chart was still putting it back, the finger landed 30 px above it, on the chart.
      await backAt(resting, start.y)

      // A slide up: the label follows the finger, and lifting asks.
      const held = await slideLabel(page, resting, -30)
      const moved = (await resting.boundingBox()) as DOMRect
      expect(moved.y, 'the label follows its line').toBeLessThan(start.y - 15)
      await page.screenshot({ path: info.outputPath('sliding.png') })
      await held.lift()
      const sheet = page.getByRole('dialog', { name: SYMBOL })
      await settled(page, sheet)
      const question = (await page.getByTestId('move-sheet').locator('p').first().textContent()) ?? ''
      expect(question).toMatch(/^Move BUY 10 LIMIT from ₹[\d,]+\.\d{2} to ₹[\d,]+\.\d{2}\?$/)
      const [from, to] = rupees(question)
      expect(from).toBe(RESTING.price)
      expect(to).toBeGreaterThan(from)
      expect(Math.abs(to * 20 - Math.round(to * 20)), 'on the 0.05 tick').toBeLessThan(1e-6)
      expect(sent, 'nothing is sent before the answer').toEqual([])
      await page.screenshot({ path: info.outputPath('move-question.png') })
      await checkScreen(page)
      await sheet.getByRole('button', { name: 'Put back' }).click()
      await expect(sheet).toHaveCount(0)
      await page.clock.runFor(400)
      expect(sent).toEqual([])
      await backAt(resting, start.y)

      // From its answer on, the order book shows what the modify asked for.
      await page.route('**/modify_order', (route) => {
        const body = route.request().postDataJSON() as Record<string, unknown>
        sent.push({ path: 'modify_order', body })
        fixture.books = { positions: [], orders: [{ ...RESTING, price: body.price }] }
        return route.fulfill(json({ status: 'success', orderid: RESTING.orderid }))
      })
      // Again, and Modify order: the Orders page's own modify, once for a double tap.
      const again = await slideLabel(page, resting, -30)
      await again.lift()
      await settled(page, sheet)
      const [, next] = rupees((await page.getByTestId('move-sheet').locator('p').first().textContent()) ?? '')
      await sheet.getByRole('button', { name: 'Modify order' }).dblclick()
      await expect(sheet).toHaveCount(0)
      expect(sent).toEqual([
        {
          path: 'modify_order',
          body: {
            orderid: RESTING.orderid,
            symbol: SYMBOL,
            exchange: EXCHANGE,
            action: 'BUY',
            product: 'MIS',
            pricetype: 'LIMIT',
            quantity: 10,
            price: next,
            expected_mode: 'live',
          },
        },
      ])
      // The next read of the order book shows the new price: the line is the book's again.
      await page.clock.runFor(1500)
      await expect(resting).not.toContainText('Moving to')
      await expect(resting).toContainText(`BUY 10 LIMIT ${next.toFixed(2)}`)
      await expect(resting).toHaveAttribute('data-movable')
      await checkScreen(page)
      expect(sent).toHaveLength(1)
    })

    test("a stop-limit's trigger takes its limit along; a book that keeps the old price is said", async ({ page }, info) => {
      const served = await serve(page, { now: ist(10, 0, 30), books: { positions: [], orders: [STOP] } })
      const { sent } = served
      await keep(page, DRAG_ON)
      await open(page)
      await page.clock.runFor(500)
      await tick(page, await socketOpened(served), ist(10, 0, 31), 2)
      // Trigger and limit are half a rupee apart: one label, and it slides as the trigger.
      const stop = label(page, /SELL 10 SL trigger/)
      await expect(stop).toHaveAttribute('data-movable')
      const held = await slideLabel(page, stop, 24)
      await held.lift()
      const sheet = page.getByRole('dialog', { name: SYMBOL })
      await settled(page, sheet)
      const question = (await page.getByTestId('move-sheet').locator('p').first().textContent()) ?? ''
      expect(question).toMatch(/^Move the stop of SELL 10: trigger ₹[\d,.]+ to ₹[\d,.]+, limit ₹[\d,.]+ to ₹[\d,.]+\?$/)
      const [trigger, toTrigger, limit, toLimit] = rupees(question)
      expect([trigger, limit]).toEqual([STOP.trigger_price, STOP.price])
      expect(toTrigger).toBeLessThan(trigger)
      expect(Math.round((toTrigger - toLimit) * 100)).toBe(Math.round((trigger - limit) * 100))
      await page.screenshot({ path: info.outputPath('stop-question.png') })
      await checkScreen(page)
      await sheet.getByRole('button', { name: 'Modify order' }).click()
      await expect(sheet).toHaveCount(0)
      expect(sent.map((one) => [one.path, one.body.price, one.body.trigger_price])).toEqual([
        ['modify_order', toLimit, toTrigger],
      ])
      // The book still shows the old trigger after 15 s: the line goes back and the screen says so.
      await page.clock.runFor(16_000)
      await expect(page.getByTestId('trip-notice')).toContainText(
        /Upstox still shows ₹[\d,]+\.\d{2} for this order\. Open Orders to check it\./
      )
      await expect(stop).not.toContainText('Moving to')
      await page.screenshot({ path: info.outputPath('kept-old-price.png') })
      await checkScreen(page)
      expect(sent).toHaveLength(1)
    })

    test('in Analyze mode the question says the order is the sandbox\'s', async ({ page }) => {
      const served = await serve(page, {
        now: ist(10, 0, 30),
        books: { positions: [], orders: [RESTING] },
        analyze: true,
      })
      await keep(page, DRAG_ON)
      await open(page)
      await page.clock.runFor(500)
      await tick(page, await socketOpened(served), ist(10, 0, 31), 2)
      const held = await slideLabel(page, label(page, /BUY 10 LIMIT/), -30)
      await held.lift()
      const sheet = page.getByRole('dialog', { name: SYMBOL })
      await settled(page, sheet)
      await expect(sheet.getByRole('button', { name: /Modify order/ })).toContainText('in the sandbox')
      await expect(sheet).toContainText('Analyze mode is on, so nothing goes to Upstox.')
      await checkScreen(page)
      expect(served.sent).toEqual([])
    })
  })

/**
 * v0.22.0 phone review M1 and M6, on the narrowest phone with Larger text. M6: the sent label ran
 * past the screen's edge ("... sent 10:00:35" was 336 px on 320). M1: a modify whose answer was
 * lost said "Failed to modify order" and left the line movable, though Upstox may have taken it.
 */
test.describe('a moved order at 320 x 640 with Larger text (v0.22.0 M1, M6)', () => {
  test.use({ viewport: { width: 320, height: 640 } })

  /** Slide the resting order up and answer Modify order; the label and the price it asked for. */
  async function move(page: Page, served: Awaited<ReturnType<typeof serve>>) {
    await open(page)
    await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
    await page.clock.runFor(500)
    await tick(page, await socketOpened(served), ist(10, 0, 31), 2)
    const resting = label(page, /BUY 10 LIMIT/)
    await expect(resting).toHaveAttribute('data-movable')
    const held = await slideLabel(page, resting, -30)
    await held.lift()
    const sheet = page.getByRole('dialog', { name: SYMBOL })
    await settled(page, sheet)
    await sheet.getByRole('button', { name: 'Modify order' }).click()
    await expect(sheet).toHaveCount(0)
    return resting
  }

  /** The label whole on the screen: nothing of it past the right edge. */
  async function fits(resting: Locator) {
    const box = (await resting.boundingBox()) as DOMRect
    expect(box.x, 'the label starts on the screen').toBeGreaterThanOrEqual(0)
    expect(box.x + box.width, 'the label ends on the screen').toBeLessThanOrEqual(320)
  }

  test('the sent label fits on the screen', async ({ page }, info) => {
    await keep(page, { ...DRAG_ON, ...LARGER })
    const served = await serve(page, { now: ist(10, 0, 30), books: { positions: [], orders: [RESTING] } })
    const resting = await move(page, served)
    await expect(resting).toContainText(/Moving to ₹[\d,]+\.\d{2} · sent\./)
    await fits(resting)
    await page.screenshot({ path: info.outputPath('moving-320-larger.png') })
    await checkScreen(page)
    expect(served.sent).toHaveLength(1)
  })

  test('a modify whose answer is lost is not confirmed, held as sent, and never sent again', async ({ page }, info) => {
    await keep(page, { ...DRAG_ON, ...LARGER })
    const served = await serve(page, { now: ist(10, 0, 30), books: { positions: [], orders: [RESTING] } })
    const { sent } = served
    await page.route('**/modify_order', (route) => {
      sent.push({ path: 'modify_order', body: route.request().postDataJSON() as Record<string, unknown> })
      return route.abort('timedout')
    })
    const resting = await move(page, served)
    await expect(page.getByText(/No answer came for this change: it may still be going through\./)).toBeVisible()
    await expect(page.getByText(/Failed to modify/)).toHaveCount(0)
    await expect(resting).toContainText(/To ₹[\d,]+\.\d{2} · not confirmed\./)
    await expect(resting).not.toHaveAttribute('data-movable')
    await fits(resting)
    await page.screenshot({ path: info.outputPath('not-confirmed-320-larger.png') })
    await checkScreen(page)
    // Reads of a book that still shows the old price do not end the hold, nor do 15 s.
    await page.clock.runFor(20_000)
    await expect(resting).toContainText('not confirmed')
    await expect(resting).not.toHaveAttribute('data-movable')
    // 150 s from the tap: the line goes back, the screen says so, and nothing was sent again.
    await page.clock.runFor(131_000)
    await expect(page.getByTestId('trip-notice')).toContainText(
      /This move was not confirmed, and Upstox still shows ₹[\d,]+\.\d{2} for this order\. Open Orders to check it before moving it again\./
    )
    await expect(page.getByTestId('chart-lines')).not.toContainText('not confirmed')
    await checkScreen(page)
    expect(sent).toHaveLength(1)
  })
})

/** What the phone keeps of an instrument's drawings: each one's tool, as saved. */
const savedTools = (page: Page) =>
  page.evaluate((key) => {
    const doc = JSON.parse(localStorage.getItem(key) ?? 'null') as {
      drawings?: Array<{ tool: string }>
    } | null
    return (doc?.drawings ?? []).map((drawing) => drawing.tool)
  }, `sudarshan-chart-draw:${EXCHANGE}:${SYMBOL}`)

for (const [layout, viewport] of [
  ['upright', { width: 360, height: 800 }],
  ['on its side', { width: 800, height: 360 }],
] as const)
  test.describe(`drawing on the phone chart ${layout}, ${viewport.width} x ${viewport.height}`, () => {
    test.use({ viewport })

    test('a level by one tap, a trend line by two, Undo, and both kept for the instrument', async ({ page }, info) => {
      const served = await serve(page, { now: ist(10, 0, 30) })
      await open(page)
      await page.clock.runFor(500)
      await tick(page, await socketOpened(served), ist(10, 0, 31), 2)
      await page.getByRole('button', { name: 'Draw' }).click()
      const row = page.getByTestId('draw-row')
      await expect(row.getByRole('button')).toHaveCount(7)
      await page.screenshot({ path: info.outputPath('draw-row.png') })
      await checkScreen(page)

      const box = (await page.getByTestId('chart-surface').boundingBox()) as DOMRect
      const at = (fx: number, fy: number) => [box.x + box.width * fx, box.y + box.height * fy] as const
      const tap = async (fx: number, fy: number) => {
        await page.touchscreen.tap(...at(fx, fy))
        await page.clock.runFor(100)
      }
      await row.getByRole('button', { name: 'Horizontal line' }).click()
      await expect(row.getByRole('status')).toHaveText('Horizontal line: tap the chart to place it.')
      await tap(0.45, 0.5)
      await expect.poll(() => savedTools(page)).toEqual(['horizontal-line'])
      // Placed: the tool is let go, so the next touch does not draw another.
      await expect(row.getByRole('button', { name: 'Horizontal line' })).toHaveAttribute('aria-pressed', 'false')

      await row.getByRole('button', { name: 'Trend line' }).click()
      await expect(row.getByRole('status')).toHaveText('Trend line: tap where it starts, then where it ends.')
      await tap(0.25, 0.62)
      expect(await savedTools(page), 'one tap is half a trend line').toEqual(['horizontal-line'])
      await tap(0.6, 0.42)
      await expect.poll(() => savedTools(page)).toEqual(['horizontal-line', 'trend-line'])
      await page.screenshot({ path: info.outputPath('drawn.png') })
      await checkScreen(page)

      await page.getByRole('button', { name: 'Undo' }).click()
      await expect.poll(() => savedTools(page)).toEqual(['horizontal-line'])

      // A tap on the level selects it (C8): its ink, Lock and Delete, in a bar at the foot.
      const levelY = await page.evaluate((key) => {
        const doc = JSON.parse(localStorage.getItem(key) ?? '{}') as {
          drawings: Array<{ points: Array<{ price: number }> }>
        }
        return doc.drawings[0].points[0].price
      }, `sudarshan-chart-draw:${EXCHANGE}:${SYMBOL}`)
      expect(levelY).toBeGreaterThan(0)
      await tap(0.45, 0.5)
      const bar = page.getByTestId('drawing-bar')
      await expect(bar).toBeVisible()
      await page.screenshot({ path: info.outputPath('selected.png') })
      await checkScreen(page)
      await bar.getByRole('button', { name: 'Peacock, dashed' }).click()
      await expect(bar.getByRole('button', { name: 'Peacock, dashed' })).toHaveAttribute('aria-pressed', 'true')
      await bar.getByRole('button', { name: 'Lock where it is' }).click()
      await expect(bar).toHaveCount(0)
      // Locked, it no longer answers a tap; Unlock is the way back.
      await tap(0.45, 0.5)
      await expect(bar).toHaveCount(0)
      await page.getByRole('button', { name: 'Unlock 1 locked' }).click()
      await tap(0.45, 0.5)
      await expect(bar).toBeVisible()
      await bar.getByRole('button', { name: 'Delete this horizontal line' }).click()
      await expect.poll(() => savedTools(page)).toEqual([])
      await page.getByRole('button', { name: 'Undo' }).click()
      await expect.poll(() => savedTools(page)).toEqual(['horizontal-line'])
      await page.getByRole('button', { name: 'Done' }).click()
      await expect(row).toHaveCount(0)

      // Another instrument starts clean, and the level is there when this one is opened again.
      await page.goto(`/chart/${EXCHANGE}/${SYMBOL}`)
      await expect(page.getByTestId('phone-chart')).toBeVisible()
      await expect.poll(() => savedTools(page)).toEqual(['horizontal-line'])
    })
  })

for (const [layout, viewport] of [
  ['upright', { width: 360, height: 800 }],
  ['on its side', { width: 800, height: 360 }],
] as const) {
  test.describe(`the cost run ${layout}`, () => {
    test.use({ viewport })
    // It times frames by the wall clock, which a shared CI runner cannot hold steady (it fails
    // there with no studies at all, as the header says). SD_COST_RUN=1 runs it all the same.
    test.skip(
      !!process.env.CI && !process.env.SD_COST_RUN,
      'the cost run times frames by the wall clock: run it on your own machine, on a production build'
    )

    test(`${COST_STUDIES.length} studies on a one-minute chart, ticks every 250 ms, the CPU four times slower`, async ({ page }, info) => {
      test.setTimeout(120_000)
      // From 10:00:50, so a new candle opens during the run.
      await keep(page, { 'sudarshan-chart-studies': COST_STUDIES, 'sudarshan-chart-interval': '1m' })
      const { proxy } = await serve(page, { now: ist(10, 0, 50), clock: 'shifted' })
      await open(page)
      const shift = (await page.evaluate(() => Date.now())) - Date.now()
      const send = (i: number) => proxy().send(frame(i, Date.now() + shift, STOCK))
      for (let i = 0; i < 4; i++) {
        send(i)
        await page.waitForTimeout(250)
      }
      await expect(page.getByTestId('phone-chart').locator('[data-feed]').first()).toHaveText('Real-time')
      if (COST_STUDIES.length) await expect(page.getByTestId('study-legend')).toBeVisible()

      const cpu = await page.context().newCDPSession(page)
      await cpu.send('Emulation.setCPUThrottlingRate', { rate: 4 })
      // Settled first, then measured: every task over 50 ms, and every frame.
      await page.waitForTimeout(1000)
      await page.evaluate(() => {
        const w = window as unknown as { costLong: number[]; costFrames: number[]; costRun: boolean }
        w.costLong = []
        w.costFrames = []
        w.costRun = true
        new PerformanceObserver((list) => {
          for (const entry of list.getEntries()) w.costLong.push(entry.duration)
        }).observe({ type: 'longtask' })
        const paint = (t: number) => {
          if (!w.costRun) return
          w.costFrames.push(t)
          requestAnimationFrame(paint)
        }
        requestAnimationFrame(paint)
      })
      for (let i = 4; i < 52; i++) {
        send(i)
        await page.waitForTimeout(250)
      }
      const run = await page.evaluate(() => {
        const w = window as unknown as { costLong: number[]; costFrames: number[]; costRun: boolean }
        w.costRun = false
        return { long: w.costLong, frames: w.costFrames }
      })
      await cpu.send('Emulation.setCPUThrottlingRate', { rate: 1 })
      await cpu.detach()
      const gaps = run.frames.slice(1).map((t, i) => t - run.frames[i])
      const result = {
        frames: run.frames.length,
        frameP95: Math.round(p95(gaps) * 10) / 10,
        longest: Math.round(Math.max(0, ...run.long)),
        longTasks: run.long.length,
      }
      info.annotations.push({ type: 'cost', description: JSON.stringify(result) })
      await page.screenshot({ path: info.outputPath(`cost-${layout.replaceAll(' ', '-')}.png`) })
      expect(run.frames.length, 'frames painted during the run').toBeGreaterThan(100)
      expect(result.longest, 'no long task over 50 ms after load').toBeLessThanOrEqual(50)
      expect(result.frameP95, "the frame interval's p95").toBeLessThan(34)
    })
  })
}

/**
 * M4.18: the chart's documents on the server, answered here and counted. `doc` is the server's
 * copy of the instrument's drawings at `revision`; a write from that revision is taken, any other
 * is refused as stale with the server's copy, as the bridge does. `offline` refuses the address.
 */
async function serveCharts(
  page: Page,
  options: { on: boolean; doc?: unknown; revision?: number; offline?: boolean }
) {
  const calls: Array<{ method: string; path: string; body: Record<string, unknown> | null }> = []
  let revision = options.revision ?? 0
  let doc = options.doc
  // Before this route, as before every route of `serve`: each of them wins over it.
  await lastResort(page)
  await page.route('**/sudarshan/charts/api/**', (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const body = request.method() === 'PUT' ? (request.postDataJSON() as Record<string, unknown>) : null
    calls.push({ method: request.method(), path: url.pathname, body })
    if (options.offline) return route.abort('connectionfailed')
    if (url.pathname.endsWith('/state'))
      return route.fulfill(json({ status: 'ok', data: { enabled: options.on } }))
    const key = `${EXCHANGE}:${SYMBOL}`
    const answer = (withBody: boolean) => ({
      kind: 'drawings',
      key,
      revision,
      updated_ms: 1,
      ...(withBody ? { body: doc } : {}),
    })
    if (request.method() === 'GET') {
      if (doc === undefined) return route.fulfill(json({ status: 'ok', data: { doc: null } }))
      return route.fulfill(
        json({ status: 'ok', data: { doc: answer(url.searchParams.get('have') !== String(revision)) } })
      )
    }
    if (body?.base !== (doc === undefined ? 0 : revision))
      return route.fulfill({
        ...json({ status: 'error', code: 'stale', message: 'Changed on another device first.', doc: doc === undefined ? null : answer(true) }),
        status: 409,
      })
    revision += 1
    doc = body?.body
    return route.fulfill(json({ status: 'ok', data: { doc: answer(false) } }))
  })
  return calls
}

const level = (price: number, id: string) => ({
  id,
  tool: 'horizontal-line',
  points: [{ time: Math.floor(ist(9, 30) / 1000), price }],
  style: {},
  paneIndex: 0,
  zIndex: 0,
})
const savedPrices = (page: Page) =>
  page.evaluate((key) => {
    const doc = JSON.parse(localStorage.getItem(key) ?? 'null') as {
      drawings?: Array<{ points: Array<{ price: number }> }>
    } | null
    return (doc?.drawings ?? []).map((drawing) => drawing.points[0].price).sort()
  }, `sudarshan-chart-draw:${EXCHANGE}:${SYMBOL}`)

/** Place a level with the Draw tools, by one tap, as the owner does. */
async function drawLevel(page: Page) {
  await page.getByRole('button', { name: 'Draw' }).click()
  const row = page.getByTestId('draw-row')
  await row.getByRole('button', { name: 'Horizontal line' }).click()
  // The draw tier loads on first use: a tap before the tool is held places nothing.
  await expect(row.getByRole('status')).toHaveText('Horizontal line: tap the chart to place it.')
  const box = (await page.getByTestId('chart-surface').boundingBox()) as DOMRect
  await page.touchscreen.tap(box.x + box.width * 0.45, box.y + box.height * 0.5)
  await page.clock.runFor(100)
  await expect.poll(() => savedTools(page)).toEqual(['horizontal-line'])
  // The level just placed is selected, and its bar has a Done of its own: the row's is the one.
  await page.getByRole('button', { name: 'Done', exact: true }).click()
}

test.describe('charts across devices on the phone chart, 360 x 800 (M4.18)', () => {
  test.use({ viewport: { width: 360, height: 800 } })

  test('switched off: no chart document is read or sent, and a drawing stays on this phone', async ({ page }) => {
    const calls = await serveCharts(page, { on: false })
    const served = await serve(page, { now: ist(10, 0, 30) })
    await open(page)
    await page.clock.runFor(500)
    await tick(page, await socketOpened(served), ist(10, 0, 31), 2)
    await drawLevel(page)
    await page.clock.runFor(1_000)
    expect(calls.filter((call) => call.path.endsWith('/doc'))).toEqual([])
    await expect(page.getByTestId('chart-sync-notice')).toHaveCount(0)
  })

  test('the server cannot be reached: the chart works on this phone’s own copy and says nothing', async ({ page }) => {
    const calls = await serveCharts(page, { on: true, offline: true })
    const served = await serve(page, { now: ist(10, 0, 30) })
    await open(page)
    await page.clock.runFor(500)
    await tick(page, await socketOpened(served), ist(10, 0, 31), 2)
    await drawLevel(page)
    await page.clock.runFor(1_000)
    await expect.poll(() => calls.length).toBeGreaterThan(0) // it asked, and was refused
    await expect(page.getByTestId('chart-sync-notice')).toHaveCount(0)
    await checkScreen(page)
  })
})

for (const [layout, viewport] of [
  ['upright', { width: 360, height: 800 }],
  ['on its side', { width: 800, height: 360 }],
] as const) {
  test.describe(`a drawings conflict on the phone chart ${layout}, ${viewport.width} x ${viewport.height} (M4.18)`, () => {
    test.use({ viewport })

    test('the strip says which copy was kept, and puts this phone’s back when asked', async ({ page }, info) => {
      // Agreed with the server at one revision; since then this phone added a level offline,
      // and another device added a different one.
      const agreed = { version: 2, drawings: [level(812, 'a')] }
      const phone = { version: 2, drawings: [level(812, 'a'), level(806, 'phone')] }
      const tablet = { version: 2, drawings: [level(812, 'a'), level(818, 'tablet')] }
      const key = `${EXCHANGE}:${SYMBOL}`
      await page.addInitScript(
        ([storage, record, text, agreedRecord]) => {
          if (localStorage.getItem('seeded')) return
          localStorage.setItem('seeded', '1')
          localStorage.setItem(storage, text)
          localStorage.setItem(record, agreedRecord)
        },
        [
          `sudarshan-chart-draw:${key}`,
          `sudarshan-charts-sync:drawings:${key}`,
          JSON.stringify(phone),
          JSON.stringify({ r: 1_794_000_000_001, h: textHash(JSON.stringify(agreed)) }),
        ] as const
      )
      const calls = await serveCharts(page, { on: true, doc: tablet, revision: 1_794_000_000_002 })
      const served = await serve(page, { now: ist(10, 0, 30) })
      await open(page)
      await page.clock.runFor(500)
      await tick(page, await socketOpened(served), ist(10, 0, 31), 2)

      const strip = page.getByTestId('chart-sync-notice')
      await expect(strip).toContainText(
        'The drawings on SBIN were changed on another device. That copy is shown; the change made on this phone was not saved.'
      )
      await expect.poll(() => savedPrices(page)).toEqual([812, 818])
      await page.screenshot({ path: info.outputPath('sync-conflict.png') })
      await checkScreen(page)

      await strip.getByRole('button', { name: 'Use this phone’s copy' }).click()
      await page.clock.runFor(500)
      await expect.poll(() => savedPrices(page)).toEqual([806, 812])
      // The copy is put back on the phone before it is sent, and the strip says saved only once
      // the server has answered the write: the write is read after that.
      await expect(strip).toContainText('The drawings on SBIN from this phone are saved.')
      const put = calls.find((call) => call.method === 'PUT')
      expect(put?.body?.base).toBe(1_794_000_000_002)
      expect(
        ((put?.body?.body as { drawings: Array<{ points: Array<{ price: number }> }> }).drawings ?? [])
          .map((d) => d.points[0].price)
          .sort()
      ).toEqual([806, 812])
      await page.screenshot({ path: info.outputPath('sync-kept.png') })
      await checkScreen(page)
      await strip.getByRole('button', { name: 'Dismiss this note' }).click()
      await expect(strip).toHaveCount(0)
    })
  })
}


/**
 * v0.21.0 polish (small items report, left open 2): the chart's surface takes the finger
 * (`touch-action: none`), and a pan let go while still moving left Chromium a fling that scrolled
 * nothing; a tap during it went to stopping the fling and pressed nothing. Before the fix a chip
 * tapped 60 ms after a brisk pan pressed nothing 17 times in 20 here. Now the surface takes its
 * touch moves (`touchHold.ts`): each of ten such taps presses the chip.
 */
test.describe('a tap right after a brisk pan of the phone chart, 360 x 800', () => {
  test('presses the timeframe chip every time: no fling is left to swallow it', async ({ page }) => {
    test.setTimeout(90_000)
    await serve(page, { now: ist(10, 0, 30) })
    await open(page)
    await expect(page.getByRole('button', { name: 'BUY' })).toBeEnabled()
    await page.evaluate(() => {
      const seen = window as unknown as { chipClicks: number }
      seen.chipClicks = 0
      window.addEventListener(
        'click',
        (event) => {
          const button = (event.target as Element | null)?.closest?.('button')
          if (button?.textContent?.trim() === '1h') seen.chipClicks += 1
        },
        true
      )
    })
    const surface = (await page.getByTestId('chart-surface').boundingBox()) as DOMRect
    const chip = (await page.getByRole('button', { name: '1h', exact: true }).boundingBox()) as DOMRect
    const cdp = await page.context().newCDPSession(page)
    const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', x: number, y: number) =>
      cdp.send('Input.dispatchTouchEvent', {
        type,
        touchPoints: type === 'touchEnd' ? [] : [{ x, y, radiusX: 4, radiusY: 4, force: 1, id: 1 }],
      })
    const wait = (ms: number) => new Promise((done) => setTimeout(done, ms))
    const clicks = () => page.evaluate(() => (window as unknown as { chipClicks: number }).chipClicks)
    const y = surface.y + surface.height * 0.5
    const from = surface.x + surface.width * 0.2
    const to = surface.x + surface.width * 0.8
    const missed: number[] = []
    for (let round = 1; round <= 10; round += 1) {
      const before = await clicks()
      // A brisk pan through history, let go while the finger still moves.
      await touch('touchStart', from, y)
      for (let step = 1; step <= 6; step += 1) {
        await touch('touchMove', from + ((to - from) * step) / 6, y)
        await wait(8)
      }
      await touch('touchEnd', to, y)
      await wait(60)
      await touch('touchStart', chip.x + chip.width / 2, chip.y + chip.height / 2)
      await touch('touchEnd', chip.x + chip.width / 2, chip.y + chip.height / 2)
      await wait(400)
      if ((await clicks()) === before) missed.push(round)
    }
    await cdp.detach()
    expect(missed, 'rounds whose tap pressed nothing').toEqual([])
  })
})

// ---- the index's options under its chart (M4.15, N13.2) ----------------------------------------

/** Made-up strikes ten apart around where the made-up index stands, one expiry a week out. */
const STRIP_BASE = Math.round(LAST / 10) * 10
const STRIP_STRIKES = Array.from({ length: 11 }, (_, i) => STRIP_BASE - 50 + i * 10)
const stripLeg = (strike: number, side: 'CE' | 'PE') => `NIFTY27OCT26${strike}${side}`
/** A strip leg as the ticket's title says it in words (N17.4), above its code. */
const stripWords = (strike: number, side: 'CE' | 'PE') => `NIFTY ${strike.toLocaleString('en-IN')} ${side} · 27 Oct`
/** The order ticket a strip leg's Buy opens, named by the leg in words and then its code. */
const stripTicket = (page: Page, strike: number, side: 'CE' | 'PE') =>
  page.getByRole('dialog', {
    name: new RegExp(`^Place Order - ?BUY ?${stripWords(strike, side)} ?${stripLeg(strike, side)}$`),
  })
const INDEX: Instrument = { symbol: 'NIFTY', exchange: 'NSE_INDEX' }

/**
 * The strip's two reads and the proxy's socket for it: what the page follows is kept by key, and
 * a leg or the index can be sent a tick. Registered after `serve`, so these win over its own.
 */
async function serveStrip(page: Page, now: number, chainOk = true, future: string | null = null) {
  /** What the page follows, by key, with every mode it follows it in (N15.2: a sheet adds Quote). */
  const seen = { listing: 0, chain: 0, subscribed: new Map<string, Set<string>>() }
  const sockets = new Set<WebSocketRoute>()
  await page.route('**/sudarshan/options/api/expiries*', (route) => {
    seen.listing += 1
    return route.fulfill(
      json({
        status: 'success',
        data: {
          state: 'ok',
          words: null,
          listing: {
            underlying: 'NIFTY',
            exchange: 'NFO',
            spot: INDEX,
            future: future === null ? null : { symbol: future, exchange: 'NFO', expiry: '2026-10-27' },
            expiries: [{ date: '2026-10-27', stops_at: ist(15, 30, 0, 27) }],
            now,
          },
        },
      })
    )
  })
  await page.route('**/sudarshan/options/api/chain*', (route) => {
    seen.chain += 1
    if (!chainOk && seen.chain === 1)
      return route.fulfill(
        json({ status: 'success', data: { state: 'unavailable', words: 'The option chain could not be read.', chain: null } })
      )
    const leg = (strike: number, side: 'CE' | 'PE') => ({
      symbol: stripLeg(strike, side),
      exchange: 'NFO',
      lot: 65,
      tick: 0.05,
      ltp: 20,
      close: 18,
    })
    return route.fulfill(
      json({
        status: 'success',
        data: {
          state: 'ok',
          words: null,
          chain: {
            as_of: now - 1000,
            exchange: 'NFO',
            underlying: 'NIFTY',
            underlying_exchange: 'NSE_INDEX',
            expiry: '2026-10-27',
            expiry_ts: ist(15, 30, 0, 27),
            spot: LAST,
            pcr: null,
            left_out: 0,
            by_strike: 0,
            strikes: STRIP_STRIKES.map((strike) => ({ strike, ce: leg(strike, 'CE'), pe: leg(strike, 'PE') })),
          },
        },
      })
    )
  })
  await page.routeWebSocket(/\/proxy$/, (ws) => {
    sockets.add(ws)
    ws.onClose(() => sockets.delete(ws))
    ws.onMessage((raw) => {
      const message = JSON.parse(String(raw)) as Record<string, unknown> & {
        symbols?: Array<{ symbol: string; exchange: string }>
      }
      if (message.action === 'authenticate') ws.send(JSON.stringify({ type: 'auth', status: 'success' }))
      else if (message.action === 'ping')
        ws.send(
          JSON.stringify({
            type: 'pong',
            status: 'success',
            server_timestamp: Number(message.timestamp),
            client_timestamp: message.timestamp,
            _pingId: message._pingId,
          })
        )
      else if (message.action === 'subscribe' || message.action === 'unsubscribe') {
        for (const each of message.symbols ?? [message as unknown as { symbol: string; exchange: string }]) {
          const key = `${each.exchange}:${each.symbol}`
          const modes = seen.subscribed.get(key) ?? new Set<string>()
          if (message.action === 'subscribe') modes.add(String(message.mode))
          // An unsubscribe names the mode it lets go of; the others stay.
          else modes.delete(String(message.mode))
          if (modes.size > 0) seen.subscribed.set(key, modes)
          else seen.subscribed.delete(key)
        }
        if (message.action === 'subscribe') ws.send(JSON.stringify({ type: 'subscribe', status: 'success' }))
      }
    })
  })
  const send = (frame: unknown) => {
    for (const ws of sockets) ws.send(JSON.stringify(frame))
  }
  return {
    seen,
    /** The option legs the page follows now, in any mode. */
    legs: () => [...seen.subscribed.keys()].filter((key) => /(CE|PE)$/.test(key)).sort(),
    /** The modes a leg is followed in now. */
    modes: (key: string) => [...(seen.subscribed.get(key) ?? [])].sort(),
    /** One tick of the index, on every socket the page holds. */
    index: (ltp: number, at: number, prevClose = PREV_CLOSE) =>
      send(depthFrame(INDEX.symbol, INDEX.exchange, { ltp, at, tradeAt: at, prevClose })),
    /** One LTP tick of a leg, with its last trade's time where it is given. */
    leg: (symbol: string, ltp: number, close: number, tradedAt?: number) =>
      send({
        type: 'market_data',
        symbol,
        exchange: 'NFO',
        mode: 1,
        data: { ltp, prev_close: close, cp: close, ...(tradedAt ? { last_trade_time: tradedAt } : {}) },
      }),
  }
}

const pairOf = (strike: number) => [`NFO:${stripLeg(strike, 'CE')}`, `NFO:${stripLeg(strike, 'PE')}`]

/** A finger at a target's own centre, once what is there has been checked to be the target. */
async function tapCentre(page: Page, target: Locator, name: string) {
  const box = (await target.boundingBox()) as DOMRect
  const centre = { x: box.x + box.width / 2, y: box.y + box.height / 2 }
  expect(
    await target.evaluate((el, at) => {
      const hit = document.elementFromPoint(at.x, at.y)
      return hit !== null && (hit === el || el.contains(hit))
    }, centre),
    `what is at the centre of ${name} is ${name}`
  ).toBe(true)
  await page.touchscreen.tap(centre.x, centre.y)
}

/**
 * N15.2: tap a chip of the strip at its own centre, with nothing scrolled for it (what is there
 * must be the chip), and wait for its strike's sheet over the chart, past its first half second.
 */
async function tapStripChip(page: Page, chip: Locator, strike: number) {
  await tapCentre(page, chip, 'the chip')
  const sheet = page.getByRole('dialog', { name: `NIFTY ${strike.toLocaleString('en-IN')}` })
  await settled(page, sheet)
  return sheet
}

test.describe("the index's options under its chart, 360 x 800 (N13.2)", () => {
  test("two chips with price, sign and arrow; two instruments followed; a tap opens that strike's sheet over the chart", async ({ page }, info) => {
    const now = ist(10, 0, 30)
    await serve(page, { now })
    const strip = await serveStrip(page, now)
    await open(page, '/chart/NSE_INDEX/NIFTY')
    await expect(page.locator('[data-atm-leg]')).toHaveCount(2)
    await expect.poll(strip.legs).toEqual(pairOf(STRIP_BASE))
    expect(strip.modes(pairOf(STRIP_BASE)[0])).toEqual([expect.stringMatching(/^(1|LTP)$/i)])
    await page.clock.runFor(500)
    strip.index(LAST, ist(10, 0, 31))
    strip.leg(stripLeg(STRIP_BASE, 'CE'), 19.8, 18)
    strip.leg(stripLeg(STRIP_BASE, 'PE'), 16.2, 18)
    await page.clock.runFor(500)
    const call = page.locator(`[data-atm-leg="${stripLeg(STRIP_BASE, 'CE')}"]`)
    const put = page.locator(`[data-atm-leg="${stripLeg(STRIP_BASE, 'PE')}"]`)
    await expect(call).toContainText('₹19.80')
    await expect(call).toContainText('+10.0%')
    await expect(put).toContainText('−10.0%')
    await expect(call.locator('[data-direction="up"]')).toHaveCount(1)
    await expect(put.locator('[data-direction="down"]')).toHaveCount(1)
    await expect(call).toHaveAttribute('data-atm-state', 'current')
    expect(strip.seen.chain, 'one read of the chain').toBe(1)
    expect(strip.seen.listing, 'one read of the expiries').toBe(1)
    await page.screenshot({ path: info.outputPath('atm-strip.png') })
    await checkScreen(page)
    // The strip is one row of two chips and takes the chart no lower than 55% of the screen
    // an index's chart had without it (it has no book strip).
    const boxes = await page.evaluate(() => {
      const of = (el: Element | null) => el?.getBoundingClientRect().toJSON() as DOMRect
      return {
        strip: of(document.querySelector('[data-atm-strip]')),
        chips: [...document.querySelectorAll('[data-atm-leg]')].map((el) => of(el)),
        chart: of(document.querySelector('[data-testid="chart-surface"]')),
        screen: of(document.querySelector('[data-testid="phone-chart"]')),
      }
    })
    expect(Math.abs(boxes.chips[0].top - boxes.chips[1].top), 'the two chips in one row').toBeLessThan(1)
    expect(boxes.strip.height).toBeLessThanOrEqual(64)
    // v0.23.0 phone review L7: "Expiry 27 Oct" was 11 px.
    const expiry = page.locator('[data-atm-strip] > div > span')
    await expect(expiry).toHaveText(/^Expiry\s*27 Oct$/)
    expect(await expiry.evaluate((el) => Number.parseFloat(getComputedStyle(el).fontSize))).toBeGreaterThanOrEqual(12)
    expect(boxes.chart.height / (boxes.chart.height + boxes.strip.height), 'the chart keeps its room').toBeGreaterThan(0.55)

    // N15.2: a tap at the put's own centre opens that strike's sheet over the chart, the one the
    // chain opens, put first; the chart stays where it is, and the sheet's legs are followed in
    // Quote mode too while it is open.
    const sheet = await tapStripChip(page, put, STRIP_BASE)
    await expect(page).toHaveURL(/\/chart\/NSE_INDEX\/NIFTY$/)
    await expect(sheet.locator('[data-leg="PE"]').first()).toBeVisible()
    await expect(sheet.getByRole('button', { name: 'Buy PE' })).toBeVisible()
    await expect.poll(() => strip.modes(pairOf(STRIP_BASE)[1]).length, { message: 'the put in Quote mode too' }).toBe(2)
    await page.screenshot({ path: info.outputPath('strike-sheet.png') })
    await checkScreen(page)
    // Back closes it: the chart, its strip, and the legs back in LTP mode alone.
    await page.goBack()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(page).toHaveURL(/\/chart\/NSE_INDEX\/NIFTY$/)
    await expect.poll(() => strip.modes(pairOf(STRIP_BASE)[1]).length).toBe(1)
    expect(caught.sent, 'nothing was ordered').toEqual([])
  })

  // N15.2: the call under the chart is two taps from its ticket: the chip, then Buy CE.
  test("the strip's call is two taps from its ticket, without leaving the chart; nothing is sent", async ({ page }, info) => {
    const now = ist(10, 0, 30)
    await serve(page, { now })
    await serveStrip(page, now)
    await open(page, '/chart/NSE_INDEX/NIFTY')
    const call = page.locator(`[data-atm-leg="${stripLeg(STRIP_BASE, 'CE')}"]`)
    const sheet = await tapStripChip(page, call, STRIP_BASE)
    await tapCentre(page, sheet.getByRole('button', { name: 'Buy CE' }), 'Buy CE')
    const ticket = stripTicket(page, STRIP_BASE, 'CE')
    await settled(page, ticket)
    // The strike the chip showed is the one the ticket names, in words.
    await expect(ticket.getByTestId('ticket-contract')).toHaveText(stripWords(STRIP_BASE, 'CE'))
    await expect(page).toHaveURL(/\/chart\/NSE_INDEX\/NIFTY$/)
    await expect(ticket.getByRole('combobox', { name: 'Product' })).toHaveText('MIS')
    await expect(ticket.getByText('Lot size: 65')).toBeVisible()
    expect(await ticketCuts(ticket), 'parts of the ticket that are cut').toEqual([])
    await page.screenshot({ path: info.outputPath('strip-ticket.png') })
    await checkScreen(page)
    // Back closes the ticket onto the chart, not onto the sheet it replaced.
    await page.goBack()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(page.locator('[data-atm-leg]')).toHaveCount(2)
    expect(caught.sent, 'nothing was ordered').toEqual([])
  })

  // v0.25.0: an order on something already held uses its product. An index chart reads no
  // book, so the positions are read once for the strip's sheet: a leg held in NRML says so and
  // opens its ticket in NRML; the other leg opens in the usual product, as before.
  for (const size of [
    { name: '360 x 800', width: 360, height: 800, larger: false },
    { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
  ])
    test(`${size.name}: the strip's sheet says a call held in NRML and opens its ticket in NRML; the put opens as before`, async ({ page }, info) => {
      await page.setViewportSize({ width: size.width, height: size.height })
      if (size.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      const now = ist(10, 0, 30)
      const callSymbol = stripLeg(STRIP_BASE, 'CE')
      await serve(page, {
        now,
        books: {
          positions: [{ symbol: callSymbol, exchange: 'NFO', product: 'NRML', quantity: 65, average_price: 18, ltp: 0, pnl: 0, pnlpercent: 0 }],
          orders: [],
        },
      })
      let reads = 0
      page.on('request', (request) => {
        if (request.url().endsWith('/api/v1/positionbook')) reads += 1
      })
      await serveStrip(page, now)
      await open(page, '/chart/NSE_INDEX/NIFTY')
      const call = page.locator(`[data-atm-leg="${callSymbol}"]`)
      await expect(call).toBeVisible()
      await expect.poll(() => reads, { message: 'the positions read once the strip shows its legs' }).toBe(1)
      const bringUp = (target: Locator) => target.evaluate((el) => el.scrollIntoView({ block: 'nearest' }))

      let sheet = await tapStripChip(page, call, STRIP_BASE)
      const words = sheet.getByText('You hold CE +65 (NRML): its ticket opens in NRML.')
      await expect(words).toBeVisible()
      await page.screenshot({ path: info.outputPath(`strip-held-sheet-${size.width}${size.larger ? 'L' : ''}.png`) })
      let action = sheet.getByRole('button', { name: 'Sell CE' })
      await bringUp(action)
      await tapCentre(page, action, 'Sell CE')
      let ticket = page.getByRole('dialog').filter({ hasText: callSymbol })
      await settled(page, ticket)
      await expect(ticket.getByRole('combobox', { name: 'Product' })).toHaveText('NRML')
      await expect(ticket.getByTestId('ticket-summary')).toHaveText(new RegExp(`^SELL 65 \\(1 lot\\) ${stripWords(STRIP_BASE, 'CE')} · MARKET · NRML$`))
      expect(await ticketCuts(ticket), 'parts of the ticket that are cut').toEqual([])
      await page.screenshot({ path: info.outputPath(`strip-held-ticket-${size.width}${size.larger ? 'L' : ''}.png`) })
      await page.goBack()
      await expect(page.getByRole('dialog')).toHaveCount(0)

      // The put is not held: the ticket's own product.
      sheet = await tapStripChip(page, call, STRIP_BASE)
      action = sheet.getByRole('button', { name: 'Buy PE' })
      await bringUp(action)
      await tapCentre(page, action, 'Buy PE')
      ticket = page.getByRole('dialog').filter({ hasText: stripLeg(STRIP_BASE, 'PE') })
      await settled(page, ticket)
      await expect(ticket.getByRole('combobox', { name: 'Product' })).toHaveText('MIS')
      expect(reads, 'no further read of the positions').toBe(1)
      expect(caught.sent, 'nothing was ordered').toEqual([])
    })

  // N15.2: no Buy or Sell drawn dead on an index: the option chain and the nearest future.
  test('an index has no Buy or Sell: its option chain and its future, each a 48 dp link', async ({ page }, info) => {
    const now = ist(10, 0, 30)
    await serve(page, { now })
    await serveStrip(page, now, true, 'NIFTY27OCT26FUT')
    await open(page, '/chart/NSE_INDEX/NIFTY')
    const footer = page.getByTestId('phone-chart').locator('footer')
    await expect(footer.getByRole('link', { name: 'NIFTY future, 27 Oct: its chart' })).toBeVisible()
    await expect(page.getByRole('button', { name: /^(BUY|SELL)$/ })).toHaveCount(0)
    await expect(footer.getByRole('link')).toHaveCount(2)
    await expect(footer.getByRole('link', { name: 'NIFTY option chain' })).toHaveAttribute('href', '/options/NFO/NIFTY')
    await expect(footer.getByRole('link', { name: 'NIFTY future, 27 Oct: its chart' })).toHaveAttribute(
      'href',
      '/chart/NFO/NIFTY27OCT26FUT'
    )
    await expect(footer).not.toContainText('not traded')
    await page.screenshot({ path: info.outputPath('index-footer.png') })
    await checkScreen(page)
  })

  test('re-points past the middle by a tenth of the step, says so, and follows only the new pair', async ({ page }) => {
    const now = ist(10, 0, 30)
    await serve(page, { now })
    const strip = await serveStrip(page, now)
    await open(page, '/chart/NSE_INDEX/NIFTY')
    await expect.poll(strip.legs).toEqual(pairOf(STRIP_BASE))
    await page.clock.runFor(500)
    // The middle to the next strike is 5 away; a tenth of the step is 1 more.
    strip.index(STRIP_BASE + 5.5, ist(10, 0, 31))
    await page.clock.runFor(500)
    await expect(page.locator('[data-atm-strip]')).toHaveAttribute('data-atm-strip', String(STRIP_BASE))
    strip.index(STRIP_BASE + 6, ist(10, 0, 32))
    await page.clock.runFor(500)
    await expect(page.locator('[data-atm-strip]')).toHaveAttribute('data-atm-strip', String(STRIP_BASE + 10))
    await expect(page.locator('[data-atm-note="moved"]')).toHaveText(/^ATM moved to [\d,]+ at 10:00$/)
    await expect.poll(strip.legs).toEqual(pairOf(STRIP_BASE + 10))
    // Back just under the middle: it stays.
    strip.index(STRIP_BASE + 4.5, ist(10, 0, 33))
    await page.clock.runFor(500)
    await expect(page.locator('[data-atm-strip]')).toHaveAttribute('data-atm-strip', String(STRIP_BASE + 10))
    expect(strip.seen.chain, 'no second read of the chain').toBe(1)
    await checkScreen(page)
  })

  test('turned off in the chart\'s settings: the strip goes, its legs are let go, and it stays off', async ({ page }) => {
    const now = ist(10, 0, 30)
    await serve(page, { now })
    const strip = await serveStrip(page, now)
    await open(page, '/chart/NSE_INDEX/NIFTY')
    await expect.poll(strip.legs).toEqual(pairOf(STRIP_BASE))
    const toggle = (await openSettings(page)).getByRole('switch', { name: /Options under an index chart/ })
    await expect(toggle).toBeChecked()
    await toggle.tap()
    await expect(page.locator('[data-atm-strip]')).toHaveCount(0)
    await expect.poll(strip.legs).toEqual([])
    await page.goBack()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await page.reload()
    await expect(page.getByTestId('phone-chart')).toBeVisible()
    await expect(page.locator('[data-atm-strip]')).toHaveCount(0)
    await expect((await openSettings(page)).getByRole('switch', { name: /Options under an index chart/ })).not.toBeChecked()
    expect(strip.seen.chain, 'nothing read while it is off').toBe(1)
  })

  test('the chain cannot be read: one quiet line with Try again, and the chart unaffected', async ({ page }) => {
    const now = ist(10, 0, 30)
    await serve(page, { now })
    const strip = await serveStrip(page, now, false)
    await open(page, '/chart/NSE_INDEX/NIFTY')
    await expect(page.locator('[data-atm-strip="unread"]')).toContainText('Options not read')
    await expect(page.getByTestId('chart-surface')).toBeVisible()
    expect(strip.legs()).toEqual([])
    await checkScreen(page)
    await page.getByRole('button', { name: 'Try again' }).tap()
    await expect(page.locator('[data-atm-leg]')).toHaveCount(2)
  })

  test("before the open: the strip's prices are the last session's, said under them, greyed (v0.25.0)", async ({ page }, info) => {
    const now = ist(9, 5)
    await serve(page, { now })
    await serveStrip(page, now)
    await open(page, '/chart/NSE_INDEX/NIFTY')
    await expect(page.locator('[data-atm-leg]')).toHaveCount(2)
    await expect(page.locator('[data-atm-note="last"]')).toHaveText("Last session's prices · opens 09:15")
    for (const chip of await page.locator('[data-atm-leg]').all())
      await expect(chip).toHaveAttribute('data-atm-state', 'last')
    await page.screenshot({ path: info.outputPath('strip-before-open.png') })
    await checkScreen(page)
  })

  test("after the cash close an index's values are its closing value: never Real-time, and said so (v0.25.0)", async ({ page }, info) => {
    const now = ist(15, 43, 50)
    await serve(page, { now })
    const strip = await serveStrip(page, now)
    await page.route('**/sudarshan/session/instrument*', (route) =>
      route.fulfill(
        json({
          status: 'success',
          data: { day: '2026-10-20', stops_at: null, closing: { from: ist(15, 30), until: ist(15, 45) } },
        })
      )
    )
    await open(page, '/chart/NSE_INDEX/NIFTY')
    await expect(page.locator('[data-atm-leg]')).toHaveCount(2)
    const send = async (value: number, second: number) => {
      const pageNow = await page.evaluate(() => Date.now())
      await page.clock.runFor(Math.max(ist(15, 44, second) - pageNow, 0))
      strip.index(value, ist(15, 44, second))
    }
    // Until the auction is over NSE sends the day's last value again, as on 30 Dec (v0.30.1).
    for (const second of [0, 5, 10]) await send(25_928.25, second)
    await expect(page.getByText('25,928.25').first()).toBeVisible()
    await expect(page.locator('[data-feed="closing"]')).toHaveCount(0)
    await expect(page.locator('[data-feed="closed"]').first()).toHaveText(/^Market closed/)
    // NSE's closing value, a few seconds apart, as it came on 14 Dec.
    for (const second of [20, 40]) await send(25_931.5, second)
    await expect(page.locator('[data-feed="closing"]').first()).toHaveText('Closing value · 15:44')
    await expect(page.getByText('Real-time', { exact: true })).toHaveCount(0)
    await page.screenshot({ path: info.outputPath('index-closing-value.png') })
    await checkScreen(page)
  })

  test('market closed: says so with the time of the last trade, greyed, never Real-time', async ({ page }) => {
    const now = ist(16, 30)
    await serve(page, { now })
    const strip = await serveStrip(page, now)
    await open(page, '/chart/NSE_INDEX/NIFTY')
    // The figures were read at 16:30: that is no trade's time (v0.29.3).
    await expect(page.locator('[data-atm-note="closed"]')).toHaveText('Market closed')
    await expect.poll(() => strip.legs().length).toBe(2)
    for (const key of strip.legs()) strip.leg(key.split(':')[1], 21, 18, ist(15, 29, 59))
    await expect(page.locator('[data-atm-note="closed"]')).toHaveText('Market closed · last 15:29')
    await expect(page.locator('[data-atm-leg]').first()).toHaveAttribute('data-atm-state', 'closed')
    await expect(page.getByText('Real-time', { exact: true })).toHaveCount(0)
    await checkScreen(page)
  })
})

test.describe("the index's options under its chart at 320 px and on its side (N13.2)", () => {
  test("320 px with larger text before the open: the last session's line whole under the chips (v0.25.0)", async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 640 })
    const now = ist(9, 5)
    await serve(page, { now })
    await serveStrip(page, now)
    await keep(page, LARGER)
    await open(page, '/chart/NSE_INDEX/NIFTY')
    await expect(page.locator('[data-atm-note="last"]')).toHaveText("Last session's prices · opens 09:15")
    const note = await page.locator('[data-atm-note="last"]').evaluate((el) => ({
      lines: Math.round(el.getBoundingClientRect().height / parseFloat(getComputedStyle(el).lineHeight)),
      right: el.getBoundingClientRect().right,
    }))
    expect(note.lines, 'one line').toBe(1)
    expect(note.right).toBeLessThanOrEqual(320)
    await checkScreen(page)
  })

  test('320 px with larger text: one row, nothing off the side', async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 640 })
    const now = ist(10, 0, 30)
    await serve(page, { now })
    await serveStrip(page, now)
    await keep(page, LARGER)
    await open(page, '/chart/NSE_INDEX/NIFTY')
    await expect(page.locator('[data-atm-leg]')).toHaveCount(2)
    const tops = await page.locator('[data-atm-leg]').evaluateAll((els) => els.map((el) => el.getBoundingClientRect().top))
    expect(Math.abs(tops[0] - tops[1])).toBeLessThan(1)
    await checkScreen(page)
  })

  // v0.23.0 phone review M1 and L7. With the strip on, the chart itself was 82 px tall here: the
  // rows under the chart (keep screen on, the strip's own switch) took the rest. N15.1: the rows
  // are in the settings sheet at every size; M1's floor of 160 px stays this test's check.
  test('320 x 640 with larger text: the chart keeps a usable height, the settings are in their own sheet', async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 640 })
    const now = ist(10, 0, 30)
    await serve(page, { now })
    const strip = await serveStrip(page, now)
    await keep(page, LARGER)
    await open(page, '/chart/NSE_INDEX/NIFTY')
    await expect(page.locator('[data-atm-leg]')).toHaveCount(2)
    await expect.poll(strip.legs).toEqual(pairOf(STRIP_BASE))
    await page.clock.runFor(500)
    // Four-digit prices with their change: the widest a chip gets.
    strip.index(LAST, ist(10, 0, 31))
    strip.leg(stripLeg(STRIP_BASE, 'CE'), 1234.5, 1122.3)
    strip.leg(stripLeg(STRIP_BASE, 'PE'), 1016.2, 1129.1)
    await page.clock.runFor(500)
    await expect(page.locator('[data-atm-leg]').first()).toContainText('₹1,234.50')
    await expect(page.locator('[data-atm-leg]').first()).toContainText('+10.0%')
    const found = await page.evaluate(() => {
      const of = (el: Element | null) => (el as HTMLElement).getBoundingClientRect()
      return {
        chart: of(document.querySelector('[data-testid="chart-surface"]')).height,
        strip: of(document.querySelector('[data-atm-strip]')).height,
        chips: [...document.querySelectorAll<HTMLElement>('[data-atm-leg]')].map((chip) => {
          const box = chip.getBoundingClientRect()
          // The widest thing inside the chip against the chip's own inner box.
          const inner = Math.max(...[...chip.querySelectorAll('span')].map((el) => el.getBoundingClientRect().right))
          return { over: inner - (box.right - Number.parseFloat(getComputedStyle(chip).paddingRight)), height: box.height, right: box.right }
        }),
      }
    })
    expect(found.chart, 'the chart keeps a usable height').toBeGreaterThanOrEqual(160)
    for (const chip of found.chips) {
      expect(chip.over, 'nothing overruns the chip').toBeLessThanOrEqual(0.5)
      expect(chip.height).toBeGreaterThanOrEqual(48)
      expect(chip.right).toBeLessThanOrEqual(320)
    }
    await checkScreen(page)
    // The settings are one tap away, in the sheet the settings button opens, and work from there.
    await expect(page.getByRole('switch', { name: /Options under an index chart/ })).toHaveCount(0)
    const sheet = await openSettings(page)
    await expect(sheet.getByRole('link', { name: 'Open in full terminal' })).toBeVisible()
    const toggle = sheet.getByRole('switch', { name: /Options under an index chart/ })
    await expect(toggle).toBeChecked()
    await toggle.tap()
    await expect(page.locator('[data-atm-strip]')).toHaveCount(0)
    await expect.poll(strip.legs).toEqual([])
  })

  // N15.2 at the smallest size: the index's two links whole, the strike's sheet and its ticket
  // whole, every target 48 dp, a tap at a chip's own centre.
  test('320 x 640 with larger text: the links, the strike sheet and its ticket whole', async ({ page }, info) => {
    await page.setViewportSize({ width: 320, height: 640 })
    const now = ist(10, 0, 30)
    await serve(page, { now })
    await serveStrip(page, now, true, 'NIFTY27OCT26FUT')
    await keep(page, LARGER)
    await open(page, '/chart/NSE_INDEX/NIFTY')
    const footer = page.getByTestId('phone-chart').locator('footer')
    await expect(footer.getByRole('link')).toHaveCount(2)
    const links = await footer.getByRole('link').evaluateAll((els) =>
      els.map((el) => {
        const box = el.getBoundingClientRect()
        return {
          name: (el.textContent ?? '').trim(),
          height: box.height,
          right: box.right,
          cut: el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1,
        }
      })
    )
    expect(links.map((each) => each.name)).toEqual(['Option chain', 'Future · 27 Oct'])
    for (const each of links) {
      expect(each.height, `${each.name}: 48 dp`).toBeGreaterThanOrEqual(48)
      expect(each.right, `${each.name}: on the screen`).toBeLessThanOrEqual(320)
      expect(each.cut, `${each.name}: whole`).toBe(false)
    }
    const surface = (await page.getByTestId('chart-surface').boundingBox()) as DOMRect
    expect(surface.height, 'the chart keeps a usable height (v0.23.0 M1)').toBeGreaterThanOrEqual(160)
    await checkScreen(page)

    const sheet = await tapStripChip(page, page.locator(`[data-atm-leg="${stripLeg(STRIP_BASE, 'CE')}"]`), STRIP_BASE)
    const title = sheet.getByRole('heading', { name: `NIFTY ${STRIP_BASE}` })
    expect(await title.evaluate((el) => el.scrollWidth <= el.clientWidth + 1), 'the title is whole').toBe(true)
    const small = await sheet.evaluate((dialog) =>
      [...dialog.querySelectorAll('button, a[href]')]
        .filter((el) => {
          const box = el.getBoundingClientRect()
          return box.width > 0 && (box.width < 47.5 || box.height < 47.5 || box.right > window.innerWidth)
        })
        .map((el) => (el.textContent ?? '').trim())
    )
    expect(small, 'targets under 48 dp or off the screen in the sheet').toEqual([])
    await page.screenshot({ path: info.outputPath('strike-sheet-320L.png') })
    // The sheet is scrolled to Buy as a finger would; what is then at its centre must be it.
    const buy = sheet.getByRole('button', { name: 'Buy CE' })
    await buy.scrollIntoViewIfNeeded()
    await tapCentre(page, buy, 'Buy CE')
    const ticket = stripTicket(page, STRIP_BASE, 'CE')
    await settled(page, ticket)
    expect(await ticketCuts(ticket), 'parts of the ticket that are cut').toEqual([])
    await page.screenshot({ path: info.outputPath('strip-ticket-320L.png') })
    await checkScreen(page)
    expect(caught.sent, 'nothing was ordered').toEqual([])
  })

  test('on its side the two chips fold into the header strip', async ({ page }) => {
    await page.setViewportSize({ width: 800, height: 360 })
    const now = ist(10, 0, 30)
    await serve(page, { now })
    const strip = await serveStrip(page, now)
    await open(page, '/chart/NSE_INDEX/NIFTY')
    await expect(page.getByTestId('chart-strip').locator('[data-atm-leg]')).toHaveCount(2)
    await expect(page.locator('[data-atm-strip]')).toHaveCount(0)
    await expect.poll(strip.legs).toEqual(pairOf(STRIP_BASE))
    await checkScreen(page)
  })
})

/**
 * v0.25.0: an index chart opened after its session, when Upstox's history ends the session's last
 * candle at the 15:29 value (25,885.85) and NSE's closing value (25,931.50) came at 15:44. The
 * same evening the server's window for the day serves it; the next morning before the pre-open,
 * on a weekend or a holiday, the last session's window, which the server gives until the next
 * session's cash close. The 15:25 candle the finger holds reads C 25,931.50 in each, the price is
 * never said to be real-time, and no candle opens after 15:25. v0.26.0: on a later day the marker
 * names the closing value with its day and time, and a chart opened in the pre-open, whose first
 * frame is that morning's, takes yesterday's closing value from the frame's previous close.
 */
test.describe('an index chart opened after its session (v0.25.0, v0.26.0)', () => {
  /** Epoch milliseconds of a time in India on a day of December 2026. */
  const dec = (day: number, h: number, m: number) => Date.UTC(2026, 11, day, h, m) - 19_800_000
  const VALUE_1529 = 25_885.85
  const CLOSING = 25_931.5

  const PREV = 25_840

  /** Five-minute candles of NIFTY 50 on `days`, each day's 15:25 one closing at the 15:29 value. */
  function indexBars(days: number[]) {
    const rows: Array<Record<string, number>> = []
    let price = 25_870
    let i = 0
    for (const day of days)
      for (let t = dec(day, 9, 15); t < dec(day, 15, 30); t += 300_000) {
        const open = price
        const close =
          t === dec(day, 15, 25) ? VALUE_1529 : Math.round((25_872 + Math.sin(i++ / 6) * 14) * 20) / 20
        const high = Math.round((Math.max(open, close) + 3.5) * 20) / 20
        const low = Math.round((Math.min(open, close) - 3.5) * 20) / 20
        rows.push({ timestamp: t / 1000, open, high, low, close })
        price = close
      }
    return rows
  }

  /**
   * Every read of the index chart, answered: its history, its quote and its own facts. The facts
   * wait until `release` is called, so the proxy's first frame can come before them, as it may on
   * a phone: stamped inside a closing window, before the chart knows the window.
   */
  async function serveIndex(
    page: Page,
    now: number,
    days: number[],
    facts: { closing: [number, number] | null; last: { day: number; until: number } | null }
  ) {
    await serve(page, { now })
    const strip = await serveStrip(page, now)
    await keep(page, { 'sudarshan-chart-atm-strip': 'off' })
    let release: () => void = () => {}
    const asked = new Promise<void>((resolve) => {
      release = resolve
    })
    await page.route('**/api/v1/history', (route) => {
      const body = route.request().postDataJSON() as Record<string, string>
      return route.fulfill(json({ status: 'success', data: body.interval === '5m' ? indexBars(days) : [] }))
    })
    await page.route('**/api/v1/quotes', (route) =>
      route.fulfill(json({ status: 'success', data: { ltp: CLOSING, prev_close: PREV } }))
    )
    await page.route('**/api/v1/symbol', (route) =>
      route.fulfill(json({ status: 'success', data: { name: 'NIFTY 50', lotsize: 1, tick_size: 0.05 } }))
    )
    const isoDay = new Date(now + 19_800_000).toISOString().slice(0, 10)
    await page.route('**/sudarshan/session/instrument*', async (route) => {
      await asked
      return route.fulfill(
        json({
          status: 'success',
          data: {
            day: isoDay,
            stops_at: null,
            closing: facts.closing && { from: facts.closing[0], until: facts.closing[1] },
            last_closing: facts.last && {
              day: `2026-12-${facts.last.day}`,
              from: dec(facts.last.day, 15, 30),
              until: dec(facts.last.day, 15, 45),
              holds_until: facts.last.until,
            },
          },
        })
      )
    })
    return { strip, release }
  }

  /** The candle at the right edge, read by holding a finger on it: its stamp and its close. */
  async function lastCandle(page: Page) {
    const surface = (await page.getByTestId('chart-surface').boundingBox()) as DOMRect
    const y = surface.y + surface.height * 0.4
    const readout = page.getByTestId('chart-readout')
    // From just left of the price axis, leftwards, until a finger is on a candle.
    for (let x = surface.x + surface.width - 66; x > surface.x + surface.width / 2; x -= 3) {
      const touch = await page.context().newCDPSession(page)
      await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] })
      await page.clock.runFor(600)
      const shown = await readout
        .waitFor({ state: 'visible', timeout: 400 })
        .then(() => true)
        .catch(() => false)
      await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
      await touch.detach()
      if (shown)
        return {
          stamp: ((await readout.locator('span').first().textContent()) ?? '').trim(),
          close: ((await readout.locator('dd').nth(3).textContent()) ?? '').trim(),
        }
    }
    throw new Error('no candle under the finger at the right of the chart')
  }

  const scenes = [
    {
      name: 'Thu 17 Dec 19:00, the same evening',
      now: dec(17, 19, 0),
      days: [14, 15, 16, 17],
      facts: { closing: [dec(17, 15, 30), dec(17, 15, 45)] as [number, number], last: null },
      first: { ltp: CLOSING, at: dec(17, 15, 44) + 49_000, prev: PREV },
      header: '25,931.50',
      stamp: /17 Dec,? 15:25/,
      marker: /^Closing value · 15:44$/,
    },
    {
      name: 'Fri 18 Dec 08:45, the next morning before the pre-open',
      now: dec(18, 8, 45),
      days: [14, 15, 16, 17],
      facts: {
        closing: [dec(18, 15, 30), dec(18, 15, 45)] as [number, number],
        last: { day: 17, until: dec(18, 9, 0) },
      },
      first: { ltp: CLOSING, at: dec(17, 15, 44) + 49_000, prev: PREV },
      header: '25,931.50',
      stamp: /17 Dec,? 15:25/,
      marker: /^Closing value · Thu 15:44$/,
    },
    {
      name: 'Fri 18 Dec 09:05, in the pre-open',
      now: dec(18, 9, 5) + 30_000,
      days: [14, 15, 16, 17],
      facts: {
        closing: [dec(18, 15, 30), dec(18, 15, 45)] as [number, number],
        last: { day: 17, until: dec(18, 9, 0) },
      },
      // The pre-open's own value; what it names as the previous close is Thursday's closing value.
      first: { ltp: 25_960, at: dec(18, 9, 5) + 28_000, prev: CLOSING },
      header: '25,960.00',
      stamp: /17 Dec,? 15:25/,
      marker: /^Pre-open · opens 09:15$/,
    },
    {
      name: 'Sat 19 Dec 11:00, a weekend',
      now: dec(19, 11, 0),
      days: [14, 15, 16, 17, 18],
      facts: { closing: null, last: { day: 18, until: dec(21, 9, 0) } },
      first: { ltp: CLOSING, at: dec(18, 15, 44) + 49_000, prev: PREV },
      header: '25,931.50',
      stamp: /18 Dec,? 15:25/,
      marker: /^Closing value · Fri 15:44$/,
    },
  ]
  for (const size of [
    { name: '360 x 800', width: 360, height: 800 },
    { name: '320 x 640', width: 320, height: 640 },
  ])
    for (const scene of scenes)
      test(`${scene.name}, ${size.name}: the last session's 15:25 candle closes at the closing value, never as a live price`, async ({ page }, info) => {
        await page.setViewportSize({ width: size.width, height: size.height })
        const { strip, release } = await serveIndex(page, scene.now, scene.days, scene.facts)
        await open(page, '/chart/NSE_INDEX/NIFTY')
        await expect(price(page)).toContainText('25,931.50')
        // The proxy's first frame before the facts: NSE's closing value as it came at 15:44:49,
        // or, in the pre-open, that morning's own value.
        await expect
          .poll(() => strip.seen.subscribed.has('NSE_INDEX:NIFTY'), { message: 'the index followed' })
          .toBe(true)
        await page.clock.runFor(500)
        strip.index(scene.first.ltp, scene.first.at, scene.first.prev)
        await page.clock.runFor(500)
        // The facts' read has a time limit on the page's own clock: they have landed before it moves on.
        const landed = page.waitForResponse((response) => response.url().includes('/sudarshan/session/instrument'))
        release()
        await (await landed).finished()
        await page.clock.runFor(1500)
        // Past the few seconds a pre-open value counts as fresh.
        await page.clock.runFor(15_000)
        await expect(price(page)).toContainText(scene.header)
        await checkFresh(page, scene.marker)
        const candle = await lastCandle(page)
        expect(candle.stamp).toMatch(scene.stamp)
        expect(candle.close, 'the 15:25 candle closes at the closing value, not the 15:29 value').toBe('25,931.50')
        await page.screenshot({ path: info.outputPath(`index-closing-${scene.now}-${size.width}.png`) })
        await checkScreen(page)
      })
})

/**
 * v0.26.0: seven targets of 48 dp are wider than a 320 px phone, and than 360 px with Larger text:
 * More ran off the edge (left open since v0.21.0). The pinned timeframes scroll sideways inside
 * their own strip where they do not fit, the one in use in view, and More stays whole.
 */
for (const size of [
  { name: '360 x 800', width: 360, height: 800, larger: false, fits: true },
  { name: '360 x 800 with Larger text', width: 360, height: 800, larger: true, fits: false },
  { name: '320 x 640', width: 320, height: 640, larger: false, fits: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true, fits: false },
])
  test(`the timeframe row at ${size.name}: More whole, every pinned one reached, the one in use in view (v0.26.0)`, async ({ page }, info) => {
    await page.setViewportSize({ width: size.width, height: size.height })
    if (size.larger) await keep(page, LARGER)
    await keep(page, { 'sudarshan-chart-interval': 'D' }) // the last of the six
    await serve(page, { now: ist(10, 0, 30) })
    await open(page)
    const row = page.getByRole('group', { name: 'Timeframe' })
    const strip = row.getByTestId('timeframe-strip')
    const inside = async (target: Locator, tag: string) => {
      const [box, view] = await Promise.all([target.boundingBox(), strip.boundingBox()])
      if (!box || !view) throw new Error(`${tag} is not drawn`)
      expect(box.x, `${tag} starts inside the strip`).toBeGreaterThanOrEqual(view.x - 0.5)
      expect(box.x + box.width, `${tag} ends inside the strip`).toBeLessThanOrEqual(view.x + view.width + 0.5)
      expect(Math.min(box.width, box.height), `${tag} is 48 dp`).toBeGreaterThanOrEqual(47.5)
    }
    await expect(row.getByRole('button', { name: '1D', exact: true })).toHaveAttribute('aria-pressed', 'true')
    await inside(row.getByRole('button', { name: '1D', exact: true }), 'the daily chip, in use')
    const more = row.getByRole('button', { name: 'More timeframes' })
    const box = (await more.boundingBox()) as DOMRect
    expect(box.x + box.width, 'More ends inside the screen').toBeLessThanOrEqual(size.width)
    expect(Math.min(box.width, box.height), 'More is 48 dp').toBeGreaterThanOrEqual(47.5)
    const scrolls = await strip.evaluate((el) => el.scrollWidth > el.clientWidth + 1)
    expect(scrolls, 'the strip scrolls only where its chips do not fit').toBe(!size.fits)
    await page.screenshot({ path: info.outputPath('timeframe-row.png') })
    // Every pinned timeframe is a swipe and a tap away; the one picked is then whole.
    for (const chip of (await strip.getByRole('button').all()).slice(0, 5).reverse()) {
      await chip.scrollIntoViewIfNeeded()
      await chip.tap()
      await expect(chip).toHaveAttribute('aria-pressed', 'true')
      await page.clock.runFor(100)
      await inside(chip, ((await chip.textContent()) ?? '').trim())
    }
    await checkScreen(page)
    await tapCentre(page, more, 'More')
    await expect(page.getByRole('dialog', { name: 'Timeframe' })).toBeVisible()
  })

/**
 * N15.1: the chart's settings in one sheet. The rows under the chart (keep the screen on, move
 * orders by dragging, the options under an index chart, the full terminal) took 96 to 110 px of
 * it; they are in the sheet the tools row's last button opens, at every size, and under the
 * chart there is nothing but Buy and Sell. The tools row keeps its four targets whole: on a
 * narrow row a word gives way to its glyph (still read to a screen reader), never runs past its
 * button. Every target is checked at its own centre and the middle of each edge, with nothing scrolled for it.
 */
for (const size of [
  { name: '360 x 800', width: 360, height: 800, larger: false, chart: 440 },
  { name: '360 x 800 with Larger text', width: 360, height: 800, larger: true, chart: 390 },
  { name: '320 x 640', width: 320, height: 640, larger: false, chart: 275 },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true, chart: 230 },
])
  test.describe(`the chart's settings in one sheet at ${size.name} (N15.1)`, () => {
    for (const studies of [false, true])
      test(`under the chart only Buy and Sell; the tools row whole${studies ? ', three indicators on' : ''}; the settings one tap away`, async ({ page }, info) => {
        await page.setViewportSize({ width: size.width, height: size.height })
        if (size.larger) await keep(page, LARGER)
        if (studies) await keep(page, { 'sudarshan-chart-studies': FULL })
        await serve(page, { now: ist(10, 0, 30) })
        await open(page)
        await expect(page.getByRole('button', { name: 'BUY' })).toBeEnabled()
        await page.clock.runFor(500)
        const found = await page.evaluate(() => {
          const footer = document.querySelector('[data-testid="phone-chart"] footer') as HTMLElement
          const tools = document.querySelector('[data-testid="chart-tools"]') as HTMLElement
          return {
            chart: (document.querySelector('[data-testid="chart-surface"]') as HTMLElement).getBoundingClientRect().height,
            footer: [...footer.querySelectorAll('button, a[href], [role="switch"]')].map((el) => (el.textContent ?? '').trim()),
            row: tools.getBoundingClientRect().toJSON() as DOMRect,
            targets: [...tools.querySelectorAll('button')].map((el) => {
              const r = el.getBoundingClientRect()
              const inside = (x: number, y: number) => {
                const hit = document.elementFromPoint(x, y)
                return hit !== null && (hit === el || el.contains(hit))
              }
              // The widest thing drawn inside it against its own inner box: no word runs past it.
              const drawn = [...el.querySelectorAll('span:not(.sr-only), svg')].filter((part) => part.getBoundingClientRect().width > 0)
              const right = Math.max(...drawn.map((part) => part.getBoundingClientRect().right))
              return {
                name: el.getAttribute('aria-label') ?? (el.textContent ?? '').replace(/\s+/g, ' ').trim(),
                width: r.width,
                height: r.height,
                left: r.left,
                right: r.right,
                centre: inside(r.left + r.width / 2, r.top + r.height / 2),
                // The middle of each edge, two pixels in: a round button has no corners to test.
                edges: [
                  [r.left + 2, r.top + r.height / 2],
                  [r.right - 2, r.top + r.height / 2],
                  [r.left + r.width / 2, r.top + 2],
                  [r.left + r.width / 2, r.bottom - 2],
                ].every(([x, y]) => inside(x, y)),
                over: right - (r.right - Number.parseFloat(getComputedStyle(el).paddingRight)),
              }
            }),
          }
        })
        await page.screenshot({ path: info.outputPath(`chart-${size.width}${size.larger ? 'L' : ''}${studies ? '-studies' : ''}.png`) })
        expect(found.footer, 'nothing under the chart but Buy and Sell').toEqual(['BUY', 'SELL'])
        expect(found.chart, 'the chart has the rows\' height').toBeGreaterThanOrEqual(size.chart)
        expect(found.targets.map((each) => each.name)).toEqual([
          studies ? 'Indicators 3 on the chart' : 'Indicators',
          'Chart style: Candles',
          'Draw',
          'Chart settings',
        ])
        for (const each of found.targets) {
          expect(each.width, `${each.name}: 48 px wide`).toBeGreaterThanOrEqual(48)
          expect(each.height, `${each.name}: 48 px tall`).toBeGreaterThanOrEqual(48)
          expect(each.centre, `${each.name}: what is at its centre is itself`).toBe(true)
          expect(each.edges, `${each.name}: no edge is covered`).toBe(true)
          expect(each.over, `${each.name}: nothing runs past it`).toBeLessThanOrEqual(0.5)
          expect(each.left, `${each.name}: on the screen`).toBeGreaterThanOrEqual(0)
          expect(each.right, `${each.name}: on the screen`).toBeLessThanOrEqual(size.width)
        }
        expect(found.targets.at(-1)?.right, 'Settings at the end of the row').toBeGreaterThan(found.row.right - 8)
        await checkScreen(page)

        const sheet = await openSettings(page)
        await expect(sheet.getByRole('switch', { name: 'Keep screen on' })).not.toBeChecked()
        await expect(sheet.getByRole('switch', { name: /Move orders by dragging/ })).not.toBeChecked()
        await expect(sheet.getByRole('switch', { name: /Move orders by dragging/ })).toHaveAccessibleName(/Off$/)
        await expect(sheet.getByRole('switch', { name: /Options under an index chart/ })).toHaveCount(0)
        await expect(sheet.getByRole('link', { name: 'Open in full terminal' })).toHaveAttribute('href', '/trading?symbol=SBIN&exchange=NSE')
        const cut = await sheet.evaluate((dialog) =>
          [...dialog.querySelectorAll<HTMLElement>('label, a, output')]
            .filter((el) => el.scrollWidth > el.clientWidth + 1 || el.getBoundingClientRect().right > window.innerWidth)
            .map((el) => (el.textContent ?? '').trim())
        )
        expect(cut, 'nothing in the sheet is cut').toEqual([])
        await page.screenshot({ path: info.outputPath(`settings-${size.width}${size.larger ? 'L' : ''}.png`) })
        await checkScreen(page)
        // Back closes the sheet and leaves the chart where it was.
        await page.goBack()
        await expect(page.getByRole('dialog')).toHaveCount(0)
        await expect(page).toHaveURL(/\/chart\/NSE\/SBIN$/)
      })
  })

// v0.25.0 phone review L1, L2: a contract opened after its stop on its expiry day said "Waiting for
// the first tick" and "OI waiting for the first tick" under "Stopped trading at 15:30"; NIFTY's
// chart said "Market closed" at 09:05 while the dashboard said "Pre-open · opens 09:15".
for (const size of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
])
  test.describe(`the chart's words around the session at ${size.name} (phone review L1, L2)`, () => {
    test.beforeEach(async ({ page }) => {
      await page.setViewportSize({ width: size.width, height: size.height })
      if (size.larger) await keep(page, LARGER)
    })

    test('a contract stopped on its expiry day waits for no tick', async ({ page }, info) => {
      await serve(page, { now: ist(15, 35, 0, 27) })
      await page.route('**/sudarshan/session/instrument*', (route) =>
        route.fulfill(
          json({ status: 'success', data: { day: '2026-10-27', stops_at: ist(15, 30, 0, 27), closing: null } })
        )
      )
      await open(page, '/chart/NFO/NIFTY27OCT2625900CE')
      await page.clock.runFor(1500)
      await expect(page.getByTestId('chart-orders-off')).toBeVisible()
      await expect(page.getByTestId('chart-last-tick')).toHaveText('Last price before its stop')
      await expect(page.getByTestId('chart-oi')).toHaveText(/^OI\s*not available$/)
      await expect(page.getByText(/waiting for the first tick/i)).toHaveCount(0)
      for (const id of ['chart-last-tick', 'chart-oi']) {
        const drawn = await page.getByTestId(id).evaluate((el) => ({
          cut: el.scrollWidth > el.clientWidth + 1,
          right: el.getBoundingClientRect().right,
        }))
        expect(drawn.cut, `${id} is whole`).toBe(false)
        expect(drawn.right, `${id} is on screen`).toBeLessThanOrEqual(size.width)
      }
      await page.screenshot({ path: info.outputPath(`stopped-words-${size.width}.png`) })
      await checkScreen(page)
    })

    // v0.29.3: the bar cut a contract's code short, and its strike and side come last.
    test("a contract's name is whole on the bar, the longest index's too", async ({ page }, info) => {
      await serve(page, { now: ist(10, 0, 30) })
      for (const [symbol, name] of [
        ['NIFTY27OCT2625900CE', 'NIFTY 25,900 CE'],
        ['MIDCPNIFTY27OCT2612950PE', 'MIDCPNIFTY 12,950 PE'],
      ]) {
        await open(page, `/chart/NFO/${symbol}`)
        const bar = page.getByRole('button', { name: `${name}, NFO · 27 Oct 2026. Change instrument` })
        await expect(bar).toBeVisible()
        const drawn = await bar.evaluate((el) => {
          const lines = [...el.querySelectorAll('span span')]
          const header = (el.closest('header') as HTMLElement).getBoundingClientRect()
          return {
            cut: lines
              .filter((line) => line.scrollWidth > line.clientWidth + 1 || line.scrollHeight > line.clientHeight + 1)
              .map((line) => line.textContent),
            above: header.top - Math.min(...lines.map((line) => line.getBoundingClientRect().top)),
            below: Math.max(...lines.map((line) => line.getBoundingClientRect().bottom)) - header.bottom,
          }
        })
        expect(drawn.cut, 'no line of the name is cut').toEqual([])
        expect(drawn.above, 'the name stays inside the bar').toBeLessThanOrEqual(0)
        expect(drawn.below, 'the name stays inside the bar').toBeLessThanOrEqual(0)
        await page.screenshot({ path: info.outputPath(`bar-${symbol}-${size.width}.png`) })
        await checkScreen(page)
      }
    })

    test('an index at 09:05 says the pre-open, as the dashboard does', async ({ page }, info) => {
      const now = ist(9, 5)
      await serve(page, { now })
      await serveStrip(page, now)
      await open(page, '/chart/NSE_INDEX/NIFTY')
      await expect(page.locator('[data-atm-leg]')).toHaveCount(2)
      await page.clock.runFor(1500)
      await expect(page.locator('[data-feed="pre-open"]').first()).toHaveText('Pre-open · opens 09:15')
      await expect(page.getByText('Market closed', { exact: true })).toHaveCount(0)
      await page.screenshot({ path: info.outputPath(`pre-open-${size.width}.png`) })
      await checkScreen(page)
    })
  })

/**
 * D2 (v0.28.0): the depth sheet at 5 and 30 levels. 30 are asked of the chart's own stream only while
 * the sheet wants them; the totals and the larger side stand above the levels, in sight on the
 * smallest phone; nothing is cut or scrolls sideways.
 */
for (const { viewport, larger } of [
  { viewport: { width: 360, height: 800 }, larger: false },
  { viewport: { width: 320, height: 640 }, larger: false },
  { viewport: { width: 320, height: 640 }, larger: true },
]) {
  const size = `${viewport.width} x ${viewport.height}${larger ? ', Larger text' : ''}`
  test.describe(`30 levels of depth on the chart at ${size} (D2)`, () => {
    test.use({ viewport })

    test('asks for them while the sheet wants them, and back for five when it closes', async ({ page }, info) => {
      const contract = { symbol: 'NIFTY27OCT2625900CE', exchange: 'NFO', oi: 1_206_500 }
      const served = await serve(page, { now: ist(10, 0, 30) })
      if (larger) await keep(page, LARGER)
      await open(page, `/chart/${contract.exchange}/${contract.symbol}`)
      await page.clock.runFor(500)
      const proxy = await socketOpened(served)
      const play = async (levels: number, i: number) => {
        const message = JSON.parse(frame(i, ist(10, 0, 31) + i * 1000, contract))
        const side = (best: number, step: number, quantity: number) =>
          Array.from({ length: levels }, (_, n) => ({ price: best + n * step, quantity: quantity * (n + 1), orders: 0 }))
        message.data.depth = { buy: side(142.25, -0.05, 65), sell: side(142.3, 0.05, 130) }
        proxy.send(JSON.stringify(message))
        await page.clock.runFor(100)
      }
      await play(5, 0)
      await page.getByTestId('depth-strip').click()
      const sheet = page.getByRole('dialog', { name: 'Market depth' })
      await settled(page, sheet)
      expect(served.asked).toEqual([5])
      await expect(sheet.getByRole('row')).toHaveCount(6)
      await expect(sheet.getByText('More is offered in these 5 levels: 2 times what is bid.')).toBeVisible()
      await page.screenshot({ path: info.outputPath('depth-5.png') })
      await checkScreen(page)

      await sheet.getByRole('button', { name: '30 levels' }).click()
      expect(served.asked).toEqual([5, 30])
      await expect(sheet.getByText('Asking Upstox for 30 levels.')).toBeVisible()
      await play(30, 1)
      await expect(sheet.getByRole('row')).toHaveCount(31)
      await expect(sheet.getByText('More is offered in these 30 levels: 2 times what is bid.')).toBeInViewport({ ratio: 1 })
      await page.screenshot({ path: info.outputPath('depth-30.png') })
      await checkScreen(page)
      const wide = await sheet.evaluate((el) =>
        [el, ...el.querySelectorAll<HTMLElement>('*')]
          .filter((part) => part.clientWidth > 1 && part.scrollWidth > part.clientWidth + 1) // not read-only text
          .map((part) => `${part.tagName} ${part.textContent?.slice(0, 40)}`)
      )
      expect(wide, 'parts of the sheet wider than their place').toEqual([])
      await sheet.getByRole('row').last().scrollIntoViewIfNeeded()
      await expect(sheet.getByRole('row').last()).toBeInViewport({ ratio: 1 })

      await page.keyboard.press('Escape')
      await expect(sheet).toHaveCount(0)
      expect(served.asked).toEqual([5, 30, 5])
    })
  })
}
