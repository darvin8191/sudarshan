/**
 * A study's higher-timeframe value on /trading counts as final once its bucket has closed by the
 * server's clock, the clock the candles open on (v0.19.0 phone review L9), never the device's own:
 * a phone or laptop clock a minute fast called a 25 m study's value final a minute early.
 *
 * Pinned structurally, as `replayTradingLock.test.ts` pins the replay lock, because driving a
 * terminal needs a DOM and a broker session: the timeframe feed's `now` and the data
 * controller's both read `this.frames.clock`.
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { describe, expect, it } from 'vitest'

// Read from the project root: the test runs through a transform.
const SRC = readFileSync(join(process.cwd(), 'src/lib/trading/terminal.ts'), 'utf8')

/** A whole call expression, from its opening paren to the matching one. */
function callAfter(marker: string): string {
  const at = SRC.indexOf(marker)
  expect(at, `marker not found: ${marker}`).toBeGreaterThan(-1)
  let depth = 0
  let i = SRC.indexOf('(', at)
  const start = i
  for (; i < SRC.length; i++) {
    if (SRC[i] === '(') depth++
    else if (SRC[i] === ')' && --depth === 0) break
  }
  return SRC.slice(start, i + 1)
}

const SERVER_CLOCK = /now:\s*\(\)\s*=>\s*this\.frames\.clock\.nowSec\(\)/

describe('the server clock decides when a study value is final', () => {
  it('the timeframe feed reads it, not the device clock', () => {
    const call = callAfter('this.timeframes = createTradingTimeframes(')
    expect(call).toMatch(SERVER_CLOCK)
    expect(call).not.toMatch(/now:\s*nowSec\b/)
  })

  it('as the data controller does, which closes the bars', () => {
    expect(callAfter('this.data = new DataLoadingController(')).toMatch(SERVER_CLOCK)
  })
})
