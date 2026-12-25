/**
 * The button under a Telegram message on the phone (M16.1, D25), in a real browser: its link opens a
 * page of the app; signed out, the login comes first and then that page, not the dashboard. With the
 * password alone, with the login code, and through a broker login that comes back to the dashboard.
 * Nothing reaches a server: every answer is a fixture here, and every value is made up.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-open-after-login.spec.ts
 */
import { expect, type Page, test } from '@playwright/test'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')
test.use({ viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true })

const PASSWORD = 'Fake-Pass-123!' // pragma: allowlist secret
/** Who is signed in, as far as this pretend server knows. */
type Session = 'nobody' | 'no broker' | 'ready'

interface Server {
  session: Session
  /** What the password is answered with. */
  login: () => { session: Session; body: object }
}

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})

async function serve(page: Page, server: Server) {
  const status = () => {
    if (server.session === 'nobody') return json({ status: 'error' }, 401)
    const ready = server.session === 'ready'
    return json({
      status: 'success',
      authenticated: true,
      logged_in: ready,
      user: 'owner',
      broker: ready ? 'upstox' : null,
      broker_session_expired: false,
      active_sessions: 1,
    })
  }
  const answers: Record<string, () => ReturnType<typeof json>> = {
    '/auth/session-status': status,
    '/auth/check-setup': () => json({ status: 'success', needs_setup: false }),
    '/auth/csrf-token': () => json({ csrf_token: 'token' }),
    '/auth/login': () => {
      const { session, body } = server.login()
      server.session = session
      return json(body)
    },
    '/auth/login/totp': () => {
      server.session = 'ready'
      return json({ status: 'success', broker: 'upstox', redirect: '/dashboard' })
    },
    '/auth/app-info': () => json({ status: 'success', version: 'test' }),
    '/auth/analyzer-mode': () =>
      json({ status: 'success', data: { analyze_mode: true, mode: 'analyze' } }),
    '/api/broker/capabilities': () =>
      json({ status: 'success', data: { broker_type: 'stock', broker_name: 'upstox' } }),
  }
  // The pages' own reads are not this spec's: they find nobody here.
  await page.route(
    (url) => /^\/(api|auth|sudarshan|admin|search|socket\.io)\//.test(url.pathname),
    (route) => {
      const answer = answers[new URL(route.request().url()).pathname]
      return route.fulfill(answer ? answer() : json({ status: 'error', message: 'not here' }, 404))
    }
  )
}

/** Tap the message's button: the link opens the app in a tab of its own. */
async function follow(page: Page, server: Server, path: string) {
  await serve(page, server)
  await page.goto(path)
}
async function signIn(page: Page) {
  await expect(page.getByLabel('Username')).toBeVisible({ timeout: 20_000 })
  await expect(page).toHaveURL(/\/login$/)
  await page.getByLabel('Username').fill('owner')
  await page.locator('#password').fill(PASSWORD)
  await page.locator('#password').press('Enter')
}
const RESUMED = {
  session: 'ready' as const,
  body: { status: 'success', broker: 'upstox', redirect: '/dashboard' },
}

test('signed in, the link opens its page', async ({ page }) => {
  await follow(page, { session: 'ready', login: () => RESUMED }, '/market-alerts')
  await expect(page.getByRole('link', { name: 'Dashboard' }).first()).toBeVisible({
    timeout: 20_000,
  })
  await expect(page).toHaveURL(/\/market-alerts$/)
})

test('signed out, the login comes first and then the page', async ({ page }) => {
  await follow(page, { session: 'nobody', login: () => RESUMED }, '/market-alerts')
  await signIn(page)
  await expect(page).toHaveURL(/\/market-alerts$/)
  // Once: the dashboard is the dashboard again.
  await page.getByRole('link', { name: 'Dashboard' }).first().tap()
  await expect(page).toHaveURL(/\/dashboard$/)
  await page.waitForTimeout(500)
  await expect(page).toHaveURL(/\/dashboard$/)
})

test('signed out with a login code, too', async ({ page }) => {
  const login = () => ({ session: 'nobody' as const, body: { status: 'totp_required' } })
  await follow(page, { session: 'nobody', login }, '/orderbook')
  await signIn(page)
  const code = page.locator('input[autocomplete="one-time-code"]').first()
  await code.fill('123456')
  await code.press('Enter')
  await expect(page).toHaveURL(/\/orderbook$/)
})

test('and through a broker login that comes back to the dashboard', async ({ page }) => {
  const server: Server = {
    session: 'nobody',
    login: () => ({ session: 'no broker', body: { status: 'success' } }),
  }
  await follow(page, server, '/positions')
  await signIn(page)
  await expect(page).toHaveURL(/\/broker$/)
  server.session = 'ready' // the owner logs in at Upstox, which sends the browser back
  await page.goto('/dashboard')
  await expect(page).toHaveURL(/\/positions$/)
})

test('a visit that only signs in ends on the dashboard, as before', async ({ page }) => {
  await follow(page, { session: 'nobody', login: () => RESUMED }, '/login')
  await signIn(page)
  await expect(page).toHaveURL(/\/dashboard$/)
})
