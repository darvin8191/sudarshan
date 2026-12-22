/**
 * The parts the owner switches on for one member of the family (v0.26.0), in a real browser at
 * 360 x 800, in English and in Gujarati: each keeps the phone's width, its bottom bar on the
 * screen and its controls at 48 dp, speaks the member's language, and has nothing that could
 * send an order. Nothing reaches a server: every answer and every tick is a fixture here, and
 * every value is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-family-parts.spec.ts
 */
import { expect, type Page, type TestInfo, test, type WebSocketRoute } from '@playwright/test'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')
test.use({ viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true })

type Lang = 'en' | 'gu'
const LANGS: Lang[] = ['en', 'gu']
const GUJARATI = /[઀-૿]/

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const ok = (data: unknown) => json({ status: 'success', data })

let caught = { outside: [] as string[], unrouted: [] as string[], writes: [] as string[] }
test.beforeEach(() => {
  caught = { outside: [], unrouted: [], writes: [] }
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
  expect(caught.unrouted, 'a request no fixture answers').toEqual([])
})

/** The member asking: everything off but what a test switches on. */
const meOf = (language: Lang, shows: Record<string, unknown>, over: Record<string, unknown> = {}) => ({
  member: { id: 1, handle: 'member_a', display_name: 'Member A', role: 'viewer', language },
  privacy: { pnl: true, qty: true, funds: false, orders: true },
  hidden: ['funds'],
  limited: false,
  device: {
    id: 'device-1',
    label: 'Android phone',
    created_at: 1,
    last_seen_at: 2,
    place: null,
    current: true,
    notifications: null,
  },
  expires_at: 9_999_999_999_999,
  shows: { own_list: false, ...shows },
  ...over,
})

type Answer = (url: URL, body: unknown) => ReturnType<typeof json>

/** The service's fixtures for one page, and its socket: what is followed is answered with a price. */
async function serve(
  page: Page,
  me: ReturnType<typeof meOf>,
  answers: Record<string, Answer>,
  prices: Record<string, { ltp: number; close: number }> = {},
  capped: string[] = []
) {
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => {
      caught.outside.push(route.request().url())
      return route.abort()
    }
  )
  await page.route(
    (url) => /^\/(api|auth|sudarshan|socket\.io|admin|family\/api)\//.test(url.pathname),
    (route) => {
      const request = route.request()
      const url = new URL(request.url())
      if (request.method() !== 'GET') caught.writes.push(`${request.method()} ${url.pathname}`)
      const answer = url.pathname === '/family/api/me' ? () => ok(me) : answers[url.pathname]
      if (answer) return route.fulfill(answer(url, request.postDataJSON()))
      caught.unrouted.push(url.pathname)
      return route.fulfill(json({ status: 'error', message: 'Not answered in this test.' }, 404))
    }
  )
  await page.routeWebSocket(
    (url) => url.pathname === '/family/ws',
    (ws: WebSocketRoute) => {
      const say = (message: unknown) => ws.send(JSON.stringify(message))
      const past = new Map<string, { symbol: string; exchange: string }>()
      ws.onMessage((raw) => {
        const message = JSON.parse(String(raw)) as {
          action: string
          symbols?: Array<{ symbol: string; exchange: string }>
        }
        if (message.action === 'authenticate') {
          say({ type: 'auth', status: 'success' })
          say({ type: 'feed_state', state: 'realtime', since: Date.now() })
        } else if (message.action === 'subscribe') {
          const symbols = message.symbols ?? []
          say({ type: 'subscribe', status: 'success', symbols })
          // as the service does: every symbol of this socket past the feed's limit, each time
          for (const each of symbols) if (capped.includes(each.symbol)) past.set(each.symbol, each)
          say({ type: 'quotes', quotes: [], capped: [...past.values()] })
          for (const each of symbols) {
            const price = prices[each.symbol]
            if (!price || capped.includes(each.symbol)) continue
            say({
              type: 'market_data',
              ...each,
              mode: 1,
              data: { ...price, prev_close: price.close, timestamp: Date.now() },
            })
          }
        }
      })
    }
  )
}

/** What every screen of the family view must keep on a phone. */
async function fits(page: Page, info: TestInfo, name: string, root = 'main') {
  const at = await page.evaluate((selector) => {
    const bar = document.querySelector('nav[aria-label="Family"]') as HTMLElement
    const box = (el: Element) => el.getBoundingClientRect()
    const holder = document.querySelector(selector) as HTMLElement
    const controls = [...holder.querySelectorAll('button, a, input, select, [role="tab"]')].filter(
      (el) => box(el).width > 0
    )
    return {
      scroll: document.documentElement.scrollWidth,
      client: document.documentElement.clientWidth,
      barTop: box(bar).top,
      barBottom: box(bar).bottom,
      small: controls
        .filter((el) => box(el.closest('label') ?? el).height < 47.5)
        .map((el) => el.getAttribute('aria-label') || el.textContent || el.tagName),
      past: [...holder.querySelectorAll('*')]
        .filter((el) => el.children.length === 0 && (el.textContent ?? '').trim() !== '')
        .filter((el) => !el.closest('[data-scrolls]') && getComputedStyle(el).position !== 'absolute')
        .filter((el) => box(el).right > document.documentElement.clientWidth + 0.5)
        .map((el) => el.textContent),
      names: [...document.querySelectorAll('button, a, [role="button"]')].map((el) =>
        (el.getAttribute('aria-label') || el.textContent || '').trim()
      ),
    }
  }, root)
  expect.soft(at.scroll, `${name}: no sideways page scroll`).toBeLessThanOrEqual(at.client)
  expect.soft(at.barTop, `${name}: the bottom bar is on the screen`).toBeGreaterThan(0)
  expect.soft(at.barBottom, `${name}: and whole`).toBeLessThanOrEqual(800.5)
  expect.soft(at.small, `${name}: every control is a 48 dp target`).toEqual([])
  expect.soft(at.past, `${name}: nothing runs off the right edge`).toEqual([])
  const acts = /\b(buy|sell|exit|place|modify|square[- ]off|order now)\b/i
  expect.soft(at.names.filter((each) => acts.test(each)), `${name}: nothing order-capable`).toEqual([])
  await info.attach(name, { body: await page.screenshot(), contentType: 'image/png' })
}

for (const lang of LANGS) {
  test.describe(`in ${lang === 'en' ? 'English' : 'Gujarati'}`, () => {
    test('a member\'s own list: found, added, followed, taken off (M8.15)', async ({ page }, info) => {
      const rows = [
        { symbol: 'INFY', exchange: 'NSE', name: 'Infosys Limited' },
        { symbol: 'BAJAJFINSV', exchange: 'NSE', name: 'Bajaj Finserv Limited' },
        { symbol: 'NIFTY', exchange: 'NSE_INDEX', name: 'NIFTY 50' },
      ]
      const wide = { symbol: 'TATACONSUM', exchange: 'NSE', name: 'Tata Consumer Products Limited' }
      const list = () => ok({ rows, most: 10 })
      await serve(
        page,
        meOf(lang, { own_list: true }),
        {
          '/family/api/watchlists': () => ok([]),
          '/family/api/own_list': (_url, body) => {
            if (body) rows.push(wide)
            return list()
          },
          '/family/api/own_list/remove': (_url, body) => {
            const { symbol } = body as { symbol: string }
            rows.splice(rows.findIndex((each) => each.symbol === symbol), 1)
            return list()
          },
          '/family/api/symbols': () => ok({ hits: [wide, rows[0]] }),
        },
        {
          INFY: { ltp: 1523.4, close: 1500 },
          NIFTY: { ltp: 24_512.35, close: 24_600 },
          TATACONSUM: { ltp: 1_012.55, close: 1_000 },
        },
        ['BAJAJFINSV']
      )
      await page.goto('/family/watchlist')
      const own = page.getByRole('list', { name: lang === 'en' ? 'My list' : 'મારી યાદી' })
      await expect(own.locator('[data-symbol="INFY"]')).toContainText('1,523.40')
      await expect(own.locator('[data-symbol="BAJAJFINSV"]')).toContainText('Not real-time')
      await fits(page, info, `own-list-${lang}`)
      if (lang === 'gu') await expect(page.getByTestId('family-title')).toHaveText(GUJARATI)

      const add = page.getByRole('button', { name: lang === 'en' ? 'Add a symbol' : 'સિમ્બોલ ઉમેરો' })
      await add.click()
      const sheet = page.getByRole('dialog')
      await sheet.getByRole('searchbox').fill('tata')
      const pick = sheet.getByRole('button', { name: /TATACONSUM/ })
      await expect(pick).toBeVisible()
      await fits(page, info, `own-list-search-${lang}`, '[role="dialog"]')
      await expect(sheet).not.toHaveAttribute('data-settling', /./)
      await pick.click()
      await expect(pick).toBeDisabled()
      await sheet.getByRole('button', { name: 'Close' }).click()
      await expect(own.locator('[data-symbol="TATACONSUM"]')).toContainText('1,012.55')

      await own.getByRole('button', { name: /INFY/ }).click()
      await expect(own.locator('[data-symbol="INFY"]')).toHaveCount(0)
      await fits(page, info, `own-list-taken-off-${lang}`)
      expect(caught.writes).toEqual([
        'POST /family/api/own_list',
        'POST /family/api/own_list/remove',
      ])
    })
  })
}
