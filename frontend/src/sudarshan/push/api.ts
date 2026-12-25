// SUDARSHAN M10.6 (D13): the page's requests, through OpenAlgo's bridge
// (blueprints/sudarshan_push.py). The owner reads sentences only: the service's own when the answer
// brings one, else the sentence for how the request ended; never a status code or a server's page.
import axios from 'axios'
import { webClient } from '@/api/client'
import { type Answer, API_PREFIX, type OpName, type PushOps } from './types'

const ROUTES: Record<OpName, { method: 'get' | 'put' | 'post'; path: string; waitMs: number }> = {
  state: { method: 'get', path: '/state', waitMs: 12_000 },
  settings_set: { method: 'put', path: '/settings', waitMs: 15_000 },
  device_put: { method: 'post', path: '/devices', waitMs: 15_000 },
  device_remove: { method: 'post', path: '/devices/remove', waitMs: 15_000 },
  // A test waits for the notification service's own answer.
  test: { method: 'post', path: '/test', waitMs: 32_000 },
}

export const API_WORDS = {
  signedOut: 'Your sign-in has ended. Log in again, then open this page.',
  notOwner: 'Only the account owner can use phone notifications.',
  tooMany: 'Too many requests in a minute. Wait a little, then try again.',
  notReady: "This server's release does not have phone notifications yet.",
  noAnswer: "No answer came. Check this phone's internet connection, then try again.",
  notConfirmed:
    'No answer came back, so it is not known whether that was done. Reload the page to see how it is now.',
  failed: 'That did not work. Try again in a minute.',
} as const

export class PhoneError extends Error {
  readonly code: string
  constructor(code: string, message: string) {
    super(message)
    this.name = 'PhoneError'
    this.code = code
  }
}

/** A plain sentence of the server's, or null: nothing else from an answer is ever shown. */
function sentence(value: unknown): string | null {
  const said = typeof value === 'string' ? value.trim() : ''
  return said.length > 0 && said.length <= 300 && /[.!]$/.test(said) && !/[<>{}]/.test(said)
    ? said
    : null
}

function fromBody(body: unknown): PhoneError | null {
  const error = (body as { status?: unknown; error?: { code?: unknown; message?: unknown } }) ?? {}
  if (error.status !== 'error' || !error.error) return null
  const { code, message } = error.error
  return new PhoneError(
    typeof code === 'string' ? code : 'failed',
    sentence(message) ?? API_WORDS.failed
  )
}

function fromFailure(cause: unknown, writes: boolean): PhoneError {
  if (cause instanceof PhoneError) return cause
  if (!axios.isAxiosError(cause) || !cause.response) {
    const asked = axios.isAxiosError(cause) && writes
    return asked
      ? new PhoneError('not_confirmed', API_WORDS.notConfirmed)
      : new PhoneError('no_answer', API_WORDS.noAnswer)
  }
  const { status, data } = cause.response
  const said = fromBody(data)
  if (said) return said
  // An ended session's write is refused by the page protection, not by the bridge.
  if (status === 401 || /csrf/i.test(typeof data === 'string' ? data : '')) {
    return new PhoneError('unauthorized', API_WORDS.signedOut)
  }
  if (status === 403) return new PhoneError('forbidden', API_WORDS.notOwner)
  if (status === 429) return new PhoneError('rate_limited', API_WORDS.tooMany)
  if (status === 404) return new PhoneError('not_ready', API_WORDS.notReady)
  return writes
    ? new PhoneError('not_confirmed', API_WORDS.notConfirmed)
    : new PhoneError('failed', API_WORDS.failed)
}

/** One op at the bridge. Throws a `PhoneError` whose message is the owner's sentence. */
export async function pushCall<N extends OpName>(
  name: N,
  args?: PushOps[N]['args'],
  signal?: AbortSignal
): Promise<Answer<PushOps[N]['data']>> {
  const route = ROUTES[name]
  let body: unknown
  try {
    const answer = await webClient.request({
      url: `${API_PREFIX}${route.path}`,
      method: route.method,
      data: route.method === 'get' ? undefined : args,
      timeout: route.waitMs,
      signal,
    })
    body = answer.data
  } catch (cause) {
    throw fromFailure(cause, route.method !== 'get')
  }
  const answer = body as { status?: unknown; enabled?: unknown; data?: unknown; message?: unknown }
  if (answer && answer.status === 'success') {
    if (answer.enabled === false) {
      return { enabled: false, message: sentence(answer.message) ?? API_WORDS.failed }
    }
    if (answer.data && typeof answer.data === 'object') {
      return { enabled: true, data: answer.data as PushOps[N]['data'] }
    }
  }
  // Not the bridge's answer: a login page behind an ended session reads as HTML.
  throw (
    fromBody(body) ??
    new PhoneError(
      'unauthorized',
      typeof body === 'string' ? API_WORDS.signedOut : API_WORDS.failed
    )
  )
}
