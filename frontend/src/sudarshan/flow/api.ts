// SUDARSHAN M4.19 (D17): order flow through OpenAlgo's bridge (blueprints/sudarshan_flow.py). One
// function carries every op, by the contract's own table. The page reads the envelope's code, never
// the HTTP status: a success, order flow switched off (a success that says so), or an error whose
// sentence is the contract's. Text from an answer is shown only when it is one of those sentences;
// anything else becomes the sentence of its code, so no code or exception ever reaches the screen.
import axios from 'axios'
import { webClient } from '@/api/client'
import {
  API_PREFIX,
  type BarsAnswer,
  type Cls,
  ERROR_STATUS,
  type ErrorCode,
  type FlowList,
  type Hold,
  OPS,
  type OpName,
  WORDS,
} from './types'

interface Ops {
  instruments_get: { req: undefined; res: FlowList }
  instruments_set: {
    req: { version: number; items: Array<{ symbol: string; exchange: string }> }
    res: FlowList
  }
  bars: { req: { id: string; day?: string; after?: number }; res: BarsAnswer }
  watch: { req: { screen: string; id: string | null }; res: Hold }
}

/** The page's own sentences, for what happens before any answer arrives. */
export const PAGE_WORDS = {
  unanswered: "No answer came from OpenAlgo. Check the phone's connection, then try again.",
  unsent: 'The request could not be sent. Reload the page, then try again.',
} as const

/** The contract's codes, and the page's own: nothing came back, nothing was sent, or it is off. */
export type FlowCode = ErrorCode | 'unanswered' | 'unsent' | 'off'

export class FlowError extends Error {
  readonly code: FlowCode
  constructor(code: FlowCode, message: string) {
    super(message)
    this.name = 'FlowError'
    this.code = code
  }
}

const SENTENCES = new Set<string>(Object.values(WORDS))

/** The sentence of each code, when the answer brought none of the contract's. */
const CODE_WORDS: Record<ErrorCode, string> = {
  bad_request: WORDS.bad_request,
  unauthorized: WORDS.unauthorized,
  forbidden: WORDS.forbidden,
  not_found: WORDS.failed,
  version_conflict: WORDS.version_conflict,
  refused: WORDS.failed,
  rate_limited: WORDS.rate_limited,
  unavailable: WORDS.not_answering,
  not_confirmed: WORDS.not_confirmed,
}

/** Waits with room for the bridge's own (5 s for a read, 6 s for the list) and the trip. */
const WAIT_MS: Record<Cls, number> = { read: 12_000, write: 15_000, watch: 8_000 }

function said(code: ErrorCode, message?: unknown): FlowError {
  const own = typeof message === 'string' && SENTENCES.has(message.trim())
  return new FlowError(code, own ? message.trim() : CODE_WORDS[code])
}

function codeOfStatus(status: number): ErrorCode | undefined {
  return (Object.keys(ERROR_STATUS) as ErrorCode[]).find((code) => ERROR_STATUS[code] === status)
}

/** The envelope's error; null when a body is not the envelope's. */
function coded(body: unknown, status: number): FlowError | null {
  const error = (body as { status?: unknown; error?: { code?: unknown; message?: unknown } })?.error
  if (!error || typeof error !== 'object') return null
  const known = typeof error.code === 'string' && error.code in ERROR_STATUS
  return said(
    known ? (error.code as ErrorCode) : (codeOfStatus(status) ?? 'unavailable'),
    error.message
  )
}

/** What a request threw, in the owner's words. */
export function problemOf(error: unknown, cls: Cls = 'read'): FlowError {
  if (error instanceof FlowError) return error
  if (!axios.isAxiosError(error)) return new FlowError('unsent', PAGE_WORDS.unsent)
  if (!error.response) {
    // Nothing came back. A list that was sent may still have been saved.
    return cls === 'write'
      ? said('not_confirmed')
      : new FlowError('unanswered', PAGE_WORDS.unanswered)
  }
  const { status, data } = error.response
  const own = coded(data, status)
  if (own) return own
  // An ended session's token is refused before the bridge is reached, in words of its own.
  if (status === 400 && /csrf/i.test(typeof data === 'string' ? data : JSON.stringify(data ?? '')))
    return said('unauthorized')
  const code = codeOfStatus(status)
  if (cls === 'write' && (code === undefined || status >= 500)) return said('not_confirmed')
  return said(code ?? 'unavailable')
}

/** One op at the bridge: its data, or a `FlowError` in the owner's words (code `off` when it is off). */
export async function flowCall<N extends OpName>(
  name: N,
  args?: Ops[N]['req'],
  signal?: AbortSignal
): Promise<Ops[N]['res']> {
  const { method, route, cls } = OPS[name]
  let body: { status?: unknown; enabled?: unknown; data?: unknown; message?: unknown }
  try {
    const response = await webClient.request({
      url: `${API_PREFIX}${route}`,
      method,
      ...(method === 'GET' ? { params: args } : { data: args }),
      timeout: WAIT_MS[cls],
      signal,
    })
    body = response.data
  } catch (error) {
    throw problemOf(error, cls)
  }
  if (body?.status === 'success' && body.enabled === false) {
    const message = typeof body.message === 'string' && SENTENCES.has(body.message)
    throw new FlowError('off', message ? (body.message as string) : WORDS.off)
  }
  if (body?.status === 'success' && body.data && typeof body.data === 'object') {
    return body.data as Ops[N]['res']
  }
  throw coded(body, 200) ?? said(cls === 'write' ? 'not_confirmed' : 'unavailable', WORDS.failed)
}

/** Whether asking again may help: no answer, the service busy or not answering, or too many reads. */
export function retryable(error: unknown): boolean {
  const { code } = problemOf(error)
  return code === 'unanswered' || code === 'unavailable' || code === 'rate_limited'
}
