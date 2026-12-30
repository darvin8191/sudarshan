import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import { askGoLive } from '@/sudarshan/mode/goLive' // SUDARSHAN E50
import { agreed, hearMode, switchesHeard } from '@/sudarshan/mode/turn' // SUDARSHAN E53

/**
 * SUDARSHAN is light only. `mode` stays in the store because upstream readers
 * branch on it, but it is always 'light': a persisted 'dark' is read back as
 * light, setMode('dark') and toggleMode() do nothing, and nothing in this store
 * puts the `.dark` class on <html>. The accent is fixed the same way: `color`
 * stays 'magenta', upstream's no-override value, and the brand is set in CSS.
 * The navigation is SUDARSHAN's own app bar and bottom bar, so `nav` is always
 * 'top' and the side rail is never drawn (components/layout/AppChrome.tsx).
 */
export type ThemeMode = 'light' | 'dark'
export type AppMode = 'live' | 'analyzer'
/** The Live accent. Green, blue and orange are not offered: they mean profit, buy and sell. */
export type ThemeColor = 'magenta' | 'violet' | 'ink'
/** Where the app's navigation sits: the side rail, or the classic top bar. */
export type NavStyle = 'rail' | 'top'

const NEUTRAL_ACCENTS = new Set(['zinc', 'slate', 'gray', 'neutral', 'stone', 'ink'])

/**
 * An accent saved from the earlier eight swatches, mapped to the three offered
 * now: violet stays Violet, the greys become Ink, and every other value,
 * including an unreadable one, becomes the default Magenta.
 */
export function migrateAccent(saved: unknown): ThemeColor {
  if (saved === 'violet') return 'violet'
  if (typeof saved === 'string' && NEUTRAL_ACCENTS.has(saved)) return 'ink'
  return 'magenta'
}

/** Brings a theme saved by an earlier version to this one, keeping every other field. */
export function migrateThemeState(persisted: unknown, _version: number): unknown {
  const saved = (persisted ?? {}) as Record<string, unknown>
  return {
    ...saved,
    color: migrateAccent(saved.color),
    nav: saved.nav === 'top' ? 'top' : 'rail',
  }
}

/** SUDARSHAN E50: how long the switch between Live and Analyze waits for the server. */
const SWITCH_MS = 10_000

/** SUDARSHAN E53: how often `syncAppMode` has asked, and its newest look that was answered. */
let looks = 0
let answered = 0

/** The mode the server is in; null when it does not say (no answer, or logged out). */
const serverMode = async (): Promise<AppMode | null> => {
  const limit = new AbortController() // SUDARSHAN E50
  const timer = setTimeout(() => limit.abort(), SWITCH_MS)
  try {
    const response = await fetch('/auth/analyzer-mode', {
      credentials: 'include',
      cache: 'no-store', // SUDARSHAN E50
      signal: limit.signal,
    })
    const data = response.ok ? await response.json() : null
    if (data?.status !== 'success') return null
    return data.data.analyze_mode ? 'analyzer' : 'live'
  } catch (_error) {
    return null
  } finally {
    clearTimeout(timer)
  }
}

// Event emitter for mode changes
type ModeChangeCallback = (newMode: AppMode) => void
const modeChangeListeners: Set<ModeChangeCallback> = new Set()

export const onModeChange = (callback: ModeChangeCallback): (() => void) => {
  modeChangeListeners.add(callback)
  return () => {
    modeChangeListeners.delete(callback)
  }
}

const notifyModeChange = (newMode: AppMode) => {
  modeChangeListeners.forEach((cb) => cb(newMode))
}

/** SUDARSHAN: the mode classes on <html>: `analyzer` or none. Never `dark`. */
const applyModeClasses = (appMode: AppMode) => {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  root.classList.remove('analyzer', 'sandbox', 'dark')
  if (appMode === 'analyzer') root.classList.add('analyzer')
}

interface ThemeStore {
  mode: ThemeMode
  color: ThemeColor
  appMode: AppMode
  nav: NavStyle
  /**
   * The side rail folded (false) or open (true), as the trader last left it.
   * Null until they press its toggle, so the rail follows the screen width.
   */
  railExpanded: boolean | null
  isTogglingMode: boolean

  setMode: (mode: ThemeMode) => void
  setColor: (color: ThemeColor) => void
  setNav: (nav: NavStyle) => void
  setRailExpanded: (expanded: boolean) => void
  setAppMode: (appMode: AppMode) => void
  toggleMode: () => void
  /** SUDARSHAN E50: `cancelled` when the trader stayed in Analyze, which is no error. */
  toggleAppMode: () => Promise<{ success: boolean; message?: string; cancelled?: boolean }>
  /** SUDARSHAN E53: `opening` as a page loads or a login ends: only a turn to Live is said. */
  syncAppMode: (options?: { opening?: boolean }) => Promise<void>
}

export const useThemeStore = create<ThemeStore>()(
  persist(
    (set, get) => ({
      mode: 'light',
      color: 'magenta',
      appMode: 'live',
      nav: 'top', // SUDARSHAN: its own app bar, never the side rail
      railExpanded: null,
      isTogglingMode: false,

      setMode: (mode) => {
        // SUDARSHAN: light only, 'dark' is refused.
        if (mode !== 'light') return
        set({ mode })
      },

      setColor: () => {
        // SUDARSHAN: one accent, the brand (src/sudarshan/theme.css). Kept so upstream callers compile.
      },

      setNav: () => {
        // SUDARSHAN: one navigation, its own app bar. Kept so upstream callers compile.
      },

      // Kept here rather than in the frame, because the frame is drawn anew on
      // every reload and by each page that draws its own (the agent, Historify
      // charts), so a fold kept in the frame would be lost each time.
      setRailExpanded: (railExpanded) => set({ railExpanded }),

      setAppMode: (appMode) => {
        agreed(appMode) // SUDARSHAN E53
        const previousMode = get().appMode
        set({ appMode })
        // SUDARSHAN: Analyze mode is the light page with a violet accent and a banner, all
        // hung off the `analyzer` class (src/sudarshan/theme.css).
        applyModeClasses(appMode)
        // Notify listeners if mode changed
        if (previousMode !== appMode) {
          notifyModeChange(appMode)
        }
      },

      toggleMode: () => {
        // SUDARSHAN: light only, nothing to toggle to. Kept so upstream callers compile.
      },

      // Toggle app mode via backend API
      toggleAppMode: async (): Promise<{
        success: boolean
        message?: string
        cancelled?: boolean
      }> => {
        if (get().isTogglingMode) return { success: false, message: 'Already toggling' }

        // SUDARSHAN E50: Live is asked first, and the request names the mode that is wanted. The
        // server flips whatever it holds otherwise, and on a page that another device has left
        // behind "Switch to Analyze" turned the app Live.
        const wanted: AppMode = get().appMode === 'live' ? 'analyzer' : 'live'
        if (wanted === 'live' && !(await askGoLive())) return { success: false, cancelled: true }

        set({ isTogglingMode: true })
        const before = switchesHeard().count // SUDARSHAN E53
        // SUDARSHAN E50: a request that is never answered does not keep the switch from working.
        const limit = new AbortController()
        const timer = setTimeout(() => limit.abort(), SWITCH_MS)
        try {
          // First fetch CSRF token
          const csrfResponse = await fetch('/auth/csrf-token', {
            credentials: 'include',
            cache: 'no-store', // SUDARSHAN E49, as in api/client.ts
            signal: limit.signal,
          })
          // Without a token the switch would be refused for a reason the
          // trader cannot see, so stop here with one they can act on.
          if (!csrfResponse.ok) {
            return {
              success: false,
              message: 'Could not switch mode. Refresh the page and try again.',
            }
          }
          const csrfData = await csrfResponse.json()

          const response = await fetch('/auth/analyzer-toggle', {
            method: 'POST',
            credentials: 'include',
            headers: {
              'Content-Type': 'application/json',
              'X-CSRFToken': csrfData.csrf_token,
            },
            body: JSON.stringify({ analyze_mode: wanted === 'analyzer' }), // SUDARSHAN E50
            signal: limit.signal,
          })

          const data = await response.json()

          if (response.ok && data.status === 'success') {
            const newMode: AppMode = data.data.analyze_mode ? 'analyzer' : 'live'
            get().setAppMode(newMode)
            return { success: true, message: data.data.message }
          } else {
            return { success: false, message: data.message || 'Failed to toggle mode' }
          }
        } catch (_error) {
          // SUDARSHAN E50: the answer is lost, and the server may have switched all the same.
          const now = await serverMode()
          if (now) get().setAppMode(now)
          if (now === wanted) return { success: true }
          return {
            success: false,
            message: 'The switch is not confirmed. Look at the mode before you place an order.',
          }
        } finally {
          clearTimeout(timer)
          set({ isTogglingMode: false })
          // SUDARSHAN E53: another device switched it in the same moment. Which came last?
          const { count, last } = switchesHeard()
          if (count !== before && last !== get().appMode) await get().syncAppMode()
        }
      },

      // Sync app mode from backend
      syncAppMode: async ({ opening = false } = {}) => {
        // SUDARSHAN E53: an answer counts unless a later look's came first, or a switch was heard.
        const look = ++looks
        const before = switchesHeard().count
        const backendMode = await serverMode()
        // No answer, or logged out: the mode stays, for visual continuity across logout.
        if (backendMode === null || look < answered || switchesHeard().count !== before) return
        answered = look
        if (get().appMode === backendMode) agreed(backendMode)
        // A browser new to the app holds Live, so the way to Analyze is no news from it.
        else if (opening && backendMode === 'analyzer') get().setAppMode(backendMode)
        else hearMode(backendMode, () => get().setAppMode(backendMode))
      },
    }),
    {
      name: 'openalgo-theme',
      version: 1,
      migrate: migrateThemeState,
      partialize: (state) => ({
        mode: state.mode,
        color: state.color,
        appMode: state.appMode, // Persist appMode for visual continuity across logout
        nav: state.nav,
        railExpanded: state.railExpanded,
      }),
      // SUDARSHAN: a 'dark', an accent or a side rail saved by an earlier build is read back as
      // light with the brand accent and the app bar.
      merge: (persisted, current) => ({
        ...current,
        ...(persisted as Partial<ThemeStore> | undefined),
        mode: 'light',
        color: 'magenta',
        nav: 'top',
      }),
      onRehydrateStorage: () => (state) => {
        // Apply theme on rehydration
        if (state && typeof document !== 'undefined') {
          // Apply persisted appMode for visual continuity
          applyModeClasses(state.appMode)
          document.documentElement.setAttribute('data-theme', state.color)
        }
      },
    }
  )
)
