/**
 * The sentences of the build-up board (M11.11, N6.4), free of React. Each says what the board
 * measures from, or why it measures nothing, and what happens next. Never an instruction, never a
 * forecast. A session is called "yesterday" only when it was the calendar day before today;
 * otherwise it is named ("Fri 4 Dec"), and a session that is not known is "the last session".
 */
import type { RecordState } from './useBuildupBoard'

const DAY = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'UTC',
  weekday: 'short',
  day: 'numeric',
  month: 'short',
})
const MONTH = new Intl.DateTimeFormat('en-IN', { timeZone: 'UTC', month: 'short' })
const IST_MINUTE = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

/** A recorded session (YYYYMMDD) as a date, at noon so no time zone moves it. */
const dayOf = (session: number) =>
  Date.UTC(Math.floor(session / 10_000), (Math.floor(session / 100) % 100) - 1, session % 100, 12)

/** "Fri 4 Dec" (no comma, whatever the browser's own format puts there). */
export function sessionDay(session: number): string {
  return DAY.format(dayOf(session)).replaceAll(',', '')
}

/** "RELIANCE Dec FUT": a future as the board names it. */
export function futureName(underlying: string, expiry: string): string {
  return `${underlying} ${MONTH.format(Date.parse(`${expiry}T12:00:00Z`))} FUT`
}

export const STEPS = 'Upstox sends OI in steps, not with every trade.'
export const PRICES_ONLY = 'so the board shows prices and open interest only.'
/** When SUDARSHAN keeps the figure from: the record's first close after it is turned on. */
export const KEPT_FROM =
  'SUDARSHAN keeps it from the first close after the daily record is turned on.'
export const TODAY_SO_FAR = 'It describes today so far; it does not say what comes next.'

/** "Yesterday's", "Fri 4 Dec's", or "The last session's" when the session is not known. */
function whose(session: number | null, yesterday: boolean): string {
  if (session === null) return "The last session's"
  return yesterday ? "Yesterday's" : `${sessionDay(session)}'s`
}

/**
 * The line under the board's title: what OI change is measured from, or why there is none. In a
 * few words when all is well ("OI change since Fri 4 Dec, 15:50"), since the list is what the board
 * is for; that Upstox sends OI in steps is said with what the states mean (v0.26.0).
 */
export function recordWords(record: RecordState): string {
  switch (record.kind) {
    case 'reading':
      return "Reading the last session's open interest."
    case 'ok': {
      const at = record.at === null ? '' : `, ${IST_MINUTE.format(record.at)}`
      return `OI change since ${sessionDay(record.session)}${at}`
    }
    case 'off':
      return `${whose(record.expected, record.yesterday)} open interest was not recorded, ${PRICES_ONLY} ${KEPT_FROM}`
    case 'missed':
      // Named, never explained: the record cannot tell a stopped server from a switch turned off.
      return `${whose(record.expected, record.yesterday)} record is missing, ${PRICES_ONLY} OI change returns after the next recorded close.`
    case 'failed':
      return `The last session's open interest could not be read just now, ${PRICES_ONLY} It is read again when you open the board.`
  }
}

/** After an expiry day's close: why the futures that moved on have no figure (server L5). */
export function rolledWords(count: number): string {
  const which = count === 1 ? '1 future has' : `${count} futures have`
  return `${which} moved to the next contract after today's expiry. The record has no figure for a new contract until the next close, so no OI change shows for ${count === 1 ? 'it' : 'them'} till then.`
}

/** Every row a dash (market closed, nothing from the feed yet): nothing is counted (M5). */
export const NOTHING_YET =
  'No price or open interest has come yet, so nothing is counted. They come with the next session.'

/** Beside a future the record in use has no figure for: which record, never a guessed reason. */
export function noFigureWords(record: RecordState): string | null {
  if (record.kind !== 'ok') return null
  return `no figure from ${record.yesterday ? 'yesterday' : sessionDay(record.session)}`
}
