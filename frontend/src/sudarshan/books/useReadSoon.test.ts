import { renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useReadSoon } from './useReadSoon'

beforeEach(() => {
  vi.useFakeTimers()
})
afterEach(() => {
  vi.useRealTimers()
})

describe('one more read after a change was sent', () => {
  it('reads once for each change, with the page as it stands then', () => {
    const first = vi.fn()
    const later = vi.fn()
    const page = renderHook(({ read }) => useReadSoon(read, 800), { initialProps: { read: first } })
    page.result.current()
    vi.advanceTimersByTime(500)
    page.result.current()
    expect(first).not.toHaveBeenCalled()
    vi.advanceTimersByTime(300)
    expect(first).toHaveBeenCalledOnce()
    page.rerender({ read: later })
    vi.advanceTimersByTime(500)
    expect(later).toHaveBeenCalledOnce()
    vi.advanceTimersByTime(5_000)
    expect(first).toHaveBeenCalledOnce()
    expect(later).toHaveBeenCalledOnce()
  })

  it('does not outlive the page, nor start after it was left', () => {
    const read = vi.fn()
    const page = renderHook(() => useReadSoon(read, 800))
    page.result.current()
    page.unmount()
    page.result.current()
    expect(vi.getTimerCount()).toBe(0)
    vi.advanceTimersByTime(5_000)
    expect(read).not.toHaveBeenCalled()
  })
})
