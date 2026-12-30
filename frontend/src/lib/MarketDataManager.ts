/**
 * MarketDataManager - Singleton class for shared WebSocket connection management
 *
 * Implements:
 * - Single WebSocket connection across all components
 * - Ref-counted subscriptions (only unsubscribe when last consumer leaves)
 * - Callback registry for data fan-out to multiple subscribers
 * - Connection lifecycle management (connect, pause, resume, disconnect)
 * - REST API fallback when WebSocket is unavailable (e.g., after market hours)
 *
 * Fallback behavior:
 * - After 3 consecutive WebSocket connection failures, switches to REST API polling
 * - Polls /api/v1/multiquotes every 5 seconds for subscribed symbols
 * - Automatically switches back to WebSocket when connection is restored
 */

import { fetchCSRFToken } from '@/api/client'
import { readJsonReply } from '@/lib/jsonReply'
import { bookAtOf, TickPace } from '@/sudarshan/live/tickTime' // SUDARSHAN (M5.22)

export interface DepthLevel {
  price: number
  quantity: number
  orders?: number
}

// SUDARSHAN (M11.3): option greeks as a full-mode tick carries them. null is a
// greek the broker could not compute (an illiquid contract), not a zero.
export interface OptionGreeks {
  delta: number | null
  gamma: number | null
  theta: number | null
  vega: number | null
  rho: number | null
}

export interface MarketData {
  ltp?: number
  open?: number
  high?: number
  low?: number
  /** The previous session's close: the base for change and change %. */
  close?: number
  volume?: number
  change?: number
  change_percent?: number
  /** Tick time. Typed as upstream declares it; most brokers send epoch-ms numbers. */
  timestamp?: string
  bid_price?: number
  ask_price?: number
  bid_size?: number
  ask_size?: number
  depth?: {
    buy: DepthLevel[]
    sell: DepthLevel[]
  }
  // SUDARSHAN (M11.3): the rest of the normalized tick. Present only when the
  // broker sends them; every other numeric field is kept too (handleMessage).
  /** The previous session's close, under its explicit name. */
  prev_close?: number
  /** Time of the last trade, epoch milliseconds. */
  last_trade_time?: number
  last_trade_quantity?: number
  average_price?: number
  total_buy_quantity?: number
  total_sell_quantity?: number
  /** Open interest (derivatives). */
  oi?: number
  /** Implied volatility as the broker sends it (Upstox: a fraction, 0.1314 = 13.14%). */
  iv?: number
  greeks?: OptionGreeks
  /** LTP-mode names: last trade quantity, last trade time and previous close. */
  ltq?: number
  ltt?: number
  cp?: number
  /** Pre-open and closing auction figures, only while an auction runs. */
  indicative_equilibrium_price?: number
  reference_price?: number
  indicative_equilibrium_quantity?: number
  indicative_imbalance_quantity_total?: number
  indicative_imbalance_quantity_market?: number
}

// SUDARSHAN (M11.3): fields handleMessage merges by name; every other finite
// number in a tick is kept as it arrives, so a field the adapter adds later
// reaches consumers without another change here.
const NAMED_FIELDS = new Set([
  'ltp',
  'open',
  'high',
  'low',
  'close',
  'volume',
  'change',
  'change_percent',
  'timestamp',
  'bid_price',
  'ask_price',
  'bid_size',
  'ask_size',
  'depth',
  'greeks',
])

const GREEK_NAMES = ['delta', 'gamma', 'theta', 'vega', 'rho'] as const

/** The greeks in a tick, or undefined when it carries none. */
function readGreeks(value: unknown): OptionGreeks | undefined {
  if (typeof value !== 'object' || value === null) return undefined
  const source = value as Record<string, unknown>
  const greeks: OptionGreeks = { delta: null, gamma: null, theta: null, vega: null, rho: null }
  let found = false
  for (const name of GREEK_NAMES) {
    const reading = source[name]
    if (typeof reading === 'number' && Number.isFinite(reading)) {
      greeks[name] = reading
      found = true
    } else if (reading === null) {
      found = true
    }
  }
  return found ? greeks : undefined
}

export interface SymbolData {
  symbol: string
  exchange: string
  data: MarketData
  lastUpdate?: number
  /** Origin of the latest cache update; only websocket updates prove stream freshness. */
  updateSource?: 'websocket' | 'rest'
  /** Authentication epoch that produced the WebSocket update. */
  connectionEpoch?: number
  /** SUDARSHAN (M5.22): what moment the bid and ask in `data` are of (live/tickTime.ts). */
  bookAt?: number
  /** SUDARSHAN (M5.22): how late the last tick came, by the quickest one of its connection (ms). */
  behind?: number
}

export type SubscriptionMode = 'LTP' | 'Quote' | 'Depth'

export type ConnectionState =
  | 'disconnected'
  | 'connecting'
  | 'connected'
  | 'authenticating'
  | 'authenticated'
  | 'paused'

export type StateListener = (state: {
  connectionState: ConnectionState
  isConnected: boolean
  isAuthenticated: boolean
  isPaused: boolean
  isFallbackMode: boolean
  connectionEpoch: number
  error: string | null
}) => void

export type DataCallback = (data: SymbolData) => void

/** SUDARSHAN (M8.2): how many levels of depth the server granted a reader that asked for 30. */
export type LevelsCallback = (levels: number) => void

interface SubscriptionEntry {
  symbol: string
  exchange: string
  mode: SubscriptionMode
  callbacks: Set<DataCallback>
  refCount: number
  /** SUDARSHAN (M8.2): those of them that asked for 30 levels of depth, each to be told what came of it. */
  deep: Set<LevelsCallback>
  /** SUDARSHAN (M8.2): the server's last answer to them: 30, or 5 where Upstox gives no more. */
  granted: number | null
}

// SUDARSHAN (M8.2): levels a side of the ordinary book, and of the deep one a reader asks for.
const BOOK_LEVELS = 5
const DEEP_LEVELS = 30

// SUDARSHAN P6 D2: a manager that reaches its feed some other way than the owner's proxy (the
// family viewer socket). It never asks for the owner's API key or configuration and never falls
// back to the owner's REST quotes. getInstance() and every owner path are unchanged.
export interface ManagerTransport {
  /** The socket address, read at each connect. */
  url: () => string
  /** Sent once the socket is open; the server answers `{type:'auth', status:'success'}`. */
  authenticate: (socket: WebSocket) => void
  /** What the subscribe message carries for a mode. */
  mode: (mode: SubscriptionMode) => unknown
  /** A message the manager does not read itself (feed state, book changes, subscribe errors). */
  onMessage?: (message: Record<string, unknown>) => void
  /** A close code after which the socket is not opened again (signed out). */
  stopAfter?: readonly number[]
  /** Every close, with its code. */
  onClose?: (code: number) => void
}

// SUDARSHAN (E49): how long one step of a try (a request, the handshake, the sign-in) may go
// unanswered: short at first, for a phone whose network had not woken yet, longer in later tries,
// for one that is only slow.
const STEP_MS = [10_000, 20_000, 30_000] as const
/** SUDARSHAN (E49): a page the server will not sign in is tried again after this at the latest. */
const REFUSED_MS = 60_000
/** SUDARSHAN (E49): nothing heard for this long, and the server is asked whether it is there. */
const QUIET_MS = 10_000
/** SUDARSHAN (E49): how long it may take to answer, and how long when the page has just come back. */
const ANSWER_MS = 10_000
const WAKE_ANSWER_MS = 5_000
/** SUDARSHAN (E49): a step younger than this is the page's return itself, not one it left behind. */
const FRESH_MS = 2_000
/** SUDARSHAN (E49): a sign-in that held this long starts the waits between tries over. */
const STEADY_MS = 10_000

// REST API response types
interface QuotesApiData {
  ltp?: number
  open?: number
  high?: number
  low?: number
  prev_close?: number
  volume?: number
  bid?: number
  ask?: number
  oi?: number
}

interface MultiQuotesResult {
  symbol: string
  exchange: string
  data: QuotesApiData
}

interface MultiQuotesApiResponse {
  status: 'success' | 'error'
  results?: MultiQuotesResult[]
  message?: string
}

export class MarketDataManager {
  private static instance: MarketDataManager | null = null

  private socket: WebSocket | null = null
  private subscriptions: Map<string, SubscriptionEntry> = new Map() // key: "EXCHANGE:SYMBOL:MODE"
  private dataCache: Map<string, SymbolData> = new Map() // key: "EXCHANGE:SYMBOL"
  private stateListeners: Set<StateListener> = new Set()

  private connectionState: ConnectionState = 'disconnected'
  private error: string | null = null
  private reconnectTimeout: ReturnType<typeof setTimeout> | null = null
  private autoReconnect: boolean = true
  private reconnectAttempts: number = 0
  private maxReconnectAttempts: number = 10
  private userDisconnected: boolean = false
  private connectAbortController: AbortController | null = null
  private connectionEpoch: number = 0
  /** SUDARSHAN (E49): when the try under way is given up. */
  private attemptTimeout: ReturnType<typeof setTimeout> | null = null
  /** SUDARSHAN (E49): the next look at a signed-in feed that may have gone quiet. */
  private quietTimeout: ReturnType<typeof setTimeout> | null = null
  /** SUDARSHAN (E49): the server has said something, whatever it was, since the last look. */
  private heard: boolean = false
  /** SUDARSHAN (E49): when the step under way began. */
  private steppedAt: number = 0
  /** SUDARSHAN (E49): when the connection there is, or was, signed in; 0 once it has been counted. */
  private signedInAt: number = 0
  /** SUDARSHAN (E49): the server answered, and would not sign this try in; how often in a row. */
  private refused: boolean = false
  private refusals: number = 0

  // REST API fallback properties
  private fallbackMode: boolean = false
  private fallbackPollingInterval: ReturnType<typeof setInterval> | null = null
  private fallbackPollingRate: number = 5000 // Poll every 5 seconds in fallback mode
  private apiKey: string | null = null
  private consecutiveFailures: number = 0
  private maxConsecutiveFailures: number = 3 // Switch to fallback after 3 consecutive connection failures
  /** Invalidates REST responses that belong to an earlier fallback session. */
  private fallbackGeneration: number = 0
  /** SUDARSHAN (E49): REST reads in a row that brought no quotes, and polls left out for it. */
  private restMissed: number = 0
  private restSkip: number = 0
  /** SUDARSHAN (E49): one read for the symbols that joined just now; the key is being asked for. */
  private restSoon: ReturnType<typeof setTimeout> | null = null
  private keyAsked: boolean = false

  // SUDARSHAN P6 D2: set only on a manager made by `create`.
  private transport: ManagerTransport | null = null

  // SUDARSHAN (M5.22): whether the socket's ticks paused, and whether they come late.
  private readonly pace = new TickPace()

  private constructor(transport: ManagerTransport | null = null) {
    // Private constructor for singleton pattern
    this.transport = transport
  }

  /** SUDARSHAN P6 D2: a manager of its own that connects through `transport`. */
  static create(transport: ManagerTransport): MarketDataManager {
    return new MarketDataManager(transport)
  }

  static getInstance(): MarketDataManager {
    if (!MarketDataManager.instance) {
      MarketDataManager.instance = new MarketDataManager()
    }
    return MarketDataManager.instance
  }

  // For testing purposes only
  static resetInstance(): void {
    if (MarketDataManager.instance) {
      MarketDataManager.instance.disconnect()
      MarketDataManager.instance = null
    }
  }

  /**
   * Subscribe to market data for a symbol
   * Returns an unsubscribe function
   *
   * SUDARSHAN (M8.2): a reader that gives `onLevels` asks for 30 levels of depth for as long as it
   * stays, and is told how many the server granted. The symbol goes back to five when the last
   * such reader leaves.
   */
  subscribe(
    rawSymbol: string,
    rawExchange: string,
    mode: SubscriptionMode,
    callback: DataCallback,
    onLevels?: LevelsCallback // SUDARSHAN (M8.2)
  ): () => void {
    // Normalize to uppercase for consistent cache keys across WebSocket and REST
    const symbol = rawSymbol.toUpperCase()
    const exchange = rawExchange.toUpperCase()
    const key = `${exchange}:${symbol}:${mode}`
    const dataKey = `${exchange}:${symbol}`

    let entry = this.subscriptions.get(key)

    if (entry) {
      // Existing subscription - add callback and increment ref count
      entry.callbacks.add(callback)
      entry.refCount++
      // SUDARSHAN (M8.2): the first to ask for 30 levels moves the subscription up.
      if (onLevels) {
        entry.deep.add(onLevels)
        if (entry.deep.size > 1) {
          if (entry.granted !== null) onLevels(entry.granted)
        } else if (this.connectionState === 'authenticated') {
          this.sendSubscribe([{ symbol, exchange }], mode, DEEP_LEVELS)
        }
      }

      // Send cached data immediately if available
      const cached = this.dataCache.get(dataKey)
      if (cached) {
        callback(cached)
      }
    } else {
      // New subscription
      entry = {
        symbol,
        exchange,
        mode,
        callbacks: new Set([callback]),
        refCount: 1,
        deep: new Set(onLevels ? [onLevels] : []), // SUDARSHAN (M8.2)
        granted: null,
      }
      this.subscriptions.set(key, entry)

      // Initialize cache entry
      if (!this.dataCache.has(dataKey)) {
        this.dataCache.set(dataKey, { symbol, exchange, data: {} })
      }

      // Send subscribe message if connected and authenticated
      if (this.connectionState === 'authenticated') {
        this.sendSubscribe([{ symbol, exchange }], mode, onLevels ? DEEP_LEVELS : undefined)
      } else if (this.fallbackMode && this.apiKey) {
        // In fallback mode - start polling if not already running
        if (!this.fallbackPollingInterval) {
          this.startFallbackPolling()
        } else {
          this.readSoon() // SUDARSHAN (E49)
        }
      }
    }

    // Return unsubscribe function
    return () => {
      this.unsubscribe(symbol, exchange, mode, callback, onLevels)
    }
  }

  private unsubscribe(
    rawSymbol: string,
    rawExchange: string,
    mode: SubscriptionMode,
    callback: DataCallback,
    onLevels?: LevelsCallback // SUDARSHAN (M8.2)
  ): void {
    const symbol = rawSymbol.toUpperCase()
    const exchange = rawExchange.toUpperCase()
    const key = `${exchange}:${symbol}:${mode}`
    const entry = this.subscriptions.get(key)

    if (!entry) return

    entry.callbacks.delete(callback)
    entry.refCount--
    // SUDARSHAN (M8.2): the last reader of 30 levels left and others stay: back to five.
    if (onLevels && entry.deep.delete(onLevels) && entry.deep.size === 0) {
      entry.granted = null
      if (entry.refCount > 0 && this.connectionState === 'authenticated') {
        this.sendSubscribe([{ symbol, exchange }], mode, BOOK_LEVELS)
      }
    }

    // Only send unsubscribe when last consumer leaves
    if (entry.refCount <= 0) {
      this.subscriptions.delete(key)

      // Check if any other mode still needs this symbol
      const symbolStillNeeded = Array.from(this.subscriptions.values()).some(
        (e) => e.symbol === symbol && e.exchange === exchange
      )

      if (!symbolStillNeeded) {
        // Clean up cache
        const dataKey = `${exchange}:${symbol}`
        this.dataCache.delete(dataKey)
      }
      this.forgetBook(symbol, exchange) // SUDARSHAN (M5.22)

      // SUDARSHAN (M11.3): release this exact mode on the server, whatever other
      // mode of the symbol stays. The proxy reads an unsubscribe without a mode as
      // Quote, so LTP and Depth were never released, and a Depth leaving while LTP
      // stayed sent nothing at all.
      if (this.connectionState === 'authenticated') {
        this.sendUnsubscribe([{ symbol, exchange }], mode)
      }

      // Stop fallback polling if no more subscriptions
      if (this.subscriptions.size === 0 && this.fallbackMode) {
        this.stopFallbackPolling()
      }
    }
    if (onLevels) this.trimHeldBook(symbol, exchange)
  }

  /**
   * SUDARSHAN (M8.2): the book as this tab asked for it. Every reader of a symbol shares one
   * cache line, so with no reader of 30 levels left, the line and a frame already on its way
   * hold five: levels that no longer move are never kept.
   */
  private bookFor(symbol: string, exchange: string, book: MarketData['depth']) {
    if (!book || this.subscriptions.get(`${exchange}:${symbol}:Depth`)?.deep.size) return book
    const { buy, sell } = book
    if (!((buy?.length ?? 0) > BOOK_LEVELS || (sell?.length ?? 0) > BOOK_LEVELS)) return book
    return { ...book, buy: buy?.slice(0, BOOK_LEVELS), sell: sell?.slice(0, BOOK_LEVELS) }
  }

  /** SUDARSHAN (M5.22): since when ticks have come without a pause, by this phone's clock; null
   *  before the first. A price from before that may have changed unseen (live/tickTime.ts). */
  getTickingSince(): number | null {
    return this.pace.since
  }

  /** SUDARSHAN (M5.22): with only last prices followed, the bid and ask of a line are no longer
   *  kept up, so their time goes and a later reader waits for their next tick. */
  private forgetBook(symbol: string, exchange: string): void {
    const key = `${exchange}:${symbol}`
    const held = this.dataCache.get(key)
    if (held?.bookAt === undefined) return
    if (this.subscriptions.has(`${key}:Quote`) || this.subscriptions.has(`${key}:Depth`)) return
    this.dataCache.set(key, { ...held, bookAt: undefined })
  }

  /** SUDARSHAN (M8.2): the answer to a subscribe, for whoever asked for 30 levels. */
  private noteLevels(answers: unknown): void {
    if (!Array.isArray(answers)) return
    for (const { symbol, exchange, depth } of answers) {
      const entry = this.subscriptions.get(`${exchange}:${symbol}:Depth`)
      if (!entry?.deep.size || typeof depth !== 'number') continue
      entry.granted = depth
      for (const heard of entry.deep) heard(depth)
    }
  }

  private trimHeldBook(symbol: string, exchange: string): void {
    const held = this.dataCache.get(`${exchange}:${symbol}`)
    if (!held) return
    const depth = this.bookFor(symbol, exchange, held.data.depth)
    if (depth === held.data.depth) return
    this.dataCache.set(`${exchange}:${symbol}`, { ...held, data: { ...held.data, depth } })
  }

  /**
   * Add a listener for connection state changes
   */
  addStateListener(listener: StateListener): () => void {
    this.stateListeners.add(listener)

    // Immediately notify with current state
    listener(this.getState())

    return () => {
      this.stateListeners.delete(listener)
    }
  }

  getState() {
    return {
      connectionState: this.connectionState,
      isConnected:
        this.connectionState === 'connected' ||
        this.connectionState === 'authenticating' ||
        this.connectionState === 'authenticated',
      isAuthenticated: this.connectionState === 'authenticated',
      isPaused: this.connectionState === 'paused',
      isFallbackMode: this.fallbackMode,
      connectionEpoch: this.connectionEpoch,
      error: this.error,
    }
  }

  /**
   * Check if currently in REST API fallback mode
   */
  isFallback(): boolean {
    return this.fallbackMode
  }

  /**
   * Get cached data for a symbol
   */
  getCachedData(symbol: string, exchange: string): SymbolData | undefined {
    return this.dataCache.get(`${exchange.toUpperCase()}:${symbol.toUpperCase()}`)
  }

  /**
   * Get all cached data
   */
  getAllCachedData(): Map<string, SymbolData> {
    return new Map(this.dataCache)
  }

  /**
   * Set auto-reconnect behavior
   */
  setAutoReconnect(enabled: boolean): void {
    this.autoReconnect = enabled
  }

  /**
   * Get current auto-reconnect setting
   */
  getAutoReconnect(): boolean {
    return this.autoReconnect
  }

  /**
   * Connect to WebSocket server
   */
  async connect(): Promise<void> {
    // Guard against multiple connections - check all active/connecting states
    if (
      this.socket?.readyState === WebSocket.OPEN ||
      this.socket?.readyState === WebSocket.CONNECTING ||
      this.connectionState === 'connecting' ||
      this.connectionState === 'connected' ||
      this.connectionState === 'authenticating' ||
      this.connectionState === 'authenticated'
    ) {
      return
    }

    // Clear user disconnect flag when starting a new connection
    this.userDisconnected = false
    this.clearRetry() // SUDARSHAN (E49): this is the try that was waited for
    this.refused = false

    // Abort any previous connect attempt
    this.connectAbortController?.abort()
    this.connectAbortController = new AbortController()
    const abortSignal = this.connectAbortController.signal
    this.step() // SUDARSHAN (E49)

    // SUDARSHAN P6 D2: a transport of its own takes its own, shorter path.
    if (this.transport) return this.connectViaTransport(this.transport)

    this.setConnectionState('connecting')
    this.error = null

    try {
      const csrfToken = await fetchCSRFToken(abortSignal)

      // Check if disconnect was called during async operation. SUDARSHAN (E49): whoever ended this
      // try has set the state, and a newer try may be under way: it is not touched here.
      if (abortSignal.aborted) return
      this.step() // SUDARSHAN (E49), here and after each answer below

      // Get WebSocket config
      const configResponse = await fetch('/api/websocket/config', {
        headers: { 'X-CSRFToken': csrfToken },
        credentials: 'include',
        cache: 'no-store', // SUDARSHAN (E49), as the token's
        signal: abortSignal,
      })
      const configData = await readJsonReply(configResponse)

      if (configData.status !== 'success') {
        throw new Error('Failed to get WebSocket configuration')
      }

      // Check again after config fetch
      if (abortSignal.aborted) return
      this.step()

      const wsUrl = configData.websocket_url
      const socket = new WebSocket(wsUrl)

      socket.onopen = async () => {
        // Check if disconnect was called before socket opened. SUDARSHAN (E49): or this socket was
        // let go of (a pause, a try given up), here and after each wait below.
        if (this.socket !== socket) {
          socket.close(1000, 'User disconnect during connection')
          return
        }

        // SUDARSHAN (E49): the tries are counted until it has signed in, not until it is open.
        this.setConnectionState('connected')
        this.step()

        try {
          // Get API key for authentication
          const authCsrfToken = await fetchCSRFToken(abortSignal)

          // Check again after async operation
          if (this.socket !== socket) {
            socket.close(1000, 'User disconnect during authentication')
            return
          }
          this.step()

          const apiKeyResponse = await fetch('/api/websocket/apikey', {
            headers: { 'X-CSRFToken': authCsrfToken },
            credentials: 'include',
            cache: 'no-store', // SUDARSHAN (E49)
            signal: abortSignal,
          })
          const apiKeyData = await readJsonReply(apiKeyResponse)

          // Check again after API key fetch
          if (this.socket !== socket) {
            socket.close(1000, 'User disconnect during authentication')
            return
          }

          if (apiKeyData.status === 'success' && apiKeyData.api_key) {
            this.setConnectionState('authenticating')
            this.step()
            socket.send(JSON.stringify({ action: 'authenticate', api_key: apiKeyData.api_key }))
          } else {
            this.setError('No API key found - please generate one at /apikey')
            this.refuse() // SUDARSHAN (E49)
          }
        } catch (err) {
          // SUDARSHAN (E49): the key could not be read (a phone's network just back): try again.
          if (this.socket === socket) this.giveUp(`Authentication error: ${err}`)
        }
      }

      socket.onclose = (event) => {
        // SUDARSHAN (E49): one this manager let go of says nothing more. The close of a dead
        // connection comes seconds late, and took the new one's place and state with it.
        if (this.socket !== socket) return
        this.socket = null
        this.clearAttempt()
        this.clearQuiet()
        // The broker login a refused page waited for has come.
        if (event.code === 1012 && this.refused) this.reconnectAttempts = this.refusals = 0
        const signedIn = this.connectionState === 'authenticated'

        if (this.connectionState !== 'paused') {
          this.setConnectionState('disconnected')
        }

        // Track consecutive failures for fallback trigger. SUDARSHAN (E49): a socket that ends
        // before it is signed in is one, however clean its close (the proxy's 4401).
        if (!event.wasClean || !signedIn) {
          this.consecutiveFailures++
        }

        // SUDARSHAN (M3.7, E49): a close that reaches here is the other side's, whatever its code,
        // and it leaves the screen without prices: the proxy's 1012 when the broker login changes,
        // its 1011 to a phone that slept through two of its pings, its 4401 to one too slow to
        // sign in, its plain 1000 as it restarts. All are tried again. A close this manager asks
        // for (pause, disconnect) let the socket go first and never comes this far.
        // REST quotes stand in after three failures, as the head of this file says; with OpenAlgo up
        // and its price proxy down they waited for ten tries, three minutes.
        if (
          this.consecutiveFailures >= this.maxConsecutiveFailures ||
          this.reconnectAttempts >= this.maxReconnectAttempts
        ) {
          void this.enableFallbackMode()
        }
        this.retry()
      }

      socket.onerror = () => {
        if (this.socket !== socket) return // SUDARSHAN (E49)
        this.consecutiveFailures++
        this.setError('WebSocket connection error')
      }

      socket.onmessage = (event) => {
        if (this.socket !== socket) return // SUDARSHAN (E49)
        this.heard = true
        this.handleMessage(event)
      }

      this.socket = socket
    } catch (err) {
      if (abortSignal.aborted) return // SUDARSHAN (E49): as above
      this.clearAttempt()
      this.consecutiveFailures++
      this.setError(`Connection failed: ${err}`)
      this.setConnectionState('disconnected')

      // Check if we should switch to fallback mode
      if (this.consecutiveFailures >= this.maxConsecutiveFailures) {
        this.enableFallbackMode()
      }
      // SUDARSHAN (E49): and it is tried again. One request that failed as a phone came back to the
      // page left the prices "Reconnecting" for good (4 minutes on 30 Dec 2026, until another page
      // was opened).
      this.retry()
    }
  }

  /**
   * SUDARSHAN P6 D2: connect through a transport of the manager's own. No owner endpoint is
   * asked for anything, there is no REST fallback, and a drop is retried without limit (the
   * viewer's words are "Reconnecting" for as long as it takes) unless the server closed the
   * socket with a code that says the session is over.
   */
  private connectViaTransport(transport: ManagerTransport): void {
    this.setConnectionState('connecting')
    this.error = null
    let socket: WebSocket
    try {
      socket = new WebSocket(transport.url())
    } catch (err) {
      this.setError(`Connection failed: ${err}`)
      this.setConnectionState('disconnected')
      this.clearAttempt()
      this.retry()
      return
    }
    socket.onopen = () => {
      if (this.socket !== socket) {
        socket.close(1000, 'User disconnect during connection')
        return
      }
      this.setConnectionState('authenticating')
      this.step() // SUDARSHAN (E49)
      transport.authenticate(socket)
    }
    socket.onmessage = (event) => {
      if (this.socket === socket) this.handleMessage(event)
    }
    socket.onerror = () => {
      if (this.socket === socket) this.setError('WebSocket connection error')
    }
    socket.onclose = (event) => {
      if (this.socket !== socket) return
      this.socket = null
      this.clearAttempt()
      this.setConnectionState('disconnected')
      transport.onClose?.(event.code)
      if (transport.stopAfter?.includes(event.code)) return
      this.retry()
    }
    this.socket = socket
  }

  // ---- SUDARSHAN (E49): a connection that is down is tried again until it is up ----

  /** Another try after a wait that doubles to 30 s, and to a minute once ten have failed. */
  private retry(): void {
    if (!this.autoReconnect || this.userDisconnected || this.connectionState === 'paused') return
    // One that signs in and is closed at once, over and over, still waits longer each time.
    if (this.signedInAt && Date.now() - this.signedInAt >= STEADY_MS) this.reconnectAttempts = 0
    this.signedInAt = 0
    this.reconnectAttempts++
    const longest = this.reconnectAttempts > this.maxReconnectAttempts ? 60_000 : 30_000
    const delay = Math.min(1000 * 2 ** (this.reconnectAttempts - 1), longest)
    this.clearRetry()
    this.reconnectTimeout = setTimeout(() => {
      this.reconnectTimeout = null
      void this.connect()
    }, delay)
  }

  private clearRetry(): void {
    if (this.reconnectTimeout) clearTimeout(this.reconnectTimeout)
    this.reconnectTimeout = null
  }

  /** The try has come a step further, and the next step has its own time to be answered. */
  private step(): void {
    this.steppedAt = Date.now()
    this.endBy(STEP_MS[Math.min(this.reconnectAttempts, STEP_MS.length - 1)])
  }

  /** The try under way ends by then: a request or a handshake lost on the way never answers. */
  private endBy(within: number): void {
    this.clearAttempt()
    this.attemptTimeout = setTimeout(() => {
      this.attemptTimeout = null
      if (this.connectionState !== 'authenticated') this.giveUp('The live feed did not answer')
    }, within)
  }

  /**
   * The server is there, and will not sign this page in. The socket stays: the server closes it
   * (1012) the moment a broker login changes. REST quotes stand in meanwhile, and it is tried again
   * in a minute, or in seconds, later each time, when the broker has a login and did not take the
   * feed, since no login is coming then.
   */
  private refuse(code?: string): void {
    this.refused = true
    this.refusals++
    this.steppedAt = Date.now()
    if (!this.transport) void this.enableFallbackMode()
    const feed = code === 'BROKER_CONNECTION_ERROR' || code === 'BROKER_INIT_ERROR'
    this.endBy(feed ? Math.min(1000 * 2 ** this.refusals, REFUSED_MS) : REFUSED_MS)
  }

  private clearAttempt(): void {
    if (this.attemptTimeout) clearTimeout(this.attemptTimeout)
    this.attemptTimeout = null
  }

  /** Let go of the try or the socket there is, and try again. */
  private giveUp(why: string): void {
    this.letGo()
    // A refused one has had its wait, and the server's own reason stands.
    if (this.refused) this.reconnectAttempts = 0
    else {
      this.consecutiveFailures++
      this.setError(why)
    }
    this.setConnectionState('disconnected')
    if (!this.transport && this.consecutiveFailures >= this.maxConsecutiveFailures) {
      void this.enableFallbackMode()
    }
    this.retry()
  }

  /** End the try and the socket there is. What either says later is not heard (`this.socket`). */
  private letGo(reason = 'No answer'): void {
    this.clearAttempt()
    this.clearQuiet()
    this.connectAbortController?.abort()
    this.connectAbortController = null
    const socket = this.socket
    if (!socket) return
    this.socket = null
    socket.close(1000, reason)
    this.transport?.onClose?.(1000)
  }

  /**
   * Look, once it has said nothing for `QUIET_MS`, whether the feed is still there. A phone's
   * connection can die without a word (a lift, another mast), and the page would go on showing old
   * prices from a socket that reads as open. A transport's server is not asked: only the owner's
   * proxy answers a ping.
   */
  private listen(): void {
    this.clearQuiet()
    if (this.transport) return
    this.heard = false // no clock is read: a phone sets its own back and forth
    this.quietTimeout = setTimeout(
      () => (this.heard ? this.listen() : this.ask(ANSWER_MS)),
      QUIET_MS
    )
  }

  private clearQuiet(): void {
    if (this.quietTimeout) clearTimeout(this.quietTimeout)
    this.quietTimeout = null
  }

  /** Ask the server for a word; without one in that time the socket is taken for dead. */
  private ask(within: number): void {
    this.clearQuiet()
    this.heard = false
    this.socket?.send(JSON.stringify({ action: 'ping', timestamp: Date.now() }))
    this.quietTimeout = setTimeout(() => {
      if (this.heard) this.listen()
      else this.giveUp('The live feed stopped answering')
    }, within)
  }

  /**
   * The page came back into view, or the network did: what is down is tried now, not at the end of
   * its wait; a try that was left waiting for an answer is begun anew; and what reads as up is
   * asked whether it is. One that nobody asked for, or that is paused, is left as it is.
   */
  wake(): void {
    if (this.connectionState === 'authenticated') {
      if (!this.transport) this.ask(WAKE_ANSWER_MS)
      return
    }
    const tries = this.attemptTimeout !== null
    if (!tries && !this.reconnectTimeout) return
    this.reconnectAttempts = 0
    this.refusals = 0
    const age = Date.now() - this.steppedAt
    if (tries && age >= 0 && age < FRESH_MS) {
      // The page's return, its focus and `online` come together, and the try that the first of them
      // began goes on; so does one that began just before, but not for long without an answer.
      this.endBy(WAKE_ANSWER_MS)
      return
    }
    this.letGo()
    this.setConnectionState('disconnected')
    void this.connect()
  }

  /**
   * Disconnect from WebSocket server
   */
  disconnect(): void {
    // Mark as user-initiated disconnect to prevent zombie connections
    this.userDisconnected = true

    // Abort any in-progress connection attempt
    this.letGo('User disconnect')
    this.clearRetry()
    this.reconnectAttempts = 0
    this.refusals = 0

    // Stop fallback polling on disconnect
    this.fallbackGeneration += 1
    this.stopFallbackPolling()
    this.fallbackMode = false
    this.consecutiveFailures = 0
    this.apiKey = null

    this.setConnectionState('disconnected')
  }

  /**
   * Pause connection (e.g., when tab is hidden)
   * Keeps subscriptions in memory for resume
   */
  pauseConnection(): void {
    // SUDARSHAN (E49): one that is down and waits for its next try is paused as well, and so are
    // the REST quotes in its place: nobody reads a hidden page.
    const waits = this.reconnectTimeout !== null
    if (this.connectionState === 'paused' || (this.connectionState === 'disconnected' && !waits)) {
      return
    }

    this.clearRetry()
    this.letGo('Paused')
    this.disableFallbackMode()

    this.setConnectionState('paused')
  }

  /**
   * Resume connection after pause
   * Resubscribes to all active subscriptions
   */
  async resumeConnection(): Promise<void> {
    if (this.connectionState !== 'paused') {
      return
    }

    this.reconnectAttempts = 0 // SUDARSHAN (E49)
    this.refusals = 0
    await this.connect()
  }

  private handleMessage(event: MessageEvent): void {
    try {
      const data = JSON.parse(event.data)
      const type = (data.type || data.status) as string

      switch (type) {
        case 'auth':
          if (data.status === 'success') {
            this.connectionEpoch += 1
            this.setConnectionState('authenticated')
            this.error = null
            this.consecutiveFailures = 0 // Reset failure count on successful auth
            // SUDARSHAN (E49): the try is over, and from here the feed must be heard.
            this.signedInAt = Date.now()
            this.refusals = 0
            this.clearAttempt()
            this.listen()
            // Disable fallback mode now that WebSocket is working
            this.disableFallbackMode()
            // Resubscribe to all active subscriptions
            this.resubscribeAll()
          } else {
            this.setError(`Authentication failed: ${data.message}`)
          }
          break

        case 'market_data': {
          const symbol = (data.symbol as string).toUpperCase()
          const exchange = (data.exchange as string).toUpperCase()
          const marketDataPayload = (data.data || {}) as MarketData
          const dataKey = `${exchange}:${symbol}`

          // Update cache
          const existing = this.dataCache.get(dataKey) || { symbol, exchange, data: {} }
          const newData = { ...existing.data }

          Object.assign(newData, {
            ltp: marketDataPayload.ltp ?? newData.ltp,
            open: marketDataPayload.open ?? newData.open,
            high: marketDataPayload.high ?? newData.high,
            low: marketDataPayload.low ?? newData.low,
            close: marketDataPayload.close ?? newData.close,
            volume: marketDataPayload.volume ?? newData.volume,
            change: marketDataPayload.change ?? newData.change,
            change_percent: marketDataPayload.change_percent ?? newData.change_percent,
            timestamp: marketDataPayload.timestamp ?? newData.timestamp,
            bid_price: marketDataPayload.bid_price ?? newData.bid_price,
            ask_price: marketDataPayload.ask_price ?? newData.ask_price,
            bid_size: marketDataPayload.bid_size ?? newData.bid_size,
            ask_size: marketDataPayload.ask_size ?? newData.ask_size,
            depth: this.bookFor(symbol, exchange, marketDataPayload.depth) ?? newData.depth, // SUDARSHAN (M8.2)
          })

          // SUDARSHAN (M11.3): keep every other numeric field (prev_close, oi, iv,
          // last_trade_time, ...) and the greeks, instead of dropping them here.
          const extra = newData as Record<string, unknown>
          for (const [field, value] of Object.entries(data.data || {})) {
            if (!NAMED_FIELDS.has(field) && typeof value === 'number' && Number.isFinite(value)) {
              extra[field] = value
            }
          }
          const greeks = readGreeks(marketDataPayload.greeks)
          if (greeks) newData.greeks = greeks

          const updatedSymbolData: SymbolData = {
            ...existing,
            data: newData,
            lastUpdate: Date.now(),
            updateSource: 'websocket',
            connectionEpoch: this.connectionEpoch,
            bookAt: bookAtOf(marketDataPayload, Date.now(), existing, this.connectionEpoch), // SUDARSHAN (M5.22)
          }
          // SUDARSHAN (M5.22): one moment for the line and for the pace.
          const arrived = updatedSymbolData.lastUpdate as number
          updatedSymbolData.behind = this.pace.note(
            marketDataPayload,
            arrived,
            this.connectionEpoch
          )
          this.dataCache.set(dataKey, updatedSymbolData)

          // Fan out to all callbacks for this symbol (across all modes)
          this.subscriptions.forEach((entry) => {
            if (entry.symbol === symbol && entry.exchange === exchange) {
              entry.callbacks.forEach((callback) => {
                callback(updatedSymbolData)
              })
            }
          })
          break
        }

        case 'subscribe':
          // Subscription confirmed - no action needed
          this.noteLevels(data.subscriptions) // SUDARSHAN (M8.2)
          break

        case 'error':
          this.setError(`WebSocket error: ${data.message}`)
          // SUDARSHAN (E49): not signed in: no broker login yet, or its feed refused.
          if (this.connectionState === 'authenticating') this.refuse(data.code)
          break

        default:
          // SUDARSHAN P6 D2: what only a transport's owner reads (feed_state, book).
          this.transport?.onMessage?.(data)
      }
    } catch {
      // Ignore parse errors for non-JSON messages
    }
  }

  private sendSubscribe(
    symbols: Array<{ symbol: string; exchange: string }>,
    mode: SubscriptionMode,
    depth?: number // SUDARSHAN (M8.2): levels, when not the usual five
  ): void {
    if (!this.socket || this.socket.readyState !== WebSocket.OPEN) return

    this.socket.send(
      JSON.stringify({
        action: 'subscribe',
        symbols,
        mode: this.transport ? this.transport.mode(mode) : mode, // SUDARSHAN P6 D2
        ...(depth && !this.transport ? { depth } : {}),
      })
    )
  }

  private sendUnsubscribe(
    symbols: Array<{ symbol: string; exchange: string }>,
    mode: SubscriptionMode // SUDARSHAN (M11.3): always the exact mode
  ): void {
    if (!this.socket || this.socket.readyState !== WebSocket.OPEN) return

    this.socket.send(
      JSON.stringify({
        action: 'unsubscribe',
        symbols,
        mode: this.transport ? this.transport.mode(mode) : mode, // SUDARSHAN P6 D2
      })
    )
  }

  private resubscribeAll(): void {
    // Group subscriptions by mode for efficient batching
    const byMode = new Map<SubscriptionMode, Array<{ symbol: string; exchange: string }>>()

    this.subscriptions.forEach((entry) => {
      const symbols = byMode.get(entry.mode) || []
      symbols.push({ symbol: entry.symbol, exchange: entry.exchange })
      byMode.set(entry.mode, symbols)
    })

    // Send subscribe for each mode
    byMode.forEach((symbols, mode) => {
      if (symbols.length > 0) {
        this.sendSubscribe(symbols, mode)
      }
    })
    // SUDARSHAN (M8.2): what a sheet still open asks for at 30 levels goes up again.
    this.subscriptions.forEach(({ symbol, exchange, mode, deep }) => {
      if (deep.size > 0) this.sendSubscribe([{ symbol, exchange }], mode, DEEP_LEVELS)
    })
  }

  private setConnectionState(state: ConnectionState): void {
    this.connectionState = state
    this.notifyStateListeners()
  }

  private setError(error: string): void {
    this.error = error
    this.notifyStateListeners()
  }

  private notifyStateListeners(): void {
    const state = this.getState()
    this.stateListeners.forEach((listener) => listener(state))
  }

  // ============================================================
  // REST API Fallback Methods
  // ============================================================

  /**
   * Switch to REST API fallback mode
   * Called when WebSocket connection repeatedly fails
   */
  private async enableFallbackMode(): Promise<void> {
    // SUDARSHAN (E49): asked for again by each try that fails, until its key could be read.
    if (this.fallbackMode && (this.fallbackPollingInterval || this.keyAsked)) return

    this.fallbackMode = true
    const generation = ++this.fallbackGeneration
    this.notifyStateListeners()

    // Fetch API key for REST calls
    await this.fetchApiKeyForFallback()

    // Start polling if we have subscriptions
    if (
      this.fallbackMode &&
      generation === this.fallbackGeneration &&
      this.subscriptions.size > 0 &&
      this.apiKey
    ) {
      this.startFallbackPolling()
    }
  }

  /**
   * Disable REST API fallback mode (when WebSocket reconnects)
   */
  private disableFallbackMode(): void {
    if (!this.fallbackMode) return

    this.fallbackMode = false
    this.fallbackGeneration += 1
    this.stopFallbackPolling()
    this.consecutiveFailures = 0
    this.notifyStateListeners()
  }

  /**
   * Fetch API key for REST API calls
   */
  private async fetchApiKeyForFallback(): Promise<void> {
    // SUDARSHAN (E49): one at a time, and never for long. A browser has six requests to a server
    // under way at most, and those that are never answered would hold back all others, an Exit too.
    if (this.keyAsked) return
    this.keyAsked = true
    const limit = new AbortController()
    const timer = setTimeout(() => limit.abort(), STEP_MS[0])
    try {
      const csrfToken = await fetchCSRFToken(limit.signal)
      const response = await fetch('/api/websocket/apikey', {
        headers: { 'X-CSRFToken': csrfToken },
        credentials: 'include',
        cache: 'no-store',
        signal: limit.signal,
      })
      const data = await readJsonReply(response)
      if (data.status === 'success' && data.api_key) {
        this.apiKey = data.api_key
      }
    } catch (_err) {
    } finally {
      clearTimeout(timer)
      this.keyAsked = false
    }
  }

  /**
   * Start REST API polling for subscribed symbols
   */
  private startFallbackPolling(): void {
    if (this.fallbackPollingInterval) return

    this.restMissed = 0
    this.restSkip = 0
    // Fetch immediately
    this.fetchMarketDataViaRest()

    // Then poll at regular intervals. SUDARSHAN (E49): quotes that are refused as well (no broker
    // login) are asked for every 10, 20 and then 40 s, until they come again.
    this.fallbackPollingInterval = setInterval(() => {
      if (this.restSkip > 0) this.restSkip--
      else this.fetchMarketDataViaRest()
    }, this.fallbackPollingRate)
  }

  /**
   * Stop REST API polling
   */
  private stopFallbackPolling(): void {
    if (this.fallbackPollingInterval) {
      clearInterval(this.fallbackPollingInterval)
      this.fallbackPollingInterval = null
    }
    if (this.restSoon) clearTimeout(this.restSoon) // SUDARSHAN (E49)
    this.restSoon = null
  }

  /**
   * SUDARSHAN (E49): symbols that join while the REST quotes run are read at once, all in one. A
   * list of 250 asked 250 times in one moment, and the server refused most of them.
   */
  private readSoon(): void {
    if (this.restSoon) return
    this.restSoon = setTimeout(() => {
      this.restSoon = null
      void this.fetchMarketDataViaRest()
    }, 50)
  }

  /**
   * Fetch market data via REST API (multiquotes endpoint)
   */
  private async fetchMarketDataViaRest(): Promise<void> {
    if (!this.fallbackMode || !this.apiKey || this.subscriptions.size === 0) return
    const generation = this.fallbackGeneration

    try {
      // Collect unique symbols from subscriptions
      const uniqueSymbols = new Map<string, { symbol: string; exchange: string }>()
      this.subscriptions.forEach((entry) => {
        const key = `${entry.exchange}:${entry.symbol}`
        if (!uniqueSymbols.has(key)) {
          uniqueSymbols.set(key, { symbol: entry.symbol, exchange: entry.exchange })
        }
      })

      const symbolsArray = Array.from(uniqueSymbols.values())
      if (symbolsArray.length === 0) return

      // Call multiquotes API
      const response = await fetch('/api/v1/multiquotes', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        credentials: 'include',
        body: JSON.stringify({
          apikey: this.apiKey,
          symbols: symbolsArray,
        }),
      })

      const data = await readJsonReply<MultiQuotesApiResponse>(response)

      if (!this.fallbackMode || generation !== this.fallbackGeneration) return
      this.noteRest(data.status === 'success') // SUDARSHAN (E49)

      if (data.status === 'success' && data.results) {
        // Process each result and update cache + notify subscribers
        for (const result of data.results) {
          const symbol = result.symbol.toUpperCase()
          const exchange = result.exchange.toUpperCase()
          const dataKey = `${exchange}:${symbol}`

          // Update cache
          const existing = this.dataCache.get(dataKey) || { symbol, exchange, data: {} }
          const newData = { ...existing.data }

          Object.assign(newData, {
            ltp: result.data.ltp ?? newData.ltp,
            open: result.data.open ?? newData.open,
            high: result.data.high ?? newData.high,
            low: result.data.low ?? newData.low,
            close: result.data.prev_close ?? newData.close,
            volume: result.data.volume ?? newData.volume,
            bid_price: result.data.bid ?? newData.bid_price,
            ask_price: result.data.ask ?? newData.ask_price,
            // SUDARSHAN (M11.3): the same names the live tick uses.
            prev_close: result.data.prev_close ?? newData.prev_close,
            oi: result.data.oi ?? newData.oi,
          })

          const { bid: bid_price, ask: ask_price } = result.data // SUDARSHAN (M5.22)
          const updatedSymbolData: SymbolData = {
            ...existing,
            data: newData,
            lastUpdate: Date.now(),
            updateSource: 'rest',
            connectionEpoch: undefined,
            bookAt: bookAtOf({ bid_price, ask_price }, Date.now(), existing, undefined), // SUDARSHAN (M5.22)
          }
          this.dataCache.set(dataKey, updatedSymbolData)

          // Fan out to all callbacks for this symbol (keys are already normalized to uppercase)
          this.subscriptions.forEach((entry) => {
            if (entry.symbol === symbol && entry.exchange === exchange) {
              entry.callbacks.forEach((callback) => {
                callback(updatedSymbolData)
              })
            }
          })
        }
      }
    } catch (_err) {
      if (generation === this.fallbackGeneration) this.noteRest(false) // SUDARSHAN (E49)
    }
  }

  /** SUDARSHAN (E49): whether a REST read brought quotes; the pace of the next ones. */
  private noteRest(came: boolean): void {
    this.restMissed = came ? 0 : Math.min(this.restMissed + 1, 3)
    this.restSkip = came ? 0 : 2 ** this.restMissed - 1
  }

  /**
   * Set fallback polling rate in milliseconds
   */
  setFallbackPollingRate(rate: number): void {
    this.fallbackPollingRate = rate
    // Restart polling if currently active
    if (this.fallbackPollingInterval) {
      this.stopFallbackPolling()
      this.startFallbackPolling()
    }
  }
}

export default MarketDataManager
