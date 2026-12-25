/**
 * Whose change a screen shows while the market is shut, in the words beside its feed line
 * (v0.26.0): "Market closed · change on Thu 17 Dec". While the market is open the change is the
 * day's own and needs no name.
 */
import { dayWords } from '@/sudarshan/dashboard/marketPhase'

const LAST = 'change in the last session'

/** One session's name, or null where its day is not known (`before:` a day, or nothing at all). */
const named = (session: string | null) =>
  session === null || session.startsWith('before:') ? null : `change on ${dayWords(session)}`

/** One tile's change: its index, the session it is the change of (`sessionBase.ts`), and whether its exchange trades. */
export interface TileChange {
  label: string
  session: string | null
  open: boolean | null
}

/**
 * The index tiles' words. In the pre-open the tiles that have moved show that morning's change,
 * which the line already says; one that has not (INDIA VIX has no pre-open value) is named with
 * the day of the change it still shows. Null when there is nothing to name.
 */
export function changeWords(
  tiles: readonly TileChange[],
  today: string,
  preOpen: boolean
): string | null {
  const shut = tiles.filter((tile) => tile.open !== true)
  const older = preOpen ? shut.filter((tile) => tile.session !== today) : shut
  if (older.length === 0) return null
  const days = new Set(older.map((tile) => tile.session))
  const when = (days.size === 1 ? named(older[0].session) : null) ?? LAST
  return older.length === tiles.length
    ? when
    : `${older.map((tile) => tile.label).join(', ')}: ${when}`
}

/**
 * A list's words: only when every change in it is one known session's. In the pre-open, and where
 * one exchange had a session and another did not, the rows' changes are of different days, and no
 * one day names them.
 */
export function listChangeWords(sessions: ReadonlyArray<string | null>): string | null {
  const days = new Set(sessions)
  return days.size === 1 ? named(sessions[0]) : null
}
