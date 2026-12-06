/**
 * A control that takes the finger with `touch-action: none` takes its touch moves too (v0.21.0
 * polish). A move left to the browser lets it start a fling that scrolls nothing, and the next
 * tap goes to stopping the fling instead of to the button under it.
 */
import { describe, expect, it } from 'vitest'
import { holdTouchMoves } from './touchHold'

/** A touch move dispatched on `on`; true when something took it. */
function moved(on: Element, cancelable = true): boolean {
  const event = new Event('touchmove', { bubbles: true, cancelable })
  on.dispatchEvent(event)
  return event.defaultPrevented
}

describe('holdTouchMoves', () => {
  it('takes the moves of a touch begun on the control, and only those, until released', () => {
    const control = document.createElement('div')
    const inside = document.createElement('canvas')
    const elsewhere = document.createElement('button')
    control.appendChild(inside)
    document.body.append(control, elsewhere)
    try {
      expect(moved(inside), 'nothing holds it yet').toBe(false)
      const release = holdTouchMoves(control)
      expect(moved(inside), 'a touch begun on what the control draws').toBe(true)
      expect(moved(control)).toBe(true)
      expect(moved(elsewhere), 'a touch begun elsewhere scrolls as ever').toBe(false)
      expect(moved(inside, false), 'one the browser will not let go of is left alone').toBe(false)
      release()
      expect(moved(inside), 'released').toBe(false)
    } finally {
      control.remove()
      elsewhere.remove()
    }
  })
})
