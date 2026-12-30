// SUDARSHAN M9: the screener's contract as the phone reads it (design 6.3 and 4.5). The bridge
// (blueprints/sudarshan_screener.py) forwards the screener service's answers as they are; every
// sentence in them is the server's and is shown as it came. Built against this file with mocked
// answers, so a change to the service's contract is a change here and nowhere else.

/** The engine line (design 5.5): `real_time` is true only while ticks arrive for the screens. */
export type EngineState =
  | 'real_time'
  | 'closed'
  | 'feed_down'
  | 'auction'
  | 'warming_up'
  | 'no_prices'
  | 'waiting_master'
  | 'switched_off'
  | 'not_answering'

export interface EngineLine {
  state: EngineState
  line: string
  real_time: boolean
  /** The next check (epoch ms), when one is due today. */
  next_at?: number | null
}

export type ScreenStatus = 'active' | 'paused' | 'stopped'
export type MinuteFrame = 1 | 2 | 3 | 5 | 10 | 15 | 20 | 30 | 60 | 120 | 240
export type TimeFrame = MinuteFrame | 'D' | 'W'
/** The runs that come once a day (SUDARSHAN M9.14), besides every candle close. */
export type OnceADay = 'market_open' | 'market_close' | 'after_close'

// ---- the screen, as the owner writes it (design 3.2) -------------------------------------------
export type Offset = 0 | { ago: number } | 'first_today' | 'last_prev_day'

export type Operand =
  | { num: string }
  | { field: string; tf?: TimeFrame; at?: Offset }
  | { ind: string; p?: Record<string, number | string>; out?: string; tf?: TimeFrame; at?: Offset }
  | {
      oi: OiFigure
      /** 'day' is since yesterday's close. */
      window: { kind: 'day' } | TodayWindow | { kind: 'candles'; n: number }
      tf?: TimeFrame
    }
  // SUDARSHAN M9.9: one figure at the check, with nothing to measure it from.
  | { oi: OiNowFigure }
  | {
      opt: string
      underlying?: string
      tf?: TimeFrame
      side?: OptionSide
      /** Strikes each side of the ATM that a figure near the money adds up, and over what. */
      strikes?: number
      window?: TodayWindow
    }
  // SUDARSHAN M9.13 (GA8.3): trading days to a share's next ex-date (of one kind, or any) or to
  // a contract's expiry; 0 is the day itself.
  | { event: 'ex_days'; kind?: EventKind }
  | { event: 'expiry_days' }
  // SUDARSHAN M9.9: a share of the F&O stocks in percent, the same for every row.
  | { breadth: BreadthFigure }
  | { math: 'add' | 'sub' | 'mul' | 'div'; args: [Operand, Operand] }

export type EventKind = 'any' | 'dividend' | 'bonus' | 'split' | 'rights'
export type BreadthFigure = 'above_vwap' | 'above_close' | 'long_buildup' | 'short_buildup'
/** The call or the put of a figure that is one side's (M9.10). */
export type OptionSide = 'CE' | 'PE'
export type OiFigure = 'buildup' | 'oi_change_pct' | 'oi_change'
export type OiNowFigure = 'rollover' | 'oi_pctile'
/** A stretch of today an open interest change is measured over (M9.9). */
export type TodayWindow = { kind: 'open' } | { kind: 'minutes'; n: 15 | 30 | 60 }

export interface Clause {
  id: string
  on: boolean
  left: Operand
  op: string
  right?: Operand
  args?: Record<string, string | number>
}

export type GroupKind = 'all' | 'any' | 'none'
export type Group = { all: Node[] } | { any: Node[] } | { none: Node[] }
export type Node = Clause | Group

export type Universe =
  | { kind: 'fno_stocks' | 'fno_futures' | 'index_futures' | 'indices' }
  | { kind: 'options'; underlying: string }
  | { kind: 'index_list'; id: string }
  | { kind: 'watchlist'; list_id: number }

export interface Grace {
  mode: 'runs' | 'day_end' | 'never'
  n?: number
}

export interface ScreenSpec {
  schema: 1
  name: string
  universe: Universe
  run: { on: 'close'; tf: MinuteFrame } | { on: OnceADay }
  where: Group
  rank?: { by: Operand; order: 'asc' | 'desc' } | null
  target?: {
    list_id: number | null
    create_name: string | null
    grace: Grace
    max_adds_per_run: number
  } | null
  alerts?: AlertSettings
}

export interface AlertSettings {
  on: boolean
  min_matches: number
  unique_per_day: boolean
  skip_zero: boolean
  tell_exits: boolean
  after_trigger: 'continue' | 'pause'
  cooldown_runs: number
  max_per_day_per_symbol: number
  /** Null is the owner's usual channels; otherwise each switched on or off (the service's shape). */
  channels: { telegram: boolean; app: boolean } | null
  columns: Array<'ltp' | 'change_pct' | 'value'>
}

// ---- answers -----------------------------------------------------------------------------------
export interface ScreenRow {
  id: number
  version: number
  name: string
  status: ScreenStatus
  /** Why a Stopped screen stopped; null otherwise. */
  status_reason: string | null
  /** 'F&O stocks · 15-min', as the service words it. */
  where: string
  spec: ScreenSpec
  matches: number
  entered_today: number
  /** Instruments this screen added to its target list, and that list's name. */
  added_count: number
  target_name: string | null
  /** 'next check 10:45', or null when none is due. */
  next_check: string | null
  /** The watchlist the screen feeds, once it has one. */
  list_id?: number | null
  /** The last run's id, 0 before the first. */
  last_run_id: number
  updated_at: number
  /** 'Alerts on', 'Alerts off' or the pause notice, as the service words it (words.alerts_words). */
  alerts?: string
  /** The screen's alerts are paused after a trigger until the owner resumes them. */
  alerts_paused?: boolean
  /** Runs that raised an alert he has not looked at; opening the screen clears them. */
  unseen_alerts?: number
}

export interface ScreenerState {
  enabled: boolean
  engine: EngineLine
  screens: ScreenRow[]
  limits: { active: number; active_used: number; max_keys?: number }
  /** The newest run id the service holds, for the catch-up after a reconnect. */
  last_run_id: number
  server_time: number
  past?: PastState
}

/** Whether the days before today are kept, and what a line on minute candles rests on. */
export interface PastState {
  on: boolean
  /** Earlier sessions of 15-minute candles read so far. */
  sessions_15: number
  /** The service's sentences: for 15 minutes and the sizes made of them, and for the others. */
  words: { quarter: string; other: string }
}

/** A chip on a list row: always an icon and a word (design 4.3). */
export interface Chip {
  kind: string
  text: string
  /** A lucide icon name, as the service words it. */
  icon: string
  tone: 'brand' | 'quiet' | 'amber' | 'outline'
  /** What a screen reader says. */
  name: string
  note: string
}

export interface ResultRow {
  /** The membership row's id, for Pin and Unpin. */
  member_id: number | null
  /** The instrument key, as the feed names it. */
  key?: string
  symbol: string
  exchange: string
  rank: number
  /** At most two clause values: 'RSI 61.2 · OI +4.1%'. */
  values: string
  /** True for a value read from a forming candle. */
  forming: boolean
  chip: Chip | null
  /** The price at the run, for a row the page does not follow tick by tick. */
  ltp: number | null
  change_pct: number | null
}

export interface RunRow {
  id: number
  screen_id: number
  at: number
  /** '10:00 to 10:15'. */
  candle: string
  matches: number
  entered: number
  exited: number
  marks: string[]
  /** The service adds these; the page may ignore them. */
  missing?: number
  not_checked?: number
  status?: 'done' | 'superseded' | 'failed'
  /** Why the run did or did not raise an alert (words.told_words). */
  alerts?: string | null
}

/** Instruments a run could not judge for one reason: how many, and the first few by name. */
export interface NotCheckedGroup {
  reason: string
  count: number
  symbols: string[]
}

/** What a run could not judge: never a miss. `reasons` are the groups' own words; an older answer has no `groups`. */
export interface NotCheckedSet {
  count: number
  reasons: string[]
  groups?: NotCheckedGroup[]
}

/** A file for the phone to keep, as every export is answered. */
export interface RunFile {
  filename: string
  text: string
}

export interface Results {
  screen_id: number
  run: RunRow | null
  rows: ResultRow[]
  not_checked: NotCheckedSet
  /**
   * M9.13 (v0.18.0): for a run that counted days to an ex-date, when the ex-dates it used were read
   * from Upstox, in words with the day and time; null for a run that counted none.
   */
  ex_dates?: string | null
}

export interface RunsPage {
  runs: RunRow[]
  more: boolean
}

export interface RunSet extends Results {
  run: RunRow
  /** "Values are kept for 7 days; the list for 100 days." once the values are pruned; else null. */
  values_note?: string | null
}

export interface Preview {
  /** 'Preview on the 10:15 to 10:30 candle, not saved'. */
  label: string
  count: number
  first: ResultRow[]
  not_checked: NotCheckedSet
  /** Candles each timeframe needs before the screen is fully ready, by timeframe. */
  needs?: Record<string, number>
  /** The screen as the service's compiler took it, complete: what a draft fills the builder with. */
  spec?: ScreenSpec
}

/** NIFTY 100, 200 or 500 as the screener holds it: its list is the owner's to give (M9.2 D4). */
export interface GivenList {
  id: string
  name: string
  /** The day the list is of (YYYY-MM-DD); null while there is none. */
  as_of: string | null
  shares: number | null
  /** Older than 200 days: the index has changed since. */
  old: boolean
  line: string
}

/** What the server found in the file of a list; nothing is kept yet. */
export interface ListCheck {
  list: string
  name: string
  symbols: string[]
  found: number
  missing: string[]
  lines: string[]
  /** What a screen on the list costs, in words. */
  cost: string[]
  /** Today in India (YYYY-MM-DD): the last day the list may be of. */
  today: string
  /** The list there is now. */
  kept: GivenList
}

export interface PresetCard {
  key: string
  name: string
  about: string
  usable: boolean
  where: string | null
  spec: ScreenSpec | null
  reason: string | null
  /** The NIFTY list the preset waits for, when that is all it waits for. */
  list?: string | null
}

export interface UniverseOption {
  kind: Universe['kind']
  id?: string
  list_id?: number
  underlying?: string
  label: string
  /** Why the screen can only run after the close on it, when so. */
  note: string | null
}

export interface Today {
  screens: Array<{ id: number; name: string; entered: number; exited: number; matches: number }>
  recent: Array<{
    symbol: string
    exchange: string
    kind: 'entered' | 'exited'
    at: number
    screen: string
  }>
  unseen_alerts: number
  /** The trading day the figures are for (YYYYMMDD). */
  session?: number
}

// ---- the dashboard (M9.16): a widget is addressed by its screen and its kind, never by an id ----
export type WidgetKind = 'table' | 'count'
/** `after_close`, `market_open` and `market_close` check once a day. */
export type CheckMode = 'intraday' | 'forming_day' | OnceADay

export interface WidgetSort {
  by: 'change_pct' | 'ltp' | 'entered' | 'value'
  order: 'asc' | 'desc'
  /** Only with `by: 'value'`. */
  clause?: string
}

/** What a card's line is, for the icon; `words` is the server's sentence, shown as it came. */
export type CardLineKind =
  | 'stopped'
  | 'paused'
  | 'engine'
  | 'waiting'
  | 'waits'
  | 'closed'
  | 'feed_down'
  | 'after_close'
  | 'partial'
  /** A count card while checks arrive: it shows no prices, so it never says Real-time. */
  | 'checking'
  | 'real_time'

export interface CardLine {
  kind: CardLineKind
  /** For a card that is not live this is the engine line's own sentence (why it is not). */
  words: string
  /** True only while checks and ticks arrive: the page may override it, never the other way. */
  live: boolean
  state: EngineState
}

export interface WidgetCard {
  screen_id: number
  kind: WidgetKind
  position: number
  rows: 5 | 10 | 20
  /** As used: null when the widget sorts by a line the screen no longer has. */
  sort_by: WidgetSort | null
  value_clauses: string[] | null
  name: string
  status: ScreenStatus
  status_reason: string | null
  /** 'F&O stocks · 5-min'. */
  where: string
  mode: CheckMode
  /** 'Forming day candle · each 15-min close', 'After the close (16:05)', '5-min closes'. */
  mode_words: string
  /** The screen reads only day candles and session levels, so "when it checks" is the owner's. */
  day_only: boolean
  /** Why the screen cannot judge yet, or null. */
  waits: string | null
  /** This screen's own next check (epoch ms): today's, else the next trading day's. */
  next_at: number | null
  line: CardLine
  /** Why the card is not live, in the engine line's own words; null while the engine is real-time. */
  not_live_words: string | null
  /**
   * True for a card the dashboard read did not have time to work out: it carries its identity, its
   * screen's name and state and no rows, and the page reads it with the widget read. The facts
   * below are then null or empty.
   */
  rows_pending: boolean
  run: RunRow | null
  /**
   * Page only, never sent: the run the shown rows belong to, set while a pushed run has moved
   * `run` ahead of rows the card's own read has not yet replaced.
   */
  read_run?: RunRow | null
  matches: number | null
  /** A table: at most `rows`, in the widget's order, ranks renumbered to it. */
  rows_shown: ResultRow[]
  /** Matches past `rows`. */
  more: number
  not_checked: NotCheckedSet | null
  /** Its automatic watchlist. */
  list: { id: number | null; name: string | null; count: number } | null
  /** A count card only. */
  counts?: {
    entered_today: number
    exited_today: number
    series: Array<{ at: number; matches: number }>
    series_words: string
  }
}

export interface Dashboard {
  /** 0 while the layout is only a suggestion (one table for each Active screen). */
  version: number
  name: string
  suggested: boolean
  widgets: WidgetCard[]
  limits: { widgets: number }
  last_run_id: number
  server_time: number
}

/** The dashboard changed on another screen: read it again when this page's version is older. */
export interface DashboardPush {
  version: number
}

/** `widget_add`: a screen or a preset (one of them), made in one step. */
export interface WidgetAdd {
  version: number
  screen_id?: number
  preset?: string
  kind?: WidgetKind
  rows?: 5 | 10 | 20
  sort_by?: WidgetSort | null
  value_clauses?: string[] | null
  /** Start the screen after adding it (default true); it stays Paused at the Active limit. */
  start?: boolean
  /** A day-only screen: when it checks. Written to the screen itself. */
  when?: 'during_day' | 'after_close'
}

/** `widget_update` (PATCH, the route's id is the screen): `kind` is the widget's kind now. */
export interface WidgetUpdate {
  version: number
  kind: WidgetKind
  set: {
    /** A new kind. */
    kind?: WidgetKind
    rows?: 5 | 10 | 20
    sort_by?: WidgetSort | null
    value_clauses?: string[] | null
  }
}

/** `widget_order`: the whole layout, in the order wanted. */
export interface WidgetOrder {
  version: number
  keys: Array<[number, WidgetKind]>
}

/** What a dashboard write answers: the version the dashboard is at now. */
export interface DashboardWritten {
  version: number
  /** The server's sentence, shown as it came ('Removed from the dashboard. ...'). */
  notice?: string | null
}

export interface WidgetAdded extends DashboardWritten {
  kind: WidgetKind
  /** The screen as it is now (made from a preset, started, or changed by `when`). */
  screen: ScreenRow
}

// ---- after entry: how a screen's entries moved (M9.20, `returns`) -------------------------------
/** The horizons: after 1, 3, 5 and 10 of the screen's candles, and the day's close; and, while
 * past days are switched on, after 1, 2, 3 and 5 sessions (M9.20 D4). */
export type HorizonKey = '1' | '3' | '5' | '10' | 'close' | 's1' | 's2' | 's3' | 's5'
/** Why a horizon of an entry was not measured (forward.py REASONS and SESSION_REASONS). */
export type MissedReason =
  | 'late'
  | 'after_close'
  | 'paused'
  | 'no_price'
  | 'no_bars'
  | 'next_day'
  | 'split'
  | 'no_days'
/** The periods the owner may pick, in sessions. */
export type ReturnsPeriod = 10 | 30 | 100

export interface ReturnsHorizon {
  key: HorizonKey
  /** The horizon in minutes of the screen's candles; null for the close and a day screen. */
  minutes: number | null
  /** The horizon in sessions after the entry's own; absent for the day's horizons. */
  sessions?: number
  /** Entries measured at this horizon; the figures below are null under 10 (S2). */
  n: number
  rose: number
  fell: number
  flat: number
  /** Percent moves as decimal strings, two places ("0.42", "-0.20"). */
  average: string | null
  median: string | null
  p25: string | null
  p75: string | null
  missed: Partial<Record<MissedReason, number>>
  /** Entries whose candle, or whose session, for this horizon has not closed yet. */
  pending: number
  /** What the sample allows, in the server's words, or null when it allows the figures plainly. */
  note: string | null
  /** NIFTY 50 over the same spans: how many entries it is known for, its average move (null under
   * 10) and how many of them did better. Absent when its level is known for none. */
  index?: { n: number; average: string | null; ahead: number }
}

export interface ReturnsRow {
  entry_id: number
  session: number
  /** When the screen's check found it (epoch ms). */
  at: number
  symbol: string
  exchange: string
  /** The price at the check: paise from the service, rupees once api.ts has read it. */
  price: number | null
  moves: Partial<Record<HorizonKey, string | null>>
  /** NIFTY 50's move over the same span, where its level is known. */
  index?: Partial<Record<HorizonKey, string>>
  pending: HorizonKey[]
}

export interface Returns {
  screen_id: number
  days: ReturnsPeriod
  all: boolean
  /** The screen's timeframe now: "15" (minutes) or "after_close". */
  tf: string
  from_session: number | null
  to_session: number | null
  sessions: number
  entries: number
  counting_since: number | null
  rule_since: number | null
  /** Entries of the period made under earlier conditions of the screen. */
  earlier: number
  horizons: ReturnsHorizon[]
  rows: ReturnsRow[]
  words: {
    title: string
    sample: string
    caution: string
    line: string
    sessions?: string
    /** What the session horizons leave out, each a sentence under `sessions` (the server's). */
    notes?: string[]
  }
}

// ---- the F&O breadth (M9.9, `breadth`) ----------------------------------------------------------
/** One figure: how many of how many, or why it could not be counted. */
export interface BreadthCount {
  what: BreadthFigure
  label: string
  n?: number
  /** Of those that could be judged, of the F&O stocks looked at. */
  of?: number
  total?: number
  /** `n` of `of` in percent, two places. */
  pct?: string
  why?: string
}

/** The op's answer and the push, one shape: what the page's line shows and a card can draw. */
export interface Breadth {
  /** The minute's close it was read at (epoch ms); null when there is nothing to show. */
  at: number | null
  /** The service's sentence; null while no Active screen follows the F&O stocks. */
  line: string | null
  figures: BreadthCount[]
}

// ---- pushes (design 4.5) ------------------------------------------------------------------------
export interface RunPush {
  screen_id: number
  run_id: number
  run_key: string
  at: number
  candle: string
  counts: { matches: number; entered: number; exited: number; missing: number; not_checked: number }
  entered: ResultRow[]
  exited: Array<{ symbol: string; exchange: string }>
  marks: string[]
  /** The run raised an alert (one more the owner has not looked at). */
  alert?: boolean
}

export interface StatePush {
  engine: EngineLine
  screens: Array<
    Pick<
      ScreenRow,
      'id' | 'version' | 'status' | 'status_reason' | 'next_check' | 'matches' | 'entered_today'
    >
  >
  removed: number[]
  resync?: true
}

/** The sentences the page shows when the server sent none. */
export const WORDS = {
  unanswered: 'No answer came from OpenAlgo. Check the connection, then try again.',
  not_confirmed: 'Not confirmed: open the screen again to see whether it was saved.',
  unsent: 'The request could not be sent. Reload the page, then try again.',
  unreadable: 'OpenAlgo’s answer could not be read. Try again in a minute.',
  session_ended: 'Your session has ended. Log in again.',
  conflict: 'This screen was changed on another screen. Open it again, then edit it.',
  not_answering:
    'The screener is not answering. Your screens are kept; checking resumes when it is back.',
  switched_off: 'The screener is switched off on the server.',
  gone: 'This screen was deleted.',
} as const

export type IndOperand = Extract<Operand, { ind: string }>
export type OptOperand = Extract<Operand, { opt: string }>
export type EventOperand = Extract<Operand, { event: string }>
export type OiOperand = Extract<Operand, { oi: OiFigure }>
export type FieldOperand = Extract<Operand, { field: string }>

// ---- the day's closing record (M9.25, `day_record`) -----------------------------------------------
/** One recorded session of NIFTY or BANKNIFTY; a figure not measured is null, with its reason. */
export interface DayRecordRow {
  /** YYYYMMDD. */
  session: number
  /** The ATM IV of the monthly expiry the series is worked on: in the feed's own unit when measured,
   * a fraction when worked out (`options/ivYear.ts` reads both). */
  atm_iv: number | null
  /** The nearest expiry's ATM IV. */
  near_iv: number | null
  /** Rupees. */
  straddle: number | null
  /** Of the 21 strikes nearest the money (`pcr_words`). */
  pcr: number | null
  /** Rupees. */
  max_pain: number | null
  vix: number | null
  /** YYYYMMDD of the monthly expiry, or null. */
  expiry: number | null
  /** Figure name to why it is missing (`no_price`, `no_listing`). */
  missed: Record<string, string>
  /** The ATM IV was worked out later from the day's closing prices, not measured at 15:25 (D9). */
  worked_out: boolean
}

export interface DayRecordAnswer {
  underlying: 'NIFTY' | 'BANKNIFTY'
  /** Oldest first, at most 253: the last one and the year before it. */
  rows: DayRecordRow[]
  /** Of the last measured row against the measured ones before it; null until there are 20. */
  iv_rank: number | null
  iv_percentile: number | null
  words: string
  pcr_words: string
}

// ---- the futures' closing open interest (M9.25 N6.1, `oi_record`) --------------------------------
/** One future's open interest at the record's close, with today's OpenAlgo symbol. */
export interface OiRecordRow {
  symbol: string
  exchange: string
  oi: number
  /** When the feed brought this figure, epoch ms. */
  at: number | null
}

/** The build-up board's yesterday (M11.11). */
export interface OiRecordAnswer {
  /** The newest session the record holds before today (YYYYMMDD); null when none is kept. */
  session: number | null
  /** The trading session before today (YYYYMMDD): the only one the board measures from. */
  expected: number | null
  /** Empty unless `session` is `expected`. */
  rows: OiRecordRow[]
  words: string
}
