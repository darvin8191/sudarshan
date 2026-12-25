import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { CLOSES, sameSession } from './useIndexMoves'

describe('whether a share and its index are of one session', () => {
  it.each([
    ['the same day', '2026-12-24', '2026-12-24', true],
    ['a named day and the last session not named yet', '2026-12-24', 'before:2026-12-25', true],
    ['the same, the other way round', 'before:2026-12-25', '2026-12-24', true],
    ['two days', '2026-12-24', '2026-12-23', false],
    ["the pre-open's own trade and yesterday's price", '2026-12-25', 'before:2026-12-25', false],
    ['a day nobody knows', null, '2026-12-24', false],
    ['nothing known on either', null, null, false],
  ])('%s', (_what, share, index, same) => {
    expect(sameSession(share, index, '2026-12-25')).toBe(same)
  })
})

describe('the pace of an evening visit', () => {
  it('is slower than OpenAlgo releases history reads, so none waits there ahead of a chart', () => {
    const service = readFileSync(
      join(process.cwd(), '..', 'services', 'history_service.py'),
      'utf8'
    )
    const released = Number(/^_MIN_HISTORY_INTERVAL = ([\d.]+)/m.exec(service)?.[1])
    expect(released).toBeGreaterThan(0)
    expect(1 / CLOSES.perSecond).toBeGreaterThan(released)
    expect(CLOSES.tries).toBeGreaterThan(1)
  })
})
