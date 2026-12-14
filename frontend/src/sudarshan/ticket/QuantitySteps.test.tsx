/**
 * SUDARSHAN M5.11 N17.4 (design F11): what a minus or a plus beside the ticket's quantity
 * leaves: one lot a step on a derivative, one share in cash, never below one.
 */
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@/test/test-utils'
import { QuantitySteps, steppedQuantity } from './QuantitySteps'

describe('the quantity steps (N17.4)', () => {
  it('steps one lot on a contract, in units as the order carries them', () => {
    expect(steppedQuantity(65, 65, 1)).toEqual({ quantity: 130, lots: 2 })
    expect(steppedQuantity(195, 65, -1)).toEqual({ quantity: 130, lots: 2 })
    expect(steppedQuantity(30, 30, 1)).toEqual({ quantity: 60, lots: 2 })
  })

  it('steps one share in cash', () => {
    expect(steppedQuantity(1234, 1, 1)).toEqual({ quantity: 1235, lots: 1235 })
    expect(steppedQuantity(1235, 1, -1)).toEqual({ quantity: 1234, lots: 1234 })
  })

  it('never goes below one lot or one share, from an empty box either', () => {
    expect(steppedQuantity(65, 65, -1)).toEqual({ quantity: 65, lots: 1 })
    expect(steppedQuantity(1, 1, -1)).toEqual({ quantity: 1, lots: 1 })
    expect(steppedQuantity(0, 65, -1)).toEqual({ quantity: 65, lots: 1 })
    expect(steppedQuantity(0, 65, 1)).toEqual({ quantity: 65, lots: 1 })
    expect(steppedQuantity(Number.NaN, 1, 1)).toEqual({ quantity: 1, lots: 1 })
  })

  it('steps from the nearest whole lot when the box is off the lot, and reads a bad lot size as 1', () => {
    expect(steppedQuantity(70, 75, 1)).toEqual({ quantity: 150, lots: 2 })
    expect(steppedQuantity(5, 0, 1)).toEqual({ quantity: 6, lots: 6 })
  })
})

// v0.24.0 phone review L7: the ticket's minus was a text hyphen beside a text plus, where the
// Modify sheet draws its steps with the Minus and Plus glyphs. Both are glyphs now, the same pair;
// their names and what they do are unchanged.
describe('the quantity steps as drawn (review L7)', () => {
  it('draws the Minus and Plus glyphs the Modify sheet uses, never a hyphen, and steps by one', () => {
    const onStep = vi.fn()
    render(
      <QuantitySteps unit="lot" onStep={onStep}>
        <input aria-label="Quantity" />
      </QuantitySteps>
    )
    const minus = screen.getByRole('button', { name: 'Lower the quantity by one lot' })
    const plus = screen.getByRole('button', { name: 'Raise the quantity by one lot' })
    expect(minus.querySelector('svg.lucide-minus')).not.toBeNull()
    expect(plus.querySelector('svg.lucide-plus')).not.toBeNull()
    expect(minus.textContent).toBe('')
    expect(plus.textContent).toBe('')
    fireEvent.click(minus)
    fireEvent.click(plus)
    expect(onStep.mock.calls).toEqual([[-1], [1]])
  })
})
