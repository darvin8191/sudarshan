import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { parseAst } from 'rolldown/parseAst'
import { describe, expect, it } from 'vitest'

/**
 * Every chart the app creates carries SUDARSHAN's corner mark (M1.5, v0.19.0 phone review L4).
 * Left to its default, openalgo-charts draws its own mark, "Chart by OpenAlgo", and a tap on it
 * opens openalgo.in in a new tab: five upstream charts moved onto the engine in the 2.0.3.6 merge
 * did that. So each `createChart` and `createWidget` call passes `branding: CHART_BRANDING`
 * (`sudarshan/brand.ts`), or the report charts' options, which carry it.
 *
 * Three upstream charts too small for any mark hide it instead (`branding: false`, the mark would
 * sit on the line): the backtest panel, the health monitor's tiles and the chart test page. They
 * are named here, so a new chart cannot take that way out unnoticed, and each must still say it.
 *
 * The sources are read with the build's own parser (rolldown's, an ESTree tree), not a pattern,
 * so every call is found whatever its form (v0.19.0 verifier V2): no options at all
 * (`createChart(el)`), a first argument with `!` or `as`, a name imported or destructured under
 * another name, a namespace or a module object (`charts.createChart`, `core.createChart`).
 */
const SRC = join(process.cwd(), 'src')
const ENGINE = /^openalgo-charts(?:\/|$)/
const CREATORS = new Set(['createChart', 'createWidget'])
const NO_MARK = new Set([
  'components/trading/BacktestChart.tsx',
  'pages/HealthMonitor.tsx',
  'pages/ChartTest.tsx',
])

type Node = { type: string; start: number } & Record<string, unknown>
type Mark = 'ours' | 'none' | 'missing'

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) return name === 'test' ? [] : sources(path)
    return /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : []
  })
}

function isNode(value: unknown): value is Node {
  return !!value && typeof value === 'object' && typeof (value as Node).type === 'string'
}

function walk(value: unknown, visit: (node: Node) => void): void {
  if (Array.isArray(value)) {
    for (const item of value) walk(item, visit)
    return
  }
  if (!isNode(value)) return
  visit(value)
  for (const child of Object.values(value))
    if (child && typeof child === 'object') walk(child, visit)
}

/** The expression under any `!`, `as`, `satisfies`, `<T>` or parentheses. */
function unwrap(value: unknown): Node | undefined {
  let node = isNode(value) ? value : undefined
  while (
    node &&
    /^(TSNonNullExpression|TSAsExpression|TSSatisfiesExpression|TSTypeAssertion|ParenthesizedExpression)$/.test(
      node.type
    )
  ) {
    node = isNode(node.expression) ? node.expression : undefined
  }
  return node
}

function nameOf(key: unknown): string | undefined {
  if (!isNode(key)) return undefined
  if (key.type === 'Identifier') return key.name as string
  if (key.type === 'Literal' && typeof key.value === 'string') return key.value
  return undefined
}

/** The creator a call's callee names, if any: a bound name, or a member of any object. */
function creatorCalled(callee: Node | undefined, bound: Set<string>): boolean {
  if (!callee) return false
  if (callee.type === 'Identifier') return bound.has(callee.name as string)
  if (callee.type === 'MemberExpression') {
    const property = callee.computed ? unwrap(callee.property) : (callee.property as Node)
    return CREATORS.has(nameOf(property) ?? '')
  }
  return false
}

/** Which mark a call's options ask for. */
function markOf(options: unknown): Mark {
  const node = unwrap(options)
  if (node?.type === 'CallExpression' && nameOf(unwrap(node.callee)) === 'reportChartOptions') {
    return 'ours'
  }
  if (node?.type !== 'ObjectExpression') return 'missing'
  const branding = (node.properties as Node[]).find(
    (p) => p.type === 'Property' && !p.computed && nameOf(p.key) === 'branding'
  )
  const value = unwrap(branding?.value)
  if (!value) return 'missing'
  if (value.type === 'Literal' && value.value === false) return 'none'
  let ours = false
  walk(value, (n) => {
    if (n.type === 'Identifier' && n.name === 'CHART_BRANDING') ours = true
  })
  return ours ? 'ours' : 'missing'
}

/** Every call of the engine's `createChart` or `createWidget` in one file, with its mark. */
function callsIn(file: string, text: string): Array<{ at: string; mark: Mark }> {
  const program = parseAst(text, {
    lang: file.endsWith('.tsx') ? 'tsx' : 'ts',
    sourceType: 'module',
  })
  const bound = new Set(CREATORS)
  walk(program, (node) => {
    // import { createChart as makeChart } from 'openalgo-charts'
    if (node.type === 'ImportDeclaration' && ENGINE.test(String((node.source as Node).value))) {
      for (const spec of node.specifiers as Node[]) {
        if (spec.type === 'ImportSpecifier' && CREATORS.has(nameOf(spec.imported) ?? '')) {
          bound.add(nameOf(spec.local) as string)
        }
      }
    }
    // const { createChart: build } = await import('openalgo-charts')
    if (node.type === 'ObjectPattern') {
      for (const p of node.properties as Node[]) {
        const local =
          unwrap(p.value)?.type === 'AssignmentPattern' ? (p.value as Node).left : p.value
        if (p.type === 'Property' && CREATORS.has(nameOf(p.key) ?? '') && nameOf(local)) {
          bound.add(nameOf(local) as string)
        }
      }
    }
    // const build = createChart, or = charts.createChart
    if (node.type === 'VariableDeclarator' && nameOf(node.id) && isNode(node.init)) {
      const init = unwrap(node.init)
      if (creatorCalled(init, bound)) bound.add(nameOf(node.id) as string)
    }
  })
  const found: Array<{ at: string; mark: Mark }> = []
  walk(program, (node) => {
    if (node.type !== 'CallExpression' || !creatorCalled(unwrap(node.callee), bound)) return
    const line = text.slice(0, node.start).split('\n').length
    found.push({ at: `${file}:${line}`, mark: markOf((node.arguments as Node[])[1]) })
  })
  return found
}

function calls(): Array<{ file: string; at: string; mark: Mark }> {
  return sources(SRC).flatMap((path) => {
    const text = readFileSync(path, 'utf8')
    // Every form names a creator somewhere in the file (the import, the member or the pattern).
    if (!/create(?:Chart|Widget)/.test(text)) return []
    const file = relative(SRC, path).replaceAll('\\', '/')
    return callsIn(file, text).map((call) => ({ file, ...call }))
  })
}

describe('every chart carries SUDARSHAN corner mark', () => {
  it('finds the charts', () => {
    expect(calls().length).toBeGreaterThanOrEqual(15)
  })

  it('passes CHART_BRANDING, or the report options that carry it', () => {
    const bare = calls()
      .filter(({ file, mark }) => !NO_MARK.has(file) && mark !== 'ours')
      .map(({ at }) => at)
    expect(bare).toEqual([])
  })

  it('hides every mark where one would sit on the line, and only there', () => {
    const named = calls().filter(({ file }) => NO_MARK.has(file))
    expect(new Set(named.map(({ file }) => file))).toEqual(NO_MARK)
    for (const { at, mark } of named) expect(mark, at).toBe('none')
  })

  it('reads every form of a call', () => {
    const found = callsIn(
      'probe.tsx',
      [
        "import { createChart as makeChart } from 'openalgo-charts'",
        "import * as charts from 'openalgo-charts'",
        "import { createWidget } from 'openalgo-charts/widget'",
        'createChart(el)',
        'createChart(ref.current!, { height: 1 })',
        'createChart(el as HTMLElement, { branding: CHART_BRANDING })',
        'makeChart(el, { branding: false })',
        'charts.createChart(el, reportChartOptions(theme))',
        "charts['createWidget'](host, { branding: { ...CHART_BRANDING, height: 15 } })",
        'const { createChart: build } = await import("openalgo-charts")',
        'build(<div />)',
        'createWidget(host)',
        'const later = charts.createChart',
        'later?.(el, {})',
      ].join('\n')
    )
    expect(found.map(({ at, mark }) => `${at} ${mark}`)).toEqual([
      'probe.tsx:4 missing',
      'probe.tsx:5 missing',
      'probe.tsx:6 ours',
      'probe.tsx:7 none',
      'probe.tsx:8 ours',
      'probe.tsx:9 ours',
      'probe.tsx:11 missing',
      'probe.tsx:12 missing',
      'probe.tsx:14 missing',
    ])
  })
})
