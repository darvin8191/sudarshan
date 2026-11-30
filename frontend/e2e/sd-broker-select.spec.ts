/**
 * Select Broker on the phone (v0.19.0 phone review L1), in a real browser: the page where the
 * owner starts a manual Upstox login when the morning's auto-login has failed. At 360 x 800, and
 * at 320 x 640 with Larger text, it does not scroll sideways and Sign out stays on the screen.
 * Nothing reaches a server: every answer is a fixture here. Every value is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-broker-select.spec.ts
 */
import { expect, type Page, test } from '@playwright/test'
import { brokerEntry, brokerList, saved } from '../src/test/brokerList'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})

/** Requests to other hosts, and to the app's server that no fixture answers. */
let caught = { outside: [] as string[], unrouted: [] as string[] }
test.beforeEach(() => {
  caught = { outside: [], unrouted: [] }
})
test.afterEach(() => {
  expect(caught.outside, 'a request to another host').toEqual([])
  expect(caught.unrouted, 'a request no fixture answers').toEqual([])
})

/** The broker list as the server answers it: Upstox logged in, two more saved, one not. */
const LIST = brokerList([
  { ...saved(brokerEntry('upstox', 'Upstox', 'redirect'), { api_key: 'TEST***01' }), active: true },
  saved(brokerEntry('zerodha', 'Zerodha', 'redirect'), { api_key: 'TEST***02' }),
  saved(brokerEntry('dhan', 'Dhan', 'form'), { api_key: 'TEST***03' }),
  brokerEntry('angel', 'Angel One', 'form'),
])

async function serve(page: Page) {
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => {
      caught.outside.push(route.request().url())
      return route.abort()
    }
  )
  const appServer = /^\/(api|auth|sudarshan|socket\.io|admin)\//
  await page.route((url) => appServer.test(url.pathname), (route) => {
    caught.unrouted.push(new URL(route.request().url()).pathname)
    return route.fulfill(json({ status: 'error', message: 'Not answered in this test.' }, 404))
  })
  await page.route('**/api/broker/list', (route) => route.fulfill(json({ status: 'success', data: LIST })))
  await page.route('**/auth/session-status*', (route) =>
    route.fulfill(
      json({
        status: 'success',
        authenticated: true,
        logged_in: true,
        user: 'owner',
        broker: 'upstox',
        broker_session_expired: false,
        active_sessions: 1,
      })
    )
  )
  await page.route('**/auth/csrf-token', (route) => route.fulfill(json({ csrf_token: 'token' })))
  await page.route('**/auth/app-info', (route) =>
    route.fulfill(json({ status: 'success', version: 'test' }))
  )
  await page.route('**/auth/analyzer-mode', (route) =>
    route.fulfill(json({ status: 'success', data: { analyze_mode: true, mode: 'analyze' } }))
  )
  await page.route('**/api/broker/capabilities', (route) =>
    route.fulfill(json({ status: 'success', data: { broker_type: 'stock', broker_name: 'upstox' } }))
  )
}

/** Select Broker open, its cards listed; Larger text kept on the phone before it loads. */
async function open(page: Page, larger: boolean) {
  if (larger)
    await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
  await serve(page)
  await page.goto('/broker')
  await expect(page.getByTestId('broker-card-upstox')).toBeVisible()
  if (larger) await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
}

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`Select Broker on the phone, ${screen.name} (M3.4)`, () => {
    test.use({ viewport: { width: screen.width, height: screen.height }, hasTouch: true, isMobile: true })

    test('does not scroll sideways, and Sign out stays on the screen', async ({ page }, info) => {
      await open(page, screen.larger)
      const width = await page.evaluate(() => ({
        scroll: document.documentElement.scrollWidth,
        client: document.documentElement.clientWidth,
      }))
      expect(width.scroll, 'no sideways page scroll').toBeLessThanOrEqual(width.client)
      const signOut = page.getByRole('button', { name: 'Sign out' })
      await expect(signOut).toBeVisible()
      const box = (await signOut.boundingBox()) as DOMRect
      expect(box.x, 'Sign out starts on the screen').toBeGreaterThanOrEqual(0)
      expect(box.x + box.width, 'Sign out ends on the screen').toBeLessThanOrEqual(screen.width)
      await info.attach(`select-broker-${screen.width}`, {
        body: await page.screenshot(),
        contentType: 'image/png',
      })
    })
  })
}
