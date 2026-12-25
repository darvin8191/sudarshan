// Test data for the Automation page: a strategy and a list as the server answers them.
import type { AlertLine, ListAnswer, RecordAnswer, Strategy } from './types'

export function alertLine(over: Partial<AlertLine> = {}): AlertLine {
  return {
    id: 7,
    strategy_id: 1,
    received_ms: Date.UTC(2026, 10, 16, 4, 45, 2),
    fired_s: 1_794_717_900,
    verdict: 'sent',
    sentence: 'ORB: order sent to be long 65 NIFTY 24 Nov FUT.',
    exchange: 'NFO',
    symbol: 'NIFTY24NOV26FUT',
    action: 'BUY',
    quantity: 65,
    target: 1,
    mode: 'sandbox',
    order_id: '26111600000001',
    tv_delay_ms: 1200,
    answer_ms: 310,
    ...over,
  }
}

export function strategy(over: Partial<Strategy> = {}): Strategy {
  return {
    id: 1,
    name: 'ORB',
    state: 'active',
    stopped_why: null,
    mode: 'sandbox',
    chart: 'NSE:NIFTY1!',
    kind: 'future',
    exchange: 'NFO',
    underlying: 'NIFTY',
    expiry_rule: 'month',
    strike_offset: null,
    product: 'MIS',
    direction: 'both',
    size_mode: 'fixed',
    lots: 1,
    quantity: null,
    multiplier: null,
    max_lots: null,
    max_age_s: 30,
    max_alerts_day: 20,
    roll_on_expiry_day: false,
    no_entry_before_stop_min: 15,
    token_tail: 'Ab3x',
    created_ms: 0,
    updated_ms: 0,
    version: 3,
    trades: 'NIFTY future, this month · Intraday · 1 lot',
    last_target: 0,
    held_exchange: null,
    held_symbol: null,
    held_side: null,
    held_since_ms: null,
    held_note: null,
    alerts_today: 0,
    last_alert: null,
    unsent_note: null,
    quiet_days: 0,
    held_book: null,
    ...over,
  }
}

export function listOf(strategies: Strategy[], over: Partial<ListAnswer> = {}): ListAnswer {
  return {
    status: 'success',
    stage: 'sandbox',
    stage_words: 'Automation is in Sandbox only.',
    live_allowed: false,
    live_blocked_why: 'Automation is in Sandbox only. Live comes in a later release.',
    kill_switch_on: false,
    notes: [],
    strategies,
    deleted: [],
    ...over,
  }
}

/** What the step before Live reads: a strategy that ran four days and is not allowed Live yet. */
export function recordOf(over: Partial<RecordAnswer> = {}): RecordAnswer {
  return {
    status: 'success',
    record: {
      since_ms: Date.UTC(2026, 10, 10, 4, 0),
      since: 'made',
      alerts: 14,
      days: 4,
      sent: 9,
      exits: 4,
      nothing: 2,
      not_confirmed: 0,
      refused: 3,
    },
    checks: [
      {
        key: 'refused',
        ok: false,
        sentence:
          '3 alerts sent nothing: 2 came late, 1 came while the market was closed. Read each in the Log.',
      },
      {
        key: 'stage',
        ok: false,
        sentence: 'Automation is in Sandbox only. Live comes in a later release.',
      },
      {
        key: 'guard',
        ok: false,
        sentence:
          'The risk guard does not cover Live orders yet, so no daily loss limit would stop this strategy. Live waits for it.',
      },
      { key: 'days', ok: true, sentence: 'It sent orders on 4 market days.' },
      { key: 'exits', ok: true, sentence: 'Its exit alert works: 4 exits sent.' },
    ],
    orders: [
      'Each entry is 1 lot (65) of NIFTY 24 Nov FUT, Intraday (MIS), at the market price.',
      'An alert that turns it the other way sends 130 in one order: 65 to close and 65 to open.',
      'Once Live, ORB stays Active: its next alert in market hours goes to Upstox, with real money.',
    ],
    live_allowed: false,
    live_blocked_why: 'Automation is in Sandbox only. Live comes in a later release.',
    ...over,
  }
}
