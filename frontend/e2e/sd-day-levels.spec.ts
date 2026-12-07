/**
 * SUDARSHAN N12.5 (M16.6): the day's P&L levels in the Reports settings, on a phone: 360 x 800 and
 * 320 x 640 with Larger text, with touch. Nothing set at first; a level typed is saved once, from
 * the settings' version; half of "gave back" is not saved and says which box to fill. No sideways
 * scroll, every box and button a 48 dp target. Every answer is a fixture here and nothing reaches
 * a server; every value is synthetic.
 *
 *   npx playwright test -c playwright.sd.config.ts e2e/sd-day-levels.spec.ts
 */
import { expect, type Page, test } from '@playwright/test'
import { watchUnrouted } from './sd-routes'

const routes = watchUnrouted()
const json = (body: unknown, status = 200) => ({
  status,
  contentType: 'application/json',
  body: JSON.stringify(body),
})
const ok = (data: unknown) => json({ status: 'success', enabled: true, data })

interface Levels {
  loss_paise: number | null
  profit_paise: number | null
  giveback_pct: number | null
  giveback_floor_paise: number | null
}

async function serve(page: Page, larger: boolean) {
  if (larger)
    await page.addInitScript(() => {
      localStorage.setItem('sudarshan-text', 'large')
    })
  await routes.catchUnrouted(page)
  const kept: { version: number; levels: Levels; writes: unknown[] } = {
    version: 3,
    levels: { loss_paise: null, profit_paise: null, giveback_pct: null, giveback_floor_paise: null },
    writes: [],
  }
  await page.route('**/socket.io/**', (route) => route.abort())
  const answers: Record<string, () => ReturnType<typeof json>> = {
    '/auth/session-status': () =>
      json({
        status: 'success',
        authenticated: true,
        logged_in: true,
        user: 'owner',
        broker: 'upstox',
        api_key: 'test-key',
        broker_session_expired: false,
        active_sessions: 1,
      }),
    '/auth/csrf-token': () => json({ csrf_token: 'token' }),
    '/auth/app-info': () => json({ status: 'success', version: 'test' }),
    '/auth/analyzer-mode': () => json({ status: 'success', data: { analyze_mode: false } }),
    '/sudarshan/risk/state': () => json({ status: 'success', data: { stage: 'off' } }),
    '/api/broker/capabilities': () =>
      json({ status: 'success', data: { broker_type: 'equity', leverage_config: false } }),
    '/api/websocket/apikey': () => json({ status: 'success', api_key: 'test-key' }),
    '/api/websocket/config': () =>
      json({ status: 'success', websocket_url: 'ws://127.0.0.1:1/none' }),
    '/admin/api/timings': () => json({ status: 'success', data: [], market_status: [] }),
    '/admin/api/holidays': () => json({ status: 'success', data: [] }),
    '/sudarshan/alerts/api/state': () =>
      json({ status: 'success', data: { enabled: true, alerts: [], groups: [] } }),
    '/sudarshan/journal/api/state': () =>
      ok({ enabled: true, fills_today: 0, open_trips: 0, last_reconcile_ms: null, limits: {} }),
    '/sudarshan/journal/api/reports': () => ok([]),
    '/sudarshan/journal/api/settings': () =>
      ok({
        capital_base_paise: null,
        eod_on: true,
        brief_on: true,
        weekly_on: true,
        monthly_on: true,
        fy_on: true,
        report_language: 'en',
        charges_plan: 'plus',
        version: kept.version,
        alerts_on: true,
        desk_state: 'on',
        rate_card: { version: 'card 1', from_day: 20261001 },
        times: {
          brief: '08:45',
          eod: '15:50',
          check: '16:05',
          weekly: 'Sunday 18:00',
          monthly: 'the 1st at 07:00',
          fy: '1 April 07:00, and again 4 April 07:00',
        },
      }),
  }
  await page.route(
    (url) => /^\/(api|auth|sudarshan|admin)\//.test(url.pathname),
    (route) => {
      const request = route.request()
      const path = new URL(request.url()).pathname
      if (path === '/sudarshan/journal/api/day/levels') {
        if (request.method() === 'PUT') {
          const body = request.postDataJSON() as Partial<Levels> & { version: number }
          kept.writes.push(body)
          const { version: _version, ...change } = body
          kept.levels = { ...kept.levels, ...change }
          kept.version += 1
          return route.fulfill(ok({ id: null, version: kept.version, words: null }))
        }
        return route.fulfill(ok({ ...kept.levels, version: kept.version, spoken: [] }))
      }
      const answer = answers[path]
      return answer ? route.fulfill(answer()) : route.fallback()
    }
  )
  await page.goto('/reports?view=settings')
  await expect(page.getByRole('heading', { name: "Day's P&L levels" })).toBeVisible()
  await page.addStyleTag({ content: '.tsqd-parent-container { display: none !important; }' })
  return kept
}

for (const screen of [
  { name: '360 x 800', width: 360, height: 800, larger: false },
  { name: '320 x 640 with Larger text', width: 320, height: 640, larger: true },
]) {
  test.describe(`the day's P&L levels at ${screen.name}`, () => {
    test.use({
      viewport: { width: screen.width, height: screen.height },
      hasTouch: true,
      isMobile: true,
    })

    test('nothing is set at first; a level typed is saved once, from the settings version', async ({
      page,
    }, info) => {
      const kept = await serve(page, screen.larger)
      if (screen.larger) await expect(page.locator('html')).toHaveAttribute('data-text', 'large')
      const card = page.getByRole('region', { name: "Day's P&L levels" })
      const loss = card.getByLabel("Tell me when today's loss reaches (₹)")
      await expect(loss).toHaveValue('')
      await expect(card.getByRole('button', { name: 'No changes to save' })).toBeDisabled()
      await expect(card.getByText('Each speaks once a day, on Telegram.', { exact: false })).toBeVisible()

      await loss.fill('5,000')
      await expect(card.getByText(/Will say: "Today's P&L reached −₹5,000\.00/)).toBeVisible()
      // half of "gave back" cannot be saved, and the empty box says why
      await card.getByLabel('this share of its best (%)').fill('40')
      await expect(card.getByText(/Gave back needs both boxes/)).toBeVisible()
      await expect(card.getByRole('button', { name: 'Save levels' })).toBeDisabled()
      await card.getByLabel('once the best has passed (₹)').fill('3000')

      const shape = await card.evaluate((el) => {
        const doc = document.documentElement
        const small = [...el.querySelectorAll<HTMLElement>('input, button')]
          .map((control) => control.getBoundingClientRect())
          .filter((box) => box.height < 47.5 || box.width < 47.5).length
        const box = el.getBoundingClientRect()
        return { sideways: doc.scrollWidth > doc.clientWidth, small, right: box.right, wide: doc.clientWidth }
      })
      expect(shape.sideways).toBe(false)
      expect(shape.small).toBe(0)
      expect(shape.right).toBeLessThanOrEqual(shape.wide)
      await card.screenshot({ path: info.outputPath('day-levels.png') })

      await card.getByRole('button', { name: 'Save levels' }).tap()
      await expect(card.getByRole('button', { name: 'No changes to save' })).toBeDisabled()
      expect(kept.writes).toEqual([
        { loss_paise: 500_000, giveback_pct: 40, giveback_floor_paise: 300_000, version: 3 },
      ])
      await expect(loss).toHaveValue('5000')
    })
  })
}
