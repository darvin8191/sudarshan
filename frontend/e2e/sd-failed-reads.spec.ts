/**
 * Pages whose read failed, on the phone, in a real browser (M1.11, M12.1, M20.7, M20.8): OpenAlgo's
 * own pages speak to a trader whatever stands in the server's place, and SUDARSHAN's keep their
 * title, with Try again and a way back. At 360 x 800, and at 320 x 640 with Larger text, nothing
 * makes the page scroll sideways and what a thumb presses is a 48 dp target.
 *
 * The server played here is the web server in front of an OpenAlgo that restarts: the frame's own
 * reads are answered, and every other request gets the web server's error page. So this spec has
 * no list of answers (sd-routes.ts): a request without one is what it is about.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-failed-reads.spec.ts
 */
import AxeBuilder from '@axe-core/playwright'
import { expect, type Locator, type Page, type Route, test } from '@playwright/test'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

const json = (body: unknown) => ({
  status: 200,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const ERROR_PAGE = {
  status: 502,
  contentType: 'text/html',
  body: '<html>\r\n<head><title>502 Bad Gateway</title></head>\r\n<body>\r\n<center><h1>502 Bad Gateway</h1></center>\r\n<hr><center>nginx/1.24.0 (Ubuntu)</center>\r\n</body>\r\n</html>',
}
/** What the app's frame reads on every page. */
const FRAME: Record<string, unknown> = {
  '/auth/session-status': {
    status: 'success',
    authenticated: true,
    logged_in: true,
    user: 'owner',
    broker: 'upstox',
    api_key: 'test-key',
    broker_session_expired: false,
    active_sessions: 1,
  },
  '/auth/csrf-token': { csrf_token: 'token' },
  '/auth/app-info': { status: 'success', version: 'test' },
  '/auth/analyzer-mode': { status: 'success', data: { analyze_mode: false, mode: 'live' } },
  '/api/broker/capabilities': { status: 'success', data: { broker_type: 'stock', broker_name: 'upstox' } },
  '/api/websocket/apikey': { status: 'success', api_key: 'test-key' },
  '/api/websocket/config': { status: 'success', websocket_url: 'ws://127.0.0.1:1/prices' },
}

/** Everything that is not a file of the app; `hold` keeps the requests waiting instead. */
async function serve(page: Page) {
  let held: Route[] | null = null
  await page.route(
    (url) => !/\.\w+$/.test(url.pathname) && !url.pathname.startsWith('/@'),
    (route) => {
      if (route.request().resourceType() === 'document') return route.fallback()
      const { pathname } = new URL(route.request().url())
      if (pathname.startsWith('/socket.io')) return route.abort()
      if (pathname in FRAME) return route.fulfill(json(FRAME[pathname]))
      if (held) return void held.push(route)
      return route.fulfill(ERROR_PAGE)
    }
  )
  return {
    hold: () => {
      held = []
    },
    release: async () => {
      const waiting = held ?? []
      held = null
      await Promise.all(waiting.map((route) => route.fulfill(ERROR_PAGE)))
    },
  }
}

/** What only a developer reads something into, and the error page itself. */
const DEVELOPER =
  /<\/?[a-z]|nginx|bad gateway|\b50\d\b|status code|\bHTTP|backend|\blogs?\b|endpoint|internal server error|unexpected error|failed to (?:fetch|load|calculate)/i

const sideways = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)

async function forAThumb(target: Locator) {
  await expect(target).toBeVisible()
  const box = await target.boundingBox()
  expect(Math.min(box?.width ?? 0, box?.height ?? 0), 'smaller than 48 dp').toBeGreaterThanOrEqual(47.5)
}

const RESTARTING = 'OpenAlgo is not answering just now. It may be starting again: try again in a minute.'

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`when a read fails, ${screen.name}`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      deviceScaleFactor: 2,
      hasTouch: true,
      isMobile: true,
    })
    test.beforeEach(async ({ page }) => {
      if (screen.larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
    })

    for (const { path, says, press, below } of [
      {
        path: '/strategy',
        says: 'Your strategies could not be read just now. This page reads them again by itself every half minute.',
      },
      {
        path: '/strategy/12',
        says: 'This strategy could not be read just now. Go back to the list and open it again in a moment.',
        press: 'Back to list',
      },
      {
        path: '/devices',
        says: 'Your devices could not be read just now. Try again in a moment.',
        press: 'Try again',
      },
      // Nothing of the Agent is read until it is set up, which its page says.
      { path: '/agent', says: /SUDARSHAN does not need it/, press: 'Configure the agent' },
      // Its settings, whose Try again was 28 px high, and its automations, where a sentence with a
      // full stop of its own got a second one.
      { path: '/agent/config', says: RESTARTING, press: 'Try again' },
      { path: '/agent/automations', says: RESTARTING, press: 'Retry' },
      { path: '/arbitrage', says: RESTARTING },
      { path: '/sector-rotation', says: RESTARTING },
      // Where the chart would be (M11.5): the option tools, which said nothing.
      ...['/ivchart', '/gex', '/maxpain', '/ivsmile', '/oitracker', '/strikeprofile'].map((path) => ({
        path,
        says: 'Expiry dates could not be read just now. Try again in a moment.',
        press: 'Try again',
      })),
      // Pages that drew a failed read as nothing (every one of them: firstReads.test.tsx).
      { path: '/strategybuilder/portfolio', says: /^Your strategies in MyTrades could not be read/, press: 'Try again' },
      { path: '/python', says: /^Your Python strategies could not be read/, press: 'Try again' },
      { path: '/admin/remote-mcp', says: /^Whether Remote MCP is on could not be read/, press: 'Try again' },
      { path: '/logs/security', says: /^Who is banned and what was tried could not be read/, press: 'Try again' },
      // Below the note that this address (127.0.0.1) cannot be reached from outside.
      { path: '/chartink', says: /^Your Chartink strategies could not be read/, press: 'Try again', below: true },
      { path: '/telegram/config', says: /^The bot's settings could not be read/, press: 'Try again' },
      { path: '/profile', says: /^Your account's details and mail settings could not be read/, press: 'Try again' },
      { path: '/pnl-tracker', says: /^The day's P&L could not be read/, press: 'Try again' },
      { path: '/strategybuilder', says: /^Expiry dates could not be read/, press: 'Try again' },
      {
        path: '/portfolio-backtester',
        says: /^The indices to compare with could not be read/,
        press: 'Try again',
        below: true,
      },
      // Where the owner logs in by hand when the morning's auto-login has failed.
      { path: '/broker', says: /^Your brokers could not be read/, press: 'Try again' },
      { path: '/broker/config', says: /^Your brokers could not be read/, press: 'Try again' },
    ] as { path: string; says: string | RegExp; press?: string; below?: boolean }[]) {
      test(`OpenAlgo's ${path} says so in a trader's words`, async ({ page }, info) => {
        await serve(page)
        await page.goto(path)
        const said = page.getByText(says).first()
        await expect(said).toBeVisible({ timeout: 20_000 })
        const shown = await page.evaluate(() =>
          [...document.querySelectorAll<HTMLElement>('main, [data-sonner-toast]')]
            .map((part) => part.innerText)
            .join('\n')
        )
        expect(shown).not.toMatch(DEVELOPER)
        expect(shown, 'two full stops').not.toMatch(/[a-z]\.\.(?!\.)/)
        if (press) {
          const way = page.getByRole('main').locator('a, button').filter({ hasText: press }).first()
          await forAThumb(way)
          // The answer is on the first screen, and the bottom bar does not cover it.
          const seen = await way.evaluate((button) => {
            const { left, width, bottom } = button.getBoundingClientRect()
            return button.contains(document.elementFromPoint(left + width / 2, bottom - 4))
          })
          if (press === 'Try again' && !below) expect(seen, 'Try again is in sight').toBe(true)
        }
        expect(await sideways(page), 'sideways scroll').toBeLessThanOrEqual(0)
        await page.screenshot({ path: info.outputPath('page.png') })
      })
    }

    for (const { path, title, says, back } of [
      {
        path: '/automation',
        title: 'Automation',
        says: 'SUDARSHAN could not finish this. Try again in a few seconds.',
        back: { name: 'Back to Dashboard', path: '/dashboard' },
      },
      {
        path: '/risk',
        title: 'Risk',
        says: 'The risk settings could not be read. Try again in a few seconds.',
        back: { name: 'Back to Dashboard', path: '/dashboard' },
      },
      {
        path: '/system',
        title: 'System',
        says: "The server's state could not be read.",
        back: { name: 'Back to Dashboard', path: '/dashboard' },
      },
      {
        path: '/system/switches',
        title: 'Features',
        says: 'Which features are on could not be read.',
        back: { name: 'Back to System', path: '/system' },
      },
      {
        path: '/autologin',
        title: 'Auto login',
        says: 'Could not load the auto-login settings',
        back: { name: 'Back to Dashboard', path: '/dashboard' },
      },
    ]) {
      test(`${title} keeps its title, with Try again and a way back`, async ({ page }, info) => {
        const server = await serve(page)
        await page.goto(path)
        const main = page.getByRole('main')
        const heading = main.getByRole('heading', { level: 1, name: title, exact: true })
        const alert = main.getByRole('alert')
        await expect(alert).toContainText(says, { timeout: 20_000 })
        await expect(heading).toBeInViewport({ ratio: 1 })
        const again = main.getByRole('button', { name: 'Try again' })
        const way = main.getByRole('link', { name: back.name })
        await forAThumb(again)
        await forAThumb(way)
        await expect(way, 'the way back is on the first screen').toBeInViewport({ ratio: 1 })
        expect(await sideways(page), 'sideways scroll').toBeLessThanOrEqual(0)
        const scan = await new AxeBuilder({ page }).include('main').withRules(['color-contrast']).analyze()
        expect(scan.violations.map((each) => each.nodes.map((node) => node.target).join(' '))).toEqual([])
        await page.screenshot({ path: info.outputPath('page.png') })

        // The read after Try again: the title stays while it runs, and when it fails again.
        server.hold()
        await again.tap()
        await expect(main.getByRole('status')).toBeAttached()
        await expect(alert).toHaveCount(0)
        await expect(heading).toBeInViewport({ ratio: 1 })
        await page.screenshot({ path: info.outputPath('reading.png') })
        await server.release()
        await expect(alert).toContainText(says, { timeout: 20_000 })
        await expect(heading).toBeInViewport({ ratio: 1 })

        await way.tap()
        await expect.poll(() => new URL(page.url()).pathname).toBe(back.path)
      })
    }
  })
}
