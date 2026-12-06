/**
 * The form's snap arithmetic for open interest, IV and delta levels (M10.2 types 5 to 7) against
 * the alert service's own vectors: the snap group of sudarshan/alerts/tests/vectors/figures.json,
 * which test_market_figures.py runs on the Python side.
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { checksFigure, contractOf, type Snapped, snap, startPercent } from './figures'

const VECTORS = JSON.parse(
  readFileSync(
    join(process.cwd(), '..', 'sudarshan', 'alerts', 'tests', 'vectors', 'figures.json'),
    'utf-8'
  )
) as { snap: Array<{ id: string; what: Snapped; typed: string; shown: string | null }> }

describe('the snap vectors', () => {
  it('holds every case the service holds', () => {
    expect(VECTORS.snap.length).toBeGreaterThanOrEqual(14)
  })
  for (const vector of VECTORS.snap) {
    it(`${vector.id}: ${vector.what} "${vector.typed}" is ${vector.shown}`, () => {
      expect(snap(vector.what, vector.typed)).toBe(vector.shown)
    })
  }
})

describe('what the form says of a level', () => {
  it('reads an IV back with one decimal and a delta with two', () => {
    expect(checksFigure('iv', '18.55')).toBe('Checks at 18.6%')
    expect(checksFigure('delta', '0.3')).toBe('Checks at 0.30')
    expect(checksFigure('delta', '-0.3')).toBeNull()
  })

  it('tells a future from an option by the symbol, on F&O only', () => {
    expect(contractOf('NIFTY15DEC2626000CE', 'NFO')).toBe('option')
    expect(contractOf('SENSEX10DEC2684000PE', 'BFO')).toBe('option')
    expect(contractOf('RELIANCE29DEC26FUT', 'NFO')).toBe('future')
    expect(contractOf('RELIANCE', 'NSE')).toBeNull()
    expect(contractOf('PACE', 'NSE')).toBeNull() // a share whose name ends in CE
    expect(contractOf('NIFTY', 'NSE_INDEX')).toBeNull()
  })

  it('starts a future at 5% and an option at 10%', () => {
    expect(startPercent('RELIANCE29DEC26FUT', 'NFO')).toBe('5')
    expect(startPercent('NIFTY15DEC2626000CE', 'NFO')).toBe('10')
  })
})
