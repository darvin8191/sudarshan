/**
 * SUDARSHAN M4.13 N1.5: option combinations on the full phone chart, opened from the Options page.
 * The Straddle tab's "Open on full chart", two legs picked by a press on the Chain tab ("Chart
 * together"), and a leg's sheet ("Chart with the other side") each open /chart?legs= with the right
 * legs; the screen is checked at 360 x 800 upright and 800 x 360 on its side.
 *
 * Every REST call is answered here and the market-data socket plays a made-up tape in the proxy's
 * message shape: nothing reaches Upstox, NSE or Telegram, and no order is sent anywhere.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-combo-chart.spec.ts
 *
 * Each screen asserts: no sideways scroll; the header and the legs strip inside the width; every
 * link and button at least 48 x 48 CSS px; "Real-time" only once every leg has ticked.
 *
 * The market calendar is answered as the server answers it (v0.20.0 phone review L7): the weekly
 * hours as offsets and an empty holiday list, so "Stale" with the quiet leg named, and "Market
 * closed" with the next open, are seen in a browser. A size check holds under any stored text size
 * (review L6): a floor, or the text size the test sets itself.
 */
import { expect, type Page, test, type WebSocketRoute } from '@playwright/test'
import { notHere, watchUnrouted } from './sd-routes'

const WS_PATH = '/__sd_market'
const IST_MS = 5.5 * 3_600_000
const DAY = '2026-11-16'
const EXPIRY = '2026-11-17'
const SPOT = 25_912.35
const STRIKES = Array.from({ length: 81 }, (_, i) => 23_900 + i * 50)
const CLOCK = `${DAY}T10:42:05+05:30`

const ist = (hhmm: string) => {
  const [h, m] = hhmm.split(':').map(Number)
  return Date.parse(`${DAY}T00:00:00Z`) - IST_MS + (h * 60 + m) * 60_000
}
const symbolOf = (strike: number, side: 'CE' | 'PE') => `NIFTY17NOV26${strike}${side}`

/** A made-up leg: a premium that falls away from the money. */
function leg(strike: number, side: 'CE' | 'PE') {
  const intrinsic = Math.max(side === 'CE' ? SPOT - strike : strike - SPOT, 0)
  const ltp = Math.round((intrinsic + 6 + 1900 / (12 + Math.abs(strike - SPOT) / 9)) * 20) / 20
  return {
    symbol: symbolOf(strike, side),
    exchange: 'NFO',
    lot: 65,
    tick: 0.05,
    ltp,
    bid: ltp - 0.05,
    ask: ltp + 0.05,
    oi: 65 * 9000,
    prev_oi: 65 * 8000,
    volume: 120_000,
    close: Math.round((ltp - 4) * 100) / 100,
  }
}

/** NFO's weekly hours as `/admin/api/timings` answers them: offsets from midnight in India. */
const HOURS = ['NSE', 'BSE', 'NFO', 'BFO', 'MCX'].map((exchange) => ({
  exchange,
  start_offset: 33_300_000, // 09:15
  end_offset: 55_800_000, // 15:30
}))

/**
 * Answers the app's calls and plays the feed; returns a way to tick the subscribed legs (all, or
 * those `only` keeps), what was seen, and the screen's clock.
 */
async function serve(page: Page, path: string, clock = CLOCK) {
  await page.clock.install({ time: new Date(clock) })
  const now = Date.parse(clock)
  const json = (body: unknown, status = 200) => ({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
  const timings = ['NSE', 'BSE', 'NFO', 'BFO', 'MCX'].map((exchange) => ({
    exchange,
    start_time: ist('09:15'),
    end_time: ist('15:30'),
  }))
  const seen = { orders: 0, subscribed: new Map<string, string>() }
  const history = (body: { symbol?: string; interval?: string }) => {
    const symbol = String(body.symbol ?? '')
    const strike = Number(symbol.slice(12, -2))
    if (!Number.isFinite(strike) || !/(CE|PE)$/.test(symbol)) return json({ status: 'success', data: [] })
    const of = leg(strike, symbol.endsWith('CE') ? 'CE' : 'PE')
    const found = /^(\d+)([mh])$/.exec(String(body.interval ?? '5m'))
    const step = found ? Number(found[1]) * (found[2] === 'h' ? 3600 : 60) : 300
    const data: Array<Record<string, number>> = []
    for (let t = ist('09:15') / 1000, i = 0; t * 1000 <= now; t += step, i += 1) {
      const close = Math.round((of.ltp + Math.sin(i / 3) * 4) * 100) / 100
      data.push({ timestamp: t, open: close - 0.5, high: close + 1, low: close - 1, close, volume: 6500 })
    }
    return json({ status: 'success', data })
  }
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
    '/auth/analyzer-mode': () => json({ status: 'success', data: { analyze_mode: false } }),
    '/api/broker/capabilities': () =>
      json({ status: 'success', data: { broker_type: 'equity', leverage_config: false } }),
    '/admin/api/timings': () => json({ status: 'success', data: HOURS, market_status: timings }),
    '/admin/api/holidays': () => json({ status: 'success', data: [] }),
    // The holiday list the screen's calendar reads with the hours (none this year here).
    '/api/v1/market/holidays': () => json({ status: 'success', data: [] }),
    '/api/websocket/config': () =>
      json({ status: 'success', websocket_url: `ws://${new URL(page.url()).host}${WS_PATH}` }),
    '/api/websocket/apikey': () => json({ status: 'success', api_key: 'test-key' }),
    '/sudarshan/risk/state': () => json({ status: 'success', data: { stage: 'off' } }),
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
            future: { symbol: 'NIFTY24NOV26FUT', exchange: 'NFO', expiry: '2026-11-24' },
            expiries: [EXPIRY, '2026-11-24'].map((date) => ({ date, stops_at: Date.parse(`${date}T10:10:00Z`) })),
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
            expiry_ts: Date.parse(`${EXPIRY}T10:10:00Z`),
            spot: SPOT,
            pcr: null,
            left_out: 0,
            by_strike: 0,
            strikes: STRIKES.map((strike) => ({ strike, ce: leg(strike, 'CE'), pe: leg(strike, 'PE') })),
          },
        },
      }),
    '/sudarshan/watchlists/api/strikes': () =>
      json({ status: 'error', code: 'off', message: 'The new watchlist features are switched off on this server.' }, 503),
    // GA12: read by this screen and left unanswered here on purpose, as before; listed so a new read fails.
    '/sudarshan/session/instrument': notHere,
    // N15.4: the Chain tab reads the positions to mark the legs held: none are held here.
    '/api/v1/positionbook': () => json({ status: 'success', data: [] }),
    '/api/v1/placeorder': () => {
      seen.orders += 1
      return json({ status: 'error', message: 'no order is sent from this test' }, 400)
    },
  }
  await page.route(
    (url) => /^\/(api|auth|sudarshan|admin|search|socket\.io)\//.test(url.pathname),
    (route) => {
      const url = new URL(route.request().url())
      if (url.pathname.startsWith('/socket.io/')) return route.abort()
      if (url.pathname === '/api/v1/history') return route.fulfill(history(route.request().postDataJSON() ?? {}))
      const answer = answers[url.pathname]
      return answer ? route.fulfill(answer()) : routes.refuse(route)
    }
  )
  const open = new Set<WebSocketRoute>()
  const ticks = (step = 0, only: (symbol: string) => boolean = () => true) => {
    for (const socket of open)
      for (const [key, mode] of seen.subscribed) {
        const [exchange, symbol] = key.split(':')
        if (!only(symbol)) continue
        const strike = Number(symbol.slice(12, -2))
        let data: Record<string, number>
        if (symbol === 'NIFTY') data = { ltp: SPOT + step * 0.35, prev_close: 25_803.9 }
        else if (!Number.isFinite(strike) || mode === 'LTP') continue
        else {
          const of = leg(strike, symbol.endsWith('CE') ? 'CE' : 'PE')
          // No exchange time: this process's clock is not the page's installed one.
          data = {
            ltp: Math.round((of.ltp + step * 0.05) * 100) / 100,
            close: of.close,
            volume: of.volume + step * 65,
          }
        }
        socket.send(JSON.stringify({ type: 'market_data', symbol, exchange, data }))
      }
  }
  await page.routeWebSocket(
    (url) => url.pathname === WS_PATH,
    (socket) => {
      open.add(socket)
      socket.onClose(() => open.delete(socket))
      socket.onMessage((raw) => {
        const message = JSON.parse(String(raw))
        if (message.action === 'authenticate') socket.send(JSON.stringify({ type: 'auth', status: 'success' }))
        if (message.action === 'subscribe') {
          for (const each of message.symbols ?? [message])
            seen.subscribed.set(`${each.exchange}:${each.symbol}`, String(message.mode))
          socket.send(JSON.stringify({ type: 'subscribe', status: 'success' }))
          ticks()
        }
        if (message.action === 'unsubscribe')
          for (const each of message.symbols ?? [message]) seen.subscribed.delete(`${each.exchange}:${each.symbol}`)
      })
    }
  )
  await page.goto(path)
  await page.clock.resume()
  return { ticks, seen }
}

/** No sideways scroll, the header inside the width, every target 48 dp. */
async function screenChecks(page: Page) {
  return page.evaluate(() => {
    const doc = document.documentElement
    const width = doc.clientWidth
    const small: string[] = []
    for (const el of document.querySelectorAll<HTMLElement>('[data-combo-chart] a[href], [data-combo-chart] button')) {
      // A switch's target is its whole label row, which a tap anywhere on toggles.
      const box = (el.closest('label') ?? el).getBoundingClientRect()
      if (box.width === 0 || box.height === 0) continue
      if (box.width < 47.5 || box.height < 47.5)
        small.push(`${(el.textContent || el.getAttribute('aria-label') || '').trim()} ${box.width}x${box.height}`)
    }
    const outside = [
      ...document.querySelectorAll<HTMLElement>(
        '[data-combo-chart] header, [data-combo-value], [data-combo-chart] h1, [data-combo-chart] li'
      ),
    ]
      .filter((el) => el.getBoundingClientRect().right > width + 0.5)
      .map((el) => el.textContent?.trim())
    return { sideways: doc.scrollWidth > width, small, outside }
  })
}

const STRADDLE = `/chart?legs=NFO:${symbolOf(25_900, 'CE')}*1,NFO:${symbolOf(25_900, 'PE')}*1&tf=5m`
/** An iron condor: four legs, two of them sold. */
const CONDOR = `/chart?legs=${[
  `NFO:${symbolOf(25_700, 'PE')}*1`,
  `NFO:${symbolOf(25_800, 'PE')}*-1`,
  `NFO:${symbolOf(26_000, 'CE')}*-1`,
  `NFO:${symbolOf(26_100, 'CE')}*1`,
].join(',')}&tf=5m`
const putOnly = (symbol: string) => !symbol.endsWith('PE')

/** GA12: a request to the app's server that no fixture here answers fails the test. */
const routes = watchUnrouted()

test.describe('a combination on the full phone chart at 360 x 800', () => {
  test.use({ viewport: { width: 360, height: 800 }, deviceScaleFactor: 3, hasTouch: true, isMobile: true })

  test('opens from the Straddle tab, real-time once every leg ticks, and fits the phone', async ({ page }, info) => {
    const feed = await serve(page, '/options/NFO/NIFTY?tab=straddle')
    await page.getByRole('button', { name: 'Open on full chart' }).click()
    await expect(page).toHaveURL(/\/chart\?legs=/)
    expect(decodeURIComponent(new URL(page.url()).search)).toBe(STRADDLE.slice(6))
    await expect(page.getByRole('heading', { level: 1, name: 'NIFTY 25,900 straddle · 17 Nov' })).toBeVisible()
    await expect(page.locator('[data-combo-canvas] canvas').first()).toBeVisible()
    feed.ticks(1)
    await expect(page.getByText('Real-time')).toBeVisible()
    await expect(page.locator('[data-combo-value]')).toContainText('Net premium')
    await expect(page.getByRole('list', { name: 'Trade the legs' }).getByRole('button')).toHaveCount(2)
    const checks = await screenChecks(page)
    await page.screenshot({ path: info.outputPath('combo-upright.png') })
    expect(checks).toEqual({ sideways: false, small: [], outside: [] })
    expect(feed.seen.orders).toBe(0)
  })

  test('opens two legs picked by a press on the Chain tab', async ({ page }) => {
    await serve(page, '/options/NFO/NIFTY')
    const cell = (strike: number, side: 'CE' | 'PE') =>
      page.locator(`[data-strike="${strike}"] [data-leg="${side}"]`)
    for (const [strike, side] of [
      [25_800, 'PE'],
      [26_000, 'CE'],
    ] as const) {
      const target = cell(strike, side)
      await target.scrollIntoViewIfNeeded()
      const box = await target.boundingBox()
      if (!box) throw new Error('no cell')
      await target.dispatchEvent('pointerdown', { clientX: box.x + 10, clientY: box.y + 10 })
      await page.waitForTimeout(550)
      await target.dispatchEvent('pointerup')
      await expect(target).toHaveAttribute('data-picked', 'true')
    }
    // N11.4: each pick is a chip with its side and lots.
    await expect(page.locator('[data-pick-chip]')).toHaveText([/Buy 1 x 25,800 PE/, /Buy 1 x 26,000 CE/])
    await page.getByRole('button', { name: 'Chart together' }).click()
    await expect(page).toHaveURL(/\/chart\?legs=/)
    await expect(page.getByRole('heading', { level: 1, name: 'NIFTY 25,800 PE / 26,000 CE strangle · 17 Nov' })).toBeVisible()
  })

  test('opens a strike\'s straddle from a leg\'s sheet, and a leg\'s chip leads to its strike sheet', async ({ page }) => {
    await serve(page, STRADDLE)
    await expect(page.getByRole('heading', { level: 1, name: 'NIFTY 25,900 straddle · 17 Nov' })).toBeVisible()
    await page.getByRole('button', { name: /^Trade 25,900 PE · 17 Nov/ }).click()
    await expect(page).toHaveURL(/\/options\/NFO\/NIFTY\?expiry=2026-11-17&strike=25900/)
    const sheet = page.getByRole('dialog', { name: 'NIFTY 25,900' })
    await expect(sheet).toBeVisible()
    await page.goBack()
    await expect(page.getByRole('heading', { level: 1, name: 'NIFTY 25,900 straddle · 17 Nov' })).toBeVisible()
  })

  test('names a quiet leg as stale, and says real-time again with its next tick (review L7)', async ({
    page,
  }) => {
    const feed = await serve(page, STRADDLE)
    feed.ticks(1)
    await expect(page.getByText('Real-time')).toBeVisible()
    // 13 s on, the call has ticked again and the put has not.
    await page.clock.fastForward(13_000)
    feed.ticks(2, putOnly)
    await expect(page.getByText(/^Stale · updated 1\ds ago$/)).toBeVisible()
    await expect(page.getByText(/^No tick from 25,900 PE for 1\ds\.$/)).toBeVisible()
    await expect(page.getByText('Real-time')).toHaveCount(0)
    feed.ticks(3)
    await expect(page.getByText('Real-time')).toBeVisible()
    await expect(page.getByText(/No tick from/)).toHaveCount(0)
  })

  test('says the market is closed after the close, with the next open, and never real-time (review L7)', async ({
    page,
  }) => {
    const feed = await serve(page, STRADDLE, `${DAY}T15:47:00+05:30`)
    await expect(page.getByText('Market closed')).toBeVisible()
    await expect(page.getByText('Opens Tue 09:15')).toBeVisible()
    // A stray frame after the close changes nothing.
    feed.ticks(1)
    await page.waitForTimeout(500)
    await expect(page.getByText('Real-time')).toHaveCount(0)
    await expect(page.getByText('Market closed')).toBeVisible()
    expect(feed.seen.orders).toBe(0)
  })
})

test.describe('four legs on a small phone with Larger text, 320 x 640', () => {
  test.use({ viewport: { width: 320, height: 640 }, deviceScaleFactor: 3, hasTouch: true, isMobile: true })

  test('keeps the chart at its smallest height and lets the page scroll (review L1)', async ({ page }, info) => {
    await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
    const feed = await serve(page, CONDOR)
    await expect(page.getByRole('heading', { level: 1, name: 'NIFTY combination of 4 legs' })).toBeVisible()
    await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
    await expect(page.locator('[data-combo-canvas] canvas').first()).toBeVisible()
    feed.ticks(1)
    await expect(page.getByText('Real-time')).toBeVisible()
    await expect(page.getByRole('list', { name: 'Trade the legs' }).getByRole('button')).toHaveCount(4)
    const sizes = () =>
      page.evaluate(() => {
        const main = document.querySelector('[data-combo-chart]') as HTMLElement
        const box = (document.querySelector('[data-combo-canvas]') as HTMLElement).getBoundingClientRect()
        return {
          chart: box.height,
          top: box.top,
          bottom: box.bottom,
          scroll: main.scrollHeight,
          room: main.clientHeight,
          screen: window.innerHeight,
        }
      })
    const before = await sizes()
    info.annotations.push({ type: 'sizes', description: JSON.stringify(before) })
    await page.screenshot({ path: info.outputPath('combo-condor-320-larger.png') })
    // At least 160 px of candles above the time axis, which takes about 36 px with Larger text
    // (the review's 360 x 740 figures: a 228 px chart, 192 px of candles): the review measured 52.
    expect(before.chart).toBeGreaterThanOrEqual(160 + 36)
    // The page scrolls instead, and scrolled to its foot the whole chart is on the screen.
    expect(before.scroll).toBeGreaterThan(before.room)
    await page.evaluate(() => {
      const main = document.querySelector('[data-combo-chart]') as HTMLElement
      main.scrollTop = main.scrollHeight
    })
    const after = await sizes()
    expect(after.top).toBeGreaterThanOrEqual(0)
    expect(after.bottom).toBeLessThanOrEqual(after.screen)
    expect(await screenChecks(page)).toEqual({ sideways: false, small: [], outside: [] })
    expect(feed.seen.orders).toBe(0)
  })
})

test.describe('a combination on its side at 800 x 360', () => {
  test.use({ viewport: { width: 800, height: 360 }, deviceScaleFactor: 3, hasTouch: true, isMobile: true })

  test('folds to one 48 dp strip and gives the rest to the chart', async ({ page }, info) => {
    const feed = await serve(page, STRADDLE)
    const strip = page.getByTestId('combo-strip')
    await expect(strip).toBeVisible()
    feed.ticks(1)
    await expect(page.getByText('Real-time')).toBeVisible()
    // One strip: at least 48 px, and one row of 3rem at whatever text size is stored (review L6:
    // 54 px with Larger text).
    const strip3rem = await page.evaluate(() => 3 * Number.parseFloat(getComputedStyle(document.documentElement).fontSize))
    const height = (await strip.boundingBox())?.height ?? 0
    expect(height).toBeGreaterThanOrEqual(48)
    expect(height).toBeLessThanOrEqual(strip3rem + 0.5)
    const canvas = await page.locator('[data-combo-canvas]').boundingBox()
    expect(canvas?.height ?? 0).toBeGreaterThan(280)
    const checks = await screenChecks(page)
    await page.screenshot({ path: info.outputPath('combo-sideways.png') })
    expect(checks).toEqual({ sideways: false, small: [], outside: [] })
  })

  test('names the quiet leg in the strip, as upright (review L2)', async ({ page }, info) => {
    const feed = await serve(page, STRADDLE)
    const strip = page.getByTestId('combo-strip')
    feed.ticks(1)
    await expect(strip.getByText('Real-time')).toBeVisible()
    const oneRow = (await strip.boundingBox())?.height ?? 0
    await page.clock.fastForward(13_000)
    feed.ticks(2, putOnly)
    await expect(strip.getByText(/^Stale · updated 1\ds ago$/)).toBeVisible()
    await expect(strip.getByText('No tick from 25,900 PE', { exact: true })).toBeVisible()
    await page.screenshot({ path: info.outputPath('combo-sideways-quiet.png') })
    // Still the one strip.
    expect((await strip.boundingBox())?.height).toBe(oneRow)
    expect(await screenChecks(page)).toEqual({ sideways: false, small: [], outside: [] })
  })
})
