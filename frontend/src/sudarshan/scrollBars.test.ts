/**
 * A strip that hides its scroll bar does it with the plain class `no-scrollbar` (E80). The Tailwind
 * form of the same wish has no effect: `index.css` gives every element a thin bar outside any
 * layer, and that beats every utility, so the owner's phone drew a grey bar under the Dashboard's
 * index tiles, the Watchlist's lists, the Orders filters and the chart's timeframes.
 */
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'

const ROOT = join(process.cwd(), 'src', 'sudarshan')
const pages = readdirSync(ROOT, { recursive: true, encoding: 'utf8' }).filter((name) =>
  name.endsWith('.tsx')
)

describe('strips that hide their scroll bar', () => {
  it('ask for it in the way that works', () => {
    expect(pages.length).toBeGreaterThan(100) // the folder was read
    const inVain = pages.filter((name) =>
      readFileSync(join(ROOT, name), 'utf8').includes('[scrollbar-width:none]')
    )
    expect(inVain).toEqual([])
  })

  it('rest on a class of the style sheet that stands outside its layers', () => {
    const css = readFileSync(join(process.cwd(), 'src', 'index.css'), 'utf8')
    expect(css).toMatch(/^\.no-scrollbar \{\n {2}scrollbar-width: none;/m) // no indent: in no layer
  })
})
