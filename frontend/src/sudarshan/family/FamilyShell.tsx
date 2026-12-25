// SUDARSHAN P6 D2 (M2.7, M4.17): what every family screen stands in: the white app bar with the
// lockup, the FAMILY · VIEW ONLY badge and the member's initial, the screen's title on its own line
// under them, and the bottom bar from `navigation.ts`. It knows the member it is given and nothing
// of a session. v0.28.0 (D33): lifted out of FamilyLayout, which is the member's own phone, so that
// the owner's look at what a member sees (`preview/`) stands in the same one, with its band on top.
import { Ellipsis } from 'lucide-react'
import { type ReactNode, useContext, useEffect, useState } from 'react'
import { useLocation } from 'react-router'
import { cn } from '@/lib/utils'
import { BrandLockup } from '@/sudarshan/BrandLockup'
import { BottomSheet } from '@/sudarshan/watchlist/BottomSheet'
import { FamilyBaseContext, FamilyLink, unbased } from './base'
import { FamilyBadge } from './FamilyBadge'
import { wording } from './lang'
import { bare, FAMILY_HOME, familyMenu, familyTitle } from './navigation'
import { FamilyMeContext } from './session'
import type { Me } from './types'

function isActive(pathname: string, href: string): boolean {
  const here = bare(pathname)
  const there = bare(href)
  return there === bare(FAMILY_HOME)
    ? here === there
    : here === there || here.startsWith(`${there}/`)
}

export function FamilyShell({
  me,
  who,
  band,
  children,
}: {
  me: Me
  /** What the initial in the bar says aloud: whose phone, or whose view, this is. */
  who: string
  band?: ReactNode
  children: ReactNode
}) {
  const location = useLocation()
  const here = unbased(useContext(FamilyBaseContext), location.pathname)
  const [more, setMore] = useState(false)
  // Close the sheet on every move.
  // biome-ignore lint/correctness/useExhaustiveDependencies: the path is the trigger
  useEffect(() => setMore(false), [location.pathname])

  const { bar, more: rest } = familyMenu(me)
  const say = wording(me.member.language)
  const title = familyTitle(here, me.member.language)
  const inMore = rest.some((item) => isActive(here, item.href))
  const initial = (me.member.handle || me.member.display_name).slice(0, 1).toUpperCase()

  return (
    <FamilyMeContext.Provider value={me}>
      <div className="flex min-h-screen flex-col bg-background" data-family-shell>
        {/* Review H2 (v0.12.0): at 360 px the lockup, the badge and the initial fill the bar, so
              the title has a line of its own under it and is never cut; the badge is what gives
              way (it shrinks, and a child's takes its short form), and the initial stays in. */}
        <header className="sticky top-0 z-40 border-b bg-card">
          {band}
          <div
            data-testid="family-bar"
            // Verification N9: the row wraps. With large text on a small phone the badge does
            // not fit beside the lockup, and it was cut to an ellipsis that hid "VIEW ONLY".
            // The badge and the initial now move under the lockup together, and where even a
            // whole row is too short the badge's words wrap inside it. Nothing is cut.
            className="mx-auto flex min-h-[3.25rem] max-w-3xl flex-wrap items-center gap-x-2 gap-y-1 px-3 pt-1"
          >
            <BrandLockup className="shrink-0" />
            <span
              data-testid="family-who"
              className="ml-auto flex min-w-0 items-center justify-end gap-2"
            >
              <FamilyBadge limited={me.limited} className="min-w-0 shrink" />
              <span
                role="img"
                aria-label={who}
                className="flex size-8 shrink-0 items-center justify-center rounded-full bg-[color:var(--primary-tint)] text-sm font-bold text-primary"
              >
                <span aria-hidden="true">{initial}</span>
              </span>
            </span>
          </div>
          <div className="mx-auto max-w-3xl px-4 pb-2">
            <h1
              data-testid="family-title"
              className="sd-display text-[1.25rem] leading-tight font-bold break-words"
            >
              {title}
            </h1>
          </div>
        </header>

        <main className="sd-page mx-auto w-full max-w-3xl flex-1 px-4 pt-4 pb-[calc(6.5rem+env(safe-area-inset-bottom))]">
          {children}
        </main>

        <nav
          aria-label="Family"
          className="safe-area-bottom fixed right-0 bottom-0 left-0 z-50 border-t bg-card"
        >
          <div
            className="mx-auto grid h-[4.75rem] max-w-3xl px-1"
            style={{ gridTemplateColumns: `repeat(${bar.length + 1}, minmax(0, 1fr))` }}
          >
            {bar.map((item) => {
              const active = isActive(here, item.href)
              return (
                <FamilyLink
                  key={item.href}
                  to={item.href}
                  aria-current={active ? 'page' : undefined}
                  className={cn(
                    'flex min-h-12 flex-col items-center justify-center gap-1 rounded-xl text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring',
                    active ? 'font-bold text-primary' : 'font-semibold text-muted-foreground'
                  )}
                >
                  <span
                    aria-hidden="true"
                    className={cn(
                      'flex h-[1.875rem] w-14 items-center justify-center rounded-full',
                      active && 'bg-[color:var(--primary-tint)]'
                    )}
                  >
                    <item.icon className="size-[1.375rem]" strokeWidth={active ? 2.1 : 1.9} />
                  </span>
                  <span className="leading-none">{item.label}</span>
                </FamilyLink>
              )
            })}
            <button
              type="button"
              aria-haspopup="dialog"
              onClick={() => setMore(true)}
              className={cn(
                'flex min-h-12 flex-col items-center justify-center gap-1 rounded-xl text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring',
                inMore ? 'font-bold text-primary' : 'font-semibold text-muted-foreground'
              )}
            >
              <span
                aria-hidden="true"
                className={cn(
                  'flex h-[1.875rem] w-14 items-center justify-center rounded-full',
                  inMore && 'bg-[color:var(--primary-tint)]'
                )}
              >
                <Ellipsis className="size-[1.375rem]" />
              </span>
              <span className="leading-none">{say('menuMore')}</span>
            </button>
          </div>
        </nav>

        {/* Review L8 (v0.12.0): the sheet's default line is "Details and actions", and this
              view has no action. */}
        <BottomSheet
          open={more}
          onOpenChange={setMore}
          title={say('menuMore')}
          hiddenDescription="More screens of the family view"
        >
          <ul className="flex flex-col gap-1">
            {rest.map((item) => (
              <li key={item.href}>
                <FamilyLink
                  to={item.href}
                  aria-current={isActive(here, item.href) ? 'page' : undefined}
                  className="flex min-h-12 items-center gap-3 rounded-[0.875rem] px-3 text-[0.9375rem] font-semibold outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <item.icon
                    aria-hidden="true"
                    className="size-5 text-[color:var(--text-secondary)]"
                  />
                  {item.label}
                </FamilyLink>
              </li>
            ))}
          </ul>
        </BottomSheet>
      </div>
    </FamilyMeContext.Provider>
  )
}
