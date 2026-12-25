/**
 * Sandbox Charges (`/sandbox/commissions`) on the phone (v0.19.0 phone review L5), in a real
 * browser: the page where the owner enters his broker's brokerage plan once, so that every
 * sandbox fill pays what a live one would. At 360 x 800, and at 320 x 640 with Larger text, the
 * page does not scroll sideways, its plan inputs and Save are 48 dp targets, and one amount can
 * be typed and saved. Nothing reaches a server: every answer is a fixture here. Every value is
 * synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-sandbox-charges.spec.ts
 */
import { expect, type Page, test } from '@playwright/test'
import { chargeSettings, costReport } from '../src/test/sandboxChargesFixture'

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

async function serve(page: Page, saved: unknown[]) {
  await page.route(
    (url) => !['localhost', '127.0.0.1'].includes(url.hostname),
    (route) => {
      caught.outside.push(route.request().url())
      return route.abort()
    }
  )
  const settings = chargeSettings()
  const answers: Record<string, (body: unknown) => ReturnType<typeof json>> = {
    '/sandbox/commissions/api/settings': (body) => {
      if (body) saved.push(body)
      return json({ status: 'success', message: 'Saved. Applies to the next trade.', data: settings })
    },
    '/sandbox/commissions/api/report': () => json({ status: 'success', data: costReport() }),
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
    (url) => /^\/(api|auth|sudarshan|socket\.io|admin|sandbox\/[a-z]+\/api)\//.test(url.pathname),
    (route) => {
      const path = new URL(route.request().url()).pathname
      const answer = answers[path]
      if (answer) return route.fulfill(answer(route.request().postDataJSON()))
      // The app's live connection is not this page's: it stays down here.
      if (path.startsWith('/socket.io/')) return route.abort()
      caught.unrouted.push(path)
      return route.fulfill(json({ status: 'error', message: 'Not answered in this test.' }, 404))
    }
  )
}

async function open(page: Page, larger: boolean, saved: unknown[] = [], path = '/sandbox/commissions') {
  if (larger) await page.addInitScript(() => localStorage.setItem('sudarshan-text', 'large'))
  await serve(page, saved)
  await page.goto(path)
  await expect(page.getByRole('heading', { level: 1, name: /Sandbox Charges/ })).toBeVisible()
  if (larger) await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
}

/** What sticks out past the screen's right edge, by its text, and the page's width. */
async function sideways(page: Page, width: number) {
  return page.evaluate((screen) => {
    const out = [...document.querySelectorAll('main *')]
      .filter((el) => {
        const box = el.getBoundingClientRect()
        if (box.width === 0 || box.right <= screen + 0.5) return false
        // Inside a scroller of its own, past its edge, is that scroller's business.
        for (let up = el.parentElement; up && up !== document.body; up = up.parentElement) {
          const style = getComputedStyle(up)
          if (/(auto|scroll|hidden)/.test(style.overflowX)) return false
        }
        return true
      })
      .map((el) => `${el.tagName.toLowerCase()} "${(el.textContent ?? '').trim().slice(0, 40)}"`)
    return { page: document.documentElement.scrollWidth, out: out.slice(0, 8) }
  }, width)
}

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`Sandbox Charges on the phone, ${screen.name} (M1.7)`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      hasTouch: true,
      isMobile: true,
    })

    test('the plan does not scroll sideways', async ({ page }) => {
      await open(page, screen.larger)
      await expect(page.getByLabel(/amount per executed order/).first()).toBeVisible()
      expect(await sideways(page, screen.width)).toEqual({ page: screen.width, out: [] })
    })

    test('the transaction costs do not scroll sideways', async ({ page }) => {
      await open(page, screen.larger, [], '/sandbox/commissions?tab=report')
      await expect(page.getByRole('tab', { name: /Transaction Costs/, selected: true })).toBeVisible()
      await page.waitForLoadState('networkidle')
      expect(await sideways(page, screen.width)).toEqual({ page: screen.width, out: [] })
    })

    test('every plan input and Save are 48 dp targets', async ({ page }) => {
      await open(page, screen.larger)
      const inputs = page.getByLabel(/(amount per executed order|percentage of trade value)$/)
      await expect(inputs.first()).toBeVisible()
      const small = await inputs.evaluateAll((all) =>
        all
          .map((input) => ({ name: input.getAttribute('aria-label'), ...input.getBoundingClientRect().toJSON() }))
          .filter((box) => box.height < 48 || box.width < 48)
          .map(({ name, width, height }) => `${name}: ${Math.round(width)} x ${Math.round(height)}`)
      )
      expect(small).toEqual([])
      expect(await inputs.count()).toBe(16)
      for (const name of ['Save charges', 'Reset to defaults']) {
        const box = (await page.getByRole('button', { name }).boundingBox()) as DOMRect
        expect(box.height, `${name} height`).toBeGreaterThanOrEqual(48)
      }
    })

    test('the top links and the two tabs are 48 dp targets (v0.21.0 phone review L6)', async ({ page }) => {
      await open(page, screen.larger)
      const small: string[] = []
      for (const link of ['Sandbox Config', 'My P&L', 'Charges', 'Calculator']) {
        const box = (await page.getByRole('link', { name: link }).boundingBox()) as DOMRect
        if (box.height < 47.5 || box.width < 47.5) small.push(`${link}: ${box.width} x ${box.height}`)
      }
      const tabs = page.getByRole('tab')
      await expect(tabs).toHaveCount(2)
      for (const tab of await tabs.all()) {
        const box = (await tab.boundingBox()) as DOMRect
        if (box.height < 47.5 || box.width < 47.5) small.push(`tab: ${box.width} x ${box.height}`)
      }
      expect(small).toEqual([])
      expect(await sideways(page, screen.width)).toEqual({ page: screen.width, out: [] })
      // A tap 22 px below a tab's middle, outside the 30 px tab it was, changes the tab.
      const report = page.getByRole('tab', { name: /Transaction Costs/ })
      // To the middle of the screen: the edge of it lies under the bottom bar.
      await report.evaluate((el) => el.scrollIntoView({ block: 'center' }))
      const box = (await report.boundingBox()) as DOMRect
      await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2 + 22)
      await expect(report).toHaveAttribute('aria-selected', 'true')
    })

    test('every entry of the avatar menu is a 48 dp target (v0.21.0 phone review L7)', async ({ page }) => {
      await open(page, screen.larger)
      await page.getByRole('button', { name: 'Open user menu' }).tap()
      const entries = page.getByRole('menuitem')
      await expect(entries.first()).toBeVisible()
      const heights = await entries.evaluateAll((all) =>
        // The laid-out height: the menu opens with a short zoom, which the box on screen follows.
        all.map((el) => ({ name: (el.textContent ?? '').trim(), height: (el as HTMLElement).offsetHeight }))
      )
      expect(heights.length, 'entries measured').toBeGreaterThan(5)
      expect(heights.map((each) => each.name)).toEqual(expect.arrayContaining(['Market alerts', 'Logout']))
      expect(heights.filter((each) => each.height < 47.5)).toEqual([])
    })

    test('the Charge sandbox trades switch is a 48 dp target, and its label toggles it too', async ({ page }) => {
      await open(page, screen.larger)
      const toggle = page.getByRole('switch', { name: 'Charge sandbox trades' })
      await expect(toggle).toBeChecked()
      // What a tap can land on, asked of the page itself: how far from the switch's middle a
      // point still belongs to the switch. Adding the pseudo-element's inset to the box read 68 x 48
      // while the real area was 64 x 44 (the inset starts inside the border; v0.21.0 phone review L1).
      await toggle.evaluate((el) => el.scrollIntoView({ block: 'center' }))
      const target = await toggle.evaluate((el) => {
        const box = el.getBoundingClientRect()
        const x = box.left + box.width / 2
        const y = box.top + box.height / 2
        const reach = (dx: number, dy: number) => {
          let far = 0
          for (let step = 0.5; step <= 60; step += 0.5) {
            const hit = document.elementFromPoint(x + dx * step, y + dy * step)
            if (!hit || !el.contains(hit)) break
            far = step
          }
          return far
        }
        return { width: reach(-1, 0) + reach(1, 0), height: reach(0, -1) + reach(0, 1) }
      })
      expect(target.height, 'target height').toBeGreaterThanOrEqual(47.5)
      expect(target.width, 'target width').toBeGreaterThanOrEqual(47.5)
      // 23 px from its middle: inside the 48 dp target, outside the 24 px switch (27 with Larger text).
      const box = (await toggle.boundingBox()) as DOMRect
      await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2 + 23)
      await expect(toggle, 'a tap at the edge switches it off').not.toBeChecked()
      await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2 - 23)
      await expect(toggle, 'and on again').toBeChecked()
      await page.getByText('Charge sandbox trades', { exact: true }).tap()
      await expect(toggle, 'the label toggles it').not.toBeChecked()
    })

    test('one amount typed on the phone is saved', async ({ page }) => {
      const saved: unknown[] = []
      await open(page, screen.larger, saved)
      const amount = page.getByLabel(/amount per executed order/).first()
      await amount.fill('15')
      const save = page.getByRole('button', { name: 'Save charges' })
      await save.scrollIntoViewIfNeeded()
      await save.tap()
      await expect.poll(() => saved.length).toBe(1)
      const sent = saved[0] as { segments: Record<string, { flat: string }> }
      expect(Object.values(sent.segments).map((each) => each.flat)).toContain('15')
    })
  })
}
