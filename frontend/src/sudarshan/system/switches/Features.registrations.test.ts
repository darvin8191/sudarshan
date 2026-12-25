/**
 * The Features page needs all three registrations (CLAUDE.md, "Adding a page"): a route, a known
 * path on the Flask side, and a way in from the navigation (M20.8, D25).
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { profileMenuItems } from '@/config/navigation'

const FRONTEND = process.cwd()
const read = (...parts: string[]) => readFileSync(join(FRONTEND, ...parts), 'utf8')

describe('the Features page registrations', () => {
  it('has a route in App.tsx, inside the app shell', () => {
    const app = read('src', 'App.tsx')
    expect(app).toContain(
      "const Features = lazy(() => import('@/sudarshan/system/switches/Features'))"
    )
    const shell = app.slice(app.indexOf('<Route element={<Layout />}>'))
    expect(shell.slice(0, shell.indexOf('</Route>'))).toContain(
      '<Route path="/system/switches" element={<Features />} />'
    )
  })

  it('is a known path for Flask', () => {
    expect(read('..', 'blueprints', 'react_app.py')).toContain(
      '@react_bp.route("/system/switches", strict_slashes=False)\ndef react_system_switches():\n    return serve_react_app()'
    )
  })

  it('is in the profile menu under System, just before Admin, and the System page links to it', () => {
    const item = profileMenuItems.find((one) => one.href === '/system/switches')
    expect([item?.label, item?.group]).toEqual(['Features', 'System'])
    const hrefs = profileMenuItems.map((one) => one.href)
    expect(hrefs.indexOf('/system/switches')).toBe(hrefs.indexOf('/admin') - 1)
    expect(read('src', 'sudarshan', 'pages', 'System.tsx')).toContain('to="/system/switches"')
  })
})
