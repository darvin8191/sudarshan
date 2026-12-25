/**
 * The Phone notifications page needs all three registrations (CLAUDE.md, "Adding a page"): a
 * route, a known path on the Flask side, and a way in from the navigation. Its worker is a file of
 * its own at the root of the build, held to an address no page has.
 */
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { profileMenuItems } from '@/config/navigation'
import { PAGE, WORKER_SCOPE, WORKER_URL } from './types'

const FRONTEND = process.cwd()
const APP = readFileSync(join(FRONTEND, 'src', 'App.tsx'), 'utf8')
const FLASK = readFileSync(join(FRONTEND, '..', 'blueprints', 'react_app.py'), 'utf8')

describe('the Phone notifications page registrations', () => {
  it('has a route in App.tsx, inside the app shell', () => {
    const shell = APP.slice(APP.indexOf('<Route element={<Layout />}>'))
    expect(shell.slice(0, shell.indexOf('</Route>'))).toContain(
      `<Route path="${PAGE}" element={<PhoneNotifications />} />`
    )
  })

  it('runs its shell part once, inside the router and outside every page', () => {
    const router = APP.slice(APP.indexOf('<BrowserRouter>'), APP.indexOf('<Routes>'))
    expect(router).toContain('<AppPhone />')
    expect(APP.split('<AppPhone />')).toHaveLength(2)
  })

  it('is a known path for Flask, and so is its worker with its held scope', () => {
    expect(FLASK).toContain(
      `@react_bp.route("${PAGE}", strict_slashes=False)\ndef react_phone_notifications():\n    return serve_react_app()`
    )
    const worker = FLASK.slice(FLASK.indexOf(`@react_bp.route("${WORKER_URL}")`))
    expect(worker.slice(0, 900)).toContain(`["Service-Worker-Allowed"] = "${WORKER_SCOPE}"`)
    expect(existsSync(join(FRONTEND, 'public', WORKER_URL))).toBe(true)
  })

  it('is in the profile menu after the pages of the other channels', () => {
    const hrefs = profileMenuItems.map((item) => item.href)
    expect(profileMenuItems.find((item) => item.href === PAGE)?.label).toBe('Phone notifications')
    expect(hrefs.indexOf(PAGE)).toBe(hrefs.indexOf('/alerts') + 1)
  })
})
