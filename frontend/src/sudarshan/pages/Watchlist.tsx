// SUDARSHAN (M8.1, M8.2, M8.3): the phone-first watchlist, the first screen on
// the bottom bar as in a broker's app. The lists are the server-side ones the
// /trading terminal's panel uses (blueprints/watchlist.py), the prices stream
// tick by tick on the tab's shared market-data socket, and a tap opens the
// instrument's sheet: Buy and Sell, chart, option chain and depth.

import { useQueryClient } from '@tanstack/react-query'
import { Check, Plus, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import type { WatchlistItem } from '@/api/watchlist'
import { useSocketContext } from '@/components/socket/SocketProvider'
import { PlaceOrderDialog } from '@/components/trading/PlaceOrderDialog'
import { cn } from '@/lib/utils'
import { AccessNotice } from '@/sudarshan/AccessNotice'
import { usePriceAccess } from '@/sudarshan/access'
import { AlertFormSheet, type AlertPrefill, toastAlertSet } from '@/sudarshan/alerts/AlertForm'
import { useMarketOpen } from '@/sudarshan/dashboard/hooks'
import { keyOf } from '@/sudarshan/dashboard/live'
import {
  CALENDAR_LOADING,
  type MarketCalendar,
  MarketCalendarSource,
  useIstDay,
} from '@/sudarshan/dashboard/MarketCalendar'
import { useDayFactsShared } from '@/sudarshan/dashboard/StatusRow'
import { useFedLists, useListMembership } from '@/sudarshan/screener/feed'
import { useScreenerPush } from '@/sudarshan/screener/push'
import { HeldContext } from '@/sudarshan/ticket/held'
import { useHeldTickets } from '@/sudarshan/ticket/useHeldTickets'
import { AddSymbolSheet } from '@/sudarshan/watchlist/AddSymbolSheet'
import { AllListsSheet } from '@/sudarshan/watchlist/AllListsSheet'
import { ArrangeSheets, UnsavedSheet, useArrange } from '@/sudarshan/watchlist/ArrangeSheet'
import { ExportSheet } from '@/sudarshan/watchlist/ExportSheet' // F15
import { FollowRowSheet } from '@/sudarshan/watchlist/FollowRowSheet'
import type { FollowForm } from '@/sudarshan/watchlist/followRows'
import { ImportSheet } from '@/sudarshan/watchlist/ImportSheet' // F15
import { DeleteDialog, NameDialog } from '@/sudarshan/watchlist/ListDialogs'
import { ListStrip, ownId, ownRef, tabsFor } from '@/sudarshan/watchlist/ListStrip'
import { LISTS_FULL, ListTabs, PANEL_ID, tabId } from '@/sudarshan/watchlist/ListTabs'
import { LiveList } from '@/sudarshan/watchlist/LiveList'
import { OPEN_LIST_KEY } from '@/sudarshan/watchlist/openList'
import { copyName, copyPreset } from '@/sudarshan/watchlist/PresetLine'
import { RankedLine } from '@/sudarshan/watchlist/RankedLine' // F16
import { SearchSheet } from '@/sudarshan/watchlist/SearchSheet' // F13
import { SectionSheets } from '@/sudarshan/watchlist/SectionMenus'
import type { OrderRequest } from '@/sudarshan/watchlist/SymbolSheet'
import { type OverlayRequest, useOverlay } from '@/sudarshan/watchlist/useOverlay'
import { useRanked } from '@/sudarshan/watchlist/useRanked' // F16
import { MAX_ITEMS, MAX_LISTS, useWatchlists } from '@/sudarshan/watchlist/useWatchlists'
import { useViewPref } from '@/sudarshan/watchlist/ViewSheet'
import { BUILT_IN } from '@/sudarshan/watchlist/v2/arrange'
import { useDraftReturn } from '@/sudarshan/watchlist/v2/draftStore' // GA6.4
import { useAlertOffers } from '@/sudarshan/watchlist/v2/listAlert'
import { FLAG_LIST_WORDS, flagName, itemsOf, renameFlag } from '@/sudarshan/watchlist/v2/marks'
import { kindOfRef, tvFor } from '@/sudarshan/watchlist/v2/menuRules'
import { parseRankedRef, rankedLabel } from '@/sudarshan/watchlist/v2/ranked' // F16
import { groupsOf, SECTIONS_FULL, useCollapsed } from '@/sudarshan/watchlist/v2/sections'
import { LIMITS, type RefKind } from '@/sudarshan/watchlist/v2/types'
import { useListView, useV2State, viewKey } from '@/sudarshan/watchlist/v2/useListView'
import { usePush } from '@/sudarshan/watchlist/v2/usePush'
import { toast } from '@/utils/toast'

export { OPEN_LIST_KEY }

function readOpenList(): number | null {
  try {
    const id = Number(localStorage.getItem(OPEN_LIST_KEY))
    return Number.isInteger(id) && id > 0 ? id : null
  } catch {
    return null
  }
}

function saveOpenList(id: number): void {
  try {
    localStorage.setItem(OPEN_LIST_KEY, String(id))
  } catch {
    // Storage refused (a private window): the choice lasts for the visit.
  }
}

const NO_ITEMS: WatchlistItem[] = []
const flagNumber = (ref: string) => Number(ref.slice(5))

/** M8.6: while another list is open, only these sheets act on what is on screen; the rest act on the own list. */
const OWN_ONLY = new Set([
  'add',
  'delete',
  'section',
  'sectionName',
  'sectionRemove',
  'pickSection',
  'pickList',
  'followRow', // F11
  'follow', // F11
])
const actsOnScreen = (kind: string, flag: boolean) =>
  !OWN_ONLY.has(kind) && (kind !== 'rename' || flag)

const HEADER_BUTTON =
  'inline-flex min-h-12 items-center gap-1.5 rounded-[0.875rem] px-4 text-[0.9375rem] font-semibold outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50'

/** Review M4: a tap that leaves edit mode, held while the question asks about the moves not saved. */
interface Leaving {
  /** What the tap was for, run after Save order or Discard moves (edit mode has ended by then). */
  after: () => void
  /** A sheet that takes the question's place (New list, Import); otherwise the question closes. */
  sheet?: OverlayRequest
  /** Answered: hidden at once, forgotten when its entry has gone. */
  answered?: boolean
}

/** Why Add is off for a full list, in a trader's words. */
export const LIST_FULL = `This list holds ${MAX_ITEMS} symbols, the most a list can. Remove one to add another.`

export default function Watchlist() {
  // Prices and search need the API key and today's Upstox login; the key is
  // null until both are there, and the notice says which is missing.
  const access = usePriceAccess()
  const { apiKey } = access
  const [market, setMarket] = useState<MarketCalendar>(CALENDAR_LOADING)
  const day = useIstDay()
  const { isOpen, anyOpen } = useMarketOpen(market)
  const dayFacts = useDayFactsShared(day) // E42
  // v0.25.0: an order on something already held uses its product. The positions are read when
  // the page opens, after an order event, on a reconnect and on return, and every 45 s while a
  // market is open (v0.26.0, F6), and a row's sheet and a strike row's sheet read them
  // (`ticket/held.ts`): a contract held in one product opens its ticket in it. Without the key (a
  // family render too) nothing is read.
  const heldBook = useHeldTickets({ apiKey, enabled: apiKey !== null, marketOpen: anyOpen })

  const watchlists = useWatchlists()
  // M8.5: the favourite tabs and the All lists sheet, only once the server says v2 is on.
  const v2Read = useV2State()
  const v2State = v2Read.data
  const v2 = v2State?.enabled === true
  // The store is newer than this app or cannot be read: the server's sentence is shown, so the
  // page never quietly becomes today's page without saying why the new features are missing.
  const recordSaid = v2Read.error?.code === 'record' ? v2Read.error.message : null
  usePush(v2)
  // SUDARSHAN M9 UI7: the lists a screener feeds, who it put in the open one, and its pushes.
  const queryClient = useQueryClient()
  const { socket } = useSocketContext()
  const fed = useFedLists()
  useScreenerPush(queryClient, fed.size > 0 ? socket : null)
  const fedIds = useMemo(() => new Set(fed.keys()), [fed])
  const [chosen, setChosen] = useState<number | null>(readOpenList)
  const active = watchlists.lists.find((list) => list.id === chosen) ?? watchlists.lists[0] ?? null
  const items = active?.items ?? NO_ITEMS
  const members = useListMembership(active?.id ?? null, active ? fed.has(active.id) : false)
  const full = items.length >= MAX_ITEMS
  const [editing, setEditing] = useState(false)
  // Review M4: what a tap that leaves edit mode with moves not saved goes on to do, once answered.
  const [leaving, setLeaving] = useState<Leaving | null>(null)
  // A favourite that is not one of his own lists (built-in, ranked, flag): its rows come in later changes.
  const [otherRef, setOtherRef] = useState<string | null>(null)
  // F8 (v2): a flag list is read from `view` alone: its rows are the flagged symbols, newest flag first.
  const flagRef = v2 && otherRef?.startsWith('flag:') ? otherRef : null
  const flagView = useListView(flagRef).data
  const flagItems = useMemo(() => itemsOf(flagView), [flagView])
  // F10 (v2): a built-in list is read from `view` alone, as a flag list is: locked, in the master's order.
  const presetRef = v2 && otherRef?.startsWith('preset:') ? otherRef : null
  const presetRead = useListView(presetRef)
  const presetView = presetRead.data
  const presetItems = useMemo(() => itemsOf(presetView), [presetView])
  const [copyKeys, setCopyKeys] = useState<readonly string[] | null>(null)
  // F16 (v2): a ranked list is read from the `ranked` op alone: locked, in Upstox's order, moving only at a read.
  const rankedRef =
    v2 && otherRef?.startsWith('ranked:') && parseRankedRef(otherRef) ? otherRef : null
  const ranking = useRanked(rankedRef)
  const rankedName = rankedRef ? rankedLabel(rankedRef) : ''
  const shownItems = flagRef
    ? flagItems
    : presetRef
      ? presetItems
      : rankedRef
        ? ranking.items
        : items

  // What is open over the list lives in the address, so Back closes it.
  const { overlay, open, swap, close } = useOverlay(v2)
  const openItemId = overlay?.kind === 'item' ? overlay.itemId : null
  const order = overlay?.kind === 'order' ? overlay.order : null
  const alertRequest = overlay?.kind === 'alert' ? overlay.alert : null // SUDARSHAN M10.2
  const navigate = useNavigate()

  // An overlay that cannot be shown (an instrument no longer in the list, a
  // ticket or an alert form without its instrument, a list action with no
  // list) is closed once the lists are known, rather than left open over nothing.
  const settled = !watchlists.loading
  const orphan =
    overlay !== null &&
    settled &&
    ((overlay.kind === 'item' && !shownItems.some((item) => item.id === overlay.itemId)) ||
      (overlay.kind === 'copy' &&
        ((presetRef === null && rankedRef === null) || copyKeys === null)) || // F10, F16
      (overlay.kind === 'export' && !tvFor(kindOfRef(otherRef)).export) || // F15
      (otherRef !== null && !actsOnScreen(overlay.kind, flagRef !== null)) || // M8.6
      (overlay.kind === 'order' && overlay.order === null) ||
      (overlay.kind === 'follow' && overlay.form === null) || // F11
      (overlay.kind === 'alert' && overlay.alert === null) ||
      (overlay.kind === 'unsaved' && leaving === null) || // review M4: a reload or a link asks nothing
      (overlay.kind !== 'item' &&
        overlay.kind !== 'order' &&
        overlay.kind !== 'alert' &&
        overlay.kind !== 'follow' &&
        overlay.kind !== 'new' &&
        overlay.kind !== 'copy' &&
        !active))
  useEffect(() => {
    if (orphan) close()
  }, [orphan, close])

  const held = useMemo(
    () => new Set(items.map((item) => keyOf(item.symbol, item.exchange))),
    [items]
  )

  const select = useCallback((listId: number) => {
    setChosen(listId)
    saveOpenList(listId)
    setOtherRef(null)
    setEditing(false)
  }, [])
  const selectRef = useCallback(
    (ref: string) => {
      const id = ownId(ref)
      if (id !== null) select(id)
      else {
        setOtherRef(ref)
        setEditing(false)
      }
    },
    [select]
  )
  const tabs = useMemo(() => {
    if (!v2) return []
    const shown = tabsFor(v2State?.favourites ?? [], watchlists.lists)
    const open = active ? ownRef(active.id) : null
    // The open list always has a tab, even when it is not a favourite.
    // F10: a built-in list opened from All lists has a tab too, once its view says its name.
    if (presetRef && presetView && !shown.some((tab) => tab.ref === presetRef))
      return [
        ...shown,
        { ref: presetRef, kind: 'preset' as const, name: presetView.name, count: presetView.total },
      ]
    // F16: a ranked list opened from All lists has a tab too, named as the server names it.
    if (rankedRef && !shown.some((tab) => tab.ref === rankedRef))
      return [...shown, { ref: rankedRef, kind: 'ranked' as const, name: rankedName, count: null }]
    return open && !otherRef && !shown.some((tab) => tab.ref === open) && active
      ? [
          ...shown,
          { ref: open, kind: 'list' as const, name: active.name, count: active.items.length },
        ]
      : shown
  }, [
    v2,
    v2State?.favourites,
    watchlists.lists,
    active,
    otherRef,
    presetRef,
    presetView,
    rankedRef,
    rankedName,
  ])
  // M8.6: a favourite that is not an own list is never answered with the own list behind it, tab or no tab.
  const foreign =
    v2 && otherRef !== null
      ? (tabs.find((tab) => tab.ref === otherRef) ??
        (presetRef || flagRef || rankedRef // F16
          ? null
          : {
              ref: otherRef,
              kind: kindOfRef(otherRef) as RefKind,
              name: 'this list',
              count: null,
            }))
      : null
  const activeRef =
    flagRef ?? presetRef ?? (foreign ? foreign.ref : active ? ownRef(active.id) : null)

  const activeId = active?.id ?? null
  // F17: "Alert on this list" is for the list on show: an own list, a built-in, ranked or flag one.
  const alertFor = useAlertOffers(v2, fedIds)
  const listAlert = flagRef
    ? alertFor(
        flagRef,
        tabs.find((tab) => tab.ref === flagRef)?.name ?? 'Flag',
        flagItems.length,
        'flag'
      )
    : foreign
      ? !tabs.some((tab) => tab.ref === foreign.ref)
        ? undefined // M8.6: a list whose name is not known has no alert address
        : alertFor(
            foreign.ref,
            foreign.name,
            (presetRef ? presetView?.total : undefined) ?? foreign.count ?? undefined, // F10: not known is not 0
            foreign.kind
          )
      : presetRef
        ? undefined // F10: its tab is not there until the list is read
        : active
          ? alertFor(ownRef(active.id), active.name, items.length)
          : undefined
  // F3 (v2): the open own list in sections, read from the `view` op; flat while it is not read.
  const sectionsRef = v2 && active && otherRef === null ? ownRef(active.id) : null
  const viewRead = useListView(sectionsRef)
  const view = viewRead.data
  // F11: a row's sheet or form for a row the list no longer has (removed here or on another screen) is closed.
  const followGone =
    (overlay?.kind === 'followRow' ||
      (overlay?.kind === 'follow' && overlay.form?.mode !== 'add' && overlay.form !== null)) &&
    view !== undefined &&
    !view.follow.some(
      (row) =>
        row.id ===
        (overlay.kind === 'followRow' ? overlay.rowId : (overlay.form as { rowId: number }).rowId)
    )
  useEffect(() => {
    if (followGone) close()
  }, [followGone, close])
  const openFollowRow = useCallback((rowId: number) => open({ kind: 'followRow', rowId }), [open])
  // Over a sheet the form takes its place; over the list it opens as a sheet of its own.
  const hasOverlay = overlay !== null
  const openFollowForm = useCallback(
    (form: FollowForm) =>
      hasOverlay ? swap({ kind: 'follow', form }) : open({ kind: 'follow', form }),
    [hasOverlay, swap, open]
  )
  const followRows = useMemo(
    () =>
      view && sectionsRef
        ? {
            rules: view.follow,
            openRowId: overlay?.kind === 'followRow' ? overlay.rowId : null,
            onOpenRow: openFollowRow,
            onForm: openFollowForm,
          }
        : undefined,
    [view, sectionsRef, overlay, openFollowRow, openFollowForm]
  )
  const folds = useCollapsed(sectionsRef)
  // F6; F10: a built-in list has a View of its own (sort and basis), saved under its ref.
  const prefRef = sectionsRef ?? (presetView ? presetRef : null)
  const viewPref = useViewPref(prefRef, sectionsRef ? view : presetView)
  const sectionLayout = useMemo(
    () =>
      view && sectionsRef
        ? {
            groups: groupsOf(view),
            collapsed: folds.collapsed,
            onToggle: folds.toggle,
            onMenu: (sectionId: number) => open({ kind: 'section', sectionId }),
          }
        : undefined,
    [view, sectionsRef, folds.collapsed, folds.toggle, open]
  )
  // F5 (v2): edit mode as a draft saved with one `arrange`, the symbol sheet's actions, the pickers.
  const arrange = useArrange({
    ref: sectionsRef,
    listId: active?.id ?? null,
    view,
    items,
    editing,
    open: (id) => open({ kind: 'pickSection', item: id }),
  })
  // Review M4: edit mode holds its moves as a draft until Save order. Done, Done editing, a tab, All
  // lists, New list and Import leave edit mode, so with moves not saved they ask first (Save order,
  // Discard moves, Keep editing). The question is in the address, so Back closes it and keeps the
  // moves. The address changes in a transition, after the state set with it, so what the tap was for
  // is forgotten only once the question's entry has gone, never by the answer itself.
  const unsaved = arrange.edit?.dirty === true
  // GA6.4: moves not saved when the page was left by the bottom bar come back, in edit mode.
  const ownIds = useMemo(() => watchlists.lists.map((list) => list.id), [watchlists.lists])
  useDraftReturn({
    settled: settled && !v2Read.isPending,
    v2,
    listId: activeId,
    listIds: ownIds,
    listName: active?.name ?? '',
    view:
      view && sectionsRef ? { version: view.version, readAt: viewRead.dataUpdatedAt } : undefined,
    reread: () => {
      if (sectionsRef)
        void queryClient.invalidateQueries({ queryKey: viewKey(sectionsRef), exact: true })
    },
    restore: () => setEditing(true),
    dropped: (words) => toast.info(words),
  })
  const asking = useRef(false)
  const ask = useCallback(
    (next: Leaving, over = false) => {
      if (asking.current) return
      asking.current = true
      setLeaving(next)
      if (over) swap({ kind: 'unsaved' })
      else open({ kind: 'unsaved' })
    },
    [open, swap]
  )
  const questionShown = overlay?.kind === 'unsaved'
  const questionSeen = useRef(false)
  useEffect(() => {
    if (questionShown) questionSeen.current = true
    else if (questionSeen.current) {
      questionSeen.current = false
      asking.current = false
      setLeaving(null)
    }
  }, [questionShown])
  const answering = useRef(false)
  const answer = async (choice: 'save' | 'discard' | 'keep') => {
    const next = leaving
    if (!next || next.answered || answering.current) return
    answering.current = true
    try {
      // A refused save stays in edit mode with the moves, and the Save bar says why.
      const go = choice === 'discard' || (choice === 'save' && (await arrange.save()))
      setLeaving({ ...next, answered: true })
      if (!go) {
        close()
        return
      }
      setEditing(false)
      next.after()
      if (next.sheet) swap(next.sheet)
      else close()
    } finally {
      answering.current = false
    }
  }
  const leaveEditing = () => (unsaved ? ask({ after: () => {} }) : setEditing(false))
  const symbolActions = useMemo(
    () =>
      view && sectionsRef
        ? {
            onSection:
              view.sections.length > 0
                ? (item: WatchlistItem) => swap({ kind: 'pickSection', item: item.id })
                : undefined,
            onCopy: (item: WatchlistItem) =>
              swap({ kind: 'pickList', item: item.id, section: null, move: false }),
          }
        : undefined,
    [view, sectionsRef, swap]
  )
  const { move, place, removeItem: removeFromList } = watchlists
  const openSheet = useCallback((itemId: number) => open({ kind: 'item', itemId }), [open])
  const moveItem = useCallback(
    (item: WatchlistItem, by: -1 | 1) => {
      if (activeId !== null) void move(activeId, item.id, by)
    },
    [activeId, move]
  )
  // M8.3 N4.2: a row dragged by its handle, saved once with the whole order.
  const placeItem = useCallback(
    (item: WatchlistItem, toIndex: number) => {
      if (activeId !== null) void place(activeId, item.id, toIndex)
    },
    [activeId, place]
  )
  const removeItem = useCallback(
    (item: WatchlistItem) => {
      if (activeId === null) return
      if (openItemId === item.id) close()
      void removeFromList(activeId, item)
    },
    [activeId, openItemId, close, removeFromList]
  )
  const startAdding = useMemo(
    () => (apiKey === null || full ? undefined : () => open({ kind: 'add' })),
    [apiKey, full, open]
  )
  const placeOrder = useCallback(
    (request: OrderRequest) => swap({ kind: 'order', order: request }),
    [swap]
  )
  // The sheet's Set alert swaps it for the alert form, as Buy swaps it for the ticket.
  const setAlert = useCallback(
    (request: AlertPrefill) => swap({ kind: 'alert', alert: request }),
    [swap]
  )
  const deleting = overlay?.kind === 'delete'
  const presetPanel = useMemo(
    () => ({
      id: PANEL_ID,
      role: 'tabpanel' as const,
      'aria-label': presetView?.name ?? (rankedName || undefined), // F16
    }),
    [presetView?.name, rankedName]
  )
  // M8.6: the list to delete is the one on screen when the confirmation opened. If another list
  // comes on screen while it is open, it closes and nothing is sent.
  const [doomedId, setDoomedId] = useState<number | null>(null)
  const doomedList = watchlists.lists.find((list) => list.id === doomedId) ?? null
  const doomed = useMemo(
    () =>
      deleting && doomedList ? { name: doomedList.name, count: doomedList.items.length } : null,
    [deleting, doomedList]
  )
  const onScreenId = otherRef === null ? activeId : null
  useEffect(() => {
    if (!deleting) setDoomedId(null)
    else if (doomedId === null) {
      if (onScreenId === null) close()
      else setDoomedId(onScreenId) // a link to the confirmation: the list on screen now
    } else if (doomedList !== null && onScreenId !== doomedId) close()
  }, [deleting, doomedId, doomedList, onScreenId, close])
  const panel = useMemo(
    () =>
      active
        ? { id: PANEL_ID, role: 'tabpanel' as const, 'aria-labelledby': tabId(active.id) }
        : { 'aria-label': 'Watchlist' },
    [active]
  )

  const page = (
    <div className="flex flex-col gap-2">
      <MarketCalendarSource key={day} onChange={setMarket} />

      <div className="flex items-center justify-between gap-3">
        <h1 className="sd-display text-[1.75rem] leading-none font-bold md:text-[2rem]">
          Watchlist
        </h1>
        {editing ? (
          <button
            type="button"
            onClick={leaveEditing} // review M4
            className={cn(HEADER_BUTTON, 'border border-input bg-card hover:bg-accent')}
          >
            <Check aria-hidden="true" className="size-5" />
            Done
          </button>
        ) : presetRef || rankedRef ? null /* F10, F16: no Add on a built-in or ranked list */ : (
          <button
            type="button"
            disabled={!active || apiKey === null || full || otherRef !== null}
            aria-describedby={full ? 'sd-watchlist-full' : undefined}
            onClick={() => open({ kind: 'add' })}
            className={cn(HEADER_BUTTON, 'bg-primary text-primary-foreground hover:bg-primary/90')}
          >
            <Plus aria-hidden="true" className="size-5" />
            Add
          </button>
        )}
      </div>

      {full && !editing && !presetRef && !rankedRef && (
        <p id="sd-watchlist-full" className="px-1 text-xs font-medium text-muted-foreground">
          {LIST_FULL}
        </p>
      )}

      <AccessNotice access={access} />

      {recordSaid && (
        <section
          role="alert"
          className="rounded-[1.125rem] border border-[color:var(--down)] bg-card px-4 py-3.5"
        >
          <p className="text-sm font-semibold">{recordSaid}</p>
        </section>
      )}

      {watchlists.error && watchlists.lists.length === 0 ? (
        <section
          role="alert"
          className="flex flex-col items-start gap-3 rounded-[1.125rem] border border-[color:var(--down)] bg-card px-4 py-3.5"
        >
          <p className="text-sm font-semibold">{watchlists.error}</p>
          <button
            type="button"
            onClick={() => void watchlists.retry()}
            className={cn(HEADER_BUTTON, 'border border-input bg-card hover:bg-accent')}
          >
            <RefreshCw aria-hidden="true" className="size-4" />
            Try again
          </button>
        </section>
      ) : (
        <>
          {active && (
            <ListTabs
              lists={watchlists.lists}
              activeId={active.id}
              editing={editing}
              onSelect={select}
              onCreate={() =>
                unsaved ? ask({ after: () => {}, sheet: { kind: 'new' } }) : open({ kind: 'new' })
              } // review M4
              onRename={() => open({ kind: 'rename' })}
              onEdit={() => (editing ? leaveEditing() : setEditing(true))} // review M4
              onDelete={() => {
                setDoomedId(onScreenId)
                open({ kind: 'delete' })
              }}
              fed={fedIds}
              onNewSection={
                sectionsRef ? () => open({ kind: 'sectionName', sectionId: null }) : undefined
              }
              onView={prefRef ? () => open({ kind: 'view' }) : undefined} // F6, F10
              kind={kindOfRef(otherRef)} // M8.6: the menu follows the list on screen
              onImport={
                v2
                  ? () =>
                      unsaved
                        ? ask({ after: () => {}, sheet: { kind: 'import' } })
                        : open({ kind: 'import' })
                  : undefined
              } // F15; review M4
              onExport={v2 ? () => open({ kind: 'export' }) : undefined} // F15
              alert={v2 ? listAlert : undefined} // F17; switch off: today's menu (review H1)
              newSectionOff={
                view && view.sections.length >= LIMITS.sections_per_list ? SECTIONS_FULL : null
              }
              strip={
                v2 ? (
                  <ListStrip
                    tabs={tabs}
                    activeRef={activeRef}
                    fed={fedIds}
                    onSelect={(ref) =>
                      unsaved ? ask({ after: () => selectRef(ref) }) : selectRef(ref)
                    } // review M4
                    onAll={() => open({ kind: 'lists' })}
                  />
                ) : undefined
              }
            />
          )}

          {
            flagRef && (
              <p className="px-1 text-[0.8125rem] font-medium text-[color:var(--text-secondary)]">
                {FLAG_LIST_WORDS}
              </p>
            ) /* F8 */
          }
          {rankedRef && (
            <RankedLine ranking={ranking} name={rankedName} pullOff={overlay !== null} /> // F16; review M1
          )}
          {presetRef && !presetView ? (
            <section
              id={PANEL_ID}
              role="tabpanel"
              aria-label={foreign?.name ?? 'Built-in list'}
              className="flex flex-col items-start gap-3 rounded-[1.125rem] border bg-card px-4 py-6 text-sm font-medium"
            >
              {presetRead.isError ? (
                <>
                  <p role="alert" className="font-semibold">
                    {presetRead.error.message /* the server's sentence: never an empty list */}
                  </p>
                  {presetRead.error.code !== 'gone' && (
                    <button
                      type="button"
                      onClick={() => void presetRead.refetch()}
                      className={cn(HEADER_BUTTON, 'border border-input bg-card hover:bg-accent')}
                    >
                      <RefreshCw aria-hidden="true" className="size-4" />
                      Try again
                    </button>
                  )}
                </>
              ) : (
                <output>Reading the list.</output>
              )}
            </section>
          ) : foreign && !flagRef && !presetRef && !rankedRef ? (
            <section
              id={PANEL_ID}
              role="tabpanel"
              aria-label={foreign.name}
              className="rounded-[1.125rem] border bg-card px-4 py-6 text-center text-sm font-medium"
            >
              The rows of {foreign.name} are not shown on this screen yet.
              {foreign.kind !== 'list' && <span className="mt-2 block">{BUILT_IN}</span>}
            </section>
          ) : rankedRef && shownItems.length === 0 ? null /* F16: the line above says why */ : (
            <LiveList
              items={shownItems}
              apiKey={apiKey}
              isOpen={isOpen}
              dayFacts={dayFacts}
              loading={watchlists.loading}
              editing={editing && !flagRef}
              listName={
                (presetRef ? presetView?.name : rankedRef ? rankedName : active?.name) ?? 'the list'
              }
              openItemId={openItemId}
              panel={presetRef || rankedRef ? presetPanel : panel}
              onOpen={openSheet}
              onMove={moveItem}
              onPlace={placeItem} // N4.2
              onRemove={removeItem}
              onAdd={otherRef ? undefined : startAdding}
              onCloseSheet={close}
              onOrder={placeOrder}
              onAlert={setAlert}
              members={flagRef || presetRef || rankedRef ? undefined : members}
              sections={sectionLayout}
              arrange={arrange.edit} // F5
              symbolActions={symbolActions} // F5
              viewPref={prefRef ? viewPref : undefined} // F6, F10
              viewOpen={overlay?.kind === 'view'} // F6
              view={flagRef ? flagView : sectionsRef ? view : presetRef ? presetView : undefined} // F7, F8, F10
              flagNames={v2 ? (v2State?.flag_names ?? []) : undefined} // F8
              noRemove={flagRef !== null || presetRef !== null || rankedRef !== null} // F8, F10, F16
              followRows={flagRef || presetRef || rankedRef ? undefined : followRows} // F11
              metrics={rankedRef ? ranking.metrics : undefined} // F16
              picker={
                v2 && overlay?.kind === 'strikes' && overlay.pick && active && otherRef === null
                  ? {
                      ...overlay.pick,
                      listName: active.name,
                      full,
                      onAdd: async (symbol, exchange) => {
                        await watchlists.addItem(active.id, symbol, exchange)
                      },
                      onFollow: openFollowForm,
                      onClose: close,
                    }
                  : undefined
              } // F14
              preset={
                presetView
                  ? {
                      lines: presetView.lines,
                      onCopy: (keys) => {
                        setCopyKeys(keys)
                        open({ kind: 'copy' })
                      },
                    }
                  : rankedRef
                    ? {
                        lines: [], // F16: the age line above is the ranking's own
                        onCopy: (keys) => {
                          setCopyKeys(keys)
                          open({ kind: 'copy' })
                        },
                      }
                    : undefined
              } // F10
            />
          )}
        </>
      )}

      {v2 && (
        <AllListsSheet
          open={overlay?.kind === 'lists'}
          onClose={close}
          fed={fedIds}
          activeRef={activeRef}
          onPick={(ref) => {
            if (unsaved)
              ask({ after: () => selectRef(ref) }, true) // review M4
            else {
              selectRef(ref)
              close()
            }
          }}
          onNew={() =>
            unsaved ? ask({ after: () => {}, sheet: { kind: 'new' } }, true) : swap({ kind: 'new' })
          } // review M4
          newOff={watchlists.lists.length >= MAX_LISTS ? LISTS_FULL : null}
        />
      )}

      {v2 && (
        // F15: Import from TradingView; "this list" only for the own list on screen, on the version read.
        <ImportSheet
          open={overlay?.kind === 'import'}
          onClose={close}
          here={
            active && otherRef === null
              ? { id: active.id, name: active.name, version: view?.version ?? null }
              : null
          }
          onDone={(done, opened) => {
            toast.success(done.words)
            select(opened)
            close()
          }}
        />
      )}

      {v2 && (
        // F15: Export for TradingView, for the list on screen.
        <ExportSheet open={overlay?.kind === 'export'} onClose={close} listRef={activeRef} />
      )}

      {v2 && (
        <SectionSheets
          overlay={overlay}
          view={view}
          listId={active?.id ?? null}
          alertFor={alertFor}
          onSwap={swap}
          onClose={close}
        />
      )}

      {v2 && (
        // Review M4: leaving edit mode with moves not saved.
        <UnsavedSheet
          open={questionShown && leaving !== null && !leaving.answered}
          listName={active?.name ?? 'the list'}
          busy={arrange.edit?.busy === true}
          onSave={() => void answer('save')}
          onDiscard={() => void answer('discard')}
          onKeep={() => void answer('keep')}
        />
      )}

      {v2 && (
        <ArrangeSheets
          overlay={overlay}
          view={view}
          items={items}
          listId={active?.id ?? null}
          sendTo={arrange.sendTo}
          sectionOf={arrange.sectionOf}
          onClose={close}
        />
      )}

      {v2 && active !== null && (
        // F13: with the switch on, the search sheet takes the place of today's Add sheet.
        <SearchSheet
          open={overlay?.kind === 'add' && otherRef === null}
          onOpenChange={(next) => {
            if (!next) close()
          }}
          listId={active.id}
          listName={active.name}
          held={held}
          full={full}
          onAdd={async (symbol, exchange) => {
            await watchlists.addItem(active.id, symbol, exchange)
          }}
          onFollow={openFollowForm}
          onPickStrike={(underlying, exchange) =>
            swap({ kind: 'strikes', pick: { underlying, exchange } })
          } // F14
        />
      )}

      <AddSymbolSheet
        open={!v2 && overlay?.kind === 'add' && active !== null && otherRef === null}
        onOpenChange={(next) => {
          if (!next) close()
        }}
        apiKey={apiKey}
        listName={active?.name ?? 'the list'}
        held={held}
        full={full}
        onAdd={async (result) => {
          if (active) await watchlists.addItem(active.id, result.symbol, result.exchange)
        }}
      />

      <NameDialog
        mode={
          overlay?.kind === 'copy' && (presetView || rankedRef) && copyKeys // F16
            ? 'copy'
            : overlay?.kind === 'new'
              ? 'create'
              : overlay?.kind === 'rename'
                ? flagRef
                  ? 'flag'
                  : otherRef === null
                    ? 'rename'
                    : null
                : null
        }
        current={
          overlay?.kind === 'copy' && (presetView || rankedRef)
            ? copyName(presetView?.name ?? rankedName) // F16
            : flagRef
              ? flagName(v2State?.flag_names, flagNumber(flagRef))
              : (active?.name ?? '')
        }
        onClose={close}
        onSubmit={async (name) => {
          if (overlay?.kind === 'copy' && (presetRef ?? rankedRef) && copyKeys) {
            // F10: every key in the order shown; the server's words (the 250 cut) are shown as sent.
            const copied = await copyPreset(
              queryClient,
              (presetRef ?? rankedRef) as string,
              copyKeys,
              name
            ) // F16
            toast.success(copied.words)
            select(copied.done.list)
            return
          }
          if (overlay?.kind === 'rename' && flagRef) {
            // M8.6: the flag on screen, by the existing flag rename op, on the flags version read.
            await renameFlag(
              queryClient,
              v2State?.flag_names,
              v2State?.versions?.flags ?? 0,
              flagNumber(flagRef),
              name
            )
            return
          }
          if (overlay?.kind === 'rename' && active && otherRef === null) {
            await watchlists.rename(active.id, name)
          } else {
            const created = await watchlists.create(name)
            select(created.id)
          }
        }}
      />

      <DeleteDialog
        list={doomed}
        onClose={close}
        onConfirm={async () => {
          if (doomedId === null || doomedId !== onScreenId) return
          const next = await watchlists.remove(doomedId)
          if (next !== null) select(next)
        }}
      />

      {v2 && (
        <FollowRowSheet
          form={overlay?.kind === 'follow' ? overlay.form : null}
          view={view}
          onClose={close}
          onSwap={(form) => swap({ kind: 'follow', form })}
        />
      )}

      <PlaceOrderDialog
        open={order !== null}
        onOpenChange={(next) => {
          if (!next) close()
        }}
        symbol={order?.item.symbol ?? ''}
        exchange={order?.item.exchange ?? ''}
        action={order?.action ?? 'BUY'}
        lotSize={order?.contract.lotSize ?? 1}
        tickSize={order?.contract.tickSize ?? 0.05}
        product={order?.product}
        strategy="Watchlist"
        {...heldBook.ticket}
      />

      {alertRequest && (
        <AlertFormSheet
          prefill={alertRequest}
          onClose={close}
          onSaved={(saved) => {
            close()
            toastAlertSet(saved, navigate)
          }}
        />
      )}
    </div>
  )
  return <HeldContext.Provider value={heldBook.book}>{page}</HeldContext.Provider>
}
