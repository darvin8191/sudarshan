/**
 * SUDARSHAN M8.2 (v0.25.0): whether the trader picked a pane's product with its switch, for the
 * segment shown. A ticket opened with One-Click off keeps such a pick; a pane showing its first
 * product by default opens the ticket with the app's ticket rule instead.
 */
import { describe, expect, it } from 'vitest'
import { TradingTerminal } from './terminal'

/** The getter on a pane whose saved product and shown segment are given; no chart is built. */
const picked = (saved: string | null, productOptions: string[] | null) =>
  TradingTerminal.prototype.productPicked.call({
    sym: productOptions ? { productOptions } : null,
    lsGet: (key: string) => (key === 'product' ? saved : null),
  } as unknown as TradingTerminal)

describe('productPicked', () => {
  it('is true for a product the switch saved that the segment shown takes', () => {
    expect(picked('NRML', ['MIS', 'NRML'])).toBe(true)
    expect(picked('MIS', ['MIS', 'NRML'])).toBe(true)
    expect(picked('CNC', ['MIS', 'CNC'])).toBe(true)
  })

  it('is false for a pane never switched, a pick for another segment, or no instrument', () => {
    expect(picked(null, ['MIS', 'NRML'])).toBe(false)
    expect(picked('NRML', ['MIS', 'CNC'])).toBe(false)
    expect(picked('NRML', null)).toBe(false)
  })
})
