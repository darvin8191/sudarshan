/**
 * M8.3 N4.2: dragging a row by its handle, with pointer events made here and every row 50 px tall
 * (jsdom draws nothing, so the rows' boxes are given). The page scrolls through a fake that keeps
 * its own position; the clock and the animation frames are Vitest's.
 */
import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  CLICK_AFTER_MS,
  dropIndex,
  EDGE_PX,
  EDGE_RAMP_MS,
  EDGE_SPEED,
  edgeBand,
  edgeSpeed,
  LIFT_MS,
  landedOffset,
  ordinal,
  rampedSpeed,
  SETTLE_MS,
  SLOP_PX,
  type SlotBox,
  shiftOf,
  useDragArrange,
} from './useDragArrange'

const ROW = 50
const page = { y: 0, max: 400 }
const scroller = {
  y: () => page.y,
  by: (dy: number) => {
    page.y = Math.min(Math.max(page.y + dy, 0), page.max)
  },
}
/** The list shows through the window from 0 to 600. */
const band = () => ({ top: 0, bottom: 600 })

function box(top: number, height: number): DOMRect {
  return {
    top,
    height,
    bottom: top + height,
    left: 0,
    right: 300,
    width: 300,
    x: 0,
    y: top,
    toJSON() {},
  }
}

function Harness({
  keys,
  onDrop,
  fixed,
}: {
  keys: string[]
  onDrop: (key: string, index: number) => string | undefined
  fixed?: ReadonlySet<string>
}) {
  const drag = useDragArrange({ keys, onDrop, fixed, band, scroller })
  return (
    <>
      <ul ref={drag.listRef}>
        {keys.map((key) => (
          <li key={key} data-key={key} {...drag.slot(key)}>
            {!fixed?.has(key) && (
              <button type="button" aria-label={`Drag ${key}`} {...drag.handle(key)} />
            )}
            <button type="button" aria-label={`Remove ${key}`} onClick={() => removed.push(key)} />
          </li>
        ))}
      </ul>
      <output>{drag.said}</output>
    </>
  )
}

let removed: string[] = []
const KEYS = ['a', 'b', 'c', 'd', 'e']
const handle = (key: string) => screen.getByRole('button', { name: `Drag ${key}` })
const row = (key: string) => document.querySelector(`li[data-key="${key}"]`) as HTMLElement
const shift = (key: string) => row(key).style.transform

/** A finger (id 1) on a row's handle, at that row's middle on the screen. */
function press(key: string, keys = KEYS) {
  const y = keys.indexOf(key) * ROW + ROW / 2 - page.y
  fireEvent.pointerDown(handle(key), {
    pointerId: 1,
    clientX: 20,
    clientY: y,
    button: 0,
    isPrimary: true,
  })
  return y
}
const moveTo = (y: number, x = 20) =>
  fireEvent.pointerMove(document.body, { pointerId: 1, clientX: x, clientY: y, isPrimary: true })
const lift = (y: number) =>
  fireEvent.pointerUp(document.body, { pointerId: 1, clientX: 20, clientY: y, isPrimary: true })
const wait = (ms: number) => act(() => vi.advanceTimersByTime(ms))

beforeEach(() => {
  page.y = 0
  removed = []
  vi.useFakeTimers({
    toFake: ['setTimeout', 'clearTimeout', 'requestAnimationFrame', 'cancelAnimationFrame'],
  })
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (
    this: HTMLElement
  ) {
    const parent = this.parentElement
    if (this.tagName === 'LI' && parent)
      return box([...parent.children].indexOf(this) * ROW - page.y, ROW)
    if (this.tagName === 'UL') return box(-page.y, this.children.length * ROW)
    return box(0, 0)
  })
})
afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('the rule', () => {
  const boxes: SlotBox[] = KEYS.map((_, i) => ({ top: i * ROW, height: ROW }))

  it('passes a row at its middle, and a header at its top edge (a drop on it goes under it)', () => {
    expect(dropIndex(boxes, 1, 75)).toBe(1) // where it was
    expect(dropIndex(boxes, 1, 124)).toBe(1) // short of c's middle
    expect(dropIndex(boxes, 1, 126)).toBe(2) // past it
    expect(dropIndex(boxes, 1, -10)).toBe(0)
    expect(dropIndex(boxes, 1, 999)).toBe(4) // the end
    const withHeader = boxes.map((each, i) => (i === 2 ? { ...each, fixed: true } : each))
    expect(dropIndex(withHeader, 0, 101)).toBe(2) // just inside the header: under it
    expect(dropIndex(withHeader, 0, 99)).toBe(1) // above it
  })

  it('steps the rows it passes aside by its own height, and lands in the gap', () => {
    expect([0, 2, 3, 4].map((i) => shiftOf(i, 1, 3, ROW))).toEqual([0, -ROW, -ROW, 0])
    expect([0, 1, 2, 4].map((i) => shiftOf(i, 3, 1, ROW))).toEqual([0, ROW, ROW, 0])
    expect(landedOffset(boxes, 1, 3)).toBe(2 * ROW)
    expect(landedOffset(boxes, 3, 0)).toBe(-3 * ROW)
    const mixed: SlotBox[] = [
      { top: 0, height: 50 },
      { top: 50, height: 100 },
      { top: 150, height: 50 },
    ]
    expect(landedOffset(mixed, 0, 2)).toBe(150) // under the taller row, flush with the end
    expect(landedOffset(mixed, 2, 0)).toBe(-150)
  })

  it('scrolls faster the nearer the edge, and not at all away from it', () => {
    const edges = { top: 100, bottom: 700 }
    expect(edgeSpeed(400, edges)).toBe(0)
    expect(edgeSpeed(100 + EDGE_PX + 1, edges)).toBe(0)
    expect(edgeSpeed(100, edges)).toBe(-EDGE_SPEED)
    expect(edgeSpeed(40, edges)).toBe(-EDGE_SPEED) // over the app bar: no faster
    expect(edgeSpeed(700 - EDGE_PX / 2, edges)).toBe(EDGE_SPEED / 2)
    expect(edgeSpeed(699, edges)).toBeGreaterThan(EDGE_SPEED / 2)
  })

  it('sizes the bands to the room: a phone on its side with Larger text keeps its middle (review M1)', () => {
    // On its side the list shows between the app bar (126 px) and the screen's foot (360 px).
    const sideways = { top: 126, bottom: 360 }
    expect(edgeBand(sideways)).toBeCloseTo(39, 0)
    expect(edgeBand({ top: 100, bottom: 700 })).toBe(EDGE_PX)
    // The review's one-place move ended with the finger at 316 px: in the old 64 px band
    // (from 296), outside the band now (from 321).
    expect(edgeSpeed(316, sideways)).toBe(0)
    expect(edgeSpeed(355, sideways)).toBeGreaterThan(0)
  })

  it('builds the speed up from a pixel a frame over half a second', () => {
    expect(rampedSpeed(EDGE_SPEED, 0)).toBe(1)
    expect(rampedSpeed(-EDGE_SPEED, 0)).toBe(-1)
    expect(rampedSpeed(EDGE_SPEED, EDGE_RAMP_MS / 2)).toBe(EDGE_SPEED / 2)
    expect(rampedSpeed(EDGE_SPEED, EDGE_RAMP_MS)).toBe(EDGE_SPEED)
    expect(rampedSpeed(EDGE_SPEED, 5 * EDGE_RAMP_MS)).toBe(EDGE_SPEED)
    expect(rampedSpeed(0, EDGE_RAMP_MS)).toBe(0)
  })

  it('says a place as a trader reads it', () => {
    expect([1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 101, 111, 112].map(ordinal)).toEqual([
      '1st',
      '2nd',
      '3rd',
      '4th',
      '11th',
      '12th',
      '13th',
      '21st',
      '22nd',
      '23rd',
      '101st',
      '111th',
      '112th',
    ])
  })
})

describe('a press on the handle', () => {
  it('lifts nothing under a quarter second, and a tap moves nothing', async () => {
    const onDrop = vi.fn(() => undefined)
    render(<Harness keys={KEYS} onDrop={onDrop} />)
    const y = press('b')
    await wait(LIFT_MS - 10)
    lift(y)
    await wait(LIFT_MS)
    expect(document.querySelector('[data-lifted]')).toBeNull()
    expect(onDrop).not.toHaveBeenCalled()
    expect(KEYS.map(shift)).toEqual(['', '', '', '', ''])
  })

  it('that moves before the quarter second is not a press: no row lifts', async () => {
    const onDrop = vi.fn(() => undefined)
    render(<Harness keys={KEYS} onDrop={onDrop} />)
    const y = press('b')
    moveTo(y + 20) // a pan
    await wait(LIFT_MS + 50)
    moveTo(y + 120)
    lift(y + 120)
    expect(document.querySelector('[data-lifted]')).toBeNull()
    expect(onDrop).not.toHaveBeenCalled()
    expect(shift('b')).toBe('')
  })

  it('held, lifts the row; it follows the finger, the others step aside, and it lands once', async () => {
    const onDrop = vi.fn((key: string, index: number) => `${key} moved to ${ordinal(index + 1)}.`)
    render(<Harness keys={KEYS} onDrop={onDrop} />)
    const y = press('b')
    await wait(LIFT_MS)
    expect(row('b')).toHaveAttribute('data-lifted', 'true')
    moveTo(y + 60) // b's middle past c's
    expect(shift('b')).toBe('translateY(60px)')
    expect(shift('c')).toBe(`translateY(-${ROW}px)`)
    expect(shift('d')).toBe('')
    moveTo(y + 110) // and past d's
    expect(shift('d')).toBe(`translateY(-${ROW}px)`)
    lift(y + 110)
    expect(onDrop).toHaveBeenCalledTimes(1)
    expect(onDrop).toHaveBeenCalledWith('b', 3)
    expect(row('b')).not.toHaveAttribute('data-lifted')
    expect(screen.getByRole('status')).toHaveTextContent('b moved to 4th.')
    // Held where it landed until the new order is drawn, so the old one never shows in between.
    expect(shift('b')).toBe(`translateY(${2 * ROW}px)`)
  })

  it('lets go of the rows once the new order is drawn', async () => {
    const onDrop = vi.fn(() => undefined)
    const view = render(<Harness keys={KEYS} onDrop={onDrop} />)
    const y = press('b')
    await wait(LIFT_MS)
    moveTo(y + 110)
    lift(y + 110)
    view.rerender(<Harness keys={['a', 'c', 'd', 'b', 'e']} onDrop={onDrop} />)
    expect(KEYS.map(shift)).toEqual(['', '', '', '', ''])
  })

  it('lets go of the rows anyway when no new order comes', async () => {
    render(<Harness keys={KEYS} onDrop={() => undefined} />)
    const y = press('a')
    await wait(LIFT_MS)
    moveTo(y + 60)
    lift(y + 60)
    expect(shift('a')).not.toBe('')
    await wait(SETTLE_MS)
    expect(KEYS.map(shift)).toEqual(['', '', '', '', ''])
  })

  it('back where it was is no move: nothing is handed over', async () => {
    const onDrop = vi.fn(() => undefined)
    render(<Harness keys={KEYS} onDrop={onDrop} />)
    const y = press('c')
    await wait(LIFT_MS)
    moveTo(y + 60)
    moveTo(y + 5)
    lift(y + 5)
    expect(onDrop).not.toHaveBeenCalled()
    expect(KEYS.map(shift)).toEqual(['', '', '', '', ''])
  })

  it('a cancelled touch or Escape puts the row back and hands nothing over', async () => {
    const onDrop = vi.fn(() => undefined)
    render(<Harness keys={KEYS} onDrop={onDrop} />)
    let y = press('a')
    await wait(LIFT_MS)
    moveTo(y + 120)
    fireEvent.pointerCancel(document.body, { pointerId: 1, isPrimary: true })
    expect(KEYS.map(shift)).toEqual(['', '', '', '', ''])
    expect(document.querySelector('[data-lifted]')).toBeNull()
    y = press('d')
    await wait(LIFT_MS)
    moveTo(y - 120)
    fireEvent.keyDown(window, { key: 'Escape' })
    lift(y - 120)
    expect(KEYS.map(shift)).toEqual(['', '', '', '', ''])
    expect(onDrop).not.toHaveBeenCalled()
  })

  it('puts the row back when the list changes under the finger (another screen removed one)', async () => {
    const onDrop = vi.fn(() => undefined)
    const view = render(<Harness keys={KEYS} onDrop={onDrop} />)
    const y = press('a')
    await wait(LIFT_MS)
    moveTo(y + 120)
    view.rerender(<Harness keys={['a', 'b', 'd', 'e']} onDrop={onDrop} />)
    lift(y + 120)
    expect(onDrop).not.toHaveBeenCalled()
    expect(['a', 'b', 'd', 'e'].map(shift)).toEqual(['', '', '', ''])
  })

  it('ends in no click on what it was let go over, and a tap after it goes through', async () => {
    render(<Harness keys={KEYS} onDrop={() => undefined} />)
    let y = press('a')
    await wait(LIFT_MS)
    moveTo(y + 160)
    lift(y + 160)
    fireEvent.click(screen.getByRole('button', { name: 'Remove d' })) // the lift-off's own click
    expect(removed).toEqual([])
    // A tap at once after a drop is a tap: its press ends the guard.
    y = press('b')
    lift(y)
    const remove = screen.getByRole('button', { name: 'Remove e' })
    fireEvent.pointerDown(remove, { pointerId: 3, button: 0, isPrimary: true })
    fireEvent.click(remove)
    expect(removed).toEqual(['e'])
    // With no click at all, the guard ends by itself.
    y = press('a')
    await wait(LIFT_MS)
    moveTo(y + 60)
    lift(y + 60)
    await wait(CLICK_AFTER_MS)
    fireEvent.click(screen.getByRole('button', { name: 'Remove c' }))
    expect(removed).toEqual(['e', 'c'])
  })

  it('takes the touch moves from the press to the drop, so the browser starts no fling (review L5)', async () => {
    // A fling left running after a brisk drop takes the next tap to stop itself: Save order
    // tapped just after a drop got no click. A consumed touch move never becomes a scroll.
    const touchMove = () => {
      const event = new Event('touchmove', { bubbles: true, cancelable: true })
      document.body.dispatchEvent(event)
      return event.defaultPrevented
    }
    render(<Harness keys={KEYS} onDrop={() => undefined} />)
    expect(touchMove(), 'no press: the list scrolls as ever').toBe(false)
    let y = press('a')
    expect(touchMove(), 'pressed, not lifted yet').toBe(true)
    await wait(LIFT_MS)
    moveTo(y + ROW)
    expect(touchMove(), 'lifted').toBe(true)
    const late = new Event('touchmove', { bubbles: true, cancelable: false })
    document.body.dispatchEvent(late) // one the browser will not let go of: left alone, no error
    expect(late.defaultPrevented).toBe(false)
    lift(y + ROW)
    expect(touchMove(), 'dropped').toBe(false)
    y = press('b')
    moveTo(y + 40) // moved first: not a press
    expect(touchMove(), 'the press ended').toBe(false)
  })

  it('only a primary press counts', async () => {
    render(<Harness keys={KEYS} onDrop={() => undefined} />)
    fireEvent.pointerDown(handle('a'), { pointerId: 2, clientY: 25, button: 2, isPrimary: true })
    await wait(LIFT_MS)
    expect(document.querySelector('[data-lifted]')).toBeNull()
  })

  it('never lifts a fixed slot (a section header)', async () => {
    const onDrop = vi.fn(() => undefined)
    render(<Harness keys={KEYS} fixed={new Set(['c'])} onDrop={onDrop} />)
    expect(screen.queryByRole('button', { name: 'Drag c' })).toBeNull()
    const y = press('a')
    await wait(LIFT_MS)
    moveTo(y + 76) // a's middle just inside c, the header: under it
    lift(y + 76)
    expect(onDrop).toHaveBeenCalledWith('a', 2)
  })
})

describe('at the edge of the list on screen', () => {
  const LONG = Array.from({ length: 20 }, (_, i) => `r${i}`)

  it('scrolls while the lifted row is held there, and the row lands where the finger is', async () => {
    const onDrop = vi.fn(() => undefined)
    render(<Harness keys={LONG} onDrop={onDrop} />)
    const y = press('r1', LONG)
    await wait(LIFT_MS)
    moveTo(590) // 10 px from the bottom edge
    await wait(16)
    expect(page.y).toBe(1) // slow at first
    await wait(EDGE_RAMP_MS + 16 * 10)
    expect(page.y).toBeGreaterThan(100)
    moveTo(300) // out of the band: it stops
    const stopped = page.y
    await wait(16 * 10)
    expect(page.y).toBe(stopped)
    lift(300)
    expect(onDrop).toHaveBeenCalledTimes(1)
    // r1's middle ends at 300 on screen, the page's 300 + what it scrolled: past the middle of
    // every row above that, r1's own place not counted.
    const centre = 300 + stopped
    expect(onDrop).toHaveBeenCalledWith('r1', Math.floor((centre - ROW / 2) / ROW))
    expect(y).toBe(75)
  })

  it('stops at the top: it scrolls no further than the page goes', async () => {
    page.y = 100
    render(<Harness keys={LONG} onDrop={() => undefined} />)
    press('r5', LONG)
    await wait(LIFT_MS)
    moveTo(5)
    await wait(16 * 40)
    expect(page.y).toBe(0)
    fireEvent.keyDown(window, { key: 'Escape' })
  })

  it('never scrolls for a row lifted inside a band and held there, and nothing is saved (review M1)', async () => {
    // Scrolled so that r6 is the first row on screen, inside the top band (0 to 64 px).
    page.y = 300
    const onDrop = vi.fn(() => undefined)
    render(<Harness keys={LONG} onDrop={onDrop} />)
    const y = press('r6', LONG)
    expect(y).toBe(25)
    await wait(LIFT_MS)
    moveTo(y - 2) // the finger drifts within the slop and keeps still
    await wait(700)
    expect(page.y).toBe(300)
    lift(y - 2)
    expect(onDrop).not.toHaveBeenCalled()
    expect(LONG.map(shift).every((each) => each === '')).toBe(true)
  })

  it('scrolls from a band it lifted in once the finger moves toward that edge past the slop', async () => {
    page.y = 300
    render(<Harness keys={LONG} onDrop={() => undefined} />)
    const y = press('r6', LONG)
    await wait(LIFT_MS)
    moveTo(y - SLOP_PX) // not yet past it
    await wait(16 * 5)
    expect(page.y).toBe(300)
    moveTo(y - SLOP_PX - 2)
    await wait(16 * 5)
    expect(page.y).toBeLessThan(300)
    fireEvent.keyDown(window, { key: 'Escape' })
  })

  it('scrolls once the finger has left the band it lifted in and comes back into it', async () => {
    page.y = 300
    render(<Harness keys={LONG} onDrop={() => undefined} />)
    const y = press('r6', LONG)
    await wait(LIFT_MS)
    moveTo(y + 60) // out of the top band
    await wait(16 * 5)
    expect(page.y).toBe(300)
    moveTo(y + 4) // back in: now it scrolls up, slowly at first
    await wait(16)
    expect(page.y).toBe(299)
    await wait(EDGE_RAMP_MS)
    expect(page.y).toBeLessThan(250)
    fireEvent.keyDown(window, { key: 'Escape' })
  })
})
