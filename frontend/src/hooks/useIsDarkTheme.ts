import { type AppMode, type ThemeMode, useThemeStore } from '@/stores/themeStore'

/**
 * Whether the page is drawn dark: dark mode only. SUDARSHAN: Analyze mode is the light page with a
 * violet accent (src/sudarshan/theme.css), so it never counts as dark, and `mode` is always light.
 */
export function isDarkTheme(state: { mode?: ThemeMode; appMode?: AppMode }): boolean {
  return state.mode === 'dark'
}

/** True while the page is drawn dark, for anything that picks its own colours. */
export function useIsDarkTheme(): boolean {
  return useThemeStore(isDarkTheme)
}
