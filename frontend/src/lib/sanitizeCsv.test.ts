/**
 * A CSV cell of the books. On 29 Dec the Positions file wrote a loss as '-1234.50, which a
 * spreadsheet reads as text: the column's sum left every loss out and showed only the gains.
 */
import { describe, expect, it } from 'vitest'
import { sanitizeCSV } from './utils'

describe('sanitizeCSV', () => {
  it('leaves a loss a number, whether the book holds a number or its text', () => {
    expect(sanitizeCSV(-1234.5)).toBe('-1234.5')
    expect(sanitizeCSV('-1234.50')).toBe('-1234.50')
    expect(sanitizeCSV('+0.85')).toBe('+0.85')
    expect(sanitizeCSV(-0.0000001)).toBe('-1e-7')
    expect(sanitizeCSV(0)).toBe('0')
    expect(sanitizeCSV('260')).toBe('260')
  })

  it('still marks every text a spreadsheet would run', () => {
    expect(sanitizeCSV('=1+1')).toBe("'=1+1")
    expect(sanitizeCSV('@SUM(A1)')).toBe("'@SUM(A1)")
    expect(sanitizeCSV('+91x')).toBe("'+91x")
    expect(sanitizeCSV('-1+cmd|calc')).toBe("'-1+cmd|calc")
    expect(sanitizeCSV('-')).toBe("'-")
    expect(sanitizeCSV('-1.')).toBe("'-1.")
    expect(sanitizeCSV('--1')).toBe("'--1")
    expect(sanitizeCSV('-1\n=1+1')).toBe('"\'-1\n=1+1"')
  })

  it('keeps a marked text with a comma or a quote in one cell', () => {
    expect(sanitizeCSV('=HYPERLINK("http://a","b")')).toBe(`"'=HYPERLINK(""http://a"",""b"")"`)
    expect(sanitizeCSV('a,b')).toBe('"a,b"')
    expect(sanitizeCSV(null)).toBe('')
    expect(sanitizeCSV(undefined)).toBe('')
  })
})
