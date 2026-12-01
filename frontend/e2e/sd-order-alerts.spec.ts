/**
 * Order alerts (`/alerts`) on the phone (v0.19.0 phone review L2), in a real browser: the page
 * where the owner picks which orders each channel tells him about. It is headed "Order alerts",
 * every choice on it is a 48 dp target (the order boxes, each channel's switch, Send test and the
 * setup link), and its badges keep their contrast. Nothing reaches a server: every answer is a
 * fixture here, and no tick is pressed. Every value is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-order-alerts.spec.ts
 */
import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, test } from '@playwright/test'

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

const GROUPS = ['orders_placed', 'orders_cancelled', 'gtt_orders']
const channel = (
  name: string,
  label: string,
  enabled: boolean,
  status: { configured: boolean; ready: boolean; detail: string }
) => ({
  name,
  label,
  setup_path: `/${name}`,
  uses_webhook: name === 'slack' || name === 'discord',
  enabled,
  categories: GROUPS,
  status,
})

/** Telegram ready, WhatsApp on but not paired, Slack on with no webhook, Discord off. */
const LIST = {
  categories: [
    { id: 'orders_placed', label: 'Orders placed', description: 'Every order sent to Upstox.' },
    { id: 'orders_cancelled', label: 'Cancels', description: 'An order cancelled.' },
    { id: 'gtt_orders', label: 'GTT orders', description: 'A GTT placed or changed.' },
  ],
  channels: [
    channel('telegram', 'Telegram', true, {
      configured: true,
      ready: true,
      detail: 'Telegram is ready.',
    }),
    channel('whatsapp', 'WhatsApp', true, {
      configured: true,
      ready: false,
      detail: 'Pair a phone on the WhatsApp page.',
    }),
    channel('slack', 'Slack', true, {
      configured: false,
      ready: false,
      detail: 'Save a Slack webhook first.',
    }),
    channel('discord', 'Discord', false, {
      configured: false,
      ready: false,
      detail: 'Save a Discord webhook first.',
    }),
  ],
}

async function serve(page: Page) {
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => {
      caught.outside.push(route.request().url())
      return route.abort()
    }
  )
  const answers: Record<string, () => ReturnType<typeof json>> = {
    '/alerts/channels': () => json({ status: 'success', data: LIST }),
    '/auth/session-status': () =>
      json({
        status: 'success',
        authenticated: true,
        logged_in: true,
        user: 'owner',
        broker: 'upstox',
        broker_session_expired: false,
        active_sessions: 1,
      }),
    '/auth/csrf-token': () => json({ csrf_token: 'token' }),
    '/auth/app-info': () => json({ status: 'success', version: 'test' }),
    '/auth/analyzer-mode': () =>
      json({ status: 'success', data: { analyze_mode: true, mode: 'analyze' } }),
    '/api/broker/capabilities': () =>
      json({ status: 'success', data: { broker_type: 'stock', broker_name: 'upstox' } }),
    '/sudarshan/risk/state': () => json({ status: 'success', data: { stage: 'off' } }),
  }
  await page.route(
    (url) => /^\/(api|auth|sudarshan|socket\.io|admin|alerts)\//.test(url.pathname),
    (route) => {
      const path = new URL(route.request().url()).pathname
      const answer = answers[path]
      if (answer) return route.fulfill(answer())
      // The app's live connection is not this page's: it stays down here.
      if (path.startsWith('/socket.io/')) return route.abort()
      caught.unrouted.push(path)
      return route.fulfill(json({ status: 'error', message: 'Not answered in this test.' }, 404))
    }
  )
}

async function open(page: Page, larger: boolean) {
  if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
  await serve(page)
  await page.goto('/alerts')
  await expect(page.getByRole('checkbox', { name: 'Orders placed on Telegram' })).toBeVisible()
  if (larger) await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
}

/** The box a thumb can land on: the control's own, or the label around it when larger. */
async function targets(page: Page, selector: string) {
  return page.locator(selector).evaluateAll((controls) =>
    controls.map((control) => {
      const own = control.getBoundingClientRect()
      const label = control.closest('label')?.getBoundingClientRect()
      const box = label && label.width * label.height > own.width * own.height ? label : own
      return {
        name: control.getAttribute('aria-label') || control.textContent?.trim() || '?',
        width: Math.round(box.width),
        height: Math.round(box.height),
      }
    })
  )
}

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`Order alerts on the phone, ${screen.name} (M6.8)`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      hasTouch: true,
      isMobile: true,
    })

    test('is headed Order alerts and names SUDARSHAN', async ({ page }) => {
      await open(page, screen.larger)
      await expect(page.getByRole('heading', { level: 1, name: 'Order alerts' })).toBeVisible()
      await expect(page.getByText(/Choose where SUDARSHAN tells you about your orders/)).toBeVisible()
    })

    test('every order box, switch and button is a 48 dp target', async ({ page }) => {
      await open(page, screen.larger)
      const small = [
        ...(await targets(page, 'main [role="checkbox"]')),
        ...(await targets(page, 'main [role="switch"]')),
        ...(await targets(page, 'main button:not([role]), main a[href]')),
      ].filter(({ width, height }) => width < 48 || height < 48)
      expect(small, 'targets under 48 dp').toEqual([])
      expect(await page.locator('main [role="checkbox"]').count()).toBe(12)
      expect(await page.locator('main [role="switch"]').count()).toBe(4)
    })

    test('a tap at the edge of an order box still ticks it', async ({ page }) => {
      await open(page, screen.larger)
      const sent: unknown[] = []
      await page.route('**/alerts/channels/telegram', (route) => {
        sent.push(route.request().postDataJSON())
        const telegram = LIST.channels[0]
        return route.fulfill(
          json({ status: 'success', data: { ...telegram, categories: ['orders_cancelled', 'gtt_orders'] } })
        )
      })
      const box = page.getByRole('checkbox', { name: 'Orders placed on Telegram' })
      // In the middle of the screen, clear of the bottom bar.
      await box.evaluate((control) => control.scrollIntoView({ block: 'center' }))
      // 20 px up and left of the box's centre: inside a 48 dp target, outside the 16 px box.
      const target = await box.evaluate((control) => {
        const own = control.getBoundingClientRect()
        return { x: own.left + own.width / 2 - 20, y: own.top + own.height / 2 - 20 }
      })
      await page.touchscreen.tap(target.x, target.y)
      await expect(box).toHaveAttribute('aria-checked', 'false')
      expect(sent).toEqual([{ categories: ['orders_cancelled', 'gtt_orders'] }])
    })

    test('its badges keep their contrast', async ({ page }) => {
      await open(page, screen.larger)
      await expect(page.getByText('Ready', { exact: true })).toBeVisible()
      await expect(page.getByText('Not ready', { exact: true })).toBeVisible()
      await expect(page.getByText('Needs setup', { exact: true })).toBeVisible()
      const scan = await new AxeBuilder({ page })
        .include('main')
        .withRules(['color-contrast'])
        .analyze()
      expect(scan.violations.flatMap((v) => v.nodes.map((node) => node.html))).toEqual([])
    })
  })
}
