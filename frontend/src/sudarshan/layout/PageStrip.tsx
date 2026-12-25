/**
 * The title of an OpenAlgo page, written by SUDARSHAN's frame (M1.11, OpenAlgo 2.0.4.4).
 *
 * From its v3 look on, upstream names a page in its frame's top bar and leaves only a hidden
 * heading in the page itself. SUDARSHAN keeps its own app bar, which carries the name, so the
 * title goes here: one line in Khand on the grey page, the parent above it, over the page's white
 * card. A page that writes its own title (every SUDARSHAN page, and the few upstream pages listed
 * below) gets no strip.
 *
 * The words are upstream's (`components/layout/navPlace.ts`), so a new page upstream adds is
 * named without an edit here.
 */
import { useLocation } from 'react-router'
import { pageHeading } from '@/components/layout/navPlace'
import { usePhoneLayout } from '@/sudarshan/chart/usePhoneLayout'

/** Pages that write their own visible title: SUDARSHAN's, then upstream's own exceptions. */
const OWN_HEADING: ReadonlySet<string> = new Set([
  '/dashboard',
  '/watchlist',
  '/screener',
  '/portfolio',
  '/about',
  '/autologin',
  '/market-alerts',
  '/risk',
  '/market', // SUDARSHAN D24
  '/quick-order', // SUDARSHAN M5.22
  '/automation',
  '/system',
  '/system/switches', // D25: Features
  '/journal',
  '/reports',
  '/trinetra',
  '/family-members',
  // Upstream's hub, with a header of its own that says more than its name.
  '/tools',
])

/** Upstream's books whose phone cards (M6.9) write the title beside their Refresh. */
const OWN_HEADING_ON_A_PHONE: ReadonlySet<string> = new Set([
  '/holdings',
  '/positions',
  '/tradebook',
])

/** The same, for pages with addresses under their own. */
const OWN_HEADING_UNDER: readonly RegExp[] = [
  /^\/options(?:\/|$)/,
  // A strategy's page is headed by the strategy's name; /strategy and /strategy/new are not.
  /^\/strategy\/(?!new$)[^/]+$/,
]

/** Whether the page at this address writes its own visible title. */
export function hasOwnHeading(pathname: string, phone = false): boolean {
  return (
    OWN_HEADING.has(pathname) ||
    (phone && OWN_HEADING_ON_A_PHONE.has(pathname)) ||
    OWN_HEADING_UNDER.some((pattern) => pattern.test(pathname))
  )
}

/** The strip over an OpenAlgo page; nothing over a page that writes its own title. */
export function PageStrip() {
  const { pathname } = useLocation()
  const phone = usePhoneLayout()
  if (hasOwnHeading(pathname, phone)) return null
  const { title, parents } = pageHeading(pathname)
  return (
    <div data-sd-page-strip="true" className="container mx-auto w-full px-4 pt-4 md:pt-6">
      {parents.length > 0 && (
        <p className="truncate text-[0.8125rem] leading-5 text-[color:var(--text-tertiary)]">
          {parents.join(' / ')}
        </p>
      )}
      {/* Not a heading element: the page has its own, hidden, and one is enough to a screen reader. */}
      <p className="sd-display text-2xl leading-8 font-semibold text-foreground">{title}</p>
    </div>
  )
}
