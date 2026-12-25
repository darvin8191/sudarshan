import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { menuGroups, profileMenuItems } from '@/config/navigation'
import { hasOwnHeading } from '@/sudarshan/layout/PageStrip'

/**
 * The quick-order screen is not done until its three registrations are present (CLAUDE.md, "Adding
 * a page"); it speaks the app's words, and every order it sends goes through a sender the app has.
 */
const SRC = join(process.cwd(), 'src')
const read = (...path: string[]) => readFileSync(join(...path), 'utf8')
const dir = join(SRC, 'sudarshan', 'scalp')
const files = readdirSync(dir).filter((name) => /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name))
/** The code alone, its comments taken out. */
const code = (source: string) =>
  source
    .replace(/\/\*[\s\S]*?\*\//g, ' ')
    .split('\n')
    .map((line) => line.replace(/\/\/.*$/, ''))
    .join('\n')

describe('the quick-order screen is registered three times', () => {
  it('has its route in App.tsx, inside the standard layout', () => {
    const app = read(SRC, 'App.tsx')
    expect(app).toContain(
      "const QuickOrderPage = lazy(() => import('@/sudarshan/scalp/QuickOrderPage'))"
    )
    const standard = app
      .split('<Route element={<Layout />}>')[1]
      ?.split('<Route element={<FullWidthLayout />}>')[0]
    expect(standard).toContain('<Route path="/quick-order" element={<QuickOrderPage />} />')
  })

  it('has the same path in react_app.py, so a refresh is a known route', () => {
    const flask = read(SRC, '..', '..', 'blueprints', 'react_app.py')
    expect(flask).toContain('@react_bp.route("/quick-order", strict_slashes=False)')
  })

  it('has an entry in the phone’s menu, under Trade, right after Options', () => {
    const entry = profileMenuItems.find((item) => item.href === '/quick-order')
    expect(entry).toMatchObject({ label: 'Quick order', group: 'Trade' })
    const trade = menuGroups(profileMenuItems, { phone: true }).find(
      (section) => section.group === 'Trade'
    )
    const hrefs = trade?.items.map((item) => item.href) ?? []
    expect(hrefs[hrefs.indexOf('/quick-order') - 1]).toBe('/options')
  })

  it('writes its own title, so the frame puts none over it', () => {
    expect(hasOwnHeading('/quick-order', true)).toBe(true)
    expect(hasOwnHeading('/quick-order')).toBe(true)
  })
})

describe('what it sends goes through the app’s own senders', () => {
  it('and from one file: no other file here asks the server for anything but the lot size', () => {
    for (const name of files) {
      const source = code(read(dir, name))
      const asks = /\b(apiClient|webClient|authClient|axios)\b|\bfetch\(/.test(source)
      expect(asks, name).toBe(name === 'freeze.ts' || name === 'orders.ts')
      const sends = /placeOrder|closePosition\b|closePositionSend|closeLeg|closeAll/.test(source)
      expect(sends, name).toBe(name === 'orders.ts')
    }
    expect(code(read(dir, 'freeze.ts')).match(/\.post[^(]*\('[^']+'/g)).toHaveLength(1)
    expect(read(dir, 'freeze.ts')).toContain("('/symbol'")
    expect(code(read(dir, 'orders.ts')).match(/fetch\('[^']+'/g)).toEqual([
      "fetch('/auth/analyzer-mode'",
    ])
  })

  it('has no way to send again by itself', () => {
    const source = code(read(dir, 'orders.ts'))
    expect(source.match(/tradingApi\.placeOrder\(/g)).toHaveLength(1)
    expect(source.match(/scalpingApi\.closeLeg\(/g)).toHaveLength(1)
    expect(source).not.toMatch(/setInterval|retry|while \(|for \(/)
  })
})

describe('the words the quick-order screen uses', () => {
  /** Quoted strings and JSX text. */
  const visible = (source: string) =>
    [
      ...(code(source).match(/'[^'\n]*'|"[^"\n]*"|`[^`]*`/g) ?? []),
      ...(code(source).match(/>[^<>{}]+</g) ?? []),
    ].filter((text) => text.includes(' ') && !/^['"`][a-z0-9 [\]:/._()-]*['"`]$/.test(text))

  it('reads every source file in the folder', () => {
    expect(files.length).toBeGreaterThanOrEqual(16)
  })

  it.each([
    [
      '"live" for the feed: Live is the trading mode, and prices are "Real-time"',
      /\blive (price|feed|data|tick)/i,
    ],
    ['"arm", "armed" or "arming"', /\barm(ed|ing)?\b/i],
    ['"paper" or "virtual"', /\b(paper|virtual)\b/i],
    ['a status code', /\b(HTTP|status code)\b|\b[45]\d\d\b/],
  ])('never shows %s', (_what, word) => {
    const found = files.flatMap((name) =>
      visible(read(dir, name))
        .filter((text) => word.test(text))
        .map((text) => `${name}: ${text}`)
    )
    expect(found).toEqual([])
  })

  it('carries no dark styles, no hsl(var()) colour and no icon in its words', () => {
    for (const name of files) {
      const source = read(dir, name)
      expect(source, name).not.toMatch(/\bdark:/)
      expect(source, name).not.toMatch(/hsl\(var\(/)
      expect(source, name).not.toMatch(/\p{Extended_Pictographic}/u)
    }
  })
})
