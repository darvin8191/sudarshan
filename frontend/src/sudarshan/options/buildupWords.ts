/**
 * The sentences of the build-up board (M11.11, N6.4), free of React. Each says what the board
 * measures from, or why it measures nothing, and what happens next. Never an instruction, never a
 * forecast.
 */
import type { RecordState } from './useBuildupBoard'

const DAY = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'UTC',
  weekday: 'short',
  day: 'numeric',
  month: 'short',
})
const WEEKDAY = new Intl.DateTimeFormat('en-IN', { timeZone: 'UTC', weekday: 'long' })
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
export const NEW_TODAY = 'new today: no figure from yesterday'
export const TODAY_SO_FAR = 'It describes today so far; it does not say what comes next.'

/** The line under the board's title: what OI change is measured from, or why there is none. */
export function recordWords(record: RecordState): string {
  switch (record.kind) {
    case 'reading':
      return "Reading yesterday's open interest."
    case 'ok': {
      const at = record.at === null ? '' : `, ${IST_MINUTE.format(record.at)}`
      return `OI change is since the last session's record (${sessionDay(record.session)}${at}). ${STEPS}`
    }
    case 'off':
      return `Yesterday's open interest was not recorded, ${PRICES_ONLY} SUDARSHAN's daily record does not keep stock futures yet.`
    case 'missed': {
      const whose =
        record.expected === null
          ? "The last session's"
          : `${WEEKDAY.format(dayOf(record.expected))}'s`
      return `${whose} record is missing (the server was not running at 15:50), ${PRICES_ONLY} OI change returns after the next recorded close.`
    }
    case 'failed':
      return `Yesterday's open interest could not be read just now, ${PRICES_ONLY} It is read again when you open the board.`
  }
}
