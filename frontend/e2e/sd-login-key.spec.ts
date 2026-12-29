/**
 * SUDARSHAN M2.1: the key of the login codes on Profile, TOTP, on a phone at 360 x 800 and on its
 * side at 800 x 360: a new key from the first tap to "in use", and a page the phone closed meanwhile.
 *
 *   npx playwright test -c playwright.sd.config.ts sd-login-key
 *
 * Each step asserts: no sideways scroll; every button and link of the card at least 48 CSS px high; no
 * colour-contrast finding from axe; and no key on the screen until it is asked for by name.
 */
import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, test } from '@playwright/test'
import { notHere, watchUnrouted } from './sd-routes'

const routes = watchUnrouted()
const KEY = 'MADEUPKEYFORTHISTESTONLYAAAAAAAA' // made up here
const DOT =
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='
const MADE = '28 Dec 16.40'
const DATA = { key: KEY, link: `otpauth://totp/SUDARSHAN:owner?secret=${KEY}`, qr: DOT, made: MADE }
const ON = {
  status: 'success',
  totp_enabled: true,
  totp_required_for_login: true,
  totp_required_for_mcp: true,
  totp_required_for_password_reset: true,
  last_totp_verified_at: '2026-12-28T08:12:05.123456Z',
}

async function open(page: Page, waiting = false) {
  await routes.catchUnrouted(page)
  await page.route(
    (url) => url.hostname !== '127.0.0.1' && url.hostname !== 'localhost',
    (route) => route.abort()
  )
  const said = (data: unknown) => ({ status: 'success', data })
  const answers: Record<string, unknown> = {
    '/auth/session-status': {
      status: 'success',
      authenticated: true,
      logged_in: true,
      broker: 'upstox',
      user: 'owner',
      api_key: 'test-key',
      broker_session_expired: false,
      active_sessions: 1,
    },
    '/auth/csrf-token': { csrf_token: 'test' },
    '/auth/app-info': said({}),
    '/auth/analyzer-mode': said({ analyze_mode: false }),
    '/auth/profile-data': said({ username: 'owner', smtp_settings: null }),
    '/auth/2fa/status': ON,
    '/api/broker/capabilities': said({ broker_type: 'equity', leverage_config: false }),
    '/api/websocket/config': { status: 'success', websocket_url: 'ws://127.0.0.1:1/none' },
    '/api/websocket/apikey': { status: 'success', api_key: 'test-key' },
    '/api/master-contract/status': { status: 'success', total_symbols: 120_345 },
    '/sudarshan/risk/state': said({ stage: 'off' }),
    '/sudarshan/login-key/api/state': said({ two_factor: true, waiting, made: waiting ? MADE : '' }),
    '/sudarshan/login-key/api/new': said(DATA),
    '/sudarshan/login-key/api/confirm': said({ made: MADE }),
    '/sudarshan/login-key/api/check': said({
      words:
        'That code is from the key in use: keep this entry in your authenticator app. Any other ' +
        'one for your own sign-in here does not work and can be deleted. One named Family view ' +
        'belongs to a family member: keep it.',
    }),
    '/sudarshan/login-key/api/drop': {
      status: 'error',
      kind: 'nothing_waits',
      message:
        'No new key waits here any more: it is kept for 10 minutes. To see which entry in your app is ' +
        'the right one, type its code here. Or close this and make a new key again.',
    },
  }
  const posted: { path: string; body: unknown }[] = []
  for (const [path, body] of Object.entries(answers))
    await page.route(`**${path}`, (route) => {
      const request = route.request()
      if (request.method() === 'POST') posted.push({ path, body: request.postDataJSON() })
      return route.fulfill({ json: body })
    })
  await page.route('**/socket.io/**', (route) => route.abort())
  // Read by the shell or by Profile's other tabs, and left unanswered on purpose.
  for (const path of [
    '/sudarshan/session/today',
    '/sudarshan/system/api/status',
    '/api/broker/credentials',
    '/api/broker/list',
    '/api/system/permissions',
  ])
    await page.route(`**${path}*`, (route) => route.fulfill(notHere()))
  await page.goto('/profile?tab=totp')
  await expect(page.locator('[data-login-key]')).toBeVisible()
  return posted
}

async function check(page: Page, step: string, shot: string) {
  const card = `[data-login-key="${step}"]`
  await expect(page.locator(card)).toBeVisible()
  const found = await page.evaluate((inside) => {
    const small: string[] = []
    for (const each of document.querySelectorAll<HTMLElement>(`${inside} a, ${inside} button`)) {
      const { width, height } = each.getBoundingClientRect()
      if (width < 47.5 || height < 47.5) small.push(`${each.textContent} ${width}x${height}`)
    }
    const doc = document.documentElement
    return { small, sideways: doc.scrollWidth > doc.clientWidth }
  }, card)
  expect(found).toEqual({ small: [], sideways: false })
  const scan = await new AxeBuilder({ page }).include(card).withRules(['color-contrast']).analyze()
  expect(scan.violations.map((each) => each.nodes.map((node) => node.target).join(' '))).toEqual([])
  await page.locator(card).screenshot({ path: test.info().outputPath(`${shot}.png`) })
}

for (const phone of [
  { name: '360 x 800', viewport: { width: 360, height: 800 } },
  { name: '800 x 360, on its side', viewport: { width: 800, height: 360 } },
]) {
  test.describe(`the key of the login codes at ${phone.name}`, () => {
    test.use({
      viewport: phone.viewport,
      deviceScaleFactor: 2,
      hasTouch: true,
      isMobile: true,
      userAgent: 'Mozilla/5.0 (Linux; Android 16; Pixel 9) AppleWebKit/537.36 Chrome/143 Mobile',
    })

    test('a new one, from the password to its first code', async ({ page }) => {
      const posted = await open(page)
      await check(page, 'rest', '1-rest')
      await page.getByRole('button', { name: 'Make a new key' }).tap()
      await page.getByLabel('Your SUDARSHAN password').fill('test-password')
      await page.getByLabel('The code your app shows now').fill('123456')
      await check(page, 'ask', '2-ask')
      await page.getByRole('button', { name: 'Make a new key' }).tap()
      await check(page, 'waits', '3-new-key')
      await expect(page.getByText(KEY)).toHaveCount(0)
      await expect(page.getByRole('link', { name: 'Open in the authenticator app' })).toHaveAttribute(
        'href',
        DATA.link
      )
      await page.getByRole('button', { name: 'Show the key and its QR code' }).tap()
      await expect(page.getByText(KEY)).toBeVisible()
      await check(page, 'waits', '4-shown')
      await page.getByRole('button', { name: 'Hide the key and its QR code' }).tap()
      await page.getByLabel('The code of the new entry').fill('654321')
      await page.getByRole('button', { name: 'Use the new key' }).tap()
      await check(page, 'done', '5-done')
      expect(posted).toEqual([
        { path: '/sudarshan/login-key/api/new', body: { password: 'test-password', code: '123456' } },
        { path: '/sudarshan/login-key/api/confirm', body: { code: '654321' } },
      ])
    })

    test('a page the phone closed meanwhile goes on with the first code', async ({ page }) => {
      await open(page, true)
      await check(page, 'waits', '6-closed-meanwhile')
      await expect(page.getByText(/it waits for its first code/)).toBeVisible()
      await page.getByRole('button', { name: 'Keep the old key' }).tap()
      await expect(page.getByRole('button', { name: 'Check it' })).toBeVisible()
      await check(page, 'waits', '7-waits-no-more')
      await page.getByRole('button', { name: 'Close' }).tap()
      await check(page, 'rest', '8-rest-again')
    })

    test('any entry of the app is checked by its code, at any time (E33)', async ({ page }) => {
      const posted = await open(page)
      await page.getByRole('button', { name: 'Check an entry' }).tap()
      await page.getByLabel('The code of an entry in your app').fill('123456')
      await check(page, 'check', '9-check')
      await page.getByRole('button', { name: 'Check it' }).tap()
      await expect(page.getByText(/^That code is from the key in use/)).toBeVisible()
      await check(page, 'done', '10-in-use')
      expect(posted).toEqual([{ path: '/sudarshan/login-key/api/check', body: { code: '123456' } }])
    })
  })
}
