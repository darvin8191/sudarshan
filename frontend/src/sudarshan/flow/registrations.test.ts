import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { menuGroups, profileMenuItems } from '@/config/navigation'
import { familyBarItems, familyMoreItems } from '@/sudarshan/family/navigation'
import { flowPath, LINKED_INDICES, PAGE } from './link'
import { NEAR } from './types'

/**
 * The Order flow page is not done until all three registrations are present (CLAUDE.md, "Pages and
 * docs"), the phone chart links to it, the family's own menu does not, and it speaks the app's words.
 */
const SRC = join(process.cwd(), 'src')
const read = (...path: string[]) => readFileSync(join(...path), 'utf8')

describe('the Order flow page is registered three times', () => {
  it('has its route in App.tsx, inside the full-width layout', () => {
    const app = read(SRC, 'App.tsx')
    expect(app).toContain("const OrderFlow = lazy(() => import('@/sudarshan/pages/OrderFlow'))")
    const fullWidth = app.split('<Route element={<FullWidthLayout />}>')[1]?.split('</Route>')[0]
    expect(fullWidth).toContain(`<Route path="${PAGE}" element={<OrderFlow />} />`)
  })

  it('has the same path in react_app.py, so a refresh is a known route', () => {
    const flask = read(SRC, '..', '..', 'blueprints', 'react_app.py')
    expect(flask).toContain(
      `@react_bp.route("${PAGE}", strict_slashes=False)\ndef react_order_flow():\n    return serve_react_app()`
    )
  })

  it('has one entry in the menu, under Analyse', () => {
    expect(profileMenuItems.filter((item) => item.href === PAGE)).toHaveLength(1)
    const analyse = menuGroups(profileMenuItems, { phone: true }).find((g) => g.group === 'Analyse')
    expect(analyse?.items.find((item) => item.href === PAGE)?.label).toBe('Order flow')
  })

  it('is not in the menu of a family member', () => {
    const hrefs = [...familyBarItems, ...familyMoreItems].map((item) => item.href)
    expect(hrefs.length).toBeGreaterThan(3)
    expect(hrefs.filter((href) => href.includes('flow'))).toEqual([])
  })
})

describe("the phone chart's link", () => {
  it('opens the instrument charted, and an index by its near future', () => {
    expect(flowPath('SBIN', 'NSE')).toBe('/order-flow?symbol=SBIN&exchange=NSE')
    expect(flowPath('M&M', 'NSE')).toBe('/order-flow?symbol=M%26M&exchange=NSE')
    expect(flowPath('NIFTY', 'NSE_INDEX')).toBe('/order-flow?i=NIFTY')
    expect(LINKED_INDICES).toEqual(NEAR)
  })

  it('is not there where order flow does not follow the instrument', () => {
    expect(flowPath('INDIAVIX', 'NSE_INDEX')).toBeNull()
    expect(flowPath('GOLDM05JAN27FUT', 'MCX')).toBeNull()
  })

  it("stands in the chart's settings", () => {
    expect(read(SRC, 'sudarshan', 'chart', 'ChartPage.tsx')).toContain(
      'flow={flowPath(symbol, exchange)}'
    )
  })
})

describe('the words the page uses', () => {
  const folder = join(SRC, 'sudarshan', 'flow')
  const files = [
    ...readdirSync(folder)
      .filter((name) => /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name))
      .map((name) => join(folder, name)),
    join(SRC, 'sudarshan', 'pages', 'OrderFlow.tsx'),
  ]
  /** Quoted strings and JSX text, with the comments taken out. */
  const visible = (source: string) => {
    const code = source
      .replace(/\/\*[\s\S]*?\*\//g, ' ')
      .split('\n')
      .map((line) => line.replace(/\/\/.*$/, ''))
      .join('\n')
    return [
      ...(code.match(/'[^'\n]*'|"[^"\n]*"|`[^`]*`/g) ?? []),
      ...(code.match(/>[^<>{}]+</g) ?? []),
    ].filter((text) => text.includes(' '))
  }

  it('reads every source file of the page', () => {
    expect(files.length).toBeGreaterThanOrEqual(12)
  })

  it.each([
    ['"Live" for the feed: it says "Real-time"', /\blive\b/i],
    ['"arm", "armed" or "arming"', /\barm(ed|ing)?\b/i],
    ['"paper trading" or "virtual trading"', /\b(paper|virtual) trading\b/i],
    ['a status code', /\b(HTTP|status code)\b|\b[45]\d\d\b/],
  ])('never shows %s', (_what, word) => {
    const found = files.flatMap((name) =>
      visible(read(name))
        .filter((text) => word.test(text))
        .map((text) => `${name}: ${text}`)
    )
    expect(found).toEqual([])
  })
})
