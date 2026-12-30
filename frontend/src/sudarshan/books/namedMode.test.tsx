/**
 * D22, v0.28.0: every order, cancel and change the app's own pages send names the mode on the screen,
 * and when the server is in the other one the page says so, lets its mark go, and takes the
 * server's mode. The requests are caught at the two web clients, so a page or a sender that builds
 * one without the mode fails here.
 */
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { AxiosError, AxiosHeaders } from 'axios'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const toast = vi.hoisted(() => ({
  success: vi.fn(),
  warning: vi.fn(),
  error: vi.fn(),
  info: vi.fn(),
}))
vi.mock('@/utils/toast', () => ({ showToast: toast }))

import { apiClient, webClient } from '@/api/client'
import { scalpingApi } from '@/api/scalping'
import { tradingApi } from '@/api/trading'
import {
  cancelAllDockOrders,
  cancelDockOrder,
  closeAllDockPositions,
  closeDockPosition,
} from '@/components/trading/dock/orderActions'
import { useAuthStore } from '@/stores/authStore'
import { useThemeStore } from '@/stores/themeStore'
import type { Holding, Order, Position } from '@/types/trading'
import {
  forgetTurnForTests,
  heardSwitch,
  inThisMode,
  modeChanged,
  named,
  saidBySandbox,
  stillIn,
  TURNED_HOLD_MS,
  takeServerMode,
} from './namedMode'
import { cancelOrderSend, closePositionSend, modifyOrderSend } from './orderSends'
import { changeProtect, placeProtect, removeProtect } from './protect/send'
import { exitMark, resetSentForTests, sendHeld, sentMarksNow } from './sent'

const X = { symbol: 'NIFTY29DEC2625900CE', exchange: 'NFO', product: 'MIS' }
const HELD = { ...X, quantity: 65 } as Position
const LEG = { ...X, action: 'SELL', quantity: 65 } as never
const WORKING = {
  ...X,
  orderid: 'A1',
  action: 'SELL',
  pricetype: 'LIMIT',
  quantity: 65,
  price: 101,
}
const GTT = { ...X, trigger_type: 'SINGLE', action: 'SELL', quantity: 65 } as never
const SHARES = { symbol: 'RELIANCE', exchange: 'NSE', quantity: 12, product: 'CNC' } as Holding

const LIVE_NOW = 'The app was switched to Live meanwhile. Nothing was sent.'
const REFUSED = {
  status: 'error',
  message: LIVE_NOW,
  mode_changed: true,
  platform_mode: 'live',
}

const asked: Array<[string, Record<string, unknown>]> = []
let answer: () => Promise<{ data: unknown }>

function refuses() {
  const response = {
    status: 412,
    statusText: '',
    headers: {},
    config: { headers: new AxiosHeaders() },
    data: REFUSED,
  }
  answer = () =>
    Promise.reject(new AxiosError('Request failed', 'ERR', undefined, undefined, response))
}

beforeEach(() => {
  asked.length = 0
  answer = async () => ({ data: { status: 'success', orderid: 'L1', data: [] } })
  const caught = (path: string, body: unknown) => {
    asked.push([path, body as Record<string, unknown>])
    // Protect reads the GTT book before it sends: that one is answered whatever is refused.
    return path === '/gttorderbook'
      ? Promise.resolve({ data: { status: 'success', data: [] } })
      : answer()
  }
  vi.spyOn(webClient, 'post').mockImplementation(caught as never)
  vi.spyOn(apiClient, 'post').mockImplementation(caught as never)
  useAuthStore.setState({ apiKey: 'test-key' })
  useThemeStore.getState().setAppMode('analyzer')
  for (const each of Object.values(toast)) each.mockReset()
})
afterEach(() => {
  vi.restoreAllMocks()
  resetSentForTests()
  forgetTurnForTests()
  useThemeStore.getState().setAppMode('live')
})

const dock = (appMode: 'live' | 'analyzer' = 'analyzer') => ({
  appMode,
  refuse: () => false,
  refresh: vi.fn(),
})
const none = () => {}
const form = { pricetype: 'LIMIT', quantity: 65, price: 102, trigger_price: 0 }

/** Every way a page of the app sends something that places, changes or cancels an order. */
const SENDS: Array<[string, string, () => Promise<unknown>]> = [
  ['the order ticket', '/placeorder', () => tradingApi.placeOrder(LEG)],
  ['a basket', '/basketorder', () => tradingApi.placeBasketOrder('k', 'Spread', [])],
  ['Modify', '/modify_order', () => modifyOrderSend(WORKING as Order, form, none)],
  ['Cancel', '/cancel_order', () => cancelOrderSend('A1', none)],
  ['Cancel all', '/cancel_all_orders', () => tradingApi.cancelAllOrders()],
  ['Exit', '/close_position', () => closePositionSend(HELD, none)],
  ['Exit all', '/close_all_positions', () => tradingApi.closeAllPositions()],
  ['the dock’s Close', '/close_position', () => closeDockPosition(HELD as never, dock())],
  ['the dock’s Close all', '/close_all_positions', () => closeAllDockPositions(dock())],
  ['the dock’s Cancel', '/cancel_order', () => cancelDockOrder(WORKING as never, dock())],
  ['the dock’s Cancel all', '/cancel_all_orders', () => cancelAllDockOrders(dock())],
  ['a GTT’s cancel', '/cancel_gtt_order', () => tradingApi.cancelGttOrder('G1')],
  ['a GTT’s change', '/modify_gtt_order', () => tradingApi.modifyGttOrder('G1', GTT)],
  ['a new Protect', '/placegttorder', () => placeProtect(SHARES, 12, 1400, 'falls')],
  ['a changed Protect', '/modify_gtt_order', () => changeProtect('G1', SHARES, 12, 1400, 'falls')],
  [
    'a removed Protect',
    '/cancel_gtt_order',
    () => removeProtect({ triggerId: 'G1' } as never, 'S'),
  ],
  ['the terminal’s Buy', '/scalping/api/order', () => scalpingApi.placeOrder(LEG)],
  ['the terminal’s Close', '/scalping/api/close_leg', () => scalpingApi.closeLeg(LEG)],
  ['the terminal’s Close all', '/scalping/api/close_all', () => scalpingApi.closeAll()],
  ['the terminal’s Cancel all', '/scalping/api/cancel_all', () => scalpingApi.cancelAll()],
]

describe('every order from the app’s own pages names the mode on the screen', () => {
  it.each(SENDS)('%s', async (_name, path, send) => {
    await send()
    expect(asked.at(-1)?.[0]).toBe(path)
    expect(asked.at(-1)?.[1].expected_mode).toBe('analyze')
    useThemeStore.getState().setAppMode('live')
    await send()
    expect(asked.at(-1)?.[1].expected_mode).toBe('live')
  })

  it.each(
    SENDS
  )('%s: refused for the mode, the screen takes the server’s', async (_n, _p, send) => {
    refuses()
    await send().catch(() => {})
    expect(useThemeStore.getState().appMode).toBe('live')
  })

  // The second tap of the same finger lands on a button that means the other book by now: it sent
  // the practice order that had just been refused to Upstox.
  it.each(
    SENDS
  )('%s: sends nothing for a moment after a refusal turned the screen, and says why', async (_n, path, send) => {
    let now = 5_000
    vi.spyOn(performance, 'now').mockImplementation(() => now)
    refuses()
    await tradingApi.placeOrder(LEG).catch(() => {}) // whichever button it was
    expect(useThemeStore.getState().appMode).toBe('live')
    answer = async () => ({ data: { status: 'success', orderid: 'REAL-1', data: [] } })
    const orders = () => asked.filter(([route]) => route !== '/gttorderbook').length
    for (const later of [0, TURNED_HOLD_MS - 1]) {
      now = 5_000 + later
      const thrown = await send().then(
        () => null,
        (error: AxiosError<{ message: string }>) => error.response?.data.message
      )
      expect(orders()).toBe(1)
      expect([...toast.error.mock.calls.map(([text]) => text), thrown].join(' ')).toContain(
        LIVE_NOW
      )
      expect(toast.success).not.toHaveBeenCalled()
      resetSentForTests()
    }
    now = 5_000 + TURNED_HOLD_MS
    await send()
    expect(asked.at(-1)?.[0]).toBe(path)
    expect(orders()).toBe(2)
  })

  it('a refusal that turned nothing holds nothing back', async () => {
    useThemeStore.getState().setAppMode('live')
    refuses() // the page is in Live already: the order waits in the other mode (kept.py)
    await tradingApi.placeOrder(LEG).catch(() => {})
    await tradingApi.placeOrder(LEG).catch(() => {})
    expect(asked).toHaveLength(2)
  })

  it('keeps the mode a screen decided in earlier (Quick order)', () => {
    expect(named({ symbol: 'A' }, 'live')).toEqual({ symbol: 'A', expected_mode: 'live' })
  })

  it('takes nothing from an answer that is not that refusal', () => {
    for (const body of [null, undefined, 'x', { mode: 'live' }, { mode_changed: true }]) {
      expect(takeServerMode(body)).toBe(false)
    }
    expect(useThemeStore.getState().appMode).toBe('analyzer')
  })
})

// The app looks at the server's mode as the phone wakes (access.ts), so the screen can have turned
// before a press's own refusal comes, or under a form that is open.
describe('when the app’s own look turned the screen', () => {
  const wake = () => useThemeStore.getState().setAppMode('live')

  it.each([
    ['the order ticket', () => tradingApi.placeOrder(LEG)],
    ['the terminal’s Buy', () => scalpingApi.placeOrder(LEG)],
  ])('%s: the second tap of the same finger still sends nothing', async (_name, press) => {
    refuses()
    const first = press().catch(() => {})
    wake()
    await first
    await expect(press()).rejects.toThrow(LIVE_NOW)
    expect(asked.map(([, body]) => body.expected_mode)).toEqual(['analyze'])
  })

  it('a form filled in before it refuses itself, in the server’s words, and rests the buttons', async () => {
    expect(() => stillIn('analyze')).not.toThrow()
    wake()
    let thrown: unknown
    try {
      stillIn('analyze')
    } catch (error) {
      thrown = error
    }
    expect(modeChanged(thrown)).toBe(true)
    expect((thrown as Error).message).toBe(LIVE_NOW)
    await expect(tradingApi.placeOrder(LEG)).rejects.toThrow(LIVE_NOW)
    expect(asked).toEqual([])
    expect(() => stillIn('live')).not.toThrow()
  })
})

describe('what the trader reads when the app was switched meanwhile', () => {
  const said = () => toast.error.mock.calls.map(([text]) => String(text))

  it.each([
    ['Exit', () => closePositionSend(HELD, none)],
    ['Cancel', () => cancelOrderSend('A1', none)],
    ['Modify', () => modifyOrderSend(WORKING as Order, form, none)],
  ])('%s says it, and is a refusal: nothing is held', async (_name, send) => {
    refuses()
    expect(await send()).toBe('refused')
    expect(said()).toHaveLength(1)
    expect(said()[0]).toContain(LIVE_NOW)
  })

  it('the row lets go: the exit can be pressed again on the book it is in now', async () => {
    refuses()
    const id = `${X.exchange}:${X.symbol}:${X.product}`
    const outcome = await sendHeld('exit', true, [{ id, was: 65 }], () =>
      closePositionSend(HELD, none)
    )
    expect(outcome).toBe('refused')
    for (const sandbox of [true, false]) {
      expect(exitMark(sentMarksNow(), sandbox, id)).toBeUndefined()
    }
  })

  // In Analyze mode the dock is silent about what the sandbox says itself. This never got there.
  it.each([
    ['Close', () => closeDockPosition(HELD as never, dock())],
    ['Close all', () => closeAllDockPositions(dock())],
    ['Cancel', () => cancelDockOrder(WORKING as never, dock())],
    ['Cancel all', () => cancelAllDockOrders(dock())],
  ])('the dock’s %s says it too, though the screen was in Analyze mode', async (_name, send) => {
    refuses()
    await send()
    expect(said()).toHaveLength(1)
    expect(said()[0]).toContain(LIVE_NOW)
  })

  it('a refusal of the app’s own is said there: the sandbox’s is the sandbox’s to say', () => {
    const thrown = (data: unknown) =>
      new AxiosError('', '', undefined, undefined, { data, status: 400 } as never)
    const sandboxs = { status: 'error', message: 'No', mode: 'analyze' }
    expect(saidBySandbox('analyzer', thrown(sandboxs))).toBe(true)
    expect(saidBySandbox('analyzer', thrown({ status: 'error', message: 'No' }))).toBe(false)
    expect(saidBySandbox('analyzer', thrown(REFUSED))).toBe(false)
    expect(saidBySandbox('live', thrown(sandboxs))).toBe(false)
    expect(saidBySandbox('analyzer', new AxiosError('timeout'))).toBe(false)
    expect(modeChanged(new Error('x'))).toBe(false)
  })
})

/** The routes that place, change or cancel an order, and the approvals of one that waited. */
const ORDER_ROUTE = new RegExp(
  `['"\`](?:/api/v1)?/(?:${[
    '(?:place|placesmart|basket|split|options|optionsmulti|modify|cancel|cancelall)order',
    '(?:place|modify|cancel)gttorder',
    'closeposition',
    'close_position|close_all_positions|cancel_order|cancel_all_orders|modify_order',
    '(?:modify|cancel)_gtt_order',
    'scalping/api/(?:order|close_leg|close_all|cancel_all)',
    'action-center/approve',
  ].join('|')})\\b`
)

describe('no page builds an order request of its own', () => {
  // A new page that posts an order goes through one of these, or names the mode itself and is added.
  const BUILDERS = [
    'api/scalping.ts',
    'api/trading.ts',
    'pages/ActionCenter.tsx',
    'sudarshan/books/chartFetch.ts',
    'sudarshan/books/protect/send.ts',
  ]
  // The address of an alert, shown to be copied into TradingView: nothing is sent from there.
  const SHOWN = ['pages/TradingView.tsx']

  const files = (folder: string): string[] =>
    readdirSync(join('src', folder), { withFileTypes: true }).flatMap((entry) => {
      const path = folder ? `${folder}/${entry.name}` : entry.name
      if (entry.isDirectory()) return files(path)
      return /\.tsx?$/.test(entry.name) && !/\.test\.|harness/.test(entry.name) ? [path] : []
    })
  const code = (path: string) =>
    readFileSync(join('src', path), 'utf8').replace(/\/\*[\s\S]*?\*\/|(?<=\s)\/\/.*$/gm, '')

  it('every file that names an order route is one of the builders', () => {
    const found = files('').filter((path) => ORDER_ROUTE.test(code(path)))
    expect(found.sort()).toEqual([...BUILDERS, ...SHOWN].sort())
  })

  it('the chart’s feed is built only with this module’s own way of sending', () => {
    const built = files('').filter((path) => code(path).includes('new OpenAlgoTradeFeed('))
    expect(built).toEqual(['lib/trading/terminal.ts'])
    expect(code(built[0])).toMatch(/new OpenAlgoTradeFeed\(\{[^)]*\.\.\.chartOrders\(/)
  })

  it.each(BUILDERS)('%s names the mode on every one', (path) => {
    const source = code(path)
    const routes = source.match(new RegExp(ORDER_ROUTE, 'g')) ?? []
    // The chart's feed keeps its routes in a table and sends through one `named`.
    const wanted = path.endsWith('chartFetch.ts') ? 1 : routes.length
    expect(source.match(/\bnamed\(/g)?.length ?? 0).toBeGreaterThanOrEqual(wanted)
    expect(source).toContain('inThisMode(')
  })
})

/** E53: the server tells every open page of a switch, wherever it was made (`app_mode_changed`). */
describe('a switch made on another device or in Telegram', () => {
  const mode = () => useThemeStore.getState().appMode
  afterEach(() => useThemeStore.setState({ isTogglingMode: false }))

  it('turns this screen at once, and a press already on its way goes nowhere', async () => {
    let now = 5_000
    vi.spyOn(performance, 'now').mockImplementation(() => now)
    useThemeStore.getState().setAppMode('analyzer')
    expect(heardSwitch({ analyze_mode: false })).toBe(true)
    expect(mode()).toBe('live')
    const send = vi.fn(async () => ({ data: { status: 'success' } }))
    await expect(inThisMode(send)).rejects.toThrow(LIVE_NOW)
    expect(send).not.toHaveBeenCalled()
    now += TURNED_HOLD_MS
    await inThisMode(send)
    expect(send).toHaveBeenCalledOnce()
  })

  it('a Protect names the mode it was pressed in, however long the book before it takes', async () => {
    let now = 5_000
    vi.spyOn(performance, 'now').mockImplementation(() => now)
    let book: (value: unknown) => void = () => {}
    vi.spyOn(tradingApi, 'getGttOrderbook').mockReturnValue(
      new Promise((resolve) => {
        book = resolve
      }) as never
    )
    useThemeStore.getState().setAppMode('analyzer')
    const sent = placeProtect(SHARES, 12, 1400, 'falls', null, true)
    heardSwitch({ analyze_mode: false })
    now += 60_000
    book({ status: 'success', data: [] })
    await sent
    expect(asked.at(-1)).toMatchObject(['/placegttorder', { expected_mode: 'analyze' }])
  })

  it('and back to Analyze the same way', () => {
    useThemeStore.getState().setAppMode('live')
    expect(heardSwitch({ analyze_mode: true })).toBe(true)
    expect(mode()).toBe('analyzer')
  })

  it('says nothing to the page that is in that mode already, or is just switching itself', () => {
    useThemeStore.getState().setAppMode('live')
    expect(heardSwitch({ analyze_mode: false })).toBe(false)
    useThemeStore.setState({ isTogglingMode: true })
    expect(heardSwitch({ analyze_mode: true })).toBe(false)
    expect(mode()).toBe('live')
  })

  it.each([
    undefined,
    null,
    {},
    { analyze_mode: 'true' },
    { analyze_mode: 1 },
    'live',
  ])('takes nothing from %j', (said) => {
    useThemeStore.getState().setAppMode('analyzer')
    expect(heardSwitch(said)).toBe(false)
    expect(mode()).toBe('analyzer')
  })
})
