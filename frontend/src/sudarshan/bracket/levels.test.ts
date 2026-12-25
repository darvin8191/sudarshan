/**
 * The previewed levels against the server's own worked cases (M5.20): one file, read here and by
 * sudarshan/bracket/tests/test_bracket_rules.py, so the form and the server cannot disagree.
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { followedStop, inPoints, resultAt, snap, trailPlan } from './levels'
import type { Side, TrailAsked } from './types'

interface Case {
  name: string
  side: Side
  average: number
  tick: number
  stop: number | null
  trail: TrailAsked | null
  gap: number | null
  start: number | null
  starts_at: number | null
  steps: { price: number; stop_now: number | null; best: number; trailing: boolean }[]
}
const file = resolve(process.cwd(), '../sudarshan/bracket/tests/vectors/levels.json')
const { cases } = JSON.parse(readFileSync(file, 'utf8')) as { cases: Case[] }

describe('the levels the form shows', () => {
  it.each(
    cases.filter((each) => each.trail !== null).map((each) => [each.name, each] as const)
  )('%s', (_name, { side, average, tick, trail, gap, start, starts_at, stop, steps }) => {
    const plan = trailPlan(side, average, tick, trail as TrailAsked)
    expect([plan.gap, plan.start, plan.startsAt]).toEqual([gap, start, starts_at])
    for (const step of steps) {
      const follows = followedStop(side, step.best, plan.gap, tick)
      const tighter = stop === null || (side === 'long' ? follows > stop : follows < stop)
      if (step.trailing && tighter) expect(step.stop_now).toBe(follows)
    }
  })

  it('lands a half on the same step as the server', () => {
    expect(snap(0.5, 1)).toBe(0)
    expect(snap(1.5, 1)).toBe(2)
    expect(snap(2.5, 1)).toBe(2)
    expect(inPoints(10, 'percent', 87.35, 0.05)).toBe(8.75)
  })

  it('says what a level would book on either side', () => {
    expect(resultAt('long', 110, 65, 90)).toBe(-1300)
    expect(resultAt('short', 110, 65, 90)).toBe(1300)
  })
})
