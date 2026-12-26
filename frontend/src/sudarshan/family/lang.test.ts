// The words of the family's newer screens in each language: every column there, the same facts in
// each, Gujarati written in Gujarati, Hinglish in Latin letters and in one voice, no icon, and none
// of the words the platform never shows.
import { describe, expect, it } from 'vitest'
import { LANGUAGES, LINES, wording } from './lang'
import type { Language } from './types'

const ROWS = Object.entries(LINES)
const facts = (line: string) => [...line.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort()
const BANNED =
  /\b(HTTP|error code|exception|token|paper|virtual|arm|armed|arming|null|undefined)\b/i
/** Kept in English on purpose: the brand's own words and the terms every Indian app writes so. */
const LATIN_OK = /^(OI|PCR|CE|PE|LTP|P&L)$/
/** Lines whose Hinglish is the English one: the menu's own names and the words of trading. */
const KEPT = new Set([
  ...['menuDashboard', 'menuPositions', 'menuHoldings', 'menuWatchlist', 'menuOrders'],
  ...['menuTrades', 'menuPortfolio', 'menuChart', 'menuChain', 'menuScans', 'menuJournal'],
  ...['menuGoals', 'menuSettings', 'menuMore', 'chartLine', 'chartCandles', 'chartReading'],
  ...['chainIndices', 'chainExpiries', 'chainCalls', 'chainPuts', 'chainStrike', 'chainOi'],
  ...['journalCharges', 'journalOneTrade', 'journalManyTrades', 'regimeBull', 'regimeBear'],
  ...['regimeNeutral', 'fundsTitle', 'fundsCash'],
])
/** Another spelling of a word the lines already have, or the "tum" of a friend (family_testkit.py
 *  holds the bot's lines to the same). */
const SLIPS =
  /\b(ye|me|isme|usme|use|fir|nahin|nhi|nai|he|tum|tumhar\w*|tera|teri|karo|dekho|bhejo|kholo|likho|dabao|karen|dekhen|bhejen|kholen|likhen|dabayen|bhaav|pls|plz|yaar|bhai)\b/i

describe('the words of the newer family screens', () => {
  it.each(ROWS)('%s is in every language, with the same facts', (key, [en, gu, hi]) => {
    for (const line of [en, gu, hi]) {
      expect(line.trim()).toBe(line)
      expect(facts(line)).toEqual(facts(en))
      expect(line).not.toMatch(BANNED)
      expect(line).not.toMatch(/\p{Extended_Pictographic}/u)
    }
    if (!LATIN_OK.test(en)) expect(gu).toMatch(/[઀-૿]/)
    expect(hi).not.toMatch(/[^\p{Script=Latin}\p{Script=Common}]/u)
    expect(hi).not.toMatch(SLIPS)
    expect(hi === en).toBe(KEPT.has(key))
  })

  it('answers in the language asked for, and in English where none is known', () => {
    expect(wording('gu')('ownTitle')).toBe(LINES.ownTitle[1])
    expect(wording('hi')('ownTitle')).toBe('Meri list')
    expect(wording('en')('ownTitle')).toBe('My list')
    expect(wording(undefined)('ownTitle')).toBe('My list')
    // a server a release ahead of the page this phone kept
    expect(wording('mr' as Language)('ownTitle')).toBe('My list')
  })

  it('has a column for each language a member can choose, by its own name', () => {
    expect(LANGUAGES.map((each) => each.value)).toEqual(['en', 'gu', 'hi'])
    expect(LANGUAGES.map((each) => each.label)).toEqual(['English', 'ગુજરાતી', 'Hinglish'])
    for (const [column, { value }] of LANGUAGES.entries())
      expect(wording(value)('goalOneMonth')).toBe(LINES.goalOneMonth[column])
  })

  it('puts the facts in, and leaves a fact it was not given as it stands', () => {
    expect(wording('en')('ownFull', { most: 10 })).toContain('holds 10 symbols')
    expect(wording('hi')('ownFull', { most: 10 })).toBe(
      'Aapki list mein 10 symbols hain. Naya add karne ke liye ek hata dein.'
    )
    expect(wording('en')('ownFull', {})).toContain('{most}')
  })
})
