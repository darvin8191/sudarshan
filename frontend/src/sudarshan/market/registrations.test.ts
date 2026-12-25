import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { menuGroups, profileMenuItems } from '@/config/navigation'
import { hasOwnHeading } from '@/sudarshan/layout/PageStrip'

/** Market today is not done until its three registrations are present (CLAUDE.md, "Adding a page"). */
const SRC = join(process.cwd(), 'src')
const read = (...path: string[]) => readFileSync(join(...path), 'utf8')

describe('Market today is registered three times', () => {
  it('has its route in App.tsx, inside the standard layout', () => {
    const app = read(SRC, 'App.tsx')
    expect(app).toContain("const MarketPage = lazy(() => import('@/sudarshan/market/MarketPage'))")
    const standard = app
      .split('<Route element={<Layout />}>')[1]
      ?.split('<Route element={<FullWidthLayout />}>')[0]
    expect(standard).toContain('<Route path="/market" element={<MarketPage />} />')
  })

  it('has the same path in react_app.py, so a refresh is a known route, and its bridge in app.py', () => {
    expect(read(SRC, '..', '..', 'blueprints', 'react_app.py')).toContain(
      '@react_bp.route("/market", strict_slashes=False)'
    )
    expect(read(SRC, '..', '..', 'app.py')).toContain('app.register_blueprint(sudarshan_market_bp)')
  })

  it('has its entry in the menu under Analyse, and writes its own title', () => {
    const analyse = menuGroups(profileMenuItems, { phone: true }).find(
      (section) => section.group === 'Analyse'
    )
    expect(analyse?.items.find((item) => item.href === '/market')?.label).toBe('Market today')
    expect(hasOwnHeading('/market')).toBe(true)
  })
})

describe('the words Market today uses', () => {
  const dir = join(SRC, 'sudarshan', 'market')
  const files = readdirSync(dir).filter((name) => /\.tsx?$/.test(name) && !name.includes('.test.'))

  it.each([
    ['"Live" for the feed: it says "Real-time"', /['"`>][^'"`<>\n]*\bLive\b/],
    ['a forecast', /\b(bullish|bearish|will (rise|fall)|expected to)\b/i],
    ['a dark style or hsl(var())', /\bdark:|hsl\(var\(/],
  ])('never shows %s', (_what, word) => {
    const code = (name: string) => read(dir, name).replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, ' ')
    expect(files.length).toBeGreaterThanOrEqual(9)
    expect(files.filter((name) => word.test(code(name)))).toEqual([])
  })
})
