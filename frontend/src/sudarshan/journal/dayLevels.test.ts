import { describe, expect, it } from 'vitest'
import { boxesOf, parseShare, readBoxes, sayWords, spokenWords, WORDS } from './dayLevels'
import type { DayLevels } from './types'

const NONE: DayLevels = {
  loss_paise: null,
  profit_paise: null,
  giveback_pct: null,
  giveback_floor_paise: null,
  version: 1,
  spoken: [],
}

describe('dayLevels', () => {
  it('starts the boxes from what is set, empty when nothing is', () => {
    expect(boxesOf(NONE)).toEqual({ loss: '', profit: '', share: '', floor: '' })
    expect(
      boxesOf({ ...NONE, loss_paise: 500_000, giveback_pct: 40, giveback_floor_paise: 300_050 })
    ).toEqual({ loss: '5000', profit: '', share: '40', floor: '3000.50' })
  })

  it('sends only what changed, a cleared box as null', () => {
    const set = { ...NONE, loss_paise: 500_000, profit_paise: 400_000 }
    const read = readBoxes({ loss: '5,000', profit: '', share: '', floor: '' }, set)
    expect(read).toEqual({ change: { profit_paise: null }, problems: {} })
    expect(
      readBoxes({ loss: '₹7,500.50', profit: '4000', share: '', floor: '' }, set).change
    ).toEqual({
      loss_paise: 750_050,
    })
  })

  it('refuses an amount under one rupee, a sign, and a share outside 1 to 99', () => {
    const boxes = { loss: '-5000', profit: '0.50', share: '100', floor: 'x' }
    expect(readBoxes(boxes, NONE).problems).toEqual({
      loss: WORDS.amount,
      profit: WORDS.amount,
      share: WORDS.share,
      floor: WORDS.amount,
    })
    expect(parseShare('0')).toEqual({ pct: null, valid: false })
    expect(parseShare(' 40% ')).toEqual({ pct: 40, valid: true })
  })

  it('asks for both gave-back boxes or neither, under the empty one', () => {
    expect(readBoxes({ loss: '', profit: '', share: '40', floor: '' }, NONE).problems).toEqual({
      floor: WORDS.both,
    })
    expect(readBoxes({ loss: '', profit: '', share: '', floor: '3000' }, NONE).problems).toEqual({
      share: WORDS.both,
    })
    expect(readBoxes({ loss: '', profit: '', share: '40', floor: '3000' }, NONE)).toEqual({
      change: { giveback_pct: 40, giveback_floor_paise: 300_000 },
      problems: {},
    })
  })

  it('says what each level will say, with its sign, and nothing for an empty box', () => {
    const boxes = { loss: '5000', profit: '4,000', share: '40', floor: '3000' }
    expect(sayWords('loss', boxes)).toBe(
      'Will say: "Today\'s P&L reached −₹5,000.00 (your loss level)", with the time and the figure then.'
    )
    expect(sayWords('profit', boxes)).toContain('+₹4,000.00 (your profit level)')
    expect(sayWords('giveback', boxes)).toBe(
      'Will say: "Today\'s P&L gave back 40% of its best", once the best has passed ₹3,000.00.'
    )
    expect(sayWords('loss', { ...boxes, loss: '' })).toBeNull()
    expect(sayWords('giveback', { ...boxes, floor: '' })).toBeNull()
  })

  it('says which levels have spoken today', () => {
    expect(spokenWords([])).toBeNull()
    expect(spokenWords(['loss'])).toBe(
      'The loss level has spoken today. It speaks again today only if you move it further out.'
    )
    expect(spokenWords(['loss', 'giveback'])).toContain(
      'The loss level and gave-back level have spoken today. Each speaks'
    )
  })
})
