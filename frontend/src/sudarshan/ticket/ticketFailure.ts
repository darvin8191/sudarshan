/**
 * What the order ticket says when Place did not come back as placed (v0.23.0 review H1, L8).
 *
 * Anything that may have reached the broker reads "not confirmed", in a sentence that says what
 * to do next, never in the failure's own words ("timeout exceeded", "Network Error"). Only an
 * answer of the app's own that says no before anything was sent is a refusal, and keeps the
 * app's words, without an error code. Words only: nothing here sends anything.
 */
import axios from 'axios'
import { refusalToastId, type SandboxRequest, sandboxRefusal } from '@/sudarshan/books/sandboxToast'
import {
  type HeldOutcome,
  refusalReason,
  thrownOutcome,
  withoutCode,
} from '@/sudarshan/books/sendOutcome'
import { showToast } from '@/utils/toast'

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

/**
 * v0.25.0: what a refusal says when it came with no reason of the app's own: a gate in front of
 * the app said no (its status line, "Request failed with status code 403", is not a reason).
 */
export const TICKET_NOT_SENT = 'This order was not sent. Reload the page and try again.'

/**
 * v0.25.0: why a Place that threw was refused, without an error code: the app's own sentence, or
 * a route's own error (the chart's); '' when neither gave one. The catch showed the reason with
 * Upstox's code in front of it, and the transport's status line when there was no reason.
 */
export function ticketRefusalReason(error: unknown): string {
  if (axios.isAxiosError(error)) return withoutCode(refusalReason(error))
  return withoutCode(error instanceof Error ? error.message : '')
}

/**
 * v0.25.0: the ticket's toast for a Place that did not come back as placed, and the sentence it
 * hands its caller. A refusal says its reason (or TICKET_NOT_SENT). In Analyze mode the sandbox
 * says a refusal, and an answer it could not confirm, in a toast of its own as well
 * (`analyzer_update`, hooks/useSocket.ts), and the trader read the sentence twice: the ticket
 * writes a refusal as that toast does (`sandboxRefusal`, the contract in words under it) and
 * shares that toast's id, so each shows once, whichever comes first. A Place that got no answer
 * at all keeps a toast of its own: the sandbox's may be the answer it never got.
 */
export function sayTicketFailure(
  order: SandboxRequest,
  outcome: 'refused' | HeldOutcome,
  reason: unknown,
  sandbox: boolean
): string {
  const id = sandbox && outcome !== 'unanswered' ? refusalToastId(order) : null
  if (outcome !== 'refused') {
    const sentence = ticketHeldText(outcome, sandbox)
    if (id) showToast.error(sentence, 'orders', { id })
    else showToast.error(sentence, 'orders')
    return sentence
  }
  const sentence = withoutCode(reason) || TICKET_NOT_SENT
  if (!id) {
    showToast.error(sentence, 'orders')
    return sentence
  }
  const said = sandboxRefusal(order, { message: sentence })
  const options = said?.detail ? { id, description: said.detail } : { id }
  showToast.error(said?.text ?? sentence, 'orders', options)
  return sentence
}
