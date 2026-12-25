/**
 * Select Broker on the phone (v0.19.0 phone review L1), in a real browser: the page where the
 * owner starts a manual Upstox login when the morning's auto-login has failed. At 360 x 800, and
 * at 320 x 640 with Larger text, it does not scroll sideways and Sign out stays on the screen;
 * every control is a 48 dp target, and the logged-in broker's Active mark is ink on its tint with
 * a tick (the review's leftovers).
 * Broker Configuration on the same two screens (v0.20.0 phone review L3): its back link, broker
 * box, key boxes, Save and Forget this broker are 48 dp targets, each proved by a tap inside the
 * target and outside the 36 px control it was (20 px for the back link); and so are the answers
 * of its two questions (Cancel, End session and save, Sign out and forget).
 * Nothing reaches a server: every answer is a fixture here. Every value is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-broker-select.spec.ts
 */
import { expect, type Locator, type Page, test } from '@playwright/test'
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

    test('every control is a 48 dp target, and the logged-in broker is marked in ink on its tint', async ({ page }) => {
      await open(page, screen.larger)
      const small = await page.evaluate(() =>
        [...document.querySelectorAll<HTMLElement>('a[href], button, input, select')]
          .filter((el) => {
            const box = el.getBoundingClientRect()
            if (box.width === 0 || box.height === 0) return false
            return box.height < 47.5 || (el.tagName !== 'INPUT' && box.width < 47.5)
          })
          .map((el) => `${el.tagName} ${(el.textContent || el.getAttribute('aria-label') || '').trim()} ${el.getBoundingClientRect().height}`)
      )
      expect(small, 'controls under 48 dp').toEqual([])

      // Active: the D look's ink on its tint (6.12:1), a tick beside the word.
      const badge = page.getByTestId('broker-card-upstox').getByText('Active')
      const look = await badge.evaluate((el) => {
        const style = getComputedStyle(el)
        return { ink: style.color, fill: style.backgroundColor, tick: el.querySelector('svg') !== null }
      })
      const tokens = await page.evaluate(() => {
        const probe = document.createElement('span')
        probe.style.cssText = 'color: var(--live-ink); background-color: var(--live-tint)'
        document.body.appendChild(probe)
        const style = getComputedStyle(probe)
        const found = { ink: style.color, fill: style.backgroundColor }
        probe.remove()
        return found
      })
      expect(look).toEqual({ ...tokens, tick: true })
      await expect(page.getByRole('link', { name: 'Documentation' })).toHaveCount(0)

      // Sign out, tapped at its edge, asks first.
      const signOut = page.getByRole('button', { name: 'Sign out' })
      await signOut.scrollIntoViewIfNeeded()
      await tapBelowMiddle(page, (await signOut.boundingBox()) as DOMRect)
      const asked = page.getByRole('dialog')
      await expect(asked).toBeVisible()
      // v0.21.0 phone review L5: the question takes no tap for 500 ms after it opens (the second
      // tap of a double tap on Sign out), and both answers are 48 dp, tapped at the edge.
      const cancel = asked.getByRole('button', { name: 'Cancel', exact: true })
      await cancel.tap()
      await page.waitForTimeout(150)
      await expect(asked, 'a tap just after it opened does nothing').toBeVisible()
      await page.waitForTimeout(600)
      const heights = await asked
        .getByRole('button')
        .evaluateAll((buttons) => buttons.map((el) => el.getBoundingClientRect().height))
      expect(heights).toHaveLength(2)
      expect(Math.min(...heights), 'both answers are 48 dp').toBeGreaterThanOrEqual(47.5)
      // v0.27.0: a question taller than the phone scrolls its text; its title and answers stay.
      const whole = (await asked.boundingBox()) as DOMRect
      expect(whole.y, 'the question starts on the screen').toBeGreaterThanOrEqual(0)
      expect(whole.y + whole.height, 'and ends on it').toBeLessThanOrEqual(screen.height)
      await tapBelowMiddle(page, (await cancel.boundingBox()) as DOMRect)
      await expect(asked, 'Cancel takes a tap at its edge').toHaveCount(0)

      // A saved broker's Edit keys, tapped at its edge, opens its keys.
      const edit = page.getByRole('link', { name: 'Edit Zerodha keys' })
      await edit.scrollIntoViewIfNeeded()
      await tapBelowMiddle(page, (await edit.boundingBox()) as DOMRect)
      await expect(page).toHaveURL(/\/broker\/config\?broker=zerodha$/)
      await expect(page.getByRole('heading', { name: 'Broker Configuration' })).toBeVisible()
    })
  })
}

/**
 * A tap 22 px below a control's middle: inside a 48 dp target (24 px each way, 27 with Larger
 * text), outside the 36 px control it was (18 px each way, 20.25 with Larger text).
 */
async function tapBelowMiddle(page: Page, box: { x: number; y: number; width: number; height: number }) {
  await page.touchscreen.tap(box.x + Math.min(box.width / 2, 40), box.y + box.height / 2 + 22)
}

/**
 * A question's answer, tapped at its edge once the question takes taps (500 ms after it opens):
 * both answers are 48 dp targets, and the question closes on the tap.
 */
async function answerAtEdge(page: Page, question: Locator, answer: string) {
  await expect(question).toBeVisible()
  await page.waitForTimeout(600)
  const heights = await question
    .getByRole('button')
    .evaluateAll((buttons) => buttons.map((el) => el.getBoundingClientRect().height))
  expect(heights).toHaveLength(2)
  expect(Math.min(...heights), 'both answers are 48 dp').toBeGreaterThanOrEqual(47.5)
  const button = question.getByRole('button', { name: answer, exact: true })
  await button.scrollIntoViewIfNeeded()
  await tapBelowMiddle(page, (await button.boundingBox()) as DOMRect)
  await expect(question, `${answer} takes a tap at its edge`).toHaveCount(0)
}

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`Broker Configuration on the phone, ${screen.name} (v0.20.0 phone review L3)`, () => {
    test.use({ viewport: { width: screen.width, height: screen.height }, hasTouch: true, isMobile: true })

    test('every control is a 48 dp target, and a tap at its edge works', async ({ page }, info) => {
      if (screen.larger)
        await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
      await serve(page)
      // A save or a forget is refused in words here, so the page and its list stay as they are.
      const writes: string[] = []
      await page.route('**/api/broker/credentials/**', (route) => {
        const url = new URL(route.request().url())
        writes.push(`${route.request().method()} ${url.pathname}${url.search}`)
        return route.fulfill(json({ status: 'error', message: 'Not changed in this test.' }, 409))
      })
      await page.goto('/broker/config?broker=upstox')
      await expect(page.getByRole('heading', { name: 'Broker Configuration' })).toBeVisible()
      await expect(page.getByLabel('API Secret')).toBeVisible()

      const small = await page.evaluate(() =>
        [...document.querySelectorAll<HTMLElement>('a[href], button, input, select')]
          .filter((el) => {
            const box = el.getBoundingClientRect()
            if (box.width === 0 || box.height === 0) return false
            return box.height < 47.5 || (el.tagName !== 'INPUT' && box.width < 47.5)
          })
          .map((el) => `${el.tagName} ${(el.textContent || el.id).trim()} ${el.getBoundingClientRect().height}`)
      )
      await info.attach(`broker-config-${screen.width}`, { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' })
      expect(small, 'controls under 48 dp').toEqual([])
      const width = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
      expect(width, 'no sideways page scroll').toBeLessThanOrEqual(0)

      // The address to register can be read to its last letter, and Forget stands clear of Save.
      const whole = page.getByTestId('redirect-whole')
      await expect(whole).toHaveText(await page.locator('#broker-redirect-url').inputValue())
      expect(await whole.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0)
      const [saveBox, forgetBox] = await Promise.all(
        ['Save', 'Forget this broker'].map((name) => page.getByRole('button', { name, exact: true }).boundingBox())
      )
      expect((forgetBox?.y ?? 0) - (saveBox?.y ?? 0) - (saveBox?.height ?? 0)).toBeGreaterThanOrEqual(15.5)

      // Each key box takes a tap at its edge.
      for (const id of ['broker-field-api_key', 'broker-field-api_secret', 'broker-redirect-url']) {
        const box = page.locator(`#${id}`)
        await box.scrollIntoViewIfNeeded()
        await tapBelowMiddle(page, (await box.boundingBox()) as DOMRect)
        await expect(box, `${id} takes a tap at its edge`).toBeFocused()
      }

      // Save, with a new secret for Upstox (logged in): its question opens, and nothing is sent.
      await page.locator('#broker-field-api_secret').fill('new-secret-value')
      const save = page.getByRole('button', { name: 'Save', exact: true })
      await save.scrollIntoViewIfNeeded()
      await tapBelowMiddle(page, (await save.boundingBox()) as DOMRect)
      const endSession = page.getByRole('dialog', { name: 'End your Upstox session?' })
      await answerAtEdge(page, endSession, 'Cancel')
      expect(writes, 'Cancel sends nothing').toEqual([])
      await tapBelowMiddle(page, (await save.boundingBox()) as DOMRect)
      await answerAtEdge(page, endSession, 'End session and save')
      await expect(page.getByText('Not changed in this test.')).toBeVisible()
      expect(writes).toEqual(['PUT /api/broker/credentials/upstox?sign_out=true'])

      // Forget this broker: its question opens.
      const forget = page.getByRole('button', { name: 'Forget this broker' })
      await forget.scrollIntoViewIfNeeded()
      await tapBelowMiddle(page, (await forget.boundingBox()) as DOMRect)
      const forgetIt = page.getByRole('dialog', { name: 'Forget Upstox?' })
      await answerAtEdge(page, forgetIt, 'Cancel')
      expect(writes).toHaveLength(1)
      await forget.scrollIntoViewIfNeeded()
      await tapBelowMiddle(page, (await forget.boundingBox()) as DOMRect)
      await answerAtEdge(page, forgetIt, 'Sign out and forget')
      await expect.poll(() => writes).toEqual([
        'PUT /api/broker/credentials/upstox?sign_out=true',
        'DELETE /api/broker/credentials/upstox?sign_out=true',
      ])

      // The back link, as a 48 dp row.
      const back = page.getByRole('link', { name: 'Back to Select Broker' })
      await back.scrollIntoViewIfNeeded()
      await tapBelowMiddle(page, (await back.boundingBox()) as DOMRect)
      await expect(page).toHaveURL(/\/broker$/)
      await expect(page.getByTestId('broker-card-upstox')).toBeVisible()
    })
  })
}
