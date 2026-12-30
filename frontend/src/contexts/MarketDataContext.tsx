/**
 * MarketDataContext - React Context for shared WebSocket market data
 *
 * Provides:
 * - Single MarketDataManager instance to all children
 * - Centralized visibility handling (pause after 5s hidden)
 * - Connection state management
 */

import {
  createContext,
  type ReactNode,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import { useIsPageVisible } from '@/hooks/usePageVisibility'
import {
  type ConnectionState,
  type DataCallback,
  MarketDataManager,
  type SubscriptionMode,
  type SymbolData,
} from '@/lib/MarketDataManager'

export interface MarketDataContextValue {
  manager: MarketDataManager
  connectionState: ConnectionState
  isConnected: boolean
  isAuthenticated: boolean
  isPaused: boolean
  isFallbackMode: boolean
  connectionEpoch: number
  error: string | null
  subscribe: (
    symbol: string,
    exchange: string,
    mode: SubscriptionMode,
    callback: DataCallback
  ) => () => void
  getCachedData: (symbol: string, exchange: string) => SymbolData | undefined
  connect: () => Promise<void>
  disconnect: () => void
}

const MarketDataContext = createContext<MarketDataContextValue | null>(null)

export interface MarketDataProviderProps {
  children: ReactNode
  /** Pause WebSocket connection when tab is hidden (default: true) */
  pauseWhenHidden?: boolean
  /** Time in ms to wait before disconnecting when hidden (default: 5000) */
  pauseDelay?: number
  /** SUDARSHAN P6 D2: a manager of its own (the family viewer socket); default is the owner's. */
  manager?: MarketDataManager
}

export function MarketDataProvider({
  children,
  pauseWhenHidden = true,
  pauseDelay = 5000,
  manager,
}: MarketDataProviderProps) {
  const managerRef = useRef<MarketDataManager>(manager ?? MarketDataManager.getInstance()) // SUDARSHAN P6 D2
  // SUDARSHAN (SCR-F): visibility alone, without the hook's once-a-second
  // counts: they rendered this provider, and so every reader of its context,
  // again each second.
  const isVisible = useIsPageVisible()

  // Initialize state from manager's current state
  const initialState = managerRef.current.getState()
  const [connectionState, setConnectionState] = useState<ConnectionState>(
    initialState.connectionState
  )
  const [isConnected, setIsConnected] = useState(initialState.isConnected)
  const [isAuthenticated, setIsAuthenticated] = useState(initialState.isAuthenticated)
  const [isPaused, setIsPaused] = useState(initialState.isPaused)
  const [isFallbackMode, setIsFallbackMode] = useState(initialState.isFallbackMode)
  const [connectionEpoch, setConnectionEpoch] = useState(initialState.connectionEpoch)
  const [error, setError] = useState<string | null>(initialState.error)

  const pauseTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const wasConnectedRef = useRef(false)

  // Subscribe to state changes from the manager
  useEffect(() => {
    const manager = managerRef.current
    const unsubscribe = manager.addStateListener((state) => {
      setConnectionState(state.connectionState)
      setIsConnected(state.isConnected)
      setIsAuthenticated(state.isAuthenticated)
      setIsPaused(state.isPaused)
      setIsFallbackMode(state.isFallbackMode)
      setConnectionEpoch(state.connectionEpoch)
      setError(state.error)
    })

    return unsubscribe
  }, [])

  // Handle page visibility changes - pause when hidden, resume when visible
  useEffect(() => {
    if (!pauseWhenHidden) return

    const manager = managerRef.current

    if (!isVisible && (isConnected || !isPaused)) {
      // Page became hidden - schedule pause after delay. SUDARSHAN (E49): also while it is down,
      // which the manager pauses with its tries and REST quotes, and again once a hidden page comes
      // up only now (a tab opened in the background). One that nobody asked for stays as it is.
      wasConnectedRef.current = true
      pauseTimeoutRef.current = setTimeout(() => {
        manager.pauseConnection()
      }, pauseDelay)
    } else if (isVisible) {
      // Page became visible - clear any pending pause
      if (pauseTimeoutRef.current) {
        clearTimeout(pauseTimeoutRef.current)
        pauseTimeoutRef.current = null
      }

      // Resume if we were paused
      if (isPaused && wasConnectedRef.current) {
        manager.resumeConnection()
      }
    }

    return () => {
      if (pauseTimeoutRef.current) {
        clearTimeout(pauseTimeoutRef.current)
        pauseTimeoutRef.current = null
      }
    }
  }, [isVisible, isConnected, isPaused, pauseWhenHidden, pauseDelay])

  // SUDARSHAN (E49): back in view, or back on a network, a connection that is down is tried at
  // once, and one that only reads as up is found out in seconds. A paused one resumes above.
  useEffect(() => {
    if (!isVisible) return
    const manager = managerRef.current
    const wake = () => manager.wake()
    wake()
    window.addEventListener('online', wake)
    return () => window.removeEventListener('online', wake)
  }, [isVisible])

  // SUDARSHAN (SCR-F): one value until something in it changes, so a reader
  // renders again for a change of connection state and for nothing else.
  const value = useMemo<MarketDataContextValue>(() => {
    const manager = managerRef.current
    return {
      manager,
      connectionState,
      isConnected,
      isAuthenticated,
      isPaused,
      isFallbackMode,
      connectionEpoch,
      error,
      subscribe: (symbol, exchange, mode, callback) =>
        manager.subscribe(symbol, exchange, mode, callback),
      getCachedData: (symbol, exchange) => manager.getCachedData(symbol, exchange),
      connect: () => manager.connect(),
      disconnect: () => manager.disconnect(),
    }
  }, [
    connectionState,
    isConnected,
    isAuthenticated,
    isPaused,
    isFallbackMode,
    connectionEpoch,
    error,
  ])

  return <MarketDataContext.Provider value={value}>{children}</MarketDataContext.Provider>
}

/**
 * Hook to access the MarketDataContext
 * Throws if used outside of MarketDataProvider
 */
export function useMarketDataContext(): MarketDataContextValue {
  const context = useContext(MarketDataContext)
  if (!context) {
    throw new Error('useMarketDataContext must be used within a MarketDataProvider')
  }
  return context
}

/**
 * Hook to access the MarketDataContext (optional version)
 * Returns null if used outside of MarketDataProvider
 */
export function useMarketDataContextOptional(): MarketDataContextValue | null {
  return useContext(MarketDataContext)
}

export default MarketDataContext
