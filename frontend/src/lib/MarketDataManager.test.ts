import { afterEach, describe, expect, it, vi } from 'vitest'
import { MarketDataManager } from './MarketDataManager'

interface Deferred<T> {
  promise: Promise<T>
  resolve: (value: T) => void
}

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((done) => {
    resolve = done
  })
  return { promise, resolve }
}

interface ManagerHarness {
  fallbackMode: boolean
  apiKey: string | null
  enableFallbackMode: () => Promise<void>
  fetchMarketDataViaRest: () => Promise<void>
  disableFallbackMode: () => void
  startFallbackPolling: () => void
  handleMessage: (event: MessageEvent) => void
}

describe('MarketDataManager fallback sequencing', () => {
  afterEach(() => {
    MarketDataManager.resetInstance()
    vi.unstubAllGlobals()
  })

  it('does not let an old REST fallback session replace a newer WebSocket tick', async () => {
    const response = deferred<Response>()
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input)
        if (url === '/api/v1/multiquotes') return response.promise
        if (url === '/auth/csrf-token') {
          return Promise.resolve(
            new Response(JSON.stringify({ csrf_token: 'csrf' }), { status: 200 })
          )
        }
        if (url === '/api/websocket/apikey') {
          return Promise.resolve(
            new Response(JSON.stringify({ status: 'success', api_key: 'key' }), { status: 200 })
          )
        }
        return Promise.reject(new Error(`Unexpected fetch: ${url}`))
      })
    )

    const manager = MarketDataManager.getInstance()
    const received: number[] = []
    manager.subscribe('NIFTY13AUG2624600CE', 'NFO', 'Depth', (update) => {
      if (update.data.ltp !== undefined) received.push(update.data.ltp)
    })

    const harness = manager as unknown as ManagerHarness
    harness.fallbackMode = true
    harness.apiKey = 'key'
    const pendingFallback = harness.fetchMarketDataViaRest()

    harness.handleMessage(
      new MessageEvent('message', {
        data: JSON.stringify({
          type: 'market_data',
          symbol: 'NIFTY13AUG2624600CE',
          exchange: 'NFO',
          data: { ltp: 200 },
        }),
      })
    )
    harness.disableFallbackMode()
    const startFallbackPolling = vi
      .spyOn(harness, 'startFallbackPolling')
      .mockImplementation(() => {})
    await harness.enableFallbackMode()
    expect(startFallbackPolling).toHaveBeenCalledOnce()
    response.resolve(
      new Response(
        JSON.stringify({
          status: 'success',
          results: [
            {
              symbol: 'NIFTY13AUG2624600CE',
              exchange: 'NFO',
              data: { ltp: 100 },
            },
          ],
        })
      )
    )
    await pendingFallback

    expect(received).toEqual([200])
    expect(manager.getCachedData('NIFTY13AUG2624600CE', 'NFO')).toMatchObject({
      data: { ltp: 200 },
      updateSource: 'websocket',
    })
  })
})

// SUDARSHAN (M11.3): the normalized tick reaches consumers whole.
describe('MarketDataManager keeps the whole tick', () => {
  afterEach(() => {
    MarketDataManager.resetInstance()
  })

  function tick(manager: MarketDataManager, data: Record<string, unknown>): void {
    const harness = manager as unknown as ManagerHarness
    harness.handleMessage(
      new MessageEvent('message', {
        data: JSON.stringify({
          type: 'market_data',
          symbol: 'NIFTY27OCT2625100CE',
          exchange: 'NFO',
          mode: 2,
          data,
        }),
      })
    )
  }

  it('keeps every numeric field and the greeks of a quote tick', () => {
    const manager = MarketDataManager.getInstance()
    manager.subscribe('NIFTY27OCT2625100CE', 'NFO', 'Quote', () => {})

    tick(manager, {
      symbol: 'NIFTY27OCT2625100CE',
      exchange: 'NFO',
      token: 'NSE_FO|12345',
      ltp: 101.5,
      open: 90,
      high: 110,
      low: 88,
      close: 95.25,
      prev_close: 95.25,
      volume: 123450,
      last_trade_quantity: 75,
      last_trade_time: 1760945399000,
      average_price: 99.87,
      total_buy_quantity: 50000,
      total_sell_quantity: 60000,
      oi: 4567800,
      iv: 0.1432,
      greeks: { delta: 0.52, gamma: 0.0011, theta: -12.3, vega: 9.8, rho: 0 },
      timestamp: 1760945400123,
      cas_eligible: true,
    })

    const cached = manager.getCachedData('NIFTY27OCT2625100CE', 'NFO')?.data
    expect(cached).toEqual({
      ltp: 101.5,
      open: 90,
      high: 110,
      low: 88,
      close: 95.25,
      volume: 123450,
      change: undefined,
      change_percent: undefined,
      timestamp: 1760945400123,
      bid_price: undefined,
      ask_price: undefined,
      bid_size: undefined,
      ask_size: undefined,
      depth: undefined,
      prev_close: 95.25,
      last_trade_quantity: 75,
      last_trade_time: 1760945399000,
      average_price: 99.87,
      total_buy_quantity: 50000,
      total_sell_quantity: 60000,
      oi: 4567800,
      iv: 0.1432,
      greeks: { delta: 0.52, gamma: 0.0011, theta: -12.3, vega: 9.8, rho: 0 },
    })
  })

  it('keeps the last value of a field a later tick leaves out', () => {
    const manager = MarketDataManager.getInstance()
    manager.subscribe('NIFTY27OCT2625100CE', 'NFO', 'Quote', () => {})

    tick(manager, { ltp: 101.5, oi: 4567800, prev_close: 95.25, greeks: { delta: 0.52 } })
    tick(manager, { ltp: 102 })

    expect(manager.getCachedData('NIFTY27OCT2625100CE', 'NFO')?.data).toMatchObject({
      ltp: 102,
      oi: 4567800,
      prev_close: 95.25,
      greeks: { delta: 0.52, gamma: null, theta: null, vega: null, rho: null },
    })
  })

  it('keeps a greek the broker could not compute as unknown, never as 0', () => {
    const manager = MarketDataManager.getInstance()
    manager.subscribe('NIFTY27OCT2625100CE', 'NFO', 'Quote', () => {})

    tick(manager, {
      ltp: 0.05,
      greeks: { delta: null, gamma: null, theta: null, vega: null, rho: 0 },
    })

    expect(manager.getCachedData('NIFTY27OCT2625100CE', 'NFO')?.data.greeks).toEqual({
      delta: null,
      gamma: null,
      theta: null,
      vega: null,
      rho: 0,
    })
  })

  it('ignores greeks that carry nothing', () => {
    const manager = MarketDataManager.getInstance()
    manager.subscribe('NIFTY27OCT2625100CE', 'NFO', 'Quote', () => {})

    tick(manager, { ltp: 101.5, greeks: {} })
    tick(manager, { ltp: 101.5, greeks: 'n/a' })

    expect(manager.getCachedData('NIFTY27OCT2625100CE', 'NFO')?.data.greeks).toBeUndefined()
  })
})

// SUDARSHAN (M11.3): every release names its exact mode, so the proxy frees what
// this screen held. Without a mode it frees Quote, whatever was subscribed.
describe('MarketDataManager releases the exact mode it subscribed', () => {
  interface SocketHarness {
    socket: { readyState: number; send: (text: string) => void } | null
    connectionState: string
  }

  function attach(manager: MarketDataManager): Array<Record<string, unknown>> {
    const sent: Array<Record<string, unknown>> = []
    const harness = manager as unknown as SocketHarness
    harness.socket = {
      readyState: WebSocket.OPEN,
      send: (text: string) => sent.push(JSON.parse(text)),
    }
    harness.connectionState = 'authenticated'
    return sent
  }

  afterEach(() => {
    const harness = MarketDataManager.getInstance() as unknown as SocketHarness
    harness.socket = null
    MarketDataManager.resetInstance()
  })

  const release = (symbol: string, exchange: string, mode: string) => ({
    action: 'unsubscribe',
    symbols: [{ symbol, exchange }],
    mode,
  })

  it('releases LTP as LTP', () => {
    const manager = MarketDataManager.getInstance()
    const sent = attach(manager)
    const off = manager.subscribe('NIFTY', 'NSE_INDEX', 'LTP', () => {})
    off()

    expect(sent).toEqual([
      { action: 'subscribe', symbols: [{ symbol: 'NIFTY', exchange: 'NSE_INDEX' }], mode: 'LTP' },
      release('NIFTY', 'NSE_INDEX', 'LTP'),
    ])
  })

  it('releases Depth as Depth', () => {
    const manager = MarketDataManager.getInstance()
    const sent = attach(manager)
    const off = manager.subscribe('NIFTY27OCT2625100CE', 'NFO', 'Depth', () => {})
    off()

    expect(sent[1]).toEqual(release('NIFTY27OCT2625100CE', 'NFO', 'Depth'))
  })

  it('releases Depth while LTP of the same symbol stays, and keeps its data', () => {
    const manager = MarketDataManager.getInstance()
    const sent = attach(manager)
    const offLtp = manager.subscribe('SBIN', 'NSE', 'LTP', () => {})
    const offDepth = manager.subscribe('SBIN', 'NSE', 'Depth', () => {})

    offDepth()
    expect(sent).toHaveLength(3)
    expect(sent[2]).toEqual(release('SBIN', 'NSE', 'Depth'))
    expect(manager.getCachedData('SBIN', 'NSE')).toBeDefined()

    offLtp()
    expect(sent[3]).toEqual(release('SBIN', 'NSE', 'LTP'))
    expect(manager.getCachedData('SBIN', 'NSE')).toBeUndefined()
  })

  it('releases a mode only when its last consumer leaves', () => {
    const manager = MarketDataManager.getInstance()
    const sent = attach(manager)
    const first = manager.subscribe('SBIN', 'NSE', 'Quote', () => {})
    const second = manager.subscribe('SBIN', 'NSE', 'Quote', () => {})

    first()
    expect(sent).toHaveLength(1)
    second()
    expect(sent[1]).toEqual(release('SBIN', 'NSE', 'Quote'))
  })
})

// SUDARSHAN (M3.7): the proxy closes every socket cleanly, with 1012, when the broker login
// changes (the morning auto-login, a manual login, a logout). The browser reports that close as
// clean, so a manager that reconnected only after an unclean close left the screen on
// "Reconnecting" until a reload. A close the server chose reconnects; one the client chose does
// not.
describe('MarketDataManager reconnects after the server closes the socket', () => {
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
    readyState = FakeSocket.CONNECTING
    onopen: (() => void) | null = null
    onclose: ((event: CloseLike) => void) | null = null
    onerror: (() => void) | null = null
    onmessage: ((event: MessageEvent) => void) | null = null
    constructor(readonly url: string) {
      FakeSocket.made.push(this)
    }
    send(): void {}
    close(): void {
      this.readyState = FakeSocket.CLOSED
    }
  }

  function serve(): void {
    vi.stubGlobal('WebSocket', FakeSocket)
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input)
        const body =
          url === '/auth/csrf-token'
            ? { csrf_token: 'csrf' }
            : url === '/api/websocket/config'
              ? { status: 'success', websocket_url: 'ws://proxy.test/' }
              : url === '/api/websocket/apikey'
                ? { status: 'success', api_key: 'key' }
                : null
        if (body === null) return Promise.reject(new Error(`Unexpected fetch: ${url}`))
        return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }))
      })
    )
  }

  afterEach(() => {
    MarketDataManager.resetInstance()
    vi.useRealTimers()
    vi.unstubAllGlobals()
    FakeSocket.made = []
  })

  async function closedBy(event: CloseLike): Promise<number> {
    vi.useFakeTimers()
    serve()
    const manager = MarketDataManager.getInstance()
    await manager.connect()
    expect(FakeSocket.made).toHaveLength(1)
    const first = FakeSocket.made[0]
    first.readyState = FakeSocket.CLOSED
    first.onclose?.(event)
    // Well past the first retry (1 s), and nothing else opens a socket meanwhile.
    for (let step = 0; step < 50; step += 1) await vi.advanceTimersByTimeAsync(100)
    return FakeSocket.made.length
  }

  it("opens a new socket after the proxy's clean 1012 close at a login change", async () => {
    expect(await closedBy({ wasClean: true, code: 1012 })).toBe(2)
  })

  it('opens a new socket after a server says it is going away or busy', async () => {
    expect(await closedBy({ wasClean: true, code: 1001 })).toBe(2)
    MarketDataManager.resetInstance()
    vi.useRealTimers()
    FakeSocket.made = []
    expect(await closedBy({ wasClean: true, code: 1013 })).toBe(2)
  })

  it('still opens a new socket after a dropped connection', async () => {
    expect(await closedBy({ wasClean: false, code: 1006 })).toBe(2)
  })

  // E49: whatever its code. The proxy says 1011 to a phone that slept through two of its pings,
  // 4401 to one too slow to sign in, and a plain 1000 as it restarts; each left the page without
  // prices until another page was opened.
  it.each([1000, 1005, 1008, 1011, 4401])('opens a new socket after a clean %i', async (code) => {
    expect(await closedBy({ wasClean: true, code })).toBe(2)
  })
})
