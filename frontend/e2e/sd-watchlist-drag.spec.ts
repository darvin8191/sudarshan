/**
 * M8.3 N4.2: a row dragged to its place in today's watchlist (Watchlists v2 off, as the owner runs
 * it), by touch, in a real browser: on a phone upright (360 x 800) and at 320 x 640 with Larger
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
 */
import { type CDPSession, expect, type Page, test } from '@playwright/test'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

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
      { id: 10, name: 'Banks', mark: 0, position: 1, count: 2 },
      { id: 11, name: 'IT', mark: 0, position: 2, count: 2 },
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
    // The owner's setting: Watchlists v2 off, so this is today's list (N4.1's case turns it on).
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
      return route.fulfill(json({ status: 'error', message: 'Not answered in this test.' }, 404))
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
      if (screen.large)
        await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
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
      // Upright at 360 every row keeps its buttons beside its name.
      if (!screen.large) expect(checks.rows.filter((row) => row.wrapped)).toEqual([])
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
 * M8.4 N4.1: Watchlists v2 on (its switch is off on the owner's server), the list in two sections.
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
