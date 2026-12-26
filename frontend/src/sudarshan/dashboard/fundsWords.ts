/**
 * M3.1 (v0.29.0): why the funds and the P&L are not there, for the card that stands in their place.
 * It said "Failed to fetch margin data", or whatever the server's own fault read like. The server's
 * text is never shown: it can be a program's. What the trader needs is who did not answer, when to
 * try again, and where what he holds can be seen meanwhile.
 */
import { NO_ANSWER, NOT_ANSWERING, TOO_MANY } from '../plainWords'
import { toNumber } from './format'
import type { DashboardFunds } from './PnlCard'

/** What the P&L card states whatever they are. */
const FIGURES = ['availablecash', 'm2mrealized', 'm2munrealized', 'utiliseddebits'] as const

/**
 * OpenAlgo answered; the account behind it did not give the figures. The bots, Flow and the
 * assistant say these two the same (sudarshan/common/funds_words.py).
 */
export const NOT_FROM_UPSTOX =
  'Your funds could not be read just now. Look in the Upstox app, or try again in a minute.'
export const FUNDS_CLOSED =
  "Upstox's funds service is closed from midnight to 5:30. Your funds show again after that."
export const NOT_FROM_SANDBOX =
  'The Sandbox funds could not be read just now. Try again in a minute. What you hold there is under Positions.'

/**
 * Why an answer holds no figures to show, or null where it holds them. From midnight to 5:30 it
 * holds zeros that are marked `service_closed`; and a figure that is missing would be drawn as 0.
 */
export function fundsUnread(
  answer: { status?: string; data?: Partial<DashboardFunds> | null },
  status: number,
  analyzer: boolean
): string | null {
  const funds = answer.status === 'success' ? answer.data : null
  if (funds?.service_closed) return FUNDS_CLOSED
  if (funds && FIGURES.every((name) => toNumber(funds[name]) !== null)) return null
  if (status === 429) return TOO_MANY
  return analyzer ? NOT_FROM_SANDBOX : NOT_FROM_UPSTOX
}

/** For no answer at all, or one the web server gave in OpenAlgo's place: a page, not figures. */
export const fundsNoAnswer = (error: unknown): string =>
  error instanceof SyntaxError ? NOT_ANSWERING : NO_ANSWER
