// SUDARSHAN M9: the screener through OpenAlgo's bridge (blueprints/sudarshan_screener.py, design
// 6.3). One envelope for every answer; an error carries a code the page acts on and a sentence
// for the owner, shown as it came.
import axios from 'axios'
import { webClient } from '@/api/client'
import {
  type Breadth,
  type Dashboard,
  type DashboardWritten,
  type GivenList,
  type ListCheck,
  type PresetCard,
  type Preview,
  type ResultRow,
  type Results,
  type Returns,
  type ReturnsPeriod,
  type RunFile,
  type RunRow,
  type RunSet,
  type RunsPage,
  type ScreenerState,
  type ScreenRow,
  type ScreenSpec,
  type Today,
  type UniverseOption,
  type WidgetAdd,
  type WidgetAdded,
  type WidgetCard,
  type WidgetKind,
  type WidgetOrder,
  type WidgetUpdate,
  WORDS,
} from './types'

export interface ScreenerProblem {
  /** The contract's code (`conflict`, `gone`, `invalid`, `limit`, ...) or the page's own. */
  code: string
  message: string
  /** On `invalid`: the part of the screen the sentence is about (a clause id or a field). */
  field: string | null
}

export class ScreenerError extends Error {
  readonly code: string
  readonly field: string | null
  constructor(problem: ScreenerProblem) {
    super(problem.message)
    this.name = 'ScreenerError'
    this.code = problem.code
    this.field = problem.field
  }
}

interface Envelope<T> {
  status?: 'success' | 'error'
  /** False when the screener is switched off on the server: `data` is then null and `message` says so. */
  enabled?: boolean
  data?: T | null
  /** An error's code, sentence and the line of the screen it is about (contract.py ApiError.body). */
  error?: { code?: string; message?: string; field?: string }
  code?: string
  message?: string
  field?: string
}

/**
 * The service's error codes (contract.py ERROR_CODES) as the page acts on them. The page's own
 * names are older than the contract's, so the answer is translated once, here, and nothing else
 * reads a service code. A code with no entry (forbidden, rate_limited, bad_request, not_ready)
 * is kept: its sentence is the service's and is shown as it came.
 */
const PAGE_CODE: Record<string, string> = {
  version_conflict: 'conflict',
  refused: 'invalid',
  not_found: 'gone',
  not_confirmed: 'unanswered',
  unavailable: 'failed',
}

/**
 * What the owner reads for each code when the service sent no sentence of its own, or sent one
 * that is only a code. Written for a trader: what happened and what to do, never the code, a
 * status or the name of a part.
 */
const CODE_WORDS: Record<string, string> = {
  conflict: WORDS.conflict,
  version_conflict: WORDS.conflict,
  invalid: 'Something in this screen needs a change before it can be saved.',
  refused: 'Something in this screen needs a change before it can be saved.',
  gone: WORDS.gone,
  not_found: WORDS.gone,
  unanswered: WORDS.not_confirmed,
  not_confirmed: WORDS.not_confirmed,
  failed: WORDS.not_answering,
  unavailable: WORDS.not_answering,
  not_ready: 'This part of the screener is not ready yet.',
  bad_request: WORDS.unreadable,
  forbidden: 'Only the account owner can use the screener.',
  unauthorized: WORDS.session_ended,
  rate_limited: 'Too many requests. Wait a minute, then try again.',
}

/**
 * A sentence that is a bare code or names a status is not for a trader: "HTTP 502", "404 Not
 * Found", "status code 503". A number alone is no status: "EMA 500 needs 1500 candles", "NIFTY 500"
 * and "would follow 418 instruments" are the service's own words, and were once hidden here.
 */
const looksLikeCode = (message: string) =>
  /^[a-z][a-z0-9_.:-]*$/.test(message) ||
  /\bHTTP\b|^\s*[45]\d\d\b|\b(?:status|code|error)\W{0,3}[45]\d\d\b/i.test(message)

/** The sentence to show: the service's own when it is one, else the page's words for the code. */
export function traderWords(code: string, message: string | null): string {
  if (message && !looksLikeCode(message)) return message
  return CODE_WORDS[code] ?? WORDS.not_answering
}

const text = (value: unknown): string | null =>
  typeof value === 'string' && value.trim() ? value.trim() : null

const asText = (data: unknown): string =>
  typeof data === 'string' ? data : data && typeof data === 'object' ? JSON.stringify(data) : ''

function onLoginPage(url?: string): boolean {
  if (!url) return false
  try {
    return /^\/(auth\/)?login\/?$/.test(new URL(url, window.location.origin).pathname)
  } catch {
    return false
  }
}

/** Whether an answer says the login is over (401, a CSRF refusal, a redirect to the login page). */
export function sessionEnded(status: number | undefined, data: unknown, url?: string): boolean {
  if (status === 401) return true
  if (onLoginPage(url)) return true
  if (status === 400 || status === 403) return /csrf/i.test(asText(data))
  return false
}

/** The problem in an error a request threw, in the owner's words. */
export function problemOf(error: unknown): ScreenerProblem {
  if (error instanceof ScreenerError) {
    return { code: error.code, message: error.message, field: error.field }
  }
  if (!axios.isAxiosError(error)) return { code: 'unsent', message: WORDS.unsent, field: null }
  if (!error.response) return { code: 'unanswered', message: WORDS.unanswered, field: null }
  const { status, data, request } = error.response as {
    status: number
    data: unknown
    request?: { responseURL?: string }
  }
  const sent = data && typeof data === 'object' ? (data as Envelope<unknown>) : null
  // The service nests its refusal under `error`; an older shape put it at the top.
  const body = sent?.error && typeof sent.error === 'object' ? sent.error : sent
  const message = text(body?.message)
  if (!message && !text(body?.code)) {
    if (sessionEnded(status, data, request?.responseURL)) {
      return { code: 'unauthorized', message: WORDS.session_ended, field: null }
    }
    return { code: 'unreadable', message: WORDS.unreadable, field: null }
  }
  const code = text(body?.code)
  const page = (code && PAGE_CODE[code]) ?? code ?? 'failed'
  return { code: page, message: traderWords(page, message), field: text(body?.field) }
}

/** The problem a 200 answer carries when its envelope says error. */
function problemIn(body: Envelope<unknown>): ScreenerProblem {
  const error = body.error && typeof body.error === 'object' ? body.error : body
  const code = text(error.code)
  const page = (code && PAGE_CODE[code]) ?? code ?? 'failed'
  return { code: page, message: traderWords(page, text(error.message)), field: text(error.field) }
}

const READ_MS = 15_000
const CHANGE_MS = 20_000

interface Answer<T> {
  data: Envelope<T>
  request?: { responseURL?: string }
}

/**
 * One request and its envelope (README, API): data on success, a ScreenerError for an error. The
 * screener switched off on the server answers success with `enabled: false` and no data; `off`
 * says what the page shows for that (the state read builds an empty, switched-off state), and
 * any other read gets a ScreenerError with the server's own sentence.
 */
async function call<T>(request: Promise<Answer<T>>, off?: (message: string) => T) {
  let response: Answer<T>
  try {
    response = await request
  } catch (error) {
    throw new ScreenerError(problemOf(error))
  }
  if (sessionEnded(undefined, null, response.request?.responseURL)) {
    throw new ScreenerError({ code: 'unauthorized', message: WORDS.session_ended, field: null })
  }
  const body = response.data
  if (body && typeof body === 'object') {
    if (body.status === 'error') throw new ScreenerError(problemIn(body))
    if (body.status === 'success') {
      if (body.enabled === false) {
        const message = text(body.message) ?? WORDS.switched_off
        if (off) return off(message)
        throw new ScreenerError({ code: 'off', message, field: null })
      }
      if (body.data !== undefined && body.data !== null) return body.data
    }
  }
  throw new ScreenerError({ code: 'unreadable', message: WORDS.unreadable, field: null })
}

/** What the page holds while the screener is switched off on the server. */
function switchedOff(message: string): ScreenerState {
  return {
    enabled: false,
    engine: { state: 'switched_off', line: message, real_time: false, next_at: null },
    screens: [],
    limits: { active: 0, active_used: 0 },
    last_run_id: 0,
    server_time: Date.now(),
  }
}

const PER_RUPEE = 100

/**
 * The service keeps a price in paise, a whole number (cross-design X3); the page shows rupees, as
 * every other screen of the app does. The one conversion is here, so nothing else sees paise. A
 * price that is not a number becomes null and shows as a dash, never as zero.
 */
export function inRupees<T extends { rows: ResultRow[] }>(answer: T): T {
  return {
    ...answer,
    rows: answer.rows.map((row) => ({
      ...row,
      ltp: typeof row.ltp === 'number' && Number.isFinite(row.ltp) ? row.ltp / PER_RUPEE : null,
      change_pct:
        typeof row.change_pct === 'number' && Number.isFinite(row.change_pct)
          ? row.change_pct
          : null,
    })),
  }
}

const BASE = '/sudarshan/screener/api'

/** A card's rows come in paise, as results do. */
const cardInRupees = (card: WidgetCard): WidgetCard => ({
  ...card,
  rows_shown: inRupees({ rows: card.rows_shown }).rows,
})

export interface ScreenDraft {
  spec: ScreenSpec
  /** One id per Save, so a resend after a lost answer returns the screen already made. */
  request_id: string
  /** A screen made from a library card starts Paused: the owner reads it before it runs. */
  status?: 'paused'
}

export type ScreenChange =
  | { version: number; action: 'pause' | 'resume' | 'alerts_on' | 'alerts_off' }
  | { version: number; action: 'edit'; spec: ScreenSpec }

export const screenerApi = {
  state: () =>
    call<ScreenerState>(webClient.get(`${BASE}/state`, { timeout: READ_MS }), switchedOff),
  /** The dashboard: every card, those past the read's time budget without rows (`rows_pending`). */
  dashboard: async (signal?: AbortSignal) => {
    const read = await call<Dashboard>(
      webClient.get(`${BASE}/dashboard`, { timeout: READ_MS, signal })
    )
    return { ...read, widgets: read.widgets.map(cardInRupees) }
  },
  /** One card, addressed by its screen and its kind. */
  widget: async (screenId: number, kind: WidgetKind, signal?: AbortSignal) =>
    cardInRupees(
      await call<WidgetCard>(
        webClient.get(`${BASE}/dashboard/widgets/${screenId}`, {
          params: { kind },
          timeout: READ_MS,
          signal,
        })
      )
    ),
  /** Add a widget for a screen, or for a preset (the screen and the widget in one step). */
  widgetAdd: (body: WidgetAdd) =>
    call<WidgetAdded>(webClient.post(`${BASE}/dashboard/widgets`, body, { timeout: CHANGE_MS })),
  widgetUpdate: (screenId: number, body: WidgetUpdate) =>
    call<DashboardWritten>(
      webClient.patch(`${BASE}/dashboard/widgets/${screenId}`, body, { timeout: CHANGE_MS })
    ),
  widgetRemove: (screenId: number, kind: WidgetKind, version: number) =>
    call<DashboardWritten>(
      webClient.delete(`${BASE}/dashboard/widgets/${screenId}`, {
        params: { kind, version },
        timeout: CHANGE_MS,
      })
    ),
  /** The whole layout, in the order wanted, as [screen id, kind] pairs. */
  widgetOrder: (body: WidgetOrder) =>
    call<DashboardWritten>(webClient.post(`${BASE}/dashboard/order`, body, { timeout: CHANGE_MS })),
  create: (draft: ScreenDraft) =>
    call<ScreenRow>(webClient.post(`${BASE}/screens`, draft, { timeout: CHANGE_MS })),
  change: (id: number, change: ScreenChange) =>
    call<ScreenRow>(webClient.patch(`${BASE}/screens/${id}`, change, { timeout: CHANGE_MS })),
  remove: (id: number, removeAdded: boolean) =>
    call<{ deleted: number; removed_from_list: number }>(
      webClient.delete(`${BASE}/screens/${id}`, {
        data: { remove_added: removeAdded },
        timeout: CHANGE_MS,
      })
    ),
  /** A draft (its spec, one from outside included: the service checks it) or a saved screen (its
   * id); six a minute. */
  preview: (
    target: { spec: ScreenSpec | Record<string, unknown> } | { screen_id: number },
    signal?: AbortSignal
  ) => call<Preview>(webClient.post(`${BASE}/preview`, target, { timeout: CHANGE_MS, signal })),
  results: async (id: number, signal?: AbortSignal) =>
    inRupees(
      await call<Results>(
        webClient.get(`${BASE}/screens/${id}/results`, { timeout: READ_MS, signal })
      )
    ),
  runs: (id: number, query: { before?: number | null; limit?: number }, signal?: AbortSignal) =>
    call<RunsPage>(
      webClient.get(`${BASE}/screens/${id}/runs`, {
        params: {
          ...(query.before ? { before: query.before } : {}),
          limit: query.limit ?? 30,
        },
        timeout: READ_MS,
        signal,
      })
    ),
  run: async (id: number, signal?: AbortSignal) =>
    inRupees(await call<RunSet>(webClient.get(`${BASE}/runs/${id}`, { timeout: READ_MS, signal }))),
  runsSince: (after: number) =>
    call<{ runs: RunRow[]; more: boolean }>(
      webClient.get(`${BASE}/runs/since`, { params: { after }, timeout: READ_MS })
    ),
  presets: () =>
    call<{ presets: PresetCard[] }>(webClient.get(`${BASE}/presets`, { timeout: READ_MS })),
  universes: () =>
    call<{ universes: UniverseOption[]; given?: GivenList[] }>(
      webClient.get(`${BASE}/universes`, { timeout: READ_MS })
    ),
  /** The owner's file of a NIFTY list, as its bytes: the server reads it. Nothing is kept yet. */
  listCheck: (list: string, file: Blob) =>
    call<ListCheck>(
      webClient.post(`${BASE}/lists/check`, file, {
        params: { list },
        headers: { 'Content-Type': 'application/octet-stream' },
        timeout: CHANGE_MS,
      })
    ),
  listKeep: (body: { list: string; symbols: string[]; as_of: string }) =>
    call<{ given: GivenList[] }>(webClient.post(`${BASE}/lists`, body, { timeout: CHANGE_MS })),
  today: () => call<Today>(webClient.get(`${BASE}/today`, { timeout: READ_MS })),
  /** How many F&O stocks are above VWAP, above yesterday's close or in a build-up, last minute. */
  breadth: (signal?: AbortSignal) =>
    call<Breadth>(webClient.get(`${BASE}/breadth`, { timeout: READ_MS, signal })),
  /** How the screen's own entries moved after they entered, in the last 10, 30 or 100 sessions. */
  returns: async (
    id: number,
    query: { days: ReturnsPeriod; all: boolean },
    signal?: AbortSignal
  ): Promise<Returns> => {
    const read = await call<Returns>(
      webClient.get(`${BASE}/screens/${id}/returns`, {
        params: { days: query.days, ...(query.all ? { all: 1 } : {}) },
        timeout: READ_MS,
        signal,
      })
    )
    return {
      ...read,
      rows: read.rows.map((row) => ({
        ...row,
        price:
          typeof row.price === 'number' && Number.isFinite(row.price)
            ? row.price / PER_RUPEE
            : null,
      })),
    }
  },
  /** One run's results as a CSV file: its own rows and prices, named in ASCII by the service. */
  runCsv: (id: number) =>
    call<RunFile>(webClient.get(`${BASE}/runs/${id}/csv`, { timeout: READ_MS })),
  /** The owner opened a screen: its alerts up to the run shown are looked at. */
  alertsSeen: (body: { screen_id?: number; through?: number }) =>
    call<{ seen: number; unseen_alerts: number }>(
      webClient.post(`${BASE}/alerts/seen`, body, { timeout: CHANGE_MS })
    ),
  membership: (query: { list?: number; screen?: number }) =>
    call<{ rows: MemberRow[] }>(
      webClient.get(`${BASE}/membership`, { params: query, timeout: READ_MS })
    ),
  /** The version is the membership row's own: a pin on a row that moved meanwhile is refused. */
  member: (id: number, version: number, action: 'pin' | 'unpin' | 'dismiss' | 'restore') =>
    call<MemberRow>(
      webClient.patch(`${BASE}/membership/${id}`, { action, version }, { timeout: CHANGE_MS })
    ),
}

/** One instrument a screen put in a list (membership.py Row), with the chip the service words for it. */
export interface MemberRow {
  id: number
  /** Moves with every change to the row; a pin sent with a stale one is refused. */
  version: number
  screen_id: number
  list_id: number
  symbol: string
  exchange: string
  status: 'active' | 'missing' | 'exited' | 'dismissed'
  pinned: boolean
  first_seen_at: number
  last_seen_at: number
  exited_at: number | null
  chip: import('./types').Chip | null
}

export type { RunRow }
