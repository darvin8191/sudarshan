// SUDARSHAN M9.20: the words of a screen's After entry tab. The server words the sample, the
// caution and the line under the title (`returns`); these are the page's own: the tab, the period
// chips, the switch, each horizon's card and each entry's line. Never "Real-time": these figures
// are worked out from the screener's own prices, never streamed.
import type { HorizonKey, MissedReason, ReturnsHorizon, ReturnsPeriod } from './types'

export const TAB_LABEL = 'After entry'
/** Shown until the answer brings the server's own words (the same sentences). */
export const TITLE = 'How entries moved after they entered'
export const CAUTION =
  "Not a backtest: this screen's own entries as they happened, measured from the price at its check, before charges and slippage. Past moves do not say what comes next."
/** What is not an entry (S5), said once under the caution. */
export const HELP = 'A match that waited for room in the list is not counted.'
export const EARLIER_SWITCH = 'Show earlier entries too'
export const ENTRIES_TITLE = 'Entries, newest first'

export const PERIODS: readonly ReturnsPeriod[] = [10, 30, 100]
export const periodWords = (days: ReturnsPeriod) => `${days} sessions`

/** Why a horizon was not measured, as a trader reads it. */
export const REASON_WORDS: Record<MissedReason, string> = {
  late: 'checked late',
  after_close: 'after the close',
  paused: 'while the screener was not watching',
  no_price: 'no price at the check',
  no_bars: 'prices not kept',
  next_day: "needs the next days' prices",
}
const REASONS = Object.keys(REASON_WORDS) as MissedReason[]

/** An entry's line names each horizon so: "+1 +0.52% · ... · Close +0.80%". */
export const ROW_LABEL: Record<HorizonKey, string> = {
  '1': '+1',
  '3': '+3',
  '5': '+5',
  '10': '+10',
  close: 'Close',
}
export const NOT_MEASURED = 'not measured'
/** A horizon of today's entry whose candle has not closed: it comes later, unlike one not measured. */
export const NOT_CLOSED = 'not yet'

/** 15 -> "15 min", 75 -> "1 h 15 min", 120 -> "2 h". */
export function minutesWords(minutes: number): string {
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  if (!hours) return `${rest} min`
  return rest ? `${hours} h ${rest} min` : `${hours} h`
}

/** "After 3 candles (45 min)", "To the day's close". */
export function horizonTitle(horizon: ReturnsHorizon): string {
  if (horizon.key === 'close') return "To the day's close"
  const n = Number(horizon.key)
  const candles = `After ${n} ${n === 1 ? 'candle' : 'candles'}`
  return horizon.minutes ? `${candles} (${minutesWords(horizon.minutes)})` : candles
}

/**
 * "Rose 12 · Fell 5 · Unchanged 1 (of 18)": of the entries measured at this horizon. "(of 18)"
 * is held together by a no-break space: "(of" ended a line at 320 px with Larger text (L6).
 */
export function countsLine(horizon: ReturnsHorizon): string {
  return `Rose ${horizon.rose} · Fell ${horizon.fell} · Unchanged ${horizon.flat} (of\u00a0${horizon.n})`
}

/** "Not measured: 2 (1 checked late, 1 after the close)", or null when every entry was. */
export function missedLine(horizon: ReturnsHorizon): string | null {
  const parts = REASONS.filter((reason) => horizon.missed[reason] > 0).map(
    (reason) => `${horizon.missed[reason]} ${REASON_WORDS[reason]}`
  )
  if (!parts.length) return null
  const total = REASONS.reduce((sum, reason) => sum + horizon.missed[reason], 0)
  return `Not measured: ${total} (${parts.join(', ')})`
}

/** Today's entries still waiting for this horizon's candle to close. */
export function pendingLine(horizon: ReturnsHorizon): string | null {
  return horizon.pending > 0 ? `Not closed yet: ${horizon.pending}` : null
}
