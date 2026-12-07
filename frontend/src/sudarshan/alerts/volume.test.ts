/**
 * The form's arithmetic for a volume spike's typed multiple (M10.2 type 4) against the alert
 * service's own vectors: the snap group of sudarshan/alerts/tests/vectors/volume.json, which
 * test_market_volume.py runs on the Python side.
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import {
  floorOf,
  snapTimes,
  timesInRange,
  VOLUME_WINDOWS,
  volumeParams,
  warmUpWords,
} from './volume'

const VECTORS = JSON.parse(
  readFileSync(
    join(process.cwd(), '..', 'sudarshan', 'alerts', 'tests', 'vectors', 'volume.json'),
    'utf-8'
  )
) as { snap: Array<{ id: string; typed: string; shown: string | null }> }

describe('the snap vectors', () => {
  it('holds every case the service holds', () => {
    expect(VECTORS.snap.length).toBeGreaterThanOrEqual(10)
  })
  for (const vector of VECTORS.snap) {
    it(`${vector.id}: "${vector.typed}" is ${vector.shown}`, () => {
      expect(snapTimes(vector.typed)).toBe(vector.shown)
    })
  }
})

describe('what the form takes', () => {
  it('takes a multiple from 1.1 to 100', () => {
    expect(timesInRange('1.1')).toBe(true)
    expect(timesInRange('100')).toBe(true)
    expect(timesInRange('1')).toBe(false)
    expect(timesInRange('1.04')).toBe(false) // stored as 1
    expect(timesInRange('100.1')).toBe(false)
    expect(timesInRange('three')).toBe(false)
  })

  it('takes a least volume as a whole number, and none as 0', () => {
    expect(floorOf('')).toBe(0)
    expect(floorOf(' 50000 ')).toBe(50000)
    expect(floorOf('50,000')).toBeNull()
    expect(floorOf('1.5')).toBeNull()
    expect(floorOf('-1')).toBeNull()
    expect(floorOf('99999999999')).toBeNull()
  })

  it('offers 1, 5, 15 and 30 minutes, and says why 60 is off', () => {
    expect(VOLUME_WINDOWS.filter((each) => !each.off).map((each) => each.value)).toEqual([
      1, 5, 15, 30,
    ])
    expect(VOLUME_WINDOWS[4].off).toBe(
      'A 60-minute window needs 7 hours of trading before it can be checked, longer than a day’s session.'
    )
  })

  it('says how long a window needs', () => {
    expect(warmUpWords(5)).toContain('so it needs 35 minutes of today’s session first')
    expect(warmUpWords(30)).toContain('so it needs 210 minutes of today’s session first')
    expect(warmUpWords(1)).toContain('the six minutes before, so it needs 7 minutes')
  })

  it('sends the params as the service stores them', () => {
    const form = {
      volWay: 'window' as const,
      volWindow: 15 as const,
      volTimes: '2.50',
      volDayTimes: '1.5',
      volFloor: '',
    }
    expect(volumeParams(form)).toEqual({ way: 'window', window: 15, times: '2.5', floor: 0 })
    expect(volumeParams({ ...form, volFloor: '20000' })).toMatchObject({ floor: 20000 })
    expect(volumeParams({ ...form, volWay: 'day', volDayTimes: '2' })).toEqual({
      way: 'day',
      days: 20,
      times: '2',
    })
  })
})
