import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { describe, expect, it } from 'vitest'

/**
 * SUDARSHAN screens colour up and down from `--up` and `--down`, the D look's own names, never from
 * upstream's `--profit` and `--loss`. Until OpenAlgo 2.0.4.4 those were HSL channel triplets, and
 * one written as a colour was dropped by the browser without a word, so a loss showed in ink. They
 * are complete colours now, but whose they are has not changed: upstream may write them otherwise.
 */
const ROOT = join(process.cwd(), 'src/sudarshan')
const UPSTREAM_NAME = /color:\s*var\(--(?:profit|loss)\)/g

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) return sources(path)
    return /\.(tsx?|css)$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : []
  })
}

describe('SUDARSHAN screens colour up and down from their own tokens', () => {
  it('finds the screens', () => {
    expect(sources(ROOT).length).toBeGreaterThan(50)
  })

  it('uses --up and --down, never var(--profit) or var(--loss), as a colour', () => {
    const found = sources(ROOT).flatMap((path) =>
      (readFileSync(path, 'utf8').match(UPSTREAM_NAME) ?? []).map(
        (hit) => `${relative(ROOT, path)}: ${hit}`
      )
    )
    expect(found).toEqual([])
  })
})
