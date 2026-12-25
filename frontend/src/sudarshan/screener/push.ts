import type { InfiniteData, QueryClient } from '@tanstack/react-query'
import { useEffect, useSyncExternalStore } from 'react'
import type { Socket } from 'socket.io-client'
import { connectionCount } from '@/sudarshan/books/sharedSocket'
import { WATCHLISTS_KEY } from '@/sudarshan/watchlist/useWatchlists'
import { screenerApi } from './api'
import { patchRun, readCard } from './dashboardCache'
import {
  BREADTH_KEY,
  DASHBOARD_KEY,
  MEMBERSHIP_KEY,
  RESULTS_KEY,
  RUNS_KEY,
  runsKey,
  STATE_KEY,
  TODAY_KEY,
} from './keys'
import { applyRun, applyState } from './stateCache'
import type {
  Breadth,
  Dashboard,
  DashboardPush,
  ResultRow,
  Results,
  RunPush,
  RunRow,
  RunsPage,
  ScreenerState,
  StatePush,
} from './types'

/**
 * Joining the owner's room and applying what the screener pushes (design 4.5), for the Screener
 * page only: it listens while the page is open and stops when it closes.
 *
 * After every connect, the first and each reconnect, it joins with an ack (a session that is not
 * the owner's is not joined, and hears nothing), then asks for the runs after the last one it
 * saw, so what ran while the phone was away is on screen at once. `hearing` says whether this
 * screen is in the room: until it is, the page does not claim to be real-time.
 */
export type Hearing = 'unknown' | 'joined' | 'not_joined'

/** How long a join waits for its ack; without one, the next connect tries again. */
export const JOIN_WAIT_MS = 10_000
/** How long a join without an ack waits before it is tried again. */
export const RETRY_MS = [2_000, 5_000, 10_000] as const
/** Pages of "runs since" read at most in one catch-up. */
const SINCE_PAGES = 5

let hearing: Hearing = 'unknown'
const listeners = new Set<() => void>()

function hear(next: Hearing): void {
  if (hearing === next) return
  hearing = next
  for (const listener of [...listeners]) listener()
}

export function useHearing(): Hearing {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => {
        listeners.delete(listener)
      }
    },
    () => hearing,
    () => 'unknown'
  )
}

/**
 * When the page last read the whole dashboard and when its socket last left the room, on one
 * counter: a join re-reads the dashboard only when the socket was away after the last read began
 * (a reconnect), never when the layout is the one just read.
 */
let stamp = 0
let readBegan = 0
let awayAt = 0
/** The same for the F&O breadth's own read (M9.9). */
let breadthRead = 0

/** The dashboard's read is beginning: what the socket missed before now, this read brings. */
export function noteDashboardRead(): void {
  stamp += 1
  readBegan = stamp
}

/** The F&O breadth, read when the page opens; the pushes keep it, a reconnect reads it again. */
export async function readBreadth(signal?: AbortSignal): Promise<Breadth> {
  stamp += 1
  breadthRead = stamp
  return screenerApi.breadth(signal)
}

function noteAway(): void {
  stamp += 1
  awayAt = stamp
}

/** The state, read the page's own way: a read in flight is shared and a fresh one is not repeated. */
export async function readState(): Promise<ScreenerState> {
  const state = await screenerApi.state()
  noteSeen(state.last_run_id)
  return state
}
export const STATE_STALE_MS = 30_000

/** The newest run id this page has seen: the catch-up asks for what came after it. */
let seen = 0

export function noteSeen(runId: number): void {
  if (runId > seen) seen = runId
}

/**
 * A pushed run patches what the page holds: the screen's card, its open results and its history
 * (a new row at the top). Runs the cache cannot place are read again.
 */
export function onRun(client: QueryClient, push: RunPush): void {
  noteSeen(push.run_id)
  const state = client.getQueryData<ScreenerState>(STATE_KEY)
  const next = state ? applyRun(state, push) : null
  if (state && next) client.setQueryData<ScreenerState>(STATE_KEY, next)
  else void client.invalidateQueries({ queryKey: STATE_KEY })
  client.setQueryData<Results>([...RESULTS_KEY, push.screen_id], (held) => {
    if (!held) return held
    return mergeResults(held, push)
  })
  // The patch is on screen; the read that follows brings the chips and the clause values of the
  // rows that stayed, which a push this small cannot carry.
  void client.invalidateQueries({ queryKey: [...RESULTS_KEY, push.screen_id] })
  client.setQueryData<InfiniteData<RunsPage, number | null>>(runsKey(push.screen_id), (held) =>
    held ? putRun(held, runOf(push)) : held
  )
  void client.invalidateQueries({ queryKey: [...RUNS_KEY, push.screen_id] })
  void client.invalidateQueries({ queryKey: TODAY_KEY })
  void client.invalidateQueries({ queryKey: MEMBERSHIP_KEY })
  onRunDashboard(client, push)
}

/**
 * The dashboard's cards of the screen that ran take the run line and the counts at once; the
 * rows move once, when each card is read alone with the `widget` op (design 3.7, LOW-B7).
 */
function onRunDashboard(client: QueryClient, push: RunPush): void {
  const held = client.getQueryData<Dashboard>(DASHBOARD_KEY)
  const next = held ? patchRun(held, push, runOf(push)) : null
  if (!next) return
  client.setQueryData<Dashboard>(DASHBOARD_KEY, next)
  for (const card of next.widgets) {
    if (card.screen_id === push.screen_id) readCard(client, card).catch(() => {})
  }
}

/** The F&O breadth of the minute just closed (M9.9): the push is the whole answer. */
export function onBreadthPush(client: QueryClient, push: Breadth): void {
  const held = client.getQueryData<Breadth>(BREADTH_KEY)
  if (held?.at && push.at && push.at < held.at) return // an older minute that came late
  client.setQueryData<Breadth>(BREADTH_KEY, push)
}

/** The layout was changed on another screen: read the dashboard again when this page's is older. */
export function onDashboardPush(client: QueryClient, push: DashboardPush): void {
  const held = client.getQueryData<Dashboard>(DASHBOARD_KEY)
  if (held && push.version <= held.version) return
  void client.invalidateQueries({ queryKey: DASHBOARD_KEY })
}

/** The history row a push stands for. */
function runOf(push: RunPush): RunRow {
  return {
    id: push.run_id,
    screen_id: push.screen_id,
    at: push.at,
    candle: push.candle,
    matches: push.counts.matches,
    entered: push.counts.entered,
    exited: push.counts.exited,
    marks: push.marks,
    missing: push.counts.missing,
    not_checked: push.counts.not_checked,
    status: 'done',
  }
}

/**
 * A row a push names carries only the instrument (and the membership id): the rest, the rank, the
 * clause values, the chip and the price, comes from the read that follows, and shows as nothing
 * until then rather than as a zero or an undefined.
 */
function fullRow(row: Partial<ResultRow> & Pick<ResultRow, 'symbol' | 'exchange'>): ResultRow {
  return {
    member_id: row.member_id ?? null,
    key: row.key,
    symbol: row.symbol,
    exchange: row.exchange,
    rank: row.rank ?? 0,
    values: row.values ?? '',
    forming: row.forming ?? false,
    chip: row.chip ?? null,
    ltp: row.ltp ?? null,
    change_pct: row.change_pct ?? null,
  }
}

/** A run joins the top of the history held, once; one already held changes nothing. */
function putRun(held: InfiniteData<RunsPage, number | null>, run: RunRow) {
  if (held.pages.some((page) => page.runs.some((have) => have.id === run.id))) return held
  const [first, ...rest] = held.pages
  if (!first) return held
  return { ...held, pages: [{ ...first, runs: [run, ...first.runs] }, ...rest] }
}

/**
 * The results after a run: the run's entered rows join, its exited rows leave, the counts move.
 * The membership chips and the clause values of the rows that stayed come from the next read of
 * the results, which a push this small cannot carry; the page reads them once the push is in.
 */
export function mergeResults(held: Results, push: RunPush): Results {
  // A run the page already shows, or an older one that arrived late, changes nothing.
  if (held.run && held.run.id >= push.run_id) return held
  const gone = new Set(push.exited.map((row) => `${row.exchange}:${row.symbol}`))
  const keep = held.rows.filter((row) => !gone.has(`${row.exchange}:${row.symbol}`))
  const have = new Set(keep.map((row) => `${row.exchange}:${row.symbol}`))
  const added = push.entered
    .filter((row) => !have.has(`${row.exchange}:${row.symbol}`))
    .map(fullRow)
  const run = runOf(push)
  return {
    ...held,
    run,
    rows: [...added, ...keep],
    not_checked: { ...held.not_checked, count: push.counts.not_checked },
  }
}

function suggestionMoved(shown: Dashboard, push: StatePush): boolean {
  const held = new Set(shown.widgets.map((card) => card.screen_id))
  const oldest = Math.min(...held)
  const room = shown.widgets.length < shown.limits.widgets
  return (
    push.resync === true ||
    push.removed.some((id) => held.has(id)) ||
    push.screens.some((part) =>
      part.status === 'active'
        ? !held.has(part.id) && (room || part.id > oldest)
        : held.has(part.id)
    )
  )
}

export function onStatePush(client: QueryClient, push: StatePush): void {
  const state = client.getQueryData<ScreenerState>(STATE_KEY)
  // The engine's state moved (the 15:30 close, a feed drop): each card's own line, with its own
  // next check, is worded by the server, so the cards are read again.
  if (state && push.engine && push.engine.state !== state.engine.state)
    void client.invalidateQueries({ queryKey: DASHBOARD_KEY })
  // A layout that is only a suggestion is the Active screens at this moment (newest first, up to
  // the limit), and no dashboard push says one was added, removed, paused or resumed. It is
  // compared with the suggestion's own cards, not with the state cache, which a Pause made on
  // this phone has already changed before the push arrives.
  const shown = client.getQueryData<Dashboard>(DASHBOARD_KEY)
  if (shown?.suggested && suggestionMoved(shown, push)) {
    void client.invalidateQueries({ queryKey: DASHBOARD_KEY })
  } else if (state && shown) {
    // A screen edited elsewhere (its version moved): its cards' mode and day-only words are read again.
    const moved = new Set(
      push.screens
        .filter((part) => {
          const held = state.screens.find((row) => row.id === part.id)
          return held !== undefined && held.version !== part.version
        })
        .map((part) => part.id)
    )
    for (const card of shown.widgets) {
      if (moved.has(card.screen_id) && !card.rows_pending) readCard(client, card).catch(() => {})
    }
  }
  const next = state ? applyState(state, push) : null
  if (state && next) client.setQueryData<ScreenerState>(STATE_KEY, next)
  else void client.invalidateQueries({ queryKey: STATE_KEY })
}

/** Read what ran after the last run seen, oldest first, and apply each as a pushed run would. */
export async function catchUp(client: QueryClient): Promise<void> {
  if (seen === 0) {
    const state = await client.fetchQuery({
      queryKey: STATE_KEY,
      queryFn: readState,
      staleTime: STATE_STALE_MS,
    })
    noteSeen(state.last_run_id)
    return
  }
  let after = seen
  let moved = false
  for (let page = 0; page < SINCE_PAGES; page += 1) {
    const { runs, more } = await screenerApi.runsSince(after)
    for (const run of runs) {
      if (run.id > after) after = run.id
      moved = true
    }
    if (!more || runs.length === 0) break
  }
  noteSeen(after)
  // The layout may have changed on another screen while the socket was away: read it again then,
  // and share a read already in flight. A join of a socket that never left (the page's own read
  // began after it connected) finds the layout it just read, unless runs moved meanwhile: the
  // cards' rows are behind those, so the read is not a repeat.
  if (awayAt > breadthRead) void client.invalidateQueries({ queryKey: BREADTH_KEY })
  if (awayAt > readBegan || moved)
    void client.invalidateQueries({ queryKey: DASHBOARD_KEY }, { cancelRefetch: false })
  if (moved) {
    // Which screens moved, and their lists, is the state's to say.
    void client.invalidateQueries({ queryKey: STATE_KEY })
    void client.invalidateQueries({ queryKey: RESULTS_KEY })
    void client.invalidateQueries({ queryKey: RUNS_KEY })
    void client.invalidateQueries({ queryKey: TODAY_KEY })
  }
}

/** Listen on the app's shared connection while the page is open. */
/**
 * A screener changed a list (an add, an exit, a pin): the chips, the watchlists themselves and the
 * screens' counts are read again. The push says only that, so nothing is patched from it.
 */
export function onListsPush(client: QueryClient): void {
  void client.invalidateQueries({ queryKey: MEMBERSHIP_KEY })
  void client.invalidateQueries({ queryKey: WATCHLISTS_KEY, exact: true })
  void client.invalidateQueries({ queryKey: STATE_KEY })
}

export function useScreenerPush(client: QueryClient, socket: Socket | null): void {
  useEffect(() => {
    if (!socket) {
      hear('unknown')
      return
    }
    let alive = true
    const timers = new Set<ReturnType<typeof setTimeout>>()
    let connection = connectionCount(socket) ?? 1

    const later = (attempt: number, again: () => void) => {
      const wait = RETRY_MS[attempt]
      if (wait === undefined) return
      const timer = setTimeout(() => {
        timers.delete(timer)
        if (alive) again()
      }, wait)
      timers.add(timer)
    }
    const current = (at: number) =>
      alive && socket.connected && (connectionCount(socket) ?? 1) === at

    const read = (at: number, attempt = 0) => {
      catchUp(client).catch(() => later(attempt, () => current(at) && read(at, attempt + 1)))
    }
    const join = (at: number, attempt = 0) => {
      socket
        .timeout(JOIN_WAIT_MS)
        .emit('sudarshan_screener_join', (error: unknown, ack?: { ok?: unknown }) => {
          if (!current(at)) return
          if (error || !ack || ack.ok !== true) {
            // No ack, or not the owner's session: not in the room.
            later(attempt, () => current(at) && join(at, attempt + 1))
            return
          }
          hear('joined')
          read(at)
        })
    }
    const onConnect = () => {
      connection = connectionCount(socket) ?? 1
      hear('not_joined')
      join(connection)
    }
    const onDisconnect = () => {
      noteAway()
      hear('not_joined')
    }
    const run = (push: RunPush) => onRun(client, push)
    const state = (push: StatePush) => onStatePush(client, push)
    const lists = () => onListsPush(client)
    const layout = (push: DashboardPush) => onDashboardPush(client, push)
    const breadth = (push: Breadth) => onBreadthPush(client, push)

    socket.on('connect', onConnect)
    socket.on('disconnect', onDisconnect)
    socket.on('sudarshan_screener_run', run)
    socket.on('sudarshan_screener_state', state)
    socket.on('sudarshan_screener_lists', lists)
    socket.on('sudarshan_screener_dashboard', layout)
    socket.on('sudarshan_screener_breadth', breadth)
    if (socket.connected) onConnect()
    else {
      noteAway() // not in the room yet: what the layout does until the join is read at the join
      hear('not_joined')
    }
    return () => {
      alive = false
      for (const timer of timers) clearTimeout(timer)
      socket.off('connect', onConnect)
      socket.off('disconnect', onDisconnect)
      socket.off('sudarshan_screener_run', run)
      socket.off('sudarshan_screener_state', state)
      socket.off('sudarshan_screener_lists', lists)
      socket.off('sudarshan_screener_dashboard', layout)
      socket.off('sudarshan_screener_breadth', breadth)
      hear('unknown')
    }
  }, [client, socket])
}

/** Tests only: forget what was seen and where the screen stands. */
export function resetScreenerPushForTests(): void {
  seen = 0
  stamp = 0
  readBegan = 0
  awayAt = 0
  breadthRead = 0
  hearing = 'unknown'
}
