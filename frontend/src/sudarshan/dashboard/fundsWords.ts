/**
 * M3.1 (v0.29.0): why the funds and the P&L are not there, for the card that stands in their place.
 * It said "Failed to fetch margin data", or whatever the server's own fault read like. The server's
 * text is never shown: it can be a program's. What the trader needs is who did not answer, when to
 * try again, and where what he holds can be seen meanwhile.
 */
import { NO_ANSWER, NOT_ANSWERING, TOO_MANY } from '../plainWords'

/** OpenAlgo answered; the account behind it did not give the figures. */
export const NOT_FROM_UPSTOX =
  'Upstox did not give your funds just now. Try again in a minute. What you hold is under Positions, and in the Upstox app.'
export const NOT_FROM_SANDBOX =
  'The Sandbox funds could not be read just now. Try again in a minute. What you hold there is under Positions.'

/** For an answer that says it failed, by its status and the mode the page is in. */
export function fundsNotGiven(status: number, analyzer: boolean): string {
  if (status === 429) return TOO_MANY
  return analyzer ? NOT_FROM_SANDBOX : NOT_FROM_UPSTOX
}

/** For no answer at all, or one the web server gave in OpenAlgo's place: a page, not figures. */
export const fundsNoAnswer = (error: unknown): string =>
  error instanceof SyntaxError ? NOT_ANSWERING : NO_ANSWER
