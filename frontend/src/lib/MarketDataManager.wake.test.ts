/**
 * SUDARSHAN E49: a connection that is down is tried again until it is up.
 *
 * On 30 Dec 2026 the owner came back to the page on his phone and its prices read "Reconnecting ·
 * updated 4m ago" until he opened another page, while a laptop beside it streamed. Every way a
 * phone can lose the feed is played here against a stand-in socket: a request that fails or never
 * answers, a handshake that hangs, a server that closed it while the phone slept, an old socket's
 * close that comes late, a connection that dies without a word.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MarketDataManager } from './MarketDataManager'

interface CloseLike {
  wasClean: boolean
  code: number
}

class FakeSocket {
  static readonly CONNECTING = 0
  static readonly OPEN = 1
  static readonly CLOSING = 2
  static readonly CLOSED = 3
  static made: FakeSocket[] = []
  /** A server with no broker login: it opens a socket and will not sign it in. */
  static refuses = false
  readyState = FakeSocket.CONNECTING
  sent: Array<Record<string, unknown>> = []
  closedWith: string | null = null
  /** The far end is there: it answers a ping. */
  there = true
  onopen: (() => void) | null = null
  onclose: ((event: CloseLike) => void) | null = null
  onerror: (() => void) | null = null
  onmessage: ((event: MessageEvent) => void) | null = null
  constructor(readonly url: string) {
    FakeSocket.made.push(this)
    if (FakeSocket.refuses) setTimeout(() => this.open(), 50)
  }
  send(text: string): void {
    const message = JSON.parse(text)
    this.sent.push(message)
    if (message.action === 'ping' && this.there)
      setTimeout(() => this.say({ type: 'pong', status: 'success' }), 50)
    if (message.action === 'authenticate' && FakeSocket.refuses)
      setTimeout(() => this.say({ status: 'error', message: 'No broker configuration found' }), 50)
  }
  close(_code?: number, reason = ''): void {
    this.readyState = FakeSocket.CLOSING
    this.closedWith = reason
  }
  // ---- the other side
  open(): void {
    this.readyState = FakeSocket.OPEN
    this.onopen?.()
  }
  say(message: unknown): void {
    this.onmessage?.({ data: JSON.stringify(message) } as MessageEvent)
  }
  end(code: number, wasClean = true): void {
    this.readyState = FakeSocket.CLOSED
    this.onclose?.({ code, wasClean })
  }
}

type Answer = 'ok' | 'fail' | 'hang'
/** What each request does now, by its address; late answers are let through by `answerLate`. */
let requests: Record<string, Answer> = {}
let late: Array<() => void> = []
const BODIES: Record<string, unknown> = {
  '/auth/csrf-token': { csrf_token: 'csrf' },
  '/api/websocket/config': { status: 'success', websocket_url: 'ws://proxy.test/' },
  '/api/websocket/apikey': { status: 'success', api_key: 'key' },
}
const asked = vi.fn((input: RequestInfo | URL) => {
  const url = String(input)
  const reply = () => new Response(JSON.stringify(BODIES[url] ?? {}), { status: 200 })
  const now = requests[url] ?? 'ok'
  if (now === 'fail') return Promise.reject(new TypeError('Failed to fetch'))
  if (now === 'hang') return new Promise<Response>((resolve) => late.push(() => resolve(reply())))
  return Promise.resolve(reply())
})

const time = (ms: number) => vi.advanceTimersByTimeAsync(ms)
const last = () => FakeSocket.made[FakeSocket.made.length - 1]
const state = () => MarketDataManager.getInstance().getState().connectionState
const polls = () => asked.mock.calls.filter(([url]) => url === '/api/v1/multiquotes').length

/** Open the socket there is and sign it in. */
async function signIn(): Promise<FakeSocket> {
  const socket = last()
  socket.open()
  await time(0)
  expect(socket.sent[0]).toEqual({ action: 'authenticate', api_key: 'key' })
  socket.say({ type: 'auth', status: 'success' })
  expect(state()).toBe('authenticated')
  return socket
}

async function connected(): Promise<FakeSocket> {
  await MarketDataManager.getInstance().connect()
  return signIn()
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal('WebSocket', FakeSocket)
  vi.stubGlobal('fetch', asked)
  requests = {}
  late = []
  asked.mockClear()
})
afterEach(() => {
  MarketDataManager.resetInstance()
  FakeSocket.made = []
  FakeSocket.refuses = false
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('a try that does not get through', () => {
  it.each([
    '/auth/csrf-token',
    '/api/websocket/config',
  ])('%s fails: it is tried again', async (url) => {
    requests[url] = 'fail'
    await MarketDataManager.getInstance().connect()
    expect(state()).toBe('disconnected')
    expect(FakeSocket.made).toHaveLength(0)
    requests[url] = 'ok'
    await time(1_000)
    expect(FakeSocket.made).toHaveLength(1)
    await signIn()
  })

  it('the key cannot be read once the socket is open: it is tried again', async () => {
    await MarketDataManager.getInstance().connect()
    requests['/api/websocket/apikey'] = 'fail'
    last().open()
    await time(0)
    expect(state()).toBe('disconnected')
    expect(last().closedWith).toBe('No answer')
    requests['/api/websocket/apikey'] = 'ok'
    await time(1_000)
    expect(FakeSocket.made).toHaveLength(2)
    await signIn()
  })

  it('a request that never answers is given up in 10 s, and its late answer opens nothing', async () => {
    requests['/auth/csrf-token'] = 'hang'
    void MarketDataManager.getInstance().connect()
    await time(9_999)
    expect(state()).toBe('connecting')
    requests['/auth/csrf-token'] = 'ok'
    await time(1 + 1_000)
    expect(FakeSocket.made).toHaveLength(1)
    await signIn()
    for (const answer of late) answer()
    await time(100)
    expect(FakeSocket.made).toHaveLength(1)
    expect(state()).toBe('authenticated')
  })

  it('a handshake that hangs is given up, for longer each time', async () => {
    await MarketDataManager.getInstance().connect()
    await time(10_000)
    expect(last().closedWith).toBe('No answer')
    await time(1_000)
    expect(FakeSocket.made).toHaveLength(2)
    await time(19_999)
    expect(last().closedWith).toBeNull()
    await time(1 + 2_000)
    expect(FakeSocket.made).toHaveLength(3)
  })

  it('goes on for as long as it takes, at most a minute apart, with REST quotes meanwhile', async () => {
    const manager = MarketDataManager.getInstance()
    manager.subscribe('NIFTY', 'NSE_INDEX', 'LTP', () => undefined)
    await manager.connect()
    for (let n = 0; n < 40; n += 1) {
      const before = FakeSocket.made.length
      last().end(1006, false)
      await time(60_000)
      expect(FakeSocket.made.length, `try ${n + 2}`).toBeGreaterThan(before)
    }
    expect(manager.getState().isFallbackMode).toBe(true)
    expect(polls()).toBeGreaterThan(0)
    await signIn()
    expect(manager.getState().isFallbackMode).toBe(false)
    const so = polls()
    await time(15_000)
    expect(polls()).toBe(so)
  })
})

describe('a connection the other side ended', () => {
  it('while the phone slept (1011) is back a second after', async () => {
    const socket = await connected()
    await time(30_000)
    socket.end(1011)
    expect(state()).toBe('disconnected')
    await time(1_000)
    expect(FakeSocket.made).toHaveLength(2)
    await signIn()
  })

  it('is tried at once when the page comes back into view', async () => {
    const socket = await connected()
    for (let n = 0; n < 5; n += 1) {
      last().end(1006, false)
      await time(16_000)
    }
    last().end(1006, false) // the next try is 30 s away
    const made = FakeSocket.made.length
    MarketDataManager.getInstance().wake()
    await time(0)
    expect(FakeSocket.made).toHaveLength(made + 1)
    await signIn()
    expect(socket).not.toBe(last())
  })

  it('at once after each sign-in still waits longer each time', async () => {
    await connected()
    const waits: number[] = []
    for (let n = 0; n < 4; n += 1) {
      last().end(1000)
      const from = Date.now()
      const made = FakeSocket.made.length
      while (FakeSocket.made.length === made) await time(500)
      waits.push(Date.now() - from)
      await signIn()
    }
    expect(waits).toEqual([1_000, 2_000, 4_000, 8_000])
    await time(10_000)
    last().end(1000)
    await time(1_000)
    expect(state()).toBe('connecting')
  })

  it('asks for nothing more after the page itself disconnects', async () => {
    const socket = await connected()
    MarketDataManager.getInstance().disconnect()
    socket.end(1000)
    MarketDataManager.getInstance().wake()
    await time(120_000)
    expect(FakeSocket.made).toHaveLength(1)
    expect(state()).toBe('disconnected')
  })
})

describe('an old socket', () => {
  it('that closes late takes nothing from the new one', async () => {
    const manager = MarketDataManager.getInstance()
    manager.subscribe('NIFTY', 'NSE_INDEX', 'LTP', () => undefined)
    const old = await connected()
    manager.pauseConnection()
    await manager.resumeConnection()
    const fresh = await signIn()
    expect(fresh).not.toBe(old)
    // A dead connection's close takes seconds, and is no clean one.
    old.onerror?.()
    old.end(1006, false)
    old.say({ type: 'error', message: 'late' })
    expect(manager.getState()).toMatchObject({ connectionState: 'authenticated', error: null })
    await time(40_000)
    expect(FakeSocket.made).toHaveLength(2)
    // Still the one that subscriptions go to.
    manager.subscribe('BANKNIFTY', 'NSE_INDEX', 'LTP', () => undefined)
    expect(fresh.sent[fresh.sent.length - 1]).toMatchObject({ action: 'subscribe' })
  })

  it('paused while it signs in does not come back to life, and the page resumes', async () => {
    const manager = MarketDataManager.getInstance()
    await manager.connect()
    requests['/api/websocket/apikey'] = 'hang'
    const old = last()
    old.open()
    await time(0)
    expect(state()).toBe('connected')
    manager.pauseConnection()
    requests = {}
    for (const answer of late) answer()
    await time(0)
    expect(old.sent).toEqual([])
    expect(state()).toBe('paused')
    await manager.resumeConnection()
    expect(FakeSocket.made).toHaveLength(2)
    await signIn()
  })
})

describe('a page the server will not sign in', () => {
  it('keeps its socket for the login that ends it, and asks again only after a minute', async () => {
    const manager = MarketDataManager.getInstance()
    manager.subscribe('NIFTY', 'NSE_INDEX', 'LTP', () => undefined)
    await manager.connect()
    const socket = last()
    socket.open()
    await time(0)
    socket.say({ status: 'error', code: 'BROKER_ERROR', message: 'No broker configuration found' })
    await time(59_000)
    expect(socket.closedWith).toBeNull()
    // The morning login: the proxy closes every socket of the user with 1012.
    socket.end(1012)
    await time(1_000)
    expect(FakeSocket.made).toHaveLength(2)
    await signIn()
  })

  it('through a night asks for no REST quotes, and is up after the login', async () => {
    const manager = MarketDataManager.getInstance()
    manager.subscribe('NIFTY', 'NSE_INDEX', 'LTP', () => undefined)
    FakeSocket.refuses = true
    await manager.connect()
    await time(3_600_000)
    // About one in two minutes, each held open for the minute in which a login may end it.
    expect(FakeSocket.made.length).toBeGreaterThan(25)
    expect(FakeSocket.made.length).toBeLessThan(40)
    expect(polls()).toBe(0)
    FakeSocket.refuses = false
    const made = FakeSocket.made.length
    while (FakeSocket.made.length === made) await time(1_000)
    await signIn()
    expect(manager.getState().isFallbackMode).toBe(false)
  })
})

describe('a feed that has gone quiet', () => {
  const pings = (socket: FakeSocket) => socket.sent.filter((each) => each.action === 'ping').length

  it('is asked after 20 s whether it is there, and one that answers is kept', async () => {
    const socket = await connected()
    await time(19_999)
    expect(pings(socket)).toBe(0)
    await time(1)
    expect(pings(socket)).toBe(1)
    await time(20_050)
    expect(pings(socket)).toBe(2)
    await time(600_000)
    expect(state()).toBe('authenticated')
    expect(FakeSocket.made).toHaveLength(1)
  })

  it('is not asked while it ticks', async () => {
    const socket = await connected()
    for (let second = 0; second < 120; second += 1) {
      await time(1_000)
      socket.say({ type: 'market_data', symbol: 'NIFTY', exchange: 'NSE_INDEX', data: { ltp: 1 } })
    }
    expect(pings(socket)).toBe(0)
  })

  it('that does not answer is let go of, and a new one is up in seconds', async () => {
    const socket = await connected()
    socket.there = false
    await time(20_000 + 5_000)
    expect(socket.closedWith).toBe('No answer')
    expect(state()).toBe('disconnected')
    await time(1_000)
    expect(FakeSocket.made).toHaveLength(2)
    await signIn()
  })

  it('is found out at once when the page comes back into view', async () => {
    const socket = await connected()
    socket.there = false
    await time(3_000)
    MarketDataManager.getInstance().wake()
    expect(pings(socket)).toBe(1)
    await time(5_000)
    expect(socket.closedWith).toBe('No answer')
    await time(1_000)
    expect(FakeSocket.made).toHaveLength(2)
  })

  it('is left alone while the page is paused', async () => {
    const socket = await connected()
    MarketDataManager.getInstance().pauseConnection()
    await time(120_000)
    expect(pings(socket)).toBe(0)
    expect(FakeSocket.made).toHaveLength(1)
    expect(state()).toBe('paused')
  })
})
