/**
 * The Features page (`/system/switches`) on the phone (M20.8, D25), in a real browser: each feature
 * with its state and its button, the sheet that asks for the password, a change followed to its
 * answer while the app itself is away, market hours, a change that waits for the close, and a server
 * that cannot do it, which names its README and shows no command.
 * At 360 x 800, and at 320 x 640 with Larger text, nothing sticks out sideways
 * and every control is a 48 dp target. The server's answers are its own code's, written by
 * sudarshan/switches/tests/test_switches_answers.py; nothing reaches a server.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-features.spec.ts
 */
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, type Locator, type Page, test } from '@playwright/test'
import { watchUnrouted } from './sd-routes'

test.skip(({ browserName }) => browserName !== 'chromium', 'the phone specs run on Chromium only')
const { catchUnrouted } = watchUnrouted()

const FIXTURE = '../src/sudarshan/system/switches/state.answers.json'
const ANSWERS = JSON.parse(readFileSync(fileURLToPath(new URL(FIXTURE, import.meta.url)), 'utf8'))
const PASSWORD = 'Fake-Pass-123!' // pragma: allowlist secret
const SHOTS = process.env.SD_SHOTS

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})

/** What the server says; a test changes `state` as the change goes on. 'away': it is restarting. */
interface Server {
  state: object | 'away'
  change: (body: Record<string, string>) => ReturnType<typeof json>
  asked: Record<string, string>[]
}

async function serve(page: Page, server: Server) {
  if (!(await catchUnrouted(page))) return
  const answers: Record<string, () => ReturnType<typeof json>> = {
    '/sudarshan/switches/api/state': () =>
      server.state === 'away'
        ? { status: 502, contentType: 'text/html', body: '<h1>SUDARSHAN is restarting</h1>' }
        : json({ status: 'success', data: server.state }),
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
  await page.route(
    (url) => url.pathname === '/sudarshan/switches/api/change',
    (route) => {
      const body = route.request().postDataJSON()
      server.asked.push(body)
      return route.fulfill(server.change(body))
    }
  )
  // The app's live connection is not this page's: it stays down here.
  await page.route(
    (url) => url.pathname.startsWith('/socket.io/'),
    (route) => route.abort()
  )
}

async function open(page: Page, state: object, larger = false): Promise<Server> {
  const server: Server = { state, change: () => json({ status: 'error' }, 500), asked: [] }
  if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
  await serve(page, server)
  await page.goto('/system/switches')
  // The first page of a run waits for the dev server to build it.
  const title = page.getByRole('heading', { name: 'Features', level: 1 })
  await expect(title).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText('Features', { exact: true })).toHaveCount(1) // one title
  await page.evaluate(() => document.fonts.ready)
  return server
}

const card = (page: Page, name: string) => page.getByRole('region', { name, exact: true })
const shot = async (page: Page, name: string, fullPage = true) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage })
}

/** Nothing of `root` sticks out sideways, the page does not scroll that way, and every control in
 * it is at least 48 CSS px high. */
async function fits(page: Page, root: Locator, width: number) {
  const out = await root.evaluate(
    (region, limit) =>
      [region, ...region.querySelectorAll('*')]
        .filter((el) => el.getBoundingClientRect().right > limit + 0.5)
        .map((el) => `${el.tagName} ${(el.textContent ?? '').slice(0, 40)}`),
    width
  )
  expect(out).toEqual([])
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width)
  const small = await root.locator('button, summary, a, input:not([hidden])').evaluateAll((all) =>
    all
      .map((el) => ({ name: el.textContent, height: el.getBoundingClientRect().height }))
      .filter((box) => box.height < 48)
  )
  expect(small).toEqual([])
}

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`The Features page on the phone, ${screen.name} (D25)`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      hasTouch: true,
      isMobile: true,
    })
    const main = (page: Page) => page.locator('main')

    for (const name of ['evening', 'changing', 'market', 'waits'] as const) {
      test(`${name}: nothing sticks out and every control is a 48 dp target`, async ({ page }) => {
        await open(page, ANSWERS[name], screen.larger)
        await expect(card(page, 'Changed on the server')).toBeVisible()
        await fits(page, main(page), screen.width)
        await shot(page, `${name}-${screen.width}`)
      })
    }

    for (const name of ['not_installed', 'stopped'] as const) {
      test(`${name}: the README is named, and no command is shown`, async ({ page }) => {
        await open(page, ANSWERS[name], screen.larger)
        const link = page.getByRole('link', { name: /^Open the README at GitHub/ })
        await expect(link).toHaveAttribute('href', ANSWERS[name].guide.url)
        await fits(page, main(page), screen.width)
        await shot(page, `${name}-${screen.width}`)
        await expect(page.getByRole('button', { name: /^(Turn|Copy)/ })).toHaveCount(0)
        expect(await main(page).innerText()).not.toMatch(/sudo|systemctl|curl /)
      })
    }

    test('the sheet with the password fits', async ({ page }) => {
      await open(page, ANSWERS.evening, screen.larger)
      await page.getByRole('button', { name: 'Turn on Watchlist sections' }).tap()
      const sheet = page.getByRole('dialog')
      await expect(sheet).toContainText('SUDARSHAN itself restarts')
      await page.waitForTimeout(600) // the sheet's own guard against the tap that opened it
      await fits(page, sheet, screen.width)
      await shot(page, `sheet-${screen.width}`, false)
    })
  })
}

test.describe('A change from the phone (D25)', () => {
  test.use({ viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true })

  test('is asked for once with the password, and followed while the app is away', async ({
    page,
  }) => {
    const server = await open(page, ANSWERS.evening)
    const lists = card(page, 'Watchlist sections and lists that follow')
    await lists.getByRole('button').tap()
    const sheet = page.getByRole('dialog')
    await page.waitForTimeout(600)
    await expect(sheet.getByRole('button', { name: 'Turn on', exact: true })).toBeDisabled()
    await sheet.getByLabel('Your SUDARSHAN password').fill(PASSWORD)
    const changing = ANSWERS.changing
    server.change = () => {
      server.state = changing
      return json({ status: 'success', data: { id: changing.change.id } }, 202)
    }
    await sheet.getByRole('button', { name: 'Turn on', exact: true }).tap()
    await expect(sheet).toHaveCount(0)
    await expect(lists.getByRole('status')).toHaveText('Turning on. Restarting SUDARSHAN itself.')
    await expect(page.getByRole('button', { name: 'Turn off Market alerts' })).toBeDisabled()

    server.state = 'away'
    await expect(lists.getByRole('status')).toContainText('SUDARSHAN is restarting')

    const { id, to } = changing.change
    const text = 'Watchlist sections and lists that follow: now on.'
    const done = { id, switch: 'watchlists', to, ok: true, waits: false, text, at: 1_798_468_260 }
    server.state = { ...ANSWERS.evening, last: [done] }
    await expect(lists.getByRole('status')).toHaveText(text)
    await expect(page.getByRole('button', { name: 'Turn off Market alerts' })).toBeEnabled()
    expect(server.asked).toEqual([{ switch: 'watchlists', to: 'on', password: PASSWORD }])
  })

  test('refused for a wrong password stays in the sheet, with the box empty again', async ({
    page,
  }) => {
    const server = await open(page, ANSWERS.evening)
    server.change = () => json({ status: 'error', message: 'That is not the password.' }, 403)
    await page.getByRole('button', { name: 'Turn off Market alerts' }).tap()
    const sheet = page.getByRole('dialog')
    await page.waitForTimeout(600)
    await sheet.getByLabel('Your SUDARSHAN password').fill('wrong')
    await sheet.getByRole('button', { name: 'Turn off', exact: true }).tap()
    await expect(sheet.getByRole('alert')).toHaveText('That is not the password.')
    await expect(sheet.getByLabel('Your SUDARSHAN password')).toHaveValue('')
    await fits(page, sheet, 360)
  })
})
