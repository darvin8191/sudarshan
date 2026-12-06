/**
 * A request no fixture answers fails the test (gap audit GA12).
 *
 * A phone spec answers every request its screen makes. Where a spec quietly answered the rest
 * with "not here", a new read on the screen went unnoticed: the page showed its error state, or
 * nothing, and the spec still passed. `watchUnrouted()` lists every request to the app's own
 * server that reached the spec's last resort, and the test fails on any after it ends, naming
 * the paths. A path a screen is known to ask for and the fixture deliberately leaves unanswered
 * is written down in the spec with `notHere()`, so the list of what a screen reads is in the
 * spec and a new read stops there.
 *
 * Call `watchUnrouted()` once at the top of a spec file (it registers the per-test reset and
 * check), then either `catchUnrouted(page)` first in the spec's own `serve`, so every route
 * registered after it wins, or `refuse(route)` from the spec's own catch-all for a path it has
 * no answer for.
 */
import { expect, type Page, type Route, test } from '@playwright/test'

/** The app's own server, as the dev server would proxy it: never a page, a script or a font. */
const APP_SERVER = /^\/(api|auth|sudarshan|admin|search|socket\.io|custom-indicators)\//

const body = (message: string) => ({
  status: 404,
  contentType: 'application/json',
  body: JSON.stringify({ status: 'error', message }),
})

/** The answer for a path the fixture leaves unanswered on purpose: the server has none. */
export const notHere = () => body('not here')

export function watchUnrouted() {
  let unrouted: string[] = []
  const watched = new WeakSet<Page>()
  test.beforeEach(() => {
    unrouted = []
  })
  test.afterEach(() => {
    expect([...new Set(unrouted)].sort(), 'a request no fixture answers').toEqual([])
  })
  /** Refuse a request the spec has no answer for, and list it. */
  const refuse = (route: Route) => {
    const request = route.request()
    unrouted.push(`${request.method()} ${new URL(request.url()).pathname}`)
    return route.fulfill(body('Not answered in this test.'))
  }
  return {
    refuse,
    /**
     * Register first: every route a spec registers after this one wins over it. Once a page,
     * so a spec with two serving functions may call it at the head of each: true the first
     * time, when the spec's own lowest routes go in after it.
     */
    catchUnrouted: async (page: Page): Promise<boolean> => {
      if (watched.has(page)) return false
      watched.add(page)
      await page.route((url) => APP_SERVER.test(url.pathname), refuse)
      return true
    },
  }
}
