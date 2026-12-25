/**
 * M8.3 GA6.2: the figures beside each price on the watchlist, on a phone upright (360 x 800) and on
 * its side (800 x 360), with normal and Larger text, in a real browser. Every REST call is answered
 * here and the market-data socket plays ticks in the proxy's message shape: nothing reaches Upstox,
 * NSE or Telegram, and no order is sent anywhere. Every name and figure is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-watchlist-figures.spec.ts
 *
 * Each screen asserts: no sideways scroll; every figure drawn is whole (its own width holds its
 * text and it sits inside its row and its block), never cut; every name whole beside its figures
 * (v0.17.0 review M1: a BANKNIFTY strike read "BANKNIFTY 5850..." upright), a figure column being
 * left out first; how many a row draws (upright, two where the whole name and the price leave room
 * for them, with either text size, an option's longer name leaving fewer and the line under the
 * tabs then saying "up to"; on its side, six); the rows stream in Quote mode only while a
 * figure they draw needs it; and a tick moves the figures it carries. The View sheet's chooser is
 * used on the phone upright: picks saved one by one with their figures, the seventh refused in its
 * words, every row at least 48 x 48 CSS px.
 *
 * M8.2 TD1: a list holding a contract that expired on 3 Nov 2026 (the server's master no longer
 * lists it) shows "Expired on 3 Nov 2026" in its row, never asks a quote for it or follows it on the
 * socket, never raises the refresh notice, and its sheet asks before it removes the row.
 *
 * M8.2 (v0.18.0): a plain row, with no figure beside it, on a 320 x 640 phone with Larger text keeps
 * every name whole, wrapping between its parts ("BANKNIFTY 58500" over "PE"), never cut.
 */
import { expect, type Page, test, type WebSocketRoute } from '@playwright/test'
import { ticketCuts } from './sd-ticket'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

const WS_PATH = '/__sd_market'
const IST_MS = 5.5 * 3_600_000
const DAY = '2026-11-23'
const NOW = Date.parse(`${DAY}T11:20:00+05:30`)
const SIX = ['high', 'low', 'open', 'prev', 'volume', 'oi']

/** Epoch ms of an IST wall time on DAY. */
const ist = (hhmm: string) => {
  const [h, m] = hhmm.split(':').map(Number)
  return Date.parse(`${DAY}T00:00:00Z`) - IST_MS + (h * 60 + m) * 60_000
}

/** The rows of the list, each with a made-up quote. */
const ROWS = [
  { symbol: 'INFY', exchange: 'NSE', ltp: 1552.4, prev: 1540.1, high: 1561.9, low: 1536.25, open: 1541, volume: 4_812_330, oi: 0 },
  { symbol: 'TCS', exchange: 'NSE', ltp: 3412.75, prev: 3398.2, high: 3430, low: 3390.5, open: 3401, volume: 1_204_118, oi: 0 },
  { symbol: 'HDFCBANK', exchange: 'NSE', ltp: 1718.3, prev: 1725.65, high: 1729.9, low: 1711.05, open: 1724, volume: 9_650_201, oi: 0 },
  { symbol: 'NIFTY 50', exchange: 'NSE_INDEX', ltp: 25912.35, prev: 25803.9, high: 25950.1, low: 25790.45, open: 25810, volume: 0, oi: 0 },
  { symbol: 'NIFTY24NOV2625900CE', exchange: 'NFO', ltp: 133.5, prev: 120.4, high: 151.2, low: 101.75, open: 118, volume: 81_23_450, oi: 1_23_45_600 },
  // Review M1: an index option whose name is longer than a 7rem floor, priced in four digits.
  { symbol: 'BANKNIFTY30DEC2658500PE', exchange: 'NFO', ltp: 1048.25, prev: 1002.6, high: 1112.4, low: 962.15, open: 1006, volume: 8_14_220, oi: 19_87_300 },
]
/**
 * The server round's L3: a resting sell stop on INFY whose trigger the last price (1,552.40) is
 * already below, for its Repeat ticket's passed-trigger line. Made up, as every figure here.
 */
const STOP_ORDER = {
  symbol: 'INFY',
  exchange: 'NSE',
  action: 'SELL',
  quantity: 10,
  price: 1555,
  trigger_price: 1560,
  pricetype: 'SL',
  product: 'CNC',
  orderid: '261123000000041',
  order_status: 'trigger pending',
  timestamp: '2026-11-23 10:05:00',
}

/** M1: the row whose name may leave no room for a figure column upright. */
const LONG = 'BANKNIFTY 58500 PE'

/** TD1: expired on 3 Nov 2026; the server's master no longer lists it. */
const EXPIRED = { symbol: 'NIFTY03NOV2622700PE', exchange: 'NFO', ltp: 0, prev: 0, high: 0, low: 0, open: 0, volume: 0, oi: 0 }

interface Fixture {
  cols: string[]
  /** TD1: the list also holds the expired contract. */
  expired?: boolean
  /** v0.18.0 V3: the app in Live mode; otherwise Analyze. */
  live?: boolean
  /** v0.18.0: Watchlists v2 switched off (the owner's setting): plain rows, no view read. */
  v2off?: boolean
  /** Readiness B1: five more own lists, and the built-in NIFTY 50 pinned as the seventh favourite. */
  pinned?: boolean
  /** Readiness L1: the list also has a row that follows NIFTY's ATM call (F11). */
  follow?: boolean
  /** N16.1: the price socket is refused at every try, so no first connect ever comes. */
  down?: boolean
  /** N16.2: today's Upstox login has lapsed (the server's session check says so). */
  lapsed?: boolean
  /** v0.26.0: 19:10, the market shut: the quotes carry no previous close, as Upstox's do then. */
  evening?: boolean
}

/** Readiness L1: the follow row's rule, and the contract the server resolves it to. */
const FOLLOW_RULE = {
  id: 1,
  kind: 'atm_option',
  section_id: null,
  position: 1,
  underlying: 'NIFTY',
  underlying_exchange: 'NSE_INDEX',
  expiry_rule: 'nearest',
  expiry_on: null,
  strike_rule: 'atm',
  offset: 0,
  strike: null,
  opt_right: 'CE',
}
const FOLLOW_CONTRACT = {
  exchange: 'NFO',
  symbol: 'NIFTY24NOV2625900CE',
  key: 'NFO:NIFTY24NOV2625900CE',
  name: 'NIFTY',
  lot: 65,
  tick: 0.05,
  expiry: '2026-11-24',
  isin: null,
}

/** B1: the other own lists, named so that seven tabs overflow the strip on a phone. */
const MORE_LISTS = ['Swing trades', 'Banks and NBFCs', 'Pharma', 'Positional', 'Expiry day']

const caught = {
  outside: [] as string[],
  unrouted: [] as string[],
  prefs: [] as unknown[],
  asked: [] as string[],
  history: [] as string[],
}
test.beforeEach(() => {
  caught.outside = []
  caught.unrouted = []
  caught.prefs = []
  caught.asked = []
  caught.history = []
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
})

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})

async function serve(page: Page, fixture: Fixture) {
  const rows = fixture.expired ? [...ROWS, EXPIRED] : ROWS
  await page.clock.install({ time: fixture.evening ? ist('19:10') : NOW })
  const pref = { sort: 'list', descending: false, basis: 'close', held: false, cols: fixture.cols }
  const timings = ['NSE', 'BSE', 'NFO', 'BFO', 'MCX', 'CDS'].map((exchange) => ({
    exchange,
    start_time: ist('09:15'),
    end_time: ist('15:30'),
  }))
  const contract = (row: (typeof ROWS)[number]) => ({
    exchange: row.exchange,
    symbol: row.symbol,
    key: `${row.exchange}:${row.symbol}`,
    name: row.symbol,
    lot: null,
    tick: 0.05,
    expiry: null,
    isin: null,
  })
  const view = () => ({
    ref: 'list:1',
    kind: 'list',
    name: 'Core',
    version: '3',
    locked: false,
    as_of: null,
    lines: [],
    total: rows.length,
    missing: [],
    sections: [],
    rows: rows.map((row, index) => ({
      item: index + 1,
      contract: contract(row),
      section_id: null,
      flag: null,
      has_note: false,
      expired: row === EXPIRED,
      metric: null,
    })),
    follow: fixture.follow ? [FOLLOW_RULE] : [],
    pref,
  })
  const ok = (data: unknown) => json({ status: 'ok', data })
  const answers: Record<string, (body: unknown) => ReturnType<typeof json>> = {
    '/auth/session-status': () =>
      json({
        status: 'success',
        authenticated: true,
        logged_in: true,
        broker: 'upstox',
        user: 'owner',
        api_key: 'test-key',
        broker_session_expired: fixture.lapsed === true,
        active_sessions: 1,
      }),
    '/auth/csrf-token': () => json({ csrf_token: 'test' }),
    '/auth/app-info': () => json({ status: 'success', data: {} }),
    '/auth/analyzer-mode': () =>
      json({ status: 'success', data: { analyze_mode: !fixture.live } }),
    '/api/broker/capabilities': () =>
      json({ status: 'success', data: { broker_type: 'equity', leverage_config: false } }),
    '/admin/api/timings': () => json({ status: 'success', data: [], market_status: timings }),
    '/admin/api/holidays': () => json({ status: 'success', data: [] }),
    '/api/websocket/config': () =>
      json({ status: 'success', websocket_url: `ws://${new URL(page.url()).host}${WS_PATH}` }),
    '/api/websocket/apikey': () => json({ status: 'success', api_key: 'test-key' }),
    '/sudarshan/risk/state': () => json({ status: 'success', data: { stage: 'off' } }),
    '/watchlist/api/lists': () =>
      json({
        status: 'success',
        data: [
          {
            id: 1,
            name: 'Core',
            position: 0,
            items: rows.map((row, index) => ({
              id: index + 1,
              symbol: row.symbol,
              exchange: row.exchange,
              position: index,
            })),
          },
          ...(fixture.pinned
            ? MORE_LISTS.map((name, index) => ({ id: index + 2, name, position: index + 1, items: [] }))
            : []),
        ],
      }),
    '/sudarshan/watchlists/api/state': () =>
      ok({
        enabled: !fixture.v2off,
        versions: { lists: 'a:1', favourites: 1, flags: 1 },
        flag_names: [],
        favourites: [
          { slot: 1, ref: 'list:1', kind: 'list', name: 'Core', count: rows.length },
          // B1: six own lists, then the built-in NIFTY 50 as the seventh.
          ...(fixture.pinned
            ? [
                ...MORE_LISTS.map((name, index) => ({
                  slot: index + 2,
                  ref: `list:${index + 2}`,
                  kind: 'list',
                  name,
                  count: 0,
                })),
                { slot: 7, ref: 'preset:nifty50', kind: 'preset', name: 'NIFTY 50', count: 50 },
              ]
            : []),
        ],
      }),
    '/sudarshan/watchlists/api/view': () => ok(view()),
    // Readiness L1: the follow row stands on NIFTY's 25,900 call.
    '/sudarshan/watchlists/api/resolve': () =>
      ok({
        rows: [
          {
            id: 1,
            state: 'ok',
            ce: FOLLOW_CONTRACT,
            pe: null,
            future: null,
            strike: 25900,
            band: { low: 25875, high: 25925 },
            valid_until: null,
            price: 25912.35,
            price_at: ist('11:19'),
            words: 'Now: NIFTY 25,900 CE, 24 Nov 2026 (NIFTY at 25,912.35)',
            rolled: false,
          },
        ],
      }),
    // TD1: the expired contract's sheet shows its flag and note.
    '/sudarshan/watchlists/api/symbol': () =>
      ok({
        key: `NFO:${EXPIRED.symbol}`,
        flag: null,
        flag_name: null,
        note: null,
        note_at: null,
        expired: true,
        version: null,
        lists: [{ ref: 'list:1', name: 'Core' }],
      }),
    '/sudarshan/watchlists/api/prefs/list%3A1': (body) => {
      caught.prefs.push(body)
      Object.assign(pref, body as object)
      return ok({ version: null, id: null, words: null })
    },
    '/api/v1/orderbook': () =>
      json({ status: 'success', data: { orders: [STOP_ORDER], statistics: {} } }),
    // M20.2 L5: what the order ticket reads of an instrument: its lot and tick, its book's top level.
    '/api/v1/symbol': (body) => {
      const { symbol, exchange } = body as { symbol: string; exchange: string }
      const lot = exchange === 'NFO' ? (symbol.startsWith('BANKNIFTY') ? 30 : 65) : 1
      return json({ status: 'success', data: { symbol, exchange, name: symbol, lotsize: lot, tick_size: 0.05 } })
    },
    '/api/v1/depth': (body) => {
      const row = ROWS.find((each) => each.symbol === (body as { symbol: string }).symbol) ?? ROWS[0]
      return json({
        status: 'success',
        data: {
          ltp: row.ltp,
          prev_close: row.prev,
          bids: [{ price: row.ltp - 0.05, quantity: 12_480 }],
          asks: [{ price: row.ltp + 0.05, quantity: 9_315 }],
        },
      })
    },
    '/api/v1/quotes': (body) => {
      const row = ROWS.find((each) => each.symbol === (body as { symbol: string }).symbol) ?? ROWS[0]
      return json({ status: 'success', data: { ltp: row.ltp, prev_close: row.prev, bid: row.ltp - 0.05, ask: row.ltp + 0.05 } })
    },
    // v0.26.0: the daily candles to Friday 20 Nov, whose close a Monday's change is measured from.
    '/api/v1/history': (body) => {
      const { symbol, interval, end_date } = body as Record<string, string>
      caught.history.push(`${symbol}:${interval}:${end_date}`)
      const close = ROWS.find((each) => each.symbol === symbol)?.prev ?? 0
      const at = Date.parse('2026-11-20T00:00:00+05:30') / 1000
      const row = { timestamp: at, open: close, high: close, low: close, close, volume: 1, oi: 1 }
      return json({ status: 'success', data: interval === 'D' && fixture.evening ? [row] : [] })
    },
    // As the server answers: an error entry for a symbol its master lacks, 400 naming them when it
    // lists none of the call (TD1).
    '/api/v1/multiquotes': (body) => {
      const symbols = (body as { symbols: Array<{ symbol: string; exchange: string }> }).symbols
      caught.asked.push(...symbols.map((each) => each.symbol))
      const listed = ROWS.filter((row) => symbols.some((each) => each.symbol === row.symbol))
      if (listed.length === 0)
        return json({ status: 'error', message: 'Not listed.', invalid_symbols: symbols }, 400)
      return json({
        status: 'success',
        results: listed.map((row) => ({
          symbol: row.symbol,
          exchange: row.exchange,
          data: {
            ltp: row.ltp,
            prev_close: fixture.evening ? 0 : row.prev,
            open: row.open,
            high: row.high,
            low: row.low,
            volume: row.volume,
            oi: row.oi,
            bid: 0,
            ask: 0,
          },
        })),
      })
    },
  }
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => {
      caught.outside.push(route.request().url())
      return route.abort()
    }
  )
  await page.route(
    (url) => /^\/(api|auth|sudarshan|admin|watchlist|search|socket\.io)\//.test(url.pathname),
    (route) => {
      const url = new URL(route.request().url())
      if (url.pathname.startsWith('/socket.io/')) return route.abort()
      const answer = answers[url.pathname]
      if (answer) return route.fulfill(answer(route.request().postDataJSON()))
      caught.unrouted.push(url.pathname)
      return route.fulfill(json({ status: 'error', message: 'Not answered in this test.' }, 404))
    }
  )
  const open = new Set<WebSocketRoute>()
  const subscribed = new Map<string, string>()
  /** D2: every subscribe and release of a book, in order: the levels asked for, 0 for a release. */
  const books: number[] = []
  /** D2: what the proxy answers a sheet that asks for 30 levels. */
  const grant = { levels: 30 }
  const send = (symbol: string, exchange: string, data: Record<string, unknown>) => {
    for (const socket of open)
      socket.send(JSON.stringify({ type: 'market_data', symbol, exchange, data }))
  }
  await page.routeWebSocket(
    (url) => url.pathname === WS_PATH,
    (socket) => {
      if (fixture.down) {
        socket.close({ code: 1011, reason: 'feed down' })
        return
      }
      open.add(socket)
      socket.onClose(() => open.delete(socket))
      socket.onMessage((raw) => {
        const message = JSON.parse(String(raw))
        if (message.action === 'authenticate')
          socket.send(JSON.stringify({ type: 'auth', status: 'success' }))
        if (message.mode === 'Depth')
          books.push(message.action === 'subscribe' ? (message.depth ?? 5) : 0)
        if (message.action === 'subscribe') {
          for (const each of message.symbols ?? [message])
            subscribed.set(`${each.exchange}:${each.symbol}`, String(message.mode))
          const levels = message.depth === 30 ? grant.levels : 5
          const subscriptions = (message.symbols ?? [message]).map(
            (each: { symbol: string; exchange: string }) => ({ ...each, status: 'success', mode: message.mode, depth: levels })
          )
          socket.send(JSON.stringify({ type: 'subscribe', status: 'success', subscriptions }))
        }
        if (message.action === 'unsubscribe')
          for (const each of message.symbols ?? [message])
            subscribed.delete(`${each.exchange}:${each.symbol}`)
      })
    }
  )
  await page.goto('/watchlist')
  await page.clock.resume()
  await expect(page.getByRole('button', { name: /^INFY/ })).toBeVisible()
  return { send, subscribed, books, grant }
}

/** Sideways scroll, and every figure as it is drawn: whole, inside its row, and how many show. */
async function figureChecks(page: Page) {
  return page.evaluate(() => {
    const doc = document.documentElement
    const rows = [...document.querySelectorAll<HTMLElement>('[data-figures]')].map((block) => {
      const box = block.getBoundingClientRect()
      const button = block.closest('button') as HTMLElement
      const outer = button.getBoundingClientRect()
      const cells = [...block.querySelectorAll<HTMLElement>('[data-figure]')]
      const shown = cells.filter((cell) => {
        const at = cell.getBoundingClientRect()
        return at.bottom <= box.bottom + 0.5 && at.top >= box.top - 0.5
      })
      const cut = shown
        .filter((cell) => {
          const at = cell.getBoundingClientRect()
          return (
            cell.scrollWidth > cell.clientWidth ||
            at.left < box.left - 0.5 ||
            at.right > box.right + 0.5 ||
            at.right > outer.right + 0.5
          )
        })
        .map((cell) => cell.dataset.figure)
      // M1: the name, as wide as its words, beside the figures.
      const title = button.querySelector<HTMLElement>('span[title]')
      return {
        name: (title?.textContent ?? button.textContent ?? '').trim(),
        nameCut: !title || title.scrollWidth > title.clientWidth,
        shown: shown.map((cell) => cell.dataset.figure),
        cut,
        sizes: {
          row: Math.round(outer.width),
          block: Math.round(box.width),
          price: Math.round((block.nextElementSibling as HTMLElement).getBoundingClientRect().width),
          name: Math.round((block.previousElementSibling as HTMLElement).getBoundingClientRect().width),
        },
      }
    })
    return { sideways: doc.scrollWidth > doc.clientWidth, rows }
  })
}

for (const screen of [
  { label: 'upright', viewport: { width: 360, height: 800 }, shown: { normal: 2, large: 2 } },
  { label: 'on its side', viewport: { width: 800, height: 360 }, shown: { normal: 6, large: 6 } },
]) {
  for (const text of ['normal', 'large'] as const) {
    test.describe(`the figures ${screen.label}, ${text} text`, () => {
      test.use({ viewport: screen.viewport, hasTouch: true, isMobile: true })

      test('are drawn whole, as many as the width holds, and move with the ticks', async ({
        page,
      }, info) => {
        if (text === 'large')
          await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
        const feed = await serve(page, { cols: SIX })
        const shown = screen.shown[text]
        await expect(page.locator('[data-figures]').first()).toBeAttached()
        const checks = await figureChecks(page)
        info.annotations.push({ type: 'sizes', description: JSON.stringify(checks.rows) })
        expect(checks.sideways, 'sideways scroll').toBe(false)
        expect(checks.rows).toHaveLength(ROWS.length)
        for (const row of checks.rows) {
          expect(row.cut, `${row.name}: a figure cut`).toEqual([])
          expect(row.nameCut, `${row.name}: the name is cut`).toBe(false)
          if (/ (CE|PE)$/.test(row.name)) {
            // M1: an option's longer name: as many columns as the whole name leaves room for.
            expect(row.shown.length % 2, `${row.name}: a column split`).toBe(0)
            expect(row.shown, `${row.name}: figures shown`).toEqual(SIX.slice(0, row.shown.length))
            expect(row.shown.length).toBeLessThanOrEqual(shown)
          } else expect(row.shown, `${row.name}: figures shown`).toEqual(SIX.slice(0, shown))
        }
        const uneven = checks.rows.some((row) => row.shown.length < shown)
        // Upright, BANKNIFTY's whole name and its price leave no room for a column (measured).
        if (screen.label === 'upright')
          expect(checks.rows.find((row) => row.name === LONG)?.shown).toEqual([])
        await expect(page.locator('main')).not.toContainText(/Real-time/)
        // The rows stream in Quote mode while a figure they draw needs it (T1).
        await expect
          .poll(() => [...feed.subscribed.values()].filter((mode) => mode === 'Quote').length)
          .toBe(ROWS.length)
        // A tick moves the figures it carries.
        feed.send('INFY', 'NSE', { ltp: 1563.5, high: 1563.5, low: 1536.25, volume: 4_900_000 })
        await expect(
          page.getByRole('button', { name: /^INFY/ }).locator('[data-figure="high"]')
        ).toContainText('1,563.50')
        if (shown < SIX.length)
          await expect(
            page.getByText(
              `Figures: ${uneven ? 'up to ' : ''}2 of 6 shown here; turn the phone on its side for the rest.`
            )
          ).toBeVisible()
        await page.screenshot({
          path: info.outputPath(`watchlist-figures-${screen.viewport.width}-${text}.png`),
        })
      })
    })
  }
}

/**
 * v0.18.0: a plain row (no figures beside it) on a 320 x 640 phone with Larger text, with
 * Watchlists v2 off (the owner's setting) and on with no figure chosen. Every name is whole: where
 * it does not fit beside the price it wraps between its parts (BANKNIFTY's strike and side under
 * its name), never inside one; every price is whole beside it; nothing scrolls sideways. Before,
 * "BANKNIFTY 58500 PE" was cut.
 */
async function plainRowChecks(page: Page) {
  return page.evaluate(() => {
    const doc = document.documentElement
    const tops = (range: Range) => new Set([...range.getClientRects()].map((at) => Math.round(at.top)))
    const rows = [...document.querySelectorAll<HTMLElement>('li > button[aria-haspopup="dialog"]')].map(
      (button) => {
        const title = button.querySelector<HTMLElement>('span[title]') as HTMLElement
        const text = title.firstChild as Text
        const whole = document.createRange()
        whole.selectNodeContents(title)
        // A part broken across two lines: the parts are the name's words.
        const split: string[] = []
        let from = 0
        for (const word of (title.textContent ?? '').split(' ')) {
          const range = document.createRange()
          range.setStart(text, from)
          range.setEnd(text, from + word.length)
          if (tops(range).size > 1) split.push(word)
          from += word.length + 1
        }
        const price = button.lastElementChild as HTMLElement
        const at = { row: button.getBoundingClientRect(), name: title.getBoundingClientRect(), price: price.getBoundingClientRect() }
        return {
          name: title.textContent ?? '',
          cut: title.scrollWidth > title.clientWidth,
          split,
          lines: tops(whole).size,
          crowded: at.name.right > at.price.left + 0.5,
          priceCut: price.scrollWidth > price.clientWidth || at.price.right > at.row.right + 0.5,
          sizes: { row: Math.round(at.row.width), name: Math.round(at.name.width), price: Math.round(at.price.width) },
        }
      }
    )
    return { sideways: doc.scrollWidth > doc.clientWidth, rows }
  })
}

for (const v2off of [true, false]) {
  test.describe(`a plain row at 320 x 640 with Larger text, Watchlists v2 ${v2off ? 'off' : 'on'}`, () => {
    test.use({ viewport: { width: 320, height: 640 }, hasTouch: true, isMobile: true })

    test('shows every name whole, wrapping only between its parts, beside a whole price', async ({
      page,
    }, info) => {
      await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page, { cols: [], v2off })
      await expect(page.getByRole('button', { name: new RegExp(`^${LONG}`) })).toBeVisible()
      await expect(page.locator('[data-figures]')).toHaveCount(0)
      const checks = await plainRowChecks(page)
      info.annotations.push({ type: 'sizes', description: JSON.stringify(checks.rows) })
      expect(checks.sideways, 'sideways scroll').toBe(false)
      expect(checks.rows.map((row) => row.name)).toContain(LONG)
      for (const row of checks.rows) {
        expect(row.cut, `${row.name}: the name is cut`).toBe(false)
        expect(row.split, `${row.name}: a part broken across lines`).toEqual([])
        expect(row.crowded, `${row.name}: the name runs into the price`).toBe(false)
        expect(row.priceCut, `${row.name}: the price is cut`).toBe(false)
      }
      await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
      await page.screenshot({
        path: info.outputPath(`watchlist-plain-320-large-v2-${v2off ? 'off' : 'on'}.png`),
      })
    })
  })
}

/**
 * N16.1 and N16.2 on the list (v2 off, as the owner runs it), at 360 x 800 and at 320 x 640 with
 * Larger text: a price socket refused from the start says "Connecting" for 10 s only, then "Not
 * connected to prices" with the time the figures were read, and never Real-time; with no Upstox
 * login today the notice says the list has no prices and carries Reconnect, 48 dp, to the broker
 * page. Whole on the screen, nothing sideways.
 */
for (const viewport of [
  { width: 360, height: 800 },
  { width: 320, height: 640 },
]) {
  const large = viewport.width === 320
  test.describe(`the list's states at ${viewport.width} x ${viewport.height}${large ? ', Larger text' : ''} (N16.1, N16.2)`, () => {
    test.use({ viewport, hasTouch: true, isMobile: true })

    test('a socket that never connects: Connecting, then not connected with the read time', async ({ page }, info) => {
      if (large) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page, { cols: [], v2off: true, down: true })
      // The price line in the page (the order-updates line above it has its own words).
      await expect(page.locator('main [data-feed]').first()).toHaveText('Connecting')
      await page.clock.fastForward(11_000)
      const line = page.locator('main [data-feed="not-connected"]').first()
      await expect(line).toHaveText(/^Not connected to prices · figures read 11:20:\d\d$/)
      await expect(page.locator('[data-feed="live"]')).toHaveCount(0)
      const box = await line.boundingBox()
      expect(box && box.x >= 0 && box.x + box.width <= viewport.width + 0.5, 'the line on screen').toBe(true)
      expect(await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth), 'sideways scroll').toBe(false)
      await page.screenshot({ path: info.outputPath(`watchlist-not-connected-${viewport.width}.png`) })
    })

    test('no Upstox login today: says the list has no prices, and reconnects from here', async ({ page }, info) => {
      if (large) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page, { cols: [], v2off: true, lapsed: true })
      const notice = page.locator('[data-access="upstox-logged-out"]')
      await expect(notice).toContainText('Upstox is not logged in today, so your watchlist has no prices.')
      const reconnect = notice.getByRole('link', { name: 'Reconnect' })
      await expect(reconnect).toHaveAttribute('href', '/broker')
      const box = await reconnect.boundingBox()
      expect(box?.width, 'Reconnect width').toBeGreaterThanOrEqual(47.5)
      expect(box?.height, 'Reconnect height').toBeGreaterThanOrEqual(47.5)
      expect(box && box.x + box.width <= viewport.width + 0.5, 'Reconnect on screen').toBe(true)
      expect(await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth), 'sideways scroll').toBe(false)
      await page.screenshot({ path: info.outputPath(`watchlist-lapsed-${viewport.width}.png`) })
    })
  })
}

test.describe('choosing the figures, upright', () => {
  test.use({ viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true })

  test('saves each pick with its figures, refuses a seventh, and every row is 48 dp', async ({
    page,
  }, info) => {
    await serve(page, { cols: ['high', 'low', 'open', 'prev', 'volume'] })
    await page.getByRole('button', { name: 'List options' }).tap()
    await page.waitForTimeout(700) // the menu's 500 ms guard against a double tap
    await page.getByRole('menuitem', { name: 'View', exact: true }).tap()
    const sheet = page.getByRole('dialog', { name: 'View' })
    await expect(sheet.getByText(/^Pick up to six\./)).toBeVisible()
    await page.waitForTimeout(700) // the sheet's fade and its guard
    const boxes = sheet.getByRole('checkbox')
    await expect(boxes).toHaveCount(11) // N4.3: OI change and the 52-week high and low joined the eight
    for (const box of await boxes.all()) {
      const size = await box.boundingBox()
      expect(size && size.height >= 47.5 && size.width >= 47.5, 'a row under 48 x 48').toBe(true)
    }
    await sheet.getByRole('checkbox', { name: 'Open interest (OI)' }).click()
    await expect.poll(() => caught.prefs.length).toBe(1)
    expect(caught.prefs[0]).toMatchObject({ cols: ['high', 'low', 'open', 'prev', 'volume', 'oi'] })
    await expect(sheet.getByRole('checkbox', { name: 'Open interest (OI), place 6' })).toBeChecked()
    await sheet.getByRole('checkbox', { name: 'IV (options)' }).click()
    await expect(sheet.getByRole('status')).toHaveText('Six figures at most. Remove one first.')
    expect(caught.prefs).toHaveLength(1)
    await sheet.getByRole('checkbox', { name: 'Day high, place 1' }).click()
    await expect.poll(() => caught.prefs.length).toBe(2)
    expect(caught.prefs[1]).toMatchObject({ cols: ['low', 'open', 'prev', 'volume', 'oi'] })
    await expect(sheet.getByRole('checkbox', { name: 'Day low, place 1' })).toBeChecked()
    expect((await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)), 'sideways scroll').toBe(false)
    await page.screenshot({ path: info.outputPath('watchlist-figures-chooser-360.png') })
  })
})

/**
 * v0.17.0 review L2: at 320 px with Larger text the expired row read "NIFTY 22..." over "NFO · 3
 * Nov ...". Its name, its date and "Expired on 3 Nov 2026" are whole and inside the row on every
 * screen; upright the words take two lines, "3 Nov 2026" whole on the second.
 */
async function expiredRowChecks(page: Page) {
  return page.getByRole('button', { name: /^NIFTY 22700 PE/ }).evaluate((button) => {
    const edge = button.getBoundingClientRect()
    const cut: string[] = []
    const whole = (el: Element | null | undefined, what: string) => {
      if (!(el instanceof HTMLElement)) return void cut.push(`${what} not found`)
      const box = el.getBoundingClientRect()
      if (box.left < edge.left - 0.5 || box.right > edge.right + 0.5) cut.push(`${what} reaches past the row`)
      if (el.scrollWidth > el.clientWidth + 1) cut.push(`${what} is cut`)
    }
    const title = button.querySelector('span[title]')
    whole(title, 'the name')
    whole(title?.parentElement?.nextElementSibling?.firstElementChild, 'its date')
    const words = button.querySelector('[data-expired-on]')
    whole(words, 'Expired on')
    const day = words?.querySelector('.whitespace-nowrap')
    whole(day, 'the day')
    return {
      cut,
      text: (words?.textContent ?? '').trim(),
      dayLines: day ? day.getClientRects().length : 0,
      wordLines: words ? Math.round(words.getBoundingClientRect().height / Number.parseFloat(getComputedStyle(words).lineHeight)) : 0,
      sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth,
    }
  })
}

for (const viewport of [
  { width: 320, height: 640 },
  { width: 360, height: 800 },
  { width: 800, height: 360 },
]) {
  for (const text of ['normal', 'large'] as const) {
    test.describe(`an expired row at ${viewport.width} x ${viewport.height}, ${text} text (L2)`, () => {
      test.use({ viewport, hasTouch: true, isMobile: true })

      test('its name, its date and its words are whole', async ({ page }, info) => {
        if (text === 'large')
          await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
        await serve(page, { cols: [], expired: true })
        const checks = await expiredRowChecks(page)
        expect(checks.cut, 'parts of the expired row that are cut').toEqual([])
        expect(checks.sideways, 'sideways scroll').toBe(false)
        expect(checks.text).toBe('Expired on 3 Nov 2026')
        expect(checks.dayLines, '"3 Nov 2026" on one line').toBe(1)
        expect(checks.wordLines).toBe(viewport.width < 640 ? 2 : 1)
        await page.getByRole('button', { name: /^NIFTY 22700 PE/ }).scrollIntoViewIfNeeded()
        await page.screenshot({ path: info.outputPath(`watchlist-expired-${viewport.width}-${text}.png`) })
      })
    })
  }
}

/**
 * M20.2 (v0.17.0 review L5): the order ticket opened from the watchlist. Below 360 px with Larger
 * text a share above 1,000 broke each side of the bid and ask into three lines ("Bid:", the price,
 * the size), and an option's symbol broke inside itself ("BANKNIFTY30DEC2658500P" over "E"). On
 * every screen: the bid and ask take two lines at most, each side's words on one; the symbol's
 * parts each on one line; nothing of the ticket cut; the line beside Place whole and in view.
 * Nothing is placed: Place is never pressed.
 */
async function ticketHead(page: Page) {
  return page.getByRole('dialog', { name: /^Place Order - BUY/ }).evaluate((dialog) => {
    const tops = (box: Element | Range) =>
      new Set([...box.getClientRects()].map((rect) => Math.round(rect.top)))
    // Each side is what holds its word ("Bid:", "Ask:"), found by the words alone.
    const sides = ['Bid:', 'Ask:'].map(
      (word) =>
        [...dialog.querySelectorAll('span')].find((span) => span.textContent === word)
          ?.parentElement as HTMLElement
    )
    const lines = new Set(sides.map((side) => Math.round(side.getBoundingClientRect().top))).size
    // One line: every word of the side shares one band (different sizes, so no common top).
    const sideLines = sides.map((side) => {
      const boxes = [...side.children].map((child) => child.getBoundingClientRect())
      const top = Math.max(...boxes.map((box) => box.top))
      const bottom = Math.min(...boxes.map((box) => box.bottom))
      return top < bottom ? 1 : 2
    })
    const title = dialog.querySelector('h2 > span:last-of-type') as HTMLElement // the symbol
    const parts = [...title.childNodes].filter((node) => node.nodeType === Node.TEXT_NODE)
    const broken = parts
      .filter((node) => {
        const range = document.createRange()
        range.selectNodeContents(node)
        return tops(range).size > 1
      })
      .map((node) => node.textContent)
    return {
      lines,
      sideLines,
      words: sides.map((side) => (side.textContent ?? '').replace(/\s+/g, ' ').trim()),
      symbol: title.textContent,
      broken,
    }
  })
}

for (const viewport of [
  { width: 320, height: 640 },
  { width: 360, height: 800 },
  { width: 800, height: 360 },
]) {
  for (const text of ['normal', 'large'] as const) {
    test.describe(`the ticket from the watchlist at ${viewport.width} x ${viewport.height}, ${text} text (L5)`, () => {
      test.use({ viewport, hasTouch: true, isMobile: true })

      test('bid and ask in two lines at most, the symbol broken only between its parts', async ({ page }, info) => {
        if (text === 'large')
          await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
        await serve(page, { cols: [] })
        for (const { row, symbol } of [
          { row: /^INFY/, symbol: 'INFY' },
          { row: /^BANKNIFTY 58500 PE/, symbol: 'BANKNIFTY30DEC2658500PE' },
        ]) {
          await page.getByRole('button', { name: row }).click()
          await page.waitForTimeout(700) // the sheet's fade and its half-second guard
          await page.getByRole('dialog').getByRole('button', { name: 'BUY', exact: true }).click()
          const ticket = page.getByRole('dialog', { name: /^Place Order - BUY/ })
          await expect(ticket).toBeVisible()
          await expect(ticket.getByText('Bid:', { exact: true }).locator('..')).toContainText('x12,480')
          await page.waitForTimeout(700)
          const head = await ticketHead(page)
          expect(head.symbol).toBe(symbol)
          expect(head.broken, `${symbol}: a part broken inside itself`).toEqual([])
          expect(head.lines, `${symbol}: lines of bid and ask`).toBeLessThanOrEqual(2)
          expect(head.sideLines, `${symbol}: a side's words over more than one line`).toEqual([1, 1])
          expect(head.words[0]).toMatch(/^Bid:\d+\.\d{2}x12,480$/) // three spans, set apart by a gap
          expect(head.words[1]).toMatch(/^Ask:\d+\.\d{2}x9,315$/)
          expect(await ticketCuts(ticket), `${symbol}: parts of the ticket that are cut`).toEqual([])
          await expect(ticket.getByTestId('ticket-summary')).toBeInViewport({ ratio: 1 })
          await page.screenshot({ path: info.outputPath(`ticket-${symbol}-${viewport.width}-${text}.png`) })
          await ticket.getByRole('button', { name: 'Cancel', exact: true }).click()
          await expect(ticket).toHaveCount(0)
          await page.keyboard.press('Escape') // the symbol sheet, if it stayed under the ticket
          await expect(page.getByRole('dialog')).toHaveCount(0)
        }
      })
    })
  }
}

/**
 * The Repeat ticket's passed-trigger line (v0.17.0 server review L3), which no other phone spec
 * opens, at 320 x 640 with Larger text, in Analyze mode and in Live, each with its own words
 * (v0.18.0 verification V3): it wraps whole inside the ticket, nothing of the ticket is cut, and
 * the line beside Place stays in view. Place is never pressed.
 */
const PASSED = 'The last price 1552.40 has already passed the trigger 1560.00'
const PASSED_SAYS = {
  Analyze: `${PASSED}: in the sandbox this stop would trigger at once and rest as a limit order at 1555.00.`,
  Live: `${PASSED}: Upstox may refuse such a stop or trigger it at once and rest it as a limit order at 1555.00. To close a position now, use Market or Limit.`,
}
for (const [mode, says] of Object.entries(PASSED_SAYS)) {
  test.describe(`the Repeat ticket of a stop the price has passed, 320 x 640, large text, ${mode}`, () => {
    test.use({ viewport: { width: 320, height: 640 }, hasTouch: true, isMobile: true })

    test('says so in a line that wraps whole', async ({ page }, info) => {
      await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page, { cols: [], live: mode === 'Live' })
      await page.goto('/orderbook')
      await page.getByRole('button', { name: /INFY/ }).first().click()
      await page.waitForTimeout(700) // the sheet's fade and its half-second guard
      await page.getByRole('dialog').getByRole('button', { name: /^Repeat/ }).click()
      const ticket = page.getByRole('dialog', { name: /^Place Order - SELL/ })
      await expect(ticket).toBeVisible()
      const line = ticket.getByTestId('ticket-trigger-passed')
      await expect(line).toHaveText(says)
      await page.waitForTimeout(700)
      await expect(line).toBeInViewport({ ratio: 1 })
      const lines = await line.evaluate((el) =>
        Math.round(el.getBoundingClientRect().height / Number.parseFloat(getComputedStyle(el).lineHeight))
      )
      expect(lines, 'the line wraps').toBeGreaterThan(1)
      expect(await ticketCuts(ticket), 'parts of the ticket that are cut').toEqual([])
      await expect(ticket.getByTestId('ticket-summary')).toBeInViewport({ ratio: 1 })
      await expect(ticket.getByRole('button', { name: 'Place SELL Order' })).toBeInViewport({ ratio: 1 })
      await page.screenshot({ path: info.outputPath(`repeat-passed-trigger-320-large-${mode}.png`) })
    })
  })
}

test.describe('an expired contract in the list, upright (M8.2 TD1)', () => {
  test.use({ viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true })

  test('says when it expired, is never read or followed, and asks before it goes', async ({
    page,
  }, info) => {
    const feed = await serve(page, { cols: [], expired: true })
    const row = page.getByRole('button', { name: /^NIFTY 22700 PE/ })
    await expect(row).toContainText('Expired on 3 Nov 2026')
    await expect(row).not.toContainText('No price yet')
    // Past two quiet re-syncs: nothing asks for it, and no notice.
    await page.clock.fastForward('02:10')
    await expect(page.getByText(/Prices could not be refreshed|Prices are not available/)).toHaveCount(0)
    expect(caught.asked).toContain('INFY')
    expect(caught.asked).not.toContain(EXPIRED.symbol)
    expect([...feed.subscribed.keys()]).not.toContain(`NFO:${EXPIRED.symbol}`)
    expect(feed.subscribed.size).toBe(ROWS.length)
    await row.tap()
    await page.waitForTimeout(700) // the sheet's fade and its guard
    const sheet = page.getByRole('dialog', { name: 'NIFTY 22700 PE' })
    await expect(sheet).toContainText('It is no longer quoted or traded. Remove it from Core?')
    await expect(sheet).not.toContainText('Not answered in this test.')
    for (const name of ['Keep it', 'Remove']) {
      const size = await sheet.getByRole('button', { name, exact: true }).boundingBox()
      expect(size && size.height >= 47.5 && size.width >= 47.5, `${name} under 48 x 48`).toBe(true)
    }
    expect([...feed.subscribed.keys()]).not.toContain(`NFO:${EXPIRED.symbol}`)
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth),
      'sideways scroll'
    ).toBe(false)
    await page.screenshot({ path: info.outputPath('watchlist-expired-360.png') })
  })
})

/**
 * Watchlists v2 switch-on readiness B1: the built-in NIFTY 50 pinned as the seventh favourite, its
 * tab past the visible part of the strip. A built-in tab carries screen-reader words (", built-in,
 * locked") that are positioned absolutely; with the strip not positioned they escaped its
 * clipping, the page grew to 601-699 px on a phone and every bottom sheet opened partly or wholly
 * off screen. On every screen: the page stays as wide as the phone, and a row's sheet opens with
 * its top on screen and its whole width inside it.
 */
async function pageWidth(page: Page) {
  return page.evaluate(() => ({
    scroll: document.documentElement.scrollWidth,
    client: document.documentElement.clientWidth,
    inner: window.innerWidth,
  }))
}

for (const viewport of [
  { width: 360, height: 800 },
  { width: 320, height: 640 },
]) {
  test.describe(`a built-in list pinned as the 7th favourite at ${viewport.width} x ${viewport.height} (B1)`, () => {
    test.use({ viewport, hasTouch: true, isMobile: true })

    test('keeps the page as wide as the phone, and a row’s sheet opens on screen', async ({
      page,
    }, info) => {
      await serve(page, { cols: [], pinned: true })
      const strip = page.getByRole('tablist', { name: 'Favourite lists' })
      await expect(strip.getByRole('tab')).toHaveCount(7)
      const pinned = strip.getByRole('tab', { name: /^NIFTY 50/ })
      await expect(pinned).toHaveAccessibleName(/built-in, locked/)
      // The case B1 met: the built-in tab lies past the part of the strip in view.
      const stripBox = await strip.boundingBox()
      const tabBox = await pinned.boundingBox()
      expect(stripBox && tabBox && tabBox.x >= stripBox.x + stripBox.width, 'the 7th tab is past the strip’s edge').toBe(true)
      const width = await pageWidth(page)
      info.annotations.push({ type: 'width', description: JSON.stringify(width) })
      // Soft, so the sheet below is checked as well on a page that widened.
      expect.soft(width.scroll, 'sideways scroll').toBeLessThanOrEqual(width.client)
      expect.soft(width.inner, 'the page widened past the phone').toBe(viewport.width)
      await page.getByRole('button', { name: /^INFY/ }).tap()
      const sheet = page.getByRole('dialog', { name: /^INFY/ })
      await expect(sheet).toBeVisible()
      await page.waitForTimeout(700) // the sheet's fade and its half-second guard
      const box = await sheet.boundingBox()
      info.annotations.push({ type: 'sheet', description: JSON.stringify(box) })
      expect(box, 'the sheet').not.toBeNull()
      if (!box) return
      expect(box.y, 'the sheet’s top above the screen').toBeGreaterThanOrEqual(0)
      expect(box.y, 'the sheet’s top below the screen').toBeLessThan(viewport.height)
      expect(box.y + box.height, 'the sheet runs past the screen’s bottom').toBeLessThanOrEqual(viewport.height + 0.5)
      expect(box.x + box.width, 'the sheet is wider than the screen').toBeLessThanOrEqual(viewport.width + 0.5)
      await expect(sheet.getByRole('button', { name: 'BUY', exact: true })).toBeInViewport({ ratio: 1 })
      const after = await pageWidth(page)
      expect(after.scroll, 'sideways scroll with the sheet open').toBeLessThanOrEqual(after.client)
      await page.screenshot({ path: info.outputPath(`watchlist-pinned-builtin-${viewport.width}.png`) })
    })
  })
}

/**
 * v0.18.0 review L4 and the Watchlists v2 readiness run's L1: at 320 x 640 with Larger text, with
 * figures picked and without, every name is whole: a row's own ("BANKNIFTY 585..." was cut, and
 * drew no figure, so CE could not be told from PE) and a follow row's ("NIFTY 25,9..."). A name
 * that does not fit beside the price wraps between its parts, never inside one, and the figures
 * give way first; every figure drawn is whole; nothing scrolls sideways.
 */
async function nameChecks(page: Page) {
  return page.evaluate(() => {
    const doc = document.documentElement
    const tops = (range: Range) => new Set([...range.getClientRects()].map((at) => Math.round(at.top)))
    const check = (button: HTMLElement, title: HTMLElement | null, price: Element | null, kind: string) => {
      if (!title) return { kind, name: '(not found)', cut: true, split: [], crowded: false, outside: false, lines: 0 }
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
      const whole = document.createRange()
      whole.selectNodeContents(title)
      const box = title.getBoundingClientRect()
      const row = button.getBoundingClientRect()
      return {
        kind,
        name: title.textContent ?? '',
        cut: title.scrollWidth > title.clientWidth,
        split,
        lines: tops(whole).size,
        crowded: price ? box.right > price.getBoundingClientRect().left + 0.5 : false,
        outside: box.left < row.left - 0.5 || box.right > row.right + 0.5,
      }
    }
    const own = [...document.querySelectorAll<HTMLElement>('li > button[aria-haspopup="dialog"]')]
      .filter((button) => !button.closest('[data-follow-row]'))
      .map((button) => check(button, button.querySelector('span[title]'), button.lastElementChild, 'row'))
    // A follow row: its title is the first semibold line of the button (its chip is bold).
    const follow = [...document.querySelectorAll<HTMLElement>('[data-follow-row] > button')].map((button) =>
      check(
        button,
        button.querySelector('span.font-semibold'),
        button.firstElementChild?.lastElementChild ?? null,
        'follow'
      )
    )
    return { sideways: doc.scrollWidth > doc.clientWidth, rows: [...own, ...follow] }
  })
}

for (const cols of [SIX, []]) {
  test.describe(`names at 320 x 640 with Larger text, ${cols.length ? 'figures picked' : 'no figures'} (L4)`, () => {
    test.use({ viewport: { width: 320, height: 640 }, hasTouch: true, isMobile: true })

    test('keeps every name whole, a follow row’s too, and lets the figures give way', async ({ page }, info) => {
      await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page, { cols, follow: true })
      const followRow = page.locator('[data-follow-row]').first()
      await expect(followRow).toContainText('NIFTY 25,900 CE')
      if (cols.length) await expect(page.locator('[data-figures]').first()).toBeAttached()
      const checks = await nameChecks(page)
      info.annotations.push({ type: 'names', description: JSON.stringify(checks.rows) })
      expect(checks.sideways, 'sideways scroll').toBe(false)
      expect(checks.rows.map((row) => row.name)).toEqual(expect.arrayContaining([LONG, 'NIFTY 25,900 CE']))
      for (const row of checks.rows) {
        expect(row.cut, `${row.kind} ${row.name}: the name is cut`).toBe(false)
        expect(row.split, `${row.kind} ${row.name}: a part broken across lines`).toEqual([])
        expect(row.crowded, `${row.kind} ${row.name}: the name runs into the price`).toBe(false)
        expect(row.outside, `${row.kind} ${row.name}: the name reaches past its row`).toBe(false)
      }
      if (cols.length) {
        const figures = await figureChecks(page)
        for (const row of figures.rows) expect(row.cut, `${row.name}: a figure cut`).toEqual([])
      }
      await page.screenshot({ path: info.outputPath(`watchlist-names-320-large-${cols.length ? 'figures' : 'plain'}.png`) })
    })
  })
}

// v0.26.0: opened in the evening, when the feed's previous close has moved on to each instrument's
// own close: every row read 0.00%. The day's change is settled from the daily candles, once a row,
// the "Prev" figure is the close it is measured from, and the line above names the day.
for (const screen of [
  { width: 360, height: 800, large: false },
  { width: 320, height: 640, large: true },
])
  test.describe(`a list opened in the evening, ${screen.width} px${screen.large ? ' with Larger text' : ''} (v0.26.0)`, () => {
    test.use({ viewport: { width: screen.width, height: screen.height }, hasTouch: true, isMobile: true })

    test("every row keeps the day's change, and the line names the day", async ({ page }, info) => {
      if (screen.large) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      const feed = await serve(page, { cols: ['prev'], evening: true })
      await expect.poll(() => feed.subscribed.size, 'every row followed').toBe(ROWS.length)
      for (const row of ROWS)
        feed.send(row.symbol, row.exchange, { ltp: row.ltp, prev_close: row.ltp, last_trade_time: ist('15:29') })
      const row = (name: RegExp) => page.getByRole('button', { name })
      await expect(row(/^INFY/)).toContainText('+12.30 (+0.80%)')
      await expect(row(/^HDFCBANK/)).toContainText('−7.35 (−0.43%)')
      await expect(row(/^NIFTY 50/)).toContainText('+108.45 (+0.42%)')
      await expect(row(/^NIFTY 25900 CE/)).toContainText('+13.10 (+10.88%)')
      await expect(page.getByText('0.00%')).toHaveCount(0)
      const whose = page.getByTestId('list-change-of')
      await expect(whose).toHaveText('· change on Mon 23 Nov')
      await expect(page.locator('[data-feed]').first()).toHaveText('Market closed')
      const box = (await whose.boundingBox()) as DOMRect
      expect(box.x + box.width, 'the words end inside the screen').toBeLessThanOrEqual(screen.width)
      const checks = await figureChecks(page)
      expect(checks.sideways, 'sideways scroll').toBe(false)
      expect(checks.rows.filter((each) => each.cut.length > 0 || each.nameCut)).toEqual([])
      if (!screen.large) await expect(row(/^INFY/).locator('[data-figure="prev"]')).toContainText('1,540.10')
      const once = ROWS.map((each) => `${each.symbol}:D:2026-11-22`).sort()
      await expect.poll(() => [...caught.history].sort(), 'one daily read a row').toEqual(once)
      await page.waitForTimeout(1000) // four a second: another would have gone out by now
      expect([...caught.history].sort(), 'and no other').toEqual(once)
      await page.screenshot({ path: info.outputPath(`evening-list-${screen.width}.png`) })
    })
  })

/**
 * D2 (v0.28.0): the order book in a row's sheet at 5 and 30 levels: asked for only while its button
 * is on and the sheet is open, the total and the larger side in words above the levels, whole and
 * without sideways scroll on the smallest phone; and five levels said in words when Upstox sends five.
 */
for (const { viewport, larger } of [
  { viewport: { width: 360, height: 800 }, larger: false },
  { viewport: { width: 320, height: 640 }, larger: false },
  { viewport: { width: 320, height: 640 }, larger: true },
]) {
  const size = `${viewport.width} x ${viewport.height}${larger ? ', Larger text' : ''}`
  test.describe(`30 levels of depth in a row's sheet at ${size} (D2)`, () => {
    test.use({ viewport, hasTouch: true, isMobile: true })

    test('shows them live, says when Upstox sends five, and lets go when it closes', async ({ page }, info) => {
      if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      const { send, books, grant } = await serve(page, { cols: [] })
      const side = (levels: number, best: number, step: number, quantity: number) =>
        Array.from({ length: levels }, (_, n) => ({ price: best + n * step, quantity: quantity * (n + 1), orders: 0 }))
      const play = (levels: number, quantity = 12_480) =>
        send('INFY', 'NSE', {
          ltp: 1552.4,
          prev_close: 1540.1,
          depth: { buy: side(levels, 1552.35, -0.05, quantity), sell: side(levels, 1552.4, 0.05, 9_315) },
        })
      await page.getByRole('button', { name: /^INFY/ }).tap()
      const sheet = page.getByRole('dialog', { name: /^INFY/ })
      await expect(sheet).toBeVisible()
      await page.waitForTimeout(700) // the sheet's fade and its half-second guard
      expect(books).toEqual([5])
      play(5)
      await expect(sheet.getByRole('row')).toHaveCount(6)

      const deep = sheet.getByRole('button', { name: '30 levels' })
      await deep.scrollIntoViewIfNeeded()
      expect((await deep.boundingBox())?.height, 'the button is 48 dp').toBeGreaterThanOrEqual(48)
      grant.levels = 5
      await deep.tap()
      await expect(sheet.getByText('Upstox is sending 5 levels.')).toBeVisible()
      expect(books).toEqual([5, 30])
      await expect(sheet.getByRole('row')).toHaveCount(6)
      await page.screenshot({ path: info.outputPath(`sheet-five-${viewport.width}.png`) })

      grant.levels = 30
      await sheet.getByRole('button', { name: '5 levels' }).tap()
      await deep.tap()
      await expect(sheet.getByText('Asking Upstox for 30 levels.')).toBeVisible()
      expect(books).toEqual([5, 30, 5, 30])
      play(30)
      await expect(sheet.getByRole('row')).toHaveCount(31)
      await expect(sheet.getByText('Upstox is sending 5 levels.')).toHaveCount(0)
      await expect(sheet.getByText('More is bid in these 30 levels: 1.3 times what is offered.')).toBeVisible()
      play(30, 4_000) // the next tick moves the words with the figures
      await expect(sheet.getByText('More is offered in these 30 levels: 2.3 times what is bid.')).toBeVisible()
      const width = await pageWidth(page)
      expect(width.scroll, 'sideways scroll').toBeLessThanOrEqual(width.client)
      const cut = await sheet.locator('td, th').evaluateAll((cells) =>
        cells.filter((cell) => cell.scrollWidth > cell.clientWidth + 1).map((cell) => cell.textContent)
      )
      expect(cut, 'figures wider than their column').toEqual([])
      await deep.scrollIntoViewIfNeeded()
      await page.screenshot({ path: info.outputPath(`sheet-thirty-${viewport.width}.png`) })

      await page.keyboard.press('Escape')
      await expect(sheet).toHaveCount(0)
      expect(books.at(-1), 'the book is let go').toBe(0)
      expect(books).not.toContain(undefined)
    })
  })
}
