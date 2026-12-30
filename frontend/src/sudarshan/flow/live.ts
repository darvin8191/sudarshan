// SUDARSHAN M4.19 (D17): order flow pushed to the owner's open page, on the app's one Socket.IO
// connection. After every connect the page asks to join the owner's room (`sudarshan_flow_join`,
// answered `{ok}`); a session that is not the owner's hears nothing. When the page closes it leaves
// the room, since the app's other screens share the connection and would go on receiving it. Asking
// and leaving go one after the other, each waiting for its answer, so a page closed and opened again
// at once ends inside.
//
// The service pushes only while a page holds the instrument (`watch`, 30 s at a time): `Holder` asks
// again well before, one request at a time, and lets go when the page closes or the phone sleeps.
import type { Socket } from 'socket.io-client'
import { connectionCount } from '@/sudarshan/books/sharedSocket'
import { type FlowError, flowCall, problemOf } from './api'
import { EVENT_UPDATE, type Hold, JOIN_EVENT, LEASE_MS, type Update } from './types'

/** How long a join waits for its answer; without one it is asked again. */
export const JOIN_WAIT_MS = 10_000
/** The waits before a join that was not answered is asked again; then the next connect asks. */
export const JOIN_RETRY_MS = [2_000, 5_000, 10_000] as const
/** A hold is asked for again this long before it ends, and this soon after it failed. */
export const RENEW_MS = Math.round(LEASE_MS * 0.4)
export const HOLD_RETRY_MS = 3_000

/** Whether this page is in the owner's room; until it is, nothing says that prices arrive. */
export type Room = 'unknown' | 'joined' | 'out'

export interface RoomEvents {
  onUpdate(update: Update): void
  /** `again`: back after the connection was lost, so what was pushed meanwhile went to nobody. */
  onRoom(room: Room, again: boolean): void
}

/** The last thing asked of the room on a connection: the next one waits for its answer. */
const asked = new WeakMap<Socket, Promise<unknown>>()

/** One request about the room, after the one before it; resolves false when it was not answered. */
function askRoom(socket: Socket, leave: boolean): Promise<boolean> {
  const before = asked.get(socket) ?? Promise.resolve()
  const mine = before.then(
    () =>
      new Promise<boolean>((resolve) => {
        if (socket.connected !== true) return resolve(false)
        const timer = setTimeout(() => resolve(false), JOIN_WAIT_MS)
        socket.emit(JOIN_EVENT, ...(leave ? [{ leave: true }] : []), (ack?: { ok?: unknown }) => {
          clearTimeout(timer)
          resolve(ack?.ok === true)
        })
      })
  )
  asked.set(socket, mine)
  return mine
}

/** The shape the page needs of a push; anything else is not taken. */
function asUpdate(data: unknown): Update | null {
  const update = data as Partial<Update> | null
  if (!update || typeof update !== 'object' || !Array.isArray(update.bars)) return null
  if (typeof update.id !== 'string' || typeof update.day !== 'string') return null
  return typeof update.now_ms === 'number' ? (update as Update) : null
}

/** Listen on `socket` while the page is open; returns the way to stop. */
export function holdRoom(socket: Socket, events: RoomEvents): () => void {
  let alive = true
  let joinedOnce = false
  let timer: ReturnType<typeof setTimeout> | undefined
  const join = async (attempt: number): Promise<void> => {
    const at = connectionCount(socket) ?? 0
    const ok = await askRoom(socket, false)
    // Another connection has come up meanwhile: it asked for itself.
    if (!alive || (connectionCount(socket) ?? 0) !== at) return
    if (ok) {
      events.onRoom('joined', joinedOnce)
      joinedOnce = true
      return
    }
    events.onRoom('out', false)
    const wait = JOIN_RETRY_MS[attempt]
    if (wait === undefined || socket.connected !== true) return
    timer = setTimeout(() => void join(attempt + 1), wait)
  }
  const onConnect = () => {
    clearTimeout(timer)
    void join(0)
  }
  const onDisconnect = () => {
    clearTimeout(timer)
    events.onRoom('out', false)
  }
  const onUpdate = (data: unknown) => {
    const update = asUpdate(data)
    if (update) events.onUpdate(update)
  }
  socket.on('connect', onConnect)
  socket.on('disconnect', onDisconnect)
  socket.on(EVENT_UPDATE, onUpdate)
  if (socket.connected === true) void join(0)
  return () => {
    alive = false
    clearTimeout(timer)
    socket.off('connect', onConnect)
    socket.off('disconnect', onDisconnect)
    socket.off(EVENT_UPDATE, onUpdate)
    void askRoom(socket, true)
  }
}

/** This page's name for its hold: another page, or another device, has its own. */
export function screenName(): string {
  const random = Array.from(crypto.getRandomValues(new Uint8Array(12)), (each) =>
    each.toString(16).padStart(2, '0')
  ).join('')
  return `page-${random}`
}

/** Keeps the service pushing one instrument to this page: asked for again before each hold ends. */
export class Holder {
  private readonly screen: string
  private readonly onAnswer: (answer: Hold) => void
  private readonly onProblem: (problem: FlowError | null) => void
  private wanted: string | null = null
  /** What the service was last asked for; undefined before the first request. */
  private sent: string | null | undefined
  private busy = false
  private timer: ReturnType<typeof setTimeout> | undefined

  constructor(
    screen: string,
    onAnswer: (answer: Hold) => void,
    onProblem: (problem: FlowError | null) => void
  ) {
    this.screen = screen
    this.onAnswer = onAnswer
    this.onProblem = onProblem
  }

  /** Hold this instrument from now on, in place of another; null lets go. */
  hold(id: string | null): void {
    if (id === this.wanted) return
    this.wanted = id
    clearTimeout(this.timer)
    if (id !== null || (this.sent !== undefined && this.sent !== null)) void this.ask()
  }

  private async ask(): Promise<void> {
    if (this.busy) return
    this.busy = true
    const id = this.wanted
    this.sent = id
    let wait = RENEW_MS
    try {
      const answer = await flowCall('watch', { screen: this.screen, id })
      if (id !== null && id === this.wanted) {
        this.onProblem(null)
        this.onAnswer(answer)
      }
    } catch (error) {
      wait = HOLD_RETRY_MS
      if (id !== null && id === this.wanted) this.onProblem(problemOf(error, 'watch'))
    }
    this.busy = false
    if (this.wanted !== id) void this.ask()
    else if (id !== null) this.timer = setTimeout(() => void this.ask(), wait)
  }
}
