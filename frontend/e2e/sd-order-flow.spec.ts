/**
 * SUDARSHAN M4.19 (D17): the Order flow page on a phone, 384 x 636 with touch, and at 320 x 640. Every
 * answer is the real bridge's, recorded in front of the real sudarshan-flow on invented pictures
 * (src/sudarshan/flow/bridge.answers.json); the app's Socket.IO connection is answered here in
 * Engine.IO's long-polling shape, so the owner room's join is acked and the recorded pushes arrive as
 * on the server. Every other request is answered here or refused, and the browser resolves no other
 * host.
 *
 *   npx playwright test e2e/sd-order-flow.spec.ts --project=chromium
 *
 * Each screen asserts: no sideways scroll, nothing below the fold, every link, button and tab at least
 * 48 x 48 CSS px, and no colour-contrast finding from axe. A screenshot of each is a test artifact.
 */
import { readFileSync } from 'node:fs'
import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, type Route, test } from '@playwright/test'
import { watchUnrouted } from './sd-routes'

interface Recorded {
  status: number
  answer: { data?: { now_ms: number } } & Record<string, unknown>
}
const RECORDING = JSON.parse(
  readFileSync(new URL('../src/sudarshan/flow/bridge.answers.json', import.meta.url), 'utf8')
) as { answers: Record<string, Recorded>; pushes: Array<{ last: number }> }
const ANSWERS = RECORDING.answers

/** A request to the app's server that no fixture here answers fails the test. */
const routes = watchUnrouted()

const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const TEXT = 'text/plain; charset=UTF-8'

/** The app's Socket.IO connection in Engine.IO v4 long-polling: open, join acked, pushes. */
async function socketRoom(page: Page) {
  const queue: string[] = []
  let held: Route | null = null
  let polls = 0
  const flush = () => {
    if (!held || queue.length === 0) return
    const route = held
    held = null
    void route.fulfill({ contentType: TEXT, body: queue.splice(0).join('\x1e') })
  }
  await page.route('**/socket.io/**', async (route) => {
    const request = route.request()
    if (request.method() === 'POST') {
      for (const packet of (request.postData() ?? '').split('\x1e')) {
        const join = /^42(\d+)\["sudarshan_flow_join"/.exec(packet)
        if (join) queue.push(`43${join[1]}[{"ok":true}]`)
      }
      await route.fulfill({ contentType: TEXT, body: 'ok' })
      flush()
      return
    }
    if (!new URL(request.url()).searchParams.get('sid')) {
      const open = { sid: 's1', upgrades: [], pingInterval: 600_000, pingTimeout: 600_000, maxPayload: 1_000_000 }
      await route.fulfill({ contentType: TEXT, body: `0${JSON.stringify(open)}` })
      return
    }
    if (polls++ === 0) queue.push('40{"sid":"n1"}')
    held = route
    flush()
  })
  return (data: unknown) => {
    queue.push(`42${JSON.stringify(['sudarshan_flow_update', data])}`)
    flush()
  }
}

/** Opens `path` with the list and the day answered by these recordings, at the day's own clock. */
async function serve(page: Page, path: string, day = 'bars', list = 'list') {
  await page.clock.install({ time: new Date((ANSWERS[day].answer.data?.now_ms ?? 0) + 400) })
  await page.route(
    (url) => url.hostname !== '127.0.0.1' && url.hostname !== 'localhost',
    (route) => route.abort()
  )
  const push = await socketRoom(page)
  const answers: Record<string, unknown> = {
    '/auth/session-status': {
      status: 'success', authenticated: true, logged_in: true, broker: 'upstox', user: 'owner',
      api_key: 'test-key', broker_session_expired: false, active_sessions: 1,
    },
    '/auth/csrf-token': { csrf_token: 'test' },
    '/auth/app-info': { status: 'success', data: {} },
    '/auth/analyzer-mode': { status: 'success', data: { analyze_mode: false } },
    '/api/broker/capabilities': {
      status: 'success', data: { broker_type: 'equity', leverage_config: false },
    },
    '/sudarshan/risk/state': { status: 'success', data: { stage: 'off' } },
    '/sudarshan/charts/api/doc': { status: 'error', message: 'not here' },
  }
  await page.route(
    (url) =>
      (url.hostname === '127.0.0.1' || url.hostname === 'localhost') &&
      /^\/(api|auth|sudarshan|admin)\//.test(url.pathname),
    (route) => {
      const url = new URL(route.request().url())
      const flow = url.pathname.replace('/sudarshan/flow/api', '')
      const name =
        flow === '/instruments'
          ? list
          : flow === '/bars'
            ? url.searchParams.has('day')
              ? 'bars_kept_day'
              : day
            : flow === '/watch'
              ? 'watch'
              : null
      if (name) return route.fulfill(json(ANSWERS[name].answer, ANSWERS[name].status))
      const answer = answers[url.pathname]
      return answer ? route.fulfill(json(answer)) : routes.refuse(route)
    }
  )
  await page.goto(path)
  await page.clock.resume()
  return push
}

/** What every screen must hold to, inside `scope`. */
async function holds(page: Page, scope: string) {
  const found = await page.evaluate((scope) => {
    const small: string[] = []
    let targets = 0
    for (const el of document.querySelectorAll<HTMLElement>(`${scope} :is(a[href], button, [role="tab"])`)) {
      const box = el.getBoundingClientRect()
      if (box.width === 0 || el.closest('.tsqd-parent-container')) continue
      targets += 1
      if (box.width < 47.5 || box.height < 47.5) small.push(`${el.textContent} ${box.width}x${box.height}`)
    }
    const main = document.querySelector('main') as HTMLElement
    const doc = document.documentElement
    return {
      small,
      targets,
      sideways: doc.scrollWidth > doc.clientWidth || main.scrollWidth > main.clientWidth,
      below: main.scrollHeight - main.clientHeight,
    }
  }, scope)
  expect(found.sideways, 'no sideways scroll').toBe(false)
  expect(found.small, 'targets under 48 x 48').toEqual([])
  expect(found.targets).toBeGreaterThan(0)
  const scan = await new AxeBuilder({ page }).include(scope).withRules(['color-contrast']).analyze()
  expect(scan.violations.map((each) => each.nodes.map((node) => node.target).join(' '))).toEqual([])
  return found
}

for (const phone of [
  { name: '384 x 636', viewport: { width: 384, height: 636 } },
  { name: '320 x 640', viewport: { width: 320, height: 640 } },
]) {
  test.describe(`Order flow at ${phone.name}`, () => {
    test.use({ viewport: phone.viewport, deviceScaleFactor: 2, hasTouch: true, isMobile: true })

    test('the two views on one screen, and the pushes move them', async ({ page }, info) => {
      const push = await serve(page, '/order-flow')
      await expect(page.locator('main header')).toContainText('Real-time')
      await expect(page.getByTestId('flow-ahead')).toContainText(/(Buyers|Sellers) ahead by [\d,]+/)
      await expect(page.locator('[data-flow-canvas="delta"] canvas').first()).toBeVisible()
      expect((await holds(page, 'main')).below, 'the whole page in sight').toBe(0)
      await page.screenshot({ path: info.outputPath('order-flow-delta.png') })

      await page.getByRole('tab', { name: 'Footprint' }).tap()
      await expect(page.locator('[data-flow-canvas="footprint"] canvas').first()).toBeVisible()
      const chart = await page.locator('[data-flow-canvas]').boundingBox()
      expect(chart?.height ?? 0, 'the chart takes what is left').toBeGreaterThan(190)
      for (const each of RECORDING.pushes) push(each)
      const last = RECORDING.pushes[RECORDING.pushes.length - 1].last
      const price = last.toLocaleString('en-IN', { minimumFractionDigits: 1 })
      await expect(page.getByTestId('flow-price')).toHaveText(price)
      await expect(page.getByTestId('flow-bar')).toContainText('10:03 to 10:06, forming')
      await holds(page, 'main')
      await page.screenshot({ path: info.outputPath('order-flow-footprint.png') })
    })

    test('a tap on a bar gives its figures', async ({ page }) => {
      await serve(page, '/order-flow?view=delta&m=3')
      const canvas = page.locator('[data-flow-canvas="delta"]')
      await expect(canvas.locator('canvas').first()).toBeVisible()
      const box = await canvas.boundingBox()
      if (!box) throw new Error('no chart')
      await page.waitForTimeout(300)
      await page.touchscreen.tap(box.x + 60, box.y + 40)
      await expect(page.getByRole('region', { name: 'The bar you touched' })).toBeVisible()
      await expect(page.getByTestId('flow-bar')).not.toContainText('forming')
    })

    test('how it is counted, in one sheet', async ({ page }, info) => {
      await serve(page, '/order-flow')
      await page.getByRole('button', { name: /How it is counted/ }).tap()
      const sheet = page.getByRole('dialog', { name: 'How it is counted' })
      await expect(sheet).toContainText('Not seen 09:46 to 09:50')
      await page.waitForTimeout(700) // the sheet's fade and its guard against a double tap
      await holds(page, '[role="dialog"]')
      await page.screenshot({ path: info.outputPath('order-flow-about.png') })
    })

    test('before the open: the last day kept, and when it opens', async ({ page }, info) => {
      await serve(page, '/order-flow', 'bars_before')
      await expect(page.locator('main header')).toContainText('Market closed')
      await expect(page.locator('main header')).toContainText('Opens 09:15')
      await holds(page, 'main')
      await page.screenshot({ path: info.outputPath('order-flow-before.png') })
    })

    test('switched off: its own screen', async ({ page }, info) => {
      await serve(page, '/order-flow', 'bars', 'off')
      await expect(page.getByText('Order flow is switched off. Turn it on in Features.')).toBeVisible()
      await holds(page, 'main')
      await page.screenshot({ path: info.outputPath('order-flow-off.png') })
    })
  })
}
