/**
 * The order of a board whose rows are ranked by a figure that moves with every tick (M11.11,
 * v0.26.0). Ranked again on each frame, a row moved from under the finger that was about to tap it.
 *
 * The order is taken once and kept, and every row's figures go on moving in their place. It is
 * taken again only at a quiet moment: no finger down, none in the last 2 seconds and no scroll,
 * and at most every 5 seconds (every second for the first 10, while the first figures come).
 * Another list or filter is ranked at once, since the trader asked for it. Between two rankings a
 * row that joins waits for the next one, and a row whose state has changed keeps its place and
 * says its new state.
 *
 * The watchlist goes further: its sort is a snapshot that only a tap takes again
 * (`useSortOrder.ts`). A board of what is happening now cannot wait for a tap.
 */
import { useEffect, useMemo, useRef } from 'react'

/** No re-ranking this soon after a finger, a wheel or a scroll. */
export const QUIET_MS = 2_000
export const RANK_EVERY_MS = 5_000
/** While the first figures come: the board opens before its rows have any. */
export const SETTLING_MS = 10_000
export const SETTLE_EVERY_MS = 1_000

const NEVER = Number.NEGATIVE_INFINITY

/** Whether a finger is on the screen, and when it, a wheel or a scroll was last seen. */
function useTouch(): { readonly current: { down: boolean; at: number } } {
  const touch = useRef({ down: false, at: NEVER })
  useEffect(() => {
    const seen = () => {
      touch.current.at = Date.now()
    }
    const fingers = (event: TouchEvent) => {
      touch.current = { down: event.touches.length > 0, at: Date.now() }
    }
    const pressed = () => {
      touch.current = { down: true, at: Date.now() }
    }
    const released = () => {
      touch.current = { down: false, at: Date.now() }
    }
    const quietly = { capture: true, passive: true } as const
    const events: Array<[string, EventListener]> = [
      ['touchstart', fingers as EventListener],
      ['touchend', fingers as EventListener],
      ['touchcancel', fingers as EventListener],
      ['mousedown', pressed],
      ['mouseup', released],
      ['wheel', seen],
      ['scroll', seen],
      ['keydown', seen],
    ]
    for (const [name, listener] of events) window.addEventListener(name, listener, quietly)
    return () => {
      for (const [name, listener] of events) window.removeEventListener(name, listener, quietly)
    }
  }, [])
  return touch
}

export function useSteadyOrder<Row extends { key: string }>({
  rows,
  rank,
  scope,
  now,
}: {
  rows: readonly Row[]
  /** The rows to show, in order, by their figures now. */
  rank: (rows: readonly Row[]) => Row[]
  /** The list and the filter: another one is ranked at once. */
  scope: string
  /** The screen's clock, which moves every second. */
  now: number
}): Row[] {
  const touch = useTouch()
  const held = useRef<{ scope: string; keys: string[]; at: number; since: number } | null>(null)
  const before = held.current
  const every =
    before !== null && now - before.since < SETTLING_MS ? SETTLE_EVERY_MS : RANK_EVERY_MS
  const quiet = !touch.current.down && now - touch.current.at >= QUIET_MS
  const other = before === null || before.scope !== scope || before.keys.length === 0
  if (other || (quiet && now - before.at >= every))
    held.current = {
      scope,
      keys: rank(rows).map((row) => row.key),
      at: now,
      since: before === null || before.scope !== scope ? now : before.since,
    }
  const keys = held.current?.keys as string[]
  return useMemo(() => {
    const byKey = new Map(rows.map((row) => [row.key, row]))
    return keys.flatMap((key) => byKey.get(key) ?? [])
  }, [rows, keys])
}
