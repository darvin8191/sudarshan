// SUDARSHAN N12.5 (M16.6): the day's P&L levels as the owner types them. Pure: the four boxes
// to a request, and the words under each box.
import { paiseAmount } from './money'
import { parseRupees, riskText } from './sheetForm'
import type { DayLevels, DayLevelsSetReq, LevelName } from './types'

export interface LevelBoxes {
  loss: string
  profit: string
  share: string
  floor: string
}

export type LevelChange = Omit<DayLevelsSetReq, 'version'>

export const boxesOf = (levels: DayLevels): LevelBoxes => ({
  loss: riskText(levels.loss_paise),
  profit: riskText(levels.profit_paise),
  share: levels.giveback_pct === null ? '' : String(levels.giveback_pct),
  floor: riskText(levels.giveback_floor_paise),
})

export const WORDS = {
  amount: 'A level is a rupee amount of at least ₹1, such as 5,000. Correct it or clear it.',
  share: 'The share is a whole number from 1 to 99. Correct it or clear it.',
  both: 'Gave back needs both boxes: the share of the best, and the sum the best must pass first. Fill both, or clear both.',
  once: 'Each speaks once a day, on Telegram. Clear a box to switch that one off.',
  judged:
    "Judged on the journal's figure from your fills, before charges, Live trades only, and never on a price older than 60 seconds while the market is open.",
  notDelivered:
    'Reports are not being delivered to Telegram just now, so a level reached would not reach you until they are.',
} as const

/** The share as typed: a whole number 1 to 99, or empty. */
export function parseShare(text: string): { pct: number | null; valid: boolean } {
  const cleaned = text.replace(/[%\s]/g, '')
  if (cleaned === '') return { pct: null, valid: true }
  if (!/^\d{1,2}$/.test(cleaned) || Number(cleaned) < 1) return { pct: null, valid: false }
  return { pct: Number(cleaned), valid: true }
}

const rupees = (text: string) => {
  const parsed = parseRupees(text)
  return parsed.valid && parsed.paise !== null && parsed.paise < 100
    ? { paise: null, valid: false }
    : parsed
}

/**
 * What the boxes ask for: the change to send (only what differs from `levels`), or the sentence
 * that says what to correct, under the box it belongs to.
 */
export function readBoxes(
  boxes: LevelBoxes,
  levels: DayLevels
): { change: LevelChange; problems: Partial<Record<keyof LevelBoxes, string>> } {
  const loss = rupees(boxes.loss)
  const profit = rupees(boxes.profit)
  const floor = rupees(boxes.floor)
  const share = parseShare(boxes.share)
  const problems: Partial<Record<keyof LevelBoxes, string>> = {}
  if (!loss.valid) problems.loss = WORDS.amount
  if (!profit.valid) problems.profit = WORDS.amount
  if (!share.valid) problems.share = WORDS.share
  if (!floor.valid) problems.floor = WORDS.amount
  if (share.valid && floor.valid && (share.pct === null) !== (floor.paise === null)) {
    problems[share.pct === null ? 'share' : 'floor'] = WORDS.both
  }
  const change: LevelChange = {}
  if (loss.paise !== levels.loss_paise) change.loss_paise = loss.paise
  if (profit.paise !== levels.profit_paise) change.profit_paise = profit.paise
  if (share.pct !== levels.giveback_pct) change.giveback_pct = share.pct
  if (floor.paise !== levels.giveback_floor_paise) change.giveback_floor_paise = floor.paise
  return { change, problems }
}

/** What a level will say when it is reached, from what is in its box now. */
export function sayWords(name: LevelName, boxes: LevelBoxes): string | null {
  if (name === 'giveback') {
    const share = parseShare(boxes.share)
    const floor = rupees(boxes.floor)
    if (!share.valid || !floor.valid || share.pct === null || floor.paise === null) return null
    return `Will say: "Today's P&L gave back ${share.pct}% of its best", once the best has passed ${paiseAmount(floor.paise)}.`
  }
  const parsed = rupees(name === 'loss' ? boxes.loss : boxes.profit)
  if (!parsed.valid || parsed.paise === null) return null
  const sign = name === 'loss' ? '−' : '+'
  return `Will say: "Today's P&L reached ${sign}${paiseAmount(parsed.paise)} (your ${name} level)", with the time and the figure then.`
}

const NAMES: Record<LevelName, string> = {
  loss: 'loss level',
  profit: 'profit level',
  giveback: 'gave-back level',
}

/** "The loss level has spoken today. ..." for each level that has, or null. */
export function spokenWords(spoken: LevelName[]): string | null {
  if (!spoken.length) return null
  const names = spoken.map((name) => NAMES[name])
  const list =
    names.length === 1 ? names[0] : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`
  const [verb, it] = names.length === 1 ? ['has', 'It speaks'] : ['have', 'Each speaks']
  return `The ${list} ${verb} spoken today. ${it} again today only if you move it further out.`
}
