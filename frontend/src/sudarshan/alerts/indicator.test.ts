/**
 * What the form sends and refuses for an indicator alert (M10.2 type 3) against the alert
 * service's own vectors: the `typed` group of sudarshan/alerts/tests/vectors/indicators.json,
 * which test_market_indicator_alerts.py runs on the Python side.
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { INDICATOR, type IndicatorForm, indicatorParams, indicatorProblems } from './indicator'

interface Case {
  id: string
  own: Partial<IndicatorForm>
  params?: object
  refused?: Record<string, string>
}
const VECTORS = JSON.parse(
  readFileSync(
    join(process.cwd(), '..', 'sudarshan', 'alerts', 'tests', 'vectors', 'indicators.json'),
    'utf-8'
  )
) as { typed: Case[] }

const form = (own: Partial<IndicatorForm>): IndicatorForm => ({ ...INDICATOR.blank, ...own })

describe('the typed vectors', () => {
  it('holds every case the service holds', () => {
    expect(VECTORS.typed.length).toBeGreaterThanOrEqual(16)
  })
  for (const { id, own, params, refused } of VECTORS.typed) {
    it(`${id}: ${JSON.stringify(own)}`, () => {
      expect(indicatorProblems(form(own))).toEqual(refused ?? {})
      if (params) expect(indicatorParams(form(own))).toEqual(params)
    })
  }
})

describe('while a figure is being typed', () => {
  it('does not refuse a start that more digits can still mend', () => {
    expect(indicatorProblems(form({ what: 'rsi', rsi: '1' }), 'length')).toEqual({})
    expect(indicatorProblems(form({ what: 'rsi', rsi: '1' }))).toHaveProperty('length')
    expect(indicatorProblems(form({ length: '' }), 'length')).toEqual({})
    expect(indicatorProblems(form({ what: 'rsi', level: '0' }), 'level')).toEqual({})
    // 2 on its way to 21, beside a first EMA of 9
    expect(indicatorProblems(form({ what: 'ema_ema', slow: '2' }), 'slow')).toEqual({})
    expect(indicatorProblems(form({ what: 'ema_ema', slow: '2' }))).toHaveProperty('length')
  })

  it('refuses at once what no more digits can mend', () => {
    expect(indicatorProblems(form({ length: '20a' }), 'length')).toHaveProperty('length')
    expect(indicatorProblems(form({ length: '250' }), 'length')).toHaveProperty('length')
    expect(indicatorProblems(form({ what: 'rsi', level: '120' }), 'level')).toHaveProperty('level')
  })
})

describe('its part of the form', () => {
  it('opens on the price above the EMA of 20 on 15-minute candles, at the close', () => {
    expect(INDICATOR.params(INDICATOR.blank)).toEqual({
      what: 'price_ema',
      direction: 'above',
      length: 20,
    })
    expect(INDICATOR.start).toEqual({ frequency: 'at_close', candle: 15, cooldown: 0 })
    expect(INDICATOR.candles?.map((each) => each.value)).toEqual([5, 15, 60, 'day'])
    expect(INDICATOR.frequencies?.map((each) => each.value)).toEqual(['at_close', 'once'])
  })

  it('opens an edit on the alert’s own figures, and sends them back as they were', () => {
    for (const { params } of VECTORS.typed) {
      if (!params) continue
      expect(INDICATOR.params(INDICATOR.from(params as never))).toEqual(params)
    }
  })

  it('marks only the fields on the screen, and names the first one that is wrong', () => {
    expect(INDICATOR.shown(form({ what: 'price_ema' }))).toEqual(['what', 'direction', 'length'])
    expect(INDICATOR.shown(form({ what: 'ema_ema' }))).toContain('slow')
    expect(INDICATOR.shown(form({ what: 'rsi' }))).toContain('level')
    expect(INDICATOR.problem(form({ what: 'rsi', level: '100' }))).toEqual({
      field: 'level',
      text: 'Enter the RSI level, from 1 to 99.',
    })
    expect(INDICATOR.problem(INDICATOR.blank)).toBeNull()
  })
})
