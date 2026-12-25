/**
 * What the Market today page reads that no tick carries (D24, `blueprints/sudarshan_market.py`):
 * FII and DII figures by part, and an index's shares with their weights. Every answer is a state
 * with the server's sentence; a problem with no answer gets words of the page's own, never a status
 * code or an address.
 *
 * The last good figures of each part stay on the phone with the day each is of, so the page opens
 * with them, and keeps them while a newer read fails or today's Upstox login is missing.
 */
import axios from 'axios'
import { webClient } from '@/api/client'
import type { Weight } from './moves'

export type FlowState = 'ok' | 'signin' | 'wait' | 'unavailable'
export type FlowPart = 'cash' | 'fo' | 'months'

/** One day's cash figures in crore. */
export interface CashDay {
  day: string
  bought: number
  sold: number
  net: number
}

export interface CashFigures {
  fii: CashDay | null
  dii: CashDay | null
  /** Newest first; a side that has not come for a day is null, never 0. */
  days: Array<{ day: string; fii: number | null; dii: number | null }>
  month: {
    month: string
    fii: number | null
    dii: number | null
    fii_sessions: number
    dii_sessions: number
  } | null
}

export interface MonthFigures {
  month: string
  fii: number | null
  dii: number | null
}

/** Open contracts on one side of a day's end: `long` and `short`, and the long share in per cent. */
export interface Sides {
  name: string
  long: number
  short: number
  share: number | null
}

export type FoKind = 'index_futures' | 'index_options' | 'stock_futures' | 'stock_options'

export interface FoFigures {
  kind: FoKind
  day: string
  now: Sides[]
  before: { day: string; sides: Sides[] } | null
}

interface Figures {
  cash: CashFigures
  fo: FoFigures[]
  months: MonthFigures[]
}

export interface FlowAnswer<P extends FlowPart = FlowPart> {
  state: FlowState
  words: string | null
  /** The session (YYYY-MM-DD), or the month (YYYY-MM), whose figures are due and have not come. */
  awaited: string | null
  figures: Figures[P] | null
}

export interface IndexShares {
  name: string
  label: string
  shares: string[]
  shares_as_of: string | null
  weights: Weight[]
  weights_as_of: string | null
  weights_from: string | null
}

export const NO_ANSWER = 'No answer came from the server. Check the connection, then try again.'
const SIGNED_OUT = 'You are signed out. Sign in again to read this page.'
/** Four reads of Upstox, one after the other, can be behind one answer. */
const WAIT_MS = 35_000

const KEPT = 'sudarshan-market-flows'

function store(): Partial<Record<FlowPart, unknown>> {
  try {
    const kept = JSON.parse(window.localStorage.getItem(KEPT) ?? '{}') as unknown
    return kept !== null && typeof kept === 'object' && !Array.isArray(kept) ? kept : {}
  } catch {
    return {} // storage refused or unreadable: nothing was kept
  }
}

/** The last good figures of a part this phone was given, or null. */
export function keptFigures<P extends FlowPart>(part: P): Figures[P] | null {
  return (store()[part] as Figures[P] | undefined) ?? null
}

function keep<P extends FlowPart>(part: P, figures: Figures[P]): void {
  try {
    window.localStorage.setItem(KEPT, JSON.stringify({ ...store(), [part]: figures }))
  } catch {
    // storage refused: the server's copy serves the next visit
  }
}

/** The day, or the month, up to which every figure of a part is held. */
function heldTo<P extends FlowPart>(part: P, figures: Figures[P]): string {
  if (part === 'cash') {
    const { fii, dii } = figures as CashFigures
    return fii && dii ? (fii.day < dii.day ? fii.day : dii.day) : ''
  }
  if (part === 'fo') return (figures as FoFigures[]).map((each) => each.day).sort()[0] ?? ''
  const newest = (figures as MonthFigures[])[0]
  return newest && newest.fii !== null && newest.dii !== null ? newest.month : ''
}

const byNewest = <T>(rows: Map<string, T>): T[] =>
  [...rows].sort(([a], [b]) => (a < b ? 1 : -1)).map(([, row]) => row)

/** One side's last day: the newer of the two, the server's where they are of one day. */
const newer = (now: CashDay | null, kept: CashDay | null) =>
  now && kept ? (kept.day > now.day ? kept : now) : (now ?? kept)

/** Rows of both sides, by day or month: the server's, and the phone's for a side it lacks. */
function joinRows<T extends { fii: number | null; dii: number | null }>(
  now: readonly T[],
  kept: readonly T[],
  keyOf: (row: T) => string
): T[] {
  const rows = new Map(kept.map((row) => [keyOf(row), row]))
  for (const row of now) {
    const had = rows.get(keyOf(row))
    rows.set(keyOf(row), {
      ...row,
      fii: row.fii ?? had?.fii ?? null,
      dii: row.dii ?? had?.dii ?? null,
    })
  }
  return byNewest(rows)
}

function joinMonth(now: CashFigures['month'], kept: CashFigures['month']): CashFigures['month'] {
  if (!now || !kept) return now ?? kept
  if (now.month !== kept.month) return now.month > kept.month ? now : kept
  const { fii, fii_sessions } = now.fii === null ? kept : now
  const { dii, dii_sessions } = now.dii === null ? kept : now
  return { month: now.month, fii, fii_sessions, dii, dii_sessions }
}

const FO_ORDER: FoKind[] = ['index_futures', 'index_options', 'stock_futures', 'stock_options']

/**
 * The server's figures with the phone's own beside them, side by side and kind by kind. After a
 * restart the server holds nothing until it may read again, and one of its reads can fail while
 * the other comes: what this phone was given earlier then stands in with its own day, and is never
 * lost to an answer that lacks it.
 */
function join<P extends FlowPart>(part: P, now: Figures[P] | null, kept: Figures[P] | null) {
  if (!now || !kept) return now ?? kept
  if (part === 'cash') {
    const [a, b] = [now as CashFigures, kept as CashFigures]
    return {
      fii: newer(a.fii, b.fii),
      dii: newer(a.dii, b.dii),
      days: joinRows(a.days, b.days, (row) => row.day).slice(0, 10),
      month: joinMonth(a.month, b.month),
    } as Figures[P]
  }
  if (part === 'months')
    return joinRows(now as MonthFigures[], kept as MonthFigures[], (row) => row.month).slice(
      0,
      12
    ) as Figures[P]
  const kinds = [...(now as FoFigures[]), ...(kept as FoFigures[])]
  return FO_ORDER.flatMap((kind) => {
    const of = kinds.filter((each) => each.kind === kind)
    return of.length > 1 && of[1].day > of[0].day ? [of[1]] : of.slice(0, 1)
  }) as Figures[P]
}

/** The answer to show, and what the phone keeps: where all that is due is held, nothing is left to say. */
function withKept<P extends FlowPart>(part: P, answer: FlowAnswer<P>): FlowAnswer<P> {
  const figures = join(part, answer.figures, keptFigures(part))
  if (figures && answer.figures) keep(part, figures)
  if (figures && answer.awaited && heldTo(part, figures) >= answer.awaited)
    return { state: 'ok', words: null, awaited: null, figures }
  return { ...answer, figures }
}

function refusal(error: unknown): { state: FlowState; words: string } {
  if (axios.isCancel(error)) throw error
  const response = axios.isAxiosError(error) ? error.response : undefined
  const message = (response?.data as { message?: unknown } | undefined)?.message
  const said = typeof message === 'string' && message.trim() ? message.trim() : null
  if (response?.status === 401 || response?.status === 403)
    return { state: 'signin', words: said ?? SIGNED_OUT }
  if (response?.status === 429) return { state: 'wait', words: said ?? NO_ANSWER }
  return { state: 'unavailable', words: said ?? NO_ANSWER }
}

/** One part's figures. Never rejects but for a cancelled read: a failure is an answer in words. */
export async function readFlows<P extends FlowPart>(
  part: P,
  signal?: AbortSignal
): Promise<FlowAnswer<P>> {
  try {
    const answer = await webClient.get('/sudarshan/market/api/flows', {
      params: { part },
      timeout: WAIT_MS,
      signal,
    })
    const data = (answer.data as { status?: string; data?: FlowAnswer<P> } | null)?.data
    if (answer.data?.status !== 'success' || !data || typeof data.state !== 'string')
      return withKept(part, {
        state: 'unavailable',
        words: NO_ANSWER,
        awaited: null,
        figures: null,
      })
    return withKept(part, data)
  } catch (error) {
    return withKept(part, { ...refusal(error), awaited: null, figures: null })
  }
}

/** An index's shares and weights: the release's typed files. Rejects with a sentence to show. */
export async function readIndexShares(name: string, signal?: AbortSignal): Promise<IndexShares> {
  try {
    const answer = await webClient.get('/sudarshan/market/api/index', {
      params: { name },
      timeout: 15_000,
      signal,
    })
    const data = (answer.data as { data?: IndexShares } | null)?.data
    if (data && Array.isArray(data.shares) && data.shares.length > 0) return data
  } catch (error) {
    throw new Error(refusal(error).words)
  }
  throw new Error(NO_ANSWER)
}
