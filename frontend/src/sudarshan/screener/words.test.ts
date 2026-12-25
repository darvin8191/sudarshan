import { describe, expect, it } from 'vitest'
import { INDICATORS, OPERATORS } from './catalog'
import type { Clause } from './types'
import { clauseSentence, offsetWords, operandChips, operatorChip, tfWords } from './words'

describe('a clause in the owner words', () => {
  const cross: Clause = {
    id: 'c1',
    on: true,
    left: { ind: 'ema', p: { length: 20 }, tf: 15 },
    op: 'crosses_above',
    right: { ind: 'ema', p: { length: 50 }, tf: 15 },
  }

  it('writes an indicator with its parameters and the timeframe as its own chip', () => {
    expect(operandChips(cross.left)).toEqual({ tf: '15 min', text: 'EMA 20', at: null })
    expect(
      operandChips({ ind: 'macd', p: { fast: 12, slow: 26, signal: 9 }, out: 'signal', tf: 5 }).text
    ).toBe('MACD 12, 26, 9 signal')
    expect(operandChips({ ind: 'rsi', tf: 'D' })).toEqual({ tf: 'Day', text: 'RSI 14', at: null })
  })

  it('writes a field, an offset, a typed number and a calculation', () => {
    expect(operandChips({ field: 'close', tf: 15, at: { ago: 1 } })).toEqual({
      tf: '15 min',
      text: 'Close',
      at: '1 candle ago',
    })
    expect(operandChips({ field: 'prev_day_high' })).toEqual({
      tf: null,
      text: "Yesterday's high",
      at: null,
    })
    expect(operandChips({ num: '55' })).toEqual({ tf: null, text: '55', at: null })
    expect(
      operandChips({
        math: 'mul',
        args: [{ num: '1.5' }, { ind: 'sma', p: { length: 20, source: 'volume' }, tf: 15 }],
      }).text
    ).toBe('1.5 × 15 min SMA 20 of volume')
  })

  it('names every offset the way the builder offers it', () => {
    expect(offsetWords(0)).toBe('Latest candle')
    expect(offsetWords({ ago: 3 })).toBe('3 candles ago')
    expect(offsetWords('first_today')).toBe("Today's first candle")
    expect(offsetWords('last_prev_day')).toBe("Yesterday's last candle")
    expect([tfWords(1), tfWords(60), tfWords('D'), tfWords('W')]).toEqual([
      '1 min',
      '60 min',
      'Day',
      'Week',
    ])
  })

  it('writes the operator with its arguments in', () => {
    expect(operatorChip({ op: 'crosses_above' })).toBe('Crosses above')
    expect(operatorChip({ op: 'within_pct', args: { pct: '0.5' } })).toBe('Is within 0.5 % of')
    expect(operatorChip({ op: 'rising', args: { n: 3 } })).toBe('Is rising for 3 candles')
    expect(operatorChip({ op: 'between', args: { low: '30', high: '70' } })).toBe(
      'Is between 30 and 70'
    )
    expect(operatorChip({ op: 'is', args: { name: 'bullish_engulfing' } })).toBe(
      'Is Bullish engulfing'
    )
    expect(operatorChip({ op: 'is', args: { name: 'long_buildup' } })).toBe('Is Long build-up')
  })

  it('writes a Greek with its underlying and its side (M9.10)', () => {
    const text = (operand: Clause['left']) => operandChips(operand).text
    expect(text({ opt: 'delta' })).toBe('Delta')
    expect(text({ opt: 'atm_delta', underlying: 'NIFTY', side: 'PE' })).toBe(
      'ATM delta (NIFTY put)'
    )
    expect(text({ opt: 'atm_vega', underlying: 'self', side: 'CE' })).toBe('ATM vega (call)')
    expect(text({ opt: 'pcr', underlying: 'NIFTY' })).toBe('PCR (NIFTY)')
    expect(text({ opt: 'pcr', underlying: 'self' })).toBe('PCR')
  })

  it('writes what an open interest change is measured from (M9.9)', () => {
    const text = (operand: Clause['left']) => operandChips(operand).text
    expect(operandChips({ oi: 'oi_change_pct', window: { kind: 'day' } })).toEqual({
      tf: null,
      text: "OI change % (since yesterday's close)",
      at: null,
    })
    expect(text({ oi: 'oi_change', window: { kind: 'open' } })).toBe('OI change (since the open)')
    expect(text({ oi: 'buildup', window: { kind: 'minutes', n: 30 } })).toBe(
      'OI build-up (last 30 min)'
    )
    expect(operandChips({ oi: 'buildup', window: { kind: 'candles', n: 3 }, tf: 5 })).toEqual({
      tf: '5 min',
      text: 'OI build-up (3 candles)',
      at: null,
    })
    const near = { opt: 'atm_oi_change', underlying: 'NIFTY', side: 'PE' as const }
    expect(text({ ...near, strikes: 0, window: { kind: 'open' } })).toBe(
      'ATM OI change (NIFTY put, since the open)'
    )
    expect(text({ ...near, strikes: 1, window: { kind: 'minutes', n: 15 } })).toBe(
      'ATM OI change (NIFTY put, 1 strike each side, last 15 min)'
    )
    expect(text({ ...near, strikes: 2, window: { kind: 'open' } })).toContain('2 strikes each side')
  })

  it('writes the rollover as the one figure it is (M9.9)', () => {
    const line: Clause = {
      id: 'c1',
      on: true,
      left: { oi: 'rollover' },
      op: 'gte',
      right: { num: '40' },
    }
    expect(operandChips(line.left)).toEqual({ tf: null, text: 'Rollover', at: null })
    expect(clauseSentence(line)).toBe('Rollover is at or above 40')
  })

  it('writes a share of the F&O stocks as the percent it is (M9.9)', () => {
    expect(operandChips({ breadth: 'above_vwap' })).toEqual({
      tf: null,
      text: '% of F&O stocks above VWAP',
      at: null,
    })
    expect(
      clauseSentence({
        id: 'c1',
        on: true,
        left: { breadth: 'long_buildup' },
        op: 'gt',
        right: { breadth: 'short_buildup' },
      })
    ).toBe('% of F&O stocks in long build-up is above % of F&O stocks in short build-up')
  })

  it('writes days to an ex-date with its kind, and days to an expiry (M9.13)', () => {
    expect(operandChips({ event: 'ex_days', kind: 'dividend' })).toEqual({
      tf: null,
      text: 'Days to ex-date (Dividend)',
      at: null,
    })
    expect(operandChips({ event: 'ex_days', kind: 'any' }).text).toBe('Days to ex-date')
    expect(operandChips({ event: 'ex_days' }).text).toBe('Days to ex-date')
    expect(operandChips({ event: 'expiry_days' }).text).toBe('Days to expiry')
    expect(
      clauseSentence({
        id: 'c1',
        on: true,
        left: { event: 'ex_days', kind: 'bonus' },
        op: 'lte',
        right: { num: '2' },
      })
    ).toBe('Days to ex-date (Bonus) is at or below 2')
  })

  it('reads a whole clause as one sentence for a screen reader', () => {
    expect(clauseSentence(cross)).toBe('15 min EMA 20 crosses above 15 min EMA 50')
  })

  it('keeps "is not" out of the operators: it lives in the list as "is at or below"', () => {
    expect(OPERATORS.map((operator) => operator.label)).toContain('Is at or below')
    expect(OPERATORS.some((operator) => /\bnot\b/i.test(operator.label))).toBe(false)
  })

  it('offers only indicators the catalogue knows, each with an output', () => {
    for (const indicator of INDICATORS) expect(indicator.outs.length).toBeGreaterThan(0)
  })
})
