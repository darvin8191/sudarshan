import { describe, expect, it } from 'vitest'
import { SentAgainst } from './stopOfTheRest'

const LEG = 'NFO:NIFTY29DEC2625900CE:MIS'

describe('whether an order leaves some of what is held the other way', () => {
  it.each([
    [130, 'SELL', 65, true],
    [130, 'SELL', 130, false], // all of it: nothing is left to look after
    [130, 'SELL', 195, false], // turned: the short it opens gets its own stop
    [130, 'BUY', 65, false], // it adds
    [0, 'SELL', 65, false], // it opens
    [-130, 'BUY', 65, true],
    [-65, 'BUY', 65, false],
  ] as const)('%i held, %s %i: %s', (held, action, quantity, leaves) => {
    expect(new SentAgainst().leavesSome(LEG, held, action, quantity)).toBe(leaves)
  })

  it('counts what it has sent while the book still shows the old figure', () => {
    const sent = new SentAgainst()
    expect(sent.leavesSome(LEG, 130, 'SELL', 65)).toBe(true)
    sent.note(LEG, 130, 'SELL', 65)
    expect(sent.leavesSome(LEG, 130, 'SELL', 65)).toBe(false) // the last lot
    expect(sent.leavesSome('another', 130, 'SELL', 65)).toBe(true)
  })

  it('but not what adds: refused a moment later, it is not there to be sold', () => {
    const sent = new SentAgainst()
    sent.note(LEG, 130, 'BUY', 65)
    expect(sent.leavesSome(LEG, 130, 'SELL', 65)).toBe(true)
    sent.note(LEG, 0, 'BUY', 130)
    expect(sent.leavesSome(LEG, 0, 'SELL', 65)).toBe(false) // it may open a short: it gets its stop
  })

  it.each([
    [130, 'SELL'],
    [-130, 'BUY'],
  ] as const)('%i closed: the next %s opens a position', (held, action) => {
    const sent = new SentAgainst()
    sent.closed(LEG, held)
    expect(sent.leavesSome(LEG, held, action, 65)).toBe(false)
  })

  it('and no longer once the book shows another', () => {
    const sent = new SentAgainst()
    sent.note(LEG, 195, 'SELL', 65)
    expect(sent.leavesSome(LEG, 130, 'SELL', 65)).toBe(true)
    sent.note(LEG, 130, 'SELL', 65)
    expect(sent.leavesSome(LEG, 65, 'SELL', 65)).toBe(false)
  })
})
