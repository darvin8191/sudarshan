// SUDARSHAN M9.3: what a screen can say, as the phone's builder offers it. A table mirroring
// sudarshan/screener/catalog.py (the service checks every screen against that one, in the
// owner's words; test_ui_catalog_matches.py fails when the two name different things). It holds
// only what the builder needs to offer a choice and to write a clause as a sentence.
import type {
  BreadthFigure,
  Clause,
  EventKind,
  Group,
  GroupKind,
  MinuteFrame,
  Node,
  Offset,
  OiNowFigure,
  OnceADay,
  Operand,
  TimeFrame,
} from './types'

export interface FieldInfo {
  id: string
  label: string
  /** True: read from a candle (takes a timeframe and an offset); false: a level of the session. */
  candle: boolean
}

export interface ParamInfo {
  name: string
  kind: 'int' | 'dec' | 'choice'
  default: number | string
  low: number | null
  high: number | null
  choices: string[]
}

export interface IndicatorInfo {
  id: string
  label: string
  /** 'library' ones count toward the 12 instances a screen may hold; 'price' ones do not. */
  family: 'library' | 'price'
  params: ParamInfo[]
  outs: string[]
  /** The timeframes it can be read on; null: any. */
  tfs: TimeFrame[] | null
}

export interface OperatorInfo {
  id: string
  label: string
  arity: 'binary' | 'unary'
  args: string[]
}

export interface OptionInfo {
  id: string
  label: string
  timed: boolean
  underlying: boolean
  /** True: the option strike's own figure; only a screen over option strikes has it. */
  row?: boolean
  /** True: one side's figure, so the call or the put is picked. */
  side?: boolean
  /** True: added up over the strikes near the ATM and a stretch of today, so both are picked. */
  near?: boolean
  /** What the figure is and which sign it carries, as catalog.py says it. */
  about?: string
}

export const FIELDS: FieldInfo[] = [
  { id: 'open', label: 'Open', candle: true },
  { id: 'high', label: 'High', candle: true },
  { id: 'low', label: 'Low', candle: true },
  { id: 'close', label: 'Close', candle: true },
  { id: 'volume', label: 'Volume', candle: true },
  { id: 'oi', label: 'Open interest', candle: true },
  { id: 'vwap', label: 'VWAP', candle: true },
  { id: 'change_pct', label: '% change from the previous close', candle: true },
  { id: 'turnover', label: 'Turnover', candle: true },
  { id: 'prev_close', label: 'Previous close', candle: false },
  { id: 'day_open', label: 'Day open', candle: false },
  { id: 'day_high', label: 'Day high', candle: false },
  { id: 'day_low', label: 'Day low', candle: false },
  { id: 'prev_day_high', label: "Yesterday's high", candle: false },
  { id: 'prev_day_low', label: "Yesterday's low", candle: false },
  { id: 'prev_day_close', label: "Yesterday's close", candle: false },
  // M9.1 D4: from the past days kept on the server
  { id: 'prev_week_high', label: "Last week's high", candle: false },
  { id: 'prev_week_low', label: "Last week's low", candle: false },
  { id: 'prev_week_close', label: "Last week's close", candle: false },
  { id: 'prev_month_high', label: "Last month's high", candle: false },
  { id: 'prev_month_low', label: "Last month's low", candle: false },
  { id: 'prev_month_close', label: "Last month's close", candle: false },
  { id: 'year_high', label: '52-week high', candle: false },
  { id: 'year_low', label: '52-week low', candle: false },
  { id: 'gap_pct', label: 'Opening gap %', candle: false },
]

export const INDICATORS: IndicatorInfo[] = [
  {
    id: 'sma',
    label: 'SMA',
    family: 'library',
    params: [
      { name: 'length', kind: 'int', default: 20, low: 1, high: 500, choices: [] },
      {
        name: 'source',
        kind: 'choice',
        default: 'close',
        low: null,
        high: null,
        choices: ['close', 'open', 'high', 'low', 'hl2', 'hlc3', 'ohlc4', 'volume', 'oi', 'obv'],
      },
    ],
    outs: ['value'],
    tfs: null,
  },
  {
    id: 'wma',
    label: 'WMA',
    family: 'library',
    params: [
      { name: 'length', kind: 'int', default: 20, low: 1, high: 500, choices: [] },
      {
        name: 'source',
        kind: 'choice',
        default: 'close',
        low: null,
        high: null,
        choices: ['close', 'open', 'high', 'low', 'hl2', 'hlc3', 'ohlc4', 'volume', 'oi', 'obv'],
      },
    ],
    outs: ['value'],
    tfs: null,
  },
  {
    id: 'vwma',
    label: 'VWMA',
    family: 'library',
    params: [
      { name: 'length', kind: 'int', default: 20, low: 1, high: 500, choices: [] },
      {
        name: 'source',
        kind: 'choice',
        default: 'close',
        low: null,
        high: null,
        choices: ['close', 'open', 'high', 'low', 'hl2', 'hlc3', 'ohlc4'],
      },
    ],
    outs: ['value'],
    tfs: null,
  },
  {
    id: 'ema',
    label: 'EMA',
    family: 'library',
    params: [
      { name: 'length', kind: 'int', default: 20, low: 1, high: 500, choices: [] },
      {
        name: 'source',
        kind: 'choice',
        default: 'close',
        low: null,
        high: null,
        choices: ['close', 'open', 'high', 'low', 'hl2', 'hlc3', 'ohlc4', 'volume', 'oi', 'obv'],
      },
    ],
    outs: ['value'],
    tfs: null,
  },
  {
    id: 'hma',
    label: 'HMA',
    family: 'library',
    params: [{ name: 'length', kind: 'int', default: 20, low: 1, high: 500, choices: [] }],
    outs: ['value'],
    tfs: null,
  },
  {
    id: 'tema',
    label: 'TEMA',
    family: 'library',
    params: [{ name: 'length', kind: 'int', default: 20, low: 1, high: 500, choices: [] }],
    outs: ['value'],
    tfs: null,
  },
  {
    id: 'rsi',
    label: 'RSI',
    family: 'library',
    params: [{ name: 'length', kind: 'int', default: 14, low: 2, high: 200, choices: [] }],
    outs: ['value'],
    tfs: null,
  },
  {
    id: 'macd',
    label: 'MACD',
    family: 'library',
    params: [
      { name: 'fast', kind: 'int', default: 12, low: 1, high: 200, choices: [] },
      { name: 'slow', kind: 'int', default: 26, low: 2, high: 400, choices: [] },
      { name: 'signal', kind: 'int', default: 9, low: 1, high: 200, choices: [] },
    ],
    outs: ['macd', 'signal', 'hist'],
    tfs: null,
  },
  {
    id: 'stochastic',
    label: 'Stochastic',
    family: 'library',
    params: [
      { name: 'k', kind: 'int', default: 14, low: 1, high: 200, choices: [] },
      { name: 'd', kind: 'int', default: 3, low: 1, high: 50, choices: [] },
      { name: 'smooth', kind: 'int', default: 3, low: 1, high: 50, choices: [] },
    ],
    outs: ['k', 'd'],
    tfs: null,
  },
  {
    id: 'supertrend',
    label: 'Supertrend',
    family: 'library',
    params: [
      { name: 'atr_length', kind: 'int', default: 10, low: 1, high: 100, choices: [] },
      { name: 'factor', kind: 'dec', default: 3, low: 0.5, high: 10, choices: [] },
    ],
    outs: ['value', 'direction'],
    tfs: null,
  },
  {
    id: 'bbands',
    label: 'Bollinger Bands',
    family: 'library',
    params: [
      { name: 'length', kind: 'int', default: 20, low: 2, high: 500, choices: [] },
      { name: 'mult', kind: 'dec', default: 2, low: 0.1, high: 10, choices: [] },
    ],
    outs: ['upper', 'middle', 'lower', 'pct_b', 'width'],
    tfs: null,
  },
  {
    id: 'adx',
    label: 'ADX',
    family: 'library',
    params: [{ name: 'length', kind: 'int', default: 14, low: 2, high: 100, choices: [] }],
    outs: ['adx', 'plus_di', 'minus_di'],
    tfs: null,
  },
  {
    id: 'atr',
    label: 'ATR',
    family: 'library',
    params: [{ name: 'length', kind: 'int', default: 14, low: 1, high: 100, choices: [] }],
    outs: ['value'],
    tfs: null,
  },
  {
    id: 'cci',
    label: 'CCI',
    family: 'library',
    params: [{ name: 'length', kind: 'int', default: 20, low: 2, high: 200, choices: [] }],
    outs: ['value'],
    tfs: null,
  },
  {
    id: 'mfi',
    label: 'MFI',
    family: 'library',
    params: [{ name: 'length', kind: 'int', default: 14, low: 2, high: 200, choices: [] }],
    outs: ['value'],
    tfs: null,
  },
  {
    id: 'cmf',
    label: 'CMF',
    family: 'library',
    params: [{ name: 'length', kind: 'int', default: 20, low: 2, high: 200, choices: [] }],
    outs: ['value'],
    tfs: null,
  },
  {
    id: 'williams_r',
    label: 'Williams %R',
    family: 'library',
    params: [{ name: 'length', kind: 'int', default: 14, low: 2, high: 200, choices: [] }],
    outs: ['value'],
    tfs: null,
  },
  {
    id: 'donchian',
    label: 'Donchian',
    family: 'library',
    params: [{ name: 'length', kind: 'int', default: 20, low: 2, high: 500, choices: [] }],
    outs: ['upper', 'lower', 'middle'],
    tfs: null,
  },
  {
    id: 'keltner',
    label: 'Keltner',
    family: 'library',
    params: [
      { name: 'length', kind: 'int', default: 20, low: 2, high: 200, choices: [] },
      { name: 'atr_length', kind: 'int', default: 10, low: 1, high: 100, choices: [] },
      { name: 'mult', kind: 'dec', default: 2, low: 0.1, high: 10, choices: [] },
    ],
    outs: ['upper', 'middle', 'lower'],
    tfs: null,
  },
  {
    id: 'rvol',
    label: 'Relative volume',
    family: 'library',
    params: [{ name: 'length', kind: 'int', default: 20, low: 2, high: 500, choices: [] }],
    outs: ['value'],
    tfs: null,
  },
  { id: 'obv', label: 'OBV', family: 'library', params: [], outs: ['value'], tfs: null },
  {
    id: 'highest',
    label: 'Highest',
    family: 'price',
    params: [
      { name: 'length', kind: 'int', default: 20, low: 1, high: 500, choices: [] },
      {
        name: 'source',
        kind: 'choice',
        default: 'high',
        low: null,
        high: null,
        choices: ['close', 'open', 'high', 'low', 'volume'],
      },
    ],
    outs: ['value'],
    tfs: null,
  },
  {
    id: 'lowest',
    label: 'Lowest',
    family: 'price',
    params: [
      { name: 'length', kind: 'int', default: 20, low: 1, high: 500, choices: [] },
      {
        name: 'source',
        kind: 'choice',
        default: 'low',
        low: null,
        high: null,
        choices: ['close', 'open', 'high', 'low', 'volume'],
      },
    ],
    outs: ['value'],
    tfs: null,
  },
  {
    id: 'avg_turnover',
    label: 'Average turnover',
    family: 'price',
    params: [{ name: 'length', kind: 'int', default: 20, low: 1, high: 500, choices: [] }],
    outs: ['value'],
    tfs: null,
  },
  {
    id: 'orb_high',
    label: 'Opening range high',
    family: 'price',
    params: [{ name: 'minutes', kind: 'int', default: 15, low: 5, high: 60, choices: [] }],
    outs: ['value'],
    tfs: [1, 2, 3, 5, 10, 15, 20, 30, 60],
  },
  {
    id: 'orb_low',
    label: 'Opening range low',
    family: 'price',
    params: [{ name: 'minutes', kind: 'int', default: 15, low: 5, high: 60, choices: [] }],
    outs: ['value'],
    tfs: [1, 2, 3, 5, 10, 15, 20, 30, 60],
  },
  {
    id: 'pivot',
    label: 'Pivot',
    family: 'price',
    params: [
      {
        name: 'kind',
        kind: 'choice',
        default: 'classic',
        low: null,
        high: null,
        choices: ['classic', 'cpr'],
      },
    ],
    outs: ['P', 'R1', 'R2', 'R3', 'S1', 'S2', 'S3', 'TC', 'BC'],
    tfs: ['D'],
  },
  {
    id: 'rs',
    label: 'Relative strength',
    family: 'price',
    params: [
      {
        name: 'index',
        kind: 'choice',
        default: 'NIFTY50',
        low: null,
        high: null,
        choices: ['NIFTY50', 'NIFTYBANK'],
      },
      { name: 'n', kind: 'int', default: 20, low: 1, high: 100, choices: [] },
    ],
    outs: ['value'],
    tfs: null,
  },
  {
    id: 'pattern',
    label: 'Candle pattern',
    family: 'price',
    params: [],
    outs: ['state'],
    tfs: null,
  },
]

export const OPERATORS: OperatorInfo[] = [
  { id: 'gt', label: 'Is above', arity: 'binary', args: [] },
  { id: 'gte', label: 'Is at or above', arity: 'binary', args: [] },
  { id: 'lt', label: 'Is below', arity: 'binary', args: [] },
  { id: 'lte', label: 'Is at or below', arity: 'binary', args: [] },
  { id: 'eq', label: 'Equals', arity: 'binary', args: [] },
  { id: 'between', label: 'Is between', arity: 'unary', args: ['low', 'high'] },
  { id: 'within_pct', label: 'Is within % of', arity: 'binary', args: ['pct'] },
  { id: 'crosses_above', label: 'Crosses above', arity: 'binary', args: [] },
  { id: 'crosses_below', label: 'Crosses below', arity: 'binary', args: [] },
  { id: 'rising', label: 'Is rising for', arity: 'unary', args: ['n'] },
  { id: 'falling', label: 'Is falling for', arity: 'unary', args: ['n'] },
  { id: 'is', label: 'Is', arity: 'unary', args: ['name'] },
]

// M9.10: what each Greek means and which sign it carries. The service reads a put's delta below 0
// and a call's above whatever the feed sends, so the words hold.
const DELTA =
  "How far the option's price moves for each point its index moves. A call's delta is 0 to 1 and a put's is -1 to 0, so for puts type a number below 0, like -0.4."
const GAMMA =
  'How far the delta moves for each point the index moves. It is above 0 for calls and puts alike, and small: 0.0008, say.'
const THETA =
  "What one day takes off the option's price, in rupees a share. It is below 0 for calls and puts alike: -12 means the price loses about 12 rupees a day."
const VEGA =
  "How far the option's price moves, in rupees a share, when implied volatility moves by one point. It is above 0 for calls and puts alike."
const NEAR =
  "How far the open interest of the calls, or of the puts, moved over a stretch of today, on the strike nearest the index and as many strikes each side as you pick, added up. Since the open is against each strike's first minute of the day, by 09:20 at the latest."
// M9.11: the whole definition of unusual activity (unusual.py), said where it is picked.
const UNUSUAL =
  "How many times its usual pace the strike traded in the last 15 minutes: their volume against an average 15 minutes of the hour before them, so 3 means three times as fast. It reads 0, nothing unusual, unless three things hold: at least 1 crore rupees of premium changed hands in those 15 minutes, the day's volume is above the strike's open interest, and the pace is at least twice that of the strikes on each side of it, so a rush in the whole chain does not count. Not checked before 10:30, nor on the day the strike expires."
const UPSTOX = ' Worked out by Upstox; not read when it is over 2 minutes old.'
const AT_MONEY = ' Read on the strike nearest the index, at the nearest expiry.'
/** The option strike's own figure, and the ATM call's or put's. */
const OWN = { timed: false, underlying: false, row: true }
const AT_ATM = { timed: false, underlying: true, side: true }

export const OPTIONS: OptionInfo[] = [
  { id: 'pcr', label: 'PCR', timed: false, underlying: true },
  { id: 'max_pain', label: 'Max pain', timed: false, underlying: true },
  { id: 'atm_iv', label: 'ATM implied volatility', timed: false, underlying: true },
  { id: 'iv_change', label: 'Change in ATM implied volatility', timed: true, underlying: true },
  { id: 'straddle', label: 'ATM straddle price', timed: false, underlying: true },
  { id: 'iv_rank', label: 'IV rank', timed: false, underlying: true },
  { id: 'iv_pct', label: 'IV percentile', timed: false, underlying: true },
  { id: 'vix_rank', label: 'India VIX rank', timed: false, underlying: false },
  { id: 'vix_pct', label: 'India VIX percentile', timed: false, underlying: false },
  { id: 'delta', label: 'Delta', ...OWN, about: DELTA + UPSTOX },
  { id: 'gamma', label: 'Gamma', ...OWN, about: GAMMA + UPSTOX },
  { id: 'theta', label: 'Theta', ...OWN, about: THETA + UPSTOX },
  { id: 'vega', label: 'Vega', ...OWN, about: VEGA + UPSTOX },
  { id: 'atm_delta', label: 'ATM delta', ...AT_ATM, about: DELTA + AT_MONEY + UPSTOX },
  { id: 'atm_gamma', label: 'ATM gamma', ...AT_ATM, about: GAMMA + AT_MONEY + UPSTOX },
  { id: 'atm_theta', label: 'ATM theta', ...AT_ATM, about: THETA + AT_MONEY + UPSTOX },
  { id: 'atm_vega', label: 'ATM vega', ...AT_ATM, about: VEGA + AT_MONEY + UPSTOX },
  { id: 'atm_oi_change', label: 'ATM OI change', ...AT_ATM, near: true, about: NEAR },
  { id: 'atm_oi_change_pct', label: 'ATM OI change %', ...AT_ATM, near: true, about: NEAR },
  { id: 'unusual', label: 'Unusual activity', ...OWN, about: UNUSUAL },
]

/** The minutes an open interest change can look back over, and the strikes each side of the ATM. */
export const OI_MINUTES = [15, 30, 60] as const
export const NEAR_EACH = 3

/** SUDARSHAN M9.9: the open interest readings that are one figure at the check (catalog.py OI). */
export interface OiNowInfo {
  id: OiNowFigure
  label: string
  about: string
}

export const OI_NOW: OiNowInfo[] = [
  {
    id: 'rollover',
    label: 'Rollover',
    about:
      "How much of an underlying's open interest is already in next month's future: next month's, out of this month's and next month's together, so 40 means 40 of every 100. Counted in the last 5 sessions before the monthly expiry and on that day. The screener follows next month's future for it, which counts toward its limit of instruments.",
  },
  {
    id: 'oi_pctile',
    label: 'OI percentile',
    about:
      "Where the open interest of the nearest future stands among the days the screener has recorded: 90 means it was lower on 90 of every 100 of them. One figure a day is kept, for up to 120 days, and this waits for 20. In the week before the monthly expiry positions move to next month's future, so it reads low then; and after a split or a bonus the earlier days are not on the same footing.",
  },
]

/** SUDARSHAN M9.13 (GA8.3): days to an event of the instrument's (catalog.py EVENTS). */
export interface EventInfo {
  id: 'ex_days' | 'expiry_days'
  label: string
  /** True: names the kind of corporate action it counts to. */
  kinds: boolean
}

export const EVENTS: EventInfo[] = [
  { id: 'ex_days', label: 'Days to ex-date', kinds: true },
  { id: 'expiry_days', label: 'Days to expiry', kinds: false },
]
export const EVENT_KINDS: Array<{ id: EventKind; label: string }> = [
  { id: 'any', label: 'Any' },
  { id: 'dividend', label: 'Dividend' },
  { id: 'bonus', label: 'Bonus' },
  { id: 'split', label: 'Split' },
  { id: 'rights', label: 'Rights' },
]

/** SUDARSHAN M9.9: a share of the F&O stocks, the same for every row (catalog.py BREADTH). */
export interface BreadthInfo {
  id: BreadthFigure
  label: string
  about: string
}

const SHARE =
  ' A share of the F&O stocks in percent, the same for every row; not read when fewer than 9 in 10 of them have traded in the last 5 minutes.'
const BUILDUPS =
  " on its nearest future since yesterday's close, by at least 0.1% and 1%, as the build-up board counts it. Needs the day's closing record."

export const BREADTH: BreadthInfo[] = [
  {
    id: 'above_vwap',
    label: 'F&O stocks above VWAP',
    about: `How many of the F&O stocks trade above their own VWAP of the day.${SHARE}`,
  },
  {
    id: 'above_close',
    label: "F&O stocks above yesterday's close",
    about: `How many of the F&O stocks trade above yesterday's close.${SHARE}`,
  },
  {
    id: 'long_buildup',
    label: 'F&O stocks in long build-up',
    about: `How many of the F&O stocks have the price up and open interest up${BUILDUPS}${SHARE}`,
  },
  {
    id: 'short_buildup',
    label: 'F&O stocks in short build-up',
    about: `How many of the F&O stocks have the price down and open interest up${BUILDUPS}${SHARE}`,
  },
]

export const PATTERNS = [
  'bullish_engulfing',
  'bearish_engulfing',
  'doji',
  'hammer',
  'shooting_star',
  'inside_bar',
  'nr7',
] as const
export const BUILDUP_STATES = [
  'long_buildup',
  'short_buildup',
  'short_covering',
  'long_unwinding',
  'none',
] as const
export const INDEX_LISTS: Array<{ id: string; label: string }> = [
  { id: 'NIFTY50', label: 'NIFTY 50' },
  { id: 'NIFTYBANK', label: 'NIFTY BANK' },
  { id: 'NIFTY100', label: 'NIFTY 100' },
  { id: 'NIFTY200', label: 'NIFTY 200' },
  { id: 'NIFTY500', label: 'NIFTY 500' },
]
/**
 * The lists whose stocks ship with this release (`sudarshan/screener/universes/<id>.txt`). The
 * service offers only these and refuses a save on any other, so the editor's own choices, shown
 * while the service's list is loading or could not be read, hold only these too (v0.21.0 phone
 * review L2). `test_ui_catalog_matches.py` holds this to the files that ship.
 */
export const SHIPPED_LISTS: string[] = ['NIFTY50', 'NIFTYBANK']

/** What a screen may hold (catalog.py): clauses, depth, distinct library indicators, name. */
export const MAX_CLAUSES = 20
export const MAX_DEPTH = 3
export const MAX_INSTANCES = 12
export const NAME_MAX = 60

/** The candle sizes a screen can be checked on, and those a line can read. */
export const RUN_TIMEFRAMES: MinuteFrame[] = [1, 2, 3, 5, 10, 15, 20, 30, 60, 120, 240]
export const TIMEFRAMES: TimeFrame[] = [...RUN_TIMEFRAMES, 'D', 'W']

/**
 * SUDARSHAN M9.14: the checks that come once a day, in the order of the day (catalog.py RUN_ON).
 * `label` is the choice, `says` the sentence under it.
 */
export const ONCE_A_DAY: Array<{ id: OnceADay; label: string; says: string }> = [
  {
    id: 'market_open',
    label: 'Market open',
    says: "Once a day at market open (09:16), on the day's first minute",
  },
  {
    id: 'market_close',
    label: 'Market close',
    says: 'Once a day at market close, on the finished day, as soon as its last prices are in',
  },
  { id: 'after_close', label: 'After the close', says: 'After the close (16:05)' },
]

export const FIELD_BY_ID = new Map(FIELDS.map((field) => [field.id, field]))
export const INDICATOR_BY_ID = new Map(INDICATORS.map((indicator) => [indicator.id, indicator]))
export const ONCE_BY_ID = new Map(ONCE_A_DAY.map((each) => [each.id as string, each]))
export const OPERATOR_BY_ID = new Map(OPERATORS.map((operator) => [operator.id, operator]))
export const OPTION_BY_ID = new Map(OPTIONS.map((option) => [option.id, option]))
export const EVENT_BY_ID = new Map(EVENTS.map((event) => [event.id as string, event]))
export const OI_NOW_BY_ID = new Map(OI_NOW.map((each) => [each.id as string, each]))
export const BREADTH_BY_ID = new Map(BREADTH.map((each) => [each.id as string, each]))

export const GROUP_TITLES: Record<GroupKind, string> = {
  all: 'Match all of these',
  any: 'Match any of these',
  none: 'Match none of these',
}

export type { Clause, Group, Node, Operand, Offset }
