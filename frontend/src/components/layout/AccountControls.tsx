import { BarChart3, LogOut, Zap } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { authApi } from '@/api/auth'
import { LogoutConfirmDialog } from '@/components/auth/LogoutConfirmDialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { useProfileMenuItems } from '@/hooks/useProfileMenuItems'
import { cn } from '@/lib/utils'
import { useAuthStore } from '@/stores/authStore'
import { useThemeStore } from '@/stores/themeStore'
import { MODE_CHIP, MODE_CHIP_BASE, MODE_DOT } from '@/sudarshan/modeChip'
import { RiskChip } from '@/sudarshan/risk/RiskBanner' // SUDARSHAN M20.7
import { logoutWords } from '@/sudarshan/signout' // SUDARSHAN: review L6
import { showToast } from '@/utils/toast'

/**
 * The Live and Analyze switch with its toasts. The header and the phone menu
 * both run this one copy, so switching mode means the same thing wherever the
 * trader does it. SUDARSHAN is light only, so there is no light or dark toggle.
 */
function useModeControls() {
  const { appMode, toggleAppMode, isTogglingMode } = useThemeStore()

  const handleModeToggle = async () => {
    const result = await toggleAppMode()
    if (result.cancelled) return // SUDARSHAN E50
    if (result.success) {
      const newMode = useThemeStore.getState().appMode
      showToast.success(`Switched to ${newMode === 'live' ? 'Live' : 'Analyze'} mode`)

      // Show warning toast when enabling analyzer mode (like old UI)
      if (newMode === 'analyzer') {
        setTimeout(() => {
          showToast.warning('Analyzer (Sandbox) mode is for testing purposes only', undefined, {
            duration: 10000,
          })
        }, 2000)
      }
    } else {
      showToast.error(result.message || 'Failed to toggle mode')
    }
  }

  return {
    appMode,
    isTogglingMode,
    handleModeToggle,
    modeSwitchLabel: `Switch to ${appMode === 'live' ? 'Analyze' : 'Live'} mode`,
  }
}

// The mode word on the pages that draw their own band (the playground, Historify, the Flow
// editor), which import this one class and add only their own size, so every plate in the app
// reads the same. SUDARSHAN: the LIVE chip's colours, and Analyze's through the .analyzer class
// (modeChip.ts holds the header's own chips).
export const MODE_PLATE =
  'inline-flex shrink-0 items-center rounded-md border border-[color:var(--live-border)] bg-[color:var(--live-tint)] text-xs leading-4 font-semibold whitespace-nowrap text-[color:var(--live-ink)] [.analyzer_&]:border-[color:var(--sandbox-border)] [.analyzer_&]:bg-[color:var(--sandbox-tint)] [.analyzer_&]:text-[color:var(--sandbox-ink)]'

function ModeGlyph({
  toggling,
  live,
  className,
}: {
  toggling: boolean
  live: boolean
  className: string
}) {
  if (toggling) {
    return (
      <div className="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent" />
    )
  }
  return live ? <Zap className={className} /> : <BarChart3 className={className} />
}

/**
 * The account end of the app's header: the broker, which mode the platform is
 * in, the switch between Live and Analyze, and the profile menu. There is no
 * light or dark switch: SUDARSHAN is light only.
 *
 * One component in two places. The navbar shows it on every page, and the
 * charting terminal, which gives the whole viewport to the chart and has no
 * navbar, shows it at the end of its toolbar row. Both run the same mode
 * switch, the same warnings and the same logout, so the terminal cannot drift
 * into a second idea of what switching mode means.
 *
 * `variant` changes metrics only. The navbar keeps its own spacing and the
 * breakpoints its fit test holds it to; the toolbar sizes everything to the
 * terminal's 28px controls.
 */
export function AccountControls({ variant = 'navbar' }: { variant?: 'navbar' | 'toolbar' }) {
  const navigate = useNavigate()
  const [showLogoutDialog, setShowLogoutDialog] = useState(false)
  const { appMode, isTogglingMode, handleModeToggle, modeSwitchLabel } = useModeControls()
  const { user, logout } = useAuthStore()
  const toolbar = variant === 'toolbar'

  // Profile menu filtered by broker capabilities (shared hook, issue #1480)
  const filteredProfileMenuItems = useProfileMenuItems()

  const handleLogout = async () => {
    try {
      const answer = await authApi.logout()
      logout()
      navigate('/login')
      // SUDARSHAN (review L6): the server's sentence when it could not sign the others out
      const said = logoutWords(answer)
      if (said.kind === 'error') showToast.error(said.text)
      else showToast.success(said.text)
    } catch {
      logout()
      navigate('/login')
    }
  }

  // The toolbar's quiet button: its glyph on the toolbar surface, a fill on hover.
  // The app bar's buttons are 48px tap targets on a phone (owner rule: 48 dp),
  // 40px where a mouse points. SUDARSHAN (v0.13.0 review L3): "where a mouse points" is asked
  // of the pointer, not only of the width, so a phone on its side (800 px wide) keeps 48.
  const iconButton = toolbar
    ? 'h-7 w-7 rounded-md text-foreground/80 hover:bg-accent hover:text-foreground dark:hover:bg-accent'
    : 'size-12 rounded-full md:pointer-fine:size-10'
  const glyph = toolbar ? 'h-4 w-4' : 'size-5'
  const modeLabel = appMode === 'live' ? 'Live' : 'Analyze'

  return (
    <>
      {/* Broker badge: hidden below lg to keep the bar within narrow
          (portrait/small-laptop) widths */}
      {user?.broker && (
        <Badge
          variant="outline"
          className={cn(
            // SUDARSHAN M4.1: in the terminal's band from 1366, where the chart controls leave it room
            toolbar ? 'hidden min-[1366px]:flex' : 'hidden lg:flex',
            toolbar ? 'h-6 px-2 text-[11px] font-medium text-muted-foreground' : 'text-xs'
          )}
        >
          {user.broker}
        </Badge>
      )}

      {/* SUDARSHAN M20.7: the kill switch, when it is on */}
      <RiskChip variant={variant} />

      {/* Mode Badge: the Live and Analyze status chips */}
      {/* M20.2 (v0.16.0 phone review H1): under 360 px the chip's padding goes to the app bar's
          name, which needs it in Analyze mode beside the kill switch chip. */}
      <Badge
        variant="outline"
        className={cn(
          MODE_CHIP_BASE,
          toolbar ? 'h-6 px-2 text-[11px]' : 'h-7 px-2.5 text-xs max-[359.98px]:px-1.5',
          MODE_CHIP[appMode]
        )}
      >
        <span
          aria-hidden="true"
          className={cn(
            'shrink-0 rounded-full',
            // SUDARSHAN: under 360 px the word alone says the mode, so "Analyze" leaves the
            // app bar's name whole.
            toolbar ? 'size-1.5' : 'size-2 max-[359.98px]:hidden',
            MODE_DOT[appMode]
          )}
        />
        {/* The toolbar shares its row with the whole chart toolbar, so the long
            wording waits for a wider screen there than in the navbar. */}
        <span className={toolbar ? 'hidden min-[1800px]:inline' : 'hidden 2xl:inline'}>
          {modeLabel} Mode
        </span>
        <span className={toolbar ? 'min-[1800px]:hidden' : '2xl:hidden'}>{modeLabel}</span>
      </Badge>

      {/* Mode Toggle */}
      <Button
        variant="ghost"
        size="icon"
        className={iconButton}
        onClick={handleModeToggle}
        disabled={isTogglingMode}
        title={modeSwitchLabel}
        aria-label={modeSwitchLabel}
      >
        <ModeGlyph toggling={isTogglingMode} live={appMode === 'live'} className={glyph} />
      </Button>

      {/* Profile Dropdown */}
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          {toolbar ? (
            <Button
              variant="ghost"
              size="icon"
              className="ml-0.5 h-7 w-7 rounded-full bg-primary text-primary-foreground hover:bg-primary/90 hover:text-primary-foreground dark:hover:bg-primary/90"
              aria-label="Open user menu"
            >
              <span className="text-[13px] font-semibold">
                {user?.username?.[0]?.toUpperCase() || 'O'}
              </span>
            </Button>
          ) : (
            // A 48px target around a 36px avatar, so the circle stays the size
            // of the design while the thumb gets the whole square.
            <Button
              variant="ghost"
              size="icon"
              className="group size-12 rounded-full p-0 hover:bg-transparent md:pointer-fine:size-10"
              aria-label="Open user menu"
            >
              <span className="flex size-9 items-center justify-center rounded-full bg-primary text-base font-semibold text-primary-foreground transition-colors group-hover:bg-primary/90 md:pointer-fine:size-8 md:pointer-fine:text-sm">
                {user?.username?.[0]?.toUpperCase() || 'O'}
              </span>
            </Button>
          )}
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-56">
          {filteredProfileMenuItems.map((item) =>
            item.external ? (
              <DropdownMenuItem
                key={item.href}
                asChild
                className="min-h-12 cursor-pointer md:pointer-fine:min-h-0"
              >
                <a href={item.href} className="flex items-center">
                  <item.icon className="h-4 w-4 mr-2" />
                  {item.label}
                </a>
              </DropdownMenuItem>
            ) : (
              <DropdownMenuItem
                key={item.href}
                onSelect={() => navigate(item.href)}
                className="min-h-12 cursor-pointer md:pointer-fine:min-h-0" // SUDARSHAN (v0.21.0 phone review L7): 48 dp on a phone
              >
                <item.icon className="h-4 w-4 mr-2" />
                {item.label}
              </DropdownMenuItem>
            )
          )}
          {/* SUDARSHAN (v0.21.0 polish): no Docs entry. It opened docs.openalgo.in, another
              product's site, under a word that reads as this app's own help. */}
          <DropdownMenuSeparator />
          <DropdownMenuItem
            onClick={() => setShowLogoutDialog(true)}
            className="min-h-12 text-destructive focus:text-destructive md:pointer-fine:min-h-0" // SUDARSHAN (L7): 48 dp
          >
            <LogOut className="h-4 w-4 mr-2" />
            Logout
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      <LogoutConfirmDialog
        open={showLogoutDialog}
        onOpenChange={setShowLogoutDialog}
        onConfirm={handleLogout}
      />
    </>
  )
}

/**
 * The mode switch as a row of upstream's phone menu (NavMenuSheet), with the broker beside it.
 * SUDARSHAN's app bar keeps the switch itself at every width and its own menu sheet has no such
 * row, so nothing draws this today; it runs the same handlers as `AccountControls`.
 */
export function AccountModeActions({ className }: { className?: string }) {
  const user = useAuthStore((state) => state.user)
  const { appMode, isTogglingMode, handleModeToggle, modeSwitchLabel } = useModeControls()

  return (
    <div className={cn('flex items-center gap-2 pr-3', className)}>
      <button
        type="button"
        className="flex min-h-12 min-w-0 flex-1 items-center gap-3 rounded-lg px-3 text-left text-sm touch-manipulation hover:bg-muted active:bg-muted disabled:pointer-events-none disabled:opacity-50"
        onClick={handleModeToggle}
        disabled={isTogglingMode}
      >
        <ModeGlyph toggling={isTogglingMode} live={appMode === 'live'} className="size-5" />
        {modeSwitchLabel}
      </button>
      {user?.broker && <Badge variant="outline">{user.broker}</Badge>}
    </div>
  )
}
