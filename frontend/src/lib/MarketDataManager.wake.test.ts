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
  /** A server that opens a socket and will not sign it in, with this code. */
  static refuses: string | false = false
  readyState = FakeSocket.CONNECTING
  sent: Array<Record<string, unknown>> = []
  closedWith: string | null = null
  /** The far end is there: it answers a ping. */
  there = true
  onopen: (() => void) | null = null
  onclose: ((event: CloseLike) => void) | null = null
  onerror: (() => void) | null = null
  onmessage: ((event: MessageEvent) => void) | null = null
  readonly url: string
  constructor(url: string) {
    this.url = url
    FakeSocket.made.push(this)
    if (FakeSocket.refuses) setTimeout(() => this.open(), 50)
  }
  send(text: string): void {
    const message = JSON.parse(text)
    this.sent.push(message)
    if (message.action === 'ping' && this.there)
      setTimeout(() => this.say({ type: 'pong', status: 'success' }), 50)
    if (message.action === 'authenticate' && FakeSocket.refuses)
      setTimeout(
        () => this.say({ status: 'error', code: FakeSocket.refuses, message: 'Refused' }),
        50
      )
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

type Answer = 'ok' | 'fail' | 'hang' | number
/** What each request does now, by its address: a number is how many ms it takes. */
let requests: Record<string, Answer> = {}
let late: Array<() => void> = []
/** Requests that go through the browser's cache and are not answered yet, by address. */
let open: Record<string, number> = {}
/** Requests under way, whatever their address. */
let waiting = 0
const BODIES: Record<string, unknown> = {
  '/auth/csrf-token': { csrf_token: 'csrf' },
  '/api/websocket/config': { status: 'success', websocket_url: 'ws://proxy.test/' },
  '/api/websocket/apikey': { status: 'success', api_key: 'key' },
}
const asked = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
  const url = String(input)
  const reply = () => new Response(JSON.stringify(BODIES[url] ?? {}), { status: 200 })
  const now = requests[url] ?? 'ok'
  // Chromium's cache lock: while a request that may be cached is open, a second one of the same
  // address waits 20 s for it (measured by the review of 30 Dec 2026).
  const cached = init?.cache !== 'no-store'
  const held = cached && (open[url] ?? 0) > 0 ? 20_000 : 0
  if (cached) open[url] = (open[url] ?? 0) + 1
  waiting += 1
  return new Promise<Response>((resolve, reject) => {
    let ended = false
    const end = (tell: () => void) => () => {
      if (ended) return
      ended = true
      waiting -= 1
      if (cached) open[url] -= 1
      tell()
    }
    init?.signal?.addEventListener(
      'abort',
      end(() => reject(new DOMException('', 'AbortError')))
    )
    const answer = end(() => resolve(reply()))
    if (now === 'fail') end(() => reject(new TypeError('Failed to fetch')))()
    else if (now === 'hang') late.push(answer)
    else if (typeof now === 'number' || held) setTimeout(answer, held + (Number(now) || 0))
    else answer()
  })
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
  open = {}
  waiting = 0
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

  // The review of 30 Dec 2026, H1: the page came back in 200 s to nothing. Its one lost request for
  // the token held every later one back, longer than a try lasts.
  it.each([
    '/auth/csrf-token',
    '/api/websocket/config',
    '/api/websocket/apikey',
  ])('%s lost on a dead connection holds back no later try', async (url) => {
    requests[url] = 'hang'
    void MarketDataManager.getInstance().connect()
    await time(0)
    if (FakeSocket.made.length) last().open()
    await time(0)
    requests = {} // new connections work; the lost request never answers
    await time(10_000 + 1_000)
    const made = FakeSocket.made.length
    expect(made).toBeGreaterThan(0)
    await signIn()
    expect(FakeSocket.made).toHaveLength(made)
  })

  it('each step has its own time: a slow link that goes on answering signs in at the first try', async () => {
    requests = {
      '/auth/csrf-token': 4_500,
      '/api/websocket/config': 4_500,
      '/api/websocket/apikey': 4_500,
    }
    void MarketDataManager.getInstance().connect()
    await time(9_000)
    expect(FakeSocket.made).toHaveLength(1)
    await time(4_500)
    last().open()
    await time(9_000)
    expect(last().sent[0]).toMatchObject({ action: 'authenticate' })
    await time(4_500)
    last().say({ type: 'auth', status: 'success' })
    expect(state()).toBe('authenticated')
    expect(FakeSocket.made).toHaveLength(1)
  })

  it('left waiting when the page comes back is begun anew, one just begun is not', async () => {
    const manager = MarketDataManager.getInstance()
    await manager.connect()
    for (let n = 0; n < 4; n += 1) {
      last().end(1006, false)
      await time(20_000)
    }
    const hung = last() // a handshake that hangs, with up to 30 s to go
    const made = FakeSocket.made.length
    await time(2_000)
    // The page's return, its focus and `online` together.
    for (let n = 0; n < 3; n += 1) manager.wake()
    await time(0)
    expect(hung.closedWith).toBe('No answer')
    expect(FakeSocket.made).toHaveLength(made + 1)
    await time(1_500)
    manager.wake()
    await signIn()
    expect(FakeSocket.made).toHaveLength(made + 1)
    // And the waits have started over.
    last().end(1006, false)
    await time(1_000)
    expect(FakeSocket.made).toHaveLength(made + 2)
  })

  it('REST quotes begin once their key can be read, not only if it could be at first', async () => {
    const manager = MarketDataManager.getInstance()
    manager.subscribe('NIFTY', 'NSE_INDEX', 'LTP', () => undefined)
    requests = { '/auth/csrf-token': 'fail' }
    await manager.connect()
    await time(20_000)
    expect(manager.getState().isFallbackMode).toBe(true)
    expect(polls()).toBe(0)
    requests = { '/api/websocket/config': 'fail' } // OpenAlgo is back, its price proxy is not
    await time(40_000)
    expect(polls()).toBeGreaterThan(0)
  })

  // The second look of 30 Dec 2026, M1: six requests that nobody answers, and an Exit waits.
  it('however long nothing is answered, no more than two requests are left open', async () => {
    const manager = MarketDataManager.getInstance()
    manager.subscribe('NIFTY', 'NSE_INDEX', 'LTP', () => undefined)
    for (const url of ['/auth/csrf-token', '/api/websocket/config', '/api/websocket/apikey'])
      requests[url] = 'hang'
    void manager.connect()
    let most = 0
    for (let second = 0; second < 600; second += 1) {
      await time(1_000)
      most = Math.max(most, waiting)
    }
    expect(most).toBeGreaterThan(0)
    expect(most).toBeLessThanOrEqual(2)
  })

  it('REST quotes for a long list that opens meanwhile are asked for in one read', async () => {
    const manager = MarketDataManager.getInstance()
    BODIES['/api/v1/multiquotes'] = { status: 'success', results: [] }
    manager.subscribe('NIFTY', 'NSE_INDEX', 'LTP', () => undefined)
    requests = { '/api/websocket/config': 'fail' }
    await manager.connect()
    await time(8_000)
    expect(manager.getState().isFallbackMode).toBe(true)
    await time(5_000 - ((Date.now() - 0) % 5_000) + 100)
    const so = polls()
    for (let n = 0; n < 250; n += 1) manager.subscribe(`S${n}`, 'NSE', 'LTP', () => undefined)
    await time(60)
    expect(polls() - so).toBeLessThanOrEqual(2)
    const body = JSON.parse(String(asked.mock.calls[asked.mock.calls.length - 1][1]?.body))
    expect(body.symbols).toHaveLength(251)
  })

  it('REST quotes stand in after three failures, also when the proxy only closes politely', async () => {
    const manager = MarketDataManager.getInstance()
    manager.subscribe('NIFTY', 'NSE_INDEX', 'LTP', () => undefined)
    await manager.connect()
    for (const wait of [1_000, 2_000, 4_000]) {
      expect(polls()).toBe(0)
      last().open()
      await time(0)
      last().end(4401) // "auth timeout": it took the socket and never answered
      await time(wait)
    }
    expect(polls()).toBeGreaterThan(0)
    expect(manager.getState().isFallbackMode).toBe(true)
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

  it('is up a second after the login, however long it has waited', async () => {
    const manager = MarketDataManager.getInstance()
    manager.subscribe('NIFTY', 'NSE_INDEX', 'LTP', () => undefined)
    BODIES['/api/v1/multiquotes'] = { status: 'error', message: 'Invalid token' }
    FakeSocket.refuses = 'BROKER_ERROR'
    await manager.connect()
    await time(3_600_000)
    // One a minute, each open for that minute, in which a login ends it.
    expect(FakeSocket.made.length).toBeGreaterThan(50)
    expect(FakeSocket.made.length).toBeLessThan(62)
    // REST quotes have no login either: soon they are asked for every 40 s, not every 5 s.
    expect(polls()).toBeGreaterThan(80)
    expect(polls()).toBeLessThan(100)
    FakeSocket.refuses = false
    const made = FakeSocket.made.length
    expect(last().closedWith).toBeNull()
    last().end(1012)
    await time(1_000)
    expect(FakeSocket.made).toHaveLength(made + 1)
    await signIn()
    expect(manager.getState().isFallbackMode).toBe(false)
  })

  it('for a feed the broker did not take is tried again in seconds, with REST quotes meanwhile', async () => {
    const manager = MarketDataManager.getInstance()
    manager.subscribe('NIFTY', 'NSE_INDEX', 'LTP', () => undefined)
    BODIES['/api/v1/multiquotes'] = {
      status: 'success',
      results: [{ symbol: 'NIFTY', exchange: 'NSE_INDEX', data: { ltp: 25_300 } }],
    }
    FakeSocket.refuses = 'BROKER_CONNECTION_ERROR'
    await manager.connect()
    await time(1_000)
    expect(polls()).toBe(1)
    expect(manager.getCachedData('NIFTY', 'NSE_INDEX')?.data.ltp).toBe(25_300)
    await time(2_200)
    expect(FakeSocket.made).toHaveLength(2)
    await time(300_000)
    // 2, 4, 8 ... up to 60 s, and quotes every 5 s all the while.
    expect(FakeSocket.made.length).toBeLessThan(12)
    expect(polls()).toBeGreaterThan(55)
    FakeSocket.refuses = false
    MarketDataManager.getInstance().wake() // he looks at the page again
    await time(0)
    await signIn()
    expect(manager.getState()).toMatchObject({ isFallbackMode: false, error: null })
  })

  it('for want of an API key says so for as long as it lasts', async () => {
    const key = BODIES['/api/websocket/apikey']
    BODIES['/api/websocket/apikey'] = { status: 'error' }
    const manager = MarketDataManager.getInstance()
    await manager.connect()
    last().open()
    await time(0)
    const said = 'No API key found - please generate one at /apikey'
    expect(manager.getState().error).toBe(said)
    await time(60_500)
    expect(manager.getState()).toMatchObject({ connectionState: 'disconnected', error: said })
    BODIES['/api/websocket/apikey'] = key
  })
})

describe('a feed that has gone quiet', () => {
  const pings = (socket: FakeSocket) => socket.sent.filter((each) => each.action === 'ping').length

  it('is asked after 10 s whether it is there, every 20 s, and one that answers is kept', async () => {
    const socket = await connected()
    await time(9_999)
    expect(pings(socket)).toBe(0)
    await time(1)
    expect(pings(socket)).toBe(1)
    await time(20_000)
    expect(pings(socket)).toBe(2)
    await time(600_000)
    expect(pings(socket)).toBe(32)
    expect(state()).toBe('authenticated')
    expect(FakeSocket.made).toHaveLength(1)
  })

  it.each([
    ['back an hour', -3_600_000],
    ['back a second and a half', -1_500],
    ['on by ten minutes', 600_000],
  ])('is judged by no clock: the phone sets its own %s', async (_name, by) => {
    const socket = await connected()
    await time(10_010) // the question is out
    vi.setSystemTime(Date.now() + by)
    await time(120_000)
    expect(socket.closedWith).toBeNull()
    expect(FakeSocket.made).toHaveLength(1)
    socket.there = false
    await time(30_000)
    expect(socket.closedWith).toBe('No answer')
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
    await time(10_000 + 10_000)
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

  it('and one that is down is not tried, nor its quotes asked for, for a hidden page', async () => {
    const manager = MarketDataManager.getInstance()
    manager.subscribe('NIFTY', 'NSE_INDEX', 'LTP', () => undefined)
    await manager.connect()
    for (let n = 0; n < 5; n += 1) {
      last().end(1006, false)
      await time(20_000)
    }
    last().end(1006, false)
    expect(manager.getState().isFallbackMode).toBe(true)
    manager.pauseConnection()
    const [made, so] = [FakeSocket.made.length, polls()]
    await time(600_000)
    expect(FakeSocket.made).toHaveLength(made)
    expect(polls()).toBe(so)
    expect(state()).toBe('paused')
    await manager.resumeConnection()
    await signIn()
  })
})
