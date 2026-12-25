import { describe, expect, it } from 'vitest'
import type { IndexShares } from './api'
import { awaitedWords, crore, monthWords, netWords, weightsWords } from './words'

const at = (iso: string) => Date.parse(`${iso}+05:30`)

describe('the words of Market today', () => {
  it('says a net with its sign and unit, and never minus nothing', () => {
    expect(crore(-2534.31)).toBe('\u2212\u20b92,534 Cr')
    expect(crore(123456.7)).toBe('+\u20b91,23,457 Cr')
    expect([crore(-0.4), netWords(-0.4)]).toEqual(['\u20b90 Cr', 'Bought as much as sold'])
    expect([netWords(3), netWords(-3)]).toEqual(['Net bought', 'Net sold'])
  })

  it('says a session is not out yet in its own evening, and that it has not come after it', () => {
    expect(awaitedWords('2026-12-23', at('2026-12-23T18:20'))).toBe(
      'Wed 23 Dec is not out yet. The figures usually come in the evening.'
    )
    for (const later of ['2026-12-24T00:10', '2026-12-24T09:30', '2027-01-23T10:00'])
      expect(awaitedWords('2026-12-23', at(later))).toBe(
        'The figures of Wed 23 Dec have not come yet.'
      )
  })

  it('names the month and the weights a point rests on', () => {
    expect(monthWords('2026-04')).toBe('April 2026')
    const index = {
      label: 'NIFTY 50',
      weights: [{ symbol: 'HDFCBANK', weight: 11.09 }],
      weights_as_of: '2026-11-30',
      weights_from: "NSE Indices' factsheet",
    } as IndexShares
    expect(weightsWords(index)).toBe(
      "Weights of 30 Nov 2026 (NSE Indices' factsheet), so the points are close, not exact."
    )
    expect(weightsWords({ ...index, weights: [] })).toContain('points are not shown')
  })
})
