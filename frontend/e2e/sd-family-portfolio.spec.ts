/**
 * A family member's Portfolio page on the phone (v0.18.0 verifier V1), in a real browser. The
 * owner shares four portfolios, the fourth with limited detail; on a phone its tab sits past the
 * tab row's right edge. The tab carries words for a screen reader (`sr-only`, placed absolutely),
 * and a tab row that is not positioned let them escape its clipping: the page grew wider than the
 * phone and the bottom bar slid below the screen. At 360 x 800, and at 320 x 640 with Larger
 * text, the page keeps the phone's width and the bar stays on the screen. And the shared Upstox
 * tab (v0.21.0 B1): its worth is its holdings' (the service sends them as the summary's `upstox`
 * part, with `live: null`), never the ₹0.00 of its empty custom-tab view. Nothing reaches a
 * server: every answer is a fixture here. Every value is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-family-portfolio.spec.ts
 */
import { expect, type Page, test } from '@playwright/test'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const ok = (data: unknown) => json({ status: 'success', data })

/** Requests to other hosts, and to the app's server that no fixture answers. */
let caught = { outside: [] as string[], unrouted: [] as string[] }
test.beforeEach(() => {
  caught = { outside: [], unrouted: [] }
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
  expect(caught.unrouted, 'a request no fixture answers').toEqual([])
})

const NAMES = ['Long term', 'Dividend shares', 'Monthly SIP', 'Gold and silver']
const tab = (id: number) => ({
  id,
  name: NAMES[id - 1],
  kind: 'custom',
  level: id === 4 ? 'restricted' : 'view',
  expires_at: null,
})
const live = (value: number) => ({
  rows: [],
  totals: { value_paise: value, overall_gain_paise: value / 10, today: { paise: 500, pct: '0.5000' } },
})

const ME = {
  member: { id: 1, handle: 'member_a', display_name: 'Member A', role: 'viewer', language: 'en' },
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
}

/** The Upstox tab as the service sends it: two holdings worth ₹42,500.00 at the read. */
const UPSTOX = { id: 9, name: 'Upstox', kind: 'upstox', level: 'view', expires_at: null }
const holding = (symbol: string, qty: number, avg: number, last: number, close: number, pnl: number) => ({
  instrument_key: `NSE_EQ|${symbol}`,
  exchange: 'NSE',
  symbol,
  name: `${symbol} Limited`,
  qty_u: qty * 1_000_000,
  avg_price_u: avg * 10_000,
  last_price_u: last * 10_000,
  close_price_u: close * 10_000,
  pnl_paise: pnl * 100,
})

/** N17.3: one position of the owner's, as the service sends it to a member shown everything. */
const KEY = 'NSE_FO|43919'
const CALL = {
  instrument_key: KEY,
  exchange: 'NFO',
  symbol: 'NIFTY08DEC2625900CE',
  name: 'NIFTY 25900 CE 08 DEC 26',
  product: 'I',
  side: 'long',
  qty_u: 65_000_000,
  overnight_qty_u: 0,
  day_buy_qty_u: 65_000_000,
  day_sell_qty_u: 0,
  avg_price_u: 1_100_000,
  buy_price_u: 1_100_000,
  sell_price_u: 0,
  last_price_u: 1_180_000,
  close_price_u: 1_020_000,
  multiplier: 1,
  pnl_paise: 520_000,
  realised_paise: 0,
  unrealised_paise: 520_000,
  value_paise: 7_670_000,
}
const order = (id: string, fields: Record<string, unknown>) => ({
  order_id: id,
  instrument_key: KEY,
  exchange: 'NFO',
  symbol: 'NIFTY08DEC2625900CE',
  product: 'I',
  transaction_type: 'BUY',
  status_message: null,
  is_amo: false,
  qty_u: 65_000_000,
  ...fields,
})
const ENTRY = order('261208000000011', {
  order_type: 'MARKET',
  status: 'complete',
  filled_qty_u: 65_000_000,
  pending_qty_u: 0,
  price_u: 0,
  trigger_price_u: 0,
  avg_price_u: 1_100_000,
  placed_at: Date.parse('2026-12-08T10:00:00+05:30'),
})
const STOP = order('261208000000012', {
  order_type: 'SL',
  transaction_type: 'SELL',
  status: 'trigger pending',
  filled_qty_u: 0,
  pending_qty_u: 65_000_000,
  price_u: 870_000,
  trigger_price_u: 880_000,
  avg_price_u: 0,
})

const book = (part: string, now: number, rows: unknown[]) => ({
  part,
  read_at: now - 4_000,
  state: 'ok',
  words: null,
  hidden: ['funds'],
  rows,
})

async function serve(page: Page, upstox = false) {
  const now = Date.now()
  const answers: Record<string, () => ReturnType<typeof json>> = {
    '/family/api/me': () => ok(ME),
    '/family/api/portfolio': () =>
      upstox
        ? ok({
            read_at: now - 4_000,
            state: 'ok',
            words: null,
            hidden: ['funds'],
            tabs: [UPSTOX],
            summary: {
              read_at: now - 4_000,
              entries: [
                {
                  tab: { id: 9, name: 'Upstox', kind: 'upstox', system: true },
                  live: null,
                  upstox: {
                    state: 'ok',
                    read_at: now - 4_000,
                    note: null,
                    holdings: [
                      holding('SYNTHA', 10, 3_400, 3_500, 3_450, 1_000),
                      holding('SYNTHB', 5, 1_400, 1_500, 1_490, 500),
                    ],
                  },
                },
              ],
            },
          })
        : ok({
            read_at: now - 4_000,
            state: 'ok',
            words: null,
            hidden: [],
            tabs: [1, 2, 3, 4].map(tab),
            summary: {
              entries: [1, 2, 3, 4].map((id) => ({
                tab: { id, name: NAMES[id - 1] },
                live: live(id * 100_000_00),
              })),
            },
          }),
    // N17.3: the member's positions and orders (a bought NIFTY call with its stop working).
    '/family/api/books/positions': () => ok(book('positions', now, [CALL])),
    '/family/api/books/orders': () =>
      ok(book('orders', now, [ENTRY, { ...STOP, placed_at: now - 60_000 }])),
    // Lane v0240-polish: the other screens' foot lines (no rows needed for them).
    '/family/api/books/trades': () => ok(book('trades', now, [])),
    '/family/api/books/holdings': () => ok(book('holdings', now, [])),
    '/family/api/market': () => ok({ feed: 'open', since: null, indices: [] }),
    // The Upstox tab's custom-tab view is empty: the page must not read it for the tab's worth.
    '/family/api/portfolio/tabs/9': () =>
      ok({ tab: UPSTOX, read_at: now - 3_000, state: 'ok', words: null, hidden: [], view: live(0) }),
    '/family/api/portfolio/tabs/1': () =>
      ok({ tab: tab(1), read_at: now - 3_000, state: 'ok', words: null, hidden: [], view: live(100_000_00) }),
  }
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
      const path = new URL(route.request().url()).pathname
      const answer = answers[path]
      if (answer) return route.fulfill(answer())
      caught.unrouted.push(path)
      return route.fulfill(json({ status: 'error', message: 'Not answered in this test.' }, 404))
    }
  )
  // The viewer socket: it opens, and the market is closed, so it says nothing.
  await page.routeWebSocket(
    (url) => url.pathname === '/family/ws',
    () => {}
  )
}

/** The Portfolio page open on its first tab; Larger text kept on the phone before it loads. */
async function open(page: Page, larger: boolean) {
  if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
  await serve(page)
  await page.goto('/family/portfolio')
  await expect(page.getByRole('tab', { name: 'Long term' })).toBeVisible()
  await expect(page.getByRole('tab', { name: /Gold and silver/ })).toBeAttached()
  if (larger) await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
}

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`Family Portfolio on the phone, ${screen.name} (M2.7)`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      hasTouch: true,
      isMobile: true,
    })

    test('a limited tab past the row keeps the page on the screen, and the bar too', async ({
      page,
    }, info) => {
      await open(page, screen.larger)
      const at = await page.evaluate(() => {
        const row = document.querySelector('[role="tablist"]') as HTMLElement
        const tabs = [...row.querySelectorAll('[role="tab"]')]
        const last = tabs[tabs.length - 1].getBoundingClientRect()
        const bar = (document.querySelector('nav[aria-label="Family"]') as HTMLElement).getBoundingClientRect()
        return {
          scroll: document.documentElement.scrollWidth,
          client: document.documentElement.clientWidth,
          rowRight: row.getBoundingClientRect().right,
          lastLeft: last.left,
          barTop: bar.top,
          barBottom: bar.bottom,
        }
      })
      // The case under test: the limited tab starts past the row's right edge.
      expect(at.lastLeft, 'the limited tab sits past the tab row').toBeGreaterThan(at.rowRight)
      // Soft, so a page that fails says both: how wide it is and where the bar went.
      expect.soft(at.scroll, 'no sideways page scroll').toBeLessThanOrEqual(at.client)
      expect.soft(at.barTop, 'the bottom bar starts on the screen').toBeGreaterThanOrEqual(0)
      expect
        .soft(at.barBottom, 'the bottom bar ends on the screen')
        .toBeLessThanOrEqual(screen.height)
      await info.attach(`family-portfolio-${screen.width}`, {
        body: await page.screenshot(),
        contentType: 'image/png',
      })
    })

    test('the shared Upstox tab is worth its holdings, never ₹0.00, and fits the phone', async ({
      page,
    }, info) => {
      if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page, true)
      const asked: string[] = []
      page.on('request', (request) => asked.push(new URL(request.url()).pathname))
      await page.goto('/family/portfolio')
      await expect(page.getByTestId('tab-value')).toContainText('42,500.00')
      await expect(page.getByTestId('shared-value')).toContainText('42,500.00')
      await expect(page.getByTestId('tab-gain')).toContainText('1,500.00')
      await expect(page.getByTestId('tab-value')).not.toContainText('₹0.00')
      await expect(page.getByRole('link', { name: /on Holdings/ })).toBeVisible()
      expect(asked, 'the empty custom-tab view is not read').not.toContain('/family/api/portfolio/tabs/9')
      const at = await page.evaluate(() => ({
        scroll: document.documentElement.scrollWidth,
        client: document.documentElement.clientWidth,
        barBottom: (document.querySelector('nav[aria-label="Family"]') as HTMLElement).getBoundingClientRect()
          .bottom,
      }))
      expect.soft(at.scroll, 'no sideways page scroll').toBeLessThanOrEqual(at.client)
      expect.soft(at.barBottom, 'the bottom bar ends on the screen').toBeLessThanOrEqual(screen.height)
      await info.attach(`family-portfolio-upstox-${screen.width}`, {
        body: await page.screenshot(),
        contentType: 'image/png',
      })
    })

    test('a position says what protects it and when it was read; nothing on it acts (N17.3)', async ({
      page,
    }, info) => {
      if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page)
      const sent: string[] = []
      page.on('request', (request) => {
        if (request.method() !== 'GET') sent.push(`${request.method()} ${new URL(request.url()).pathname}`)
      })
      await page.goto('/family/positions')
      const card = page.getByRole('button', { name: /NIFTY 25,900 CE/ })
      await expect(card.locator('[data-cover]')).toHaveText('Stop ₹88.00 for 65')
      await expect(page.getByText(/^Read at \d{2}:\d{2}:\d{2}\. It updates when an order changes\.$/)).toBeVisible()
      await expect(page.getByText(/every 45 s/)).toHaveCount(0)
      const at = await card.evaluate((button) => {
        const line = button.querySelector('[data-cover]') as HTMLElement
        const box = button.getBoundingClientRect()
        const inner = line.getBoundingClientRect()
        return {
          height: box.height,
          inside: inner.left >= box.left - 0.5 && inner.right <= box.right + 0.5,
          clipped: line.scrollWidth > line.clientWidth + 1,
          scroll: document.documentElement.scrollWidth,
          client: document.documentElement.clientWidth,
          names: [...document.querySelectorAll('button, a, [role="button"]')].map(
            (el) => (el.getAttribute('aria-label') || el.textContent || '').trim()
          ),
        }
      })
      expect.soft(at.height, 'the card is a 48 dp target').toBeGreaterThanOrEqual(48)
      expect.soft(at.inside && !at.clipped, 'the cover line is whole, inside its card').toBe(true)
      expect.soft(at.scroll, 'no sideways page scroll').toBeLessThanOrEqual(at.client)
      const acts = /^(exit|exit all|add|buy|buy more|sell|place|cancel|modify|square)/i
      expect(at.names.filter((name) => acts.test(name)), 'nothing order-capable').toEqual([])
      expect(sent, 'nothing but reads').toEqual([])
      await info.attach(`family-positions-${screen.width}`, {
        body: await page.screenshot(),
        contentType: 'image/png',
      })
    })

    // Lane v0240-polish: Orders, Trades and the dashboard (whose line is its positions read) are
    // read again after every order, as Positions is (`sudarshan/family/nudge.py`), so their foot
    // line says it in the same words. Holdings are read again only after a delivery fill and
    // every 5 minutes: theirs keeps its own words.
    test('Orders, Trades and the dashboard say when they were read as Positions does; Holdings keeps its words', async ({
      page,
    }, info) => {
      if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page)
      const line = /^Read at \d{2}:\d{2}:\d{2}\. It updates when an order changes\.$/
      for (const path of ['/family/orders', '/family/trades', '/family']) {
        await page.goto(path)
        const foot = page.getByText(line)
        await expect(foot, `${path}: the foot line`).toBeVisible()
        await expect(page.getByText(/every 45 s/), `${path}: the schedule's words`).toHaveCount(0)
        const at = await foot.evaluate((node) => ({
          whole: node.scrollWidth <= node.clientWidth + 1,
          right: node.getBoundingClientRect().right,
          scroll: document.documentElement.scrollWidth,
          client: document.documentElement.clientWidth,
        }))
        expect.soft(at.whole && at.right <= screen.width + 0.5, `${path}: the line whole`).toBe(true)
        expect.soft(at.scroll, `${path}: no sideways page scroll`).toBeLessThanOrEqual(at.client)
        await info.attach(`family-read-line${path.replaceAll('/', '-')}-${screen.width}`, {
          body: await page.screenshot(),
          contentType: 'image/png',
        })
      }
      await page.goto('/family/holdings')
      await expect(
        page.getByText(/^Holdings from \d{2}:\d{2}:\d{2} · refresh on every order and every 45 s$/)
      ).toBeVisible()
      await expect(page.getByText(line)).toHaveCount(0)
    })
  })
}
