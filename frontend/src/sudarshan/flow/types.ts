// SUDARSHAN M4.19 (D17): order flow's names, shapes and sentences as the page reads them. The names,
// the limits, the ops and the sentences are the service's own (`contract.json`, written from
// `sudarshan/flow/contract.py` and held to it by a test); the shapes are README section 6's.
import contract from './contract.json'

export const API_PREFIX = contract.api
export const EVENT_UPDATE = contract.event
export const JOIN_EVENT = contract.join
export const MAX_ADDED = contract.maxAdded
export const KEEP_DAYS = contract.keepDays
export const LEASE_MS = contract.leaseS * 1000
export const NEAR: readonly string[] = contract.near
export const ERROR_STATUS: Readonly<Record<string, number>> = contract.errorStatus
export const WORDS = contract.words

export type Cls = 'read' | 'write' | 'watch'
export type OpName = keyof typeof contract.ops
export interface OpSpec {
  method: 'GET' | 'PUT' | 'POST'
  route: string
  cls: Cls
}
export const OPS = contract.ops as Record<OpName, OpSpec>

export type ErrorCode = keyof typeof contract.errorStatus

/** What an instrument is doing now (`contract.STATES`). */
export type FlowState =
  | 'counting'
  | 'waiting'
  | 'no_feed'
  | 'before'
  | 'closed'
  | 'expired'
  | 'unknown'
  | 'refused'

export interface Session {
  start_ms: number
  end_ms: number
}

/** The state now, by the server's clock, with today's session or the next one's start. */
export interface Standing {
  now_ms: number
  state: FlowState
  session: Session | null
  next_ms: number | null
}

export interface Instrument {
  id: string
  /** Null while today's list of instruments has none for a near future. */
  symbol: string | null
  exchange: string
  kind: string | null
  name: string | null
  expiry: string | null
  lot: number | null
  tick: number | null
}

export interface ListItem extends Instrument, Standing {
  /** A near future, always there. */
  fixed: boolean
}

export interface FlowList {
  version: number
  max: number
  items: ListItem[]
}

/** One price row of a minute: the row's number, sold at the bid, bought at the ask. */
export type Cell = readonly [row: number, sold: number, bought: number]

/** A minute: its start (epoch seconds), open, high, low, close, not judged, its rows from the lowest. */
export type Minute = readonly [
  start: number,
  open: number,
  high: number,
  low: number,
  close: number,
  unjudged: number,
  cells: readonly Cell[],
]

export interface Gap {
  from_ms: number
  to_ms: number
  volume: number
  why: 'restart' | 'feed' | 'let_go'
}

/** The day's figures that are in no minute, and the last price with its time. */
export interface Figures {
  /** A row's height in rupees; null until the first judged price. */
  row: number | null
  since_ms: number | null
  before: number | null
  after: number | null
  volume: number | null
  last: number | null
  at_ms: number | null
  gaps: Gap[]
  /** The start of the minute that is forming, epoch seconds. */
  forming: number | null
}

export interface BarsAnswer extends Standing, Figures {
  id: string
  day: string
  today: string
  /** The days kept for this instrument, the newest first. */
  days: string[]
  instrument: Instrument
  bars: Minute[]
}

/** A push, and the answer of `watch` for an instrument that is counted: the minutes since `prev`. */
export interface Update extends Standing, Figures {
  id: string
  day: string
  /** The last closed minute before this update's own; null when there is none. */
  prev: number | null
  bars: Minute[]
}

export interface Hold extends Partial<Update> {
  lease_s: number
}
