/**
 * SUDARSHAN D24 (M3.12): Market today on a phone, 360 x 800 and 320 x 640, the smaller one with
 * Larger text too, in each state it is opened in: the evening with the day's figures out and not
 * out yet, the session, a holiday, a lapsed login, and Upstox answering with an error. Every REST
 * call is answered here and the market-data socket is a feed synthesised in the proxy's message
 * shape: nothing reaches Upstox or NSE. The cash figures of 14 to 22 December 2026 are the ones
 * Upstox shows everybody; every other figure is invented. A screenshot of each state is kept.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-market.spec.ts
 *
 * Each state asserts: the answer for FII and DII with its day in the first screenful, and NIFTY's
 * move and breadth with it; no sideways scroll, nothing cut, every target 48 dp; the parts on the
 * screen add up to the index's move; "Real-time" only while ticks come.
 */
import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, test } from '@playwright/test'
import { notHere, watchUnrouted } from './sd-routes'

const routes = watchUnrouted()
const WS_PATH = '/__sd_market'
const IST_MS = 5.5 * 3_600_000

function ist(day: string, hhmm: string): number {
  const [h, m] = hhmm.split(':').map(Number)
  return Date.parse(`${day}T00:00:00Z`) - IST_MS + (h * 60 + m) * 60_000
}

/** The index's shares: 50 real symbols, the ten heaviest with the weights of 30 Nov 2026. */
const WEIGHTS: Array<[string, number]> = [
  ['HDFCBANK', 11.09], ['ICICIBANK', 9.99], ['RELIANCE', 7.65], ['BHARTIARTL', 5.4], ['LT', 4.07],
  ['SBIN', 3.98], ['INFY', 3.46], ['AXISBANK', 3.31], ['KOTAKBANK', 3.12], ['M&M', 2.59],
]
const OTHERS =
  'ADANIENT ADANIPORTS APOLLOHOSP ASIANPAINT BAJAJ-AUTO BAJFINANCE BAJAJFINSV BEL BSE CIPLA COALINDIA DRREDDY EICHERMOT ETERNAL GRASIM HCLTECH HDFCLIFE HINDALCO HINDUNILVR INDIGO ITC JIOFIN JSWSTEEL MARUTI MAXHEALTH NESTLEIND NTPC ONGC POWERGRID SBILIFE SHRIRAMFIN SUNPHARMA TATACONSUM TATASTEEL TCS TECHM TITAN TMPV TRENT ULTRACEMCO'.split(
    ' '
  )
const NIFTY = {
  name: 'NIFTY',
  label: 'NIFTY 50',
  shares: [...WEIGHTS.map(([symbol]) => symbol), ...OTHERS],
  shares_as_of: '2026-09-30',
  weights: WEIGHTS.map(([symbol, weight]) => ({ symbol, weight })),
  weights_as_of: '2026-11-30',
  weights_from: "NSE Indices' factsheet",
}
const BANKS = {
  ...NIFTY,
  name: 'BANKNIFTY',
  label: 'NIFTY BANK',
  shares: ['HDFCBANK', 'ICICIBANK', 'SBIN', 'AXISBANK', 'KOTAKBANK'],
  weights: [{ symbol: 'HDFCBANK', weight: 19.36 }, { symbol: 'ICICIBANK', weight: 15.25 }],
}
/** The heavy shares' changes in per cent; the others alternate, two of them unchanged. */
const CHANGES: Record<string, number> = {
  HDFCBANK: 0.92, ICICIBANK: 0.61, RELIANCE: -0.74, BHARTIARTL: 1.1, LT: 0.35, SBIN: 0.8,
  INFY: -1.25, AXISBANK: 0.4, KOTAKBANK: -0.3, 'M&M': -0.55, TCS: 0, ITC: 0,
}
const LEVELS: Record<string, { ltp: number; prev: number }> = {
  NIFTY: { ltp: 25912.35, prev: 25803.9 },
  BANKNIFTY: { ltp: 58404.2, prev: 58162.4 },
}
for (const [at, symbol] of NIFTY.shares.entries()) {
  const change = CHANGES[symbol] ?? (at % 3 === 0 ? -0.4 : 0.5)
  LEVELS[symbol] = { ltp: Number((1000 * (1 + change / 100)).toFixed(2)), prev: 1000 }
}

/** FII bought and sold, DII bought and sold, in crore: Upstox's public page from 14 to 22 Dec. */
const DAYS: Array<[string, number, number, number, number]> = [
  ['2026-12-24', 9000, 9500, 8000, 7700], ['2026-12-23', 12000, 13100, 14000, 12800],
  ['2026-12-22', 11542.58, 14076.89, 15436.64, 12105.2],
  ['2026-12-21', 13769.35, 23199.02, 21493.93, 13839.29],
  ['2026-12-18', 34773.36, 30647.19, 22763.41, 22914.2],
  ['2026-12-17', 14220.8, 12748.14, 15790.01, 14439.52],
  ['2026-12-16', 15165.96, 13181.55, 16890.94, 17317.3],
  ['2026-12-15', 16772.64, 15704.44, 11557.6, 14033.55],
  ['2026-12-14', 15806.22, 14064.23, 14303.37, 13491.04], ['2026-12-11', 12000, 14000, 13000, 11500],
  ['2026-12-10', 11000, 11900, 12500, 12100], ['2026-12-09', 10000, 12500, 13500, 12000],
]

const two = (value: number) => Math.round(value * 100) / 100

function cashFigures(upto: string) {
  const held = DAYS.filter(([day]) => day <= upto)
  const [day, fb, fs, db, ds] = held[0]
  const month = held.filter(([each]) => each.startsWith(upto.slice(0, 7)))
  return {
    fii: { day, bought: fb, sold: fs, net: two(fb - fs) },
    dii: { day, bought: db, sold: ds, net: two(db - ds) },
    days: held.slice(0, 10).map(([each, a, b, c, d]) => ({ day: each, fii: two(a - b), dii: two(c - d) })),
    month: {
      month: upto.slice(0, 7),
      fii: two(month.reduce((sum, [, a, b]) => sum + a - b, 0)),
      dii: two(month.reduce((sum, [, , , c, d]) => sum + c - d, 0)),
      fii_sessions: month.length,
      dii_sessions: month.length,
    },
  }
}

const side = (name: string, long: number, short: number) => ({
  name, long, short, share: two((100 * long) / (long + short)),
})
function foFigures(upto: string) {
  const [now, before] = DAYS.filter(([day]) => day <= upto).map(([day]) => day)
  return [
    { kind: 'index_futures', day: now, now: [side('all', 32145, 194567)],
      before: { day: before, sides: [side('all', 28000, 199000)] } },
    { kind: 'index_options', day: now,
      now: [side('calls', 1512345, 1432100), side('puts', 1204410, 1398200)],
      before: { day: before, sides: [side('calls', 1500000, 1400000), side('puts', 1204410, 1398200)] } },
    { kind: 'stock_futures', day: now, now: [side('all', 4021980, 3223174)],
      before: { day: before, sides: [side('all', 4000000, 3240000)] } },
    { kind: 'stock_options', day: now, now: [side('calls', 210000, 260000), side('puts', 180000, 150000)],
      before: null },
  ]
}
const MONTHS = [
  { month: '2026-11', fii: -18234.5, dii: 32110.4 },
  { month: '2026-10', fii: 4120.1, dii: 21900.7 },
  { month: '2026-09', fii: -30500.9, dii: 41200.2 },
]

interface State {
  name: string
  clock: string
  /** The last session whose figures the server holds; null after a restart without a login. */
  held: string | null
  awaited?: string
  answer?: { state: string; words: string }
  open?: boolean
  holiday?: boolean
  lapsed?: boolean
  /** What the phone kept from an earlier visit. */
  kept?: string
  /** The phone did not see the session: every previous close is read, 51 in about 20 seconds. */
  firstVisit?: boolean
  /** The server cannot read the index's list, this many times. */
  noList?: number
}

const NO_LIST = "The list of the index's shares could not be read on the server."

const STATES: State[] = [
  {
    name: 'evening, the figures are out',
    clock: '2026-12-22T19:30:00+05:30',
    held: '2026-12-22',
    firstVisit: true,
  },
  {
    name: 'evening, not out yet',
    clock: '2026-12-23T18:20:00+05:30',
    held: '2026-12-22',
    awaited: '2026-12-23',
  },
  { name: 'session', clock: '2026-12-23T11:00:00+05:30', held: '2026-12-22', open: true },
  { name: 'holiday', clock: '2026-12-25T11:00:00+05:30', held: '2026-12-24', holiday: true },
  {
    name: 'login lapsed after a restart',
    clock: '2026-12-23T08:30:00+05:30',
    held: null,
    awaited: '2026-12-22',
    answer: {
      state: 'signin',
      words: "Today's Upstox login is needed to read newer FII and DII figures.",
    },
    lapsed: true,
    kept: '2026-12-21',
  },
  {
    name: 'Upstox answers with an error',
    clock: '2026-12-23T19:30:00+05:30',
    held: '2026-12-22',
    awaited: '2026-12-23',
    answer: {
      state: 'unavailable',
      words: 'Upstox did not send newer FII and DII figures. Try again in a minute.',
    },
  },
]

async function serve(page: Page, state: State, larger = false) {
  const day = state.clock.slice(0, 10)
  await page.clock.install({ time: new Date(state.clock) })
  const parts = (upto: string) => ({ cash: cashFigures(upto), fo: foFigures(upto), months: MONTHS })
  const session = state.holiday ? '2026-12-24' : day
  const bases = Object.entries(LEVELS).map(([symbol, { prev }]) => [
    `${symbol.endsWith('NIFTY') ? 'NSE_INDEX' : 'NSE'}:${symbol}`,
    [{ session, close: prev, from: 'session' }],
  ])
  const kept: Record<string, string> = {
    // The closes the page kept while the session ran, as it does on a phone that had it open.
    ...(state.firstVisit ? {} : { 'sudarshan-session-bases': JSON.stringify(Object.fromEntries(bases)) }),
    ...(larger ? { 'sudarshan-text': 'large' } : {}),
    ...(state.kept ? { 'sudarshan-market-flows': JSON.stringify(parts(state.kept)) } : {}),
  }
  await page.addInitScript((entries) => {
    for (const [key, value] of entries) localStorage.setItem(key, value)
  }, Object.entries(kept))
  const json = (body: unknown, status = 200) => ({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
  const trades = !state.holiday
  const nse = { pre_open: ist(day, '09:00'), open: ist(day, '09:15'), close: ist(day, '15:30'), auction_until: null }
  await routes.catchUnrouted(page)
  let noList = state.noList ?? 0
  const answers: Record<string, (url: URL, body: unknown) => ReturnType<typeof json>> = {
    '/auth/session-status': () =>
      json({
        status: 'success', authenticated: true, logged_in: true, broker: 'upstox', user: 'owner',
        api_key: 'test-key', broker_session_expired: state.lapsed === true, active_sessions: 1,
      }),
    '/auth/csrf-token': () => json({ csrf_token: 'test' }),
    '/auth/app-info': () => json({ status: 'success', data: {} }),
    '/auth/analyzer-mode': () => json({ status: 'success', data: { analyze_mode: false } }),
    '/api/broker/capabilities': () =>
      json({ status: 'success', data: { broker_type: 'equity', leverage_config: false } }),
    '/admin/api/timings': () =>
      json({
        status: 'success',
        data: [],
        market_status: trades ? [{ exchange: 'NSE', start_time: nse.open, end_time: nse.close }] : [],
      }),
    '/admin/api/holidays': () => json({ status: 'success', data: [] }),
    '/api/websocket/config': () =>
      json({ status: 'success', websocket_url: `ws://${new URL(page.url()).host}${WS_PATH}` }),
    '/api/websocket/apikey': () => json({ status: 'success', api_key: 'test-key' }),
    '/sudarshan/risk/state': () => json({ status: 'success', data: { stage: 'off' } }),
    '/sudarshan/session/today': () =>
      json({
        status: 'success',
        data: {
          day,
          trading_day: trades,
          note: trades ? null : 'Holiday',
          occasion: trades ? null : 'Christmas',
          exchanges: trades ? { NSE: nse } : {},
          expiries: [],
          stock_expiries: [],
          next_open: ist(state.holiday ? '2026-12-28' : '2026-12-24', '09:15'),
        },
      }),
    '/sudarshan/market/api/index': (url) => {
      if (noList > 0) {
        noList -= 1
        return json({ status: 'error', message: NO_LIST }, 503)
      }
      return json({ status: 'success', data: url.searchParams.get('name') === 'NIFTY' ? NIFTY : BANKS })
    },
    '/sudarshan/market/api/flows': (url) => {
      const part = url.searchParams.get('part') as 'cash' | 'fo' | 'months'
      const awaited = part === 'months' ? (state.held ? null : '2026-11') : (state.awaited ?? null)
      const said = part === 'months' && state.held ? undefined : state.answer
      return json({
        status: 'success',
        data: {
          state: said?.state ?? 'ok',
          words: said?.words ?? null,
          awaited,
          figures: state.held ? parts(state.held)[part] : null,
        },
      })
    },
    // Out of hours a quote's previous close is 0, as Upstox's is: the daily candles settle it.
    '/api/v1/multiquotes': (_url, body) =>
      json({
        status: 'success',
        results: (body as { symbols: Array<{ symbol: string; exchange: string }> }).symbols.map(
          ({ symbol, exchange }) => ({
            symbol,
            exchange,
            data: { ltp: LEVELS[symbol].ltp, prev_close: state.open ? LEVELS[symbol].prev : 0 },
          })
        ),
      }),
    '/api/v1/history': (_url, body) => {
      const { symbol } = body as { symbol: string }
      const { ltp, prev } = LEVELS[symbol]
      // The last session's own close, and the one before it that its change is measured from.
      const last = state.holiday ? '2026-12-24' : day
      const before = state.holiday ? '2026-12-23' : '2026-12-21'
      const bar = (each: string, close: number) => ({
        timestamp: ist(each, '00:00') / 1000, open: close, high: close, low: close, close, volume: 0, oi: 0,
      })
      const { end_date } = body as { end_date: string }
      return json({
        status: 'success',
        data: [bar(before, prev), bar(last, ltp)].filter((each) => each.timestamp * 1000 <= ist(end_date, '23:59')),
      })
    },
    '/sudarshan/alerts/api/state': notHere,
    // Read by the watchlist, where one test goes when it leaves the page.
    '/sudarshan/screener/api/state': notHere,
    '/sudarshan/watchlists/api/state': notHere,
    '/api/v1/positionbook': notHere,
  }
  await page.route('**/socket.io/**', (route) => route.abort())
  await page.route(
    (url) => /^\/(api|auth|sudarshan|admin)\//.test(url.pathname),
    (route) => {
      const url = new URL(route.request().url())
      const answer = answers[url.pathname]
      const sent = route.request().method() === 'POST' ? route.request().postDataJSON() : null
      return answer ? route.fulfill(answer(url, sent)) : route.fallback()
    }
  )
  const sockets = new Set<import('@playwright/test').WebSocketRoute>()
  const followed = new Set<string>()
  /** Where each price stands now, so a page that subscribes again is sent it, not the first one. */
  const stands = new Map(Object.entries(LEVELS).map(([symbol, { ltp }]) => [symbol, ltp]))
  const tick = (symbol: string, ltp = stands.get(symbol) as number, tradedAt?: number) => {
    stands.set(symbol, ltp)
    for (const socket of sockets)
      socket.send(
        JSON.stringify({
          type: 'market_data',
          symbol,
          exchange: symbol.endsWith('NIFTY') ? 'NSE_INDEX' : 'NSE',
          data: tradedAt
            ? { ltp, prev_close: ltp, last_trade_time: tradedAt }
            : { ltp, prev_close: LEVELS[symbol].prev },
        })
      )
  }
  await page.routeWebSocket(
    (url) => url.pathname === WS_PATH,
    (socket) => {
      sockets.add(socket)
      socket.onClose(() => sockets.delete(socket))
      socket.onMessage((raw) => {
        const message = JSON.parse(String(raw))
        if (message.action === 'authenticate') socket.send(JSON.stringify({ type: 'auth', status: 'success' }))
        const symbols: Array<{ symbol: string }> = message.symbols ?? []
        if (message.action === 'subscribe') {
          for (const { symbol } of symbols) followed.add(symbol)
          if (state.open) for (const { symbol } of symbols) tick(symbol)
          // Out of hours the feed sends each instrument once: its last trade, with its time, and the
          // previous close already moved on to that session's own.
          if (state.holiday) for (const { symbol } of symbols) tick(symbol, undefined, ist('2026-12-24', '15:29'))
        }
        if (message.action === 'unsubscribe') for (const { symbol } of symbols) followed.delete(symbol)
      })
    }
  )
  await page.goto('/market')
  await page.clock.resume()
  await expect(page.getByRole('heading', { level: 1, name: 'Market today' })).toBeVisible()
  await page.addStyleTag({ content: '.tsqd-parent-container { display: none !important; }' })
  return { tick, followed }
}

/** What is wrong with the page as drawn: sideways scroll, small targets, text cut or out of its card. */
async function faults(page: Page) {
  await page.evaluate(() => document.fonts.ready)
  return page.evaluate(() => {
    const found: string[] = []
    const doc = document.documentElement
    if (doc.scrollWidth > doc.clientWidth) found.push(`sideways ${doc.scrollWidth}`)
    for (const el of document.querySelectorAll<HTMLElement>('main a[href], main button')) {
      const box = el.getBoundingClientRect()
      if (box.width > 0 && (box.width < 47.5 || box.height < 47.5))
        found.push(`small: ${el.textContent} ${box.width}x${box.height}`)
    }
    for (const el of document.querySelectorAll<HTMLElement>('main section *')) {
      if (el.closest('.sr-only') || el.children.length > 0 || !el.textContent?.trim()) continue
      const box = el.getBoundingClientRect()
      const card = el.closest('section')?.getBoundingClientRect()
      if (box.width === 0 || !card) continue
      if (box.right > card.right - 8 || box.left < card.left + 8) found.push(`out: ${el.textContent}`)
      if (el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).display !== 'inline')
        found.push(`cut: ${el.textContent}`)
    }
    return found
  })
}

/** Whether an element stands above the bottom bar without scrolling. */
const inFirstScreen = (page: Page, selector: string) =>
  page.evaluate((what) => {
    const box = document.querySelector(what)?.getBoundingClientRect()
    const bar = document.querySelector('nav[aria-label]:last-of-type, .mobile-bottom-nav')
    const floor = bar ? bar.getBoundingClientRect().top : window.innerHeight
    return box !== undefined && box.bottom <= (floor > 100 ? floor : window.innerHeight)
  }, selector)

/** The points on the screen: the listed parts, the other shares, and the index's own move. */
async function points(page: Page) {
  return page.evaluate(() => {
    const number = (text: string | null | undefined) =>
      Number((text ?? '').replace('\u2212', '-').replace(/[^0-9.-]/g, ''))
    const card = document.querySelector('[aria-labelledby="sd-market-moves"]') as HTMLElement
    const parts = [...card.querySelectorAll('li')].map((li) => number(li.querySelector('.font-bold')?.textContent))
    const others = number(card.querySelector('[data-testid="others"]')?.textContent)
    const total = number(card.querySelector('[data-testid="move"]')?.textContent?.split('(')[0])
    return { parts, others, total }
  })
}

const SCREENS = [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640', width: 320, height: 640, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]

for (const screen of SCREENS) {
  test.describe(`Market today at ${screen.name}`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      deviceScaleFactor: 2,
      hasTouch: true,
      isMobile: true,
    })

    for (const state of STATES) {
      test(state.name, async ({ page }, info) => {
        if (state.firstVisit) test.slow()
        const { followed } = await serve(page, state, screen.larger)
        const cash = page.getByRole('region', { name: 'FII and DII, cash' })
        const shown = state.held ?? (state.kept as string)
        const [, fb, fs] = DAYS.find(([day]) => day === shown) as (typeof DAYS)[number]
        const net = Math.round(fb - fs)
        await expect(cash.locator('[data-who="FII"]')).toContainText(
          `${net < 0 ? '\u2212' : '+'}\u20b9${Math.abs(net).toLocaleString('en-IN')} Cr`
        )
        await expect(cash).toContainText(`${Number(shown.slice(8))} Dec`)
        expect(await inFirstScreen(page, '[data-who="DII"]')).toBe(true)
        if (state.answer) {
          await expect(cash).toContainText(state.answer.words)
          // Asked again where that can help; with no login the notice above has the way in.
          await expect(cash.getByRole('button', { name: 'Try again' })).toHaveCount(state.lapsed ? 0 : 1)
        } else if (state.awaited) await expect(cash).toContainText('is not out yet')

        const moves = page.getByRole('region', { name: 'What moves NIFTY 50' })
        if (state.lapsed) {
          await expect(moves).toHaveCount(0)
          await expect(page.getByRole('link', { name: 'Reconnect' })).toBeVisible()
        } else {
          if (state.firstVisit) {
            // The points of the heaviest are there in seconds; no count is shown before it is one.
            await expect(moves.getByTestId('others')).toBeVisible({ timeout: 15_000 })
            await expect(moves.getByTestId('reading')).toContainText('of 50 shares')
            await expect(moves.getByTestId('breadth')).toHaveCount(0)
          }
          await expect(moves.getByTestId('breadth')).toContainText('32 up', { timeout: 60_000 })
          await expect(moves.getByTestId('breadth')).not.toContainText('no figure')
          await expect(moves.getByTestId('move')).toContainText('+108.4')
          // The smallest phone with Larger text and a notice above: the index's move is in sight,
          // the count of its shares just under it.
          const last = screen.larger && state.answer ? 'move' : 'breadth'
          expect(await inFirstScreen(page, `[data-testid="${last}"]`)).toBe(true)
          const { parts, others, total } = await points(page)
          expect(parts).toHaveLength(9) // six of the ten pull up: the sixth is among the others
          expect(Math.round((parts.reduce((a, b) => a + b, 0) + others) * 10) / 10).toBe(total)
          await expect(moves).toContainText('Weights of 30 Nov 2026')
          if (!state.open)
            await expect(moves).toContainText(
              `Market closed\u00b7 ${state.holiday ? 'Thu 24 Dec' : state.clock.startsWith('2026-12-22') ? 'Tue 22 Dec' : 'Wed 23 Dec'}`
            )
          await expect(moves.locator('[data-feed]')).toHaveAttribute('data-feed', state.open ? 'live' : 'closed')
          expect(followed.size).toBe(51)
        }
        await page.screenshot({ path: info.outputPath('first.png') })
        await page.screenshot({ path: info.outputPath('page.png'), fullPage: true })
        expect(await faults(page)).toEqual([])
      })
    }
  })
}

test.describe('Market today, what a visit does', () => {
  test.use({ viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true })
  const session = STATES.find((state) => state.open) as State

  test('a tick moves the index, the part of its share and the count at once', async ({ page }) => {
    const { tick } = await serve(page, session)
    const moves = page.getByRole('region', { name: 'What moves NIFTY 50' })
    const heavy = moves.locator('li', { hasText: 'HDFCBANK' })
    await expect(heavy).toContainText('+26.3')
    await expect(moves.getByTestId('breadth')).toContainText('32 up')
    tick('HDFCBANK', 990)
    tick('NIFTY', 25850)
    await expect(heavy).toContainText('\u221228.6')
    await expect(moves.getByTestId('move')).toContainText('+46.1')
    await expect(moves.getByTestId('breadth')).toContainText('31 up')
    const { parts, others, total } = await points(page)
    expect(Math.round((parts.reduce((a, b) => a + b, 0) + others) * 10) / 10).toBe(total)
  })

  test('NIFTY BANK is one tap away, and leaving the page lets go of every share', async ({ page }) => {
    const { followed } = await serve(page, session)
    await expect.poll(() => followed.size).toBe(51)
    await page.getByRole('button', { name: 'NIFTY BANK' }).tap()
    const moves = page.getByRole('region', { name: 'What moves NIFTY BANK' })
    await expect(moves.getByTestId('move')).toContainText('+241.8')
    await expect.poll(() => followed.size).toBe(6)
    await page.getByRole('link', { name: 'Watchlist' }).first().tap()
    await expect.poll(() => followed.has('ICICIBANK')).toBe(false)
  })

  test('prices that stop are called stale and lose their colour, on the whole card', async ({ page }) => {
    await serve(page, session)
    const moves = page.getByRole('region', { name: 'What moves NIFTY 50' })
    const colour = (what: import('@playwright/test').Locator) => what.evaluate((el) => getComputedStyle(el).color)
    const part = moves.locator('li', { hasText: 'HDFCBANK' }).locator('.font-bold')
    await expect(part).toContainText('+26.3')
    const [before, grey] = [await colour(part), 'oklch(0.507 0.029 257.7)']
    expect(before).not.toBe(grey)
    await page.clock.fastForward(20_000)
    await expect(moves.locator('[data-feed]')).toHaveAttribute('data-feed', 'stale')
    for (const figure of [part, moves.getByTestId('move'), moves.getByTestId('others')])
      expect(await colour(figure)).toBe(grey)
  })

  test('a list the server cannot read is said, and Try again brings it', async ({ page }) => {
    await serve(page, { ...session, noList: 1 })
    const moves = page.getByRole('region', { name: 'What moves NIFTY 50' })
    await expect(moves.getByRole('alert')).toHaveText(NO_LIST)
    await moves.getByRole('button', { name: 'Try again' }).tap()
    await expect(moves.getByTestId('breadth')).toContainText('32 up')
  })

  test('axe finds no contrast or colour-only fault', async ({ page }) => {
    await serve(page, session)
    await expect(page.getByTestId('breadth')).toContainText('32 up')
    const found = await new AxeBuilder({ page }).include('main').analyze()
    expect(found.violations.map((each) => `${each.id}: ${each.nodes[0]?.html}`)).toEqual([])
  })
})
