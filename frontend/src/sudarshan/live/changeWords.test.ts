/** v0.26.0: the words for whose change a screen shows while the market is shut. */
import { describe, expect, it } from 'vitest'
import { changeWords, listChangeWords } from './changeWords'

describe('whose change the tiles show', () => {
  const tile = (label: string, session: string | null, open: boolean | null = false) => ({
    label,
    session,
    open,
  })

  it.each([
    [
      'one session, named',
      [tile('A', '2026-11-17'), tile('B', '2026-11-17')],
      false,
      'change on Tue 17 Nov',
    ],
    [
      'two sessions',
      [tile('A', '2026-11-17'), tile('B', '2026-11-16')],
      false,
      'change in the last session',
    ],
    ['a day not known', [tile('A', 'before:2026-11-17')], false, 'change in the last session'],
    ['nothing known', [tile('A', null)], false, 'change in the last session'],
    ['the pre-open, all moved', [tile('A', '2026-11-17')], true, null],
    ['the pre-open, none moved', [tile('A', '2026-11-16')], true, 'change on Mon 16 Nov'],
    [
      'the pre-open, some moved',
      [tile('A', '2026-11-17'), tile('B', '2026-11-16')],
      true,
      'B: change on Mon 16 Nov',
    ],
    ['an open exchange', [tile('A', '2026-11-17', true)], false, null],
    ['no tile', [], false, null],
  ] as const)('%s', (_name, tiles, preOpen, expected) => {
    expect(changeWords([...tiles], '2026-11-17', preOpen)).toBe(expected)
  })
})

describe("whose change a list's rows show", () => {
  it("names the day only when it is every row's", () => {
    expect(listChangeWords(['2026-12-17', '2026-12-17'])).toBe('change on Thu 17 Dec')
    expect(listChangeWords(['2026-12-17', '2026-12-18'])).toBeNull()
    expect(listChangeWords(['2026-12-17', null])).toBeNull()
    expect(listChangeWords([null])).toBeNull()
    expect(listChangeWords([])).toBeNull()
  })
})
