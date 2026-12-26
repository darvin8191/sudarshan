/**
 * How the /trading chart's own buttons reach the server (M6.9, D22, v0.28.0).
 *
 * The chart's trade feed (openalgo-charts) sends every order as an outside platform does, by API
 * key. The owner pressing on his own screen is not one, and three things came of it:
 *
 * - In Semi-Auto the × on an order's line and a line dragged to a new price were refused in Live
 *   ("not allowed in Semi-Auto mode"), while the same tap on the Orders page goes at once. They go
 *   by the Orders page's own routes here, with his login.
 * - An order kept for approval came back as "placeorder returned no orderid", in red. It is said as
 *   waiting (`OrderWaits`).
 * - The chart looked at the server's mode at most every few seconds, and in Live only when it had
 *   looked lately. So each request names the mode on the chart, and the server refuses it in words
 *   when the pipe is the other one (`sudarshan/books/expected_mode.py`). All three of the feed's
 *   requests that place, change or cancel an order pass here, so its own look is switched off
 *   (`verifyMode`): it came first, in a program's words, and the chart stayed in the old mode.
 * - An order whose answer never came read "Check the connection, then try again", or "request
 *   failed", and a second press placed a second order. It says that it may have gone, as the
 *   ticket does.
 *
 * What is sent is otherwise the feed's own body, field for field. Anything else the feed asks (the
 * books) goes as it always did.
 */
import axios from 'axios'
import { webClient } from '@/api/client'
import { SEND_TIMEOUT_MS } from '@/api/trading'
import type { AppMode } from '@/stores/themeStore'
import { TICKET_NOT_SENT, ticketHeldText } from '@/sudarshan/ticket/ticketFailure'
import { OrderWaits, waitKindOf } from './approvalWords'
import { inThisMode, modeChanged, named } from './namedMode'
import {
  answerBody,
  answeredHeld,
  asThrown,
  heldText,
  refusalReason,
  thrownOutcome,
  waitsForApproval,
} from './sendOutcome'

const PLACE = '/api/v1/placeorder'
/** The feed's own route -> the Orders page's, and what a missing answer is called. */
const OWN = {
  '/api/v1/cancelorder': { path: '/cancel_order', kind: 'cancel' },
  '/api/v1/modifyorder': { path: '/modify_order', kind: 'modify' },
} as const

const answered = (status: number, body: unknown): Response =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })

/** One request of the feed's by a session route; its answer as the feed reads one. */
async function byLogin(
  { path, kind }: (typeof OWN)[keyof typeof OWN],
  body: Record<string, unknown>
): Promise<Response> {
  try {
    const answer = await inThisMode(() => webClient.post(path, body, { timeout: SEND_TIMEOUT_MS }))
    return answered(answer.status, answer.data)
  } catch (error) {
    const outcome = thrownOutcome(error)
    // No answer, or one that is not the app's own: it may have gone, and is never called failed.
    if (outcome !== 'refused') throw new Error(heldText(kind, outcome, answerBody(error)))
    if (axios.isAxiosError(error) && error.response) {
      return answered(error.response.status, error.response.data)
    }
    throw error
  }
}

/**
 * One new order, its answer read as the ticket reads its own (`thrownOutcome`). One that may have
 * gone, or that was refused because the app is in the other mode, is thrown as the ticket's request
 * throws it, with the sentence for the trader as its message; any other refusal is the feed's to say.
 */
async function place(
  input: string,
  init: RequestInit,
  priceType: string,
  sandbox: boolean
): Promise<Response> {
  try {
    const { data, response } = await inThisMode(async () => {
      const signal = AbortSignal.timeout(SEND_TIMEOUT_MS)
      const response = await fetch(input, { ...init, signal }).catch(() => {
        throw asThrown('')
      })
      const data: unknown = await response
        .clone()
        .json()
        .catch(() => null)
      if (!response.ok) throw asThrown('', { status: response.status, data })
      return { data, response }
    })
    if (waitsForApproval(data)) throw new OrderWaits(waitKindOf(data, priceType))
    const held = answeredHeld(data)
    if (held) throw asThrown('', held === 'unanswered' ? undefined : { status: 502, data })
    return response
  } catch (error) {
    if (!axios.isAxiosError(error)) throw error
    const outcome = thrownOutcome(error)
    const why = refusalReason(error)
    if (outcome !== 'refused') error.message = ticketHeldText(outcome, sandbox)
    else if (why === null || modeChanged(error)) error.message = why ?? TICKET_NOT_SENT
    else return answered(error.response?.status ?? 400, error.response?.data)
    throw error
  }
}

/** Whether an error came from here in the trader's words, and is handed on whole. */
export function inWords(error: unknown): boolean {
  return error instanceof OrderWaits || axios.isAxiosError(error)
}

/** How the chart's trade feed is built: it sends through here, and never looks at the mode itself. */
export function chartOrders(mode: () => AppMode): { fetchImpl: typeof fetch; verifyMode: 'off' } {
  return { fetchImpl: chartFetch(mode), verifyMode: 'off' }
}

/** The feed's `fetchImpl`: `mode` is the chart's, asked as each request goes. */
export function chartFetch(mode: () => AppMode): typeof fetch {
  return async (input, init) => {
    const route = String(input)
    if (route !== PLACE && !(route in OWN)) return fetch(input, init)
    const { apikey, strategy, ...order } = JSON.parse(String(init?.body ?? '{}'))
    const sandbox = mode() === 'analyzer'
    const asked = named(order, sandbox ? 'analyze' : 'live')
    if (route !== PLACE) return byLogin(OWN[route as keyof typeof OWN], asked)
    const body = JSON.stringify({ apikey, strategy, ...asked })
    return place(route, { ...init, body }, String(order.pricetype), sandbox)
  }
}
