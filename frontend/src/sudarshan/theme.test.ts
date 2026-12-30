/**
 * The token layer's contract, read straight from theme.css.
 *
 * Each token is written in oklch() with the design spec's hex in a comment
 * beside it. The two can drift apart silently, since nothing renders the
 * comment, so this converts every value back to sRGB and requires the hex it
 * claims. It then requires every text token to clear 4.5:1 on the page, the
 * rule the owner set for reading a phone in sunlight, every chip's text to
 * clear it on the chip's own fill, and every outline that has to be seen to
 * clear 3:1.
 */
import { globSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { SD_TOAST_COLOURS } from '@/components/ui/sonner'

const css = readFileSync(join(process.cwd(), 'src/sudarshan/theme.css'), 'utf8')
const upstream = readFileSync(join(process.cwd(), 'src/index.css'), 'utf8')

const CANVAS = '#F4F6F8'
const WHITE = '#FFFFFF'

/** Tokens that colour text, which must read at 4.5:1 or better on the canvas. */
const TEXT_TOKENS = [
  '--text-primary',
  '--text-secondary',
  '--text-tertiary',
  '--brand-hover',
  '--gold-ink',
  '--up',
  '--down',
  '--buy-solid',
  '--sell-solid',
  '--profit-strong',
  '--loss-strong',
  '--neutral',
  '--stale',
  '--brand',
  '--family',
  '--sandbox',
  '--sandbox-ink',
  '--live-ink',
  '--warning-text',
  '--info',
  '--up-cvd',
  '--down-cvd',
  '--destructive',
]

function toLinear(channel: number): number {
  const c = channel / 255
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
}

function luminance(hex: string): number {
  const n = Number.parseInt(hex.slice(1), 16)
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map(toLinear)
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

/** CSS Color 4 OKLCH to an sRGB hex, the conversion a browser performs. */
function oklchToHex(l: number, c: number, h: number): string {
  const a = c * Math.cos((h * Math.PI) / 180)
  const b = c * Math.sin((h * Math.PI) / 180)
  const l1 = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3
  const m1 = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3
  const s1 = (l - 0.0894841775 * a - 1.291485548 * b) ** 3
  const linear = [
    4.0767416621 * l1 - 3.3077115913 * m1 + 0.2309699292 * s1,
    -1.2684380046 * l1 + 2.6097574011 * m1 - 0.3413193965 * s1,
    -0.0041960863 * l1 - 0.7034186147 * m1 + 1.707614701 * s1,
  ]
  return `#${linear
    .map((v) => {
      const x = Math.min(1, Math.max(0, v))
      const srgb = x <= 0.0031308 ? 12.92 * x : 1.055 * x ** (1 / 2.4) - 0.055
      return Math.round(srgb * 255)
        .toString(16)
        .padStart(2, '0')
    })
    .join('')
    .toUpperCase()}`
}

interface Declared {
  name: string
  hex: string
  claimed: string
}

/** Every `--name: oklch(...) /* #HEX` line in the first :root block. */
function oklchTokens(): Declared[] {
  const root = css.slice(css.indexOf(':root {'), css.indexOf('}', css.indexOf(':root {')))
  const found: Declared[] = []
  for (const m of root.matchAll(
    /(--[\w-]+):\s*oklch\(([\d.]+)\s+([\d.]+)\s+([\d.]+)\);\s*\/\*\s*(#[0-9A-F]{6})/g
  )) {
    const [, name, l, c, h, claimed] = m
    found.push({ name, hex: oklchToHex(Number(l), Number(c), Number(h)), claimed })
  }
  return found
}

/** What the first :root block sets each property to, as written. */
function rootValues(): Map<string, string> {
  const root = css.slice(css.indexOf(':root {'), css.indexOf('\n}', css.indexOf(':root {')))
  const plain = root.replace(/\/\*[\s\S]*?\*\//g, '')
  return new Map([...plain.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map((m) => [m[1], m[2].trim()]))
}

describe('SUDARSHAN tokens', () => {
  const tokens = oklchTokens()
  const byName = new Map(tokens.map((t) => [t.name, t.hex]))

  it('reads the token block', () => {
    expect(tokens.length).toBeGreaterThan(30)
  })

  it.each(tokens.map((t) => [t.name, t] as const))('%s is the hex its comment names', (_, t) => {
    expect(t.hex).toBe(t.claimed)
  })

  it.each(TEXT_TOKENS)('%s reads at 4.5:1 or better on the page', (name) => {
    const hex = byName.get(name)
    expect(hex, `${name} not found in theme.css`).toBeDefined()
    expect(contrast(hex as string, CANVAS)).toBeGreaterThanOrEqual(4.5)
  })

  it('lays white cards on a grey page, never white on white', () => {
    expect(byName.get('--bg-canvas')).toBe(CANVAS)
    expect(byName.get('--surface-card')).toBe(WHITE)
  })

  // Text that sits on a fill of its own: the chips, the selected nav pill, and
  // the white or ink labels on solid buttons and badges.
  it.each([
    ['--live-ink', '--live-tint'],
    ['--sandbox-ink', '--sandbox-tint'],
    ['--gold-ink', '--gold-tint'],
    ['--up', '--up-tint'],
    ['--down', '--down-tint'],
    // Colour-blind mode moves the down chips to an orange tint of their own (M6.9).
    ['--down-cvd', '--down-cvd-tint'],
    ['--brand', '--brand-tint'],
    ['--text-secondary', '--surface-2'],
    ['--text-secondary', '--surface-3'],
  ])('%s reads at 4.5:1 or better on %s', (text, fill) => {
    const fg = byName.get(text)
    const bg = byName.get(fill)
    expect(fg && bg, `${text} or ${fill} not found`).toBeTruthy()
    expect(contrast(fg as string, bg as string)).toBeGreaterThanOrEqual(4.5)
  })

  it.each([
    '--brand',
    '--brand-hover',
    '--up',
    '--down',
    '--sandbox',
    '--destructive',
    '--buy-solid',
    '--sell-solid',
  ])('white text reads at 4.5:1 or better on %s', (fill) => {
    expect(contrast(WHITE, byName.get(fill) as string)).toBeGreaterThanOrEqual(4.5)
  })

  it('takes ink, not white, on the gold warning fill', () => {
    const fill = byName.get('--warning-fill') as string
    expect(contrast(byName.get('--text-primary') as string, fill)).toBeGreaterThanOrEqual(4.5)
    expect(contrast(WHITE, fill)).toBeLessThan(4.5)
  })

  it.each([
    ['--border-strong', CANVAS],
    ['--border-strong', WHITE],
    ['--focus-ring', CANVAS],
    ['--focus-ring', WHITE],
  ])('%s, an outline that must be seen, clears 3:1 on %s', (name, ground) => {
    expect(contrast(byName.get(name) as string, ground)).toBeGreaterThanOrEqual(3)
  })

  // OpenAlgo 2.0.4.4 made these complete colours (they were HSL channel triplets), so upstream's
  // `text-profit` and `bg-buy` paint them as they stand.
  it.each([
    ['--profit', '--up'],
    ['--loss', '--down'],
    ['--buy', '--buy-solid'],
    ['--sell', '--sell-solid'],
  ])('gives %s, upstream’s name, the D look’s %s', (theirs, ours) => {
    expect(rootValues().get(theirs)).toBe(`var(${ours})`)
  })

  it('restates every property upstream’s dark Analyzer block sets, so none of it reaches a page', () => {
    const block = /^\.analyzer \{([^}]*)\}/m.exec(upstream)?.[1] ?? ''
    const theirs = [...block.matchAll(/(--[\w-]+):/g)].map((m) => m[1])
    expect(theirs.length).toBeGreaterThan(60)
    // The named series are the chart engine's own comparison colours, the same in every look.
    const ours = rootValues()
    const missing = theirs.filter((name) => !ours.has(name) && !/^--series-[a-z]+$/.test(name))
    expect(missing).toEqual([])
  })

  it('keeps upstream’s accents from recolouring the app: each property they set is set back', () => {
    const accents = [
      ...upstream.matchAll(/^\[data-theme="\w+"\](?:\.dark)?:not\(\.analyzer\) \{([^}]*)\}/gm),
    ]
    expect(accents.length).toBeGreaterThan(1)
    const theirs = new Set(
      accents.flatMap((m) => [...m[1].matchAll(/(--[\w-]+):/g)].map((n) => n[1]))
    )
    const back = /:root\[data-theme\]:not\(\.analyzer\) \{([^}]*)\}/.exec(css)?.[1] ?? ''
    for (const name of theirs) expect(back, name).toContain(`${name}:`)
    // The brand is written out there, and must stay the brand.
    const lch = /--brand:\s*oklch\(([\d.]+) ([\d.]+) ([\d.]+)\)/.exec(back)
    expect(oklchToHex(Number(lch?.[1]), Number(lch?.[2]), Number(lch?.[3]))).toBe(
      byName.get('--brand')
    )
  })

  it('gives colour-blind mode chips that read: every pair its block makes clears 4.5:1', () => {
    const block = /html\[data-cvd='1'\]\s*{([\s\S]*?)}/.exec(css)?.[1] ?? ''
    const swaps = new Map(
      [...block.matchAll(/(--[\w-]+):\s*var\((--[\w-]+)\)/g)].map((m) => [m[1], m[2]])
    )
    expect(swaps.get('--down')).toBe('--down-cvd')
    expect(swaps.get('--down-tint')).toBe('--down-cvd-tint')
    const ink = (name: string) => byName.get(swaps.get(name) ?? name) as string
    // The chips (parts.tsx STATUS_LOOK) as colour-blind mode draws them.
    expect(contrast(ink('--down'), ink('--down-tint'))).toBeGreaterThanOrEqual(4.5)
    expect(contrast(ink('--up'), ink('--up-tint'))).toBeGreaterThanOrEqual(4.5)
  })

  // SCR-P item 6: the shell's toasts. The library's own success green read 3.9:1 on its fill.
  it.each([
    'success',
    'error',
    'warning',
    'info',
  ])('draws a %s toast from D tokens, its sentence at 4.5:1 or better on its fill', (kind) => {
    const token = (part: 'text' | 'bg') =>
      /^var\((--[\w-]+)\)$/.exec(SD_TOAST_COLOURS[`--${kind}-${part}`] ?? '')?.[1] ?? ''
    const text = byName.get(token('text'))
    const fill = byName.get(token('bg'))
    expect(text, `--${kind}-text is a D token`).toBeDefined()
    expect(fill, `--${kind}-bg is a D token`).toBeDefined()
    expect(contrast(text as string, fill as string)).toBeGreaterThanOrEqual(4.5)
    // Colour-blind mode swaps the down tint under the error toast; the sentence must still read.
    if (token('bg') === '--down-tint') {
      expect(
        contrast(text as string, byName.get('--down-cvd-tint') as string)
      ).toBeGreaterThanOrEqual(4.5)
    }
  })

  it('makes the toast’s close button a 48 dp target, level with the sentence', () => {
    const rule =
      /\[data-sonner-toaster\]\[data-sonner-theme\]\.toaster \[data-sonner-toast\]\[data-styled='true'\] \[data-close-button\] \{([^}]*)\}/.exec(
        css
      )?.[1] ?? ''
    expect(rule).toMatch(/width:\s*3rem/)
    expect(rule).toMatch(/height:\s*3rem/)
    expect(rule, 'OpenAlgo sets it in the row').toMatch(/position:\s*absolute/)
    // OpenAlgo's own toast rules (index.css) lead with the same two attributes: every rule here
    // has the class as well, so neither sheet's order decides.
    const block = css.slice(css.indexOf('Shell toast (M1.18)'), css.indexOf('48 dp under a thumb'))
    const selectors = [...block.matchAll(/^(\[data-[^{]*)\{/gm)].map(([, selector]) => selector)
    expect(selectors.length).toBeGreaterThan(6)
    for (const selector of selectors) {
      expect(selector).toMatch(/^\[data-sonner-toaster\]\[data-sonner-theme\]\.toaster /)
    }
    // Outside every layer: the library's sheet is unlayered, and a layered rule would lose to it.
    const before = css.slice(0, css.indexOf('Shell toast (M1.18)'))
    const opened = (before.match(/\{/g) ?? []).length
    const closed = (before.match(/\}/g) ?? []).length
    expect(opened).toBe(closed)
  })

  it('draws OpenAlgo’s 44 px phone controls 48 px high', () => {
    const block = css.slice(css.indexOf('48 dp under a thumb'))
    for (const [name, sizes] of [
      ['max-md\\:h-11', ['height: 3rem']],
      ['max-md\\:min-h-11', ['min-height: 3rem']],
      ['max-md\\:size-11', ['width: 3rem', 'height: 3rem']],
      ['max-sm\\:h-11', ['height: 3rem']],
    ] as const) {
      const rule = block.slice(block.indexOf(`.${name} {`))
      expect(block, name).toContain(`.${name} {`)
      for (const size of sizes) expect(rule.slice(0, rule.indexOf('}')), name).toContain(size)
    }
  })

  it('lifts every dock of OpenAlgo’s clear of this app’s own bottom bar (E46)', () => {
    const uses = globSync('src/**/*.{ts,tsx}')
      .filter((file) => !file.includes('.test.'))
      .flatMap(
        (file) =>
          readFileSync(file, 'utf8').match(/[\w:-]*\[calc\(3\.5rem\+env\([\w-]+\)\)\]/g) ?? []
      )
    expect(uses.length).toBeGreaterThan(5)
    for (const name of new Set(uses)) {
      const rule = `.${name.replace(/[^\w-]/g, '\\$&')}`
      const at = css.indexOf(rule)
      expect(at, name).toBeGreaterThan(-1)
      expect(css.slice(at, css.indexOf('}', at)), name).toContain(
        'calc(4.75rem + env(safe-area-inset-bottom))'
      )
    }
    const bar = readFileSync('src/components/layout/MobileBottomNav.tsx', 'utf8')
    expect(bar).toContain('h-[4.75rem]')
  })

  it.each([
    ['--buy-solid', '--buy-soft'],
    ['--sell-solid', '--sell-soft'],
  ])('%s reads at 4.5:1 or better on its soft ground, which upstream’s tags use', (ink, soft) => {
    expect(contrast(byName.get(ink) as string, byName.get(soft) as string)).toBeGreaterThanOrEqual(
      4.5
    )
  })

  it('stops motion for reduce-motion devices, spinners excepted (M1.21)', () => {
    const reduced = /@media \(prefers-reduced-motion: reduce\)\s*{([\s\S]*?)\n}/.exec(css)?.[1]
    expect(reduced, 'a prefers-reduced-motion block').toBeDefined()
    expect(reduced).toContain('*:not(.animate-spin)')
    expect(reduced).toMatch(/animation-duration: 0\.01ms !important/)
    expect(reduced).toMatch(/transition-duration: 0\.01ms !important/)
  })

  it('has no dark variant anywhere', () => {
    const rules = css.replace(/\/\*[\s\S]*?\*\//g, '')
    expect(rules).not.toMatch(/\.dark\b/)
    expect(rules).not.toMatch(/prefers-color-scheme:\s*dark/)
  })
})

/**
 * The five marks (M8.4 F4): a glyph and a colour each, always drawn with a name. They are pinned
 * here and are not in the rules file's token table. Colour-blind mode changes none of them: the
 * glyph and the name carry the difference.
 */
const MARKS = [
  ['--mark-1', '#B0246B'],
  ['--mark-2', '#5E7800'],
  ['--mark-3', '#7A3B1D'],
  ['--mark-4', '#00796B'],
  ['--mark-5', '#8E2F8E'],
] as const

function lab(hex: string): [number, number, number] {
  const n = Number.parseInt(hex.slice(1), 16)
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map(toLinear)
  const x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
  const y = 0.2126729 * r + 0.7151522 * g + 0.072175 * b
  const z = (0.0193339 * r + 0.119192 * g + 0.9503041 * b) / 1.08883
  const f = (t: number) => (t > 216 / 24389 ? t ** (1 / 3) : ((24389 / 27) * t + 16) / 116)
  return [116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))]
}

/** CIE76: the straight distance between two colours in CIELAB. */
function deltaE(a: string, b: string): number {
  const [l1, a1, b1] = lab(a)
  const [l2, a2, b2] = lab(b)
  return Math.hypot(l1 - l2, a1 - a2, b1 - b2)
}

describe('SUDARSHAN marks', () => {
  const tokens = oklchTokens()
  const byName = new Map(tokens.map((t) => [t.name, t.hex]))
  // Every colour of the D look, the marks themselves and the upstream chart series left out:
  // the series colours only draw chart lines and are not in the D look's table.
  const others = tokens.filter(
    (t) => !t.name.startsWith('--mark-') && !t.name.startsWith('--chart-')
  )

  it('reads the D look colours it compares against', () => {
    expect(others.length).toBeGreaterThan(40)
  })

  it.each(MARKS)('%s is %s', (name, hex) => {
    expect(byName.get(name)).toBe(hex)
  })

  it.each(MARKS)('%s is 3:1 or better as a graphic on white and on the page', (name) => {
    const hex = byName.get(name) as string
    expect(contrast(hex, WHITE)).toBeGreaterThanOrEqual(3)
    expect(contrast(hex, CANVAS)).toBeGreaterThanOrEqual(3)
  })

  it.each(MARKS)('%s is 20 CIELAB units or more from every D look colour', (name) => {
    const hex = byName.get(name) as string
    for (const other of others) {
      expect(deltaE(hex, other.hex), `${name} against ${other.name}`).toBeGreaterThanOrEqual(20)
    }
  })

  it('keeps the five marks apart from each other too', () => {
    for (const [a, hexA] of MARKS) {
      for (const [b, hexB] of MARKS) {
        if (a < b) expect(deltaE(hexA, hexB), `${a} against ${b}`).toBeGreaterThanOrEqual(20)
      }
    }
  })

  it('leaves the marks alone in colour-blind mode', () => {
    const block = /html\[data-cvd='1'\]\s*{([\s\S]*?)}/.exec(css)?.[1] ?? ''
    expect(block).not.toMatch(/--mark-/)
  })
})

// SUDARSHAN M20.2 (GA10.1): density and text size through the theme's variables. Larger text
// scales the root and so every rem; compact rows keep a 3rem (48 dp) floor; neither touches a
// colour.
describe('display density and text size', () => {
  /** A variable as the first rule written exactly for `selector` sets it. */
  const variable = (selector: string, name: string) => {
    const escaped = selector.replace(/[[\]]/g, '\\$&')
    for (const rule of css.matchAll(new RegExp(`(?:^|\\n)${escaped}\\s*{([^}]*)}`, 'g'))) {
      const found = new RegExp(`${name}:\\s*([^;]+);`).exec(rule[1])?.[1]?.trim()
      if (found !== undefined) return found
    }
    return undefined
  }
  const rem = (text: string | undefined) => Number(text?.replace('rem', ''))

  it('scales the root size by the text variable, 18 px to the rem when larger', () => {
    expect(css).toMatch(/html\s*{[^}]*font-size:\s*calc\(100% \* var\(--sd-text-scale\)\)/)
    expect(variable(':root', '--sd-text-scale')).toBe('1')
    expect(variable(":root[data-text='large']", '--sd-text-scale')).toBe('1.125')
  })

  it('never lets a compact row under 48 dp', () => {
    expect(rem(variable(':root', '--sd-row-min'))).toBe(3.5)
    expect(rem(variable(":root[data-density='compact']", '--sd-row-min'))).toBeGreaterThanOrEqual(3)
    expect(rem(variable(":root[data-density='compact']", '--sd-row-pad-y'))).toBeLessThan(
      rem(variable(':root', '--sd-row-pad-y'))
    )
  })

  // v0.16.0 phone review H1: one size up, the app bar left its name no room.
  it('draws the app bar at its usual size under Larger text', () => {
    expect(css).toMatch(
      /:root\[data-text='large'\] \.sd-app-bar \{\s*zoom:\s*calc\(1 \/ var\(--sd-text-scale\)\);\s*\}/
    )
  })

  // v0.17.0 verification V5: the ticket's title gives the first screen one more line.
  const narrowLarger =
    /@media \(width < 22\.5rem\) \{((?:\s*:root\[data-text='large'\] \.sd-ticket-[a-z]+ \{[^}]*\})+)\s*\}/.exec(
      css
    )?.[1] ?? ''
  const narrowRule = (name: string) =>
    new RegExp(`\\.sd-ticket-${name} \\{([^}]*)\\}`).exec(narrowLarger)?.[1] ?? ''

  it("lets the ticket title's lead go from the screen below 360 px with Larger text, never from a screen reader", () => {
    const rule = narrowRule('lead')
    expect(rule).toMatch(/position:\s*absolute;/)
    expect(rule).toMatch(/width:\s*1px;/)
    expect(rule).toMatch(/clip-path:\s*inset\(50%\);/)
    expect(rule).not.toMatch(/display:\s*none|visibility:\s*hidden/)
    // Besides, only on a short phone screen (E47, below); at no other size.
    expect(css.match(/\.sd-ticket-lead/g)).toHaveLength(2)
  })

  // Test day V5: the body's top padding gives the price type and product their last 1.6 px.
  it("takes the ticket body's top padding away there, and only its top padding, only there", () => {
    expect(narrowRule('body').trim()).toBe('padding-top: 0;')
  })

  // E47: on the owner's phone the ticket ended above its price box, and nothing said so.
  it('gives the ticket’s room to the order’s boxes on a short phone screen, and only there', () => {
    const at = css.indexOf('@media (width < 48rem) and (height < 48rem) {')
    expect(at).toBeGreaterThan(-1)
    const block = css.slice(at, css.indexOf('\n}\n', at))
    // Read by a screen reader still: the lead, the contract's code and the word Action.
    const hidden = /:is\(\.sd-ticket-lead, \.sd-ticket-code, \.sd-ticket-label\) \{([^}]*)\}/.exec(
      block
    )?.[1]
    expect(hidden).toMatch(/clip-path:\s*inset\(50%\);/)
    expect(hidden).not.toMatch(/display:\s*none|visibility:\s*hidden/)
    expect(block).toMatch(/\.sd-ticket-body > :not\(:last-child\) \{\s*margin-block-end: 0\.5rem;/)
    for (const name of ['sd-ticket-code', 'sd-ticket-label'])
      expect(css.match(new RegExp(`\\.${name}`, 'g')), name).toHaveLength(1)
    expect(css.match(/\.sd-ticket-body/g)).toHaveLength(3)
  })

  // v0.17.0 phone review L1: "Watchlists" ran past its segment at 320 px with Larger text.
  it("narrows a segmented control's side padding below 360 px with Larger text, only there", () => {
    expect(css).toMatch(
      /@media \(width < 22\.5rem\) \{\s*:root\[data-text='large'\] \.sd-seg \{\s*padding-inline: 0\.25rem;\s*\}\s*\}/
    )
    expect(css.match(/\.sd-seg/g)).toHaveLength(1)
  })

  it('changes no colour', () => {
    for (const selector of [":root[data-text='large']", ":root[data-density='compact']"]) {
      const escaped = selector.replace(/[[\]]/g, '\\$&')
      const rule = new RegExp(`${escaped}\\s*{([^}]*)}`).exec(css)?.[1] ?? ''
      expect(rule).toMatch(/--sd-/)
      expect(rule).not.toMatch(/color|oklch|#[0-9a-f]{3,6}/i)
    }
  })
})
