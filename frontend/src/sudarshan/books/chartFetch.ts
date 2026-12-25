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
 * - The chart looks at the server's mode at most every few seconds, and in Live only when it has
 *   looked lately. So each request names the mode on the chart, and the server refuses it in words
 *   when the pipe is the other one (`sudarshan/books/expected_mode.py`).
 *
 * What is sent is otherwise the feed's own body, field for field. Anything else the feed asks (the
 * books, the mode) goes as it always did.
 */
import axios from 'axios'
import { webClient } from '@/api/client'
import { SEND_TIMEOUT_MS } from '@/api/trading'
import type { AppMode } from '@/stores/themeStore'
import { OrderWaits } from './approvalWords'
import { inThisMode, named, takeServerMode } from './namedMode'
import { answerBody, heldText, thrownOutcome, waitsForApproval } from './sendOutcome'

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

/** The feed's `fetchImpl`: `mode` is the chart's, asked as each request goes. */
export function chartFetch(mode: () => AppMode): typeof fetch {
  return async (input, init) => {
    const route = String(input)
    if (route !== PLACE && !(route in OWN)) return fetch(input, init)
    const { apikey, strategy, ...order } = JSON.parse(String(init?.body ?? '{}'))
    const asked = named(order, mode() === 'analyzer' ? 'analyze' : 'live')
    if (route !== PLACE) return byLogin(OWN[route as keyof typeof OWN], asked)
    const response = await fetch(input, {
      ...init,
      body: JSON.stringify({ apikey, strategy, ...asked }),
    })
    const body: unknown = await response
      .clone()
      .json()
      .catch(() => null)
    if (waitsForApproval(body)) throw new OrderWaits()
    takeServerMode(body)
    return response
  }
}
