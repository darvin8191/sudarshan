/**
 * A page opened while signed out opens again after the login (M16.1, D25).
 *
 * The button under a Telegram message, a phone notification or a bookmark opens a page of the app.
 * When the sign-in has ended (it does every night at 03:00), the frame sends the visitor to the
 * login page and the page they came for is lost. So the check on page load (AuthSync) keeps it
 * here, and the dashboard, where every login ends (the password, the code, a broker login that
 * comes back from Upstox), goes on to it, once.
 *
 * What is kept is a path of this app and its query (and, for the Screener's new screen alone, the
 * draft a link carries after `#`: D35), in this tab only, for as long as a login takes.
 * It is checked when it is kept and again when it is used, so it can lead nowhere else: never to
 * another site, and never to a login, broker or family address. Signing out keeps nothing, because
 * it loads no page.
 */
import { useEffect, useRef } from 'react'
import { useNavigate } from 'react-router'
import { useAuthStore } from '@/stores/authStore'

export const KEPT_PAGE_KEY = 'sudarshan.openAfterLogin'
/** A login with its code, and a broker login after it, take less. */
const KEEP_MS = 15 * 60 * 1000
const MAX_LENGTH = 400
/** One path of plain segments, and a plain query. No second slash at the start, no backslash. */
const PAGE =
  /^\/[A-Za-z0-9][A-Za-z0-9._~%:@-]*(\/[A-Za-z0-9._~%:@-]+)*\/?(\?[A-Za-z0-9._~%:@&=+,|/-]*)?$/
/** Pages that are the login's own or need none, the family's, and what is no page at all. */
const NOT_KEPT =
  /^\/(login|logout|broker|setup|reset-password|device|download|faq|dashboard|family|auth|api|sudarshan|static|images|assets)(\/|\?|$)/
/** A broker's own login pages (`/<broker>/auth`): part of a login, not where it was going. */
const BROKER_LOGIN = /^\/[^/]+\/(auth|totp|callback)(\/|\?|$)/

/** SUDARSHAN D35: the one page that is kept with what stands after its `#`: a drafted screen. */
const WITH_DRAFT = /^\/screener\?new=1#draft=[A-Za-z0-9_-]{8,6000}$/

/** Whether `page` is a page of the app a login may go on to. */
export function mayOpen(page: unknown): page is string {
  if (typeof page === 'string' && WITH_DRAFT.test(page)) return true
  return (
    typeof page === 'string' &&
    page.length <= MAX_LENGTH &&
    PAGE.test(page) &&
    !NOT_KEPT.test(page) &&
    !BROKER_LOGIN.test(page) &&
    !page.split('?')[0].split('/').includes('..')
  )
}

/** Keep the page this tab was opened on, when the check on load found nobody signed in. */
export function keepPageForLogin(): void {
  if (useAuthStore.getState().isAuthenticated) return
  const plain = window.location.pathname + window.location.search
  const page = WITH_DRAFT.test(plain + window.location.hash) ? plain + window.location.hash : plain
  if (!mayOpen(page)) return
  try {
    sessionStorage.setItem(KEPT_PAGE_KEY, JSON.stringify({ page, at: Date.now() }))
  } catch {
    // Without storage the login ends on the dashboard, as it always did.
  }
}

function read(): string | null {
  try {
    const kept = JSON.parse(sessionStorage.getItem(KEPT_PAGE_KEY) ?? '{}')
    const { page, at } = kept as { page?: unknown; at?: unknown }
    const age = typeof at === 'number' ? Date.now() - at : -1
    return age >= 0 && age <= KEEP_MS && mayOpen(page) ? page : null
  } catch {
    return null
  }
}

/** Whether a page is kept: not too old, and one a login may go on to. */
export const hasKeptPage = (): boolean => read() !== null

/** The kept page, used once; null when there is none. */
export function takeKeptPage(): string | null {
  const page = read()
  try {
    sessionStorage.removeItem(KEPT_PAGE_KEY)
  } catch {
    // Nothing was stored either.
  }
  return page
}

/** Drawn by the frame in place of the dashboard while a page is kept: goes on to it. */
export function OpenKeptPage() {
  const navigate = useNavigate()
  const gone = useRef(false)
  useEffect(() => {
    if (gone.current) return
    gone.current = true
    navigate(takeKeptPage() ?? '/dashboard', { replace: true })
  }, [navigate])
  return null
}
