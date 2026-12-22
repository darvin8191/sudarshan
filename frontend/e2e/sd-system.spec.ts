/**
 * The assistant's card on the System page (`/system`) on the phone (M17.9, U8), in a real browser:
 * on and not connected (the address to add in Claude and its Copy button), and connected (which app,
 * since when, the last read). At 360 x 800, and at 320 x 640 with Larger text, nothing sticks out
 * sideways, a long address wraps, and every control is a 48 dp target. Disconnect asks first and is
 * sent once. Nothing reaches a server: every answer is a fixture here, and every value is made up.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-system.spec.ts
 */
import { expect, type Page, test } from '@playwright/test'
import { watchUnrouted } from './sd-routes'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')
const { catchUnrouted } = watchUnrouted()

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const NOW = Date.now()
const ADDRESS = 'https://a-rather-long-name-for-one-server.example.invalid/mcp'
const READS = [
  'Prices: quotes, market depth, price history, option chains and indicators.',
  "Today's books: orders, trades, positions, holdings and funds.",
  'Your trade journal: trades with your notes, a day, the statistics and the reports.',
]

function assistant(over: object = {}) {
  return {
    switched_on: true,
    read_only: true,
    write_scope_offered: false,
    approval_required: true,
    running: true,
    registered: true,
    address: ADDRESS,
    words: 'The assistant is switched on, read-only. It cannot place, change or cancel orders.',
    connected: false,
    apps: [],
    last_read: null,
    reads: READS,
    ...over,
  }
}

const CONNECTED = {
  connected: true,
  apps: [{ name: 'Claude', since_ms: NOW - 50 * 3_600_000 }],
  last_read: { at_ms: NOW - 600_000, what: 'Portfolio: one tab’s holdings' },
}

async function serve(page: Page, card: object, sent: string[]) {
  if (!(await catchUnrouted(page))) return
  const status = {
    watch: { at: NOW / 1000, release: 'v0.26.0', heartbeat: null, checks: [], age_s: 5, stale: false },
    drill: null,
    assistant: card,
    sessions: 1,
  }
  const answers: Record<string, () => ReturnType<typeof json>> = {
    '/sudarshan/system/api/status': () => json({ status: 'success', data: status }),
    '/sudarshan/system/api/assistant/disconnect': () => {
      sent.push('disconnect')
      return json({ status: 'success', message: 'Every AI connection is ended.', data: {} })
    },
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
  for (const [path, answer] of Object.entries(answers)) {
    await page.route(
      (url) => url.pathname === path,
      (route) => route.fulfill(answer())
    )
  }
  // The app's live connection is not this page's: it stays down here.
  await page.route(
    (url) => url.pathname.startsWith('/socket.io/'),
    (route) => route.abort()
  )
}

async function open(page: Page, card: object, larger = false, sent: string[] = []) {
  if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
  await serve(page, card, sent)
  await page.goto('/system')
  const shown = page.getByRole('region', { name: 'AI assistant' })
  await expect(shown).toBeVisible()
  await page.evaluate(() => document.fonts.ready)
  return shown
}

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`The assistant's card on the phone, ${screen.name} (U8)`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      hasTouch: true,
      isMobile: true,
    })

    for (const [state, card] of [
      ['on and not connected', assistant()],
      ['connected', assistant(CONNECTED)],
    ] as const) {
      test(`${state}: nothing sticks out and every control is a 48 dp target`, async ({ page }) => {
        const shown = await open(page, card, screen.larger)
        await shown.getByText('What it can read').click()
        await expect(shown.getByText(READS[1])).toBeVisible()
        const out = await shown.evaluate((region, width) => {
          return [region, ...region.querySelectorAll('*')]
            .filter((el) => el.getBoundingClientRect().right > width + 0.5)
            .map((el) => `${el.tagName} ${(el.textContent ?? '').slice(0, 40)}`)
        }, screen.width)
        expect(out).toEqual([])
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(screen.width)
        const small = await shown.locator('button, summary').evaluateAll((all) =>
          all
            .map((el) => ({ name: el.textContent, height: el.getBoundingClientRect().height }))
            .filter((box) => box.height < 48)
        )
        expect(small).toEqual([])
      })
    }
  })
}

test.describe("The assistant's card says how things stand (U8)", () => {
  test.use({ viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true })

  test('not connected: the address to add in Claude; connected: who, and the last read', async ({
    page,
  }) => {
    const shown = await open(page, assistant())
    await expect(shown.getByTestId('connection')).toHaveText('No AI app is connected.')
    await expect(shown.getByText(ADDRESS)).toBeVisible()
    await expect(shown.getByRole('button', { name: 'Copy the address' })).toBeVisible()
  })

  test('connected: who, since when, and what it last read; no address', async ({ page }) => {
    const shown = await open(page, assistant(CONNECTED))
    await expect(shown.getByTestId('connection')).toHaveText(
      /^Connected: Claude \(since .+\)\. Last read .+: Portfolio: one tab’s holdings\.$/
    )
    await expect(shown.getByText(ADDRESS)).toHaveCount(0)
  })

  test('Disconnect asks first, is sent once, and says what it did', async ({ page }) => {
    const sent: string[] = []
    const shown = await open(page, assistant(CONNECTED), false, sent)
    await shown.getByRole('button', { name: 'Disconnect the assistant' }).click()
    const asked = page.getByRole('alertdialog').or(page.getByRole('dialog'))
    await expect(asked).toContainText('Every AI connection to SUDARSHAN ends now.')
    expect(sent).toEqual([])
    await page.waitForTimeout(600) // the sheet's own guard against a tap that opened it
    await asked.getByRole('button', { name: 'Disconnect', exact: true }).click()
    await expect(shown.getByRole('status')).toHaveText('Every AI connection is ended.')
    expect(sent).toEqual(['disconnect'])
  })
})
