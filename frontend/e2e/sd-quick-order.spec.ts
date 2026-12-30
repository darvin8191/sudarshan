/**
 * SUDARSHAN M5.22 (D22): the quick-order screen on a phone, 360 px wide and 320 px with Larger
 * text, in Live and in Analyze mode. Every request is answered here and the market-data socket
 * plays made-up ticks: nothing reaches Upstox, NSE or Telegram, and no order leaves the page. What
 * the page would have sent is written down and read by the tests.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-quick-order.spec.ts
 *
 * Each state asserts: no sideways scroll; every link, button and field at least 48 x 48 CSS px; Buy
 * whole on the screen above the bottom menu; no figure told by colour alone; no colour-contrast
 * finding; and nothing asked of the server that the spec does not know. The finger tests use
 * Chromium's own touch input, since the rule they check lives between a touch and its tap.
 */
import AxeBuilder from '@axe-core/playwright'
import { expect, type Locator, type Page, test, type WebSocketRoute } from '@playwright/test'
import { notHere, watchUnrouted } from './sd-routes'

const { refuse } = watchUnrouted()

const WS_PATH = '/__sd_market'
const IST_MS = 5.5 * 3_600_000
const DAY = '2026-11-16'
const EXPIRY = '2026-11-17'
const CLOCK = `${DAY}T10:42:05+05:30`
const SPOT = 25_912.35
const STRIKES = Array.from({ length: 41 }, (_, i) => 24_900 + i * 50)

/** Epoch ms of an IST wall time: ist('2026-11-17', '09:15'). */
function ist(day: string, hhmm: string): number {
  const [h, m] = hhmm.split(':').map(Number)
  return Date.parse(`${day}T00:00:00Z`) - IST_MS + (h * 60 + m) * 60_000
}
const symbolOf = (strike: number, side: 'CE' | 'PE') => `NIFTY17NOV26${strike}${side}`

/** A made-up leg: a premium that falls away from the money. */
function leg(strike: number, side: 'CE' | 'PE') {
  const intrinsic = Math.max(side === 'CE' ? SPOT - strike : strike - SPOT, 0)
  const ltp = Math.round((intrinsic + 6 + 1900 / (12 + Math.abs(strike - SPOT) / 9)) * 20) / 20
  const two = (value: number) => Math.round(value * 100) / 100
  return {
    symbol: symbolOf(strike, side),
    exchange: 'NFO',
    lot: 65,
    tick: 0.05,
    ltp,
    bid: two(ltp - 0.05),
    ask: two(ltp + 0.1),
    oi: 65_000,
    prev_oi: 60_000,
    volume: 120_000,
    close: two(ltp - (side === 'CE' ? 9.2 : -7.6)),
  }
}

const held = (symbol: string, quantity: number, average: number, pnl: number) => ({
  symbol,
  exchange: 'NFO',
  product: 'MIS',
  quantity,
  average_price: average,
  ltp: average,
  pnl,
  pnlpercent: 1,
})

interface Scene {
  analyze?: boolean
  marketOpen?: boolean
  clock?: string
  feedDown?: boolean
  larger?: boolean
  killSwitch?: boolean
  /** What the phone has kept: the screen's own setting. */
  settings?: Record<string, unknown> | null
  held?: Array<ReturnType<typeof held>>
  /** The answer to a buy; none: it never comes. */
  buys?: 'placed' | 'silent'
}

const TWO_HELD = [
  held(symbolOf(25_900, 'CE'), 130, 150.4, 0),
  held(symbolOf(25_850, 'PE'), 65, 92.15, 0),
]
const ON = { reach: 'on', onePress: {}, kind: 'LIMIT', step: 0.5, sides: 1, index: 'NIFTY' }
const today = { live: DAY, analyzer: DAY }

/** Answers the page and plays the feed; `sent` is every order it tried to send. */
async function serve(page: Page, scene: Scene = {}) {
  const clock = scene.clock ?? CLOCK
  const now = Date.parse(clock)
  const day = clock.slice(0, 10)
  const open = scene.marketOpen !== false
  await page.clock.install({ time: new Date(clock) })
  const settings = scene.settings === undefined ? ON : scene.settings
  await page.addInitScript(
    ([kept, larger]) => {
      if (kept) localStorage.setItem('sudarshan-quick-order', kept as string)
      if (larger) localStorage.setItem('sudarshan-text', 'large')
      // This phone has a network, whatever the machine that runs the spec has: the screen sends
      // nothing on a phone that says it is offline (orders.test.ts has that case).
      Object.defineProperty(navigator, 'onLine', { configurable: true, get: () => true })
    },
    [settings && JSON.stringify(settings), scene.larger === true] as const
  )
  const json = (body: unknown, status = 200) => ({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
  const sent: Array<{ path: string; body: Record<string, unknown> }> = []
  const state = { analyze: scene.analyze === true, held: scene.held ?? [], orders: [] as object[] }
  const window = open ? ['00:00', '23:59'] : ['00:00', '00:01']
  const timings = ['NSE', 'BSE', 'NFO', 'BFO', 'MCX'].map((exchange) => ({
    exchange,
    start_time: ist(day, window[0]),
    end_time: ist(day, window[1]),
  }))
  const hours = { open: ist(day, '09:15'), close: ist(day, '15:30') }
  const answers: Record<string, () => ReturnType<typeof json>> = {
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
    '/auth/analyzer-mode': () => json({ status: 'success', data: { analyze_mode: state.analyze } }),
    '/api/broker/capabilities': () =>
      json({ status: 'success', data: { broker_type: 'equity', leverage_config: false } }),
    '/admin/api/timings': () => json({ status: 'success', data: [], market_status: timings }),
    '/admin/api/holidays': () => json({ status: 'success', data: [] }),
    '/api/websocket/config': () =>
      json({ status: 'success', websocket_url: `ws://${new URL(page.url()).host}${WS_PATH}` }),
    '/api/websocket/apikey': () => json({ status: 'success', api_key: 'test-key' }),
    '/sudarshan/risk/state': () =>
      json({
        status: 'success',
        data: {
          stage: 'on',
          kill_switch: { known: true, on: scene.killSwitch === true, since: null, surface: null },
        },
      }),
    '/sudarshan/session/today': () =>
      json({
        status: 'success',
        data: {
          day,
          trading_day: true,
          note: null,
          occasion: null,
          exchanges: { NSE: hours, NFO: hours, BFO: hours },
          expiries: null,
          stock_expiries: null,
          next_open: ist(EXPIRY, '09:15'),
        },
      }),
    '/sudarshan/options/api/expiries': () =>
      json({
        status: 'success',
        data: {
          state: 'ok',
          words: null,
          listing: {
            underlying: 'NIFTY',
            exchange: 'NFO',
            spot: { symbol: 'NIFTY', exchange: 'NSE_INDEX' },
            future: null,
            expiries: [EXPIRY, '2026-11-24', '2026-12-01', '2026-12-29'].map((date) => ({
              date,
              stops_at: ist(date, '15:40'),
            })),
            now,
          },
        },
      }),
    '/sudarshan/options/api/chain': () =>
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
            expiry: EXPIRY,
            expiry_ts: ist(EXPIRY, '15:40'),
            spot: SPOT,
            pcr: null,
            left_out: 0,
            by_strike: 0,
            strikes: STRIKES.map((strike) => ({
              strike,
              ce: leg(strike, 'CE'),
              pe: leg(strike, 'PE'),
            })),
          },
        },
      }),
    '/api/v1/symbol': () =>
      json({ status: 'success', data: { lotsize: 65, tick_size: 0.05, freeze_qty: 1800 } }),
    '/api/v1/positionbook': () => json({ status: 'success', data: state.held }),
    '/api/v1/orderbook': () => json({ status: 'success', data: { orders: state.orders } }),
  }
  // What the shell itself may ask and this screen does not show.
  const quiet = new Set([
    '/api/v1/quotes',
    '/api/v1/multiquotes',
    // The option chain's own, for the way in from it.
    '/sudarshan/screener/api/day_record',
    '/sudarshan/screener/api/oi_record',
  ])
  await page.route(
    (url) => /^\/(api|auth|sudarshan|admin|search|socket\.io|scalping|close_position)(\/|$)/.test(url.pathname),
    (route) => {
      const { pathname } = new URL(route.request().url())
      if (pathname.startsWith('/socket.io/')) return route.abort()
      if (route.request().method() === 'POST' && /placeorder|close_position|close_leg/.test(pathname)) {
        sent.push({ path: pathname, body: route.request().postDataJSON() })
        if (pathname.endsWith('placeorder') && scene.buys === 'silent') return undefined
        const mode = state.analyze ? { mode: 'analyze' } : {}
        return route.fulfill(json({ status: 'success', orderid: `T${sent.length}`, ...mode }))
      }
      const answer = answers[pathname]
      if (answer) return route.fulfill(answer())
      return quiet.has(pathname) ? route.fulfill(notHere()) : refuse(route)
    }
  )

  const sockets = new Set<WebSocketRoute>()
  const followed = new Set<string>()
  /** One tick of everything the page follows, with the index `move` points from where it stood. */
  const ticks = (move = 0) => {
    for (const key of followed) {
      const [exchange, symbol] = key.split(':')
      const strike = Number(symbol.slice(12, -2))
      const of = symbol === 'NIFTY' ? null : leg(strike, symbol.endsWith('CE') ? 'CE' : 'PE')
      const data = of
        ? { ltp: of.ltp, bid_price: of.bid, ask_price: of.ask, oi: of.oi, close: of.close, volume: of.volume }
        : { ltp: SPOT + move, prev_close: 25_803.9 }
      for (const socket of sockets)
        socket.send(JSON.stringify({ type: 'market_data', symbol, exchange, data }))
    }
  }
  await page.routeWebSocket(
    (url) => url.pathname === WS_PATH,
    (socket) => {
      if (scene.feedDown) return socket.close({ code: 1011, reason: 'feed down' })
      sockets.add(socket)
      socket.onClose(() => sockets.delete(socket))
      socket.onMessage((raw) => {
        const message = JSON.parse(String(raw))
        if (message.action === 'authenticate')
          socket.send(JSON.stringify({ type: 'auth', status: 'success' }))
        const each = message.symbols ?? [message]
        if (message.action === 'subscribe') {
          for (const one of each) followed.add(`${one.exchange}:${one.symbol}`)
          socket.send(JSON.stringify({ type: 'subscribe', status: 'success' }))
          if (open) ticks()
        }
        if (message.action === 'unsubscribe')
          for (const one of each) followed.delete(`${one.exchange}:${one.symbol}`)
      })
    }
  )
  await page.goto('/quick-order')
  await page.clock.resume()
  // The page's own load, which is not what is measured here: a busy machine takes its time.
  await expect(page.getByRole('heading', { level: 1, name: 'Quick order' })).toBeVisible({ timeout: 20_000 })
  return { ticks, sent, state }
}

/** Sideways scroll, small targets, colour-only figures, and Buy whole above the bottom menu. */
async function pageChecks(page: Page, scope = 'main') {
  return page.evaluate((within) => {
    const small: string[] = []
    let targets = 0
    for (const el of document.querySelectorAll<HTMLElement>(
      `${within} a[href], ${within} button, ${within} label:has(input)`
    )) {
      const box = el.getBoundingClientRect()
      if (box.width === 0 || box.height === 0) continue
      targets += 1
      if (box.width < 47.5 || box.height < 47.5)
        small.push(`${(el.textContent || '').trim()} ${box.width}x${box.height}`)
    }
    const figures = [
      ...document.querySelectorAll<HTMLElement>(`${within} [class*="--up)"], ${within} [class*="--down)"]`),
    ].filter((el) => el.textContent?.trim() && el.getBoundingClientRect().width > 0)
    // Any words of a button that reach past its own edge.
    const cut = [...document.querySelectorAll<HTMLElement>(`${within} button, ${within} label`)]
      .filter((el) => {
        const edge = el.getBoundingClientRect()
        return [...el.querySelectorAll<HTMLElement>('span:not(.sr-only)'), el]
          .filter((part) => part.getBoundingClientRect().width > 1)
          .some((part) => {
            const words = document.createRange()
            words.selectNodeContents(part)
            const box = words.getBoundingClientRect()
            return !part.querySelector('.sr-only, svg') && box.right > edge.right + 0.5
          })
      })
      .map((el) => el.textContent?.trim())
    const doc = document.documentElement
    return {
      sideways: doc.scrollWidth > doc.clientWidth,
      targets,
      small,
      cut,
      colourOnly: figures
        .filter((el) => !/[+−]/.test(el.textContent ?? '') && !el.querySelector('[data-direction]'))
        .map((el) => el.textContent?.trim()),
    }
  }, scope)
}

async function axeFindings(page: Page, scope = 'main') {
  const scan = await new AxeBuilder({ page }).include(scope).withRules(['color-contrast']).analyze()
  return scan.violations.map((each) => `${each.id}: ${each.nodes.map((node) => node.target).join(' ')}`)
}

async function sound(page: Page, scope = 'main', least = 2) {
  const checks = await pageChecks(page, scope)
  expect(checks.sideways, 'no sideways scroll').toBe(false)
  expect(checks.targets, 'targets measured').toBeGreaterThanOrEqual(least)
  expect(checks.small, 'targets under 48 x 48').toEqual([])
  expect(checks.cut, 'words cut off in a button').toEqual([])
  expect(checks.colourOnly, 'figures told by colour alone').toEqual([])
  expect(await axeFindings(page, scope)).toEqual([])
}

/** Past the moment in which what has just come up asks first. */
const MOMENT = 1_200

const buy = (page: Page, side: 'ce' | 'pe') => page.locator(`[data-buy="${side}"]`)

/** Both Buy buttons whole on the screen, above the bottom menu. */
async function buyInReach(page: Page) {
  const menu = await page.locator('nav[aria-label="Main"]:visible').last().boundingBox()
  const box = await buy(page, 'ce').boundingBox()
  expect(menu && box).toBeTruthy()
  if (menu && box) expect(box.y + box.height, 'Buy above the bottom menu').toBeLessThanOrEqual(menu.y + 0.5)
}

/** What just opened, past the half second in which a sheet takes no tap. */
async function settled(page: Page, opened: Locator) {
  await expect(opened).toBeVisible()
  await expect(page.locator('[data-settling]')).toHaveCount(0)
}

const PHONES = [
  { label: '360 x 740, Live', width: 360, height: 740, scene: {} },
  { label: '360 x 740, Analyze', width: 360, height: 740, scene: { analyze: true } },
  // His phone's page with the browser's own bars in sight (E51).
  { label: '384 x 636, Analyze', width: 384, height: 636, scene: { analyze: true } },
  { label: '320 x 640, Live', width: 320, height: 640, scene: {} },
  { label: '320 x 640, Analyze, Larger text', width: 320, height: 640, scene: { analyze: true, larger: true } },
] satisfies Array<{ label: string; width: number; height: number; scene: Scene }>

for (const phone of PHONES) {
  test.describe(`the quick-order screen at ${phone.label}`, () => {
    test.use({
      viewport: { width: phone.width, height: phone.height },
      deviceScaleFactor: 3,
      hasTouch: true,
      isMobile: true,
    })
    const shot = (name: string) => `${phone.label.replaceAll(/[ ,]+/g, '-')}-${name}.png`

    test('the market open, two options held', async ({ page }, info) => {
      await serve(page, { ...phone.scene, held: TWO_HELD })
      await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
      await expect(buy(page, 'ce')).toContainText('Buy 25,900 CE')
      await expect(page.getByTestId('quick-mode')).toHaveText(
        'analyze' in phone.scene ? 'Analyze' : 'Live'
      )
      await expect(page.locator('[data-held]')).toHaveCount(2)
      await expect(page.locator('[data-exit="half"]').first()).toContainText('Exit half 65')
      // E51: the first position's Exit is clear of the bar without a scroll of the trader's own.
      await expect
        .poll(async () => {
          const [bar, exit] = [
            await page.getByTestId('quick-buy-bar').boundingBox(),
            await page.locator('[data-exit="all"]').first().boundingBox(),
          ]
          return bar && exit ? Math.round(exit.y + exit.height - bar.y) : null
        })
        .toBeLessThanOrEqual(0)
      await buyInReach(page)
      await page.screenshot({ path: info.outputPath(shot('open')) })
      await sound(page)
      // The last position's Exit can be brought above the bar.
      const last = page.locator('[data-exit="all"]').last()
      await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight))
      const [bar, exit] = [await page.getByTestId('quick-buy-bar').boundingBox(), await last.boundingBox()]
      if (bar && exit) expect(exit.y + exit.height, 'Exit above the bar').toBeLessThanOrEqual(bar.y + 0.5)
      await buyInReach(page)
      await page.screenshot({ path: info.outputPath(shot('scrolled')) })
    })

    test('the question before a buy, and the settings', async ({ page }, info) => {
      const { sent } = await serve(page, phone.scene)
      await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
      await buy(page, 'ce').tap()
      const dialog = page.getByRole('dialog')
      await settled(page, dialog)
      await expect(dialog).toContainText('Buy NIFTY 25,900 CE · 17 Nov?')
      await sound(page, '[role="dialog"]')
      await page.screenshot({ path: info.outputPath(shot('question')) })
      expect(sent).toEqual([])
      await dialog.getByRole('button', { name: 'Cancel' }).tap()
      await expect(dialog).toHaveCount(0)
      await page.getByRole('button', { name: 'Quick order settings' }).tap()
      await settled(page, dialog)
      await sound(page, '[role="dialog"]')
      await page.screenshot({ path: info.outputPath(shot('settings')) })
    })

    test('a buy with no answer', async ({ page }, info) => {
      const { sent } = await serve(page, {
        ...phone.scene,
        settings: { ...ON, onePress: today },
        buys: 'silent',
        held: TWO_HELD,
      })
      await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
      await page.waitForTimeout(MOMENT)
      const before = await buy(page, 'ce').boundingBox()
      await buy(page, 'ce').tap()
      await expect(page.getByTestId('quick-news')).toContainText('Sending the buy')
      await expect(page.getByTestId('quick-news')).toContainText('Not sure if it was placed', { timeout: 15_000 })
      // By the half pixel between the page's own end and the bar's, at most (E51 scrolls to the end).
      const after = await buy(page, 'ce').boundingBox()
      expect(Math.abs((after?.y ?? 0) - (before?.y ?? 0)), 'a message never moves Buy').toBeLessThan(1)
      // Shut, as it says it is; pressed all the same.
      await buy(page, 'ce').tap({ force: true })
      await buy(page, 'pe').tap({ force: true })
      await page.waitForTimeout(300)
      expect(sent).toHaveLength(1)
      await buyInReach(page)
      await page.screenshot({ path: info.outputPath(shot('not-sure')) })
      await sound(page)
    })
  })
}

test.describe('the quick-order screen’s other states at 360 x 740', () => {
  test.use({ viewport: { width: 360, height: 740 }, deviceScaleFactor: 3, hasTouch: true, isMobile: true })

  const STATES: Array<{ name: string; scene: Scene; words: string; live: boolean }> = [
    {
      name: 'the market closed',
      scene: { marketOpen: false, clock: `${DAY}T16:10:00+05:30` },
      words: 'The market is closed, and opens Tue 09:15.',
      live: false,
    },
    { name: 'the feed down', scene: { feedDown: true }, words: 'not now. A buy asks first.', live: false },
    { name: 'the kill switch on', scene: { killSwitch: true, held: TWO_HELD }, words: 'The kill switch is on', live: true },
    {
      name: 'on for Analyze mode only, in Live',
      scene: { settings: { ...ON, reach: 'analyze' } },
      words: 'Quick order buys in Analyze mode only for now.',
      live: true,
    },
  ]
  for (const { name, scene, words, live } of STATES) {
    test(name, async ({ page }, info) => {
      const { sent } = await serve(page, { ...scene, settings: { ...ON, onePress: today, ...scene.settings } })
      await expect(page.getByText(words)).toBeVisible({ timeout: 20_000 })
      await expect(page.locator('[data-feed="live"]')).toHaveCount(live ? 1 : 0)
      await buyInReach(page)
      await sound(page)
      await page.screenshot({ path: info.outputPath(`${name.replaceAll(/[ ,]+/g, '-')}.png`) })
      await buy(page, 'ce').tap({ force: true })
      await page.waitForTimeout(300)
      expect(sent, 'nothing goes at one press').toEqual([])
    })
  }

  test('off, as it ships', async ({ page }, info) => {
    await serve(page, { settings: null })
    await expect(page.getByText('Quick order is off')).toBeVisible()
    await sound(page, 'main', 1)
    await page.screenshot({ path: info.outputPath('off.png') })
    await page.getByRole('button', { name: 'Turn on for Analyze mode' }).tap()
    await expect(page.getByText('Quick order buys in Analyze mode only for now.')).toBeVisible()
  })

  test('the strike under a finger is the one that is bought, though the money moves', async ({ page }) => {
    const { sent, ticks } = await serve(page, { settings: { ...ON, onePress: today } })
    await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
    await page.waitForTimeout(MOMENT)
    const box = await buy(page, 'ce').boundingBox()
    if (!box) throw new Error('no Buy button')
    const touch = await page.context().newCDPSession(page)
    const at = [{ x: box.x + box.width / 2, y: box.y + box.height / 2 }]
    await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: at })
    ticks(60) // 25,972: the ATM is 25,950
    await page.waitForTimeout(150)
    await expect(buy(page, 'ce')).toContainText('Buy 25,900 CE')
    await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
    await expect(buy(page, 'ce')).toContainText('Buy 25,950 CE')
    await expect.poll(() => sent.length).toBe(1)
    expect(sent[0].body).toMatchObject({
      symbol: symbolOf(25_900, 'CE'),
      action: 'BUY',
      quantity: 65,
      pricetype: 'LIMIT',
      strategy: 'Quick order',
    })
  })

  test('a double tap buys once, and an exit asks and goes once', async ({ page }, info) => {
    const { sent } = await serve(page, { settings: { ...ON, onePress: today }, held: TWO_HELD })
    await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
    await page.waitForTimeout(MOMENT)
    const box = await buy(page, 'pe').boundingBox()
    if (!box) throw new Error('no Buy button')
    const [x, y] = [box.x + box.width / 2, box.y + box.height / 2]
    await page.touchscreen.tap(x, y)
    await page.touchscreen.tap(x, y)
    await page.touchscreen.tap(x, y)
    await expect(page.getByTestId('quick-news')).toContainText('Buy sent')
    expect(sent.map((each) => each.body.symbol)).toEqual([symbolOf(25_900, 'PE')])
    await page.locator('[data-exit="everything"]').tap()
    const dialog = page.getByRole('dialog')
    await settled(page, dialog)
    await expect(dialog).toContainText('Exit all 2 options you hold?')
    await sound(page, '[role="dialog"]')
    await page.screenshot({ path: info.outputPath('exit-all.png') })
    await dialog.getByRole('button', { name: 'Exit all' }).tap()
    await expect.poll(() => sent.length).toBe(3)
    expect(sent.slice(1).map((each) => each.path)).toEqual(['/close_position', '/close_position'])
  })

  test('the way in: from the option chain once it is on, and from the menu', async ({ page }, info) => {
    await serve(page)
    await page.goto('/options/NFO/NIFTY')
    const link = page.getByRole('link', { name: 'Quick order' })
    await expect(link).toBeVisible({ timeout: 20_000 })
    // The chain scrolls itself to the money once its rows are drawn; up to its head only after that.
    await expect(page.locator('[data-strike="25900"]').first()).toBeInViewport()
    await page.evaluate(() => scrollTo(0, 0))
    await expect(link).toBeInViewport({ ratio: 1 })
    const box = await link.boundingBox()
    expect(box && box.height >= 47.5 && box.x >= 0 && box.x + box.width <= 360).toBe(true)
    await page.screenshot({ path: info.outputPath('way-in-chain.png') })
    await link.tap()
    await expect(buy(page, 'ce')).toContainText('Buy 25,900 CE')
    expect(new URL(page.url()).search).toBe(`?u=NIFTY&expiry=${EXPIRY}`)
    // The menu is in the header, wherever the page behind it stands.
    await page.goBack()
    await expect(page).toHaveURL(/\/options\//)
    await page.getByRole('button', { name: 'Toggle menu' }).tap()
    const entry = page.getByRole('dialog').getByRole('link', { name: 'Quick order', exact: true })
    await entry.scrollIntoViewIfNeeded()
    await page.waitForTimeout(500) // the sheet slides in
    await page.screenshot({ path: info.outputPath('way-in-menu.png') })
    await entry.tap()
    await expect(buy(page, 'ce')).toContainText('Buy 25,900 CE')
  })

  test('a second tap on a question, or beside the menu, sends nothing by itself', async ({ page }) => {
    const { sent, ticks } = await serve(page, { settings: { ...ON, onePress: today }, held: TWO_HELD })
    await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
    await page.waitForTimeout(MOMENT)
    const dialog = page.getByRole('dialog')
    // The money moves just before the press, so this one asks; its answer closes the question.
    ticks(60)
    await expect(buy(page, 'ce')).toContainText('Buy 25,950 CE')
    await buy(page, 'ce').tap()
    await settled(page, dialog)
    await expect(dialog).toContainText('The screen changed just before your press: this is 25,950 CE.')
    await dialog.getByRole('button', { name: 'Buy 25,950 CE' }).tap()
    await expect(dialog).toHaveCount(0)
    await page.locator('[data-exit="all"]').first().tap()
    await settled(page, dialog)
    await expect(dialog).toContainText('Exit NIFTY 25,900 CE · 17 Nov: sell 130 at market?')
    expect(sent.map((each) => each.path)).toEqual(['/api/v1/placeorder'])
    await dialog.getByRole('button', { name: 'Keep it' }).tap()
    await expect(dialog).toHaveCount(0)
    // The app's own menu, tapped away.
    await page.waitForTimeout(MOMENT)
    await page.getByRole('button', { name: 'Toggle menu' }).tap()
    await expect(dialog).toBeVisible()
    await page.waitForTimeout(500)
    await page.touchscreen.tap(340, 300)
    await expect(dialog).toHaveCount(0)
    await buy(page, 'pe').tap()
    await settled(page, dialog)
    await expect(dialog).toContainText('Buy NIFTY')
    expect(sent).toHaveLength(1)
  })
})

test('the quick-order screen at 1366 x 768, where the menu offers it too', async ({ page }, info) => {
  await page.setViewportSize({ width: 1366, height: 768 })
  await serve(page, { held: TWO_HELD })
  await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
  await expect(page.locator('[data-sd-page-strip]')).toHaveCount(0)
  await sound(page)
  await expect(buy(page, 'ce')).toBeInViewport({ ratio: 1 })
  await page.screenshot({ path: info.outputPath('laptop.png') })
})
