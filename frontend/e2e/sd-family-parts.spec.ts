/**
 * The parts the owner switches on for one member of the family (v0.27.0), in a real browser at
 * 360 x 800, in English, Gujarati and Hinglish: each keeps the phone's width, its bottom bar on the
 * screen and its controls at 48 dp, speaks the member's language, and has nothing that could
 * send an order. Nothing reaches a server: every answer and every tick is a fixture here, and
 * every value is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-family-parts.spec.ts
 */
import {
  expect,
  type Locator,
  type Page,
  type TestInfo,
  test,
  type WebSocketRoute,
} from '@playwright/test'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')
test.use({ viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true })

type Lang = 'en' | 'gu' | 'hi'
const LANGS: Lang[] = ['en', 'gu', 'hi']
const NAMED: Record<Lang, string> = { en: 'English', gu: 'Gujarati', hi: 'Hinglish' }
const GUJARATI = /[઀-૿]/
/** What tells a line of a language from the English one: its letters, or its small words. */
const SPOKEN: Record<'gu' | 'hi', RegExp> = {
  gu: GUJARATI,
  hi: /\b(ka|ke|ki|ko|se|mein|baje|hai|hain|nahi)\b/,
}
const speaks = async (lang: Lang, words: Locator) => {
  if (lang !== 'en') await expect(words).toHaveText(SPOKEN[lang])
}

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
  shows: {
    own_list: false,
    chart: false,
    chain: [],
    scans: false,
    journal: 'none',
    goals: false,
    regime: false,
    household: false,
    ...shows,
  },
  ...over,
})

type Answer = (url: URL, body: unknown) => ReturnType<typeof json>

/** The service's fixtures for one page, and its socket: what is followed is answered with a price. */
async function serve(
  page: Page,
  me: ReturnType<typeof meOf>,
  answers: Record<string, Answer>,
  prices: Record<string, { ltp: number; close: number; oi?: number }> = {},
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
  test.describe(`in ${NAMED[lang]}`, () => {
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
      const own = page.getByRole('list', {
        name: { en: 'My list', gu: 'મારી યાદી', hi: 'Meri list' }[lang],
      })
      await expect(own.locator('[data-symbol="INFY"]')).toContainText('1,523.40')
      await expect(own.locator('[data-symbol="BAJAJFINSV"]')).toContainText('Not real-time')
      await fits(page, info, `own-list-${lang}`)
      if (lang === 'gu') await expect(page.getByTestId('family-title')).toHaveText(GUJARATI)

      const add = page.getByRole('button', {
        name: { en: 'Add a symbol', gu: 'સિમ્બોલ ઉમેરો', hi: 'Symbol add karein' }[lang],
      })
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

    test('the view-only chart: a line, candles, a finger on it, and what is not shown (M4.17)', async ({
      page,
    }, info) => {
      const step = 60
      const first = Math.floor(Date.now() / 1000 / step) * step - 150 * step
      const wave = (n: number) => 24_500 + Math.round(Math.sin(n / 9) * 60) + n / 4
      const at = Array.from({ length: 150 }, (_, n) => n)
      await serve(
        page,
        meOf(lang, { chart: true }),
        {
          '/family/api/chart': (url) => {
            const months = url.searchParams.get('span') === 'months'
            const none = { t: [], o: [], h: [], l: [], c: [] }
            return ok({
              symbol: 'NIFTY',
              exchange: 'NSE_INDEX',
              name: 'NIFTY 50',
              span: months ? 'months' : 'day',
              minutes: months ? 1440 : 1,
              candles: months
                ? none
                : {
                    t: at.map((n) => first + n * step),
                    o: at.map(wave),
                    h: at.map((n) => wave(n) + 9),
                    l: at.map((n) => wave(n) - 9),
                    c: at.map((n) => wave(n) + (n % 3) - 1),
                  },
              source: months ? 'none' : 'here',
              since: months ? null : first * 1000,
              note: 'history_off',
              at: Date.now(),
            })
          },
        },
        { NIFTY: { ltp: 24_541.35, close: 24_480 } }
      )
      await page.goto('/family/chart')
      const chart = page.getByTestId('phone-chart')
      await expect(chart).toBeVisible()
      await expect(page.getByTestId('chart-reading')).toContainText('24,541.35')
      await expect(page.getByTestId('chart-note')).toBeVisible()
      await speaks(lang, page.getByTestId('chart-note'))
      await fits(page, info, `chart-line-${lang}`)
      await page.getByRole('button', { name: lang === 'gu' ? 'કેન્ડલ' : 'Candles' }).click()
      await expect(chart.locator('[data-mark="up"], [data-mark="down"]').first()).toBeAttached()
      // a finger near the left edge reads one of the first candles
      const box = (await chart.boundingBox()) as { x: number; y: number }
      const last = await page.getByTestId('chart-reading').textContent()
      await page.touchscreen.tap(box.x + 20, box.y + 90)
      await expect(page.getByTestId('chart-reading')).not.toHaveText(last ?? '')
      await fits(page, info, `chart-candles-${lang}`)
      await page.getByRole('button', { name: { en: '6 months', gu: '6 મહિના', hi: '6 mahine' }[lang] }).click()
      await expect(chart).toHaveCount(0)
      await fits(page, info, `chart-no-history-${lang}`)
      expect(caught.writes).toEqual([])
    })

    test('a shared scan says when it was made and what it did not check (M9.27)', async ({ page }, info) => {
      const run = { at: Date.now() - 1_800_000, candle: '10:15 to 10:30', matches: 180, entered: 4, exited: 1, not_checked: 148 }
      const scan = { id: 7, name: 'Stocks breaking out of a tight 20 day range with volume', where: 'F&O stocks · 15-min', active: true, run }
      const names = ['RELIANCE', 'BAJAJHLDNG', 'M&MFIN', 'NIFTY29DEC2624500CE', 'TCS']
      await serve(
        page,
        meOf(lang, { scans: true, chart: true }),
        {
          '/family/api/scans': () => ok({ state: 'ok', scans: [scan, { ...scan, id: 8, active: false, run: null }] }),
          '/family/api/scans/7': () =>
            ok({
              state: 'ok',
              scan,
              rows: names.map((symbol, n) => ({
                rank: n + 1,
                symbol,
                exchange: symbol.endsWith('CE') ? 'NFO' : 'NSE',
                ltp: 1_234.55 * (n + 1),
                change_percent: n % 2 ? -1.25 : 2.5,
              })),
              not_checked: {
                count: 148,
                groups: [
                  { reason: 'Not checked: warming up (37 of 50 candles so far)', count: 140, symbols: ['ACC', 'BEL', 'CIPLA'] },
                  { reason: 'Not checked: no price from Upstox yet', count: 8, symbols: ['DLF'] },
                ],
              },
            }),
        },
        { RELIANCE: { ltp: 1_300.1, close: 1_280 }, TCS: { ltp: 6_200, close: 6_172.75 } }
      )
      await page.goto('/family/scans')
      await expect(page.locator('[data-scan="7"]')).toBeVisible()
      await fits(page, info, `scans-${lang}`)
      await page.locator('[data-scan="7"]').click()
      await expect(page.locator('[data-symbol="RELIANCE"]')).toContainText('1,300.10')
      await expect(page.locator('[data-symbol="RELIANCE"]')).toContainText('1,234.55')
      const unchecked = page.getByTestId('not-checked')
      await unchecked.locator('summary').click()
      await expect(unchecked).toContainText('ACC, BEL, CIPLA, ...')
      await speaks(lang, page.getByTestId('scan-facts'))
      await fits(page, info, `scan-${lang}`)
      expect(caught.writes).toEqual([])
    })

    test("the journal and a day's report, counts and money (M14.9, M16.14)", async ({ page }, info) => {
      const month = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' }).slice(0, 7).replace('-', '')
      const days = [1, 2, 3].map((n) => ({ day: Number(`${month}0${n}`), trades: 12, won: 7, net_paise: 123_45_678 }))
      const money = {
        net_paise: -12_34_567_89,
        gross_paise: 98_76_543_21,
        charges_paise: 1_23_45_678,
        charges_estimated: true,
        charges_missing: 12,
      }
      await serve(page, meOf(lang, { journal: 'money' }), {
        '/family/api/journal': (url) => {
          const day = Number(url.searchParams.get('day')) || null
          return ok({
            state: 'ok',
            period: day ? null : url.searchParams.get('period'),
            day,
            totals: { trades: 1_284, won: 760, lost: 480, flat: 44, won_percent: 61.29 },
            money,
            days: day ? days.slice(0, 1) : days,
            hidden: [],
            at: Date.now(),
          })
        },
      })
      await page.goto('/family/journal')
      await expect(page.getByTestId('journal-trades')).toHaveText('1,284')
      await expect(page.getByTestId('journal-money')).toContainText('−₹12,34,567.89')
      await speaks(lang, page.getByTestId('journal-share'))
      await fits(page, info, `journal-${lang}`)
      await page.locator(`[data-day="${days[1].day}"]`).click()
      await expect(page.locator('[data-day]')).toHaveCount(0)
      await expect(page.getByTestId('journal-trades')).toHaveText('1,284')
      await fits(page, info, `journal-day-${lang}`)
      expect(caught.writes).toEqual([])
    })

    test('the goals, with their amounts and with their figures hidden (M7.34)', async ({ page }, info) => {
      const goal = {
        id: 3,
        name: 'A house of our own near the school, with a garden',
        name_alt: 'શાળાની નજીક પોતાનું ઘર',
        target_day: 20_411_231,
        months_left: 180,
        percent: 42.2,
        on_track: false,
        value_paise: 98_76_54_321_00,
        target_paise: 1_00_00_00_000_00,
        monthly_paise: 12_34_567_00,
        problem: false,
        partial: true,
      }
      const off = { percent: null, on_track: null, value_paise: null, target_paise: null, monthly_paise: null }
      let hidden = false
      await serve(page, meOf(lang, { goals: true }), {
        '/family/api/goals': () =>
          ok({
            state: 'ok',
            goals: [goal, { ...goal, id: 4, problem: true, ...off }].map((each) => ({
              ...each,
              ...(hidden ? off : {}),
            })),
            hidden: hidden ? ['pnl'] : [],
            at: Date.now(),
          }),
      })
      await page.goto('/family/goals')
      await expect(page.getByTestId('goal-amounts')).toContainText('₹98,76,54,321')
      await speaks(lang, page.getByTestId('goal-amounts'))
      await fits(page, info, `goals-${lang}`)
      hidden = true
      await page.reload()
      await expect(page.getByTestId('goals-hidden')).toBeVisible()
      await fits(page, info, `goals-hidden-${lang}`)
      expect(caught.writes).toEqual([])
    })

    test("the household's net worth on the Portfolio page, large and small (M7.41)", async ({
      page,
    }, info) => {
      const total = { state: 'ok', day: 20261224, total_paise: 12_34_56_789_12, with_cash: false }
      await serve(page, meOf(lang, { household: true }), {
        '/family/api/market': () => ok({ feed: 'closed', since: Date.now(), indices: [] }),
        '/family/api/portfolio': () =>
          ok({
            read_at: Date.now(),
            state: 'ok',
            words: null,
            hidden: ['funds'],
            tabs: [],
            summary: { entries: [] },
          }),
        '/family/api/household': () => ok({ ...total, hidden: ['funds'], at: Date.now() }),
      })
      await page.goto('/family/portfolio')
      await expect(page.getByTestId('household-total')).toHaveText('₹12,34,56,789.12')
      await speaks(lang, page.getByTestId('household'))
      await fits(page, info, `household-${lang}`)
      await page.setViewportSize({ width: 320, height: 640 })
      await page.evaluate(() => {
        document.documentElement.style.fontSize = '20px'
      })
      const wide = await page.evaluate(() => [
        document.documentElement.scrollWidth,
        document.documentElement.clientWidth,
      ])
      expect(wide[0], 'no sideways scroll at 320 px with larger text').toBeLessThanOrEqual(wide[1])
      const box = await page.getByTestId('household-total').boundingBox()
      expect((box?.x ?? 999) + (box?.width ?? 0), 'the figure is whole').toBeLessThanOrEqual(320)
      await page.screenshot({ path: info.outputPath(`household-320-${lang}.png`) })
      expect(caught.writes).toEqual([])
    })

    test("TRINETRA's reading and the funds on the Dashboard (M13.7, M3.1)", async ({ page }, info) => {
      const quote = (symbol: string, name: string, ltp: number) => ({
        symbol,
        exchange: 'NSE_INDEX',
        name,
        ltp,
        close: ltp,
        ts: Date.now(),
        stale: false,
      })
      const book = (part: string, rows: unknown[]) =>
        ok({ part, read_at: Date.now(), state: 'ok', words: null, hidden: [], rows })
      const line = (key: string, paise: number) => ({ key, label: key, paise })
      await serve(
        page,
        meOf(lang, { regime: true }, {
          privacy: { pnl: true, qty: true, funds: true, orders: true },
          hidden: [],
        }),
        {
          '/family/api/market': () =>
            ok({
              feed: 'realtime',
              since: Date.now(),
              indices: [quote('NIFTY', 'NIFTY 50', 24_512.35), quote('BANKNIFTY', 'NIFTY BANK', 57_010.2)],
            }),
          '/family/api/books/positions': () => book('positions', []),
          '/family/api/books/funds': () =>
            book('funds', [
              {
                available_paise: 1_23_45_678_90,
                groups: [
                  { key: 'cash_available_to_trade', label: 'Cash', total_paise: 98_76_543_21, lines: [line('margin_used.total', 45_67_890_12)] },
                  { key: 'pledge_available_to_trade', label: 'Pledge', total_paise: 24_69_135_69, lines: [] },
                ],
              },
            ]),
          '/family/api/regime': () =>
            ok({
              state: 'ok',
              fresh: 'stale',
              read_at: Date.now() - 3_600_000,
              rows: ['NIFTY', 'BANKNIFTY'].map((instrument) => ({
                instrument,
                label: 'Range with a downward lean, volatile',
                bias: 'bear',
                quality: 'degraded',
                since: Date.now() - 86_400_000,
                as_of: Date.now() - 3_600_000,
              })),
            }),
        },
        { NIFTY: { ltp: 24_512.35, close: 24_480 }, BANKNIFTY: { ltp: 57_010.2, close: 56_900 } }
      )
      await page.goto('/family/')
      await expect(page.locator('[data-regime="BANKNIFTY"]')).toBeVisible()
      await expect(page.getByTestId('funds-free')).toHaveText('₹1,23,45,678.90')
      await speaks(lang, page.getByTestId('regime'))
      await speaks(lang, page.getByTestId('funds'))
      await fits(page, info, `dashboard-parts-${lang}`)
      expect(caught.writes).toEqual([])
    })

    test('the read-only option chain fits the phone and ticks (M11.12)', async ({ page }, info) => {
      const leg = (strike: number, side: 'CE' | 'PE') => ({
        symbol: `BANKNIFTY29DEC26${strike}${side}`,
        ltp: 1_234.55,
        close: 1_100,
        oi: 1_234_500,
        before: 1_100_000,
      })
      const strikes = Array.from({ length: 15 }, (_, n) => 57_000 + (n - 7) * 100)
      await serve(
        page,
        meOf(lang, { chain: ['NIFTY', 'BANKNIFTY', 'SENSEX'] }),
        {
          '/family/api/chain': () =>
            ok({
              index: 'BANKNIFTY',
              name: 'NIFTY BANK',
              exchange: 'NFO',
              spot: { symbol: 'BANKNIFTY', exchange: 'NSE_INDEX', name: 'NIFTY BANK' },
              spot_price: 57_020,
              lot_size: 30,
              expiries: ['2026-12-29', '2027-01-26', '2027-02-23'].map((date) => ({ date, stops_at: 1 })),
              expiry: '2026-12-29',
              rows: strikes.map((strike) => ({ strike, call: leg(strike, 'CE'), put: leg(strike, 'PE') })),
              listed: 120,
              base: 'seen',
              since: Date.now() - 3_600_000,
              note: null,
              at: Date.now(),
            }),
        },
        {
          BANKNIFTY: { ltp: 57_010.2, close: 56_900 },
          BANKNIFTY29DEC2657000CE: { ltp: 1_310.25, close: 1_100, oi: 2_469_000 },
        }
      )
      await page.goto('/family/chain')
      const row = page.locator('[data-strike="57000"]')
      await expect(row).toContainText('1,310.25')
      await expect(row).toHaveAttribute('data-nearest', 'true')
      // 1.00 as read; the call's open interest doubled on the feed: 15 puts to 16 calls
      await expect(page.getByTestId('chain-pcr')).toContainText('PCR 0.94')
      await fits(page, info, `chain-${lang}`)
      const heights = await page
        .locator('tbody tr')
        .evaluateAll((rows) => rows.map((each) => each.getBoundingClientRect().height))
      expect(Math.min(...heights), 'a row is as tall as a finger').toBeGreaterThanOrEqual(47.5)
      const cut = () =>
        page
          .locator('td, th')
          .evaluateAll((cells) => cells.filter((cell) => cell.scrollWidth > cell.clientWidth + 1).length)
      expect(await cut(), 'no figure is cut in its cell').toBe(0)
      // the smallest phone with Larger text: no price runs into the strike beside it
      await page.evaluate(() => localStorage.setItem('sudarshan-text', 'large'))
      await page.setViewportSize({ width: 320, height: 640 })
      await page.reload()
      await expect(row).toContainText('1,310.25')
      expect(await cut(), 'nor at 320 px with Larger text').toBe(0)
      await info.attach(`chain-320-${lang}`, { body: await page.screenshot(), contentType: 'image/png' })
      expect(caught.writes).toEqual([])
    })
  })
}
