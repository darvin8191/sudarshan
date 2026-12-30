import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { io, type Socket } from 'socket.io-client'
import { toast } from 'sonner'
import { type AlertCategories, useAlertStore } from '@/stores/alertStore'
import { useAuthStore } from '@/stores/authStore'
import { useSessionStore } from '@/stores/sessionStore'
import { useThemeStore } from '@/stores/themeStore' // SUDARSHAN E53
import { installMarketAlerts } from '@/sudarshan/alerts/marketAlerts' // SUDARSHAN M10.7
// SUDARSHAN: the shared connection and the app-wide order alerts (src/sudarshan/books).
import { claimOrderSound } from '@/sudarshan/books/chime'
// SUDARSHAN v0.26.0: a Live order's and a Live exit's toast in words, one with the page's own.
import {
  type ExitSent,
  exitSentWords,
  type OrderPlacedEvent,
  orderPlacedToast,
  orderToastId,
} from '@/sudarshan/books/liveToast'
import { heardSwitch } from '@/sudarshan/books/namedMode' // SUDARSHAN E53
import { installOrderAlerts, noteAppCancelEvent } from '@/sudarshan/books/orderAlerts'
import { noteOrderChange } from '@/sudarshan/books/orderFold' // SUDARSHAN v0.26.0 (F4)
// SUDARSHAN TD6: a GTT set or changed in the sandbox says so, never "Order Placed".
import { gttToast } from '@/sudarshan/books/protect/protect'
// SUDARSHAN v0.25.0: a sandbox order's toast in a trader's words, the contract in words.
import {
  cancelAllToast,
  cancelAllToastOptions,
  refusalToastId,
  sandboxOrderToast,
  sandboxRefusal,
  sandboxToastId,
} from '@/sudarshan/books/sandboxToast'
// SUDARSHAN M6.9: Exit all's result shows once, whoever speaks first.
import { EXIT_ALL_TOAST } from '@/sudarshan/books/sendOutcome'
import { acquireSharedSocket, releaseSharedSocket } from '@/sudarshan/books/sharedSocket'

// Audio throttling configuration
const AUDIO_THROTTLE_MS = 1000

interface OrderEventData {
  symbol: string
  action: string
  orderid: string
  batch_order?: boolean
  is_last_order?: boolean
}

interface CancelOrderEventData {
  orderid: string
  batch_order?: boolean
}

interface ModifyOrderEventData {
  orderid: string
  status: string
}

interface ClosePositionEventData {
  message: string
  status: string
  /** SUDARSHAN M6.9: some exits may have gone through. */
  not_confirmed?: boolean
  /** SUDARSHAN v0.26.0: one position's exit names it, its order and what it sent. */
  symbol?: string
  exchange?: string
  orderid?: string
  sent?: ExitSent['sent']
}

interface MasterContractData {
  message: string
}

interface AnalyzerUpdateData {
  request: {
    api_type: string
    symbol?: string
    action?: string
    quantity?: string
    orderid?: string
    position_size?: string
  }
  response: {
    status: string
    message?: string
    orderid?: string
    canceled_orders?: string[]
  }
}

/** SUDARSHAN M6.9: what became of a stop's close stays long enough to be read and acted on. */
const STOP_READ_MS = 30_000

/** SUDARSHAN M6.9: a stop's event, with a sentence when there is something to say of its close. */
interface StopSaid {
  symbol?: string
  product?: string
  says?: unknown
  tone?: unknown
}
const STOP_TONES = ['success', 'error', 'warning', 'info'] as const

// Helper to show toast only if enabled for category
const showCategoryToast = (
  type: 'success' | 'error' | 'warning' | 'info',
  message: string,
  category?: keyof AlertCategories,
  // SUDARSHAN M6.9: a toast another sender of the same result shares.
  id?: string,
  // SUDARSHAN (v0.12.0 review L6): a second, quieter line under the sentence.
  detail?: string,
  // SUDARSHAN v0.25.0 (phone review 2, M1): how long it stays and where it rises from, when not
  // the toaster's own (Cancel all's warning, books/sandboxToast.ts `cancelAllToastOptions`).
  more?: { duration?: number; position?: 'bottom-center' }
) => {
  const { shouldShowToast } = useAlertStore.getState()
  if (shouldShowToast(category)) {
    const options = {
      ...(id ? { id } : {}),
      ...(detail ? { description: detail } : {}),
      ...(more?.duration ? { duration: more.duration } : {}),
      ...(more?.position ? { position: more.position } : {}),
    }
    if (Object.keys(options).length > 0) toast[type](message, options)
    else toast[type](message)
  }
}

/**
 * SUDARSHAN (v0.12.0 review L6): which order a refusal is about. The sentence stays alone on the
 * first line; the symbol goes under it, because an order sent by a TradingView alert was not
 * tapped by anyone and the sentence does not always say which one was refused. Nothing when the
 * sentence already names it, or when the symbol is itself the message.
 */
const refusedSymbol = (message: string, symbol: string | undefined): string | undefined =>
  symbol && message !== symbol && !message.includes(symbol) ? symbol : undefined

export function useSocket() {
  const navigate = useNavigate()
  // SUDARSHAN: `navigate` changes identity with every pathname; read through a
  // ref so a page change does not re-run the connection effect below.
  const navigateRef = useRef(navigate)
  navigateRef.current = navigate
  const { isAuthenticated } = useAuthStore()
  const socketRef = useRef<Socket | null>(null)
  // Reactive copy so consumers (SocketProvider -> useOrderEventRefresh) can share
  // this ONE connection instead of each opening their own (browser per-host
  // connection limit is shared across tabs; extra polling sockets exhaust it).
  const [socketInstance, setSocketInstance] = useState<Socket | null>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const lastAudioTimeRef = useRef<number>(0)
  const audioEnabledRef = useRef<boolean>(false)

  const playAlertSound = useCallback((category?: keyof AlertCategories) => {
    // Check if sound should play based on alert settings
    const { shouldPlaySound, shouldShowToast } = useAlertStore.getState()
    if (!shouldPlaySound()) return
    // If category specified, also check category is enabled
    if (category && !shouldShowToast(category)) return

    const now = Date.now()
    const timeSinceLastAttempt = now - lastAudioTimeRef.current

    if (timeSinceLastAttempt < AUDIO_THROTTLE_MS && lastAudioTimeRef.current !== 0) {
      return
    }

    lastAudioTimeRef.current = now

    // SUDARSHAN: one sound per moment with the order alert chime (an order
    // placed and filled at once would otherwise sound twice).
    if ((category === 'orders' || category === 'analyzer') && !claimOrderSound(now)) return

    if (audioRef.current) {
      audioRef.current
        .play()
        .then(() => {
          audioEnabledRef.current = true
        })
        .catch(() => {})
    }
  }, [])

  const enableAudio = useCallback(() => {
    if (!audioEnabledRef.current && audioRef.current) {
      const audio = audioRef.current
      const originalVolume = audio.volume
      audio.volume = 0
      audio
        .play()
        .then(() => {
          audio.pause()
          audio.currentTime = 0
          audio.volume = originalVolume
          audioEnabledRef.current = true
        })
        .catch(() => {
          audio.volume = originalVolume
        })
    }
  }, [])

  // react-doctor-disable-next-line react-doctor/effect-needs-cleanup -- the returned cleanup removes the interaction listeners and disconnects the socket
  useEffect(() => {
    // Only connect when authenticated
    if (!isAuthenticated) {
      return
    }

    // Create audio element
    audioRef.current = new Audio('/sounds/alert.mp3')
    audioRef.current.preload = 'auto'

    // Enable audio on user interaction
    const handleInteraction = () => {
      enableAudio()
    }

    ;['click', 'touchstart', 'keydown'].forEach((eventType) => {
      document.addEventListener(eventType, handleInteraction, { once: true, passive: true })
    })

    // Connect to socket server
    const protocol = window.location.protocol
    const host = window.location.hostname
    const port = window.location.port

    // Use polling transport only - WebSocket upgrade fails with threading async mode
    // Polling is still real-time via HTTP long-polling
    // SUDARSHAN: borrowed for the signed-in tab, not opened per mount, so a page
    // or layout change never drops what the server pushes (sudarshan/books/sharedSocket.ts).
    const shared = acquireSharedSocket(() =>
      io(`${protocol}//${host}:${port}`, {
        transports: ['polling'],
        upgrade: false,
        reconnectionAttempts: 5,
        reconnectionDelay: 1000,
        timeout: 20000,
        forceNew: true, // Always create new session to avoid "Invalid session" errors on reconnect
      })
    )
    socketRef.current = shared
    setSocketInstance(shared)

    // SUDARSHAN: the handlers below register through this recorder, so cleanup
    // removes exactly this provider's from the connection it shares.
    const registered: Array<[string, (...args: any[]) => void]> = []
    const socket = {
      on(event: string, handler: (...args: any[]) => void) {
        shared.on(event, handler)
        registered.push([event, handler])
        return socket
      },
    }

    // Force logout from another device
    socket.on('force_logout', (data: { message: string }) => {
      playAlertSound('system')
      // Clear auth store immediately
      useAuthStore.getState().logout()
      useSessionStore.getState().setActiveSessionCount(0)
      // Show persistent toast and redirect after a short delay so user sees it
      toast.error(data.message || 'Logged out from another device', {
        duration: 10000,
      })
      setTimeout(() => {
        navigateRef.current('/login', { replace: true })
      }, 2000)
    })

    // Password change notification
    socket.on('password_change', (data: { message: string }) => {
      playAlertSound('system')
      showCategoryToast('info', data.message, 'system')
    })

    // Master contract download notification
    socket.on('master_contract_download', (data: MasterContractData) => {
      playAlertSound('system')
      showCategoryToast('info', `Master Contract: ${data.message}`, 'system')
    })

    // Cancel order notification - only play sound, UI handles toast
    socket.on('cancel_order_event', (data: CancelOrderEventData) => {
      // SUDARSHAN: a cancel sent from this app, so the broker's echo is not announced.
      noteAppCancelEvent('cancel_order_event', data)
      if (!data.batch_order) {
        playAlertSound('orders')
      }
    })

    // Modify order notification - only play sound, UI handles toast
    socket.on('modify_order_event', (data: ModifyOrderEventData) => {
      playAlertSound('orders')
      // SUDARSHAN v0.26.0 (F4): a change sent from another tab or device holds the order here too.
      noteOrderChange(false, data?.orderid)
    })

    // Close position notification
    socket.on('close_position_event', (data: ClosePositionEventData) => {
      playAlertSound('orders')
      // SUDARSHAN M6.9: a close that did not close everything shows as one, never as a
      // success; it shares its toast with the Positions page's own answer to it.
      if (data.status === 'error') {
        showCategoryToast(
          data.not_confirmed ? 'warning' : 'error',
          data.message || 'Exit all did not close every position. Check Positions.',
          'positions',
          EXIT_ALL_TOAST
        )
        return
      }
      // SUDARSHAN v0.26.0: one position's exit shares its toast with the page that sent it, both in
      // the same words ("Position close order placed successfully." showed beside "Exit sent: ...").
      if (data.symbol) {
        showCategoryToast('success', exitSentWords(data), 'positions', orderToastId(data.orderid))
        return
      }
      showCategoryToast('success', data.message || 'All Open Positions Squared Off', 'positions')
    })

    // Order placement notification
    // SUDARSHAN v0.26.0: the event carries what was placed, for its toast (books/liveToast.ts).
    socket.on('order_event', (data: OrderEventData & OrderPlacedEvent) => {
      const shouldPlayAudio = !data.batch_order || data.is_last_order
      if (shouldPlayAudio) {
        playAlertSound('orders')
      }

      // SUDARSHAN v0.26.0: "Order placed: sell 10 SBIN at market", one toast with Holdings' own; it
      // read "SELL Order Placed for Symbol: SBIN, Order ID: ...", in the style of a refusal.
      const said = orderPlacedToast(data)
      if (said) showCategoryToast(said.style, said.text, 'orders', said.id)
      else showCategoryToast('success', 'Order placed. See it in Orders.', 'orders')
    })

    // SUDARSHAN M6.9: a scalping stop was hit and its close waits for approval, was refused, or has
    // gone out after all: said on every page at once, in the server's words, the last word on a stop
    // in the place of the one before (sudarshan/books/stop_told.py).
    socket.on('scalping_sl_update', (data?: StopSaid) => {
      if (typeof data?.says !== 'string') return
      playAlertSound('orders')
      const tone = STOP_TONES.find((each) => each === data.tone) ?? 'warning'
      const id = `sudarshan-stop:${data.symbol}:${data.product}`
      showCategoryToast(tone, data.says, 'orders', id, undefined, { duration: STOP_READ_MS })
    })

    // Generic order notification handler
    socket.on(
      'order_notification',
      (data: { symbol?: string; status?: string; message?: string }) => {
        playAlertSound('orders')

        let type: 'success' | 'error' | 'warning' | 'info' = 'info'
        if (data.status && typeof data.status === 'string') {
          if (data.status.toLowerCase().includes('success')) {
            type = 'success'
          } else if (
            data.status.toLowerCase().includes('error') ||
            data.status.toLowerCase().includes('reject')
          ) {
            type = 'error'
          } else if (data.status.toLowerCase().includes('pending')) {
            type = 'warning'
          }
        }

        // SUDARSHAN: the server's own sentence and nothing in front of it, as Analyze mode shows
        // the same answers; it read "SBIN: infoPositions Already Matched..." before.
        const message = data.message || data.status || data.symbol || ''
        if (!message) return

        showCategoryToast(
          type,
          message,
          'orders',
          undefined,
          type === 'error' ? refusedSymbol(message, data.symbol) : undefined
        )
      }
    )

    // SUDARSHAN E53: one made while this page was not connected is not told again, so it asks.
    socket.on('connect', () => void useThemeStore.getState().syncAppMode())
    // SUDARSHAN E53: the app was switched on another device, in Telegram or by a script.
    socket.on('app_mode_changed', (data: { analyze_mode?: boolean }) => {
      if (!heardSwitch(data)) return
      const live = data.analyze_mode === false
      toast[live ? 'warning' : 'info'](`The app is in ${live ? 'Live' : 'Analyze'} mode now`, {
        id: 'sd-mode-heard',
        description: `Switched on another device or in Telegram.${live ? ' Orders go to your broker.' : ''}`,
        duration: 15_000,
      })
    })

    // Active sessions update (event-driven, no polling)
    socket.on('active_sessions_update', (data: { count: number }) => {
      useSessionStore.getState().setActiveSessionCount(data.count)
    })

    // Analyzer update notification
    socket.on('analyzer_update', (data: AnalyzerUpdateData) => {
      // SUDARSHAN: a sandbox cancel sent from this app, so its echo is not announced.
      noteAppCancelEvent('analyzer_update', data)
      // SUDARSHAN v0.26.0 (F4): the same for a change made in the sandbox.
      if (data.request?.api_type === 'modifyorder' && data.response?.status === 'success')
        noteOrderChange(true, data.request.orderid)
      const passiveApiTypes = [
        'orderstatus',
        'openposition',
        'orderbook',
        'tradebook',
        'positions',
        'holdings',
      ]
      const isPassiveMonitoring = passiveApiTypes.includes(data.request.api_type)

      // SUDARSHAN: the sandbox engine's own updates (a fill, a square-off) carry
      // no request type; their orders' alerts sound once, and the order alert
      // mute silences them (src/sudarshan/books/orderAlerts.ts).
      const isSandboxEngine = !data.request?.api_type

      if (!isPassiveMonitoring && !isSandboxEngine) {
        playAlertSound('analyzer')
      }

      let message = ''
      // SUDARSHAN v0.25.0: the quieter line under it (books/sandboxToast.ts).
      let detail: string | undefined
      // SUDARSHAN v0.25.0: Cancel all's result may be a warning (books/sandboxToast.ts).
      let type: 'success' | 'error' | 'info' | 'warning' =
        data.response.status === 'success' ? 'success' : 'error'

      const action = data.request.action || ''
      const symbol = data.request.symbol || ''
      const orderid = data.response.orderid || data.request.orderid || ''
      const apiType = data.request.api_type || ''
      const gtt =
        data.response.status === 'success'
          ? gttToast(data.request as unknown as Record<string, unknown>)
          : null
      // SUDARSHAN: the id of a toast another sender of the same result shares.
      let toastId = gtt?.id

      if (data.response.status === 'error') {
        // SUDARSHAN: the server's own sentence and nothing in front of it, neither "Error:" (it
        // reads as a fault the trader caused when it is a limit the platform kept) nor the symbol,
        // which goes on the toast's second line; the symbol alone only when the server gave no
        // sentence. v0.25.0: without an error code, and the contract in words.
        const refused = sandboxRefusal(data.request, data.response)
        message = refused?.text ?? ''
        detail = refused?.detail
        // SUDARSHAN v0.25.0: a plain order's refusal shares one toast with the order ticket's own
        // answer to it (books/sandboxToast.ts), which said the same sentence a second time. Only
        // an order that names its contract: two of the engine's own updates naming none would
        // otherwise take one toast between them.
        if ((!apiType || apiType === 'placeorder') && data.request.symbol) {
          toastId = refusalToastId(data.request)
        } else {
          // SUDARSHAN v0.25.0: a change's, a cancel's, Cancel all's and the app's Exit's refusal
          // share one toast with the page's own answer to it (books/sandboxToast.ts).
          toastId = sandboxToastId(data.request)
        }
      } else if (isPassiveMonitoring) {
        // SUDARSHAN v0.25.0: a read is not an order; a status read said "Order Placed - ID: ...".
        return
      } else if (apiType === 'cancelorder' || apiType === 'modifyorder') {
        // SUDARSHAN v0.25.0: "Order Cancelled - ID: ..." and "Order Modified - ID: ..." before;
        // one toast with the page's own answer (books/orderSends.ts), which says it in these words.
        const said = sandboxOrderToast(data.request, data.response)
        message = said?.text ?? ''
        detail = said?.detail
        toastId = sandboxToastId(data.request)
      } else if (apiType === 'cancelallorder') {
        // SUDARSHAN v0.25.0: counted in the Orders page's words, one toast with its answer, and
        // neutral when nothing was working (it showed "No open orders to cancel" as a success).
        const said = cancelAllToast(data.response)
        message = said?.text ?? (data.response.message || 'All Orders Cancelled')
        if (said) type = said.style
        toastId = sandboxToastId(data.request)
      } else if (apiType === 'closeposition') {
        // SUDARSHAN v0.25.0: one position's close names its contract in words ("Position close
        // order placed for NIFTY15DEC2625900CE" before); Exit all keeps the sandbox's count.
        message =
          sandboxOrderToast(data.request, data.response)?.text ||
          data.response.message ||
          'Position Closed'
      } else if (gtt) {
        // SUDARSHAN TD6: a Protect shares its toast with the Protect sheet's own answer.
        message = gtt.text
      } else {
        if (!action && !symbol && !orderid) {
          return
        }

        // SUDARSHAN v0.25.0: it read "SELL Order Placed for Symbol: ..., Qty: 130, Order ID: ..."
        // for a stop placed from a position (books/sandboxToast.ts says what it says now). A smart
        // order that sent nothing ("Positions Already Matched", an exit alert from flat) says the
        // sandbox's sentence in the info style (review M2), and a split order none of whose orders
        // went is a refusal (review L4). The app's own Exit shares one toast with its answer.
        const said = sandboxOrderToast(data.request, data.response)
        if (!said) return
        message = said.text
        detail = said.detail
        if (said.style) type = said.style
        toastId = sandboxToastId(data.request)
      }

      if (message) {
        // SUDARSHAN v0.25.0 (phone review 2, M1): Cancel all's warning or refusal, a refused one
        // included, with the Orders page's options for the one toast both say it in.
        const more = apiType === 'cancelallorder' ? cancelAllToastOptions(type) : undefined
        showCategoryToast(type, message, 'analyzer', toastId, detail, more)
      }
    })

    // SUDARSHAN: fills, partial fills, rejections and broker cancels (M6.8).
    const removeOrderAlerts = installOrderAlerts(shared)
    installMarketAlerts(shared, socket.on, (to) => navigateRef.current(to)) // SUDARSHAN M10.7

    return () => {
      // SUDARSHAN: remove this provider's handlers and give the connection back;
      // it closes only if no provider takes it again (logout, leaving the app pages).
      removeOrderAlerts()
      for (const [event, handler] of registered) shared.off(event, handler)
      releaseSharedSocket(shared)
      setSocketInstance(null)
      ;['click', 'touchstart', 'keydown'].forEach((eventType) => {
        document.removeEventListener(eventType, handleInteraction)
      })
    }
  }, [isAuthenticated, playAlertSound, enableAudio])

  return {
    socket: socketInstance,
    playAlertSound,
  }
}
