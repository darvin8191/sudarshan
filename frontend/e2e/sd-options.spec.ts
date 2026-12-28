/**
 * SUDARSHAN O10 (screens design 8.3, 8.4): the options screen on a phone, 360 x 800 with touch, in
 * each state of its table (market open with ticks, market closed, the feed down, the Upstox login
 * lapsed), the strike sheet and the ticket it opens, the Straddle tab with its computed chart (O8,
 * C11), and the cost run on the chain and on the straddle. Every REST call is answered
 * here and the market-data socket plays a tape synthesised in the proxy's message shape: nothing
 * reaches Upstox, NSE or Telegram, no recorded market data is used and no order is sent anywhere.
 * A screenshot of each state is kept as a test artifact.
 *
 *   npx playwright test e2e/sd-options.spec.ts --project=chromium
 *
 * The cost run is a tripwire, not the truth (the truth is the owner's phone). It reads the main
 * thread's own CPU time for every task from a trace and scales it by four, so it gives the same
 * answer on a busy machine, where a slowed clock and wall time do not. It measures a production
 * build (`vite build`, then `vite preview`) and is skipped on the dev server, whose React is
 * several times slower. It asserts on each task (none over 50 ms, the 95th percentile under 34 ms)
 * and only reports the share of time the main thread is busy: sustained load is for the owner's
 * phone to judge. Where CI is set it skips, as the chart's does: a shared runner is not the quiet
 * machine it is meant for (SD_COST_RUN=1 runs it all the same).
 *
 * Each state asserts: no sideways scroll; every link, button and switch at least 48 x 48 CSS px;
 * the freshness words for the state, and no "Real-time" without ticks; every up or down figure
 * carries a sign or an arrow, not colour alone; and no colour-contrast finding from axe.
 */
import AxeBuilder from '@axe-core/playwright'
import {
  type Browser,
  expect,
  type Locator,
  type Page,
  type TestInfo,
  test,
  type WebSocketRoute,
} from '@playwright/test'
import { ticketCuts } from './sd-ticket'

test.use({ viewport: { width: 360, height: 800 }, deviceScaleFactor: 3, hasTouch: true, isMobile: true })

const WS_PATH = '/__sd_market'
const IST_MS = 5.5 * 3_600_000
const EXPIRY = '2026-11-17'
const SPOT = 25_912.35
const STRIKES = Array.from({ length: 81 }, (_, i) => 23_900 + i * 50)
const FUTURE = 'NIFTY24NOV26FUT'
/** N6: the build-up board's futures, made up: NIFTY's and forty stocks', all expiring 24 Nov. */
const BOARD = ['NIFTY', ...Array.from({ length: 40 }, (_, i) => `STK${String(i + 1).padStart(2, '0')}`)].map(
  (underlying, i) => ({
    symbol: `${underlying}24NOV26FUT`,
    exchange: 'NFO',
    underlying,
    expiry: '2026-11-24',
    index: i === 0,
  })
)
/** A board future's tick: a price 0.8% either side of its close, by its place in the list. */
function boardTick(symbol: string, step: number) {
  const i = BOARD.findIndex((each) => each.symbol === symbol)
  const close = 1000 + i * 10
  return {
    ltp: Math.round(close * (1 + ((i % 5) - 2) * 0.004) * 20) / 20 + step * 0.05,
    prev_close: close,
    oi: 500_000 + i * 1000 + step * 100,
  }
}

/**
 * N6.1: the record's answer on Mon 16 Nov, the session before being Fri 13 Nov. Kept: each board
 * future's open interest at that close, about 5% under today's first figure for every other one
 * and about 5% over it for the rest, so the made-up ticks show all four states and one with no
 * clear build-up. Missed: the newest record is Thursday's, so nothing is measured.
 */
function oiRecord(kept: boolean) {
  const rows = BOARD.map((each, i) => {
    const today = boardTick(each.symbol, 0).oi
    return {
      symbol: each.symbol,
      exchange: each.exchange,
      oi: Math.round(i % 2 === 0 ? today / 1.05 : today * 1.05),
      at: ist('2026-11-13', '15:50'),
    }
  })
  return kept
    ? { session: 20261113, expected: 20261113, rows, words: 'Open interest at the close of Fri 13 Nov, the session before today.' }
    : { session: 20261112, expected: 20261113, rows: [], words: "Fri 13 Nov's record is missing: no open interest was recorded at its close." }
}

/** N11.2: what the payoff view finds held, made up: a bought 25,900 call against a sold 26,000 call. */
const HELD_SPREAD = [
  { symbol: 'NIFTY17NOV2625900CE', exchange: 'NFO', product: 'NRML', quantity: 65, average_price: 102.4, ltp: 0, pnl: 0, pnlpercent: 0 },
  { symbol: 'NIFTY17NOV2626000CE', exchange: 'NFO', product: 'NRML', quantity: -65, average_price: 58.2, ltp: 0, pnl: 0, pnlpercent: 0 },
]
const PAYOFF_PATH = '/options?view=payoff&x=NFO&u=NIFTY&from=positions'
const PAYOFF_HEADING = 'Payoff · NIFTY'
const PICKS_PATH = '/options?view=payoff&legs=NFO:NIFTY17NOV2626000CE*-1,NFO:NIFTY17NOV2625900CE*1'

/**
 * N8.4 (GA12): requests to the app's server that no fixture of the test in hand answers. Each is
 * refused and listed, and the test fails on it: a read nobody answers is a read nobody checked.
 */
let unrouted: string[] = []
/**
 * The reads this spec refuses on purpose, each with why: the screen under test must stand without
 * them, and does. Anything else that reaches the server and finds no fixture fails the test.
 */
const LEFT_UNANSWERED: Record<string, string> = {
  '/api/v1/quotes': "a sheet's first figures: the sheet shows the chain's own until its tick comes",
  '/api/v1/depth': "a sheet's five levels: no order book is made up here",
  '/api/v1/symbol': "a sheet's lot size: the strike sheet takes the chain's, a symbol sheet keeps Buy and Sell shut",
  '/api/v1/funds': "the ticket's funds line: nothing is ordered",
  '/api/v1/margin': "the ticket's margin line: nothing is ordered",
  '/sudarshan/journal/api/charges/estimate': "the ticket's charges line: nothing is ordered",
  '/sudarshan/session/instrument': "the ticket's session note for the contract",
  '/search/api/underlyings': 'the underlying picker and the watchlist add: neither list is opened',
  '/api/v1/market/holidays': "the computed chart's holiday list: its sessions are drawn from the candles",
}
test.beforeEach(() => {
  unrouted = []
})
test.afterEach(() => {
  expect(unrouted, 'a request no fixture answers').toEqual([])
})
/** How much slower than this machine a mid-range phone is taken to be (design 2.5: "CPU throttled 4x"). */
const SLOWER = 4

/** Epoch ms of an IST wall time: ist('2026-11-17', '09:15'). */
function ist(day: string, hhmm: string): number {
  const [h, m] = hhmm.split(':').map(Number)
  return Date.parse(`${day}T00:00:00Z`) - IST_MS + (h * 60 + m) * 60_000
}

const symbolOf = (strike: number, side: 'CE' | 'PE') => `NIFTY17NOV26${strike}${side}`

/** A made-up leg: a premium that falls away from the money, open interest that varies by strike. */
function leg(strike: number, side: 'CE' | 'PE') {
  const intrinsic = Math.max(side === 'CE' ? SPOT - strike : strike - SPOT, 0)
  const ltp = Math.round((intrinsic + 6 + 1900 / (12 + Math.abs(strike - SPOT) / 9)) * 20) / 20
  const oi = 65 * (900 + ((strike / 50) % 9) * 5200 + (side === 'CE' ? 400 : 2100))
  return {
    symbol: symbolOf(strike, side),
    exchange: 'NFO',
    lot: 65,
    tick: 0.05,
    ltp,
    bid: Math.round((ltp - 0.05) * 100) / 100,
    ask: Math.round((ltp + 0.05) * 100) / 100,
    oi,
    prev_oi: oi - 65 * ((strike / 50) % 2 === 0 ? 1800 : -900) * (side === 'CE' ? 1 : -1),
    volume: 120_000,
    close: Math.round((ltp - (side === 'CE' ? 9.2 : -7.6)) * 100) / 100,
  }
}

function chain(asOf: number) {
  return {
    as_of: asOf,
    exchange: 'NFO',
    underlying: 'NIFTY',
    underlying_exchange: 'NSE_INDEX',
    expiry: EXPIRY,
    expiry_ts: ist(EXPIRY, '15:40'),
    spot: SPOT,
    pcr: null,
    left_out: 0,
    by_strike: 0,
    strikes: STRIKES.map((strike) => ({ strike, ce: leg(strike, 'CE'), pe: leg(strike, 'PE') })),
  }
}

interface State {
  name: string
  clock: string
  feed: 'ticks' | 'down'
  marketOpen: boolean
  lapsed?: boolean
  chainState?: 'ok' | 'unavailable'
  /** N6.1: the daily record of open interest: off as it ships, kept, or Friday's missed. */
  record?: 'off' | 'kept' | 'missed'
  /** v0.25.0: the wide option chain's own reads are answered (upstream's /optionchain page). */
  wide?: boolean
  /** The positions book, where a test holds something else than the call spread. */
  held?: Array<Record<string, unknown>>
  /** M11.7: the server's setting for the picked legs placed together: off as it ships. */
  legsTogether?: 'sandbox' | 'on'
}

/**
 * v0.25.0: upstream's own chain for the wide table, made up from the same legs, 25 strikes either
 * side of the money, so the deep calls carry four-figure prices. The labels are the call's.
 */
function wideChain() {
  const atm = 25_900
  const label = (strike: number) => (strike === atm ? 'ATM' : strike < atm ? 'ITM' : 'OTM')
  const side = (strike: number, kind: 'CE' | 'PE') => {
    const each = leg(strike, kind)
    return {
      symbol: each.symbol,
      label: label(strike),
      ltp: each.ltp,
      bid: each.bid,
      ask: each.ask,
      bid_qty: 12_350,
      ask_qty: 9_750,
      open: each.close,
      high: each.ltp + 5,
      low: each.close - 5,
      prev_close: each.close,
      volume: each.volume * 40,
      oi: each.oi,
      lotsize: 65,
      tick_size: 0.05,
    }
  }
  return {
    status: 'success',
    underlying: 'NIFTY',
    underlying_symbol: 'NIFTY',
    underlying_exchange: 'NSE_INDEX',
    underlying_ltp: SPOT,
    underlying_prev_close: 25_803.9,
    expiry_date: '17-NOV-26',
    // With the expiry's instant the page works out each leg's greeks from its price, on every tick.
    expiry_ts: ist('2026-11-17', '15:40') / 1000,
    server_ts: Date.parse('2026-11-16T10:42:05+05:30') / 1000,
    atm_strike: atm,
    chain: STRIKES.filter((strike) => Math.abs(strike - atm) <= 25 * 50).map((strike) => ({
      strike,
      ce: side(strike, 'CE'),
      pe: side(strike, 'PE'),
    })),
  }
}

/** Answers the app's calls and plays the feed; returns ways to send the open sockets ticks. */
async function serve(page: Page, state: State, path = '/options/NFO/NIFTY', heading = 'NIFTY') {
  await page.clock.install({ time: new Date(state.clock) })
  const now = Date.parse(state.clock)
  const day = state.clock.slice(0, 10)
  const json = (body: unknown, status = 200) => ({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
  const window = state.marketOpen ? ['00:00', '23:59'] : ['00:00', '00:01']
  const timings = ['NSE', 'BSE', 'NFO', 'BFO', 'MCX'].map((exchange) => ({
    exchange,
    start_time: ist(day, window[0]),
    end_time: ist(day, window[1]),
  }))
  const seen = { chain: 0, orders: 0, positions: 0, margins: 0, record: 0, oiRecord: 0, futures: 0, history: [] as string[], subscribed: new Map<string, string>() }
  /** A leg's candles for today, from 09:15 to now, at the interval asked: made up, flat near its price. */
  const history = (body: { symbol?: string; interval?: string; end_date?: string }) => {
    const symbol = String(body.symbol ?? '')
    seen.history.push(`${symbol}:${body.interval}`)
    // N2.1: daily closes to yesterday for the IV tab's context card, one a day, made up.
    if (body.interval === 'D' && (symbol === 'INDIAVIX' || symbol === 'NIFTY')) {
      const end = Date.parse(`${body.end_date}T00:00:00Z`) - IST_MS
      const data = Array.from({ length: 300 }, (_, i) => {
        const k = 300 - i // k = 1 is yesterday
        const close = symbol === 'INDIAVIX' ? 10 + (k % 10) : k % 2 === 0 ? 25_000 : 25_251.25
        return { timestamp: (end - (k - 1) * 86_400_000) / 1000, open: close, high: close, low: close, close, volume: 0 }
      })
      return json({ status: 'success', data })
    }
    const strike = Number(symbol.slice(12, -2))
    if (!Number.isFinite(strike) || !/(CE|PE)$/.test(symbol)) return json({ status: 'success', data: [] })
    const of = leg(strike, symbol.endsWith('CE') ? 'CE' : 'PE')
    const found = /^(\d+)([mh])$/.exec(String(body.interval ?? '5m'))
    const step = found ? Number(found[1]) * (found[2] === 'h' ? 3600 : 60) : 300
    const data: Array<Record<string, number>> = []
    for (let t = ist(day, '09:15') / 1000, i = 0; t * 1000 <= now; t += step, i += 1) {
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
        broker_session_expired: state.lapsed === true,
        active_sessions: 1,
        order_features: { legs_together: state.legsTogether ?? 'off', convert_position: 'off' },
      }),
    '/auth/csrf-token': () => json({ csrf_token: 'test' }),
    '/auth/app-info': () => json({ status: 'success', data: {} }),
    '/auth/analyzer-mode': () => json({ status: 'success', data: { analyze_mode: false } }),
    '/api/broker/capabilities': () =>
      json({ status: 'success', data: { broker_type: 'equity', leverage_config: false } }),
    '/admin/api/timings': () => json({ status: 'success', data: [], market_status: timings }),
    '/admin/api/holidays': () => json({ status: 'success', data: [] }),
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
            future: { symbol: FUTURE, exchange: 'NFO', expiry: '2026-11-24' },
            expiries: ['2026-11-17', '2026-11-24', '2026-12-01', '2026-12-29'].map((date) => ({
              date,
              stops_at: ist(date, '15:40'),
            })),
            now,
          },
        },
      }),
    '/sudarshan/options/api/chain': () => {
      seen.chain += 1
      if (state.lapsed)
        return json({
          status: 'success',
          data: { state: 'signin', words: "Today's Upstox login is needed to read the option chain.", chain: null },
        })
      if (state.chainState === 'unavailable' && seen.chain > 1)
        return json({
          status: 'success',
          data: { state: 'unavailable', words: 'The option chain could not be read.', chain: null },
        })
      return json({ status: 'success', data: { state: 'ok', words: null, chain: chain(now - 1000) } })
    },
    '/sudarshan/watchlists/api/strikes': () =>
      json({ status: 'error', code: 'off', message: 'The new watchlist features are switched off on this server.' }, 503),
    // N2.2: SUDARSHAN's daily record, off as it ships.
    '/sudarshan/screener/api/day_record': () => {
      seen.record += 1
      return json({ status: 'success', enabled: false, data: null, message: 'The screener is switched off.' })
    },
    // N6.1: the futures' open interest at the last session's close, off as it ships.
    '/sudarshan/screener/api/oi_record': () => {
      seen.oiRecord += 1
      if ((state.record ?? 'off') === 'off')
        return json({ status: 'success', enabled: false, data: null, message: 'The screener is switched off on the server.' })
      return json({ status: 'success', enabled: true, data: oiRecord(state.record === 'kept') })
    },
    // N6.3: the build-up board's list, from the master and the calendar.
    '/sudarshan/options/api/futures': () => {
      seen.futures += 1
      return json({ status: 'success', data: { state: 'ok', words: null, futures: BOARD, left_out: 0, now } })
    },
    // N11.3: the margin for a list of legs and the funds, answered for the payoff view only (the
    // chain's own ticket keeps its lines unread, as before).
    ...(path.includes('view=payoff')
      ? {
          '/api/v1/margin': () => {
            seen.margins += 1
            return json({ status: 'success', data: { total_margin_required: 48_200 } })
          },
          '/api/v1/funds': () =>
            json({ status: 'success', data: { availablecash: '120000.00', collateral: '0.00', utiliseddebits: '0.00', m2mrealized: '0.00', m2munrealized: '0.00' } }),
        }
      : {}),
    // v0.25.0: the wide option chain's reads, answered only where a test opens that page.
    ...(state.wide
      ? {
          '/search/api/underlyings': () => json({ status: 'success', underlyings: ['NIFTY', 'BANKNIFTY'] }),
          '/search/api/expiries': () => json({ status: 'success', expiries: ['17-NOV-26', '24-NOV-26'] }),
          '/api/v1/optionchain': () => json(wideChain()),
        }
      : {}),
    // N11.2: the positions book, read by the payoff view alone: a made-up call spread.
    '/api/v1/positionbook': () => {
      seen.positions += 1
      return json({ status: 'success', data: state.held ?? HELD_SPREAD })
    },
    '/api/v1/placeorder': () => {
      seen.orders += 1
      return json({ status: 'error', message: 'no order is sent from this test' }, 400)
    },
  }
  await page.route(
    (url) => /^\/(api|auth|sudarshan|admin|search|socket\.io|custom-indicators)\//.test(url.pathname),
    (route) => {
      const url = new URL(route.request().url())
      if (url.pathname.startsWith('/socket.io/')) return route.abort()
      if (url.pathname === '/api/v1/history') return route.fulfill(history(route.request().postDataJSON() ?? {}))
      const answer = answers[url.pathname]
      if (answer) return route.fulfill(answer())
      if (!(url.pathname in LEFT_UNANSWERED)) unrouted.push(url.pathname)
      return route.fulfill(json({ status: 'error', message: 'Not answered in this test.' }, 404))
    }
  )

  const open = new Set<WebSocketRoute>()
  const send = (symbol: string, exchange: string, data: Record<string, number>) => {
    for (const socket of open)
      socket.send(JSON.stringify({ type: 'market_data', symbol, exchange, data }))
  }
  /** One tick of everything subscribed, or of `only` these: the state on subscribing, or a move. */
  const ticks = (step = 0, slice: number | null = null, only: ReadonlySet<string> | null = null) => {
    let index = -1
    for (const [key, mode] of seen.subscribed) {
      if (only && !only.has(key)) continue
      index += 1
      // A slice is every tenth instrument: the tape spreads one round of ticks over ten sends.
      if (slice !== null && index % 10 !== slice) continue
      const [exchange, symbol] = key.split(':')
      if (symbol === 'NIFTY') send(symbol, exchange, { ltp: SPOT + step * 0.35, prev_close: 25_803.9 })
      else if (symbol === 'INDIAVIX')
        send(symbol, exchange, { ltp: 13.42 + step * 0.01, prev_close: 13.11, last_trade_time: Date.now() })
      else if (symbol === FUTURE && mode === 'Quote' && path.includes('view=buildup') && !path.includes('of='))
        send(symbol, exchange, boardTick(symbol, step))
      else if (symbol === FUTURE) send(symbol, exchange, { ltp: SPOT + 48 + step * 0.35 })
      else if (symbol.endsWith('FUT')) send(symbol, exchange, boardTick(symbol, step))
      else if (mode !== 'LTP') {
        const strike = Number(symbol.slice(12, -2))
        const of = leg(strike, symbol.endsWith('CE') ? 'CE' : 'PE')
        const move = ((strike / 50 + step) % 5) * 0.05 * (step % 2 === 0 ? 1 : -1)
        send(symbol, exchange, {
          ltp: Math.round((of.ltp + move) * 100) / 100,
          bid_price: of.bid,
          ask_price: of.ask,
          oi: of.oi + step * 65,
          close: of.close,
          volume: of.volume + step * 65,
        })
      }
    }
  }
  // The proxy can be held: it then takes what the app sends and answers nothing until released,
  // so a test can look at the screen between the socket opening and its first tick for as long
  // as it needs, however fast the page or slow the machine.
  const proxy = { held: false, waiting: [] as Array<() => void> }
  const hold = () => {
    proxy.held = true
  }
  const release = () => {
    proxy.held = false
    for (const answer of proxy.waiting.splice(0)) answer()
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
          if (message.action === 'authenticate')
            socket.send(JSON.stringify({ type: 'auth', status: 'success' }))
          if (message.action === 'subscribe') {
            const asked = new Set<string>()
            for (const each of message.symbols ?? [message]) {
              const key = `${each.exchange}:${each.symbol}`
              asked.add(key)
              seen.subscribed.set(key, String(message.mode))
            }
            socket.send(JSON.stringify({ type: 'subscribe', status: 'success' }))
            // As Upstox does, the state of what was asked for alone. The wide chain asks leg by
            // leg: everything followed, each time, was thousands of messages and 5 s of this run.
            if (state.marketOpen) ticks(0, null, asked)
          }
          if (message.action === 'unsubscribe') {
            for (const each of message.symbols ?? [message])
              seen.subscribed.delete(`${each.exchange}:${each.symbol}`)
          }
        }
        if (proxy.held) proxy.waiting.push(answer)
        else answer()
      })
    }
  )
  await page.goto(path)
  await page.clock.resume()
  await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible()
  /** How many sockets the page holds open. */
  const sockets = () => open.size
  return { ticks, seen, hold, release, sockets }
}

/** The page's own checks: sideways scroll, small targets, colour-only figures. */
async function pageChecks(page: Page, scope = 'main') {
  return page.evaluate((within) => {
    const small: string[] = []
    let targets = 0
    for (const el of document.querySelectorAll<HTMLElement>(
      `${within} a[href], ${within} button, ${within} [role="switch"], ${within} [role="tab"]`
    )) {
      const box = el.getBoundingClientRect()
      if (box.width === 0 || box.height === 0 || el.closest('.tsqd-parent-container')) continue
      targets += 1
      if (box.width < 47.5 || box.height < 47.5)
        small.push(`${(el.textContent || el.getAttribute('aria-label') || '').trim()} ${box.width}x${box.height}`)
    }
    const figures = [
      ...document.querySelectorAll<HTMLElement>(`${within} [class*="--up)"], ${within} [class*="--down)"]`),
    ].filter((el) => el.textContent?.trim() && el.getBoundingClientRect().width > 0)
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
  }, scope)
}

async function axeFindings(page: Page, scope = 'main') {
  const scan = await new AxeBuilder({ page }).include(scope).withRules(['color-contrast']).analyze()
  return scan.violations.map((each) => `${each.id}: ${each.nodes.map((node) => node.target).join(' ')}`)
}

/**
 * What just opened, past its first half second: a sheet takes no tap until then, and shows it
 * (`data-settling`, `openGuard.ts`).
 */
async function settled(page: Page, opened: Locator) {
  await expect(opened).toBeVisible()
  await expect(page.locator('[data-settling]')).toHaveCount(0)
}

const OPEN: State = { name: 'market open with ticks', clock: '2026-11-16T10:42:05+05:30', feed: 'ticks', marketOpen: true }

const STATES: Array<State & { words: Array<string | RegExp>; live: boolean; rows: boolean }> = [
  { ...OPEN, words: ['25,900', 'ATM', /Fut 25,960\.35 \(\+48\.00\)/, '17 Nov · 1d'], live: true, rows: true },
  {
    name: 'market closed',
    clock: '2026-11-16T16:10:00+05:30',
    feed: 'ticks',
    marketOpen: false,
    words: ['Market closed', '25,900'],
    live: false,
    rows: true,
  },
  {
    name: 'feed down',
    clock: '2026-11-16T10:42:05+05:30',
    feed: 'down',
    marketOpen: true,
    words: [/Connecting|Reconnecting/, '25,900'],
    live: false,
    rows: true,
  },
  {
    name: 'Upstox login lapsed',
    clock: '2026-11-16T07:30:00+05:30',
    feed: 'ticks',
    marketOpen: false,
    lapsed: true,
    words: ["Today's Upstox login is needed to read the option chain.", 'Reconnect'],
    live: false,
    rows: false,
  },
]

/**
 * The cost of a tape on one tab: every followed instrument ticks 5 times a second for 10 s, a tenth
 * of them every 20 ms, and each main-thread task is read by the CPU time the thread itself used.
 */
async function costRun(
  page: Page,
  browser: Browser,
  info: TestInfo,
  ticks: (step?: number, slice?: number | null) => void,
  moved: () => Promise<number>
) {
  await page.waitForTimeout(1500) // the load's own work is not what is measured
  await browser.startTracing(page, { categories: ['toplevel', 'disabled-by-default-devtools.timeline'] })
  const began = Date.now()
  for (let step = 1; step <= 50; step += 1) {
    for (let slice = 0; slice < 10; slice += 1) {
      ticks(step, slice)
      await page.waitForTimeout(20)
    }
  }
  const seconds = (Date.now() - began) / 1000
  const ticked = await moved()
  const trace = JSON.parse((await browser.stopTracing()).toString()) as {
    traceEvents: Array<{ name: string; ph: string; pid: number; tid: number; tdur?: number; args?: { name?: string } }>
  }
  // The page's main thread, and each of its tasks by the CPU time the thread itself used (`tdur`,
  // microseconds): what the task costs, whatever else the machine is doing. A mid-range phone is
  // taken as four times slower (design 2.5), so each is scaled by 4 against the budget.
  const mains = new Set(
    trace.traceEvents
      .filter((event) => event.name === 'thread_name' && event.args?.name === 'CrRendererMain')
      .map((event) => `${event.pid}:${event.tid}`)
  )
  const tasks = trace.traceEvents
    .filter((event) => event.name === 'RunTask' && event.ph === 'X' && mains.has(`${event.pid}:${event.tid}`))
    .map((event) => ((event.tdur ?? 0) / 1000) * SLOWER)
    .sort((a, b) => a - b)
  const busy = tasks.filter((ms) => ms >= 1)
  const cost = {
    tasks: tasks.length,
    over50: tasks.filter((ms) => ms > 50).map((ms) => Math.round(ms)),
    largest: Math.round(tasks[tasks.length - 1] ?? 0),
    p95: Math.round((busy[Math.floor(busy.length * 0.95)] ?? 0) * 10) / 10,
    /** The share of each second the main thread would be busy on such a phone. Reported only. */
    busyShare: Math.round((tasks.reduce((sum, ms) => sum + ms, 0) / (seconds * 1000)) * 100) / 100,
    ticked,
  }
  info.annotations.push({ type: 'cost', description: JSON.stringify(cost) })
  console.log(`cost run (${info.title.slice(0, 40)}): ${JSON.stringify(cost)}`)
  expect(cost.tasks, 'tasks measured').toBeGreaterThan(500)
  expect(cost.over50, 'tasks over 50 ms on a phone four times slower').toEqual([])
  expect(cost.p95, 'a busy task at the 95th percentile, well inside two frames (34 ms)').toBeLessThan(34)
  // The busy share is written down, not asserted (coordinator's decision, SCR-P item 1). It divides
  // CPU time by the tape's wall time, so the same build read 0.67 to 0.94 run to run on the build
  // machine. Sustained load is judged on the owner's phone (15 minutes on the Chain tab: does it
  // warm or lag); the per-task limits above are what this run decides.
  return cost
}

const isDevServer = (page: Page) =>
  page.evaluate(() => document.querySelector('script[src*="@vite/client"]') !== null)

/** Why the cost runs skip where CI is set. */
const QUIET_MACHINE = 'the cost runs belong to a quiet machine: run them on your own, on a production build'

test.describe('the options screen at 360 x 800', () => {
  for (const state of STATES) {
    test(state.name, async ({ page }, info) => {
      await serve(page, state)
      for (const words of state.words) await expect(page.getByText(words).first()).toBeVisible()
      if (state.live) await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
      else await expect(page.locator('[data-feed="live"]')).toHaveCount(0)
      await expect(page.locator('[data-strike]')).toHaveCount(state.rows ? 21 : 0)

      const checks = await pageChecks(page)
      expect(checks.sideways, 'no sideways scroll').toBe(false)
      expect(checks.targets, 'targets measured').toBeGreaterThan(state.rows ? 40 : 1)
      expect(checks.small, 'targets under 48 x 48').toEqual([])
      // With the feed down the figures are grey: no up or down ink is claimed for an old move.
      if (state.rows && state.feed !== 'down') expect(checks.figures, 'up and down figures read').toBeGreaterThan(10)
      expect(checks.colourOnly, 'figures told by colour alone').toEqual([])
      expect(await axeFindings(page)).toEqual([])
      await page.screenshot({ path: info.outputPath(`${state.name.replaceAll(' ', '-')}.png`), fullPage: true })
    })
  }

  test('a tapped side opens the strike sheet, and its Buy opens the order ticket without sending anything', async ({ page }, info) => {
    const { seen } = await serve(page, OPEN)
    await page.locator('[data-strike="25900"] [data-leg="CE"]').tap()
    const sheet = page.getByRole('dialog', { name: 'NIFTY 25,900' })
    await expect(sheet.getByRole('button', { name: 'Buy CE' })).toBeVisible()
    await expect(sheet.getByText('Edit row')).toBeHidden()
    await expect(sheet.getByText('Remove row')).toBeHidden()
    await expect(sheet.locator('[data-feed="live"]')).toBeVisible()
    const inSheet = await pageChecks(page, '[role="dialog"]')
    expect(inSheet.small, 'targets under 48 x 48 in the sheet').toEqual([])
    expect(inSheet.colourOnly, 'figures told by colour alone in the sheet').toEqual([])
    expect(inSheet.sideways).toBe(false)
    await page.screenshot({ path: info.outputPath('strike-sheet.png') })

    await settled(page, sheet)
    await sheet.getByRole('button', { name: 'Buy CE' }).tap()
    const ticket = page.getByRole('dialog').filter({ hasText: 'NIFTY17NOV2625900CE' })
    await expect(ticket).toBeVisible()
    await page.screenshot({ path: info.outputPath('ticket.png') })
    expect(await ticketCuts(ticket), 'parts of the ticket that are cut').toEqual([])
    await page.goBack()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(page.locator('[data-strike]')).toHaveCount(21)
    expect(seen.orders, 'no order was sent').toBe(0)
  })

  test('the Pick button, reached with the keyboard, shows under its side\'s figures and reads Picked once pressed', async ({ page }, info) => {
    // v0.21.0 phone review L4: focused, it lay over the last price and part of the change, and
    // pressed it looked as before. It is asked of the page: what is under the price's middle.
    await serve(page, OPEN)
    for (const leg of ['CE', 'PE']) {
      const side = page.locator(`[data-strike="25900"] [data-leg="${leg}"]`)
      const pick = page.locator(`[data-strike="25900"] [data-pick="${leg}"]`)
      await expect(pick).toHaveCSS('opacity', '0')
      await side.focus()
      await page.keyboard.press('Tab')
      await expect(pick).toBeFocused()
      await expect(pick).toHaveCSS('opacity', '1')
      const shown = () =>
        pick.evaluate((button) => {
          const cell = button.previousElementSibling as HTMLElement
          const box = button.getBoundingClientRect()
          const words = [...cell.querySelectorAll('span')].filter(
            (el) =>
              !el.classList.contains('sr-only') &&
              [...el.childNodes].some((node) => node.nodeType === Node.TEXT_NODE && (node.textContent ?? '').trim() !== '')
          )
          const under = words.filter((el) => {
            const at = el.getBoundingClientRect()
            if (at.width === 0) return false
            const overlaps = at.bottom > box.top && at.top < box.bottom && at.right > box.left && at.left < box.right
            const top = document.elementFromPoint(at.left + at.width / 2, at.top + at.height / 2)
            return overlaps || (top !== null && button.contains(top))
          })
          return {
            width: box.width,
            height: box.height,
            words: words.length,
            covered: under.map((el) => (el.textContent ?? '').trim()),
            inside: box.left >= 0 && box.right <= window.innerWidth,
            label: button.querySelector('span[aria-hidden="true"]')?.textContent,
          }
        })
      const before = await shown()
      expect(before.words, 'figures of the side').toBeGreaterThanOrEqual(2)
      expect(before.covered, 'figures under the Pick button').toEqual([])
      expect(before.height, 'Pick height').toBeGreaterThanOrEqual(48)
      expect(before.width, 'Pick width').toBeGreaterThanOrEqual(48)
      expect(before.inside, 'Pick inside the screen').toBe(true)
      expect(before.label).toBe('Pick')
      await page.keyboard.press('Enter')
      await expect(pick).toHaveAttribute('aria-pressed', 'true')
      const after = await shown()
      expect(after.label).toBe('Picked')
      expect(after.covered, 'figures under the pressed button').toEqual([])
      expect(after.inside, 'Picked inside the screen').toBe(true)
      await page.screenshot({ path: info.outputPath(`pick-${leg}.png`) })
    }
    await expect(page.locator('[data-pick-chip]')).toHaveText([/Buy 1 x 25,900 CE/, /Buy 1 x 25,900 PE/])
    await expect(page.getByRole('dialog')).toHaveCount(0)
  })

  test('a leg\'s own sheet adds the leg to a watchlist through the watchlists\' own add', async ({ page }, info) => {
    const PUT = symbolOf(25_900, 'PE')
    const added: Array<{ path: string; body: unknown }> = []
    const json = (body: unknown) => ({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
    const lists = [
      { id: 1, name: 'Swing', position: 0, items: [{ id: 11, symbol: 'TESTFUT', exchange: 'NFO', position: 0 }] },
      { id: 2, name: 'Hedges', position: 1, items: [{ id: 21, symbol: PUT, exchange: 'NFO', position: 0 }] },
    ]
    await page.route(
      (url) => url.pathname.startsWith('/watchlist/api/'),
      (route) => {
        const request = route.request()
        const path = new URL(request.url()).pathname
        if (request.method() === 'GET') return route.fulfill(json({ status: 'success', data: lists }))
        added.push({ path, body: request.postDataJSON() })
        return route.fulfill(
          json({ status: 'success', data: { id: 99, symbol: PUT, exchange: 'NFO', position: 1 } })
        )
      }
    )
    const { seen } = await serve(page, OPEN)
    await page.locator('[data-strike="25900"] [data-leg="PE"]').tap()
    const strike = page.getByRole('dialog', { name: 'NIFTY 25,900' })
    await settled(page, strike)
    await strike.getByRole('button', { name: 'PE: chart, alert, depth' }).tap()
    const leg = page.getByRole('dialog', { name: 'NIFTY 25900 PE' })
    await expect(leg.getByRole('button', { name: 'Add to watchlist' })).toBeVisible()
    const inLeg = await pageChecks(page, '[role="dialog"]')
    expect(inLeg.small, 'targets under 48 x 48 in the leg sheet').toEqual([])
    await settled(page, leg)
    await leg.getByRole('button', { name: 'Add to watchlist' }).tap()

    const pick = page.getByRole('dialog', { name: 'Add to watchlist' })
    await expect(pick.getByRole('button', { name: /Swing/ })).toContainText('1 of 250')
    await expect(pick.getByRole('button', { name: /Hedges/ })).toBeDisabled()
    await expect(pick.getByRole('button', { name: /Hedges/ })).toContainText('Already in this list')
    const inPick = await pageChecks(page, '[role="dialog"]')
    expect(inPick.small, 'targets under 48 x 48 in the list of watchlists').toEqual([])
    expect(inPick.sideways).toBe(false)
    await page.screenshot({ path: info.outputPath('add-to-watchlist.png') })
    await settled(page, pick)
    await pick.getByRole('button', { name: /Swing/ }).dblclick() // a double tap adds once
    await expect(page.getByText('Added NIFTY 25900 PE to Swing')).toBeVisible()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    expect(added).toEqual([{ path: '/watchlist/api/lists/1/items', body: { symbol: PUT, exchange: 'NFO' } }])
    expect(seen.orders, 'no order was sent').toBe(0)
  })

  test('the OI tab: bars with their numbers, the change signed and hatched, the far strikes folded', async ({ page }, info) => {
    await serve(page, OPEN)
    await page.getByRole('tab', { name: 'OI' }).tap()
    await expect(page.locator('[data-oi-facts]')).toContainText(/PCR \d\.\d\d · far strikes as of 10:42:04/)
    await expect(page.locator('[data-oi-facts]')).toContainText(/Max pain \d\d,\d{3} · spot is/)
    await expect(page.locator('[data-oi-strike]')).toHaveCount(41)
    await expect(page.getByRole('button', { name: /20 lower strikes/ })).toBeVisible()
    await expect(page.locator('[data-fell="true"]').first()).toBeVisible()
    const checks = await pageChecks(page)
    expect(checks.sideways, 'no sideways scroll').toBe(false)
    expect(checks.small, 'targets under 48 x 48').toEqual([])
    expect(checks.colourOnly, 'figures told by colour alone').toEqual([])
    expect(await axeFindings(page)).toEqual([])
    await page.screenshot({ path: info.outputPath('oi-tab.png'), fullPage: true })
  })

  test('the IV tab: ATM IV, skew, expected move, India VIX in context, the smile and its table', async ({ page }, info) => {
    const { seen } = await serve(page, OPEN)
    await page.getByRole('tab', { name: 'IV' }).tap()
    await expect(page.locator('[data-iv-facts]')).toContainText(/ATM IV\d+\.\d%/)
    await expect(page.locator('[data-smile] [data-line="call"]')).toBeVisible()
    await expect(page.locator('[data-iv-strike]')).toHaveCount(41)
    await expect(page.getByText('IV rank needs stored history')).toHaveCount(0)
    // N2.1: India VIX on the page's own socket (85 in all, LTP mode), its year and NIFTY's realised.
    const context = page.locator('[data-vol-context]')
    await expect(context.locator('[data-vix-now]')).toContainText(/India VIX13\.\d\d\+0\.\d\d \(\+\d\.\d\d%\)/)
    await expect(context.locator('[data-feed="live"]')).toBeVisible()
    await expect(context.locator('[data-vix-year]')).toContainText(/\d+(st|nd|rd|th) percentile of the last year · rank \d+ · year 10\.00 to 19\.00/)
    await expect(context.locator('[data-realised]')).toContainText(/NIFTY realised \(20 sessions\) 16\.3% · ATM IV \d+\.\d%, \d+\.\d points (above|below)/)
    await expect(context).toContainText('VIX is real-time.')
    // N2.2: NIFTY's own IV percentile waits for the daily record, which ships off; read once.
    await expect(context.locator('[data-recorded-iv]')).toHaveText(
      "SUDARSHAN's daily record is off, so NIFTY's own IV percentile is not kept. India VIX above stands in for it."
    )
    expect(seen.record).toBe(1)
    await expect.poll(() => seen.subscribed.size).toBe(85)
    expect(seen.subscribed.get('NSE_INDEX:INDIAVIX')).toBe('LTP')
    expect(seen.history.filter((each) => each.endsWith(':D')).sort()).toEqual(['INDIAVIX:D', 'NIFTY:D'])
    // Figures never cut: each line of the card wraps within it.
    const cut = await context.evaluate((card) =>
      [...card.querySelectorAll<HTMLElement>('p, span')]
        .filter((el) => el.scrollWidth > el.clientWidth + 1 || el.getBoundingClientRect().right > card.getBoundingClientRect().right + 0.5)
        .map((el) => el.textContent)
    )
    expect(cut, 'figures cut at 360 px').toEqual([])
    const checks = await pageChecks(page)
    expect(checks.sideways, 'no sideways scroll').toBe(false)
    expect(checks.small, 'targets under 48 x 48').toEqual([])
    expect(checks.colourOnly, 'figures told by colour alone').toEqual([])
    expect(await axeFindings(page)).toEqual([])
    await page.screenshot({ path: info.outputPath('iv-tab.png'), fullPage: true })
    // Back on the Chain tab, India VIX is let go.
    await page.getByRole('tab', { name: 'Chain' }).tap()
    await expect.poll(() => seen.subscribed.size).toBe(84)
  })

  test('follows 84 instruments, 83 of them in Quote mode, and never more than 100', async ({ page }) => {
    const { seen } = await serve(page, OPEN)
    await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
    // The first ticks answer the first subscription, which need not be the last of them.
    await expect.poll(() => seen.subscribed.size).toBe(84)
    const modes = [...seen.subscribed.values()]
    expect(modes.filter((mode) => mode === 'Quote')).toHaveLength(83)
    expect(seen.subscribed.get('NSE_INDEX:NIFTY')).toBe('LTP')
    // A far strike's sheet adds its two legs while it is open, and lets them go after.
    await page.getByRole('button', { name: 'Show more strikes' }).tap()
    await page.getByRole('button', { name: /Show 40 far strikes/ }).tap()
    await page.locator('[data-strike="23900"] [data-leg="PE"]').tap()
    await expect(page.getByRole('dialog', { name: 'NIFTY 23,900' })).toBeVisible()
    await expect.poll(() => seen.subscribed.size).toBe(86)
    await page.goBack()
    await expect.poll(() => seen.subscribed.size).toBe(84)
    expect(seen.chain, 'one snapshot read for all of it').toBe(1)
  })

  test('a failed read keeps the chain, says its time and offers Try again', async ({ page }, info) => {
    await serve(page, { ...OPEN, name: 'read failed', chainState: 'unavailable' })
    await expect(page.locator('[data-strike]')).toHaveCount(21)
    await page.clock.fastForward(6_000)
    await page.getByRole('button', { name: 'Read the option chain again' }).tap()
    await expect(
      page.getByText('The option chain could not be read. Prices keep moving; open interest is as of 10:42:04.')
    ).toBeVisible()
    await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible()
    await expect(page.locator('[data-strike]')).toHaveCount(21)
    const checks = await pageChecks(page)
    expect(checks.small).toEqual([])
    expect(checks.sideways).toBe(false)
    await page.screenshot({ path: info.outputPath('read-failed.png') })
  })

  test('back from sleep: reconnecting from the first frame, real-time again with the ticks', async ({ page }, info) => {
    const { ticks, seen, hold, release, sockets } = await serve(page, OPEN)
    await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
    const hide = (hidden: boolean) =>
      page.evaluate((state) => {
        Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => state })
        document.dispatchEvent(new Event('visibilitychange'))
      }, hidden ? 'hidden' : 'visible')
    // The phone sleeps for 12 minutes: the shared socket closes 5 s after the page hides.
    await hide(true)
    await page.clock.fastForward('12:00')
    // v0.16.0 phone review M2: the page wakes only once that socket has closed. The 5 s are set
    // when the page has taken the hide in, which a busy machine can do after the jump; the page
    // then woke with the socket still signed in, and said "Updated 12m ago" with no
    // "Reconnecting". The wait is for the close itself, never a step of the clock.
    await expect.poll(sockets, { message: 'the socket closes while the page is hidden', timeout: 15_000 }).toBe(0)
    expect(seen.chain, 'nothing is read while the page is hidden').toBe(1)
    // The proxy answers nothing until the waking screen has been read: the new socket signs in
    // and ticks within milliseconds of the wake, and the words below would be gone by the time a
    // slow machine looked for them.
    hold()
    await hide(false)
    await expect(page.getByText(/Reconnecting · updated (12|11)m ago/).first()).toBeVisible()
    await expect(page.locator('[data-feed="live"]')).toHaveCount(0)
    await page.screenshot({ path: info.outputPath('waking.png') })
    release()
    ticks(1)
    await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
    await expect.poll(() => seen.chain, 'the snapshot is read again after the sleep').toBe(2)
  })

  test('the Straddle tab: a tapped strike, its figures, the computed chart, inside the 84 followed', async ({ page }, info) => {
    const { seen, ticks } = await serve(page, OPEN)
    await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
    await page.getByRole('button', { name: 'Straddle at 25,950' }).tap()
    await expect(page.getByRole('tab', { name: 'Straddle' })).toHaveAttribute('aria-selected', 'true')
    await expect(page).toHaveURL(/tab=straddle&strike=25950/)
    const tab = page.locator('[data-straddle-strike="25950"]')
    await expect(tab).toBeVisible()
    const premium = leg(25_950, 'CE').ltp + leg(25_950, 'PE').ltp
    await expect(tab.locator('[data-straddle-premium]')).toHaveText(/^\d{3}\.\d\d$/)
    const shown = Number(await tab.locator('[data-straddle-premium]').textContent())
    expect(Math.abs(shown - premium), 'call + put, within the tape\'s own move').toBeLessThan(0.5)
    await expect(tab.locator('[data-straddle-change]')).toHaveText(/^[+−]\d+\.\d\d · [+−]\d+\.\d%$/)
    await expect(tab.locator('[data-straddle-breakevens]')).toHaveText(/^25,\d{3}\.\d\d and 26,\d{3}\.\d\d$/)
    await expect(tab.getByText('Computed · not tradable')).toBeVisible()
    // The chart: both legs' candles read once each on 5m, then drawn.
    await expect(tab.locator('[data-straddle-chart] canvas').first()).toBeVisible()
    await expect.poll(() => seen.history).toEqual([`${symbolOf(25_950, 'CE')}:5m`, `${symbolOf(25_950, 'PE')}:5m`])
    await expect(tab.locator('[data-chart-state]')).toHaveCount(0)
    // No instrument was added for it, and none while its legs tick.
    expect(seen.subscribed.size, 'the straddle follows nothing new').toBe(84)
    ticks(1)
    ticks(2)
    await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
    expect(seen.subscribed.size).toBe(84)
    expect(seen.chain, 'one snapshot read for all of it').toBe(1)

    const checks = await pageChecks(page)
    expect(checks.sideways, 'no sideways scroll').toBe(false)
    expect(checks.small, 'targets under 48 x 48').toEqual([])
    expect(checks.colourOnly, 'figures told by colour alone').toEqual([])
    expect(await axeFindings(page)).toEqual([])
    await page.screenshot({ path: info.outputPath('straddle-tab.png'), fullPage: true })

    // Another interval reads both legs again; nothing else changes on the socket.
    await tab.getByRole('button', { name: '15m' }).tap()
    await expect.poll(() => seen.history.slice(2)).toEqual([`${symbolOf(25_950, 'CE')}:15m`, `${symbolOf(25_950, 'PE')}:15m`])
    expect(seen.subscribed.size).toBe(84)

    // "Trade the legs" opens the strike sheet, the put first, and sends nothing.
    await tab.getByRole('button', { name: '25,950 put' }).tap()
    const sheet = page.getByRole('dialog', { name: 'NIFTY 25,950' })
    await expect(sheet.getByRole('button', { name: 'Sell PE' })).toBeVisible()
    await expect(sheet.getByText('Edit row')).toBeHidden()
    await page.screenshot({ path: info.outputPath('straddle-legs.png') })
    await page.goBack()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    expect(seen.orders, 'no order was sent').toBe(0)
  })

  test('a far strike\'s straddle follows its two legs while shown (86), never more than 100', async ({ page }) => {
    const { seen } = await serve(page, OPEN, '/options/NFO/NIFTY?tab=straddle&strike=23900')
    const tab = page.locator('[data-straddle-strike="23900"]')
    await expect(tab).toBeVisible()
    await expect(tab.getByText(/a far strike, followed while shown/)).toBeVisible()
    await expect.poll(() => seen.subscribed.size).toBe(86)
    expect(seen.subscribed.get(`NFO:${symbolOf(23_900, 'CE')}`)).toBe('Quote')
    // Its sheet over it: the same two legs, so still 86 (the other expiries cannot be read here).
    await tab.getByRole('button', { name: '23,900 call' }).tap()
    await expect(page.getByRole('dialog', { name: 'NIFTY 23,900' })).toBeVisible()
    expect(seen.subscribed.size).toBeLessThanOrEqual(100)
    await expect.poll(() => seen.subscribed.size).toBe(86)
    await page.goBack()
    await page.getByRole('tab', { name: 'Chain' }).tap()
    await expect.poll(() => seen.subscribed.size).toBe(84)
  })

  test('the cost run: 84 instruments at 5 ticks a second for 10 s, by the main thread\'s own CPU time', async ({ page, browser }, info) => {
    test.skip(!!process.env.CI && !process.env.SD_COST_RUN, QUIET_MACHINE)
    test.slow()
    const { ticks } = await serve(page, OPEN)
    test.skip(await isDevServer(page), 'the cost run measures a production build: vite build, then vite preview')
    await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
    const cost = await costRun(page, browser, info, ticks, () => page.locator('[data-tick]').count())
    expect(cost.ticked, 'the rows followed the tape').toBeGreaterThan(10)
  })

  // M11.1 (v0.26.0): the wide table on a phone drew every strike again for each tick of one leg.
  test('the cost run on the wide table: 51 strikes, their greeks worked out as they tick', async ({ page, browser }, info) => {
    test.skip(!!process.env.CI && !process.env.SD_COST_RUN, QUIET_MACHINE)
    test.slow()
    const { ticks, seen } = await serve(page, { ...OPEN, wide: true }, '/optionchain?exchange=NFO&underlying=NIFTY&wide=1', 'Option Chain')
    test.skip(await isDevServer(page), 'the cost run measures a production build: vite build, then vite preview')
    await expect(page.locator('tr[data-strike]')).toHaveCount(51)
    await expect.poll(() => seen.subscribed.size).toBeGreaterThan(100)
    const cost = await costRun(page, browser, info, ticks, () => page.locator('[data-tick]').count())
    expect(cost.ticked, 'the rows followed the tape').toBeGreaterThan(50)
  })

  test('the cost run on the Straddle tab: the same tape with the computed chart drawing', async ({ page, browser }, info) => {
    test.skip(!!process.env.CI && !process.env.SD_COST_RUN, QUIET_MACHINE)
    test.slow()
    const { ticks, seen } = await serve(page, OPEN, '/options/NFO/NIFTY?tab=straddle')
    test.skip(await isDevServer(page), 'the cost run measures a production build: vite build, then vite preview')
    const tab = page.locator('[data-straddle-strike="25900"]')
    await expect(tab.locator('[data-straddle-chart] canvas').first()).toBeVisible()
    await expect.poll(() => seen.history.length).toBe(2)
    const before = await tab.locator('[data-straddle-premium]').textContent()
    const cost = await costRun(page, browser, info, ticks, async () => {
      ticks(1) // the tape ends where it began: one more step, and the premium must have moved
      await expect(tab.locator('[data-straddle-premium]')).not.toHaveText(before ?? '')
      return 1
    })
    expect(cost.ticked, 'the premium followed the tape').toBe(1)
    expect(seen.subscribed.size, 'still the 84 instruments').toBe(84)
  })
})

// M11.11 (N6.4, N6.5): the F&O build-up board, a view of this page at /options?view=buildup.
const BOARD_PATH = '/options?view=buildup'
const NOT_RECORDED =
  "The last session's open interest was not recorded, so the board shows prices and open interest only."

for (const viewport of [
  { width: 360, height: 800 },
  { width: 800, height: 360 },
]) {
  test.describe(`the build-up board at ${viewport.width} x ${viewport.height}`, () => {
    test.use({ viewport })

    test('market open: every future with its price and open interest, and no state it cannot know', async ({ page }, info) => {
      const { seen } = await serve(page, OPEN, BOARD_PATH, 'Build-up')
      await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
      await expect(page.locator('[data-board-row]')).toHaveCount(BOARD.length)
      // The record ships off: the board says the last session's open interest was not recorded,
      // names no state, and does not call Friday yesterday.
      await expect(page.getByText(NOT_RECORDED)).toBeVisible()
      await expect(page.locator('[data-buildup]')).toHaveCount(0)
      expect(seen.oiRecord, 'one read of the record').toBe(1)
      const first = page.locator('[data-board-row="NFO:STK0124NOV26FUT"]')
      await expect(first).toContainText('STK01 Nov FUT')
      await expect(first).toContainText('₹1,005.95')
      await expect(first).toContainText('−0.40%')
      await expect(first).toContainText('OI 5.0 L')
      // The futures and nothing else: 41 keys in Quote mode on the page's one socket.
      await expect.poll(() => seen.subscribed.size).toBe(BOARD.length)
      expect([...seen.subscribed.values()].every((mode) => mode === 'Quote')).toBe(true)
      expect(seen.futures, 'one read of the list').toBe(1)
      expect(seen.chain, 'no chain is read for the futures').toBe(0)

      const checks = await pageChecks(page)
      expect(checks.sideways, 'no sideways scroll').toBe(false)
      expect(checks.targets, 'targets measured').toBeGreaterThan(80)
      expect(checks.small, 'targets under 48 x 48').toEqual([])
      expect(checks.figures, 'up and down figures read').toBeGreaterThan(20)
      expect(checks.colourOnly, 'figures told by colour alone').toEqual([])
      expect(await axeFindings(page)).toEqual([])
      await page.screenshot({ path: info.outputPath('buildup-futures.png'), fullPage: true })
    })

    test('the record kept: each future\'s state in words with its arrows, and the session named', async ({ page }, info) => {
      const { seen } = await serve(page, { ...OPEN, record: 'kept' }, BOARD_PATH, 'Build-up')
      await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
      await expect(page.locator('[data-board-row]')).toHaveCount(BOARD.length)
      // Monday measures from Friday's close: the session is named, never called yesterday.
      await expect(page.locator('[data-buildup-record="ok"]')).toHaveText('OI change since Fri 13 Nov, 15:50')
      // v0.26.0: the rest is behind the info button, so the list starts high on the screen.
      const meaning = page.getByRole('button', { name: 'What the states mean' })
      if (viewport.width < viewport.height) {
        const first = (await page.locator('[data-board-row]').first().boundingBox()) as DOMRect
        // 274 px as drawn on 23 Dec 2026; three lines of words and a row of help made it about 410.
        expect(first.y, 'the first row starts high on the screen').toBeLessThan(290)
      }
      await meaning.tap()
      const help = page.getByRole('list', { name: 'What the states mean' })
      await expect(help).toContainText('Upstox sends OI in steps, not with every trade.')
      await expect(help).toContainText('never while a finger is on it')
      await meaning.tap()
      await expect(help).toHaveCount(0)
      for (const state of ['long_buildup', 'short_buildup', 'short_covering', 'long_unwinding']) {
        const tag = page.locator(`[data-board-row] [data-buildup="${state}"]`).first()
        await expect(tag).toBeVisible()
        await expect(tag.locator('[data-direction]')).toHaveCount(2)
      }
      await expect(page.locator('[data-board-row="NFO:STK0424NOV26FUT"] [data-buildup]')).toContainText('Long build-up')
      await expect(page.locator('[data-board-row="NFO:STK0324NOV26FUT"] [data-buildup]')).toContainText('Short covering')
      await expect(page.locator('[data-board-row="NFO:STK0224NOV26FUT"] [data-buildup]')).toContainText('No clear build-up')
      await expect(page.locator('[data-board-row="NFO:STK0424NOV26FUT"]')).toContainText('+5.0%')
      // The chips count the rows' own states, and a chip shows only its state.
      const counted = await page.locator('[data-board-row] [data-buildup="short_covering"]').count()
      expect(counted).toBeGreaterThan(0)
      await page.getByRole('button', { name: `Short covering ${counted}` }).tap()
      await expect(page.locator('[data-board-row]')).toHaveCount(counted)
      expect(seen.oiRecord, 'one read of the record, none on a timer').toBe(1)
      expect(seen.orders, 'no order call').toBe(0)

      const checks = await pageChecks(page)
      expect(checks.sideways, 'no sideways scroll').toBe(false)
      expect(checks.small, 'targets under 48 x 48').toEqual([])
      expect(checks.colourOnly, 'figures told by colour alone').toEqual([])
      expect(await axeFindings(page)).toEqual([])
      await page.screenshot({ path: info.outputPath('buildup-recorded.png'), fullPage: true })
    })

    test('by strike for NIFTY: each state in words with its arrows, counted in the chips', async ({ page }, info) => {
      await serve(page, OPEN, `${BOARD_PATH}&of=NIFTY`, 'Build-up')
      await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
      await expect(page.getByText(/NIFTY options · 17 Nov · 1d/)).toBeVisible()
      const rows = page.locator('[data-board-row]')
      await expect(rows).toHaveCount(82)
      // The made-up chain holds all four states; each is read as text, with two arrows beside it.
      for (const state of ['long_buildup', 'short_buildup', 'short_covering', 'long_unwinding']) {
        const tag = page.locator(`[data-buildup="${state}"]`).first()
        await expect(tag).toBeVisible()
        await expect(tag.locator('[data-direction]')).toHaveCount(2)
      }
      await expect(page.locator('[data-buildup="long_buildup"]').first()).toContainText('Long build-up')
      await expect(page.locator('[data-buildup="short_covering"]').first()).toContainText('Short covering')
      // The chips' counts are the rows' own, and a chip shows only its state.
      const counted = await page.locator('[data-buildup="short_covering"]').count()
      const chip = page.getByRole('button', { name: `Short covering ${counted}` })
      await chip.tap()
      await expect(rows).toHaveCount(counted)
      await expect(page).toHaveURL(/state=short_covering/)

      const checks = await pageChecks(page)
      expect(checks.sideways, 'no sideways scroll').toBe(false)
      expect(checks.small, 'targets under 48 x 48').toEqual([])
      expect(checks.colourOnly, 'figures told by colour alone').toEqual([])
      expect(await axeFindings(page)).toEqual([])
      await page.screenshot({ path: info.outputPath('buildup-strikes.png'), fullPage: true })
    })
  })
}

test.describe('the build-up board and the daily record', () => {
  test('a missed session is named and nothing is measured from the older record', async ({ page }) => {
    const { seen } = await serve(page, { ...OPEN, record: 'missed' }, BOARD_PATH, 'Build-up')
    await expect(page.locator('[data-board-row]')).toHaveCount(BOARD.length)
    await expect(page.locator('[data-buildup-record="missed"]')).toHaveText(
      "Fri 13 Nov's record is missing, so the board shows prices and open interest only. OI change returns after the next recorded close."
    )
    await expect(page.locator('[data-buildup]')).toHaveCount(0)
    expect(seen.oiRecord).toBe(1)
  })
})

test.describe('the build-up board when it cannot be real-time', () => {
  test('market closed: says so, never Real-time, and still no state', async ({ page }) => {
    await serve(page, { name: 'closed', clock: '2026-11-16T16:10:00+05:30', feed: 'ticks', marketOpen: false }, BOARD_PATH, 'Build-up')
    await expect(page.getByText('Market closed').first()).toBeVisible()
    await expect(page.locator('[data-feed="live"]')).toHaveCount(0)
    await expect(page.locator('[data-board-row]')).toHaveCount(BOARD.length)
    await expect(page.getByText(NOT_RECORDED)).toBeVisible()
    const checks = await pageChecks(page)
    expect(checks.sideways, 'no sideways scroll').toBe(false)
    expect(checks.small, 'targets under 48 x 48').toEqual([])
  })

  test('feed down: connecting, never Real-time, the rows without a figure', async ({ page }) => {
    await serve(page, { name: 'down', clock: '2026-11-16T10:42:05+05:30', feed: 'down', marketOpen: true }, BOARD_PATH, 'Build-up')
    await expect(page.getByText(/Connecting|Reconnecting/).first()).toBeVisible()
    await expect(page.locator('[data-feed="live"]')).toHaveCount(0)
    await expect(page.locator('[data-board-row]')).toHaveCount(BOARD.length)
    await expect(page.locator('[data-board-row]').first()).toContainText('not available')
  })

  test('the Upstox login lapsed: nothing is read and nothing is followed', async ({ page }) => {
    const { seen } = await serve(
      page,
      { name: 'lapsed', clock: '2026-11-16T07:30:00+05:30', feed: 'ticks', marketOpen: false, lapsed: true },
      BOARD_PATH,
      'Build-up'
    )
    await expect(page.getByText(/Upstox is not logged in today, so there are no prices\./)).toBeVisible()
    await expect(page.locator('[data-board-row]')).toHaveCount(0)
    expect(seen.futures).toBe(0)
    expect(seen.subscribed.size).toBe(0)
  })
})

test.describe('the build-up board and the pages around it', () => {
  test('the chain header\'s Build-up chip opens it, and leaving lets its futures go', async ({ page }) => {
    const { seen } = await serve(page, OPEN)
    await expect.poll(() => seen.subscribed.size).toBe(84)
    await page.getByRole('link', { name: 'Build-up' }).tap()
    await expect(page.getByRole('heading', { level: 1, name: 'Build-up' })).toBeVisible()
    await expect(page.locator('[data-board-row]')).toHaveCount(BOARD.length)
    // The chain's window is let go and the futures followed: 41, the board's own.
    await expect.poll(() => seen.subscribed.size).toBe(BOARD.length)
    await page.getByRole('link', { name: 'Option chain' }).tap()
    await expect(page.getByRole('heading', { level: 1, name: 'NIFTY' })).toBeVisible()
    await expect.poll(() => [...seen.subscribed.keys()].filter((key) => key.includes('STK'))).toEqual([])
    await expect.poll(() => seen.subscribed.size, { timeout: 15_000 }).toBe(84)
  })

  test('a row opens its chart address on a tap, and More opens the symbol sheet without an order', async ({ page }) => {
    const { seen } = await serve(page, OPEN, BOARD_PATH, 'Build-up')
    const row = page.locator('[data-board-row="NFO:STK0124NOV26FUT"]')
    await expect(row.getByRole('link')).toHaveAttribute('href', '/chart/NFO/STK0124NOV26FUT')
    await row.getByRole('button', { name: 'More for STK01 Nov FUT' }).tap()
    const sheet = page.getByRole('dialog')
    await settled(page, sheet)
    await expect(sheet).toContainText('STK01')
    await page.goBack()
    await expect(sheet).toHaveCount(0)
    expect(seen.orders, 'no order call').toBe(0)
  })
})

// v0.22.0 phone review M2: at 320 px with Larger text the leg sheet's title read "NIFTY 2590...":
// the strike's last digit and CE or PE were cut. The title now takes a second line.
for (const larger of [false, true]) {
  test.describe(`the option leg sheet at 320 x 640${larger ? ', Larger text' : ''} (v0.22.0 M2)`, () => {
    test.use({ viewport: { width: 320, height: 640 } })

    test('its title is whole: the strike and CE or PE are never cut', async ({ page }, info) => {
      if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      const { seen } = await serve(page, OPEN)
      await page.locator('[data-strike="25900"] [data-leg="PE"]').tap()
      const strike = page.getByRole('dialog', { name: 'NIFTY 25,900' })
      await settled(page, strike)
      await strike.getByRole('button', { name: 'PE: chart, alert, depth' }).tap()
      const leg = page.getByRole('dialog', { name: 'NIFTY 25900 PE' })
      await settled(page, leg)
      const drawn = await leg.getByRole('heading', { name: 'NIFTY 25900 PE' }).evaluate((title) => {
        const range = document.createRange()
        range.selectNodeContents(title)
        const box = title.getBoundingClientRect()
        const rects = [...range.getClientRects()]
        return {
          lines: new Set(rects.map((each) => Math.round(each.top))).size,
          past: rects.filter((each) => each.right > box.right + 1 || each.bottom > box.bottom + 2).length,
          wide: title.scrollWidth - title.clientWidth,
          ellipsis: getComputedStyle(title).textOverflow === 'ellipsis' && getComputedStyle(title).whiteSpace === 'nowrap',
        }
      })
      await page.screenshot({ path: info.outputPath('leg-sheet.png') })
      expect(drawn.past, 'parts of the title outside its box').toBe(0)
      expect(drawn.wide, 'the title is not wider than its box').toBeLessThanOrEqual(1)
      expect(drawn.lines).toBeLessThanOrEqual(2)
      expect(drawn.ellipsis, 'the title is not cut to one line').toBe(false)
      const checks = await pageChecks(page, '[role="dialog"]')
      expect(checks.sideways, 'no sideways scroll').toBe(false)
      expect(checks.small, 'targets under 48 x 48 in the leg sheet').toEqual([])
      expect(seen.orders, 'no order was sent').toBe(0)
    })
  })
}

// v0.16.0 phone review H2: with Larger text the option ticket read "Total qty: 6" for 65 and its
// Shares button was cut by the ticket's edge. Opened from the strike sheet; nothing is sent. On
// the phone's side too (v0.17.0 verification V5: the title, the longest with an option's symbol).
for (const { viewport, larger } of [
  { viewport: { width: 360, height: 800 }, larger: true },
  { viewport: { width: 320, height: 640 }, larger: false },
  { viewport: { width: 320, height: 640 }, larger: true },
  { viewport: { width: 640, height: 320 }, larger: false },
  { viewport: { width: 640, height: 320 }, larger: true },
  { viewport: { width: 800, height: 360 }, larger: false },
  { viewport: { width: 800, height: 360 }, larger: true },
]) {
  const size = `${viewport.width} x ${viewport.height}${larger ? ', Larger text' : ''}`
  test.describe(`the option ticket at ${size}`, () => {
    test.use({ viewport })

    test('the lot, the total and both quantity units whole', async ({ page }, info) => {
      if (larger)
        await page.addInitScript(() => {
          localStorage.setItem('sudarshan-text', 'large')
          localStorage.setItem('sudarshan-density', 'compact')
        })
      const { seen } = await serve(page, OPEN)
      await page.locator('[data-strike="25900"] [data-leg="CE"]').tap()
      const sheet = page.getByRole('dialog', { name: 'NIFTY 25,900' })
      await settled(page, sheet)
      await sheet.getByRole('button', { name: 'Buy CE' }).tap()
      const ticket = page.getByRole('dialog').filter({ hasText: 'NIFTY17NOV2625900CE' })
      await settled(page, ticket)
      await expect(ticket.getByText('Total qty: 65', { exact: true })).toBeVisible()
      await expect(ticket.getByTestId('ticket-summary')).toHaveText(/^BUY 65 \(1 lot\) NIFTY 25,900 CE · 17 Nov · /)
      for (const unit of ['Lots', 'Shares']) {
        const box = (await ticket.getByRole('button', { name: unit, exact: true }).boundingBox()) as DOMRect
        expect(box.width, `${unit} is a 48 dp target`).toBeGreaterThanOrEqual(47.5)
        expect(box.height, `${unit} is a 48 dp target`).toBeGreaterThanOrEqual(47.5)
      }
      await page.screenshot({ path: info.outputPath('ticket.png') })
      expect(await ticketCuts(ticket), 'parts of the ticket that are cut').toEqual([])
      const checks = await pageChecks(page, '[role="dialog"]')
      expect(checks.sideways, 'no sideways scroll').toBe(false)
      expect(seen.orders, 'no order was sent').toBe(0)
    })
  })
}

test.describe('the payoff of what is held (N11.2)', () => {
  test('at 360 x 800: the figures, the line, real-time with ticks, and 12 instruments followed', async ({ page }, info) => {
    const { seen } = await serve(page, OPEN, PAYOFF_PATH, PAYOFF_HEADING)
    await expect(page.getByRole('heading', { name: 'At expiry (Tue 17 Nov)' })).toBeVisible()
    await expect(page.getByText('25,944.20').first()).toBeVisible()
    await expect(page.getByText('₹3,627.00')).toBeVisible()
    await expect(page.getByText('₹2,873.00')).toBeVisible()
    await expect(page.locator('[data-feed="live"]').first()).toBeVisible()
    await expect(page.locator('[data-line="expiry"]')).toHaveCount(1)
    await expect(page.locator('[data-line="today"]')).toHaveCount(1)
    // Two strikes either side of the money (ten legs), the future, and the spot in LTP mode.
    await expect.poll(() => seen.subscribed.size).toBe(12)
    expect(seen.subscribed.get('NSE_INDEX:NIFTY')).toBe('LTP')
    expect(seen.positions, 'one read of the book').toBe(1)
    expect(seen.chain, 'one read of the chain').toBe(1)
    expect(seen.orders).toBe(0)

    const checks = await pageChecks(page)
    expect(checks.sideways, 'no sideways scroll').toBe(false)
    expect(checks.small, 'targets under 48 x 48').toEqual([])
    expect(checks.figures, 'signed figures read').toBeGreaterThan(0)
    expect(checks.colourOnly, 'figures told by colour alone').toEqual([])
    expect(await axeFindings(page)).toEqual([])
    // The figures stand in the app's text face with tabular digits, never the display face.
    const face = await page.locator('dl dd').first().evaluate((el) => {
      const style = getComputedStyle(el)
      return { family: style.fontFamily, numeric: style.fontVariantNumeric }
    })
    expect(face.family).not.toMatch(/Khand/)
    expect(face.numeric).toContain('tabular-nums')
    await page.screenshot({ path: info.outputPath('payoff-held.png'), fullPage: true })
  })

  test('a finger on the line reads a price and does not scroll the page', async ({ page }) => {
    await page.setViewportSize({ width: 360, height: 480 })
    await serve(page, OPEN, PAYOFF_PATH, PAYOFF_HEADING)
    const chart = page.locator('[data-payoff-chart]')
    await chart.scrollIntoViewIfNeeded()
    const before = await page.evaluate(() => window.scrollY)
    const box = (await chart.boundingBox()) as { x: number; y: number; width: number; height: number }
    const touch = await page.context().newCDPSession(page)
    const at = (x: number, y: number) => [{ x: Math.round(x), y: Math.round(y) }]
    await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: at(box.x + 20, box.y + 40) })
    for (let step = 1; step <= 8; step += 1)
      await touch.send('Input.dispatchTouchEvent', {
        type: 'touchMove',
        touchPoints: at(box.x + 20 + step * 30, box.y + 40 + step * 12),
      })
    await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
    await expect(page.locator('[data-payoff-read="price"]')).toContainText(/^At [\d,]+\.\d\d: /)
    expect(await page.evaluate(() => window.scrollY), 'the page did not move').toBe(before)
  })

  for (const size of [
    { name: '320 px', width: 320, height: 640 },
    { name: 'on its side', width: 800, height: 360 },
  ])
    test(`${size.name}: nothing runs off the side and every target is 48 dp`, async ({ page }, info) => {
      await page.setViewportSize({ width: size.width, height: size.height })
      await serve(page, OPEN, PAYOFF_PATH, PAYOFF_HEADING)
      await expect(page.locator('[data-line="expiry"]')).toHaveCount(1)
      const checks = await pageChecks(page)
      expect(checks.sideways, 'no sideways scroll').toBe(false)
      expect(checks.small, 'targets under 48 x 48').toEqual([])
      const chart = (await page.locator('[data-payoff-chart]').boundingBox()) as { x: number; width: number }
      expect(chart.x + chart.width).toBeLessThanOrEqual(size.width)
      await page.screenshot({ path: info.outputPath(`payoff-${size.width}.png`), fullPage: true })
    })

  test('market closed: says so and never Real-time; the expiry line still stands', async ({ page }) => {
    await serve(page, { name: 'closed', clock: '2026-11-16T16:10:00+05:30', feed: 'ticks', marketOpen: false }, PAYOFF_PATH, PAYOFF_HEADING)
    await expect(page.getByText('Market closed').first()).toBeVisible()
    await expect(page.locator('[data-feed="live"]')).toHaveCount(0)
    await expect(page.locator('[data-line="expiry"]')).toHaveCount(1)
    await expect(page.getByText('₹3,627.00')).toBeVisible()
  })

  test('feed down: connecting, never Real-time, and no line for today claimed from old prices', async ({ page }) => {
    await serve(page, { name: 'down', clock: '2026-11-16T10:42:05+05:30', feed: 'down', marketOpen: true }, PAYOFF_PATH, PAYOFF_HEADING)
    await expect(page.getByText(/Connecting|Reconnecting/).first()).toBeVisible()
    await expect(page.locator('[data-feed="live"]')).toHaveCount(0)
    await expect(page.getByText('₹3,627.00')).toBeVisible()
  })
})

test.describe('the payoff of picked legs: margin, and Trade the legs (N11.3)', () => {
  test('one margin read for both legs; the tickets open one by one, the bought leg first, and send nothing', async ({ page }, info) => {
    const marginAsked = page.waitForRequest((request) => new URL(request.url()).pathname === '/api/v1/margin')
    const { seen, ticks } = await serve(page, OPEN, PICKS_PATH, PAYOFF_HEADING)
    await expect(page.getByText('Picked legs, at their last prices')).toBeVisible()
    await expect(page.locator('[data-payoff-margin="read"]')).toHaveText(
      'Margin for all legs together ₹48,200.00 · available ₹1,20,000.00'
    )
    expect(seen.margins, 'one read for the list').toBe(1)
    // Ticks move the legs' prices; the margin is not asked again for them.
    for (let step = 1; step <= 5; step += 1) ticks(step)
    await page.clock.fastForward(2_000)
    expect(seen.margins, 'no read on a tick').toBe(1)
    // v0.25.0: one read of the book, so each leg is priced in the product its ticket opens with:
    // the made-up book holds both legs in NRML.
    expect(seen.positions, 'one read of the book').toBe(1)
    const asked = (await marginAsked).postDataJSON() as { positions: Array<{ symbol: string; product: string }> }
    expect(asked.positions.map((row) => `${row.symbol} ${row.product}`)).toEqual([
      'NIFTY17NOV2626000CE NRML',
      'NIFTY17NOV2625900CE NRML',
    ])

    await page.getByRole('button', { name: 'Trade the legs' }).tap()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    const checks = await pageChecks(page)
    expect(checks.sideways, 'no sideways scroll').toBe(false)
    expect(checks.small, 'targets under 48 x 48').toEqual([])
    expect(await axeFindings(page)).toEqual([])
    await page.screenshot({ path: info.outputPath('payoff-trade.png'), fullPage: true })

    await page.getByRole('button', { name: 'Open the ticket: Buy 1 x 25,900 CE' }).tap()
    const ticket = page.getByRole('dialog').filter({ hasText: 'NIFTY17NOV2625900CE' })
    await expect(ticket).toBeVisible()
    expect(await ticketCuts(ticket), 'parts of the ticket that are cut').toEqual([])
    // Back closes the ticket and stays on the payoff: that leg is skipped, nothing was sent.
    await page.goBack()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(page.locator('[data-trade-state="skipped"]')).toContainText('Skipped: no order sent')
    await expect(page.getByRole('button', { name: 'Open the ticket: Sell 1 x 26,000 CE' })).toBeVisible()
    expect(seen.orders, 'no order was sent').toBe(0)
  })

  // v0.23.0 review H1: the Place is cut with no answer, as a timeout is; the order may have
  // reached Upstox. It read "Skipped: no order sent" and offered the sold leg.
  for (const size of [
    { name: '360 x 800', width: 360, height: 800, larger: false },
    { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
  ])
    test(`${size.name}: a Place that got no answer reads Not confirmed, and the next leg waits`, async ({ page }, info) => {
      await page.setViewportSize({ width: size.width, height: size.height })
      if (size.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      const { seen } = await serve(page, OPEN, PICKS_PATH, PAYOFF_HEADING)
      let cut = 0
      await page.route('**/api/v1/placeorder', (route) => {
        cut += 1
        return route.abort('timedout')
      })
      await page.getByRole('button', { name: 'Trade the legs' }).tap()
      await page.getByRole('button', { name: 'Open the ticket: Buy 1 x 25,900 CE' }).tap()
      const ticket = page.getByRole('dialog').filter({ hasText: 'NIFTY17NOV2625900CE' })
      await expect(ticket).toBeVisible()
      await page.clock.runFor(600)
      await ticket.getByRole('button', { name: 'Place BUY Order' }).tap()
      // The ticket closes by itself, and the leg says what is known.
      await expect(page.getByRole('dialog')).toHaveCount(0)
      const leg = page.locator('[data-trade-state="unconfirmed"]')
      await expect(leg).toContainText('Not confirmed: check Orders before placing this leg again')
      await expect(page.getByText(/Skipped/)).toHaveCount(0)
      await expect(page.getByText('timeout exceeded')).toHaveCount(0)
      await expect(page.getByRole('button', { name: /Open the ticket/ })).toHaveCount(0)
      await expect(page.locator('[data-trade-unsure]')).toContainText(
        'Buy 1 x 25,900 CE is not confirmed: it may have reached Upstox. Check Orders before the next leg.'
      )
      const checks = await pageChecks(page)
      expect(checks.sideways, 'no sideways scroll').toBe(false)
      expect(checks.small, 'targets under 48 x 48').toEqual([])
      await page.screenshot({ path: info.outputPath(`payoff-trade-unconfirmed-${size.width}.png`), fullPage: true })
      await page.getByRole('button', { name: 'I have checked Orders: go on' }).tap()
      await expect(page.getByRole('button', { name: 'Open the ticket: Sell 1 x 26,000 CE' })).toBeVisible()
      // The button that ends the run is not the word for a stop order (review L2).
      await expect(page.getByRole('button', { name: 'Stop', exact: true })).toHaveCount(0)
      await page.getByRole('button', { name: 'End run' }).tap()
      // A second run says what the first may have placed (review M3).
      await expect(page.locator('[data-trade-earlier]')).toContainText(/Buy 1 x 25,900 CE was sent at \d\d:\d\d, not confirmed/)
      expect(cut, 'Place was sent once').toBe(1)
      expect(seen.orders, 'and nothing else was').toBe(0)
    })

  test('at 320 px the margin line and the legs wrap whole', async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 640 })
    await serve(page, OPEN, PICKS_PATH, PAYOFF_HEADING)
    await expect(page.locator('[data-payoff-margin="read"]')).toBeVisible()
    await page.getByRole('button', { name: 'Trade the legs' }).tap()
    const checks = await pageChecks(page)
    expect(checks.sideways, 'no sideways scroll').toBe(false)
    expect(checks.small, 'targets under 48 x 48').toEqual([])
  })
})

/**
 * M11.7: every picked leg from one confirmation. The server's route is answered here with what it
 * says of a set (sudarshan/books/legs.py): nothing is placed anywhere.
 */
test.describe('the picked legs placed together (M11.7)', () => {
  const BOUGHT = 'NIFTY17NOV2625900CE'
  const SOLD = 'NIFTY17NOV2626000CE'
  const told = (request: string, sold: string, more: Record<string, unknown>) => ({
    status: 'success',
    request,
    book: 'live',
    at: Date.parse(OPEN.clock) / 1000,
    done: true,
    stopped: '',
    stopped_at: null,
    legs: [
      { exchange: 'NFO', symbol: BOUGHT, action: 'BUY', quantity: 65, product: 'MIS', pricetype: 'MARKET', price: 0, state: 'filled', orderid: '1', filled: 65, average: 102.4, over: true, said: '' },
      { exchange: 'NFO', symbol: SOLD, action: 'SELL', quantity: 65, product: 'MIS', pricetype: 'MARKET', price: 0, state: sold, orderid: '2', filled: 0, average: 0, over: sold === 'refused', said: sold === 'refused' ? 'UDAPI1150: Margin is short by \u20b912,450.00 for this order' : '' },
    ],
    ...more,
  })

  test('off, as it ships, the payoff offers the tickets alone', async ({ page }) => {
    await serve(page, OPEN, PICKS_PATH, PAYOFF_HEADING)
    await expect(page.getByRole('button', { name: 'Trade the legs' })).toBeVisible()
    await expect(page.getByRole('button', { name: /together/ })).toHaveCount(0)
  })

  for (const size of [
    { name: '360 x 800', width: 360, height: 800, larger: false },
    { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
  ])
    test(`${size.name}: one confirmation says it all, one tap asks once, and a set that stops offers the Exit`, async ({ page }, info) => {
      await page.setViewportSize({ width: size.width, height: size.height })
      if (size.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      const held: Array<Record<string, unknown>> = []
      const { seen } = await serve(page, { ...OPEN, legsTogether: 'on', held }, PICKS_PATH, PAYOFF_HEADING)
      const asked: Array<Record<string, unknown>> = []
      const exits: Array<Record<string, unknown>> = []
      let answer: (() => Promise<void>) | null = null
      await page.route('**/sudarshan/books/api/legs', (route) => {
        asked.push(route.request().postDataJSON() as Record<string, unknown>)
        const request = String(asked[0].request)
        answer = () =>
          route.fulfill({ json: told(request, 'refused', { stopped: 'refused', stopped_at: 1 }) })
      })
      await page.route('**/sudarshan/books/api/legs/*', (route) =>
        route.fulfill({ json: told(String(asked[0]?.request), 'sending', { done: false }) })
      )
      await page.route('**/close_position', (route) => {
        exits.push(route.request().postDataJSON() as Record<string, unknown>)
        return route.fulfill({ json: { status: 'success', message: 'Exit sent', orderid: '3' } })
      })

      const open = page.getByRole('button', { name: 'Place all 2 legs together' })
      await expect(page.locator('[data-payoff-margin="read"]')).toBeVisible()
      await open.tap()
      const sheet = page.getByRole('dialog', { name: 'Place 2 legs together?' })
      await settled(page, sheet)
      // The bought leg is first, though the sold one was picked first.
      await expect(sheet.locator('[data-set-review]').nth(0)).toContainText('1. Buy 1 x 25,900 CE')
      await expect(sheet.locator('[data-set-review]').nth(1)).toContainText('2. Sell 1 x 26,000 CE')
      await expect(sheet.locator('[data-set-review]').nth(0)).toContainText('At market')
      await expect(sheet.locator('[data-payoff-margin="read"]')).toContainText('₹48,200.00')
      await expect(sheet).toContainText('No sold leg goes until every bought one has filled.')
      const check = async (scope: string, what: string) => {
        const checks = await pageChecks(page, scope)
        expect(checks.sideways, `${what}: no sideways scroll`).toBe(false)
        expect(checks.small, `${what}: targets under 48 x 48`).toEqual([])
        expect(await axeFindings(page, scope), what).toEqual([])
      }
      await check('[role="dialog"]', 'the confirmation')
      await page.screenshot({ path: info.outputPath(`legs-confirm-${size.width}.png`) })
      // Limit prices: a field each, 48 px tall, inside the sheet.
      await sheet.getByRole('radio', { name: /^Limit/ }).check({ force: true })
      for (const name of ['Limit price for Buy 1 x 25,900 CE', 'Limit price for Sell 1 x 26,000 CE']) {
        const box = await sheet.getByLabel(name).boundingBox()
        expect(box?.height ?? 0, name).toBeGreaterThanOrEqual(47.5)
        expect((box?.x ?? 0) + (box?.width ?? 0), name).toBeLessThanOrEqual(size.width)
      }
      await check('[role="dialog"]', 'the limit prices')
      await page.screenshot({ path: info.outputPath(`legs-limit-${size.width}.png`) })
      await sheet.getByRole('radio', { name: /^Market/ }).check({ force: true })
      expect(asked, 'nothing is asked before the tap').toEqual([])

      await sheet.getByRole('button', { name: 'Place 2 legs' }).tap()
      await expect(page.getByRole('dialog')).toHaveCount(0)
      await expect(page.locator('[data-legs-run="placing"]')).toBeVisible()
      // Each leg as it goes, while the answer is on its way.
      await expect(page.locator('[data-set-state="filled"]')).toContainText('Filled at ₹102.40')
      await expect(page.locator('[data-set-state="sending"]')).toContainText('Sell 1 x 26,000 CE')
      await check('main', 'placing')
      held.push({ symbol: BOUGHT, exchange: 'NFO', product: 'MIS', quantity: 65, average_price: 102.4, ltp: 0, pnl: 0, pnlpercent: 0 })
      await (answer as unknown as () => Promise<void>)()
      await expect(page.locator('[data-set-end="refused"]')).toHaveText(
        'Stopped: Sell 1 x 26,000 CE was refused, so nothing after it was sent.'
      )
      await expect(page.locator('[data-set-state="refused"]')).toContainText('Refused: Margin is short by ₹12,450.00 for this order')
      await expect(page.getByText('UDAPI')).toHaveCount(0)
      expect(asked, 'asked once').toHaveLength(1)
      expect(asked[0]).toMatchObject({ mode: 'live', again: false })
      expect((asked[0].legs as Array<{ symbol: string; action: string }>).map((leg) => `${leg.action} ${leg.symbol}`)).toEqual([
        `BUY ${BOUGHT}`,
        `SELL ${SOLD}`,
      ])
      // What filled is offered its Exit; nothing is sent until he says so.
      const exit = page.getByRole('button', { name: 'Exit NIFTY 25,900 CE: sell 65' })
      await expect(exit).toBeVisible()
      await exit.scrollIntoViewIfNeeded()
      await check('main', 'stopped')
      await page.screenshot({ path: info.outputPath(`legs-stopped-${size.width}.png`), fullPage: true })
      expect(exits).toEqual([])
      await exit.tap()
      const question = page.getByRole('dialog', { name: 'Exit NIFTY 25,900 CE?' })
      await settled(page, question)
      await expect(question).toContainText('Sells 65 (MIS) at market price to close this position.')
      await check('[role="dialog"]', 'the exit question')
      await question.getByRole('button', { name: 'Exit', exact: true }).tap()
      await expect(page.getByRole('button', { name: 'Exit sent: NIFTY 25,900 CE' })).toBeDisabled()
      expect(exits).toEqual([{ symbol: BOUGHT, exchange: 'NFO', product: 'MIS', expected_mode: 'live' }])
      expect(seen.orders, 'no order of its own').toBe(0)
    })

  test('Back closes the confirmation, stays on the payoff and asks nothing', async ({ page }) => {
    await serve(page, { ...OPEN, legsTogether: 'on', held: [] }, PICKS_PATH, PAYOFF_HEADING)
    let asked = 0
    await page.route('**/sudarshan/books/api/legs', (route) => {
      asked += 1
      return route.abort()
    })
    await page.getByRole('button', { name: 'Place all 2 legs together' }).tap()
    await settled(page, page.getByRole('dialog', { name: 'Place 2 legs together?' }))
    await page.goBack()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(page.getByRole('heading', { level: 1, name: PAYOFF_HEADING })).toBeVisible()
    expect(asked).toBe(0)
  })
})

test.describe('picked legs on the Chain tab: a side and lots, and Payoff (N11.4)', () => {
  const PICKS = '/options/NFO/NIFTY?picks=NFO:NIFTY17NOV2625900CE*1,NFO:NIFTY17NOV2626000CE*1'

  // v0.23.0 review H3 and M2. The bar stuck at the very top, under the app bar, and the cases
  // below passed because Playwright scrolls a chip into view before it taps. Here nothing is
  // scrolled for the check: what is at each target's own centre must be that target.
  // v0.24.0 review L6: below 360 px with Larger text the bar folds to one line (how many legs,
  // Chart, Payoff and Clear), 54.5 px where it took 112.8, and a tap on the count shows the chips.
  for (const size of [
    { name: '360 x 800', width: 360, height: 800, larger: false, folds: false },
    { name: '360 x 800 with Larger text', width: 360, height: 800, larger: true, folds: false },
    { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true, folds: true },
  ])
    test(`${size.name}: the picked bar sticks below the app bar, its chips and actions whole at their own centres${size.folds ? ', folded to one line until its count is tapped' : ''}`, async ({ page }, info) => {
      await page.setViewportSize({ width: size.width, height: size.height })
      if (size.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page, OPEN, PICKS)
      await expect(page.locator('[data-pick-chip]')).toHaveCount(2)
      // The chain opens scrolled to the money; scroll further so the bar is surely stuck.
      await page.evaluate(() => window.scrollBy(0, 400))
      await page.clock.runFor(300)
      const read = () =>
        page.evaluate(() => {
          // The app bar is the last thing in the app's sticky header: its bottom is the header's.
          const header = document.querySelector('nav') as HTMLElement
          const bar = document.querySelector('[data-picked-bar]') as HTMLElement
          const headerBottom = header.getBoundingClientRect().bottom
          const box = bar.getBoundingClientRect()
          // What is drawn: a folded bar keeps its chips, hidden.
          const targets = [
            ...bar.querySelectorAll<HTMLElement>('[data-pick-chip], :scope > div > button, :scope > div > a'),
          ].filter((el) => el.getClientRects().length > 0)
          return {
            scrolled: window.scrollY,
            headerBottom,
            top: box.top,
            height: box.height,
            targets: targets.map((el) => {
              const r = el.getBoundingClientRect()
              const at = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)
              // Every corner of the target, a pixel inside it, is the target too: none of it is covered.
              const corners = [
                [r.left + 1, r.top + 1],
                [r.right - 1, r.top + 1],
                [r.left + 1, r.bottom - 1],
                [r.right - 1, r.bottom - 1],
              ].every(([x, y]) => {
                const hit = document.elementFromPoint(x, y)
                return hit !== null && (hit === el || el.contains(hit) || bar.contains(hit))
              })
              return {
                name: (el.textContent ?? '').replace(/\s+/g, ' ').trim(),
                centre: at !== null && (at === el || el.contains(at)),
                corners,
                top: r.top,
                right: r.right,
                width: r.width,
                height: r.height,
                cut: el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1,
              }
            }),
          }
        })
      const check = (found: Awaited<ReturnType<typeof read>>) => {
        expect(found.scrolled, 'the page is scrolled').toBeGreaterThan(100)
        expect(found.top, 'the bar is below the app bar').toBeGreaterThanOrEqual(found.headerBottom - 0.5)
        expect(found.top, 'and stuck right under it').toBeLessThan(found.headerBottom + 2)
        for (const each of found.targets) {
          expect(each.centre, `${each.name}: what is at its centre is itself`).toBe(true)
          expect(each.corners, `${each.name}: no corner is covered`).toBe(true)
          expect(each.top, `${each.name}: below the app bar`).toBeGreaterThanOrEqual(found.headerBottom - 0.5)
          expect(each.right, `${each.name}: inside the screen`).toBeLessThanOrEqual(size.width)
          expect(each.height, `${each.name}: 48 px tall`).toBeGreaterThanOrEqual(48)
          expect(each.width, `${each.name}: 48 px wide`).toBeGreaterThanOrEqual(48)
          expect(each.cut, `${each.name}: its words are whole`).toBe(false)
        }
      }
      const chips = ['Buy 1 x 25,900 CE, change side or lots', 'Buy 1 x 26,000 CE, change side or lots']
      let found = await read()
      await page.screenshot({ path: info.outputPath(`picked-bar-${size.width}${size.larger ? 'L' : ''}.png`) })
      check(found)
      if (size.folds) {
        // One line: the count, then the actions, and no chip.
        expect(found.targets.map((each) => each.name)).toEqual(['2 legs picked', 'Chart together', 'Payoff', 'Clear'])
        expect(new Set(found.targets.map((each) => Math.round(each.top))).size, 'one line').toBe(1)
        expect(found.height, 'one line of 48 px targets').toBeLessThanOrEqual(56)
        const count = page.getByRole('button', { name: '2 legs picked' })
        await expect(count).toHaveAttribute('aria-expanded', 'false')
        // A tap at the count's own centre shows the chips under the line.
        const box = (await count.boundingBox()) as { x: number; y: number; width: number; height: number }
        await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2)
        await expect(count).toHaveAttribute('aria-expanded', 'true')
        found = await read()
        await page.screenshot({ path: info.outputPath(`picked-bar-${size.width}${size.larger ? 'L' : ''}-shown.png`) })
        check(found)
        expect(found.targets.map((each) => each.name)).toEqual(['2 legs picked', 'Chart together', 'Payoff', 'Clear', ...chips])
      } else {
        expect(found.targets.map((each) => each.name)).toEqual([...chips, 'Chart together', 'Payoff', 'Clear'])
      }
      // Review M2: far less than a third of the screen (it was 241 px of 640).
      expect(found.height, 'the bar is short').toBeLessThanOrEqual(size.height * 0.2)
      // A tap at a chip's own centre, with nothing scrolled for it, opens that chip's sheet.
      const chip = (await page.locator('[data-pick-chip]').nth(1).boundingBox()) as { x: number; y: number; width: number; height: number }
      await page.touchscreen.tap(chip.x + chip.width / 2, chip.y + chip.height / 2)
      await expect(page.getByRole('dialog', { name: '26,000 CE' })).toBeVisible()
      if (size.folds) {
        // Back from the sheet, the chips are still shown; a tap on the count folds them away.
        await page.goBack()
        await expect(page.getByRole('dialog')).toHaveCount(0)
        const count = page.getByRole('button', { name: '2 legs picked' })
        await expect(count).toHaveAttribute('aria-expanded', 'true')
        await count.tap()
        await expect(count).toHaveAttribute('aria-expanded', 'false')
        await expect(page.locator('[data-pick-chip]').first()).toBeHidden()
      }
    })

  for (const size of [
    { name: '360 x 800', width: 360, height: 800 },
    { name: '320 x 640', width: 320, height: 640 },
  ])
    test(`${size.name}: a chip opens its sheet; Sell and two lots reach the chip, the address and the payoff`, async ({ page }, info) => {
      await page.setViewportSize({ width: size.width, height: size.height })
      const { seen } = await serve(page, OPEN, PICKS)
      const chips = page.locator('[data-pick-chip]')
      await expect(chips).toHaveText([/Buy 1 x 25,900 CE/, /Buy 1 x 26,000 CE/])
      const bar = await pageChecks(page, '[data-picked-bar]')
      expect(bar.small, 'targets under 48 x 48 in the bar').toEqual([])
      expect(bar.sideways, 'no sideways scroll').toBe(false)
      expect(await axeFindings(page, '[data-picked-bar]')).toEqual([])

      await chips.nth(1).tap()
      const sheet = page.getByRole('dialog', { name: '26,000 CE' })
      await settled(page, sheet)
      await sheet.getByRole('button', { name: 'Sell' }).tap()
      await sheet.getByRole('button', { name: 'One lot more' }).tap()
      await expect(sheet.getByRole('status', { name: 'Lots' })).toHaveText('2')
      const inSheet = await pageChecks(page, '[role="dialog"]')
      expect(inSheet.small, 'targets under 48 x 48 in the sheet').toEqual([])
      expect(inSheet.sideways).toBe(false)
      expect(await axeFindings(page, '[role="dialog"]')).toEqual([])
      await page.screenshot({ path: info.outputPath(`pick-sheet-${size.width}.png`) })
      // Back closes the sheet and stays on the chain; what was set is kept.
      await page.goBack()
      await expect(page.getByRole('dialog')).toHaveCount(0)
      await expect(chips).toHaveText([/Buy 1 x 25,900 CE/, /Sell 2 x 26,000 CE/])
      await expect(page).toHaveURL(/picks=NFO%3ANIFTY17NOV2625900CE\*1%2CNFO%3ANIFTY17NOV2626000CE\*-2$/)
      // A reload keeps the picks.
      await page.reload()
      await expect(chips).toHaveText([/Buy 1 x 25,900 CE/, /Sell 2 x 26,000 CE/])

      await page.getByRole('link', { name: 'Payoff' }).tap()
      await expect(page.getByRole('heading', { level: 1, name: PAYOFF_HEADING })).toBeVisible()
      await expect(page.locator('[data-payoff-leg]')).toHaveCount(2)
      await expect(page.locator('[data-payoff-leg]').nth(1)).toContainText('Sell 2 x 26,000 CE')
      expect(seen.orders, 'no order was sent').toBe(0)
    })
})

/**
 * N15.3: the chain opens scrolled to the money, where the header is out of sight. Its bar keeps
 * the spot, the expiry, the feed's state and which side is calls and which is puts on screen:
 * stuck below the app bar (never under it), below the picked legs' bar when there is one, and
 * whole at 320 px with Larger text. Nothing is scrolled for a check: what is at the bar's own
 * points must be the bar.
 */
test.describe("the chain's bar, once scrolled (N15.3)", () => {
  const PICKS = '/options/NFO/NIFTY?picks=NFO:NIFTY17NOV2625900CE*1,NFO:NIFTY17NOV2626000CE*1'
  for (const size of [
    { name: '360 x 800', width: 360, height: 800, larger: false },
    { name: '360 x 800 with Larger text', width: 360, height: 800, larger: true },
    { name: '320 x 640', width: 320, height: 640, larger: false },
    { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
  ])
    for (const picked of [false, true])
      test(`${size.name}${picked ? ', two legs picked' : ''}: the spot, the expiry, the state and the sides stay on screen, whole`, async ({ page }, info) => {
        await page.setViewportSize({ width: size.width, height: size.height })
        if (size.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
        await serve(page, OPEN, picked ? PICKS : '/options/NFO/NIFTY')
        await expect(page.locator('[data-strike]')).toHaveCount(21)
        await expect(page.locator('[data-chain-bar] [data-feed="live"]')).toHaveText('Real-time')
        // Scroll further, so the bar is surely stuck, whatever the chain opened on.
        await page.evaluate(() => window.scrollBy(0, 400))
        await page.clock.runFor(300)
        // The app's header grows when a banner comes ("Order updates · Connecting" here, the push
        // connection being refused), and the bar follows it within a frame: the page is read until
        // one reading finds the bar right under what is above it, and that reading is checked.
        const measure = () => {
          const header = document.querySelector('nav') as HTMLElement
          const bar = document.querySelector('[data-chain-bar]') as HTMLElement
          const pickedBar = document.querySelector('[data-picked-bar]') as HTMLElement | null
          const box = bar.getBoundingClientRect()
          const mine = (x: number, y: number) => {
            const hit = document.elementFromPoint(x, y)
            return hit !== null && bar.contains(hit)
          }
          const heads = [...bar.querySelectorAll('p[aria-hidden="true"] > span')].map((el) => el.getBoundingClientRect())
          const row = document.querySelector('[data-strike]') as HTMLElement
          const strike = (row.children[1] as HTMLElement).getBoundingClientRect()
          // v0.24.0 review L6: what the rows have between the bar and the bottom bar, in rows of a
          // strike with no mark (a picked or held leg's row is taller), and the rows whole in it.
          const nav = document.querySelector('nav[aria-label="Main"]') as HTMLElement | null
          const floor = nav ? nav.getBoundingClientRect().top : window.innerHeight
          const all = [...document.querySelectorAll<HTMLElement>('[data-strike]')].map((each) => each.getBoundingClientRect())
          const plain = Math.min(...all.map((r) => r.height))
          return {
            scrolled: window.scrollY,
            headerBottom: header.getBoundingClientRect().bottom,
            pickedBottom: pickedBar ? pickedBar.getBoundingClientRect().bottom : null,
            pickedHeight: pickedBar ? pickedBar.getBoundingClientRect().height : null,
            room: (floor - box.bottom) / plain,
            plain,
            whole: all.filter((r) => r.top >= box.bottom - 0.5 && r.bottom <= floor + 0.5).length,
            spotInView: (document.querySelector('[data-spot]') as HTMLElement).getBoundingClientRect().bottom > header.getBoundingClientRect().bottom,
            top: box.top,
            height: box.height,
            right: box.right,
            text: (bar.textContent ?? '').replace(/\s+/g, ' ').trim(),
            points: [
              [box.left + box.width / 2, box.top + box.height / 2],
              [box.left + 3, box.top + box.height / 2],
              [box.right - 3, box.top + box.height / 2],
              [box.left + box.width / 2, box.top + 3],
              [box.left + box.width / 2, box.bottom - 3],
            ].every(([x, y]) => mine(x, y)),
            cut: [bar, ...bar.querySelectorAll<HTMLElement>('p, span')]
              .filter((el) => el.getBoundingClientRect().width > 0 && !el.classList.contains('sr-only'))
              .filter((el) => el.scrollWidth > el.clientWidth + 1 || el.getBoundingClientRect().right > window.innerWidth + 0.5)
              .map((el) => (el.textContent ?? '').trim()),
            // STRIKE's middle over the rows' strike column.
            strikeOff: Math.abs((heads[1].left + heads[1].right) / 2 - (strike.left + strike.right) / 2),
            sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth,
          }
        }
        const seen: { found: ReturnType<typeof measure> | null } = { found: null }
        await expect
          .poll(
            async () => {
              const found = await page.evaluate(measure)
              seen.found = found
              return Math.abs(found.top - (found.pickedBottom ?? found.headerBottom)) < 1
            },
            { message: 'the bar stands right under what is above it' }
          )
          .toBe(true)
        const found = seen.found as NonNullable<typeof seen.found>
        info.annotations.push({
          type: 'L6',
          description: JSON.stringify({ picked: found.pickedHeight, bar: found.height, room: found.room, plain: found.plain, whole: found.whole }),
        })
        await page.screenshot({ path: info.outputPath(`chain-bar-${size.width}${size.larger ? 'L' : ''}${picked ? '-picked' : ''}.png`) })
        expect(found.scrolled, 'the page is scrolled').toBeGreaterThan(100)
        expect(found.spotInView, "the header's spot is out of sight").toBe(false)
        const under = found.pickedBottom ?? found.headerBottom
        expect(found.top, picked ? 'below the picked legs' : 'below the app bar').toBeGreaterThanOrEqual(under - 0.5)
        expect(found.top, 'and stuck right under it').toBeLessThan(under + 2)
        expect(found.points, "what is at the bar's own points is the bar").toBe(true)
        // The spot, its change with a sign (and an arrow, checked by the page checks), the expiry
        // with the days left, the feed's state in words, then the sides in the rows' columns.
        expect(found.text).toMatch(/^NIFTY 25,9\d\d\.\d\d[+−]0\.\d\d%Expiry 17 Nov · 1dReal-timeCALLSTRIKEPUT$/)
        expect(found.cut, 'nothing in the bar is cut or off the screen').toEqual([])
        expect(found.right, 'inside the screen').toBeLessThanOrEqual(size.width)
        expect(found.strikeOff, 'STRIKE stands over the strikes').toBeLessThan(4)
        expect(found.sideways, 'no sideways scroll').toBe(false)
        if (picked) expect(found.pickedBottom, 'the picked bar is still on screen').not.toBeNull()
        // v0.24.0 review L6: room for five whole rows under the bars. At 320 x 640 with Larger text
        // and two legs picked it was 3.9 rows (the bars took 249.6 px and a row 77.5): the picked
        // bar folds there and the bar and the rows give up their spare lines, 5.1 rows of 73 px.
        // With the usual text at 320 px the bar does not fold: 4.98 rows with two legs picked.
        if (!(picked && size.width < 360 && !size.larger))
          expect(found.room, 'room for five whole rows').toBeGreaterThanOrEqual(5)
        // Below 360 px with Larger text it gives up the space between its lines: 62.6 px (71.7).
        expect(found.height, 'a slim bar').toBeLessThanOrEqual(size.larger ? (size.width < 360 ? 64 : 96) : 72)
      })

  // The words are the header's own line's: "Connecting" in the first 10 s, then (N16.1) "Not
  // connected to prices" with the time the figures were read.
  test('the bar says what the header says when the feed is down, and never Real-time', async ({ page }) => {
    await serve(page, { ...OPEN, feed: 'down' })
    await expect(page.locator('[data-strike]')).toHaveCount(21)
    const words = page.locator('[data-chain-bar] [data-feed]')
    await expect(words).toHaveText(/^(Connecting|Reconnecting|Not connected to prices)/)
    await expect(page.locator('[data-feed="live"]')).toHaveCount(0)
    await expect(page.locator('[data-chain-spot]')).toHaveClass(/var\(--stale\)/)
    // Ten seconds on, still nothing connected: the header and the bar say the same, with a time.
    await page.clock.fastForward(11_000)
    await expect(words).toHaveText(/^Not connected to prices/)
    const header = page.locator('[data-options-page] header [data-feed]')
    await expect(header).toHaveText((await words.textContent()) ?? '')
  })
})

/**
 * N15.4: a strike held is marked in the chain, from the positions book the payoff view reads:
 * the leg's signed quantity and LONG or SHORT, in the side's ink, never the colour alone. The
 * book is read when the chain is drawn, after an order event, a reconnect or a return to the
 * page, and (v0.26.0, F6) by the books' slow re-read, once in 45 s, only while the market is open:
 * a minute on, one read more with the market open and none with it closed.
 */
test.describe('the legs held, on the Chain tab (N15.4)', () => {
  for (const size of [
    { name: '360 x 800', width: 360, height: 800, larger: false },
    { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
  ])
    test(`${size.name}: a held leg says its signed quantity and LONG or SHORT, from one read and the books' slow re-read`, async ({ page }, info) => {
      await page.setViewportSize({ width: size.width, height: size.height })
      if (size.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      const { seen } = await serve(page, OPEN)
      await expect(page.locator('[data-strike]')).toHaveCount(21)
      await expect(page.locator('[data-held]')).toHaveCount(2)
      await expect(page.locator('[data-strike="25900"] [data-leg="CE"] [data-held]')).toHaveText('+65 LONG')
      await expect(page.locator('[data-strike="26000"] [data-leg="CE"] [data-held]')).toHaveText('−65 SHORT')
      await expect(page.locator('[data-strike="25900"] [data-leg="CE"]')).toHaveAccessibleName(/, held long 65$/)
      await expect(page.locator('[data-strike="26000"] [data-leg="CE"]')).toHaveAccessibleName(/, held short 65$/)
      await expect(page.locator('[data-strike="25900"] [data-leg="PE"]')).not.toHaveAccessibleName(/held/)
      await page.locator('[data-strike="26000"]').scrollIntoViewIfNeeded()
      const marks = await page.evaluate(() =>
        [...document.querySelectorAll<HTMLElement>('[data-held]')].map((mark) => {
          const cell = (mark.closest('[data-leg]') as HTMLElement).getBoundingClientRect()
          const box = mark.getBoundingClientRect()
          return {
            inside: box.left >= cell.left - 0.5 && box.right <= cell.right + 0.5,
            whole: mark.scrollWidth <= mark.clientWidth + 1,
            ink: getComputedStyle(mark).color,
            size: getComputedStyle(mark).fontSize,
          }
        })
      )
      expect(marks.map((each) => [each.inside, each.whole])).toEqual([
        [true, true],
        [true, true],
      ])
      // v0.24.0 phone review L5: 0.75rem, 12 px at normal text (11 px before), 13.5 px with Larger.
      const font = size.larger ? '13.5px' : '12px'
      expect(marks.map((each) => each.size), 'the marks at 0.75rem').toEqual([font, font])
      // The side's own ink: buy for the long, sell for the short.
      const inks = await page.evaluate(() =>
        ['--buy-solid', '--sell-solid'].map((token) => {
          const probe = document.createElement('i')
          probe.style.color = `var(${token})`
          document.body.append(probe)
          const ink = getComputedStyle(probe).color
          probe.remove()
          return ink
        })
      )
      expect(marks.map((each) => each.ink)).toEqual(inks)
      const checks = await pageChecks(page)
      expect(checks.sideways, 'no sideways scroll').toBe(false)
      expect(checks.small, 'targets under 48 x 48').toEqual([])
      expect(checks.colourOnly, 'figures told by colour alone').toEqual([])
      expect(await axeFindings(page)).toEqual([])
      await page.screenshot({ path: info.outputPath(`held-${size.width}${size.larger ? 'L' : ''}.png`) })
      expect(seen.positions, 'one read when the chain is drawn').toBe(1)
      await page.clock.fastForward(60_000)
      await page.clock.runFor(1000)
      await expect.poll(() => seen.positions, 'one slow re-read while the market is open').toBe(2)
    })

  test('with the market closed the marks are read once and not again', async ({ page }) => {
    const { seen } = await serve(page, { ...OPEN, name: 'closed', clock: '2026-11-16T16:10:00+05:30', marketOpen: false })
    await expect(page.locator('[data-strike="25900"] [data-leg="CE"] [data-held]')).toHaveText('+65 LONG')
    await page.clock.fastForward(60_000)
    await page.clock.runFor(1000)
    expect(seen.positions, 'no slow re-read while the market is closed').toBe(1)
  })
})

/**
 * v0.24.0 phone review H1: an order on something already held uses its product. The held spread's
 * bought 25,900 call is NRML: its strike sheet says so, and Sell opens the ticket in NRML (it
 * opened in MIS, which Upstox keeps apart, leaving the long overnight beside a new intraday
 * short). A leg not held opens and sends exactly as before. With the push connection down (this
 * spec has none), a Place is read back into the marks a moment later, and the mark follows the
 * book. Every tap lands where a finger would: on screen, on the element under its own centre.
 */
test.describe("a held leg's ticket opens in its product (v0.24.0 phone review H1)", () => {
  /** A finger's tap on what is under the target's centre, which must be the target, on screen. */
  async function fingerTap(page: Page, target: Locator) {
    await expect(target).toBeVisible()
    const box = (await target.boundingBox()) as DOMRect
    const view = page.viewportSize() as { width: number; height: number }
    const at = { x: box.x + box.width / 2, y: box.y + box.height / 2 }
    expect(at.y > 0 && at.y < view.height && at.x > 0 && at.x < view.width, 'its centre is on screen').toBe(true)
    const under = await target.evaluate((el, point) => {
      const hit = document.elementFromPoint(point.x, point.y)
      return hit !== null && (hit === el || el.contains(hit))
    }, at)
    expect(under, 'the target is what is under the finger').toBe(true)
    await page.touchscreen.tap(at.x, at.y)
  }
  /** A thumb's scroll of the sheet until the button is whole on screen; no tap of its own. */
  async function bringUp(target: Locator) {
    await target.evaluate((el) => el.scrollIntoView({ block: 'nearest' }))
  }

  for (const size of [
    { name: '360 x 800', width: 360, height: 800, larger: false },
    { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
  ])
    test(`${size.name}: Sell on the +65 NRML leg says the holding, opens and sends in NRML, and the mark follows`, async ({ page }, info) => {
      await page.setViewportSize({ width: size.width, height: size.height })
      if (size.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      const { seen } = await serve(page, OPEN)
      // The book, and the book once the order has gone: the bought call closed, its row at 0.
      let positions: unknown[] = HELD_SPREAD
      let reads = 0
      await page.route('**/api/v1/positionbook', (route) => {
        reads += 1
        return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ status: 'success', data: positions }) })
      })
      const bodies: Array<Record<string, unknown>> = []
      await page.route('**/api/v1/placeorder', (route) => {
        const body = route.request().postDataJSON()
        bodies.push(body)
        // The sale of the held call closes it; an order on another leg changes nothing held.
        if (body.symbol === 'NIFTY17NOV2625900CE' && body.action === 'SELL')
          positions = [{ ...HELD_SPREAD[0], quantity: 0 }, HELD_SPREAD[1]]
        return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ status: 'success', orderid: 'P1' }) })
      })
      await expect(page.locator('[data-strike]')).toHaveCount(21)
      const held = page.locator('[data-strike="25900"] [data-leg="CE"] [data-held]')
      await expect(held).toHaveText('+65 LONG')
      expect(reads + seen.positions, 'one read when the chain is drawn').toBe(1)

      // A leg not held first: its ticket opens in the ticket's own product and sends as before.
      await fingerTap(page, page.locator('[data-strike="25950"] [data-leg="CE"]'))
      let sheet = page.getByRole('dialog', { name: 'NIFTY 25,950' })
      await settled(page, sheet)
      await expect(sheet.getByText(/You hold/)).toHaveCount(0)
      let action = sheet.getByRole('button', { name: 'Buy CE' })
      await bringUp(action)
      await fingerTap(page, action)
      let ticket = page.getByRole('dialog').filter({ hasText: 'NIFTY17NOV2625950CE' })
      await settled(page, ticket)
      await expect(ticket.getByTestId('ticket-summary')).toHaveText(/^BUY 65 \(1 lot\) NIFTY 25,950 CE · 17 Nov · MARKET · MIS$/)
      let place = ticket.getByRole('button', { name: 'Place BUY Order' })
      await bringUp(place)
      await fingerTap(page, place)
      await expect.poll(() => bodies.length).toBe(1)
      expect(bodies[0], 'a leg not held sends what it always sent').toEqual({
        apikey: 'test-key',
        strategy: 'Options',
        exchange: 'NFO',
        symbol: 'NIFTY17NOV2625950CE',
        action: 'BUY',
        quantity: 65,
        pricetype: 'MARKET',
        product: 'MIS',
        expected_mode: 'live', // the mode on the screen, which every order names (D22, v0.28.0)
      })
      await expect(page.getByRole('dialog')).toHaveCount(0)
      await page.clock.runFor(3_000)
      await expect.poll(() => reads + seen.positions, 'the marks read again after the Place').toBe(2)
      await expect(held).toHaveText('+65 LONG')

      // The held leg: the sheet says what is held, and Sell opens in its product.
      await fingerTap(page, page.locator('[data-strike="25900"] [data-leg="CE"]'))
      sheet = page.getByRole('dialog', { name: 'NIFTY 25,900' })
      await settled(page, sheet)
      await expect(sheet.getByText('You hold CE +65 (NRML): its ticket opens in NRML.')).toBeVisible()
      await page.screenshot({ path: info.outputPath(`held-sheet-${size.width}${size.larger ? 'L' : ''}.png`) })
      action = sheet.getByRole('button', { name: 'Sell CE' })
      await bringUp(action)
      await fingerTap(page, action)
      ticket = page.getByRole('dialog').filter({ hasText: 'NIFTY17NOV2625900CE' })
      await settled(page, ticket)
      await expect(ticket.getByTestId('ticket-summary')).toHaveText(/^SELL 65 \(1 lot\) NIFTY 25,900 CE · 17 Nov · MARKET · NRML$/)
      await page.screenshot({ path: info.outputPath(`held-ticket-${size.width}${size.larger ? 'L' : ''}.png`) })
      expect(await ticketCuts(ticket), 'parts of the ticket that are cut').toEqual([])
      place = ticket.getByRole('button', { name: 'Place SELL Order' })
      await bringUp(place)
      await fingerTap(page, place)
      await expect.poll(() => bodies.length).toBe(2)
      expect(bodies[1], 'the held leg closes in the product that holds it').toEqual({
        ...bodies[0],
        symbol: 'NIFTY17NOV2625900CE',
        action: 'SELL',
        product: 'NRML',
      })
      await expect(page.getByRole('dialog')).toHaveCount(0)

      // No order event comes (the push connection is down): the marks are read again a moment
      // later, and the bought call's mark goes with the book's row at 0.
      await expect(held).toHaveText('+65 LONG')
      await page.clock.runFor(3_000)
      await expect.poll(() => reads + seen.positions).toBe(3)
      await expect(held).toHaveCount(0)
      await expect(page.locator('[data-strike="26000"] [data-leg="CE"] [data-held]')).toHaveText('−65 SHORT')
      await page.screenshot({ path: info.outputPath(`held-after-place-${size.width}${size.larger ? 'L' : ''}.png`) })
      // After that only the books' slow re-read (once in 45 s, the market being open).
      await page.clock.fastForward(60_000)
      await page.clock.runFor(1_000)
      await expect.poll(() => reads + seen.positions, 'one slow re-read').toBe(4)
    })

  // v0.25.0: the leg's own sheet (the watchlist's row sheet, with a product picker) reads the
  // same positions: its picker starts on the product that holds the leg, it says the held line,
  // and Sell opens the ticket in that product. A leg not held starts on Intraday as before.
  for (const size of [
    { name: '360 x 800', width: 360, height: 800, larger: false },
    { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
  ])
    test(`${size.name}: the leg's own sheet starts its picker on NRML for the +65 NRML call, and Sell opens in NRML`, async ({ page }, info) => {
      await page.setViewportSize({ width: size.width, height: size.height })
      if (size.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page, OPEN)
      await page.route('**/api/v1/positionbook', (route) =>
        route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ status: 'success', data: HELD_SPREAD }) })
      )
      // The leg sheet reads the lot size itself; answered here so its Buy and Sell open.
      await page.route('**/api/v1/symbol', (route) =>
        route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ status: 'success', data: { lotsize: 65, tick_size: 0.05 } }) })
      )
      await expect(page.locator('[data-strike="25900"] [data-leg="CE"] [data-held]')).toHaveText('+65 LONG')

      const legSheet = async (strike: number, words: string) => {
        await fingerTap(page, page.locator(`[data-strike="${strike}"] [data-leg="CE"]`))
        const sheet = page.getByRole('dialog', { name: `NIFTY ${words}` })
        await settled(page, sheet)
        const more = sheet.getByRole('button', { name: 'CE: chart, alert, depth' })
        await bringUp(more)
        await fingerTap(page, more)
        const leg = page.getByRole('dialog', { name: `NIFTY ${strike} CE` })
        await settled(page, leg)
        return leg
      }

      // The held call: the line, the picker on NRML, and a ticket in NRML.
      let leg = await legSheet(25900, '25,900')
      const line = leg.locator('[data-held-line]')
      await expect(line).toHaveText('You hold CE +65 (NRML): its ticket opens in NRML.')
      const picker = leg.getByRole('group', { name: 'The ticket opens with' })
      await expect(picker.getByRole('button', { name: /^NRML/ })).toHaveAttribute('aria-pressed', 'true')
      const drawn = await line.evaluate((el) => ({ wide: el.scrollWidth - el.clientWidth, right: el.getBoundingClientRect().right }))
      expect(drawn.wide, 'the held line is whole').toBeLessThanOrEqual(1)
      expect(drawn.right).toBeLessThanOrEqual(size.width)
      await page.screenshot({ path: info.outputPath(`leg-held-${size.width}${size.larger ? 'L' : ''}.png`) })
      const sell = leg.getByRole('button', { name: 'SELL' })
      await expect(sell).toBeEnabled()
      await bringUp(sell)
      await fingerTap(page, sell)
      let ticket = page.getByRole('dialog').filter({ hasText: 'NIFTY17NOV2625900CE' })
      await settled(page, ticket)
      await expect(ticket.getByTestId('ticket-summary')).toHaveText(/^SELL 65 \(1 lot\) NIFTY 25,900 CE · 17 Nov · MARKET · NRML$/)
      // Starting on the held product is not a pick: nothing is remembered for the segment.
      expect(await page.evaluate(() => localStorage.getItem('sudarshan-ticket-product'))).toBeNull()
      await page.goBack()
      await expect(page.getByRole('dialog')).toHaveCount(0)

      // A leg not held: no line, the picker on Intraday, a ticket in MIS, as before.
      leg = await legSheet(25950, '25,950')
      await expect(leg.locator('[data-held-line]')).toHaveCount(0)
      await expect(leg.getByRole('group', { name: 'The ticket opens with' }).getByRole('button', { name: /^MIS/ })).toHaveAttribute('aria-pressed', 'true')
      const buy = leg.getByRole('button', { name: 'BUY' })
      await expect(buy).toBeEnabled()
      await bringUp(buy)
      await fingerTap(page, buy)
      ticket = page.getByRole('dialog').filter({ hasText: 'NIFTY17NOV2625950CE' })
      await settled(page, ticket)
      await expect(ticket.getByTestId('ticket-summary')).toHaveText(/^BUY 65 \(1 lot\) NIFTY 25,950 CE · 17 Nov · MARKET · MIS$/)
    })
})

/**
 * v0.25.0: the wide table at phone width, as drawn: whether the page or the table's own box scrolls
 * sideways, and every column whose figure or heading runs past its own box (drawn over the next).
 */
async function wideTable(page: Page) {
  return page.evaluate(() => {
    const box = document.querySelector<HTMLElement>('[data-slot="table-container"]')
    const table = box?.querySelector('table')
    if (!box || !table) return null
    const cut: string[] = []
    let columns = 0
    for (const cell of table.querySelectorAll<HTMLElement>('tr > * > .flex > div')) {
      columns += 1
      if (cell.scrollWidth > cell.clientWidth + 1)
        cut.push(`${cell.textContent?.trim()} ${cell.scrollWidth}>${cell.clientWidth}`)
    }
    const doc = document.documentElement
    const before = box.scrollLeft
    box.scrollLeft = before + 200
    const moved = box.scrollLeft - before
    box.scrollLeft = before
    return {
      pageSideways: doc.scrollWidth > doc.clientWidth,
      boxSideways: box.scrollWidth > box.clientWidth,
      moved,
      columns,
      cut: cut.slice(0, 8),
      cuts: cut.length,
    }
  })
}

// v0.25.0 (the owner's ask of 15 Dec, decided yes): on a phone the wide chain's address opens the
// phone chain, and the wide table is asked for on purpose from the phone chain's foot. There it
// scrolls sideways in its own box: the owner's screenshot of 14 Dec showed its 17 columns drawn
// over each other, and he traded from it.
const WIDE: State = { ...OPEN, name: 'the wide chain', wide: true }
for (const size of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
])
  test.describe(`the wide option chain on a phone at ${size.name}`, () => {
    test.beforeEach(async ({ page }) => {
      await page.setViewportSize({ width: size.width, height: size.height })
      if (size.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
    })

    test('Tools > Option Chain opens the phone chain, and Back returns to Tools', async ({ page }, info) => {
      await serve(page, WIDE, '/tools', 'Tools')
      const tile = page.getByRole('link', { name: /^Option Chain/ })
      await tile.scrollIntoViewIfNeeded()
      await tile.tap()
      await expect(page.getByRole('heading', { level: 1, name: 'NIFTY' })).toBeVisible()
      await expect(page).toHaveURL(/\/options\/NFO\/NIFTY$/)
      await expect(page.locator('[data-options-wide]')).toHaveText('Open the wide option chain')
      await page.screenshot({ path: info.outputPath(`wide-chain-tools-${size.width}.png`) })
      // The wide address left no history entry of its own.
      await page.goBack()
      await expect(page.getByRole('heading', { level: 1, name: 'Tools' })).toBeVisible()
    })

    test('a link to the wide chain opens the phone chain on its underlying', async ({ page }) => {
      await serve(page, WIDE, '/optionchain?exchange=NFO&underlying=NIFTY', 'NIFTY')
      await expect(page).toHaveURL(/\/options\/NFO\/NIFTY$/)
    })

    test('the wide table, opened on purpose from the phone chain, stays, and scrolls sideways in its own box', async ({ page }, info) => {
      const { seen } = await serve(page, WIDE)
      const link = page.locator('[data-options-wide]')
      await link.scrollIntoViewIfNeeded()
      const target = (await link.boundingBox()) as { width: number; height: number }
      expect(target.height, 'the link is a 48 dp target').toBeGreaterThanOrEqual(47.5)
      await link.tap()
      await expect(page.getByRole('heading', { level: 1, name: 'Option Chain' })).toBeVisible()
      // The chain is read within a second, but the upstream page works out the Greeks of its 102
      // legs on every tick, and this tape ticks every leg on each subscribe: measured 8 to 12 s
      // before the rows draw on a busy two-core machine. The wait is the page's cost, not a race.
      await expect(page.locator('tr[data-strike="25900"]')).toBeVisible({ timeout: 30_000 })
      // The link is spent and leaves the address; the word that keeps the table stays.
      await expect(page).toHaveURL(/\/optionchain\?wide=1$/)
      const drawn = await wideTable(page)
      expect(drawn, 'the table is drawn').not.toBeNull()
      expect(drawn?.columns, 'heading and row columns measured').toBeGreaterThan(100)
      expect(drawn?.cut, 'columns drawn past their own box').toEqual([])
      expect(drawn?.pageSideways, 'the page itself does not scroll sideways').toBe(false)
      expect(drawn?.boxSideways, 'the table scrolls sideways in its own box').toBe(true)
      expect(drawn?.moved, 'and a finger moves it').toBeGreaterThan(0)
      // The pictures: the ATM row on screen, at the calls' end of the table and at its strikes.
      await page.locator('tr[data-strike="25900"]').scrollIntoViewIfNeeded()
      await page.screenshot({ path: info.outputPath(`wide-chain-table-${size.width}.png`) })
      await page.locator('[data-slot="table-container"]').evaluate((box) => {
        box.scrollLeft = (box.scrollWidth - box.clientWidth) / 2
      })
      await page.screenshot({ path: info.outputPath(`wide-chain-strikes-${size.width}.png`) })
      // A reload keeps the wide table: it was asked for on purpose.
      await page.reload()
      await expect(page.getByRole('heading', { level: 1, name: 'Option Chain' })).toBeVisible()
      await expect(page).toHaveURL(/\/optionchain\?wide=1$/)
      expect(seen.orders, 'nothing was sent').toBe(0)
    })
  })

// v0.25.0 phone review M3: the underlying sheet's "MCX options: open the wide option chain" was a
// bare /optionchain, which a phone sends back to this chain: the link showed the same page. Phone
// review 2, L1: and it opens on MCX.
test.describe('the underlying sheet’s link to MCX options, 360 x 800 (phone review M3)', () => {
  test('opens the wide option chain on purpose, and it stays', async ({ page }, info) => {
    const { seen } = await serve(page, WIDE)
    await page.getByRole('button', { name: /Change the underlying/ }).tap()
    const sheet = page.getByRole('dialog', { name: 'Underlying' })
    await expect(sheet).toBeVisible()
    // The sheet takes no tap for half a second after it opens.
    await page.waitForTimeout(600)
    const link = sheet.getByRole('link', { name: /MCX options/ })
    await link.scrollIntoViewIfNeeded()
    const box = (await link.boundingBox()) as DOMRect
    expect(box.height, 'the link is a 48 dp target').toBeGreaterThanOrEqual(47.5)
    // Phone review 2, L1: the wide table opens on MCX itself; it opened on NFO NIFTY, MCX then
    // to be picked on its 36 px exchange list. What the page reads for it is MCX's.
    const underlyings: string[] = []
    await page.route('**/search/api/underlyings*', (route) => {
      const asked = new URL(route.request().url()).searchParams.get('exchange') ?? ''
      underlyings.push(asked)
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          status: 'success',
          underlyings: asked === 'MCX' ? ['CRUDEOIL', 'GOLDM'] : ['NIFTY', 'BANKNIFTY'],
        }),
      })
    })
    await link.tap()
    await expect(page.getByRole('heading', { level: 1, name: 'Option Chain' })).toBeVisible()
    await expect(page).toHaveURL(/\/optionchain\?wide=1$/)
    // Not sent back to the phone chain a moment later.
    await page.waitForTimeout(1500)
    await expect(page).toHaveURL(/\/optionchain\?wide=1$/)
    await expect(page.getByRole('heading', { level: 1, name: 'Option Chain' })).toBeVisible()
    await expect(page.getByRole('combobox').filter({ hasText: /^MCX$/ })).toHaveCount(1)
    await expect(page.getByRole('combobox').filter({ hasText: /^NFO$/ })).toHaveCount(0)
    expect([...new Set(underlyings)], 'the underlyings read are MCX’s').toEqual(['MCX'])
    await expect(page.getByRole('combobox').filter({ hasText: /GOLDM/ })).toHaveCount(1)
    await page.screenshot({ path: info.outputPath('mcx-link-wide-360.png') })
    expect(seen.orders, 'nothing was sent').toBe(0)
  })
})

// v0.25.0 phone review M4: on its side a phone is wider than 48rem, so Tools > Option Chain opened
// the wide table, whose columns drew over each other (620 of 832 cells at 800 x 360).
for (const size of [
  { name: '800 x 360', width: 800, height: 360 },
  { name: '915 x 412', width: 915, height: 412 },
])
  test.describe(`the option chain on a phone on its side, ${size.name} (phone review M4)`, () => {
    test.beforeEach(async ({ page }) => {
      await page.setViewportSize({ width: size.width, height: size.height })
    })

    test('Tools > Option Chain opens the phone chain, as upright', async ({ page }, info) => {
      await serve(page, WIDE, '/tools', 'Tools')
      const tile = page.getByRole('link', { name: /^Option Chain/ })
      await tile.scrollIntoViewIfNeeded()
      await tile.tap()
      await expect(page.getByRole('heading', { level: 1, name: 'NIFTY' })).toBeVisible()
      await expect(page).toHaveURL(/\/options\/NFO\/NIFTY$/)
      await page.screenshot({ path: info.outputPath(`side-tools-${size.width}.png`) })
    })

    test('the wide table, opened on purpose, keeps every column whole and scrolls in its own box', async ({ page }, info) => {
      const { seen } = await serve(page, WIDE, '/optionchain?exchange=NFO&underlying=NIFTY&wide=1', 'Option Chain')
      // The upstream page works out the Greeks of every leg on every tick: see the upright case.
      await expect(page.locator('tr[data-strike="25900"]')).toBeVisible({ timeout: 30_000 })
      const drawn = await wideTable(page)
      expect(drawn, 'the table is drawn').not.toBeNull()
      expect(drawn?.columns, 'heading and row columns measured').toBeGreaterThan(100)
      expect(drawn?.cut, 'columns drawn past their own box').toEqual([])
      expect(drawn?.pageSideways, 'the page itself does not scroll sideways').toBe(false)
      expect(drawn?.boxSideways, 'the table scrolls sideways in its own box').toBe(true)
      await page.locator('tr[data-strike="25900"]').scrollIntoViewIfNeeded()
      await page.screenshot({ path: info.outputPath(`side-wide-${size.width}.png`) })
      expect(seen.orders, 'nothing was sent').toBe(0)
    })
  })

// v0.25.0 phone review L5: the wide table's B and S show only under a hovering pointer and are
// about 17 x 19 px, yet a finger on the spot pressed them unseen. On a touch screen they are not
// drawn: the row's tap opens its strike, whose Buy and Sell (48 dp) open the ticket.
for (const size of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
])
  test.describe(`the wide table's Buy and Sell on a phone at ${size.name} (phone review L5)`, () => {
    test.beforeEach(async ({ page }) => {
      await page.setViewportSize({ width: size.width, height: size.height })
      if (size.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
    })

    /** The strike's own sheet, from a tap on its row's strike, and a ticket from it. */
    async function fromStrike(page: Page, strike: number, name: string) {
      const target = page.getByRole('button', { name: `Buy or sell at the ${strike} strike` })
      await target.scrollIntoViewIfNeeded()
      const box = (await target.boundingBox()) as DOMRect
      expect(box.height, 'the strike is a 48 dp target').toBeGreaterThanOrEqual(47.5)
      await target.tap()
      // Phone review 2, L5: the strike grouped as the app writes figures ("Strike 25,950").
      const sheet = page.getByRole('dialog', { name: `Strike ${strike.toLocaleString('en-IN')}` })
      await expect(sheet).toBeVisible()
      await page.waitForTimeout(600)
      const button = sheet.getByRole('button', { name })
      const side = (await button.boundingBox()) as DOMRect
      expect(side.height, `${name} is 48 dp tall`).toBeGreaterThanOrEqual(47.5)
      expect(side.width, `${name} is 48 dp wide`).toBeGreaterThanOrEqual(47.5)
      expect(side.x + side.width, `${name} is on screen`).toBeLessThanOrEqual(size.width)
      await button.tap()
      await expect(sheet).toHaveCount(0)
      const dialog = page.getByRole('dialog')
      await expect(dialog).toBeVisible()
      const summary = (await dialog.getByTestId('ticket-summary').textContent())?.trim() ?? ''
      const note = (await dialog.getByTestId('ticket-held-note').count())
        ? ((await dialog.getByTestId('ticket-held-note').textContent())?.trim() ?? '')
        : null
      return { dialog, summary, note }
    }

    test('no B or S waits unseen; the strike opens a sheet whose Buy and Sell open the ticket', async ({ page }, info) => {
      const { seen } = await serve(page, WIDE, '/optionchain?exchange=NFO&underlying=NIFTY&wide=1', 'Option Chain')
      await expect(page.locator('tr[data-strike="25900"]')).toBeVisible({ timeout: 30_000 })
      await expect.poll(() => seen.positions, { timeout: 10_000 }).toBeGreaterThan(0)
      // Upstream's hover-only buttons are not on the page at all.
      await expect(page.getByRole('button', { name: /^(Buy|Sell) NIFTY/ })).toHaveCount(0)
      const fresh = await fromStrike(page, 25_950, 'Buy NIFTY17NOV2625950CE')
      expect(fresh.summary).toMatch(/^BUY 65 \(1 lot\) NIFTY 25,950 CE · 17 Nov · MARKET · MIS$/)
      expect(fresh.note).toBeNull()
      expect(await ticketCuts(fresh.dialog), 'parts of the ticket that are cut').toEqual([])
      await page.screenshot({ path: info.outputPath(`wide-sheet-fresh-${size.width}.png`) })
      await page.waitForTimeout(600)
      await page.keyboard.press('Escape')
      await expect(page.getByRole('dialog')).toHaveCount(0)
      const held = await fromStrike(page, 25_900, 'Sell NIFTY17NOV2625900CE')
      expect(held.summary).toMatch(/^SELL 65 \(1 lot\) NIFTY 25,900 CE · 17 Nov · MARKET · NRML$/)
      expect(held.note).toBe('You hold +65 (NRML): its ticket opens in NRML.')
      expect(await ticketCuts(held.dialog), 'parts of the ticket that are cut').toEqual([])
      await page.screenshot({ path: info.outputPath(`wide-sheet-held-${size.width}.png`) })
      await page.waitForTimeout(600)
      await page.keyboard.press('Escape')
      expect(seen.orders, 'nothing was sent').toBe(0)
    })
  })

// v0.25.0 phone review L5, the other side: with a mouse the wide table is as upstream drew it, its B
// and S beside the strike under the pointer, opening the ticket with the ticket rule.
test.describe('the wide table on a laptop, 1366 x 900, with a mouse (phone review L5)', () => {
  test.use({ viewport: { width: 1366, height: 900 }, isMobile: false, hasTouch: false, deviceScaleFactor: 1 })

  test('B and S show on hover and open the ticket; no row opens a sheet', async ({ page }, info) => {
    const { seen } = await serve(page, WIDE, '/optionchain?exchange=NFO&underlying=NIFTY', 'Option Chain')
    await expect(page).toHaveURL(/\/optionchain/)
    await expect(page.locator('tr[data-strike="25900"]')).toBeVisible({ timeout: 30_000 })
    await expect.poll(() => seen.positions, { timeout: 10_000 }).toBeGreaterThan(0)
    await expect(page.getByRole('button', { name: /^Buy or sell at the/ })).toHaveCount(0)
    await page.locator('tr[data-strike="25950"]').hover()
    await page.getByRole('button', { name: 'Buy NIFTY17NOV2625950CE' }).click()
    let ticket = page.getByRole('dialog')
    await expect(ticket).toBeVisible()
    await expect(page.getByRole('dialog', { name: /^Strike / })).toHaveCount(0)
    await expect(ticket.getByTestId('ticket-summary')).toHaveText(/^BUY 65 \(1 lot\) NIFTY 25,950 CE · 17 Nov · MARKET · MIS$/)
    await page.waitForTimeout(600)
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await page.locator('tr[data-strike="25900"]').hover()
    await page.getByRole('button', { name: 'Sell NIFTY17NOV2625900CE' }).click()
    ticket = page.getByRole('dialog')
    await expect(ticket.getByTestId('ticket-summary')).toHaveText(/^SELL 65 \(1 lot\) NIFTY 25,900 CE · 17 Nov · MARKET · NRML$/)
    await expect(ticket.getByTestId('ticket-held-note')).toHaveText('You hold +65 (NRML): its ticket opens in NRML.')
    await page.screenshot({ path: info.outputPath('wide-laptop-held.png') })
    await page.waitForTimeout(600)
    await page.keyboard.press('Escape')
    expect(seen.orders, 'nothing was sent').toBe(0)
  })
})
