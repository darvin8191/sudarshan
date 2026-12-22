import { beforeEach, describe, expect, it } from 'vitest'
import {
  beginSends,
  exitMark,
  isHeld,
  noteExitBook,
  resetSentForTests,
  sentMarksNow,
  settleSends,
} from '@/sudarshan/books/sent'
import { bookForHolds, forgetHalf, isHalf, noteHalf, resetHalvesForTests } from './halves'

const NOW = Date.UTC(2026, 10, 16, 5, 12, 6)
const ID = 'NFO:NIFTY17NOV2625900CE:MIS'
const target = {
  id: ID,
  was: 130,
  exchange: 'NFO',
  symbol: 'NIFTY17NOV2625900CE',
  product: 'MIS',
}
const held = () => isHeld(exitMark(sentMarksNow(), false, ID))
const book = (quantity: number, at: number) =>
  noteExitBook(false, bookForHolds(false, [{ id: ID, quantity }], at), at, at)

beforeEach(() => {
  resetSentForTests()
  resetHalvesForTests()
})

function sendHalf() {
  noteHalf(false, ID, { was: 130, quantity: 65 }, NOW)
  const batch = beginSends('exit', false, [target], NOW)
  settleSends(batch, 'sent', NOW + 300, 'B1')
}

describe('an Exit half and the app’s exit hold', () => {
  it('lets the rest go the moment the book shows half is left', () => {
    sendHalf()
    book(130, NOW + 500)
    expect(held()).toBe(true)
    book(65, NOW + 900)
    expect(held()).toBe(false)
    expect(isHalf(false, ID)).toBe(false)
  })

  it('without it the rest would be held as an exit still working', () => {
    sendHalf()
    noteExitBook(false, [{ id: ID, quantity: 65 }], NOW + 900, NOW + 900)
    expect(held()).toBe(true)
  })

  it('keeps holding while the half is only part filled', () => {
    noteHalf(false, ID, { was: 260, quantity: 130 }, NOW)
    settleSends(beginSends('exit', false, [{ ...target, was: 260 }], NOW), 'sent', NOW + 300, 'B1')
    book(195, NOW + 900)
    expect(held()).toBe(true)
    book(130, NOW + 1_500)
    expect(held()).toBe(false)
  })

  it('learns nothing from a book asked for before it went, or from the other book', () => {
    sendHalf()
    expect(bookForHolds(false, [{ id: ID, quantity: 65 }], NOW - 1)[0].quantity).toBe(65)
    expect(bookForHolds(true, [{ id: ID, quantity: 65 }], NOW + 900)[0].quantity).toBe(65)
    expect(isHalf(false, ID)).toBe(true)
  })

  it('is over when the position is flat or has turned, too', () => {
    sendHalf()
    expect(bookForHolds(false, [{ id: ID, quantity: -65 }], NOW + 900)[0].quantity).toBe(0)
    sendHalf()
    expect(bookForHolds(false, [{ id: ID, quantity: 0 }], NOW + 900)[0].quantity).toBe(0)
    expect(isHalf(false, ID)).toBe(false)
  })

  it('works for a position held short', () => {
    noteHalf(false, ID, { was: -130, quantity: 65 }, NOW)
    expect(bookForHolds(false, [{ id: ID, quantity: -130 }], NOW + 900)[0].quantity).toBe(-130)
    expect(bookForHolds(false, [{ id: ID, quantity: -65 }], NOW + 900)[0].quantity).toBe(0)
  })

  it('leaves the other rows as they are, and is forgotten on a refusal', () => {
    sendHalf()
    const other = { id: 'NFO:NIFTY17NOV2625900PE:MIS', quantity: 65 }
    expect(bookForHolds(false, [other], NOW + 900)).toEqual([other])
    forgetHalf(false, ID)
    expect(bookForHolds(false, [{ id: ID, quantity: 65 }], NOW + 900)[0].quantity).toBe(65)
  })
})
