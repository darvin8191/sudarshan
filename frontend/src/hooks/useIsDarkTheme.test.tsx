import { act, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { type AppMode, type ThemeMode, useThemeStore } from '@/stores/themeStore'
import { darkVariantSelector } from '@/test/darkVariant'
import { useIsDarkTheme } from './useIsDarkTheme'

// SUDARSHAN: there is one look, light, and Analyze mode is that page with a violet accent.
const CASES: Array<[ThemeMode, AppMode, boolean]> = [
  ['light', 'live', false],
  ['dark', 'live', false],
  ['light', 'analyzer', false],
  ['dark', 'analyzer', false],
]

function apply(mode: ThemeMode, appMode: AppMode) {
  act(() => {
    const store = useThemeStore.getState()
    store.setAppMode('live')
    store.setMode(mode)
    store.setAppMode(appMode)
  })
}

afterEach(() => {
  apply('light', 'live')
})

describe('useIsDarkTheme', () => {
  it.each(CASES)('reads %s mode in %s as dark: %s', (mode, appMode, dark) => {
    const { result } = renderHook(() => useIsDarkTheme())
    apply(mode, appMode)

    expect(result.current).toBe(dark)
  })

  it.each(CASES)('matches the dark variant in %s mode, %s', (mode, appMode, dark) => {
    apply(mode, appMode)
    const { result } = renderHook(() => useIsDarkTheme())

    expect(result.current).toBe(dark)
    expect(document.body.matches(darkVariantSelector())).toBe(dark)
  })
})

describe('the dark variant', () => {
  it('leaves Analyze mode light', () => {
    expect(darkVariantSelector()).toBe('.dark *')
  })
})
