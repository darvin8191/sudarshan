/** M11.11, v0.26.0: a board's rows keep their places while a finger is near them. */
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  QUIET_MS,
  RANK_EVERY_MS,
  SETTLE_EVERY_MS,
  SETTLING_MS,
  useSteadyOrder,
} from './useSteadyOrder'

interface Row {
  key: string
  size: number
}
const T0 = Date.UTC(2026, 11, 17, 5, 0)
const rank = (rows: readonly Row[]) => [...rows].sort((a, b) => b.size - a.size)
const rowsOf = (sizes: Record<string, number>): Row[] =>
  Object.entries(sizes).map(([key, size]) => ({ key, size }))
const finger = (name: 'touchstart' | 'touchend' | 'touchcancel', count: number) =>
  act(() => {
    const event = new Event(name)
    Object.defineProperty(event, 'touches', { value: Array.from({ length: count }) })
    window.dispatchEvent(event)
  })

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(T0)
})
afterEach(() => vi.useRealTimers())

function board(sizes: Record<string, number>, scope = 'all') {
  const view = renderHook(
    (props: { rows: Row[]; scope: string; now: number }) => useSteadyOrder({ ...props, rank }),
    { initialProps: { rows: rowsOf(sizes), scope, now: Date.now() } }
  )
  let shown = { sizes, scope }
  return {
    /** The keys in the order shown, with each row's own figure. */
    order: () => view.result.current.map((row) => `${row.key}${row.size}`).join(' '),
    /** `ms` later, with these figures. */
    later: (ms: number, sizes = shown.sizes, scope = shown.scope) => {
      vi.setSystemTime(Date.now() + ms)
      shown = { sizes, scope }
      view.rerender({ rows: rowsOf(sizes), scope, now: Date.now() })
    },
    unmount: view.unmount,
  }
}

describe('useSteadyOrder', () => {
  it('ranks at once, keeps the places as figures move, and ranks again in a while', () => {
    const list = board({ A: 3, B: 2, C: 1 })
    list.later(SETTLING_MS) // the first figures are in
    expect(list.order()).toBe('A3 B2 C1')
    list.later(1000, { A: 3, B: 9, C: 1 })
    expect(list.order()).toBe('A3 B9 C1') // the figure moves in its place
    list.later(RANK_EVERY_MS - 1001)
    expect(list.order()).toBe('A3 B9 C1')
    list.later(1)
    expect(list.order()).toBe('B9 A3 C1')
  })

  it('never moves a row while a finger is down, nor in the 2 seconds after it', () => {
    const list = board({ A: 3, B: 2 })
    list.later(SETTLING_MS)
    finger('touchstart', 1)
    list.later(60_000, { A: 3, B: 9 })
    expect(list.order()).toBe('A3 B9')
    finger('touchend', 0)
    list.later(QUIET_MS - 1)
    expect(list.order()).toBe('A3 B9')
    list.later(1)
    expect(list.order()).toBe('B9 A3')
  })

  it('waits for the last of two fingers, and for a scroll to end', () => {
    const list = board({ A: 3, B: 2 })
    list.later(SETTLING_MS)
    finger('touchstart', 2)
    finger('touchend', 1)
    list.later(20_000, { A: 3, B: 9 })
    expect(list.order()).toBe('A3 B9')
    finger('touchcancel', 0)
    // The page glides on after the finger has left.
    vi.setSystemTime(Date.now() + 1500)
    act(() => void document.dispatchEvent(new Event('scroll', { bubbles: true })))
    list.later(QUIET_MS - 1)
    expect(list.order()).toBe('A3 B9')
    list.later(1)
    expect(list.order()).toBe('B9 A3')
  })

  it('ranks another filter at once, a finger down or not', () => {
    const list = board({ A: 3, B: 2 })
    finger('touchstart', 1)
    list.later(100, { A: 3, B: 9 }, 'long')
    expect(list.order()).toBe('B9 A3')
  })

  it('ranks every second while the first figures come, and at once from an empty list', () => {
    const list = board({})
    expect(list.order()).toBe('')
    list.later(100, { A: 0, B: 0 })
    expect(list.order()).toBe('A0 B0')
    list.later(SETTLE_EVERY_MS, { A: 0, B: 4 })
    expect(list.order()).toBe('B4 A0')
  })

  it('drops a row that has gone and adds a new one at the next ranking', () => {
    const list = board({ A: 3, B: 2 })
    list.later(SETTLING_MS)
    list.later(100, { B: 2, N: 7 })
    expect(list.order()).toBe('B2')
    list.later(RANK_EVERY_MS)
    expect(list.order()).toBe('N7 B2')
  })

  it('lets go of its listeners', () => {
    const removed = vi.spyOn(window, 'removeEventListener')
    const added = vi.spyOn(window, 'addEventListener')
    const list = board({ A: 1 })
    const names = added.mock.calls
      .map(([name]) => name)
      .filter((name) => /touch|mouse|scroll|wheel|key/.test(name))
    list.unmount()
    const gone = removed.mock.calls.map(([name]) => name)
    expect(names.length).toBeGreaterThan(6)
    for (const name of names) expect(gone).toContain(name)
  })
})
