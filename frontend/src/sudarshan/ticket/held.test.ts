/**
 * The ticket's held rule for a screen with no sheet before its ticket (v0.25.0, `heldTicket`): the
 * wide option chain and the terminal open a held contract in its product, saying so, and a fresh
 * order with the ticket's own rule (or the screen's own pick).
 */
import { beforeEach, describe, expect, it } from 'vitest'
import type { Position } from '@/types/trading'
import { type HeldBook, heldMarks, heldTicket, holdingOf } from './held'
import { rememberProduct } from './productPref'

const CE = 'NIFTY22DEC2625900CE'
const row = (symbol: string, product: string, quantity: number) =>
  ({ symbol, exchange: 'NFO', product, quantity }) as unknown as Position
const book = (rows: Position[], unread: HeldBook['unread'] = false): HeldBook => ({
  marks: heldMarks(rows),
  unread,
})

beforeEach(() => {
  localStorage.clear()
})

describe('heldTicket', () => {
  it('does not say that shares sold out of the holdings are held (E61)', () => {
    const share = (product: string, quantity: number) => ({
      ...row('GOLDBEES', product, quantity),
      exchange: 'NSE',
    })
    expect(heldMarks([share('CNC', -40)]).size).toBe(0)
    expect(heldTicket(book([share('CNC', -40), share('MIS', 10)]), 'GOLDBEES', 'NSE')).toEqual({
      product: 'MIS',
      note: 'You hold +10 (MIS): its ticket opens in MIS.',
    })
  })

  it('opens a contract held in one product in that product, and says so', () => {
    expect(heldTicket(book([row(CE, 'NRML', 65)]), CE, 'NFO')).toEqual({
      product: 'NRML',
      note: 'You hold +65 (NRML): its ticket opens in NRML.',
    })
  })

  it('opens one not held with the ticket rule: the last pick for the segment, else MIS', () => {
    expect(heldTicket(book([row('NIFTY22DEC2626000CE', 'NRML', -65)]), CE, 'NFO')).toEqual({
      product: 'MIS',
      note: undefined,
    })
    rememberProduct('NFO', 'NRML')
    expect(heldTicket(book([]), CE, 'NFO').product).toBe('NRML')
    // A share opens on delivery the first time.
    expect(heldTicket(book([]), 'INFY', 'NSE').product).toBe('CNC')
  })

  it('a held contract opens in its product whatever the screen picked; one not held, the pick', () => {
    expect(heldTicket(book([row(CE, 'MIS', -130)]), CE, 'NFO', 'NRML')).toEqual({
      product: 'MIS',
      note: 'You hold −130 (MIS): its ticket opens in MIS.',
    })
    expect(heldTicket(book([]), CE, 'NFO', 'NRML').product).toBe('NRML')
  })

  it('held in two products: opens as a fresh order does, names both and the pick, says to check', () => {
    const both = book([row(CE, 'MIS', 130), row(CE, 'NRML', -65)])
    expect(heldTicket(both, CE, 'NFO')).toEqual({
      product: 'MIS',
      note: 'You hold +130 (MIS) and −65 (NRML): its ticket opens in MIS as usual, so check the product.',
    })
    expect(heldTicket(both, CE, 'NFO', 'NRML')).toEqual({
      product: 'NRML',
      note: 'You hold +130 (MIS) and −65 (NRML): its ticket opens in NRML, as picked, so check the product.',
    })
  })

  it('says what is not known while the positions are read, or could not be', () => {
    expect(heldTicket(book([], 'reading'), CE, 'NFO')).toEqual({
      product: 'MIS',
      note: 'Your positions are still being read, so check the product in the ticket.',
    })
    expect(heldTicket(book([], true), CE, 'NFO').note).toBe(
      'Your positions could not be read just now, so check the product in the ticket.'
    )
  })

  it('under no book, the fresh product and no line', () => {
    expect(heldTicket(null, CE, 'NFO')).toEqual({ product: 'MIS', note: undefined })
    // An exchange that takes no orders here: the ticket keeps its own default.
    expect(heldTicket(null, 'NIFTY', 'NSE_INDEX')).toEqual({ product: undefined, note: undefined })
  })
})

/** E52: what an order from the option chain's own ticket closes, for the margin line. */
describe('holdingOf', () => {
  const order = (over: Partial<Record<'symbol' | 'exchange' | 'product', string>> = {}) => ({
    symbol: CE,
    exchange: 'NFO',
    product: 'NRML',
    ...over,
  })

  it('is the position in the order’s own product, and never one in another', () => {
    const both = book([row(CE, 'NRML', 65), row(CE, 'MIS', -130)])
    expect(holdingOf(both, order())).toMatchObject({ held: 65, product: 'NRML', exchange: 'NFO' })
    expect(holdingOf(both, order({ product: 'mis' }))).toMatchObject({ held: -130 })
    expect(holdingOf(book([row(CE, 'NRML', 65)]), order({ product: 'MIS' }))).toBeUndefined()
    expect(holdingOf(both, order({ exchange: 'BFO' }))).toBeUndefined()
  })

  it('is not known without the positions, or while they are read or could not be', () => {
    const held = [row(CE, 'NRML', 65)]
    expect(holdingOf(null, order())).toBeUndefined()
    expect(holdingOf(book(held, 'reading'), order())).toBeUndefined()
    expect(holdingOf(book(held, true), order())).toBeUndefined()
    expect(holdingOf(book([]), order())).toBeUndefined()
  })

  it('names a sold leg of the same underlying, and says that waiting exits are not known', () => {
    const PE = 'NIFTY22DEC2625900PE'
    const alone = holdingOf(book([row(CE, 'NRML', 65), row(PE, 'NRML', 65)]), order())
    expect(alone?.beside).toEqual({ resting: null, sold: null })
    const spread = holdingOf(book([row(CE, 'NRML', 65), row(PE, 'NRML', -65)]), order())
    expect(spread?.beside).toEqual({ resting: null, sold: 'NIFTY' })
    const bank = 'BANKNIFTY29DEC2654000CE'
    const other = holdingOf(book([row(CE, 'NRML', 65), row(bank, 'NRML', -30)]), order())
    expect(other?.beside?.sold).toBeNull()
  })
})
