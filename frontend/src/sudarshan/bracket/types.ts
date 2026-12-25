/** What the server watch answers (blueprints/sudarshan_bracket.py, sudarshan/bracket/record.py). */
export type Side = 'long' | 'short'
export type Unit = 'points' | 'percent'
export type Book = 'live' | 'sandbox'

/** A trail as the owner typed it. */
export interface TrailAsked {
  gap_value: number
  gap_unit: Unit
  start_value: number
  start_unit: Unit
}

export interface LevelsAsked {
  stop: number | null
  target: number | null
  trail: TrailAsked | null
}

export interface WatchStatus {
  code: string
  /** The server is watching, now. Nothing else is said to be. */
  ok: boolean
  text: string
  /** What the owner should do meanwhile; empty when nothing is needed. */
  do: string
}

export interface Watch {
  id: number
  version: number
  book: Book
  exchange: string
  symbol: string
  product: string
  side: Side
  quantity: number
  tick: number
  /** The average the percents are counted from; `average_now` is what the books say now. */
  average: number
  average_now: number | null
  stop: number | null
  target: number | null
  trail: (TrailAsked & { gap: number; start: number }) | null
  /** The stop in force: the one set, or where the trail has moved it. */
  stop_now: number | null
  best: number | null
  trailing: boolean
  starts_at: number | null
  state: 'watching' | 'exiting' | 'ended'
  note: string | null
  ended: { code: string; text: string; at_ms: number } | null
  happened: { at_ms: number; text: string }[]
  /** Only on a watch that is open. */
  status?: WatchStatus
}

export interface WatchState {
  stage: string
  watches: Watch[]
  ended: Watch[]
  max: number
}

/** A position as the page names it. */
export interface WatchedPosition {
  exchange: string
  symbol: string
  product: string
}
