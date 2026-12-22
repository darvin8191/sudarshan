import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { migrateAccent, migrateThemeState, useThemeStore } from './themeStore'

describe('the saved accent', () => {
  it.each([
    ['violet', 'violet'],
    ['zinc', 'ink'],
    ['slate', 'ink'],
    ['gray', 'ink'],
    ['neutral', 'ink'],
    ['stone', 'ink'],
    ['green', 'magenta'],
    ['blue', 'magenta'],
    ['orange', 'magenta'],
    ['red', 'magenta'],
    ['rose', 'magenta'],
    ['yellow', 'magenta'],
    ['magenta', 'magenta'],
    ['ink', 'ink'],
  ])('maps %s to %s', (saved, accent) => {
    expect(migrateAccent(saved)).toBe(accent)
  })

  it('maps a missing or unreadable accent to the default', () => {
    expect(migrateAccent(undefined)).toBe('magenta')
    expect(migrateAccent(42)).toBe('magenta')
  })

  it('reads a stored theme with no navigation style as the side rail', () => {
    expect(migrateThemeState({ mode: 'dark', color: 'zinc', appMode: 'live' }, 0)).toEqual({
      mode: 'dark',
      color: 'ink',
      appMode: 'live',
      nav: 'rail',
    })
  })

  it('keeps a saved navigation style', () => {
    expect(
      migrateThemeState({ mode: 'light', color: 'violet', appMode: 'analyzer', nav: 'top' }, 0)
    ).toEqual({ mode: 'light', color: 'violet', appMode: 'analyzer', nav: 'top' })
  })
})

/**
 * SUDARSHAN is light only. The store keeps `mode` for the upstream readers that
 * branch on it, so the contract is what this file pins: it never leaves
 * 'light', and nothing it does puts `.dark` on <html>.
 */
const html = document.documentElement
const STORAGE_KEY = 'openalgo-theme'

function reset() {
  localStorage.clear()
  html.className = ''
  useThemeStore.setState({
    mode: 'light',
    color: 'magenta',
    appMode: 'live',
    nav: 'top',
    railExpanded: null,
    isTogglingMode: false,
  })
}

describe('light-only theme store', () => {
  beforeEach(reset)
  afterEach(reset)

  it('refuses dark', () => {
    useThemeStore.getState().setMode('dark')
    expect(useThemeStore.getState().mode).toBe('light')
    expect(html.classList.contains('dark')).toBe(false)
  })

  it('has nothing to toggle to', () => {
    useThemeStore.getState().toggleMode()
    useThemeStore.getState().toggleMode()
    expect(useThemeStore.getState().mode).toBe('light')
    expect(html.classList.contains('dark')).toBe(false)
  })

  it('switches Analyze mode with its own class and never with dark', () => {
    useThemeStore.getState().setAppMode('analyzer')
    expect(html.classList.contains('analyzer')).toBe(true)
    expect(html.classList.contains('dark')).toBe(false)

    useThemeStore.getState().setAppMode('live')
    expect(html.classList.contains('analyzer')).toBe(false)
    expect(html.classList.contains('dark')).toBe(false)
  })

  it('reads a dark mode saved by an earlier build back as light', async () => {
    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ state: { mode: 'dark', color: 'zinc', appMode: 'live' }, version: 0 })
    )
    html.classList.add('dark')

    await useThemeStore.persist.rehydrate()

    expect(useThemeStore.getState().mode).toBe('light')
    expect(html.classList.contains('dark')).toBe(false)
  })

  it('keeps the one brand accent: the picker is gone and a saved accent is ignored', async () => {
    useThemeStore.getState().setColor('violet')
    expect(useThemeStore.getState().color).toBe('magenta')

    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ state: { mode: 'light', color: 'orange', appMode: 'live' }, version: 0 })
    )
    await useThemeStore.persist.rehydrate()

    expect(useThemeStore.getState().color).toBe('magenta')
    expect(html.getAttribute('data-theme')).toBe('magenta')
  })

  it('keeps a saved Analyze mode across a reload, still without dark', async () => {
    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ state: { mode: 'dark', color: 'zinc', appMode: 'analyzer' }, version: 0 })
    )

    await useThemeStore.persist.rehydrate()

    expect(useThemeStore.getState().appMode).toBe('analyzer')
    expect(html.classList.contains('analyzer')).toBe(true)
    expect(html.classList.contains('dark')).toBe(false)
  })

  it('keeps its storage key and version, and what it saves', () => {
    const options = useThemeStore.persist.getOptions()
    expect(options.name).toBe(STORAGE_KEY)
    expect(options.version).toBe(1)
    expect(options.partialize?.(useThemeStore.getState())).toEqual({
      mode: 'light',
      color: 'magenta',
      appMode: 'live',
      nav: 'top',
      railExpanded: null,
    })
  })

  it("keeps SUDARSHAN's own app bar: a saved side rail is ignored", async () => {
    useThemeStore.getState().setNav('rail')
    expect(useThemeStore.getState().nav).toBe('top')

    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ state: { color: 'magenta', appMode: 'live', nav: 'rail' }, version: 1 })
    )
    await useThemeStore.persist.rehydrate()

    expect(useThemeStore.getState().nav).toBe('top')
  })
})
