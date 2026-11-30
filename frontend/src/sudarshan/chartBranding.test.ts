import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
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
 */
const SRC = join(process.cwd(), 'src')
const CALL = /\bcreate(?:Chart|Widget)\(\s*[\w.]+\s*,/g
const NO_MARK = new Set([
  'components/trading/BacktestChart.tsx',
  'pages/HealthMonitor.tsx',
  'pages/ChartTest.tsx',
])

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) return name === 'test' ? [] : sources(path)
    return /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : []
  })
}

/** The text of the call's arguments: from its parenthesis to the one that closes it. */
function argumentsOf(text: string, open: number): string {
  let depth = 0
  for (let i = open; i < text.length; i++) {
    if (text[i] === '(') depth++
    else if (text[i] === ')' && --depth === 0) return text.slice(open, i + 1)
  }
  return text.slice(open)
}

function calls(): Array<{ file: string; args: string }> {
  return sources(SRC).flatMap((path) => {
    const text = readFileSync(path, 'utf8')
    const file = relative(SRC, path).replaceAll('\\', '/')
    return [...text.matchAll(CALL)].map((hit) => ({
      file,
      args: argumentsOf(text, (hit.index ?? 0) + hit[0].indexOf('(')),
    }))
  })
}

describe('every chart carries SUDARSHAN corner mark', () => {
  it('finds the charts', () => {
    expect(calls().length).toBeGreaterThanOrEqual(15)
  })

  it('passes CHART_BRANDING, or the report options that carry it', () => {
    const bare = calls()
      .filter(({ file }) => !NO_MARK.has(file))
      .filter(({ args }) => !/branding:[^,}]*CHART_BRANDING|reportChartOptions\(/.test(args))
      .map(({ file }) => file)
    expect(bare).toEqual([])
  })

  it('hides every mark where one would sit on the line, and only there', () => {
    const named = calls().filter(({ file }) => NO_MARK.has(file))
    expect(new Set(named.map(({ file }) => file))).toEqual(NO_MARK)
    for (const { file, args } of named) expect(args, file).toMatch(/branding:\s*false/)
  })
})
