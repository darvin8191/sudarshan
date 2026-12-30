import { renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useExitInSight } from './exitInSight'

/** The page as a phone lays it out: rows of 100 px from `top`, the buy bar standing at 400. */
let scrolled = 0
let top = 0
const BAR = 400

function draw(ids: string[]) {
  document.body.replaceChildren()
  ids.forEach((id, place) => {
    const row = document.createElement('li')
    row.setAttribute('data-held', id)
    row.getBoundingClientRect = () => {
      const y = top + place * 100 - scrolled
      return { top: y, bottom: y + 100, height: 100 } as DOMRect
    }
    document.body.append(row)
  })
  const bar = document.createElement('section')
  bar.setAttribute('data-testid', 'quick-buy-bar')
  bar.getBoundingClientRect = () => ({ top: BAR, bottom: 560, height: 160 }) as DOMRect
  document.body.append(bar)
}

beforeEach(() => {
  scrolled = 0
  vi.spyOn(window, 'scrollY', 'get').mockImplementation(() => scrolled)
  vi.spyOn(window, 'scrollBy').mockImplementation(((_x: number, y: number) => {
    scrolled += y
  }) as typeof window.scrollBy)
})
afterEach(() => {
  vi.restoreAllMocks()
  document.body.replaceChildren()
})

const open = (ids: string[], above: number) => {
  draw(ids)
  return renderHook(({ held, over }) => useExitInSight(held, over), {
    initialProps: { held: ids, over: above },
  })
}

describe('the held option and its Exit, clear of the buy bar', () => {
  it('moves the page by what the first row lacks, and no more', () => {
    top = 380
    open(['A', 'B'], 3)
    expect(scrolled).toBe(88)
  })

  it('moves nothing while the row is clear, or nothing is held', () => {
    top = 200
    open(['A'], 3)
    top = 380
    open([], 3)
    expect(scrolled).toBe(0)
  })

  it('looks again when the strikes come over it, unless the trader has scrolled the page', () => {
    top = 120
    const page = open(['A'], 0)
    expect(scrolled).toBe(0)
    top = 380
    page.rerender({ held: ['A'], over: 3 })
    expect(scrolled).toBe(88)
    scrolled = 20
    page.rerender({ held: ['A'], over: 5 })
    expect(scrolled).toBe(20)
  })

  it('brings a position that is new into sight, wherever the trader has scrolled', () => {
    top = 250
    const page = open(['A'], 3)
    scrolled = 30
    draw(['A', 'B'])
    page.rerender({ held: ['A', 'B'], over: 3 })
    expect(scrolled).toBe(30 + (350 + 100 - 30) + 8 - BAR)
    const there = scrolled
    page.rerender({ held: ['A'], over: 3 })
    expect(scrolled).toBe(there)
  })
})
