import { renderHook } from '@testing-library/react'
import { useEffect, useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useThemeStore } from '@/stores/themeStore'
import { act } from '@/test/test-utils'
import { oneClickHolds, useOneClickInMode } from './oneClick'

const KEY = 'page.armed'
const go = (mode: 'live' | 'analyzer') => act(() => useThemeStore.getState().setAppMode(mode))

/** What the page showed, frame by frame: the mode with the switch in it. */
let drawn: string[] = []

/** A page that keeps its switch in the browser, as the terminal and the scalping page do. */
function open() {
  return renderHook(() => {
    const [on, setOn] = useState(() => localStorage.getItem(KEY) === '1' && oneClickHolds(KEY))
    useOneClickInMode(KEY, on, () => setOn(false))
    const mode = useThemeStore((state) => state.appMode)
    useEffect(() => {
      localStorage.setItem(KEY, on ? '1' : '0')
      drawn.push(`${mode} ${on ? 'on' : 'off'}`)
    }, [on, mode])
    return { on, setOn }
  })
}

beforeEach(() => {
  localStorage.clear()
  drawn = []
  useThemeStore.setState({ appMode: 'analyzer' })
})

afterEach(() => vi.restoreAllMocks())

describe('One-Click and the mode it was turned on in', () => {
  it('goes off as the app goes Live, with no frame of both, and stays on the way back', () => {
    const page = open()
    act(() => page.result.current.setOn(true))
    go('live')
    expect(page.result.current.on).toBe(false)
    expect(drawn).toEqual(['analyzer off', 'analyzer on', 'live off'])
    act(() => page.result.current.setOn(true))
    go('analyzer')
    expect(page.result.current.on).toBe(true)
  })

  it('kept from practice, it is off on a page opened in Live', () => {
    const page = open()
    act(() => page.result.current.setOn(true))
    page.unmount()
    go('live')
    expect(localStorage.getItem(KEY)).toBe('1')
    expect(open().result.current.on).toBe(false)
  })

  it('kept from practice, it is on again on a page opened in Analyze mode', () => {
    const page = open()
    act(() => page.result.current.setOn(true))
    page.unmount()
    expect(open().result.current.on).toBe(true)
  })

  it('turned on in Live, it is on again there after a reload', () => {
    go('live')
    const page = open()
    act(() => page.result.current.setOn(true))
    page.unmount()
    expect(open().result.current.on).toBe(true)
  })

  it('on in Live, then on through practice, it is off on the next page opened in Live', () => {
    go('live')
    const page = open()
    act(() => page.result.current.setOn(true))
    go('analyzer')
    page.unmount()
    go('live')
    expect(open().result.current.on).toBe(false)
  })

  it('is off there also when the browser has no room for another word', () => {
    go('live')
    const page = open()
    act(() => page.result.current.setOn(true))
    const setItem = Storage.prototype.setItem
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (this: Storage, key, value) {
      if (key.startsWith(KEY) && value.length > (this.getItem(key) ?? '').length) {
        throw new DOMException('full')
      }
      setItem.call(this, key, value)
    })
    go('analyzer')
    page.unmount()
    go('live')
    expect(localStorage.getItem(KEY)).toBe('1')
    expect(open().result.current.on).toBe(false)
  })

  it('one kept from before this rule is off in Live', () => {
    go('live')
    localStorage.setItem(KEY, '1')
    expect(open().result.current.on).toBe(false)
  })
})
