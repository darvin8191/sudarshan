/**
 * SUDARSHAN M10.6 (D13): the Phone notifications page on a phone, 360 x 800 with touch and on its
 * side at 800 x 360. The server's answers are the real bridge's, recorded in front of the real
 * sudarshan-push (src/sudarshan/push/bridge.answers.json). The browser's push manager is a fake put
 * in before the page loads: nothing asks a notification service, and the browser resolves no other
 * host.
 *
 *   npx playwright test -c playwright.sd.config.ts sd-phone-notifications
 *
 * Each screen asserts: no sideways scroll; every button, link and switch at least 48 x 48 CSS px; no
 * colour-contrast finding from axe. A screenshot of each is kept as a test artifact.
 */
import { readFileSync } from 'node:fs'
import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, test } from '@playwright/test'
import { notHere, watchUnrouted } from './sd-routes'

interface Recorded {
  method: string
  path: string
  status: number
  answer: { data?: { phones?: { label: string }[] } }
}
const RECORDING = JSON.parse(
  readFileSync(new URL('../src/sudarshan/push/bridge.answers.json', import.meta.url), 'utf8')
) as { now_ms: number; answers: Record<string, Recorded> }
const ANSWERS = RECORDING.answers
const NOW = RECORDING.now_ms // 10:15 IST, Tue 17 Nov 2026

const routes = watchUnrouted()

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})

/** What the browser is before the page loads. */
interface Browser {
  permission: NotificationPermission
  /** What Chrome's question ends with. */
  answer?: NotificationPermission
  /** This phone holds the subscription the recording calls "Pixel 9". */
  held?: boolean
}

/** A push manager, a permission and a worker's messages, all the page's own. */
async function fakePush(page: Page, browser: Browser) {
  await page.addInitScript((given) => {
    const listeners = new Set<(event: { data: unknown }) => void>()
    let next = given.held ? 2 : 1
    const made = (n: number, key: ArrayBuffer) => ({
      endpoint: `https://fcm.googleapis.com/fcm/send/SYNTH-${n}`,
      options: { applicationServerKey: key },
      toJSON() {
        return { endpoint: this.endpoint, keys: { p256dh: 'P256DH', auth: 'AUTH' } }
      },
      unsubscribe: async () => {
        held = null
        return true
      },
    })
    const bytes = (key: string) =>
      Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/')), (each) => each.charCodeAt(0))
    let held: ReturnType<typeof made> | null = given.held ? made(1, bytes(given.key).buffer) : null
    const registration = {
      scope: `${location.origin}/phone-notifications/`,
      active: { state: 'activated' },
      pushManager: {
        getSubscription: async () => held,
        subscribe: async (wanted: { applicationServerKey: Uint8Array }) => {
          held = made(next++, new Uint8Array(wanted.applicationServerKey).buffer)
          return held
        },
      },
    }
    Object.defineProperty(navigator, 'serviceWorker', {
      configurable: true,
      value: {
        register: async () => registration,
        getRegistration: async () => registration,
        addEventListener: (_type: string, listener: (event: { data: unknown }) => void) =>
          listeners.add(listener),
        removeEventListener: (_type: string, listener: (event: { data: unknown }) => void) =>
          listeners.delete(listener),
      },
    })
    const permission = {
      permission: given.permission,
      requestPermission: async () => {
        permission.permission = given.answer ?? 'granted'
        return permission.permission
      },
    }
    Object.defineProperty(window, 'Notification', { configurable: true, value: permission })
    Object.defineProperty(window, 'PushManager', { configurable: true, value: class {} })
    // How the test speaks for the worker and for Chrome's own settings.
    Object.assign(window, {
      workerSays: (data: unknown) => {
        for (const listener of [...listeners]) listener({ data })
      },
      allowInSettings: () => {
        permission.permission = 'default'
      },
    })
  }, { ...browser, key: (ANSWERS.empty.answer.data as { key: string }).key })
}

const workerSays = (page: Page, data: unknown) =>
  page.evaluate((said) => (window as unknown as { workerSays(d: unknown): void }).workerSays(said), data)

/** Answers the app's calls; each op of the page answers with the named recordings in turn. */
async function open(page: Page, browser: Browser, ops: Record<string, string[]>) {
  await page.clock.install({ time: new Date(NOW + 60_000) })
  await page.route(
    (url) => url.hostname !== '127.0.0.1' && url.hostname !== 'localhost',
    (route) => route.abort()
  )
  await fakePush(page, browser)
  const answers: Record<string, () => ReturnType<typeof json>> = {
    '/auth/session-status': () =>
      json({
        status: 'success', authenticated: true, logged_in: true, broker: 'upstox', user: 'owner',
        api_key: 'test-key', broker_session_expired: false, active_sessions: 1,
      }),
    '/auth/csrf-token': () => json({ csrf_token: 'test' }),
    '/auth/app-info': () => json({ status: 'success', data: {} }),
    '/auth/analyzer-mode': () => json({ status: 'success', data: { analyze_mode: false } }),
    '/api/broker/capabilities': () =>
      json({ status: 'success', data: { broker_type: 'equity', leverage_config: false } }),
    '/api/websocket/config': () => json({ status: 'success', websocket_url: 'ws://127.0.0.1:1/none' }),
    '/api/websocket/apikey': () => json({ status: 'success', api_key: 'test-key' }),
    '/api/master-contract/status': () => json({ status: 'success', total_symbols: 120345 }),
    '/sudarshan/risk/state': () => json({ status: 'success', data: { stage: 'off' } }),
    // Read by the shell or by the page a tap opens, and left unanswered on purpose.
    '/sudarshan/session/today': notHere,
    '/sudarshan/system/api/status': notHere,
  }
  const waiting = structuredClone(ops)
  const posted: { op: string; body: unknown }[] = []
  await page.route(
    (url) =>
      (url.hostname === '127.0.0.1' || url.hostname === 'localhost') &&
      /^\/(api|auth|sudarshan|admin|socket\.io)\//.test(url.pathname),
    (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname
      if (path.startsWith('/socket.io/')) return route.abort()
      const op = path.replace('/sudarshan/push/api/', '')
      if (op !== path) {
        if (request.method() !== 'GET') posted.push({ op, body: request.postDataJSON() })
        const names = waiting[op] ?? []
        const name = names.length > 1 ? names.shift() : names[0]
        const recorded = name ? ANSWERS[name] : undefined
        return recorded
          ? route.fulfill(json(recorded.answer, recorded.status))
          : routes.refuse(route)
      }
      const answer = answers[path]
      return answer ? route.fulfill(answer()) : routes.refuse(route)
    }
  )
  await page.goto('/phone-notifications')
  await page.clock.resume()
  await expect(page.getByRole('heading', { name: 'Phone notifications', level: 1 })).toBeVisible()
  return posted
}

/** Sideways scroll, small targets and contrast inside `scope`. */
async function checks(page: Page, scope: string) {
  const found = await page.evaluate((inside) => {
    const small: string[] = []
    let targets = 0
    for (const el of document.querySelectorAll<HTMLElement>(
      ['a[href]', 'button', '[role="switch"]'].map((each) => `${inside} ${each}`).join(',')
    )) {
      const box = el.getBoundingClientRect()
      if (box.width === 0 || box.height === 0 || el.closest('.tsqd-parent-container')) continue
      targets += 1
      if (box.width < 47.5 || box.height < 47.5) {
        small.push(`${el.getAttribute('aria-label') ?? el.textContent} ${box.width}x${box.height}`)
      }
    }
    const doc = document.documentElement
    return { sideways: doc.scrollWidth > doc.clientWidth, targets, small }
  }, scope)
  expect(found.sideways, 'no sideways scroll').toBe(false)
  expect(found.small, 'targets under 48 x 48').toEqual([])
  const scan = await new AxeBuilder({ page }).include(scope).withRules(['color-contrast']).analyze()
  expect(scan.violations.map((each) => each.nodes.map((node) => node.target).join(' '))).toEqual([])
  return found.targets
}

for (const phone of [
  { name: '360 x 800', viewport: { width: 360, height: 800 } },
  { name: '800 x 360, on its side', viewport: { width: 800, height: 360 } },
]) {
  test.describe(`Phone notifications at ${phone.name}`, () => {
    test.use({ viewport: phone.viewport, deviceScaleFactor: 2, hasTouch: true, isMobile: true })

    test('turned on from a tap, tested, and a kind switched on', async ({ page }, info) => {
      const posted = await open(
        page,
        { permission: 'default' },
        { state: ['empty'], devices: ['added'], test: ['tested'], settings: ['kinds_on'] }
      )
      await expect(page.getByText(/it stays the sure channel/)).toBeVisible()
      expect(await checks(page, 'main')).toBeGreaterThanOrEqual(8)
      await page.screenshot({ path: info.outputPath('phone-off.png'), fullPage: true })

      await page.getByRole('button', { name: 'Turn on' }).tap()
      await expect(page.locator('[data-here="on"]')).toBeVisible()
      await expect(page.getByText('Pixel 9 · Chrome (this one)')).toBeVisible()
      await expect(page.getByText(/Nothing is switched on yet/)).toBeVisible()
      expect(posted.map((each) => each.op)).toEqual(['devices'])

      await page.getByRole('button', { name: 'Send a test' }).tap()
      await expect(page.getByText(/^Sent at 10:15:00/)).toBeVisible()
      await workerSays(page, { type: 'sd-phone-test', at: NOW + 63_000 })
      await expect(page.getByText(/The test showed here at 10:16:03/)).toBeVisible()

      await page.getByRole('switch', { name: 'Fills and rejections' }).tap()
      await expect(page.getByRole('switch', { name: 'Fills and rejections' })).toBeChecked()
      expect(posted.at(-1)).toEqual({ op: 'settings', body: { version: 1, kinds: { orders: true } } })
      await expect(page.getByRole('switch', { name: 'Hide details' })).toBeChecked()
      await expect(page.getByText('Tap to see it in SUDARSHAN.')).toBeVisible()
      await checks(page, 'main')
      await page.screenshot({ path: info.outputPath('phone-on.png'), fullPage: true })
    })

    test('blocked: both places that block it, and Check again', async ({ page }, info) => {
      await open(page, { permission: 'denied' }, { state: ['empty'] })
      await expect(page.locator('[data-here="blocked"]')).toBeVisible()
      await expect(page.getByText(/icon at the left end of the address bar/)).toBeVisible()
      await expect(page.getByText(/Settings, then Apps, then Chrome/).first()).toBeVisible()
      await expect(page.getByRole('button', { name: 'Turn on' })).toHaveCount(0)
      await checks(page, 'main')
      await page.screenshot({ path: info.outputPath('phone-blocked.png'), fullPage: true })
      await page.evaluate(() =>
        (window as unknown as { allowInSettings(): void }).allowInSettings()
      )
      await page.getByRole('button', { name: 'Check again' }).tap()
      await expect(page.getByRole('button', { name: 'Turn on' })).toBeVisible()
    })

    test('switched off on the server: why, and the steps', async ({ page }, info) => {
      await open(page, { permission: 'default' }, { state: ['off'] })
      await expect(page.getByText('Phone notifications are switched off on the server.')).toBeVisible()
      await expect(page.getByText(/SUDARSHAN_PUSH=on/)).toBeVisible()
      await expect(page.getByRole('switch')).toHaveCount(0)
      await checks(page, 'main')
      await page.screenshot({ path: info.outputPath('phone-server-off.png'), fullPage: true })
    })

    test('the list: one that does not arrive, and Remove asked first', async ({ page }, info) => {
      const posted = await open(
        page,
        { permission: 'granted', held: true },
        { state: ['two_phones'], 'devices/remove': ['after_gone'] }
      )
      await expect(page.getByText(/last 3 messages could not be delivered/).first()).toBeVisible()
      await page.getByRole('button', { name: 'Remove Android phone · Chrome' }).tap()
      const dialog = page.getByRole('dialog', { name: 'Remove Android phone · Chrome?' })
      await expect(dialog).toBeVisible()
      await dialog.getByRole('button', { name: 'Remove' }).tap() // the tail of a double tap
      expect(posted).toEqual([])
      await page.waitForTimeout(700)
      await checks(page, '[role="dialog"]')
      await page.screenshot({ path: info.outputPath('phone-remove.png') })
      await dialog.getByRole('button', { name: 'Remove' }).tap()
      await expect(dialog).toBeHidden()
      expect(posted).toHaveLength(1)
    })

    test('a tapped notification moves this window, with no second one', async ({ page, context }) => {
      await open(page, { permission: 'granted', held: true }, { state: ['added'] })
      await page.evaluate(() => Object.assign(window, { sameWindow: true }))
      await workerSays(page, { type: 'sd-phone-open', url: '/system' })
      await expect(page).toHaveURL(/\/system$/)
      expect(await page.evaluate(() => 'sameWindow' in window), 'nothing was loaded again').toBe(true)
      expect(context.pages()).toHaveLength(1)
      await workerSays(page, { type: 'sd-phone-open', url: '/family/positions' })
      await expect(page).toHaveURL(/\/system$/)
    })
  })
}
