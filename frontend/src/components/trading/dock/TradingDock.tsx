/**
 * The dock, assembled: the books from useBlotter, live prices over the
 * position rows, the shell around them, and every action the rows offer.
 *
 * Page-level, like the side panels. It acts on whichever pane is focused
 * when a row is clicked and on the broker for everything else, so it is
 * rendered once under the grid rather than once per pane.
 */

import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useInsertionEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import { tradingApi } from '@/api/trading'
import { useLivePrice } from '@/hooks/useLivePrice'
import type { SearchRow } from '@/lib/trading/terminal'
import { makeFormatCurrency } from '@/lib/utils'
import { useAuthStore } from '@/stores/authStore'
import { type AppMode, useThemeStore } from '@/stores/themeStore'
// SUDARSHAN M6.9 (v0.25.0): one change of a working order at a time, as on every other screen.
import { modifyHeldNow, sendModifyHeld } from '@/sudarshan/books/modifyHold'
import { saidBySandbox } from '@/sudarshan/books/namedMode' // SUDARSHAN D22
import type { ModifyOutcome } from '@/sudarshan/books/orderSends'
import { changeSentToast } from '@/sudarshan/books/sandboxToast'
import { answerBody, answeredHeld, heldText, thrownOutcome } from '@/sudarshan/books/sendOutcome'
import { noteModifyBook } from '@/sudarshan/books/sent'
import { type HeldBook, heldMarks } from '@/sudarshan/ticket/held'
import { showToast } from '@/utils/toast'
import {
  type DockOrder,
  type DockPosition,
  isWorking,
  parsePosition,
  realisedFromTrades,
  sumOpenPnl,
} from './blotter'
import type { ChartOrderBridgeRef } from './chartOrderBridge'
import { DockShell } from './DockShell'
import type { DockTab } from './dockState'
import { ModifyOrderDialog, type ModifyValues, sendsPrice, sendsTrigger } from './ModifyOrderDialog'
import { OrdersTable } from './OrdersTable'
import {
  cancelAllDockOrders,
  cancelDockOrder,
  closeAllDockPositions,
  closeDockPosition,
  type OrderActionContext,
  sayDockRefusal,
} from './orderActions'
import { PnlStrip } from './PnlStrip'
import { PositionsTable } from './PositionsTable'
import { TradesTable } from './TradesTable'
import { useBlotter } from './useBlotter'

// The GTT tab carries its own fetch, dialogs and CSV export; nobody pays
// for it until the tab is opened.
const GttTab = lazy(() => import('../GttTab'))

/** The chart's words, so the dock and the chart refuse in one voice. */
export const REPLAY_REFUSAL = 'Replay is a simulation. Leave replay to trade.'

interface Props {
  tab: DockTab | null
  onTabChange(tab: DockTab | null): void
  apiKey: string
  /** Charts a row in the focused pane, the way a watchlist row does. */
  onPick(row: SearchRow): void
  activeSymbol: string | null
  /** True while any pane is replaying or picking a replay start. */
  tradingLocked(): boolean
  /** Filled with the books and the actions, for the chart's right-click menu. */
  bridge?: ChartOrderBridgeRef
}

export function TradingDock({
  tab,
  onTabChange,
  apiKey,
  onPick,
  activeSymbol,
  tradingLocked,
  bridge,
}: Props) {
  const appMode = useThemeStore((s) => s.appMode)
  const broker = useAuthStore((s) => s.user?.broker)
  const formatCurrency = useMemo(() => makeFormatCurrency(broker), [broker])
  const {
    orders,
    positions,
    trades,
    isLoading,
    error,
    refresh,
    positionsRead,
    positionsFailed,
    positionsOfVisit,
    ordersRead,
  } = useBlotter({ apiKey, appMode })
  const [modifying, setModifying] = useState<DockOrder | null>(null)
  // SUDARSHAN M8.2 (v0.25.0): what these positions say is held, for the product a ticket opened
  // in the terminal starts with (`sudarshan/ticket/held.ts`). No read of its own: the dock's book.
  // Phone review H1: only a book read on this visit says what is held; one from before (a return
  // to /trading within the minute) is "still being read", so the ticket says to check the product.
  const held = useMemo<HeldBook>(
    () => ({
      marks: heldMarks(positionsOfVisit ? positions : []),
      unread: positionsFailed ? true : positionsRead ? false : 'reading',
    }),
    [positions, positionsRead, positionsFailed, positionsOfVisit]
  )
  const heldRef = useRef(held)
  heldRef.current = held

  // Live LTP and P&L over the position rows, only while the dock is open:
  // the collapsed strip shows counts, which do not move with the feed.
  const { data: livePositions, isLive } = useLivePrice(positions, {
    enabled: tab !== null && positions.length > 0,
  })
  const openPnl = useMemo(() => sumOpenPnl(livePositions), [livePositions])
  const realised = useMemo(() => realisedFromTrades(trades), [trades])
  const workingOrders = useMemo(
    () => orders.filter((o) => isWorking(o.order_status)).length,
    [orders]
  )
  /**
   * The GTT tab fetches its own book, and only while it is open, so its count
   * is the rows it showed last, for the mode it showed them in. Until the tab
   * has been opened, after a switch between Live and Analyzer, or when the
   * book could not be read, it has no badge rather than a zero it never saw.
   */
  const [gttRows, setGttRows] = useState<{ mode: AppMode; count: number } | null>(null)
  const onGttRows = useCallback(
    (count: number | null) => setGttRows(count === null ? null : { mode: appMode, count }),
    [appMode]
  )
  const gttCount = gttRows?.mode === appMode ? gttRows.count : undefined
  /**
   * A tab's badge is the number of rows behind it, nothing cleverer. Counting
   * working orders instead read as a defect: four completed orders on screen
   * under a tab saying 0. The figures that are about live risk have their own
   * places, the working count beside Cancel all and the open count beside the
   * P&L, where they are labelled.
   */
  const counts = useMemo(
    () => ({
      orders: orders.length,
      positions: positions.length,
      trades: trades.length,
      ...(gttCount !== undefined && { gtt: gttCount }),
    }),
    [orders.length, positions.length, trades.length, gttCount]
  )

  const refuse = useCallback(() => {
    if (!tradingLocked()) return false
    showToast.error(REPLAY_REFUSAL)
    return true
  }, [tradingLocked])

  /** The context every dock action runs in; the chart's menu builds the same. */
  const actions = useMemo<OrderActionContext>(
    () => ({ appMode, refuse, refresh }),
    [appMode, refuse, refresh]
  )
  /** Analyzer mode toasts outcomes globally; see orderActions.ts. */
  const handledGlobally = useCallback(
    (e: unknown) => saidBySandbox(appMode, e), // SUDARSHAN D22: but not a refusal for the mode
    [appMode]
  )

  // The chart menus read the books at the moment they open, never a copy
  // taken when the bridge was filled.
  const bookRef = useRef({ orders, positions })
  // Updated after each commit, ahead of every effect, rather than during render,
  // which React may throw away before it reaches the screen.
  useInsertionEffect(() => {
    bookRef.current = { orders, positions }
  })
  useEffect(() => {
    if (!bridge) return
    bridge.current = {
      book: () => bookRef.current,
      actions,
      freshPositions: async () => {
        const res = await tradingApi.getPositions(apiKey)
        if (res.status === 'error') throw new Error(res.message || 'Position book unavailable')
        return (res.data ?? []).map(parsePosition)
      },
      held: () => heldRef.current, // SUDARSHAN M8.2 (v0.25.0)
    }
    return () => {
      if (bridge.current?.actions === actions) bridge.current = null
    }
  }, [bridge, actions, apiKey])

  const cancelOrder = useCallback((order: DockOrder) => cancelDockOrder(order, actions), [actions])

  // SUDARSHAN M6.9 (v0.25.0): each order book the dock reads tells the store of a change sent
  // (`sudarshan/books/sent.ts`): one the book shows landed, ended or gone lets go. A book not read
  // on this visit in this mode says nothing (phone review M1): a cached one is from before.
  const sandbox = appMode === 'analyzer'
  useEffect(() => {
    if (ordersRead) noteModifyBook(sandbox, orders)
  }, [orders, ordersRead, sandbox])

  const modifyOrder = useCallback(
    async (order: DockOrder, values: ModifyValues): Promise<boolean> => {
      if (refuse()) return false
      // SUDARSHAN M6.9 (v0.25.0): sent through the modify hold (`sudarshan/books/modifyHold.ts`),
      // as the phone's Modify sheet and the wide Orders dialog send: noted before anything is
      // awaited, nothing sent while an earlier change of the order is held (the reason is said),
      // and a change that may have gone held as not confirmed. The call and its body are as before.
      const going = sendModifyHeld(sandbox, order, async (): Promise<ModifyOutcome> => {
        try {
          const res = await tradingApi.modifyOrder(order.orderid, {
            symbol: order.symbol,
            exchange: order.exchange,
            action: order.action,
            product: order.product,
            pricetype: order.pricetype,
            quantity: values.quantity,
            ...(sendsPrice(order.pricetype) && { price: values.price }),
            ...(sendsTrigger(order.pricetype) && { trigger_price: values.trigger_price }),
          })
          if (res.status === 'success') {
            // SUDARSHAN v0.26.0: the order as it now stands, as every other screen says a change
            // ("Order modified: <order id>" before).
            if (appMode === 'live') {
              const said = changeSentToast({ ...order, ...values })
              showToast.success(said.text, 'orders')
            }
            return 'sent'
          }
          const held = answeredHeld(res)
          if (held) {
            showToast.warning(heldText('modify', held, res), 'orders')
            return held
          }
          if (appMode === 'live') sayDockRefusal('modify', { body: res }) // SUDARSHAN v0.26.0
        } catch (e) {
          const outcome = thrownOutcome(e)
          if (outcome !== 'refused') {
            showToast.warning(heldText('modify', outcome, answerBody(e)), 'orders')
            return outcome
          }
          if (!handledGlobally(e)) sayDockRefusal('modify', { error: e }) // SUDARSHAN v0.26.0
        } finally {
          refresh()
        }
        return 'refused'
      })
      if (!going) {
        const why = modifyHeldNow(sandbox, order.orderid)
        if (why) showToast.warning(why, 'orders')
        return false
      }
      // The form closes on anything but a refusal: a change that may have gone is in the book.
      return (await going) !== 'refused'
    },
    [refuse, appMode, sandbox, handledGlobally, refresh]
  )

  const closePosition = useCallback((p: DockPosition) => closeDockPosition(p, actions), [actions])
  const cancelAll = useCallback(() => cancelAllDockOrders(actions), [actions])
  const closeAll = useCallback(() => closeAllDockPositions(actions), [actions])

  const openModify = useCallback(
    (order: DockOrder) => {
      if (refuse()) return
      setModifying(order)
    },
    [refuse]
  )

  return (
    <DockShell
      tab={tab}
      onTabChange={onTabChange}
      counts={counts}
      header={
        <PnlStrip
          key={appMode} // SUDARSHAN E53: "Close all?" asked of one book is not asked of the other
          openPnl={openPnl.pnl}
          openCount={openPnl.open}
          realised={realised}
          live={isLive}
          workingOrders={workingOrders}
          onCancelAll={() => void cancelAll()}
          onCloseAll={() => void closeAll()}
          formatCurrency={formatCurrency}
        />
      }
    >
      {error && (
        <div className="flex items-center gap-2 border-b border-line bg-loss-soft px-2 py-1 text-xs text-loss [--tw-border-style:var(--rule-style)]">
          <span className="min-w-0 flex-1 truncate">{error}</span>
          <button
            type="button"
            className="rounded-sm font-medium underline decoration-current/45 underline-offset-2 hover:decoration-current focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring"
            onClick={refresh}
          >
            Retry
          </button>
        </div>
      )}
      {tab === 'orders' && (
        <OrdersTable
          orders={orders}
          activeSymbol={activeSymbol}
          onPick={onPick}
          onCancel={(o) => void cancelOrder(o)}
          onModify={openModify}
          isLoading={isLoading}
        />
      )}
      {tab === 'positions' && (
        <PositionsTable
          positions={livePositions}
          activeSymbol={activeSymbol}
          onPick={onPick}
          onClose={(p) => void closePosition(p)}
          isLoading={isLoading}
        />
      )}
      {tab === 'trades' && (
        <TradesTable
          trades={trades}
          activeSymbol={activeSymbol}
          onPick={onPick}
          isLoading={isLoading}
        />
      )}
      {tab === 'gtt' && (
        <Suspense fallback={<div className="p-3 text-xs text-text-3">Loading GTT</div>}>
          {/* Its own fetch and dialogs, but the dock's replay lock and the dock's badge. */}
          {/* SUDARSHAN E53: Live and the sandbox hold two GTT books. */}
          <GttTab key={appMode} refuse={refuse} onRows={onGttRows} />
        </Suspense>
      )}
      <ModifyOrderDialog
        order={modifying}
        // SUDARSHAN v0.26.0: the same order as the book has it now, for the boxes not typed in.
        inBook={modifying && orders.find((o) => o.orderid === modifying.orderid)}
        onOpenChange={(open) => !open && setModifying(null)}
        onSubmit={modifyOrder}
      />
    </DockShell>
  )
}
