import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'

/**
 * E91: a drawing with a viewBox that fills its box's width grows with it, letters and lines and all.
 * Drawn for a phone of 384 px, the IV tab's smile stood on a laptop with letters 45 px high (31 Dec
 * 2026). Such a drawing has a widest size.
 */
function sources(folder: string): string[] {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name)
    if (entry.isDirectory()) return sources(path)
    return /\.tsx$/.test(entry.name) && !/\.test\.tsx$/.test(entry.name) ? [path] : []
  })
}

/** The opening tags of a page's drawings. A `>` inside an attribute does not end one. */
const drawings = (page: string) =>
  page
    .split(/<svg\b/)
    .slice(1)
    .map((rest) => rest.split(/>\n/)[0])

describe('drawings on a wide screen', () => {
  it('have a widest size where their height follows their width', () => {
    const growing = sources(join(process.cwd(), 'src/sudarshan')).flatMap((path) =>
      drawings(readFileSync(path, 'utf8'))
        .filter((tag) => /\bviewBox=/.test(tag) && /\bh-auto\b/.test(tag))
        .map((tag) => ({ path, tag }))
    )
    expect(growing.length).toBeGreaterThanOrEqual(3) // the smile, the net worth, the holdings
    expect(growing.filter(({ tag }) => !/\bmax-w-/.test(tag)).map(({ path }) => path)).toEqual([])
  })
})
