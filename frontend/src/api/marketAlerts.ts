// SUDARSHAN M10: market alerts, through OpenAlgo's bridge (blueprints/sudarshan_alerts.py), typed
// to the API contract (version 3: AlertEvent's detail and note, the delivery push). Every answer
// is the envelope below. On an error its `message` is already in the owner's words and is shown
// as it is; `code` is what the page acts on.
import axios from 'axios'
import { webClient } from './client'

export type AlertExchange =
  | 'NSE'
  | 'BSE'
  | 'NFO'
  | 'BFO'
  | 'NSE_INDEX'
  | 'BSE_INDEX'
  | OtherExchange
/** MCX and the currency markets of NSE and BSE: days and hours of their own (M10.2, D10). */
export type OtherExchange = 'MCX' | 'CDS' | 'BCD'
export type Segment =
  | 'NSE_EQ'
  | 'BSE_EQ'
  | 'NSE_FO'
  | 'BSE_FO'
  | 'NSE_INDEX'
  | 'BSE_INDEX'
  | 'MCX_FO'
  | 'NCD_FO'
  | 'BCD_FO'

/** A line's state: a session's, an alert's own (cards only), or the service's (the engine only). */
export type LineCode =
  | 'ok'
  | 'closing_auction'
  | 'feed_down'
  | 'not_open_yet'
  | 'closed_by_exchange'
  | 'outside_hours'
  | 'closed_today'
  | 'waiting'
  | 'note'
  /** The market is open and some alerts cannot be judged now: the engine's line counts them. */
  | 'partly'
  /** An Active alert that is never sent as it stands; its words say what to change (review L3). */
  | 'cannot_send'
  | 'starting'
  | 'off'

export interface StatusLine {
  code: LineCode
  line: string
  /** True while ticks arrive: 'ok', 'partly', 'waiting', 'note'. */
  real_time: boolean
}

export interface Prefs {
  telegram: boolean
  app: boolean
}

export interface Limits {
  instruments: number
  instruments_used: number
  active: number
  active_used: number
}

export type AlertStatus = 'active' | 'paused' | 'stopped'
export type AlertKind =
  | 'price'
  | 'move'
  | 'day_break'
  | 'vwap'
  | 'time'
  | 'oi'
  | 'iv'
  | 'greek'
  | 'volume'
  | 'indicator'
  | 'prev_day'
  | 'position'
  | 'pcr'
  | 'max_pain'
  | 'vix_rank'
  | 'iv_rank'
export type Frequency = 'once' | 'per_candle' | 'at_close' | 'every_time'
export type CandleMin = 1 | 5 | 15 | 30 | 60 | 0
export type PriceOp = 'crosses_above' | 'crosses_below' | 'crosses' | 'at_or_above' | 'at_or_below'
export type PriceSource = 'ltp' | 'bid' | 'ask'

export interface PriceParams {
  op: PriceOp
  level: string
  source?: PriceSource
}
export interface MoveParams {
  base?: 'close' | 'open'
  direction: 'up' | 'down' | 'either'
  percent: string
}
export interface BreakParams {
  side: 'high' | 'low'
  after?: string
}
export interface VwapParams {
  direction: 'above' | 'below' | 'either'
}
/** A time alert (M10.2 type 9): the last price at `at` ('HH:MM') on trading or expiry days. */
export interface TimeParams {
  at: string
  days: 'trading' | 'expiry'
}
export type BuildUp = 'long_buildup' | 'short_buildup' | 'short_covering' | 'long_unwinding'
/** Open interest on a future or an option (M10.2 type 5): a change in percent, or a build-up. */
export interface OiParams {
  what: 'change' | BuildUp
  /** A change's way; a build-up's is its own. */
  direction?: 'up' | 'down' | 'either'
  percent: string
}
/** An option's IV against a level in percent, or its delta against a level without its sign. */
export interface FigureParams {
  op: PriceOp
  level: string
  greek?: 'delta'
}
/**
 * A volume spike: the last minutes against the session's usual (`times` the usual, and at least
 * `floor` shares or contracts), or the day's volume against the mean of the last `days` sessions.
 */
export type VolumeWindow = 1 | 5 | 15 | 30 | 60
export type VolumeParams =
  | { way: 'window'; window: VolumeWindow; times: string; floor: number }
  | { way: 'day'; days: number; times: string }
/**
 * EMA and RSI on closed candles of `candle_min` (M10.2 type 3): the price against an EMA, two
 * EMAs, or the RSI against a level. `length` counts candles; of two EMAs it is the shorter one.
 */
export interface IndicatorParams {
  what: 'price_ema' | 'ema_ema' | 'rsi'
  direction: 'above' | 'below' | 'either'
  length: number
  /** The longer of two EMAs. */
  slow?: number
  /** The RSI's level. */
  level?: string
}
/** A break of the previous day's high or low, or a crossing of its close (M10.2 type 2b). */
export interface PrevDayParams {
  what: 'high' | 'low' | 'close'
  /** The close only. */
  direction?: 'above' | 'below' | 'either'
}
/** One position's profit or loss (M10.2, D9): the figure Positions shows for its own row. */
export interface PositionParams {
  side: 'profit' | 'loss'
  /** Rupees, without a sign. */
  amount: string
  product: string
  /** Whose position it is, as the service set it: Upstox's or the sandbox's. Never sent. */
  book?: 'live' | 'sandbox'
}
/** An index's put-call ratio against a level (M10.2, D9), of the 21 strikes nearest the money. */
export interface PcrParams {
  direction: 'above' | 'below' | 'either'
  /** Two decimals: '1.20'. */
  level: string
}
/** An index's max pain moving to another strike: nothing to choose. */
export type MaxPainParams = Record<string, never>
/** India VIX's rank or percentile in its own last year against a level (M10.2, D9). */
export interface VixRankParams {
  what: 'rank' | 'percentile'
  direction: 'above' | 'below' | 'either'
  /** A whole number, 1 to 99. */
  level: number
}
/** NIFTY's or BANKNIFTY's own IV against its own last year (M10.2, D9): the same choices. */
export type IvRankParams = VixRankParams
export type Params =
  | PositionParams
  | PcrParams
  | MaxPainParams
  | VixRankParams
  | VolumeParams
  | IndicatorParams
  | PrevDayParams
  | PriceParams
  | MoveParams
  | BreakParams
  | VwapParams
  | TimeParams
  | OiParams
  | FigureParams

export interface AlertRow {
  id: number
  /** Sent back with every PATCH. */
  version: number
  status: AlertStatus
  /** '' or words: 'Fired once at 10:42 on 21 Oct'. */
  status_reason: string
  kind: AlertKind
  symbol: string
  exchange: AlertExchange
  /** The Upstox key; its prefix names the alert's segment in `segments`. */
  instrument_key: string
  tick_size: string
  expiry: string | null
  params: Params
  frequency: Frequency
  /** 0 is the day; null unless per_candle or at_close, or a kind judged on candles (indicator). */
  candle_min: CandleMin | null
  cooldown_s: number
  ends_at: number | null
  note: string
  /** Null: the settings decide. */
  channels: Prefs | null
  created_at: number
  updated_at: number
  words: { condition: string; meta: string; checks_at: string | null }
  /** The list alert (group) this alert belongs to; null or absent for an ordinary alert. */
  group_id?: number | null
  /** Active alerts only, and only when not simply watching. */
  check: StatusLine | null
  fired_today: number
  auction: { from: number; close: number; until: number } | null
  /**
   * Whose line in `segments` is this alert's, for a contract that keeps other hours than its
   * segment ('MCX_FO+farm'); absent: its segment's.
   */
  session?: string
}

/** When MCX or a currency market trades, or one contract of theirs, in the service's words. */
export interface MarketDay {
  /** 'MCX trades until 23:55.', 'MCX is closed now. It opens Fri 09:00 and trades until 23:55.' */
  words: string
  /** Whether it trades at `server_time`. */
  open: boolean
}

export interface OtherMarket extends MarketDay {
  /** What to add while the exchange's own calendar is not read; '' once it is. */
  calendar: string
  /** Contracts with hours of their own, by the name before their expiry date. */
  own: Array<MarketDay & { names: string[] }>
}

export interface MarketAlertsState {
  /** False: switched off on the server (then `alerts` is empty). */
  enabled: boolean
  engine: StatusLine
  /** By segment, and by a contract's own session (`AlertRow.session`). */
  segments: Partial<Record<Segment, StatusLine>> & Record<string, StatusLine | undefined>
  /** MCX and currency, for the form; absent while the alert service is not running. */
  markets?: Partial<Record<OtherExchange, OtherMarket>>
  limits: Limits
  prefs: Prefs
  alerts: AlertRow[]
  /** List alerts (M8.14): one card each; their member alerts are in `alerts` with `group_id`. */
  groups?: GroupRow[]
  /** `{ref: [group ids]}`: which lists carry a list alert. */
  groups_by_ref?: Record<string, number[]>
  /** The newest event's id (0: none). */
  last_event_id: number
  server_time: number
  /** Whether IV alerts can be set, and the server's reason when they cannot (M10.2 type 6). */
  iv?: { ready: boolean; reason: string; unit?: 'fraction' | 'percent' | null }
}

export type GroupDelivery = 'first_then_digest' | 'each'

/** A list alert as the service's state answer carries it (M8.14); its words are shown as sent. */
export interface GroupRow {
  id: number
  /** Sent back with every PATCH. */
  version: number
  /** The list or section the alert follows. */
  ref: string
  name: string
  kind: AlertKind
  params: Params
  frequency: Frequency
  candle_min: CandleMin | null
  cooldown_s: number
  ends_at: number | null
  status: AlertStatus
  /** The card's own words: frozen, stopped or how far it covers. '' when none. */
  status_reason: string
  delivery: GroupDelivery
  digest_min: number
  note: string
  /** How many symbols the alerts cover now. */
  covered: number
  /** Rows the alerts leave out, in words. */
  left_out: string[]
  synced_at: number | null
  created_at: number
  updated_at: number
  /** How many member alerts it holds. */
  members: number
  words: { title: string; condition: string; meta: string }
  /** Words when the list could not be read just now; '' when none. */
  follow: string
}

/** What a push says of a changed group: its status and words (not its condition). */
export type GroupBrief = Pick<
  GroupRow,
  'id' | 'version' | 'status' | 'status_reason' | 'covered' | 'left_out' | 'synced_at'
>

/** The list alert's form, as the bridge takes it (blueprints/sudarshan_alerts.py GROUP_DRAFT). */
export interface GroupDraft {
  ref?: string
  name: string
  kind: AlertKind
  params: Params
  frequency?: Frequency
  candle?: Candle
  cooldown_s?: number
  ends?: string | null
  note?: string
  delivery: GroupDelivery
  digest_min?: number
}

/** A group's answer to a make, an edit, a pause or a resume: the card and the fit sentence. */
export interface GroupAnswer {
  group: GroupRow
  /** "This alert needs 24 instruments and 24 alerts. ... It fits."; '' when none. */
  fit: string
}

export type Candle = 1 | 5 | 15 | 30 | 60 | 'day'

export interface AlertDraft {
  symbol: string
  exchange: AlertExchange
  kind: AlertKind
  params: Params
  frequency?: Frequency
  /** per_candle and at_close, and a kind judged on candles however often it fires. */
  candle?: Candle
  cooldown_s?: number
  /** 'YYYY-MM-DD' (works through that day), an ISO datetime, or null (no end). */
  ends?: string | null
  note?: string
  channels?: Prefs | null
  /** The last price the form shows. */
  price?: number
}

export type Change =
  | { version: number; action: 'edit'; alert: AlertDraft }
  | { version: number; action: 'pause' | 'resume' | 'restart' }

export type GroupChange =
  | { version: number; action: 'edit'; group: GroupDraft }
  | { version: number; action: 'pause' | 'resume' }

export type Channel = 'telegram' | 'app'

export interface Delivery {
  status: 'pending' | 'sent' | 'not_sent' | 'off'
  reason: string
  attempts: number
  updated_at: number
}

export interface AlertEvent {
  id: number
  /** 0 for a test. */
  alert_id: number
  at: number
  trade_time: number | null
  symbol: string
  exchange: string
  kind: string
  title: string
  /** The toast's detail, frozen at fire time (contract 3): 'now ₹100.05'. */
  detail: string
  /** The owner's note, frozen at fire time; '' when none. */
  note: string
  /** The Telegram line, frozen at fire time. */
  line: string
  value: string | null
  level: string | null
  found_later: boolean
  opening: boolean
  test: boolean
  deliveries: Partial<Record<Channel, Delivery>>
}

export interface EventsPage {
  events: AlertEvent[]
  /** An older page (History) or a newer one (events/since) is still there. */
  more: boolean
}

export interface TestResult {
  event_id: number
  deliveries: Partial<Record<Channel, Delivery>>
}

/** `sudarshan_market_alert`: one fired alert, or a test. */
export interface MarketAlertPush {
  /** Null for a fire the service could not record: shown, never stored (contract 2.2). */
  event_id: number | null
  alert_id: number
  /** "screener" for a screener digest (M10.7), which carries the screen's page as its link. */
  kind?: string
  /** Where View goes for a screener digest: "/screener?screen=4". */
  link?: string
  symbol: string
  exchange: string
  title: string
  detail: string
  note: string
  at: string
  at_ms: number
  found_later: boolean
  opening: boolean
  auction: boolean
  test: boolean
  /**
   * A time alert's fires today as the service holds them after this one (review L1): its card
   * takes this count as it is, since the card's own push, which carries it too, may come first.
   */
  fired_today?: number
}

/** `sudarshan_market_alert_delivery` (contract 3): one channel's delivery of an event settled. */
export interface MarketAlertDeliveryPush {
  event_id: number
  channel: Channel
  delivery: Delivery
}

/** `sudarshan_market_alerts_state`: the engine line and the alerts whose status changed. */
export interface MarketAlertsStatePush {
  engine: StatusLine
  alerts: Array<
    Pick<AlertRow, 'id' | 'version' | 'status' | 'status_reason' | 'check' | 'fired_today'> & {
      /** `words.checks_at`, for a kind whose level is read each morning (the previous day's). */
      checks_at?: string | null
    }
  >
  removed: number[]
  /** Changed list alerts (M8.14). */
  groups?: GroupBrief[]
  removed_groups?: number[]
  /** A push was lost: read /state again (contract 2.3). */
  resync?: true
  server_time: number
}

interface Envelope<T> {
  status: 'success' | 'error'
  data?: T
  code?: string
  message?: string
  field?: string
}

/** What went wrong, as the page acts on it. */
export interface AlertsProblem {
  /**
   * The contract's code, or one of the page's own: `unanswered` when no answer came (a change may
   * or may not have been made), `unsent` when the request never left, `unreadable` when the
   * answer was not the bridge's.
   */
  code: string
  message: string
  /** On a 400: the form field to mark. */
  field: string | null
}

export class AlertsError extends Error {
  readonly code: string
  readonly field: string | null

  constructor(problem: AlertsProblem) {
    super(problem.message)
    this.name = 'AlertsError'
    this.code = problem.code
    this.field = problem.field
  }
}

const NO_ANSWER = 'No answer came from OpenAlgo. Check the connection, then try again.'
const NOT_SENT = 'The request could not be sent. Reload the page, then try again.'
const UNREADABLE = 'OpenAlgo’s answer could not be read. Try again in a minute.'

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value.trim() : null
}

/** The problem in an error a request threw, in the owner's words. */
export function problemOf(error: unknown): AlertsProblem {
  if (error instanceof AlertsError) {
    return { code: error.code, message: error.message, field: error.field }
  }
  if (!axios.isAxiosError(error)) return { code: 'unsent', message: NOT_SENT, field: null }
  if (!error.response) return { code: 'unanswered', message: NO_ANSWER, field: null }
  const body = error.response.data as Partial<Envelope<unknown>> | null
  const message = body && typeof body === 'object' ? text(body.message) : null
  if (!message) return { code: 'unreadable', message: UNREADABLE, field: null }
  return { code: text(body?.code) ?? 'failed', message, field: text(body?.field) }
}

/** A read waits this long: the bridge gives the service 3 s. */
const READ_MS = 15_000
/** A change waits this long: the bridge gives the service 6 s. */
const CHANGE_MS = 20_000
/** The test waits this long: the service waits up to 10 s for Telegram, the bridge 12 s. */
const TEST_MS = 30_000

async function call<T>(request: Promise<{ data: Envelope<T> }>): Promise<T> {
  let body: Envelope<T>
  try {
    body = (await request).data
  } catch (error) {
    throw new AlertsError(problemOf(error))
  }
  if (body && typeof body === 'object' && body.status === 'success' && body.data !== undefined) {
    return body.data
  }
  throw new AlertsError({ code: 'unreadable', message: UNREADABLE, field: null })
}

const BASE = '/sudarshan/alerts/api'

export const marketAlertsApi = {
  state: () => call<MarketAlertsState>(webClient.get(`${BASE}/state`, { timeout: READ_MS })),
  /** History, newest first, one page at a time: `before` the last id of the page before. */
  events: (
    query: { before?: number | null; limit?: number; alert?: number },
    signal?: AbortSignal
  ) =>
    call<EventsPage>(
      webClient.get(`${BASE}/events`, {
        params: {
          ...(query.before ? { before: query.before } : {}),
          limit: query.limit ?? 50,
          ...(query.alert ? { alert: query.alert } : {}),
        },
        timeout: READ_MS,
        // A read React Query no longer wants (a page left, a newer read) stops on the wire too.
        signal,
      })
    ),
  /** What fired after event `after`, oldest first. */
  eventsSince: (after: number, limit = 200) =>
    call<EventsPage>(
      webClient.get(`${BASE}/events/since`, { params: { after, limit }, timeout: READ_MS })
    ),
  create: (alert: AlertDraft) =>
    call<AlertRow>(webClient.post(`${BASE}/alerts`, { alert }, { timeout: CHANGE_MS })),
  change: (id: number, change: Change) =>
    call<AlertRow>(webClient.patch(`${BASE}/alerts/${id}`, change, { timeout: CHANGE_MS })),
  remove: (id: number) =>
    call<{ deleted: boolean }>(webClient.delete(`${BASE}/alerts/${id}`, { timeout: CHANGE_MS })),
  createGroup: (group: GroupDraft) =>
    call<GroupAnswer>(webClient.post(`${BASE}/groups`, { group }, { timeout: CHANGE_MS })),
  changeGroup: (id: number, change: GroupChange) =>
    call<GroupAnswer>(webClient.patch(`${BASE}/groups/${id}`, change, { timeout: CHANGE_MS })),
  removeGroup: (id: number) =>
    call<{ deleted: boolean; alerts: number }>(
      webClient.delete(`${BASE}/groups/${id}`, { timeout: CHANGE_MS })
    ),
  /**
   * The list alerts on `ref` follow their list now (M8.14, design 2.5): the watchlist page asks it
   * when a pushed change names a list, a section or a flag list that carries one. The answer is each
   * group's brief; the service also pushes the changed cards.
   */
  syncGroups: (ref: string) =>
    call<{ groups: GroupBrief[] }>(
      webClient.post(`${BASE}/groups/sync`, { ref }, { timeout: CHANGE_MS })
    ),
  /** Where alerts go when an alert does not say: the default for every alert, on every device. */
  prefs: () => call<Prefs>(webClient.get(`${BASE}/prefs`, { timeout: READ_MS })),
  setPrefs: (prefs: Prefs) =>
    call<Prefs>(
      webClient.put(
        `${BASE}/prefs`,
        { telegram: prefs.telegram, app: prefs.app },
        { timeout: CHANGE_MS }
      )
    ),
  /** One test through each channel that is on; Telegram's answer is waited for up to 10 s. */
  test: () => call<TestResult>(webClient.post(`${BASE}/test`, {}, { timeout: TEST_MS })),
}
