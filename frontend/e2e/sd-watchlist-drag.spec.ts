/**
 * M8.3 N4.2: a row dragged to its place in today's watchlist (Watchlists v2 off, as it ships),
 * by touch, in a real browser: on a phone upright (360 x 800) and at 320 x 640 with Larger
 * text. Every REST call is answered here and the market-data socket is played here: nothing
 * reaches Upstox, NSE or Telegram, and no order is sent anywhere. Every name is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-watchlist-drag.spec.ts
 *
 * What a trader relies on, each checked on both screens:
 * - a tap on a row still opens its sheet, and a quick tap on a handle moves nothing;
 * - a swipe on a row still scrolls the list, in edit mode too, and moves nothing;
 * - the handle held for a quarter of a second lifts the row, and letting go puts it in its new
 *   place: saved once, with the whole order, and still there after a reload;
 * - held at the bottom edge, the list scrolls under the lifted row;
 * - a save that fails says so ("Could not save the new order") and puts the row back;
 * - every edit row's name is whole (its buttons go under it where they must), every control at
 *   least 48 CSS px, nothing scrolls sideways.
 * And, at 360 x 800 and on its side at 800 x 360 with Larger text (v0.20.0 phone review M1):
 * - a row held still at the top of the list on screen scrolls nothing and saves nothing;
 * - on its side with Larger text, a row moved one place lands one place away.
 * And, Watchlists v2 on with Larger text and Compact rows (v0.20.0 phone review L5): Save order
 * tapped 60 ms after a drop saves, and Save never moves.
 *
 * Each test keeps the text size it expects (review L6): a review stores Larger text for every
 * spec, so a check that depends on it reads the size the page shows.
 */
import { type CDPSession, expect, type Page, test } from '@playwright/test'
import { notHere, watchUnrouted } from './sd-routes'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

/** GA12: a request to the app's server that no fixture here answers fails the test. */
const routes = watchUnrouted()

const WS_PATH = '/__sd_market'
const IST_MS = 5.5 * 3_600_000
const DAY = '2026-11-24'
const NOW = Date.parse(`${DAY}T11:20:00+05:30`)

/** Epoch ms of an IST wall time on DAY. */
const ist = (hhmm: string) => {
  const [h, m] = hhmm.split(':').map(Number)
  return Date.parse(`${DAY}T00:00:00Z`) - IST_MS + (h * 60 + m) * 60_000
}

/** Eighteen rows, so the list runs past the bottom of either screen. Made-up prices. */
const SYMBOLS = [
  ['INFY', 'NSE'],
  ['TCS', 'NSE'],
  ['HDFCBANK', 'NSE'],
  ['NIFTY 50', 'NSE_INDEX'],
  ['BANKNIFTY30DEC2658500PE', 'NFO'],
  ['SBIN', 'NSE'],
  ['ITC', 'NSE'],
  ['LT', 'NSE'],
  ['AXISBANK', 'NSE'],
  ['MARUTI', 'NSE'],
  ['TITAN', 'NSE'],
  ['WIPRO', 'NSE'],
  ['SUNPHARMA', 'NSE'],
  ['NTPC', 'NSE'],
  ['ONGC', 'NSE'],
  ['ULTRACEMCO', 'NSE'],
  ['NESTLEIND', 'NSE'],
  ['BAJFINANCE', 'NSE'],
] as const
const FIRST = SYMBOLS.map((_, index) => index + 1)

/** What a row's handle is named, by item id. */
const TITLES: Record<number, string> = Object.fromEntries(
  SYMBOLS.map(([symbol], index) => [index + 1, symbol === 'BANKNIFTY30DEC2658500PE' ? 'BANKNIFTY 58500 PE' : symbol])
)

interface Server {
  order: number[]
  saves: number[][]
  /** M8.4 N4.1: Watchlists v2 on, the list in sections: item id to section id. */
  sections?: Record<number, number>
  arranges: unknown[]
  /** The next save is refused (no answer at all, as when the phone is offline). */
  failNext: boolean
  outside: string[]
}

async function serve(page: Page, server: Server) {
  await page.clock.install({ time: NOW })
  const timings = ['NSE', 'BSE', 'NFO', 'BFO', 'MCX', 'CDS'].map((exchange) => ({
    exchange,
    start_time: ist('09:15'),
    end_time: ist('15:30'),
  }))
  const json = (body: unknown, status = 200) => ({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
  const lists = () => [
    {
      id: 1,
      name: 'Core',
      position: 0,
      items: server.order.map((id, position) => ({
        id,
        symbol: SYMBOLS[id - 1][0],
        exchange: SYMBOLS[id - 1][1],
        position,
      })),
    },
  ]
  const inSection = (id: number) => server.order.filter((item) => server.sections?.[item] === id).length
  const view = () => ({
    ref: 'list:1',
    kind: 'list',
    name: 'Core',
    version: 'v:1',
    locked: false,
    as_of: null,
    lines: [],
    total: server.order.length,
    missing: [],
    sections: [
      { id: 10, name: 'Banks', mark: 0, position: 1, count: inSection(10) },
      { id: 11, name: 'IT', mark: 0, position: 2, count: inSection(11) },
    ],
    rows: server.order.map((id) => ({
      item: id,
      contract: {
        exchange: SYMBOLS[id - 1][1],
        symbol: SYMBOLS[id - 1][0],
        key: `${SYMBOLS[id - 1][1]}:${SYMBOLS[id - 1][0]}`,
        name: SYMBOLS[id - 1][0],
        lot: null,
        tick: 0.05,
        expiry: null,
        isin: null,
      },
      section_id: server.sections?.[id] ?? null,
      flag: null,
      has_note: false,
      expired: false,
      metric: null,
    })),
    follow: [],
    pref: { sort: 'list', descending: false, basis: 'close', held: false, cols: [] },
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
    '/watchlist/api/lists': () => json({ status: 'success', data: lists() }),
    // Watchlists v2 off, as it ships, so this is today's list (N4.1's case turns it on).
    '/sudarshan/watchlists/api/state': () =>
      json({
        status: 'ok',
        data: server.sections
          ? {
              enabled: true,
              versions: { lists: 'a:1', favourites: 1, flags: 1 },
              flag_names: [],
              favourites: [{ slot: 1, ref: 'list:1', kind: 'list', name: 'Core', count: server.order.length }],
            }
          : { enabled: false },
      }),
    '/sudarshan/watchlists/api/view': () => json({ status: 'ok', data: view() }),
    '/api/v1/multiquotes': (body) => {
      const asked = (body as { symbols: Array<{ symbol: string; exchange: string }> }).symbols
      return json({
        status: 'success',
        results: asked.map(({ symbol, exchange }, index) => ({
          symbol,
          exchange,
          data: { ltp: 1000 + index * 37.5, prev_close: 990 + index * 37.5, bid: 0, ask: 0 },
        })),
      })
    },
    '/api/v1/quotes': () => json({ status: 'success', data: { ltp: 1000, prev_close: 990 } }),
    '/api/v1/depth': () =>
      json({ status: 'success', data: { ltp: 1000, prev_close: 990, bids: [], asks: [] } }),
    // v0.25.0: the page reads the positions once, for its sheets' ticket product: nothing held here.
    '/api/v1/positionbook': () => json({ status: 'success', data: [] }),
    // GA12: read by this screen and left unanswered here on purpose, as before; listed so a new read fails.
    '/search/api/underlyings': notHere,
    '/sudarshan/session/today': notHere,
    '/sudarshan/alerts/api/state': notHere,
    '/sudarshan/screener/api/state': notHere,
    '/api/v1/symbol': notHere,
  }
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => {
      server.outside.push(route.request().url())
      return route.abort()
    }
  )
  await page.route(
    (url) => /^\/(api|auth|sudarshan|admin|watchlist|search|socket\.io)\//.test(url.pathname),
    (route) => {
      const request = route.request()
      const url = new URL(request.url())
      if (url.pathname.startsWith('/socket.io/')) return route.abort()
      if (url.pathname === '/watchlist/api/lists/1/items/order' && request.method() === 'PUT') {
        const order = (request.postDataJSON() as { order: number[] }).order
        server.saves.push(order)
        if (server.failNext) {
          server.failNext = false
          return route.abort('internetdisconnected')
        }
        server.order = order
        return route.fulfill(json({ status: 'success' }))
      }
      if (url.pathname === '/sudarshan/watchlists/api/lists/1/arrange' && request.method() === 'PUT') {
        server.arranges.push(request.postDataJSON())
        return route.fulfill(json({ status: 'ok', data: { version: 'v:2', id: 1, words: null } }))
      }
      const answer = answers[url.pathname]
      if (answer) return route.fulfill(answer(request.postDataJSON()))
      return routes.refuse(route)
    }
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
  await expect(page.getByRole('button', { name: /^INFY/ })).toBeVisible()
  // The order-updates line ("Connecting") comes in under the app bar after three seconds and
  // moves the page down: brought on now, so nothing is measured before it and touched after.
  await page.clock.fastForward(4_000)
  await expect(page.getByText('Connecting', { exact: false }).first()).toBeVisible()
}

/** Edit mode, from the list's menu (its half-second guard waited out). */
async function edit(page: Page) {
  await page.getByRole('button', { name: 'List options' }).tap()
  await page.waitForTimeout(700)
  await page.getByRole('menuitem', { name: 'Reorder or remove' }).tap()
  await expect(page.getByRole('button', { name: 'Drag INFY' })).toBeVisible()
}

/** The rows of edit mode, top first, by their handles' names. */
async function editOrder(page: Page): Promise<string[]> {
  return page.evaluate(() =>
    [...document.querySelectorAll('[data-drag-handle]')].map((el) =>
      (el.getAttribute('aria-label') ?? '').replace(/^Drag /, '')
    )
  )
}

const titles = (ids: number[]) => ids.map((id) => TITLES[id])

/** The text size a test expects, kept before the page loads (review L6). */
async function keepTextSize(page: Page, large: boolean) {
  await page.addInitScript((larger) => {
    if (larger) localStorage.setItem('sudarshan-text', 'large')
    else localStorage.removeItem('sudarshan-text')
  }, large)
}

/** Whether the page shows Larger text (the size it applied, whatever was stored). */
const largerShown = (page: Page) =>
  page.evaluate(() => document.documentElement.getAttribute('data-text') === 'large')

/**
 * Where the list shows through the window, as the drag finds it: under a bar stuck to the top
 * (the app bar) and above one fixed to the bottom (the bottom bar), in CSS px from the top.
 */
async function listRoom(page: Page) {
  return page.evaluate(() => {
    let top = 0
    let bottom = window.innerHeight
    for (const bar of document.querySelectorAll<HTMLElement>('nav')) {
      const { position } = getComputedStyle(bar)
      const box = bar.getBoundingClientRect()
      if ((position !== 'sticky' && position !== 'fixed') || box.height === 0) continue
      if (box.top + box.height / 2 < window.innerHeight / 2) top = Math.max(top, box.bottom)
      else bottom = Math.min(bottom, box.top)
    }
    return { top, bottom }
  })
}

/** Scroll the page by what puts the middle of a row (edit mode) at `y` on the screen. */
async function scrollRowMiddleTo(page: Page, title: string, y: number) {
  const by = (await rowMiddle(page, title)) - y
  await page.evaluate((dy) => window.scrollBy(0, dy), by)
  await expect.poll(async () => Math.abs((await rowMiddle(page, title)) - y)).toBeLessThan(1.5)
}

/** One finger, by the browser's own touch input (it scrolls, and pointer events follow it). */
function finger(cdp: CDPSession) {
  const send = (type: 'touchStart' | 'touchMove' | 'touchEnd', x: number, y: number) =>
    cdp.send('Input.dispatchTouchEvent', {
      type,
      touchPoints: type === 'touchEnd' ? [] : [{ x, y, radiusX: 4, radiusY: 4, force: 1, id: 1 }],
    })
  return {
    down: (x: number, y: number) => send('touchStart', x, y),
    up: (x: number, y: number) => send('touchEnd', x, y),
    /** Glide from one point to another in small steps, as a finger does. */
    async glide(from: { x: number; y: number }, to: { x: number; y: number }, steps = 12) {
      for (let i = 1; i <= steps; i += 1) {
        await send('touchMove', from.x + ((to.x - from.x) * i) / steps, from.y + ((to.y - from.y) * i) / steps)
        await new Promise((done) => setTimeout(done, 16))
      }
    },
  }
}

async function centre(page: Page, name: string) {
  const box = await page.getByRole('button', { name, exact: true }).boundingBox()
  if (!box) throw new Error(`${name} is not on screen`)
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 }
}

/** The middle of a row in edit mode, found by its handle's name. */
async function rowMiddle(page: Page, title: string) {
  const row = page.getByRole('button', { name: `Drag ${title}`, exact: true }).locator('xpath=ancestor::li[1]')
  const box = await row.boundingBox()
  if (!box) throw new Error(`${title} is not on screen`)
  return box.y + box.height / 2
}

/**
 * Hold a row's handle past the quarter second and glide it until its middle is `past` pixels
 * below (or above, when negative) the middle of the row named `onto`. Rows differ in height
 * (with Larger text at 320 px a long name puts the buttons on a line of their own), so the aim
 * is the rows' middles, never the handles'.
 */
async function drag(page: Page, cdp: CDPSession, title: string, onto: string, past: number) {
  const touch = finger(cdp)
  const from = await centre(page, `Drag ${title}`)
  const end = { x: from.x, y: from.y + (await rowMiddle(page, onto)) + past - (await rowMiddle(page, title)) }
  await touch.down(from.x, from.y)
  await page.waitForTimeout(400)
  await touch.glide(from, end)
  return { end, up: () => touch.up(end.x, end.y) }
}

/** Every edit row: its name whole, its parts never broken inside, every control 48 px or more. */
async function editRowChecks(page: Page) {
  return page.evaluate(() => {
    const doc = document.documentElement
    const tops = (range: Range) => new Set([...range.getClientRects()].map((at) => Math.round(at.top)))
    const rows = [...document.querySelectorAll<HTMLElement>('li:has(> [data-drag-handle])')].map((row) => {
      const title = row.querySelector<HTMLElement>('span[title]') as HTMLElement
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
      const edge = row.getBoundingClientRect()
      const small = [...row.querySelectorAll<HTMLElement>('button')]
        .filter((button) => {
          const box = button.getBoundingClientRect()
          return box.width < 47.5 || box.height < 47.5
        })
        .map((button) => button.getAttribute('aria-label'))
      const outside = [...row.querySelectorAll<HTMLElement>('button, span[title]')]
        .filter((el) => {
          const box = el.getBoundingClientRect()
          return box.left < edge.left - 0.5 || box.right > edge.right + 0.5
        })
        .map((el) => el.getAttribute('aria-label') ?? el.textContent)
      return {
        name: title.textContent ?? '',
        cut: title.scrollWidth > title.clientWidth + 0.5,
        split,
        small,
        outside,
        wrapped:
          (row.querySelector('[aria-label^="Remove"]') as HTMLElement).getBoundingClientRect().top >
          title.getBoundingClientRect().bottom,
      }
    })
    return { sideways: doc.scrollWidth > doc.clientWidth, rows }
  })
}

for (const screen of [
  { label: '360 x 800', viewport: { width: 360, height: 800 }, large: false },
  { label: '320 x 640 with Larger text', viewport: { width: 320, height: 640 }, large: true },
]) {
  test.describe(`dragging a row in today's watchlist, ${screen.label}`, () => {
    test.use({ viewport: screen.viewport, hasTouch: true, isMobile: true })

    let server: Server
    test.beforeEach(async ({ page }) => {
      server = { order: [...FIRST], saves: [], arranges: [], failNext: false, outside: [] }
      await keepTextSize(page, screen.large)
      await serve(page, server)
    })
    test.afterEach(() => {
      expect(server.outside, 'a request to another host').toEqual([])
    })

    test('a tap still opens the sheet, and a quick tap on a handle moves nothing', async ({
      page,
    }) => {
      await page.getByRole('button', { name: /^TCS/ }).tap()
      await expect(page.getByRole('dialog', { name: 'TCS' })).toBeVisible()
      await page.keyboard.press('Escape')
      await expect(page.getByRole('dialog')).toHaveCount(0)
      await edit(page)
      await page.getByRole('button', { name: 'Drag TCS', exact: true }).tap()
      await page.waitForTimeout(400)
      expect(await editOrder(page)).toEqual(titles(FIRST))
      expect(server.saves).toEqual([])
      await expect(page.getByRole('dialog')).toHaveCount(0)
    })

    test('a swipe on a row scrolls the list and moves nothing, in edit mode too', async ({
      page,
    }) => {
      await edit(page)
      const cdp = await page.context().newCDPSession(page)
      const touch = finger(cdp)
      const name = await page.getByText('SBIN', { exact: true }).boundingBox()
      if (!name) throw new Error('SBIN is not on screen')
      const start = { x: name.x + name.width / 2, y: name.y + name.height / 2 }
      await touch.down(start.x, start.y)
      await touch.glide(start, { x: start.x, y: start.y - 250 })
      await touch.up(start.x, start.y - 250)
      await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(100)
      await page.waitForTimeout(400)
      expect(await editOrder(page)).toEqual(titles(FIRST))
      expect(server.saves).toEqual([])
    })

    test('the handle held lifts the row; let go, it is saved once and kept after a reload', async ({
      page,
    }, info) => {
      await edit(page)
      const checks = await editRowChecks(page)
      info.annotations.push({ type: 'rows', description: JSON.stringify(checks.rows) })
      expect(checks.sideways, 'sideways scroll').toBe(false)
      for (const row of checks.rows) {
        expect(row.cut, `${row.name}: the name is cut`).toBe(false)
        expect(row.split, `${row.name}: a part broken inside itself`).toEqual([])
        expect(row.small, `${row.name}: controls under 48 px`).toEqual([])
        expect(row.outside, `${row.name}: parts outside the row`).toEqual([])
      }
      // Upright at 360 with the usual text every row keeps its buttons beside its name; with
      // Larger text a long name puts them on a line under it, as designed (review L6).
      if (!(await largerShown(page))) expect(checks.rows.filter((row) => row.wrapped)).toEqual([])
      await page.screenshot({ path: info.outputPath(`drag-edit-${screen.viewport.width}.png`) })

      // HDFCBANK, the 3rd row (on the first screen of both phones, above the bottom bar), up to
      // the top: it lands first and the two above it move down a place.
      const cdp = await page.context().newCDPSession(page)
      const held = await drag(page, cdp, 'HDFCBANK', 'INFY', -4)
      await expect(page.locator('li[data-lifted="true"]')).toHaveCount(1)
      await page.screenshot({ path: info.outputPath(`drag-lifted-${screen.viewport.width}.png`) })
      await held.up()

      const expected = [3, 1, 2, ...FIRST.slice(3)]
      await expect.poll(() => editOrder(page)).toEqual(titles(expected))
      await expect(page.locator('li[data-lifted="true"]')).toHaveCount(0)
      await expect(page.getByRole('status').filter({ hasText: 'HDFCBANK moved to 1st.' })).toBeAttached()
      await page.waitForTimeout(600)
      expect(server.saves).toEqual([expected])
      // Every row sits in its place: nothing is left shifted.
      const shifted = await page.evaluate(
        () => [...document.querySelectorAll<HTMLElement>('li')].filter((li) => li.style.transform).length
      )
      expect(shifted).toBe(0)

      await page.reload()
      await expect(page.getByRole('button', { name: /^INFY/ })).toBeVisible()
      const shown = await page.evaluate(() =>
        [...document.querySelectorAll('li > button[aria-haspopup="dialog"] span[title]')].map(
          (el) => el.textContent
        )
      )
      expect(shown).toEqual(titles(expected))
    })

    test('held at the bottom edge, the list scrolls under the lifted row', async ({ page }) => {
      await edit(page)
      // Above the bottom bar (76 dp, more with Larger text) and inside the 64 px band over it.
      const barTop = await page.evaluate(() => {
        const bar = [...document.querySelectorAll('nav')].find(
          (nav) => getComputedStyle(nav).position === 'fixed'
        )
        return bar ? bar.getBoundingClientRect().top : window.innerHeight
      })
      const firstScreen = await page.evaluate(
        (edge) =>
          [...document.querySelectorAll('li:has(> [data-drag-handle])')].filter(
            (li) => li.getBoundingClientRect().bottom <= edge
          ).length,
        barTop
      )
      const cdp = await page.context().newCDPSession(page)
      const touch = finger(cdp)
      const from = await centre(page, 'Drag INFY')
      const bottom = barTop - 24
      await touch.down(from.x, from.y)
      await page.waitForTimeout(400)
      await touch.glide(from, { x: from.x, y: bottom }, 20)
      await expect.poll(() => page.evaluate(() => window.scrollY), { timeout: 5_000 }).toBeGreaterThan(250)
      await touch.up(from.x, bottom)
      await expect.poll(() => server.saves.length).toBe(1)
      const saved = server.saves[0]
      // INFY went further down than any row the first screen showed whole.
      expect(saved.indexOf(1)).toBeGreaterThanOrEqual(firstScreen)
      expect([...saved].sort((a, b) => a - b)).toEqual(FIRST)
      await expect.poll(() => editOrder(page)).toEqual(titles(saved))
    })

    test('a save that fails says so and puts the row back', async ({ page }) => {
      await edit(page)
      server.failNext = true
      // INFY a place down, past the middle of TCS.
      const cdp = await page.context().newCDPSession(page)
      const held = await drag(page, cdp, 'INFY', 'TCS', 4)
      await held.up()
      await expect(page.getByText('Could not save the new order')).toBeVisible()
      await expect.poll(() => editOrder(page)).toEqual(titles(FIRST))
      expect(server.saves).toEqual([[2, 1, ...FIRST.slice(2)]])
      expect(server.order).toEqual(FIRST)
    })
  })
}

/**
 * v0.20.0 phone review M1: the list scrolls under a lifted row only once the finger moves into an
 * edge band (or toward that edge past the slop), never from where the row lifted, and the bands
 * leave room on a phone on its side with Larger text to move a row one place.
 */
for (const screen of [
  { label: '360 x 800', viewport: { width: 360, height: 800 }, large: false },
  { label: '800 x 360 with Larger text', viewport: { width: 800, height: 360 }, large: true },
]) {
  test.describe(`a row near the screen's edge in today's watchlist, ${screen.label}`, () => {
    test.use({ viewport: screen.viewport, hasTouch: true, isMobile: true })

    let server: Server
    test.beforeEach(async ({ page }) => {
      server = { order: [...FIRST], saves: [], arranges: [], failNext: false, outside: [] }
      await keepTextSize(page, screen.large)
      await serve(page, server)
    })
    test.afterEach(() => {
      expect(server.outside, 'a request to another host').toEqual([])
    })

    test('a row held still at the top of the list on screen scrolls nothing and saves nothing', async ({
      page,
    }, info) => {
      await edit(page)
      // SBIN, the 6th row, scrolled up to be the first row under the app bar, as the review had it.
      const room = await listRoom(page)
      const sbin = page.getByRole('button', { name: 'Drag SBIN', exact: true }).locator('xpath=ancestor::li[1]')
      const height = ((await sbin.boundingBox()) as { height: number }).height
      await scrollRowMiddleTo(page, 'SBIN', room.top + height / 2)
      const before = await page.evaluate(() => window.scrollY)
      expect(before, 'the list is scrolled down').toBeGreaterThan(200)

      const cdp = await page.context().newCDPSession(page)
      const touch = finger(cdp)
      const at = await centre(page, 'Drag SBIN')
      info.annotations.push({ type: 'hold', description: JSON.stringify({ room, at, before }) })
      await touch.down(at.x, at.y)
      await expect(page.locator('li[data-lifted="true"]')).toHaveCount(1)
      // It drifts 2 px toward the top and keeps still.
      await touch.glide(at, { x: at.x, y: at.y - 2 }, 2)
      await page.waitForTimeout(700)
      const held = await page.evaluate(() => window.scrollY)
      await touch.up(at.x, at.y - 2)

      expect(held, 'the list scrolled while the row was held still').toBe(before)
      await page.waitForTimeout(600)
      expect(server.saves).toEqual([])
      expect(await editOrder(page)).toEqual(titles(FIRST))
    })

    if (screen.large)
      test('on its side with Larger text, a row moved one place lands one place away', async ({
        page,
      }, info) => {
        await edit(page)
        // As the review had it: a row taken just past the middle of the one below it, the finger
        // ending 44 px above the screen's foot (316 px of 360), where the old 64 px band scrolled
        // the list. SBIN past ITC, scrolled there (the review's INFY and TCS sit at the list's
        // head, where the page cannot be scrolled to put them there).
        const room = await listRoom(page)
        await scrollRowMiddleTo(page, 'ITC', room.bottom - 48)
        const cdp = await page.context().newCDPSession(page)
        const held = await drag(page, cdp, 'SBIN', 'ITC', 4)
        info.annotations.push({ type: 'one place', description: JSON.stringify({ room, end: held.end }) })
        // Inside the old 64 px band, outside the band sized to this room (a sixth of it).
        expect(held.end.y, 'the finger ends where the review had it').toBeGreaterThan(room.bottom - 64)
        expect(held.end.y).toBeLessThan(room.bottom - (room.bottom - room.top) / 6)
        await page.waitForTimeout(300)
        await held.up()

        const expected = [1, 2, 3, 4, 5, 7, 6, ...FIRST.slice(7)]
        await expect.poll(() => server.saves.length).toBe(1)
        expect(server.saves).toEqual([expected])
        await expect.poll(() => editOrder(page)).toEqual(titles(expected))
        await expect(page.getByRole('status').filter({ hasText: 'SBIN moved to 7th.' })).toBeAttached()
      })
  })
}

/**
 * M8.4 N4.1: Watchlists v2 on (its switch ships off), the list in two sections.
 * In edit mode a symbol dragged onto a section's header goes to that section's top, in the draft;
 * Save order sends it in one arrange. Upright at 360 x 800, by touch.
 */
test.describe('dragging a symbol into a section, Watchlists v2 on, 360 x 800', () => {
  test.use({ viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true })

  test('a symbol dropped on a header lands at that section top, saved with Save order', async ({ page }, info) => {
    // Short names, so every row keeps its five controls beside it and all stay mid-screen:
    // INFY and TCS in no section, SBIN and ITC in Banks (10), LT and TITAN in IT (11).
    const server: Server = {
      order: [1, 2, 6, 7, 8, 11],
      saves: [],
      arranges: [],
      failNext: false,
      outside: [],
      sections: { 6: 10, 7: 10, 8: 11, 11: 11 },
    }
    await serve(page, server)
    await edit(page)
    await expect(page.getByRole('button', { name: 'Save order' })).toBeVisible()
    const header = await page.locator('li[data-section="10"]').boundingBox()
    if (!header) throw new Error('the Banks header is not on screen')
    // TCS's middle onto the middle of the Banks header right under it.
    const cdp = await page.context().newCDPSession(page)
    const past = header.y + header.height / 2 - (await rowMiddle(page, 'INFY'))
    const held = await drag(page, cdp, 'TCS', 'INFY', past)
    await page.screenshot({ path: info.outputPath('drag-v2-lifted-360.png') })
    await held.up()
    await expect(page.getByRole('status').filter({ hasText: 'TCS moved to 1st in Banks.' })).toBeAttached()
    await expect(page.getByText('The new order is not saved yet.')).toBeVisible()
    expect(server.arranges).toEqual([])
    expect(server.saves).toEqual([])
    await page.getByRole('button', { name: 'Save order' }).tap()
    await expect.poll(() => server.arranges.length).toBe(1)
    const item = (id: number, section_id: number | null) => ({
      exchange: SYMBOLS[id - 1][1],
      symbol: SYMBOLS[id - 1][0],
      section_id,
    })
    expect(server.arranges[0]).toEqual({
      id: 1,
      version: 'v:1',
      sections: [10, 11],
      items: [item(1, null), item(2, 10), item(6, 10), item(7, 10), item(8, 11), item(11, 11)],
    })
    expect(server.outside, 'a request to another host').toEqual([])
  })
})

/**
 * v0.20.0 phone review L5, Watchlists v2 on, with Larger text and Compact rows stored: Save order
 * tapped about 60 ms after a drop, where the finger saw it before the drag. Two things were wrong
 * on the old code:
 * - the row is let go while still moving, and the browser read the handle's touch as a scroll (one
 *   that `touch-action: none` lets scroll nothing), so it started a fling; a tap while a fling runs
 *   stops the fling and clicks nothing (about one run in three here). The handle now takes its
 *   touch moves, so there is no scroll gesture and no fling;
 * - the unsaved line came in under Save at the drop and lifted it by about 27 px in a bar stuck
 *   above the bottom bar. The bar now keeps the line's room from before the drag to after the save.
 */
test.describe('Save order right after a drop, Watchlists v2 on, Larger text and Compact rows, 360 x 800', () => {
  test.use({ viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true })

  test('a tap on Save 60 ms after a drop saves once, and Save never moved (review L5)', async ({ page }) => {
    await page.addInitScript(() => {
      localStorage.setItem('sudarshan-text', 'large')
      localStorage.setItem('sudarshan-density', 'compact')
    })
    // Long enough for the bar to be stuck: INFY and TCS in no section, SBIN and ITC in Banks (10),
    // LT, TITAN and six more in IT (11).
    const server: Server = {
      order: [1, 2, 6, 7, 8, 11, 12, 13, 14, 15, 16, 17],
      saves: [],
      arranges: [],
      failNext: false,
      outside: [],
      sections: { 6: 10, 7: 10, 8: 11, 11: 11, 12: 11, 13: 11, 14: 11, 15: 11, 16: 11, 17: 11 },
    }
    await serve(page, server)
    expect(await largerShown(page), 'Larger text shown').toBe(true)
    expect(await page.evaluate(() => document.documentElement.getAttribute('data-density'))).toBe('compact')
    await edit(page)
    const save = page.getByRole('button', { name: 'Save order' })
    await expect(save).toBeDisabled()
    const before = await save.boundingBox()
    const bar = await page.locator('[data-save-bar]').boundingBox()
    if (!before || !bar) throw new Error('Save order is not on screen')
    const room = await listRoom(page)
    // Stuck there, not at the list's end (the bottom bar's own edge is within a pixel of it).
    expect(Math.abs(bar.y + bar.height - room.bottom), 'the bar sits on the bottom bar').toBeLessThan(1.5)

    // Every place Save is drawn at from here to after the save: at each pointer and touch event
    // (the drop's pointerup and touchend among them) and on every frame.
    await page.evaluate(() => {
      const button = [...document.querySelectorAll('button')].find((el) => el.textContent === 'Save order')
      if (!button) throw new Error('no Save order')
      const seen = new Set<number>()
      const note = () => seen.add(Math.round(button.getBoundingClientRect().top * 10) / 10)
      for (const type of ['pointerdown', 'pointerup', 'touchstart', 'touchend', 'click'])
        window.addEventListener(type, note, { capture: true })
      const frame = () => {
        note()
        requestAnimationFrame(frame)
      }
      frame()
      ;(window as unknown as { saveTops: Set<number> }).saveTops = seen
    })

    const header = await page.locator('li[data-section="10"]').boundingBox()
    if (!header) throw new Error('the Banks header is not on screen')
    const cdp = await page.context().newCDPSession(page)
    const past = header.y + header.height / 2 - (await rowMiddle(page, 'INFY'))
    const held = await drag(page, cdp, 'TCS', 'INFY', past)
    await held.up()
    await page.waitForTimeout(60)
    const at = { x: before.x + before.width / 2, y: before.y + before.height / 2 }
    const touch = finger(cdp)
    await touch.down(at.x, at.y)
    await touch.up(at.x, at.y)

    await expect.poll(() => server.arranges.length, 'the tap saved').toBe(1)
    const item = (id: number, section_id: number | null) => ({
      exchange: SYMBOLS[id - 1][1],
      symbol: SYMBOLS[id - 1][0],
      section_id,
    })
    expect(server.arranges[0]).toEqual({
      id: 1,
      version: 'v:1',
      sections: [10, 11],
      items: [
        item(1, null),
        item(2, 10),
        item(6, 10),
        item(7, 10),
        ...[8, 11, 12, 13, 14, 15, 16, 17].map((id) => item(id, 11)),
      ],
    })
    await expect(page.getByRole('status').filter({ hasText: 'TCS moved to 1st in Banks.' })).toBeAttached()
    await expect(save).toBeDisabled() // saved: nothing new to save
    await expect(page.getByText('The new order is not saved yet.')).toHaveCount(0)
    const tops = await page.evaluate(() => [...(window as unknown as { saveTops: Set<number> }).saveTops])
    expect(tops, 'every place Save order was drawn at').toEqual([Math.round(before.y * 10) / 10])
    expect(server.saves).toEqual([])
    expect(server.outside, 'a request to another host').toEqual([])
  })
})
