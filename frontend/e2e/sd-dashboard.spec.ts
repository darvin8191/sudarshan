/**
 * SUDARSHAN D9 (screens design 8.3): the dashboard on a phone, 360 x 800 with touch (320 and 412
 * wide with `SD_WIDTH`), in each state
 * of its table (market open with ticks, market closed, the feed down, the Upstox login lapsed)
 * and back from sleep. Every REST call is answered here and the market-data socket is a feed
 * synthesised in the proxy's message shape: nothing reaches Upstox, NSE or Telegram, and no
 * recorded market data is used. A screenshot of each state is kept as a test artifact.
 *
 *   npx playwright test e2e/sd-dashboard.spec.ts --project=chromium
 *
 * Each state asserts: no sideways scroll; every link, button and switch at least 48 x 48 CSS px
 * (a link stretched over its tile counts as the tile); the freshness words for the state, and no
 * "Real-time" without ticks; every up or down figure carries a sign or an arrow, not colour alone;
 * and no colour-contrast or colour-only link finding from axe inside the page.
 */
import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, test } from '@playwright/test'
import { notHere, watchUnrouted } from './sd-routes'

/** The phone's width: 360 unless said (`SD_WIDTH=320`, `SD_WIDTH=412`). */
const WIDTH = Number(process.env.SD_WIDTH) || 360
test.use({ viewport: { width: WIDTH, height: 800 }, deviceScaleFactor: 3, hasTouch: true, isMobile: true })

/** GA12: a request to the app's server that no fixture here answers fails the test. */
const routes = watchUnrouted()

const WS_PATH = '/__sd_market'
const IST_MS = 5.5 * 3_600_000

/** Epoch ms of an IST wall time: ist('2026-11-17', '09:15'). */
function ist(day: string, hhmm: string): number {
  const [h, m] = hhmm.split(':').map(Number)
  return Date.parse(`${day}T00:00:00Z`) - IST_MS + (h * 60 + m) * 60_000
}

/** The server's day facts for an ordinary trading day (instrument_session.day_facts). */
function dayFacts(day: string, next: string, expiries: string[] = []) {
  const hours = (open: string, close: string, cash: boolean) => ({
    pre_open: cash ? ist(day, '09:00') : null,
    open: ist(day, open),
    close: ist(day, close),
    auction_until: null,
  })
  return {
    day,
    trading_day: true,
    note: null,
    occasion: null,
    exchanges: {
      NSE: hours('09:15', '15:30', true),
      BSE: hours('09:15', '15:30', true),
      NFO: hours('09:15', '15:40', false),
      BFO: hours('09:15', '15:40', false),
      MCX: hours('09:00', '23:55', false),
    },
    expiries: expiries.map((underlying) => ({
      underlying,
      exchange: 'NFO',
      day,
      stops_at: ist(day, '15:40'),
    })),
    stock_expiries: [],
    next_open: ist(next, '09:15'),
  }
}

const INDICES: Record<string, { ltp: number; prev_close: number }> = {
  NIFTY: { ltp: 25912.35, prev_close: 25803.9 },
  BANKNIFTY: { ltp: 58104.2, prev_close: 58162.4 },
  INDIAVIX: { ltp: 12.41, prev_close: 12.17 },
}
const POSITION = 'NIFTY17NOV2625900CE'

/** The `count` weekdays before a day, the newest first (no holiday falls in these fixtures). */
function weekdaysBefore(day: string, count: number): string[] {
  const found: string[] = []
  for (let at = Date.parse(`${day}T12:00:00Z`) - 86_400_000; found.length < count; at -= 86_400_000) {
    const each = new Date(at)
    if (each.getUTCDay() % 6 !== 0) found.push(each.toISOString().slice(0, 10))
  }
  return found
}

interface State {
  name: string
  clock: string
  feed: 'ticks' | 'down'
  lapsed?: boolean
  next: string
  expiries?: string[]
  /** The platform is in Analyze mode (the sandbox): the app bar's chip is the wider one. */
  analyze?: boolean
  /** The kill switch is on: the app bar carries its chip as well (v0.16.0 phone review H1). */
  kill?: boolean
  /** The quote read gives no previous close, as Upstox's does in the evening (v0.26.0). */
  noPrevClose?: boolean
  /** Before 09:15 on 29 Dec: INDIA VIX's last close, dated that morning (E34). */
  vixWaits?: boolean
}

/** Display settings kept on the phone before the page loads: Larger text and Compact rows. */
const LARGER = { 'sudarshan-text': 'large', 'sudarshan-density': 'compact' }

async function keep(page: Page, values: Record<string, string>) {
  await page.addInitScript((entries) => {
    for (const [key, value] of entries) localStorage.setItem(key, value)
  }, Object.entries(values))
}

/** Answers the app's calls and plays the feed; returns a way to send the open sockets a tick. */
async function serve(page: Page, state: State) {
  const day = state.clock.slice(0, 10)
  await page.clock.install({ time: new Date(state.clock) })
  const json = (body: unknown, status = 200) => ({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
  const timings = (['NSE', 'BSE', 'NFO', 'BFO', 'MCX'] as const).map((exchange) => {
    const facts = dayFacts(day, state.next).exchanges[exchange]
    return { exchange, start_time: facts.open, end_time: facts.close }
  })
  const answers: Record<string, (body: unknown) => ReturnType<typeof json>> = {
    '/auth/session-status': () =>
      json({
        status: 'success',
        authenticated: true,
        logged_in: true,
        broker: 'upstox',
        user: 'owner',
        api_key: 'test-key',
        broker_session_expired: state.lapsed === true,
        active_sessions: 1,
      }),
    '/auth/csrf-token': () => json({ csrf_token: 'test' }),
    '/auth/app-info': () => json({ status: 'success', data: {} }),
    '/auth/analyzer-toggle': () =>
      json({ status: 'success', data: { analyze_mode: true, message: 'Analyze mode on' } }),
    '/auth/analyzer-mode': () => json({ status: 'success', data: { analyze_mode: state.analyze === true } }),
    '/api/broker/capabilities': () =>
      json({ status: 'success', data: { broker_type: 'equity', leverage_config: false } }),
    '/auth/dashboard-data': () =>
      state.lapsed
        ? json({ status: 'error', code: 'BROKER_SESSION_EXPIRED' }, 401)
        : json({
            status: 'success',
            data: {
              availablecash: '420000.00',
              collateral: '0',
              m2munrealized: '724.75',
              m2mrealized: '4200.00',
              utiliseddebits: '257000.00',
            },
          }),
    '/api/v1/positionbook': () =>
      json({
        status: 'success',
        data: [
          {
            symbol: POSITION,
            exchange: 'NFO',
            product: 'NRML',
            quantity: 65,
            average_price: 131.2,
            ltp: 142.35,
            pnl: 724.75,
            pnlpercent: 8.5,
          },
        ],
      }),
    // v0.26.0: read only once a position's own sheet is open: the order book and the lot size.
    '/api/v1/orderbook': () =>
      json({
        status: 'success',
        data: {
          orders: [
            {
              symbol: POSITION,
              exchange: 'NFO',
              action: 'BUY',
              quantity: 65,
              price: 0,
              trigger_price: 0,
              pricetype: 'MARKET',
              product: 'NRML',
              orderid: 'B1',
              order_status: 'complete',
              timestamp: `${day} 09:20:00`,
            },
          ],
          statistics: {},
        },
      }),
    '/api/v1/symbol': () =>
      json({ status: 'success', data: { name: 'NIFTY', lotsize: 65, tick_size: 0.05 } }),
    '/api/v1/holdings': () => json({ status: 'success', data: { holdings: [], statistics: {} } }),
    '/api/v1/multiquotes': () =>
      json({
        status: 'success',
        results: Object.entries(INDICES).map(([symbol, quote]) => ({
          symbol,
          exchange: 'NSE_INDEX',
          data: state.noPrevClose ? { ...quote, prev_close: 0 } : quote,
        })),
      }),
    // v0.26.0: an index's daily candles to the day before, read when the market is shut and this
    // phone did not see the session: the last of them is the close the day's change is from.
    '/api/v1/history': (body) => {
      const { symbol, interval } = body as { symbol: string; interval: string }
      const close = state.vixWaits ? INDICES[symbol]?.ltp : INDICES[symbol]?.prev_close
      const rows = weekdaysBefore(day, 2).map((each, index) => {
        const at = index === 0 ? close : close * 0.99
        return { timestamp: ist(each, '00:00') / 1000, open: at, high: at, low: at, close: at, volume: 0, oi: 0 }
      })
      return json({ status: 'success', data: interval === 'D' && close ? rows.reverse() : [] })
    },
    '/api/master-contract/status': () => json({ status: 'success', total_symbols: 120345 }),
    '/admin/api/timings': () => json({ status: 'success', data: [], market_status: timings }),
    '/admin/api/holidays': () => json({ status: 'success', data: [] }),
    '/api/websocket/config': () =>
      json({ status: 'success', websocket_url: `ws://${new URL(page.url()).host}${WS_PATH}` }),
    '/api/websocket/apikey': () => json({ status: 'success', api_key: 'test-key' }),
    '/sudarshan/session/today': () =>
      json({ status: 'success', data: dayFacts(day, state.next, state.expiries) }),
    '/sudarshan/autologin/status': () =>
      json({ status: 'success', data: { enabled: true, running: false, next_run: `${day}T08:35:00+05:30` } }),
    // SUDARSHAN D24: the Market today card: what FIIs and DIIs did in the last published session.
    '/sudarshan/market/api/flows': () =>
      json({
        status: 'success',
        data: {
          state: 'ok',
          words: null,
          awaited: null,
          figures: {
            fii: { day: '2026-11-16', bought: 11542.58, sold: 14076.89, net: -2534.31 },
            dii: { day: '2026-11-16', bought: 15436.64, sold: 12105.2, net: 3331.44 },
            days: [],
            month: null,
          },
        },
      }),
    '/sudarshan/risk/state': () =>
      json({
        status: 'success',
        data: state.kill ? { stage: 'on', kill_switch: { known: true, on: true } } : { stage: 'off' },
      }),
    '/sudarshan/screener/api/state': () =>
      json({ status: 'success', data: { enabled: false, screens: [] } }),
    // N12.4: the day's P&L as the journal recorded it (the P&L card's line; Live mode only).
    '/sudarshan/journal/api/day': () =>
      json({
        status: 'success',
        enabled: true,
        data: {
          day: Number(day.replaceAll('-', '')),
          points: [
            { minute: 571, pnl_paise: -115_000, complete: true },
            { minute: 605, pnl_paise: 120_000, complete: false },
            { minute: 608, pnl_paise: 150_000, complete: true },
            { minute: 642, pnl_paise: 420_000, complete: true },
            { minute: 659, pnl_paise: 380_000, complete: true },
          ],
          best: { pnl_paise: 420_000, at_ms: ist(day, '10:42') },
          worst: { pnl_paise: -115_000, at_ms: ist(day, '09:31') },
          now: {
            pnl_paise: 380_000,
            open_trades: 1,
            closed_trades: 2,
            fresh: true,
            waiting: 0,
            approximate: false,
            at_ms: ist(day, '11:00'),
          },
        },
      }),
    // GA12: read by this screen and left unanswered here on purpose, as before; listed so a new read fails.
    '/sudarshan/alerts/api/state': notHere,
    '/sudarshan/signals/api/state': notHere,
  }
  // The server can be held: it then takes the page's reads and the proxy's messages and answers
  // none of them until released, so a test can look at the screen the page drew on its own for as
  // long as it needs, however fast the page or slow the machine.
  const server = { held: false, waiting: [] as Array<() => void> }
  const answerOrHold = (answer: () => void) => {
    if (server.held) server.waiting.push(answer)
    else answer()
  }
  const hold = () => {
    server.held = true
  }
  const release = () => {
    server.held = false
    for (const answer of server.waiting.splice(0)) answer()
  }
  /** How many times the page asked each path. */
  const asked = new Map<string, number>()
  await page.route(
    (url) => /^\/(api|auth|sudarshan|admin|socket\.io)\//.test(url.pathname),
    (route) => {
      const path = new URL(route.request().url()).pathname
      if (path.startsWith('/socket.io/')) return route.abort()
      asked.set(path, (asked.get(path) ?? 0) + 1)
      const answer = answers[path]
      const sent = () => (route.request().method() === 'POST' ? route.request().postDataJSON() : null)
      answerOrHold(() => void (answer ? route.fulfill(answer(sent())) : routes.refuse(route)))
    }
  )

  const open = new Set<import('@playwright/test').WebSocketRoute>()
  const tick = (symbol: string, exchange: string, ltp: number, prevClose?: number, tradedAt?: number) => {
    for (const socket of open) {
      socket.send(
        JSON.stringify({
          type: 'market_data',
          symbol,
          exchange,
          data: {
            ltp,
            ...(prevClose ? { prev_close: prevClose } : {}),
            ...(tradedAt ? { last_trade_time: tradedAt } : {}),
          },
        })
      )
    }
  }
  const ticks = () => {
    for (const [symbol, quote] of Object.entries(INDICES)) {
      // In the evening the feed's one frame: the closing value, its previous close moved on to it.
      if (state.noPrevClose) tick(symbol, 'NSE_INDEX', quote.ltp, quote.ltp, ist(day, '15:44'))
      else if (state.vixWaits)
        tick(symbol, 'NSE_INDEX', quote.ltp, symbol === 'INDIAVIX' ? quote.ltp : quote.prev_close, ist(day, '09:09'))
      else tick(symbol, 'NSE_INDEX', quote.ltp, quote.prev_close)
    }
    tick(POSITION, 'NFO', 145)
  }
  await page.routeWebSocket(
    (url) => url.pathname === WS_PATH,
    (socket) => {
      if (state.feed === 'down') {
        socket.close({ code: 1011, reason: 'feed down' })
        return
      }
      open.add(socket)
      socket.onClose(() => open.delete(socket))
      socket.onMessage((raw) => {
        const answer = () => {
          const message = JSON.parse(String(raw))
          if (message.action === 'authenticate') {
            socket.send(JSON.stringify({ type: 'auth', status: 'success' }))
          }
          if (message.action === 'subscribe') {
            socket.send(JSON.stringify({ type: 'subscribe', status: 'success' }))
            ticks()
          }
        }
        answerOrHold(answer)
      })
    }
  )
  await page.goto('/dashboard')
  await page.clock.resume()
  await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible()
  /** How many sockets the page holds open. */
  const sockets = () => open.size
  return { ticks, tick, hold, release, sockets, asked }
}

/** The page's own checks: sideways scroll, small targets, colour-only figures. */
async function pageChecks(page: Page) {
  return page.evaluate(() => {
    const small: string[] = []
    let targets = 0
    for (const el of document.querySelectorAll<HTMLElement>(
      'main a[href], main button, main [role="switch"], nav a[href], nav button'
    )) {
      const box = el.getBoundingClientRect()
      if (box.width === 0 || box.height === 0 || el.closest('.tsqd-parent-container')) continue
      targets += 1
      let width = box.width
      let height = box.height
      const after = getComputedStyle(el, '::after')
      if (after.position === 'absolute' && after.content !== 'none') {
        let holder = el.parentElement
        while (holder && getComputedStyle(holder).position === 'static') holder = holder.parentElement
        const tile = holder?.getBoundingClientRect()
        if (tile) {
          width = Math.max(width, tile.width)
          height = Math.max(height, tile.height)
        }
      }
      if (width < 47.5 || height < 47.5) {
        small.push(`${(el.textContent || el.getAttribute('aria-label') || '').trim()} ${width}x${height}`)
      }
    }
    const figures = [
      ...document.querySelectorAll<HTMLElement>('main [class*="--up)"], main [class*="--down)"]'),
    ].filter((el) => el.textContent?.trim())
    const colourOnly = figures
      .filter((el) => !/[+−]/.test(el.textContent ?? '') && !el.querySelector('[data-direction]'))
      .map((el) => el.textContent?.trim())
    const doc = document.documentElement
    return {
      sideways: doc.scrollWidth > doc.clientWidth,
      targets,
      small,
      figures: figures.length,
      colourOnly,
      realTime: document.querySelectorAll('[data-feed="live"]').length,
    }
  })
}

/**
 * The app bar as the phone draws it: how far the page scrolls sideways, how far the profile menu
 * and each script of the name reach past what holds them, and the size the caps and the
 * Devanagari are seen at. Under Larger text the bar is drawn at its usual size (theme.css,
 * `sd-app-bar`), so a computed size is taken through the zoom it is drawn with.
 *
 * Read once no face the page asked for is still loading (v0.19.0 phone review L10): read while the
 * web fonts load, the bar was laid out in the fallback face and the caps came out 7.91 px against
 * their 8 px floor, a moment before the phone shows them at their size. A face that is refused
 * (the "before the fonts arrive" cases) has finished loading too, so those still measure the
 * fallback. The app bar case whose fonts arrive late proves the wait.
 */
async function measureBar(page: Page) {
  await expect
    .poll(() => page.evaluate(async () => (await document.fonts.ready).status))
    .toBe('loaded')
  return page.evaluate(() => {
    const doc = document.documentElement
    const row = document.querySelector('[data-testid="navbar-row"]') as HTMLElement
    const right = (el: Element | null) => el?.getBoundingClientRect().right ?? Number.NaN
    const caps = row.querySelector('.sd-lockup__latin') as HTMLElement & { currentCSSZoom?: number }
    const clip = (row.querySelector('.sd-lockup--bar') as HTMLElement).getBoundingClientRect()
    const mark = row.querySelector('.sd-lockup__wordmark') as SVGElement
    const zoom = caps.currentCSSZoom ?? 1
    // How far the last letter of SUDARSHAN reaches past the box that clips the lockup (delta
    // review L5: `toBeVisible` passes on a name cut to "SUDARSH"). The letters' own extent:
    // the tracking after the last letter is space, not ink.
    const range = document.createRange()
    range.selectNodeContents(caps)
    const tracking = (Number.parseFloat(getComputedStyle(caps).letterSpacing) || 0) * zoom
    return {
      sideways: doc.scrollWidth - doc.clientWidth,
      menu: right(row.querySelector('[aria-label="Open user menu"]')) - doc.clientWidth,
      // How far each script reaches past what clips it (the home link, the lockup's box).
      wordmark: right(mark) - Math.min(right(row.querySelector('a[href="/dashboard"]')), clip.right),
      latin: range.getBoundingClientRect().right - tracking - clip.right,
      words: caps.textContent,
      capsPx: Number.parseFloat(getComputedStyle(caps).fontSize) * zoom,
      // v0.16.0 phone review H1: "whole" passed on a name 14 px tall; it must stay readable.
      markPx: mark.getBoundingClientRect().height,
    }
  })
}

/** Both names whole and readable, and the bar inside the screen. */
function expectWholeBar(measured: Awaited<ReturnType<typeof measureBar>>, capsFloor: boolean) {
  expect(measured.words).toBe('SUDARSHAN')
  expect(measured.sideways, 'no sideways scroll').toBeLessThanOrEqual(0)
  expect(measured.menu, 'the profile menu ends inside the screen').toBeLessThanOrEqual(0)
  expect(measured.wordmark, 'the Devanagari name is whole').toBeLessThanOrEqual(0.5)
  expect(measured.latin, 'SUDARSHAN is whole, never cut mid-word').toBeLessThanOrEqual(0.5)
  expect(measured.markPx, 'the Devanagari name stays readable').toBeGreaterThanOrEqual(24)
  if (capsFloor) expect(measured.capsPx, 'the caps stay readable').toBeGreaterThanOrEqual(8)
}

async function axeFindings(page: Page) {
  const scan = await new AxeBuilder({ page })
    .include('main')
    .withRules(['color-contrast', 'link-in-text-block'])
    .analyze()
  return scan.violations.map((each) => `${each.id}: ${each.nodes.map((node) => node.target).join(' ')}`)
}

const STATES: Array<State & { words: Array<string | RegExp>; live: boolean }> = [
  {
    name: 'market open with ticks',
    clock: '2026-11-17T11:00:00+05:30',
    feed: 'ticks',
    next: '2026-11-18',
    expiries: ['NIFTY'],
    words: [/Open · closes 15:30/, 'Expiry today: NIFTY · stops 15:40', 'NIFTY 25,900 CE'],
    live: true,
  },
  {
    name: 'market closed',
    clock: '2026-11-16T16:10:00+05:30',
    feed: 'ticks',
    next: '2026-11-17',
    words: [/Closed · opens Tue 09:15/, 'Market closed'],
    live: false,
  },
  {
    name: 'feed down',
    clock: '2026-11-17T11:00:00+05:30',
    feed: 'down',
    next: '2026-11-18',
    words: [/Open · closes 15:30/, /Connecting|Reconnecting/],
    live: false,
  },
  {
    name: 'Upstox login lapsed',
    clock: '2026-11-17T07:30:00+05:30',
    feed: 'ticks',
    lapsed: true,
    next: '2026-11-18',
    words: ["Prices and orders need today's Upstox login", 'Upstox login needed', 'Auto login runs at 08:35'],
    live: false,
  },
  {
    // v0.25.0: the line under the tiles says the pre-open, as the status row does (the P&L card of
    // an option follows F&O's own hours, phone review L3).
    name: 'pre-open',
    clock: '2026-11-17T09:05:00+05:30',
    feed: 'ticks',
    next: '2026-11-18',
    words: [/Pre-open · opens 09:15/],
    live: false,
  },
]

test.describe(`the dashboard at ${WIDTH} x 800`, () => {
  // The app bar (SCR-P item 5). Its account end grows: "Analyze" is wider than "Live", and until
  // the faces arrive the lockup's tracked caps are a fifth wider in the fallback face. Before the
  // fix each widened the page by 5 to 12 px at 360 (and the faces are refused on a dev server
  // whose node_modules is a link, which is how the four states above first failed). The lockup's
  // icon now steps aside instead; both scripts and every control stay inside the screen.
  // v0.16.0 phone review H1: with the kill switch chip and Larger text it read "सुद" in Analyze
  // mode, 14 px tall; the bar is now drawn at its usual size under Larger text.
  for (const bar of [
    { name: 'in Analyze mode', analyze: true, fonts: true },
    { name: 'before the fonts arrive', analyze: false, fonts: false },
    { name: 'in Analyze mode before the fonts arrive', analyze: true, fonts: false },
    { name: 'in Analyze mode with the kill switch chip', analyze: true, fonts: true, kill: true },
    { name: 'in Live mode with the kill switch chip and Larger text', analyze: false, fonts: true, kill: true, larger: true },
    { name: 'in Analyze mode with the kill switch chip and Larger text', analyze: true, fonts: true, kill: true, larger: true },
    { name: 'in Analyze mode with the kill switch chip and Larger text before the fonts arrive', analyze: true, fonts: false, kill: true, larger: true },
    { name: 'in Analyze mode with the kill switch chip and Larger text, the fonts arriving late', analyze: true, fonts: true, kill: true, larger: true, late: true },
  ]) {
    test(`the app bar never widens the page: ${bar.name}`, async ({ page }, info) => {
      if (!bar.fonts) await page.route('**/*.woff2', (route) => route.abort())
      if (bar.late)
        await page.route('**/*.woff2', async (route) => {
          await new Promise((arrive) => setTimeout(arrive, 1_500))
          await route.continue()
        })
      if (bar.larger) await keep(page, LARGER)
      await serve(page, { ...STATES[0], analyze: bar.analyze, kill: bar.kill })
      await expect(page.getByTestId('status-row')).toHaveAttribute('data-ready', 'true')
      await expect(page.getByTestId('navbar-row').getByText(bar.analyze ? 'Analyze' : 'Live').last()).toBeVisible()
      if (bar.kill) await expect(page.getByTestId('navbar-row').getByTestId('risk-chip')).toBeVisible()
      if (bar.larger) await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
      const measured = await measureBar(page)
      await page.screenshot({ path: info.outputPath(`bar-${bar.name.replaceAll(' ', '-')}.png`) })
      expectWholeBar(measured, bar.fonts)
      await expect(page.getByTestId('navbar-row').getByText('SUDARSHAN')).toBeVisible()
    })
  }

  // N12.4 (M3.3): the day's recorded P&L under the card's total. The best and the worst each
  // stay whole on a line, the gap is said in words, the line's end moves with a tick, and no
  // tick asks the server for anything.
  for (const text of ['usual', 'Larger'] as const) {
    test(`the day's line under the P&L total, ${text} text`, async ({ page }, info) => {
      if (text === 'Larger') await keep(page, LARGER)
      const { tick, asked } = await serve(page, STATES[0])
      const line = page.getByTestId('day-line')
      await expect(line).toBeVisible()
      if (text === 'Larger') await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
      await expect(line.getByText('Best +₹4,200.00 at 10:42')).toBeVisible()
      await expect(line.getByText('worst −₹1,150.00 at 09:31')).toBeVisible()
      await expect(line.getByText('No price for 3 minutes from 10:05')).toBeVisible()
      await expect(line.getByText(/From your fills, before charges/)).toBeVisible()
      const shape = () =>
        line.evaluate((el) => ({
          // each of the two is one box: a wrap moves a whole one, never half of it
          split: [...el.querySelectorAll('p:first-of-type span')].filter(
            (span) => span.getClientRects().length > 1
          ).length,
          runs: el.querySelectorAll('svg path').length,
          wide: el.getBoundingClientRect().right > document.documentElement.clientWidth,
          d: [...el.querySelectorAll('svg path')].map((path) => path.getAttribute('d')).join(' '),
          name: el.querySelector('svg')?.getAttribute('aria-label') ?? '',
        }))
      const before = await shape()
      expect(before.split).toBe(0)
      expect(before.runs).toBe(2) // broken at the gap: nothing joins 10:04 to 10:08
      expect(before.wide).toBe(false)
      await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
      tick(POSITION, 'NFO', 165)
      await expect.poll(async () => (await shape()).d).not.toBe(before.d)
      expect((await shape()).name).not.toBe(before.name)
      expect(asked.get('/sudarshan/journal/api/day')).toBe(1)
      const checks = await pageChecks(page)
      expect(checks.sideways).toBe(false)
      expect(checks.colourOnly).toEqual([])
      await page.screenshot({ path: info.outputPath(`day-line-${text}.png`) })
    })
  }

  // SUDARSHAN D24: the small card that opens Market today; it asks once and follows no price.
  test('the Market today card says what FIIs and DIIs did, with the day, and is one link', async ({ page }, info) => {
    const { asked } = await serve(page, STATES[0])
    const card = page.getByRole('link', { name: /Market today/ })
    await expect(card).toContainText('\u2212\u20b92,534 Cr')
    await expect(card).toContainText('+\u20b93,331 Cr')
    await expect(card).toContainText('Cash, Mon 16 Nov')
    await expect(card).toHaveAttribute('href', '/market')
    expect(asked.get('/sudarshan/market/api/flows')).toBe(1)
    await card.scrollIntoViewIfNeeded()
    await page.screenshot({ path: info.outputPath(`market-card-${WIDTH}.png`) })
  })

  test('in Analyze mode the dashboard asks the journal for no day line', async ({ page }) => {
    const { asked } = await serve(page, { ...STATES[0], analyze: true })
    await expect(page.getByTestId('status-row')).toHaveAttribute('data-ready', 'true')
    await expect(page.getByTestId('pnl-total')).toBeVisible()
    await expect(page.getByTestId('day-line')).toHaveCount(0)
    expect(asked.get('/sudarshan/journal/api/day')).toBeUndefined()
  })

  // The app shell's toast (SCR-P item 6): its close button was a 20 px circle on the toast's corner
  // and a success sentence read 3.9:1 on its fill. Switching mode raises a success toast.
  test('the shell toast: a 48 dp close button and a success sentence that keeps its contrast', async ({ page }, info) => {
    await serve(page, STATES[0])
    await expect(page.getByTestId('status-row')).toHaveAttribute('data-ready', 'true')
    const toaster = page.locator('[data-sonner-toaster]')
    const toast = toaster.locator('[data-sonner-toast][data-type="success"]')
    // The toast closes itself after the alert setting's 3 s, and 2 s after the switch the app
    // raises the sandbox warning in front of it: on a slow machine the close button was covered
    // or gone by the time it was tapped. A pointer resting on the toasts stops their timers (the
    // library's own pause) and lays them out one under another, so the page's timers stand
    // still from the switch until the pointer is there. The pause is a second ahead, so that it
    // lands in the page's future however long the call takes.
    await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 1_000)
    await page.getByRole('button', { name: 'Switch to Analyze mode' }).tap()
    // The library puts a toast up from a timer of no delay: the clock is run a frame at a time.
    await expect(async () => {
      await page.clock.runFor(16)
      await expect(toast).toHaveAttribute('data-mounted', 'true', { timeout: 100 })
    }).toPass({ timeout: 10_000 })
    await toast.hover()
    await expect(toast).toHaveAttribute('data-expanded', 'true')
    // Time runs again (axe needs the page's timers). The warning comes in beside the toast, and
    // the checks wait until nothing in the toaster moves.
    await page.clock.resume()
    await expect(toaster.locator('[data-sonner-toast][data-type="warning"]')).toHaveAttribute('data-mounted', 'true')
    await expect.poll(() => toaster.evaluate((list) => list.getAnimations({ subtree: true }).length)).toBe(0)
    await expect(toast).toContainText('Switched to Analyze mode')
    const close = toast.getByRole('button', { name: 'Close toast' })
    const box = await close.boundingBox()
    const around = await toast.boundingBox()
    expect(box?.width, 'close button width').toBeGreaterThanOrEqual(47.5)
    expect(box?.height, 'close button height').toBeGreaterThanOrEqual(47.5)
    // Inside the toast, and clear of the sentence.
    expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual((around?.x ?? 0) + (around?.width ?? 0) + 0.5)
    const words = await toast.locator('[data-title]').boundingBox()
    expect((words?.x ?? 0) + (words?.width ?? 0)).toBeLessThanOrEqual((box?.x ?? 0) + 0.5)
    const scan = await new AxeBuilder({ page }).include('[data-sonner-toaster]').withRules(['color-contrast']).analyze()
    expect(scan.violations.map((each) => `${each.id}: ${each.nodes.map((node) => node.failureSummary).join(' ')}`)).toEqual([])
    const read = scan.passes.find((each) => each.id === 'color-contrast')?.nodes.map((node) => node.html) ?? []
    expect(read.some((html) => html.includes('Switched to Analyze mode')), 'the success sentence was read').toBe(true)
    await page.screenshot({ path: info.outputPath('toast.png') })
    await close.tap()
    await expect(toast).toHaveCount(0)
  })

  for (const state of STATES) {
    test(state.name, async ({ page }, info) => {
      await serve(page, state)
      await expect(page.getByTestId('status-row')).toHaveAttribute('data-ready', 'true')
      for (const words of state.words) {
        await expect(page.getByText(words).first()).toBeVisible()
      }
      if (!state.lapsed) await titleAndLine(page)
      if (state.live) await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
      else await expect(page.locator('[data-feed="live"]')).toHaveCount(0)

      const checks = await pageChecks(page)
      expect(checks.sideways, 'no sideways scroll').toBe(false)
      expect(checks.targets, 'targets measured').toBeGreaterThan(10)
      expect(checks.small, 'targets under 48 x 48').toEqual([])
      if (!state.lapsed) expect(checks.figures, 'up and down figures read').toBeGreaterThan(2)
      expect(checks.colourOnly, 'figures told by colour alone').toEqual([])
      expect(await axeFindings(page)).toEqual([])
      await page.screenshot({ path: info.outputPath(`${state.name.replaceAll(' ', '-')}.png`), fullPage: true })
    })
  }

  // v0.25.0; phone review L3: the P&L card holds an NFO option, and F&O has no pre-open, so the card
  // follows the options' own hours (it said "Pre-open · opens 09:15" too).
  test('pre-open: the line under the tiles says it; the P&L card of an option says Market closed', async ({ page }, info) => {
    await serve(page, STATES.find((state) => state.name === 'pre-open') as State)
    await expect(page.getByTestId('status-row')).toHaveAttribute('data-ready', 'true')
    const indices = page.getByRole('region', { name: 'Indices' })
    await expect(indices.locator('[data-feed]')).toHaveText('Pre-open · opens 09:15')
    const pnl = page.getByRole('region', { name: "Today's P&L" })
    await expect(pnl.locator('[data-feed]')).toHaveText('Market closed')
    await expect(pnl.getByText(/Pre-open/)).toHaveCount(0)
    await expect(page.locator('[data-feed="pre-open"]')).toHaveCount(1)
    await page.screenshot({ path: info.outputPath('pre-open-pnl.png') })
  })

  // E34, his phone on 29 Dec at 09:08: NIFTY 50 and NIFTY BANK moved with the pre-open, and INDIA
  // VIX, which NSE works out from 09:15 on, read 0.00%. It keeps the last session's change, named.
  for (const width of [360, 320])
    test(`pre-open, ${width} px: INDIA VIX keeps the last session's change, and the line names its day`, async ({ page }, info) => {
      await page.setViewportSize({ width, height: 800 })
      await serve(page, {
        name: 'pre-open values',
        clock: '2026-11-17T09:09:30+05:30',
        feed: 'ticks',
        next: '2026-11-18',
        vixWaits: true,
      })
      await expect(page.getByTestId('status-row')).toHaveAttribute('data-ready', 'true')
      const tiles = page.getByTestId('index-strip').getByRole('listitem')
      await expect(tiles.nth(0)).toContainText('+0.42%')
      await expect(tiles.nth(1)).toContainText('−0.10%')
      await expect(tiles.nth(2)).toContainText('+1.01%')
      const indices = page.getByRole('region', { name: 'Indices' })
      await expect(indices.locator('[data-feed]')).toHaveText('Pre-open · opens 09:15')
      await expect(indices.getByTestId('index-change-of')).toHaveText('· INDIA VIX: change on Mon 16 Nov')
      const checks = await pageChecks(page)
      expect(checks.sideways, 'no sideways scroll').toBe(false)
      expect(await axeFindings(page)).toEqual([])
      await page.screenshot({ path: info.outputPath(`pre-open-vix-${width}.png`) })
    })

  // v0.26.0: opened in the evening, when the feed's previous close has moved on to the index's own
  // last value and the quote carries none: every tile shows the day's change (INDIA VIX had no line
  // on 14 Dec), and the line under them says whose change it is, whole on a narrow phone too.
  for (const width of [360, 320])
    test(`market closed, ${width} px: every index keeps the day's change, and the line names the day`, async ({ page }, info) => {
      await page.setViewportSize({ width, height: 800 })
      const served = await serve(page, {
        name: 'evening',
        clock: '2026-11-16T18:30:00+05:30',
        feed: 'ticks',
        next: '2026-11-17',
        noPrevClose: true,
      })
      await expect(page.getByTestId('status-row')).toHaveAttribute('data-ready', 'true')
      const tiles = page.getByTestId('index-strip').getByRole('listitem')
      await expect(tiles.nth(0)).toContainText('+0.42%')
      await expect(tiles.nth(1)).toContainText('−0.10%')
      await expect(tiles.nth(2)).toContainText('+1.97%')
      const indices = page.getByRole('region', { name: 'Indices' })
      await expect(indices.locator('[data-feed]')).toHaveText('Market closed')
      const whose = indices.getByTestId('index-change-of')
      await expect(whose).toHaveText('· change on Mon 16 Nov')
      const box = (await whose.boundingBox()) as DOMRect
      expect(box.x + box.width, 'the words end inside the screen').toBeLessThanOrEqual(width - 16)
      const checks = await pageChecks(page)
      expect(checks.sideways, 'no sideways scroll').toBe(false)
      expect(checks.colourOnly, 'figures told by colour alone').toEqual([])
      expect(await axeFindings(page)).toEqual([])
      const reads = () => served.asked.get('/api/v1/history')
      expect(reads(), 'one read an index').toBe(3)
      await page.waitForTimeout(1000) // four a second: another would have gone out by now
      expect(reads(), 'and no other').toBe(3)
      await page.screenshot({ path: info.outputPath(`evening-${width}.png`) })
    })

  // N16.1 (decision O3): a price socket refused from the start says "Connecting" for 10 s only;
  // then the P&L card and the index strip say they are not connected to prices, with the time
  // their figures were read, and the total is greyed, keeping its sign and arrow.
  test('feed down past the first 10 s: not connected, with the read time, the total greyed', async ({ page }, info) => {
    await serve(page, STATES[2])
    await expect(page.getByTestId('status-row')).toHaveAttribute('data-ready', 'true')
    await notConnectedChecks(page, info.outputPath('feed-down-not-connected.png'))
  })

  test('back from sleep: reconnecting from the first frame, real-time again with the ticks', async ({ page }, info) => {
    await wake(page, info.outputPath('waking.png'))
  })
})

/** Back from 12 minutes asleep: "Reconnecting" with the age of the figures, then real-time. */
async function wake(page: Page, shot: string) {
  const { ticks, hold, release, sockets } = await serve(page, STATES[0])
  await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
  await titleAndLine(page, /^Real-time$/)

  // The phone sleeps for 12 minutes: the shared socket closes 5 s after the page hides.
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' })
    document.dispatchEvent(new Event('visibilitychange'))
  })
  await page.clock.fastForward('12:00')
  // v0.16.0 phone review M2 (found in the options spec; this one raced the same way): the page
  // wakes only once that socket has closed. The 5 s are set when the page has taken the hide
  // in, which a busy machine can do after the jump; the wait is for the close itself.
  await expect.poll(sockets, { message: 'the socket closes while the page is hidden', timeout: 15_000 }).toBe(0)
  // The server answers nothing until the waking screen has been read. Waking, the page reads
  // its prices again while the socket is down and signs a new socket in, and either answer can
  // land, and change the words below, before a slow machine has looked at them.
  hold()
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'visible' })
    document.dispatchEvent(new Event('visibilitychange'))
  })
  // Within a frame of the wake nothing says Real-time over the old figures.
  await expect(page.getByText(/Reconnecting · updated (12|11)m ago/).first()).toBeVisible()
  await expect(page.locator('[data-feed="live"]')).toHaveCount(0)
  // The widest line the card says with ticks due: whole, and the title still on one line.
  await titleAndLine(page, /^Reconnecting · updated (12|11)m ago$/)
  await page.screenshot({ path: shot })
  // The socket comes back, signs in and subscribes; the next ticks make it real-time again.
  release()
  ticks()
  await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
  await expect(page.getByText(/Open · closes 15:30/)).toBeVisible()
}

/**
 * Left open 4 of N16.1: the P&L card's title keeps one line whatever its feed line says (it
 * wrapped beside "Not connected to prices"), and every piece of the feed line is inside the card
 * and clear of the title, beside it or under it.
 */
async function titleAndLine(page: Page, words?: RegExp) {
  const card = page.locator('section[aria-labelledby="sd-pnl-title"]')
  if (words) await expect(card.locator('[data-feed]')).toHaveText(words)
  const seen = await card.evaluate(async (section) => {
    await document.fonts.ready
    const range = document.createRange()
    const title = section.querySelector('#sd-pnl-title') as HTMLElement
    range.selectNodeContents(title)
    const lines = new Set([...range.getClientRects()].map((rect) => Math.round(rect.top))).size
    const head = title.getBoundingClientRect()
    const edge = section.getBoundingClientRect()
    const feed = section.querySelector('[data-feed]')
    if (feed) range.selectNodeContents(feed)
    const pieces = feed ? [...range.getClientRects()].filter((rect) => rect.width > 0 && rect.height > 0) : []
    return {
      lines,
      outside: pieces.filter((rect) => rect.left < edge.left - 0.5 || rect.right > edge.right + 0.5).length,
      over: pieces.filter(
        (rect) => rect.left < head.right && rect.right > head.left && rect.top < head.bottom && rect.bottom > head.top
      ).length,
    }
  })
  expect(seen, `the title on one line; the feed line inside the card and clear of the title`).toEqual({
    lines: 1,
    outside: 0,
    over: 0,
  })
}

/**
 * N16.1: the first 10 s say "Connecting"; past them the P&L card's line and the index strip's say
 * "Not connected to prices · figures read HH:MM:SS", the total greyed with its sign, nothing says
 * Real-time, the line stays whole inside the screen and nothing scrolls sideways.
 */
async function notConnectedChecks(page: Page, shot: string) {
  const card = page.locator('section[aria-labelledby="sd-pnl-title"]')
  await expect(card.locator('[data-feed="connecting"]')).toHaveText('Connecting')
  await expect(page.getByTestId('pnl-total')).not.toHaveClass(/text-muted-foreground/)
  await titleAndLine(page, /^Connecting$/)
  await page.clock.fastForward(11_000)
  const line = card.locator('[data-feed="not-connected"]')
  await expect(line).toHaveText(/^Not connected to prices · figures read 11:00:\d\d$/)
  await titleAndLine(page, /^Not connected to prices · figures read 11:00:\d\d$/)
  await expect(page.locator('section[aria-label="Indices"] [data-feed="not-connected"]')).toHaveText(
    /^Not connected to prices · figures read 11:00:\d\d$/
  )
  await expect(page.getByTestId('pnl-total')).toHaveClass(/text-muted-foreground/)
  await expect(page.getByTestId('pnl-total')).toContainText('+₹')
  await expect(page.locator('[data-feed="live"]')).toHaveCount(0)
  const box = await line.boundingBox()
  const cardBox = await card.boundingBox()
  expect(box && cardBox && box.x + box.width <= cardBox.x + cardBox.width + 0.5, 'the line inside its card').toBe(true)
  const checks = await pageChecks(page)
  expect(checks.sideways, 'no sideways scroll').toBe(false)
  expect(checks.small, 'targets under 48 x 48').toEqual([])
  expect(checks.colourOnly, 'figures told by colour alone').toEqual([])
  await page.screenshot({ path: shot, fullPage: true })
}

test.describe('the P&L card at 320 x 640 with Larger text (N16.1)', () => {
  test.use({ viewport: { width: 320, height: 640 }, deviceScaleFactor: 3, hasTouch: true, isMobile: true })

  test('not connected, with the read time, whole on a narrow phone', async ({ page }, info) => {
    await keep(page, LARGER)
    await serve(page, STATES[2])
    await expect(page.getByTestId('status-row')).toHaveAttribute('data-ready', 'true')
    await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
    await notConnectedChecks(page, info.outputPath('feed-down-not-connected-320-large.png'))
  })

  test('back from sleep: reconnecting, whole beside or under a one-line title', async ({ page }, info) => {
    await keep(page, LARGER)
    await wake(page, info.outputPath('waking-320-large.png'))
    await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
  })
})

// v0.26.0 (M3.3): a position's row opened only its chart. It opens that position's own sheet, the
// Positions page's, over the dashboard: its actions whole and in reach, its chart one tap away,
// and the phone's Back closes it (or the step taken from it) before it leaves the dashboard. No
// test here presses Place or the question's Exit; an order address is refused and fails the test.
for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`a position's own sheet over the dashboard, ${screen.name} (M3.3)`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      deviceScaleFactor: 3,
      hasTouch: true,
      isMobile: true,
    })
    let sent: string[] = []
    test.beforeEach(() => {
      sent = []
    })
    test.afterEach(() => {
      expect(sent, 'an order call: no test here sends one').toEqual([])
    })

    const openDashboard = async (page: Page) => {
      if (screen.larger) await keep(page, LARGER)
      await page.route(
        (url) =>
          /(order|position|positions|orders)$/.test(url.pathname) &&
          !url.pathname.startsWith('/api/') &&
          !url.pathname.startsWith('/sudarshan/'),
        (route) => {
          if (route.request().method() === 'GET') return route.fallback()
          sent.push(new URL(route.request().url()).pathname)
          return route.fulfill({ status: 400, body: '{"status":"error","message":"This is a test."}' })
        }
      )
      const served = await serve(page, STATES[0])
      await expect(page.getByTestId('status-row')).toHaveAttribute('data-ready', 'true')
      if (screen.larger) await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
      return served
    }
    const row = (page: Page) => page.getByRole('button', { name: /^NIFTY 25,900 CE/ })
    const sheet = (page: Page) => page.getByRole('dialog', { name: 'NIFTY 25,900 CE' })
    /** A finger on the row's middle, which must be the row, on screen. */
    const tapRow = async (page: Page) => {
      await row(page).scrollIntoViewIfNeeded()
      const box = (await row(page).boundingBox()) as { x: number; y: number; width: number; height: number }
      const at = { x: box.x + box.width / 2, y: box.y + box.height / 2 }
      await page.touchscreen.tap(at.x, at.y)
      return at
    }
    /** Every control of an open dialog: a 48 dp target, whole and inside it, and it inside the screen. */
    const whole = async (page: Page, dialog: ReturnType<typeof sheet>) => {
      await expect.poll(() => dialog.evaluate((node) => node.getAnimations({ subtree: true }).filter((each) => each.effect?.getComputedTiming().iterations !== Infinity).length)).toBe(0)
      const seen = await dialog.evaluate((node) => {
        const edge = node.getBoundingClientRect()
        const body = node.querySelector('.overflow-y-auto') ?? node
        return {
          edge: { left: edge.left, right: edge.right, top: edge.top, bottom: edge.bottom },
          sideways: body.scrollWidth > body.clientWidth + 1,
          controls: [...node.querySelectorAll<HTMLElement>('button, a[href]')].map((el) => {
            const box = el.getBoundingClientRect()
            return {
              name: (el.getAttribute('aria-label') ?? el.textContent ?? '').trim(),
              small: box.width < 47.5 || box.height < 47.5,
              outside: box.left < edge.left - 0.5 || box.right > edge.right + 0.5,
              cut: el.scrollWidth > el.clientWidth + 1,
            }
          }),
        }
      })
      expect(seen.edge.left).toBeGreaterThanOrEqual(-0.5)
      expect(seen.edge.right).toBeLessThanOrEqual(screen.width + 0.5)
      expect(seen.edge.top).toBeGreaterThanOrEqual(0)
      expect(seen.edge.bottom).toBeLessThanOrEqual(screen.height + 0.5)
      expect(seen.sideways, 'the dialog does not scroll sideways').toBe(false)
      expect(seen.controls.filter((each) => each.small || each.outside || each.cut)).toEqual([])
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
      return seen.controls.map((each) => each.name)
    }

    test('the row opens it whole, its chart one tap away, and Back closes it first', async ({ page }, info) => {
      const { asked } = await openDashboard(page)
      expect(asked.get('/api/v1/orderbook'), 'nothing read for a sheet nobody opened').toBeUndefined()
      // The row is one target, 48 dp, its P&L in it.
      const target = (await row(page).boundingBox()) as { width: number; height: number }
      expect(target.height).toBeGreaterThanOrEqual(48)
      await expect(row(page)).toContainText(/₹/)
      await tapRow(page)
      await expect(sheet(page)).toBeVisible()
      await expect(sheet(page)).not.toHaveAttribute('data-settling', 'true')
      await expect(sheet(page).getByRole('button', { name: 'Stop', exact: true })).toBeEnabled()
      const names = await whole(page, sheet(page))
      expect(names.map((name) => name.replace(/^(Exit|Add)(?! part).*/, '$1'))).toEqual([
        'Close',
        'Exit',
        'Add',
        'Stop',
        'Target',
        'Exit part',
        'Alert on profit or loss',
        `Open the chart for ${POSITION} on NFO`,
      ])
      await expect(sheet(page).getByRole('link', { name: /^Open the chart/ })).toHaveAttribute(
        'href',
        `/chart/NFO/${POSITION}`
      )
      await page.screenshot({ path: info.outputPath(`position-sheet-${screen.width}.png`) })
      expect(new URL(page.url()).search).toBe(`?row=${encodeURIComponent(`NFO:${POSITION}:NRML`)}`)
      await page.goBack()
      await expect(sheet(page)).toHaveCount(0)
      await expect(page).toHaveURL(/\/dashboard$/)
      await expect(page.getByTestId('pnl-total')).toBeVisible()
    })

    test('the second tap of a double tap on the row presses nothing in the sheet under the finger', async ({ page }) => {
      await openDashboard(page)
      const at = await tapRow(page)
      await expect(sheet(page)).toBeVisible()
      await page.touchscreen.tap(at.x, at.y)
      await expect(sheet(page)).not.toHaveAttribute('data-settling', 'true')
      await expect(sheet(page)).toBeVisible()
      await expect(page.getByRole('dialog')).toHaveCount(1)
      await expect(page).toHaveURL(/\/dashboard\?row=/)
    })

    test('Exit from it asks first, whole on screen, and Back closes the question and sends nothing', async ({ page }, info) => {
      await openDashboard(page)
      await tapRow(page)
      await expect(sheet(page)).not.toHaveAttribute('data-settling', 'true')
      await sheet(page).getByRole('button', { name: /^Exit(?! part)/ }).tap()
      const asks = page.getByRole('dialog', { name: 'Exit NIFTY 25,900 CE?' })
      await expect(asks).toContainText('Sells 65 (NRML) at market price to close this position. This cannot be undone.')
      await expect(asks).not.toHaveAttribute('data-settling', 'true')
      expect(await whole(page, asks)).toEqual(['Keep it', 'Exit'])
      await page.screenshot({ path: info.outputPath(`position-exit-${screen.width}.png`) })
      await page.goBack()
      await expect(page.getByRole('dialog')).toHaveCount(0)
      await expect(page).toHaveURL(/\/dashboard$/)
      await expect(page.getByTestId('pnl-total')).toBeVisible()
    })
  })
}

// v0.13.0 review L3: the phone on its side is 800 px wide, past the width at which the app bar's
// buttons used to shrink to 40 px for a mouse. A finger is asked of the pointer, not of the width.
test.describe('the app bar with the phone on its side, 800 x 360', () => {
  test.use({ viewport: { width: 800, height: 360 } })

  test('every app bar control is still a 48 dp target', async ({ page }, info) => {
    await serve(page, STATES[0])
    await expect(page.getByTestId('status-row')).toHaveAttribute('data-ready', 'true')
    const row = page.getByTestId('navbar-row')
    await expect(row.getByRole('button', { name: 'Open user menu' })).toBeVisible()
    const small = await row.evaluate((bar) =>
      [...bar.querySelectorAll<HTMLElement>('a[href], button')]
        .map((el) => ({ el, box: el.getBoundingClientRect() }))
        .filter(({ box }) => box.width > 0 && box.height > 0)
        .filter(({ box }) => box.width < 47.5 || box.height < 47.5)
        .map(
          ({ el, box }) =>
            `${(el.getAttribute('aria-label') || el.textContent || '').trim()} ${box.width}x${box.height}`
        )
    )
    await page.screenshot({ path: info.outputPath('bar-sideways.png') })
    expect(small, 'app bar targets under 48 x 48').toEqual([])
    const doc = await page.evaluate(() => ({
      scroll: document.documentElement.scrollWidth,
      client: document.documentElement.clientWidth,
    }))
    expect(doc.scroll, 'no sideways scroll').toBeLessThanOrEqual(doc.client)
  })

  // v0.16.0 phone review H1: the kill switch chip's words widened the page by 2 px in Live and
  // 33 px in Analyze, and by 84 and 117 px with Larger text. On a phone's width they wait for a
  // laptop's (the banner above says them), and the bar keeps its usual size under Larger text.
  for (const bar of [
    { name: 'Live, the kill switch on', analyze: false },
    { name: 'Analyze, the kill switch on', analyze: true },
    { name: 'Live, the kill switch on, Larger text', analyze: false, larger: true },
    { name: 'Analyze, the kill switch on, Larger text', analyze: true, larger: true },
  ]) {
    test(`the bar stays inside the screen: ${bar.name}`, async ({ page }, info) => {
      if (bar.larger) await keep(page, LARGER)
      await serve(page, { ...STATES[0], analyze: bar.analyze, kill: true })
      await expect(page.getByTestId('status-row')).toHaveAttribute('data-ready', 'true')
      const row = page.getByTestId('navbar-row')
      await expect(row.getByTestId('risk-chip')).toBeVisible()
      await expect(page.getByTestId('risk-banner')).toContainText('Kill switch on')
      const measured = await measureBar(page)
      const small = await row.evaluate((element) =>
        [...element.querySelectorAll<HTMLElement>('a[href], button')]
          .map((el) => el.getBoundingClientRect())
          .filter((box) => box.width > 0 && (box.width < 47.5 || box.height < 47.5)).length
      )
      await page.screenshot({ path: info.outputPath(`bar-sideways-${bar.name.replaceAll(/[ ,]+/g, '-')}.png`) })
      expectWholeBar(measured, true)
      expect(small, 'app bar targets under 48 x 48').toBe(0)
    })
  }
})

// v0.13.0 delta review L5: the narrowest phone, the widest account end and the widest face. The
// Latin name read "SUDARSH" here; it tightens its tracking to the room instead, and stays whole.
test.describe('the app bar at 320 x 800', () => {
  test.use({ viewport: { width: 320, height: 800 } })

  // v0.16.0 phone review H1: with the kill switch chip in Analyze mode the name read "सुदर्" at the
  // usual text size, and less with Larger text. Under 360 px the bar's edges and both chips give
  // some of their padding to the name.
  for (const bar of [
    { name: 'in Analyze mode before the fonts arrive', analyze: true, fonts: false },
    { name: 'in Analyze mode', analyze: true, fonts: true },
    { name: 'in Live mode before the fonts arrive', analyze: false, fonts: false },
    { name: 'in Analyze mode with the kill switch chip', analyze: true, fonts: true, kill: true },
    { name: 'in Analyze mode with the kill switch chip before the fonts arrive', analyze: true, fonts: false, kill: true },
    { name: 'in Live mode with the kill switch chip and Larger text', analyze: false, fonts: true, kill: true, larger: true },
    { name: 'in Analyze mode with the kill switch chip and Larger text', analyze: true, fonts: true, kill: true, larger: true },
    { name: 'in Analyze mode with the kill switch chip and Larger text before the fonts arrive', analyze: true, fonts: false, kill: true, larger: true },
  ]) {
    test(`both names are whole: ${bar.name}`, async ({ page }, info) => {
      if (!bar.fonts) await page.route('**/*.woff2', (route) => route.abort())
      if (bar.larger) await keep(page, LARGER)
      await serve(page, { ...STATES[0], analyze: bar.analyze, kill: bar.kill })
      await expect(page.getByTestId('status-row')).toHaveAttribute('data-ready', 'true')
      await expect(page.getByTestId('navbar-row').getByText(bar.analyze ? 'Analyze' : 'Live').last()).toBeVisible()
      if (bar.kill) await expect(page.getByTestId('navbar-row').getByTestId('risk-chip')).toBeVisible()
      if (bar.larger) await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
      const measured = await measureBar(page)
      await page.screenshot({ path: info.outputPath(`bar-320-${bar.name.replaceAll(' ', '-')}.png`) })
      expectWholeBar(measured, true)
    })
  }
})

// The phone review of v0.26.0 (M3.3): "NIFTY BA..." at 320 px. Every index on offer, in the strip of
// three and in the narrower tiles of four and more; and the level starts where it did before the
// name could shrink (the tile's edge and padding, a line of 1.03125rem, the 1 px gap).
test.describe("the index tiles' names on a narrow phone", () => {
  for (const { width, larger } of [
    { width: 320, larger: false },
    { width: 320, larger: true },
    { width: 360, larger: false },
    { width: 360, larger: true },
  ])
    for (const [strip, chosen, names] of [
      ['three', ['NIFTY', 'BANKNIFTY', 'INDIAVIX'], ['NIFTY 50', 'NIFTY BANK', 'INDIA VIX']],
      ['four', ['NIFTY', 'BANKNIFTY', 'INDIAVIX', 'SENSEX'], ['NIFTY 50', 'NIFTY BANK', 'INDIA VIX', 'SENSEX']],
      [
        'the long-named',
        ['BANKNIFTY', 'FINNIFTY', 'MIDCPNIFTY', 'NIFTYNXT50', 'BANKEX'],
        ['NIFTY BANK', 'FINNIFTY', 'MIDCPNIFTY', 'NIFTYNXT50', 'BANKEX'],
      ],
    ] as const)
      test(`whole at ${width} px${larger ? ' with Larger text' : ''}: ${strip}`, async ({ page }, info) => {
        await page.setViewportSize({ width, height: 640 })
        await keep(page, {
          'sudarshan-dashboard-indices': JSON.stringify(chosen),
          ...(larger ? LARGER : {}),
        })
        await serve(page, STATES[0])
        await expect(page.getByTestId('status-row')).toHaveAttribute('data-ready', 'true')
        const list = page.getByTestId('index-strip')
        await expect(list).toContainText('58,104.20')
        await expect.poll(() => page.evaluate(async () => (await document.fonts.ready).status)).toBe('loaded')
        const tiles = await list.evaluate((strip) =>
          [...strip.querySelectorAll('li')].map((tile) => {
            const line = tile.querySelector('span') as HTMLElement
            const level = line.nextElementSibling as HTMLElement
            const letters = document.createRange()
            letters.selectNodeContents(line)
            return {
              name: line.textContent,
              cut: letters.getBoundingClientRect().right - line.getBoundingClientRect().right,
              level: level.getBoundingClientRect().top - tile.getBoundingClientRect().top,
              px: Number.parseFloat(getComputedStyle(line).fontSize),
            }
          })
        )
        expect(tiles.map((tile) => tile.name)).toEqual(names)
        expect(tiles.filter((tile) => tile.cut > 0), 'names cut').toEqual([])
        const sizes = tiles.map((tile) => tile.px)
        expect(Math.max(...sizes) - Math.min(...sizes), 'one size of letters in the strip').toBeLessThan(0.1)
        expect(Math.min(...sizes), 'no smaller than the smallest text here').toBeGreaterThanOrEqual(10)
        const rem = larger ? 18 : 16
        for (const tile of tiles)
          expect(Math.abs(tile.level - (2 + (0.625 + 1.03125) * rem)), `${tile.name}: where the level starts`).toBeLessThan(0.5)
        const checks = await pageChecks(page)
        expect(checks.sideways, 'no sideways scroll').toBe(false)
        await list.scrollIntoViewIfNeeded()
        await page.screenshot({ path: info.outputPath(`tiles-${width}${larger ? '-large' : ''}-${strip.replaceAll(' ', '-')}.png`) })
      })
})
