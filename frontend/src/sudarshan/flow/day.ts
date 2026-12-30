// SUDARSHAN M4.19 (D17): one instrument's day as the page holds it: read once, then carried on by the
// pushes. Pure: every rule is a function of what is held and what came. A push names the last closed
// minute before its own (`prev`); when the page holds another one it lacks some, and reads them. What
// is older than what is held (by the server's clock) never replaces it, it only fills in minutes the
// page does not have.
import type { BarsAnswer, Hold, Minute, Update } from './types'

/** A server clock that went back further than this is a step of the clock, not an old message. */
export const CLOCK_STEP_MS = 10 * 60_000

export interface Day extends BarsAnswer {
  /** The server's clock less this phone's, in ms, when the newest message arrived. */
  offset: number
  /**
   * Minutes closed that the page never got: what is after this one (epoch seconds, 0 when it holds
   * no closed minute) is still to be read; null when nothing is lacking.
   */
  lacks: number | null
}

const older = (now: number, held: number) => now < held && held - now <= CLOCK_STEP_MS

/**
 * `mine` with the minutes of a message. A minute it calls closed is final, so it always stands; the
 * one it calls forming stands only when the message is not older than what is held.
 */
function joined(
  mine: readonly Minute[],
  message: { bars: readonly Minute[]; forming: number | null },
  old: boolean
): Minute[] {
  const by = new Map(mine.map((minute) => [minute[0], minute]))
  for (const minute of message.bars) {
    if (!old || minute[0] !== message.forming || !by.has(minute[0])) by.set(minute[0], minute)
  }
  return [...by.values()].sort((a, b) => a[0] - b[0])
}

/** The last minute that is closed; null when none is. */
export function lastClosed(day: Pick<Day, 'bars' | 'forming'>): number | null {
  for (let i = day.bars.length - 1; i >= 0; i--) {
    if (day.bars[i][0] !== day.forming) return day.bars[i][0]
  }
  return null
}

/** Where a read of this day goes on from: what it lacks, else its last closed minute. */
export function readFrom(held: Day | null): number | null {
  return held === null ? null : (held.lacks ?? lastClosed(held))
}

/** An answer of `bars`, read from after `after`, joined to what is held of the same day. */
export function withAnswer(
  held: Day | null,
  answer: BarsAnswer,
  phoneNow: number,
  after: number | null = null
): Day {
  const offset = answer.now_ms - phoneNow
  if (!held || held.id !== answer.id || held.day !== answer.day) {
    return { ...answer, offset, lacks: null }
  }
  const old = older(answer.now_ms, held.now_ms)
  const bars = joined(held.bars, answer, old)
  // A push that came while this was read may have shown a hole before the point it was read from.
  const lacks = held.lacks !== null && after !== null && after > held.lacks ? held.lacks : null
  return old ? { ...held, days: answer.days, bars, lacks } : { ...answer, offset, bars, lacks }
}

/** Whether a hold's answer carries the instrument as it is now. */
export function isUpdate(answer: Hold): answer is Hold & Update {
  return Array.isArray(answer.bars) && typeof answer.day === 'string' && 'prev' in answer
}

/**
 * A push (or the answer of a hold) joined to the day held. Null when it is not about that day: another
 * instrument, or another day (a page that follows today then reads the new one).
 */
export function withPush(held: Day, push: Update, phoneNow: number): Day | null {
  if (push.id !== held.id || push.day !== held.day) return null
  const old = older(push.now_ms, held.now_ms)
  const bars = joined(held.bars, push, old)
  if (old) return { ...held, bars }
  const closed = lastClosed(held) ?? 0
  const { prev, bars: _pushed, ...now } = push
  return {
    ...held,
    ...now,
    offset: push.now_ms - phoneNow,
    bars,
    lacks: held.lacks ?? (prev !== null && closed < prev ? closed : null),
  }
}
