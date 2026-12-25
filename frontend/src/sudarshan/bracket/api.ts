/**
 * The server watch through OpenAlgo's bridge (M5.20): `/sudarshan/bracket/api`. Every sentence the
 * page shows is the server's own (written for a trader, sudarshan/bracket/words.py) or one of
 * PAGE_WORDS; no status code and no exception ever reaches the screen. A write is sent once and
 * never again by itself: one that was not answered is "Not confirmed".
 */
import axios from 'axios'
import { webClient } from '@/api/client'
import type { Book, LevelsAsked, Watch, WatchedPosition, WatchState } from './types'

export const PREFIX = '/sudarshan/bracket/api'
const READ_MS = 12_000
/** The bridge reads Upstox's books before it passes a write on. */
const WRITE_MS = 45_000

export const PAGE_WORDS = {
  unanswered: "No answer came from SUDARSHAN. Check the phone's connection.",
  notConfirmed: 'Not confirmed: open the position again to see whether it was saved.',
  failed: 'The server watch could not do that just now. Try again in a minute.',
} as const

export class WatchProblem extends Error {
  /** The box the sentence is about: stop, target, gap or start. */
  readonly field: string | null
  constructor(message: string, field: string | null = null) {
    super(message)
    this.name = 'WatchProblem'
    this.field = field
  }
}

interface Envelope<T> {
  status?: string
  enabled?: boolean
  data?: T | null
  message?: unknown
  error?: { message?: unknown; field?: unknown }
}

const sentence = (value: unknown): string | null =>
  typeof value === 'string' && value.trim() !== '' && value.length <= 600 ? value : null

function problemOf(error: unknown, write: boolean): WatchProblem {
  if (error instanceof WatchProblem) return error
  const answer = axios.isAxiosError(error) ? error.response : undefined
  const body = answer?.data as Envelope<unknown> | undefined
  const said = body?.status === 'error' ? sentence(body.error?.message) : null
  if (said !== null) {
    const field = body?.error?.field
    return new WatchProblem(said, typeof field === 'string' ? field : null)
  }
  if (!answer) return new WatchProblem(write ? PAGE_WORDS.notConfirmed : PAGE_WORDS.unanswered)
  // Without our envelope a write may still have arrived; a plain refusal (4xx) did not.
  const refused = answer.status >= 400 && answer.status < 500
  return new WatchProblem(write && !refused ? PAGE_WORDS.notConfirmed : PAGE_WORDS.failed)
}

async function ask<T>(
  method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
  route: string,
  body?: unknown,
  signal?: AbortSignal
): Promise<T | null> {
  const write = method !== 'GET'
  try {
    const response = await webClient.request<Envelope<T>>({
      url: `${PREFIX}${route}`,
      method,
      data: body,
      timeout: write ? WRITE_MS : READ_MS,
      signal,
    })
    const answer = response.data
    if (answer?.status !== 'success') throw new WatchProblem(PAGE_WORDS.failed)
    if (answer.enabled === false) {
      const off = sentence(answer.message)
      if (write) throw new WatchProblem(off ?? PAGE_WORDS.failed)
      // A setting switched off under an open page, or a record the server could not open.
      if (off !== null) throw new WatchProblem(off)
      return null
    }
    return answer.data ?? null
  } catch (error) {
    throw problemOf(error, write)
  }
}

export const readWatches = (signal?: AbortSignal): Promise<WatchState | null> =>
  ask<WatchState>('GET', '/state', undefined, signal)

export const setWatch = (
  book: Book,
  { exchange, symbol, product }: WatchedPosition,
  levels: LevelsAsked
): Promise<Watch | null> =>
  ask<Watch>('POST', '/watches', { book, exchange, symbol, product, ...levels })

export const changeWatch = (watch: Watch, levels: LevelsAsked): Promise<Watch | null> => {
  const { id, version, book, exchange, symbol, product } = watch
  return ask<Watch>('PATCH', `/watches/${id}`, {
    version,
    book,
    exchange,
    symbol,
    product,
    ...levels,
  })
}

export const removeWatch = (watch: Watch): Promise<Watch | null> =>
  ask<Watch>('DELETE', `/watches/${watch.id}?version=${watch.version}`)
