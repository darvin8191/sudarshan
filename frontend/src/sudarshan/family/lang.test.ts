// The two-language words of the family's newer screens: both columns there, the same facts in
// each, Gujarati written in Gujarati, no icon, and none of the words the platform never shows.
import { describe, expect, it } from 'vitest'
import { LINES, wording } from './lang'

const ROWS = Object.entries(LINES)
const facts = (line: string) => [...line.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort()
const BANNED =
  /\b(HTTP|error code|exception|token|paper|virtual|arm|armed|arming|null|undefined)\b/i
/** Kept in English on purpose: the brand's own words and the terms every Indian app writes so. */
const LATIN_OK = /^(OI|PCR|CE|PE|LTP|P&L)$/

describe('the words of the newer family screens', () => {
  it.each(ROWS)('%s is in both languages, with the same facts', (_key, [en, gu]) => {
    expect(en.trim()).toBe(en)
    expect(gu.trim()).toBe(gu)
    expect(facts(gu)).toEqual(facts(en))
    if (!LATIN_OK.test(en)) expect(gu).toMatch(/[઀-૿]/)
    for (const line of [en, gu]) {
      expect(line).not.toMatch(BANNED)
      expect(line).not.toMatch(/\p{Extended_Pictographic}/u)
    }
  })

  it('answers in the language asked for, and in English where none is known', () => {
    expect(wording('gu')('ownTitle')).toBe(LINES.ownTitle[1])
    expect(wording('en')('ownTitle')).toBe('My list')
    expect(wording(undefined)('ownTitle')).toBe('My list')
  })

  it('puts the facts in, and leaves a fact it was not given as it stands', () => {
    expect(wording('en')('ownFull', { most: 10 })).toContain('holds 10 symbols')
    expect(wording('en')('ownFull', {})).toContain('{most}')
  })
})
