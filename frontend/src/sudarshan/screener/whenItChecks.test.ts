import { describe, expect, it } from 'vitest'
import { SPEC } from '@/test/screener'
import { ONCE_A_DAY, RUN_TIMEFRAMES, TIMEFRAMES } from './catalog'
import { runWords, startTf } from './ScreenEditor'
import type { ScreenSpec } from './types'
import { whenOf } from './WidgetSheet'

const once = (on: (typeof ONCE_A_DAY)[number]['id']): ScreenSpec['run'] => ({ on })

describe('when a screen checks (M9.14)', () => {
  it('offers every candle size and the three checks of a day, in their order', () => {
    expect(RUN_TIMEFRAMES).toEqual([1, 2, 3, 5, 10, 15, 20, 30, 60, 120, 240])
    expect(TIMEFRAMES).toEqual([...RUN_TIMEFRAMES, 'D', 'W'])
    expect(ONCE_A_DAY.map((each) => each.label)).toEqual([
      'Market open',
      'Market close',
      'After the close',
    ])
  })

  it('says that a size which does not divide the day ends on a shorter candle', () => {
    for (const tf of [1, 3, 5, 15] as const) {
      expect(runWords({ on: 'close', tf })).toBe(`Each ${tf}-min candle close`)
    }
    for (const tf of [2, 10, 20, 30, 60, 120, 240] as const) {
      expect(runWords({ on: 'close', tf })).toBe(
        `Each ${tf}-min candle close, from 09:15; the day's last candle can be shorter, and its check says so`
      )
    }
  })

  it('words the checks that come once a day, and starts a new line on what each one judges', () => {
    expect(runWords(once('market_open'))).toBe(
      "Once a day at market open (09:16), on the day's first minute"
    )
    expect(runWords(once('market_close'))).toBe(
      'Once a day at market close, on the finished day, as soon as its last prices are in'
    )
    expect(runWords(once('after_close'))).toBe('After the close (16:05)')
    expect(ONCE_A_DAY.map((each) => startTf(once(each.id)))).toEqual([1, 'D', 'D'])
    expect(startTf({ on: 'close', tf: 240 })).toBe(240)
  })

  it('marks neither choice of a day-only card as chosen at market open or close', () => {
    const of = (run: ScreenSpec['run']) => whenOf({ ...SPEC, run })
    expect(of({ on: 'close', tf: 20 })).toBe('during_day')
    expect(of(once('after_close'))).toBe('after_close')
    expect(of(once('market_open'))).toBeNull()
    expect(of(once('market_close'))).toBeNull()
  })
})
