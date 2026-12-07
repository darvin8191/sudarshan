/** The tickets a position's Stop, Target and Exit part open with (M5.20 N9.1): the pure rule. */
import { describe, expect, it } from 'vitest'
import {
  closingPrice,
  distanceUsed,
  isOption,
  outcome,
  type PositionOrder,
  partTicket,
  startDistance,
  stopLimitFor,
  stopTicket,
  targetTicket,
} from './positionOrders'
import vectors from './positionOrders.vectors.json'

type Case = (typeof vectors.cases)[number]

function ticketOf(vector: Case): PositionOrder | null {
  if (vector.kind === 'stop')
    return stopTicket(vector.position, vector.contract, vector.covered ?? 0)
  if (vector.kind === 'target')
    return targetTicket(vector.position, vector.contract, vector.covered ?? 0)
  return partTicket(vector.position, vector.contract, vector.ltp)
}

describe('position tickets: the golden vectors', () => {
  it.each(vectors.cases)('$name', (vector) => {
    const ticket = ticketOf(vector)
    expect(ticket).toEqual(vector.ticket)
    if (ticket === null || vector.outcomePaise === undefined) return
    const at = closingPrice(ticket)
    expect(at).not.toBeNull()
    expect(
      outcome(
        { quantity: ticket.quantity, price: at ?? 0 },
        vector.position.average_price,
        vector.position.quantity > 0
      )
    ).toBe(vector.outcomePaise)
  })
})

describe('a stop-limit never has its limit inside its trigger', () => {
  it("puts a short's BUY stop limit above its trigger (a rule that subtracted for both sides fails)", () => {
    const short = vectors.cases[1]
    const ticket = stopTicket(short.position, short.contract, 0)
    expect(ticket?.action).toBe('BUY')
    expect(ticket?.triggerPrice).toBe(132)
    expect(ticket?.price).toBe(133.35)
    expect(ticket?.price ?? 0).toBeGreaterThan(ticket?.triggerPrice ?? 0)
    // The same gap taken off, as for a sell, would have been 130.65.
    expect(ticket?.price).not.toBe(130.65)
    const long = stopTicket(vectors.cases[0].position, vectors.cases[0].contract, 0)
    expect(long?.price ?? 0).toBeLessThan(long?.triggerPrice ?? 0)
  })

  it('keeps the limit 1% past the trigger, at least 50 paise, on the tick and above zero', () => {
    expect(stopLimitFor(88, 'SELL', 0.05)).toBe(87.1)
    expect(stopLimitFor(132, 'BUY', 0.05)).toBe(133.35)
    expect(stopLimitFor(20, 'SELL', 0.05)).toBe(19.5)
    expect(stopLimitFor(20, 'BUY', 0.05)).toBe(20.5)
    expect(stopLimitFor(0.25, 'SELL', 0.05)).toBe(0.05)
    expect(stopLimitFor(300.1, 'SELL', 0.05)).toBe(297.05)
    for (const trigger of [0.05, 0.4, 7.35, 88, 412.65, 2500]) {
      expect(stopLimitFor(trigger, 'SELL', 0.05)).toBeGreaterThan(0)
      expect(stopLimitFor(trigger, 'SELL', 0.05)).toBeLessThanOrEqual(trigger)
      expect(stopLimitFor(trigger, 'BUY', 0.05)).toBeGreaterThan(trigger)
    }
  })
})

describe('where the distance starts', () => {
  it('is 20% for an option and 1% for a future or a share, unless one was used before', () => {
    expect(startDistance(true)).toBe(0.2)
    expect(startDistance(false)).toBe(0.01)
    expect(startDistance(true, 0.15)).toBe(0.15)
    expect(startDistance(true, 0)).toBe(0.2)
    expect(startDistance(false, 5)).toBe(0.01)
    expect(startDistance(false, Number.NaN)).toBe(0.01)
  })

  it('uses a remembered distance for the stop and the target alike', () => {
    const { position, contract } = vectors.cases[0]
    expect(stopTicket(position, contract, 0, { distance: 0.1 })?.triggerPrice).toBe(99)
    expect(targetTicket(position, contract, 0, { distance: 0.1 })?.price).toBe(121)
  })

  it('remembers how far a placed order stood from the average', () => {
    expect(distanceUsed(99, 110)).toBe(0.1)
    expect(distanceUsed(121, 110)).toBe(0.1)
    expect(distanceUsed(110, 110)).toBeNull()
    expect(distanceUsed(0, 110)).toBeNull()
  })
})

describe('what the rule refuses', () => {
  it('names an option by its strike and CE or PE on a derivatives exchange only', () => {
    expect(isOption('NIFTY10DEC2625900CE', 'NFO')).toBe(true)
    expect(isOption('VEDL25APR24292.5PE', 'NFO')).toBe(true)
    expect(isOption('NIFTY29DEC26FUT', 'NFO')).toBe(false)
    expect(isOption('RELIANCE', 'NSE')).toBe(false)
    expect(isOption('PE', 'NSE')).toBe(false)
  })

  it('offers nothing for a closed position or one with no average', () => {
    const { position, contract } = vectors.cases[0]
    expect(stopTicket({ ...position, quantity: 0 }, contract, 0)).toBeNull()
    expect(targetTicket({ ...position, average_price: 0 }, contract, 0)).toBeNull()
    expect(partTicket({ ...position, quantity: 0 }, contract, 100)).toBeNull()
  })

  it('offers whole lots only: a part of a lot left uncovered is no ticket', () => {
    const { position, contract } = vectors.cases[0]
    expect(stopTicket({ ...position, quantity: 130 }, contract, 100)).toBeNull()
    expect(stopTicket({ ...position, quantity: 195 }, contract, 100)?.quantity).toBe(65)
  })
})
