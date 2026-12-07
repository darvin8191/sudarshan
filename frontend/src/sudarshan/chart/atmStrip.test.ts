/** The strip's rule (M4.15, N13.1) against its golden vectors. */
import { describe, expect, it } from 'vitest'
import { atmStrike } from '@/sudarshan/options/window'
import { movedWords, stripChain, stripExpiry, stripStrike } from './atmStrip'
import vectors from './atmStrip.vectors.json'

const ladders = vectors.ladders as Record<string, number[]>

describe('the golden vectors', () => {
  for (const each of vectors.cases) {
    it(each.name, () => {
      expect(stripStrike(ladders[each.ladder], each.spot, each.current)).toBe(each.show)
    })
  }

  it('no strikes is nothing', () => {
    expect(stripStrike([], 25_912.4, null)).toBeNull()
    expect(stripStrike([], 25_912.4, 25_900)).toBeNull()
  })

  it('would fail on a plain nearest-strike rule: 25,921 after a move to 25,950 stays on 25,950', () => {
    // The nearest strike to 25,921 is 25,900: the rule that only asks for the nearest flicks back.
    expect(atmStrike(25_921, ladders.fifty)).toBe(25_900)
    expect(stripStrike(ladders.fifty, 25_921, 25_950)).toBe(25_950)
  })

  it('an index walking across a boundary and wobbling there moves the strip once', () => {
    const path = [25_910, 25_924, 25_926, 25_924, 25_928, 25_931, 25_924, 25_927, 25_922, 25_929]
    let shown: number | null = null
    const seen: number[] = []
    for (const spot of path) {
      shown = stripStrike(ladders.fifty, spot, shown)
      if (shown !== null && seen[seen.length - 1] !== shown) seen.push(shown)
    }
    expect(seen).toEqual([25_900, 25_950])
  })
})

describe('which charts have a strip', () => {
  it("an index's own chain, and an index future's underlying", () => {
    expect(stripChain('NIFTY', 'NSE_INDEX')).toEqual({
      exchange: 'NFO',
      underlying: 'NIFTY',
      future: false,
    })
    expect(stripChain('sensex', 'bse_index')).toEqual({
      exchange: 'BFO',
      underlying: 'SENSEX',
      future: false,
    })
    expect(stripChain('BANKNIFTY29DEC26FUT', 'NFO')).toEqual({
      exchange: 'NFO',
      underlying: 'BANKNIFTY',
      future: true,
    })
  })

  it('nothing for a share, an option, a stock future or an index with no options here', () => {
    expect(stripChain('RELIANCE', 'NSE')).toBeNull()
    expect(stripChain('NIFTY', 'NSE')).toBeNull()
    expect(stripChain('NIFTY17NOV2625900CE', 'NFO')).toBeNull()
    expect(stripChain('RELIANCE29DEC26FUT', 'NFO')).toBeNull()
    expect(stripChain('INDIAVIX', 'NSE_INDEX')).toBeNull()
    expect(stripChain('SENSEX', 'NSE_INDEX')).toBeNull()
    expect(stripChain('NIFTY29DEC26FUT', 'BFO')).toBeNull()
  })
})

describe('words and the expiry', () => {
  it('says where the money moved and when, in India', () => {
    expect(movedWords(25_950, Date.UTC(2026, 11, 7, 5, 32, 10))).toBe(
      'ATM moved to 25,950 at 11:02'
    )
  })

  it('takes the nearest expiry still trading, and the next once the first has stopped', () => {
    const expiries = [
      { date: '2026-12-15', stops_at: 2000 },
      { date: '2026-12-08', stops_at: 1000 },
    ]
    expect(stripExpiry(expiries, 999)?.date).toBe('2026-12-08')
    expect(stripExpiry(expiries, 1000)?.date).toBe('2026-12-15')
    expect(stripExpiry(expiries, 2000)).toBeNull()
  })
})
