/**
 * What the order ticket says when Place did not come back as placed (v0.23.0 review H1, L8).
 *
 * Anything that may have reached the broker reads "not confirmed", in a sentence that says what
 * to do next, never in the failure's own words ("timeout exceeded", "Network Error"). Only an
 * answer of the app's own that says no before anything was sent is a refusal, and keeps the
 * app's words. Words only: nothing here sends anything.
 */
import { type HeldOutcome, thrownOutcome } from '@/sudarshan/books/sendOutcome'

/** How a Place that threw stands: refused before anything was sent, or possibly at the broker. */
export function ticketFailure(error: unknown): 'refused' | HeldOutcome {
  return thrownOutcome(error)
}

const where = (sandbox: boolean): string => (sandbox ? 'the sandbox' : 'Upstox')

/** The toast for a Place that may have gone through all the same. */
export function ticketHeldText(outcome: HeldOutcome, sandbox: boolean): string {
  return outcome === 'unanswered'
    ? `No answer came for this order: it may still have reached ${where(sandbox)}. Check Orders before placing it again.`
    : `This order is not confirmed: it may have reached ${where(sandbox)}. Check Orders before placing it again.`
}
