/** The missing-row rule against the vectors it shares with the server (v0.27.0). */
import { describe, expect, it } from 'vitest'
import vectors from '../../../../sudarshan/books/tests/vectors/row_overdue.json'
import { rowOverdue, SHOWS_WITHIN_MS } from './rowOverdue'

interface Case {
  name: string
  exchange: string
  listed: boolean
  fills: Array<[number | null, number | null]>
  overdue: boolean
}
const cases = vectors.cases as unknown as Case[]
const NOW = Date.parse('2026-10-27T11:00:00+05:30')
const fillsOf = (item: Case) =>
  item.fills.map(([filled, ago]) => ({ filled, at: ago === null ? null : NOW - ago * 1000 }))

describe('a positions row that is missing, not late', () => {
  it('waits as long as the server does', () => {
    expect(SHOWS_WITHIN_MS).toBe(vectors.shows_within_s * 1000)
    expect(cases.length).toBeGreaterThanOrEqual(11)
  })

  it.each(cases.map((item) => [item.name, item] as const))('%s', (_name, item) => {
    expect(rowOverdue(item.exchange, item.listed, fillsOf(item), NOW)).toBe(item.overdue)
  })

  it('with no clock, a fill and no row are never read as a position', () => {
    for (const item of cases) {
      const filled = item.fills.some(([quantity]) => (quantity ?? 0) > 0)
      const cash = item.exchange === 'NSE' || item.exchange === 'BSE'
      expect(rowOverdue(item.exchange, item.listed, fillsOf(item), null)).toBe(
        filled && !item.listed && !cash
      )
    }
  })
})
