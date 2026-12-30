import { describe, expect, it } from 'vitest'
import recorded from './bridge.answers.json'
import { type Day, isUpdate, lastClosed, readFrom, withAnswer, withPush } from './day'
import type { BarsAnswer, Hold, Minute, Update } from './types'

const answer = recorded.answers.bars.answer.data as unknown as BarsAnswer
const pushes = recorded.pushes as unknown as Update[]
const PHONE = 1_000_000

const starts = (day: Day) => day.bars.map((minute) => minute[0])
const minute = (start: number, close: number, bought = 65): Minute => [
  start, close, close, close, close, 0, [[Math.floor(close / 5), 0, bought]],
] // biome-ignore format: a minute on one line
/** A small day: 100 and 160 closed, 220 forming, at the server's 220,000 ms. */
const held = (more: Partial<Day> = {}): Day => ({
  ...answer,
  now_ms: 220_000,
  offset: 0,
  lacks: null,
  forming: 220,
  bars: [minute(100, 10), minute(160, 11), minute(220, 12)],
  ...more,
})
const push = (more: Partial<Update>): Update => {
  const { today: _today, days: _days, instrument: _instrument, ...now } = answer
  return { ...now, now_ms: 230_000, prev: 160, forming: 220, bars: [], ...more }
}

describe('the recorded day and its pushes', () => {
  it('carry each closed minute into the day once, and the forming one anew each time', () => {
    let day = withAnswer(null, answer, PHONE)
    expect(day.offset).toBe(answer.now_ms - PHONE)
    const before = starts(day)
    for (const update of pushes) {
      const next = withPush(day, update, PHONE)
      expect(next).not.toBeNull()
      day = next as Day
      expect(day.lacks).toBeNull()
      expect(day.last).toBe(update.last)
    }
    expect(starts(day)).toEqual([...before, before[before.length - 1] + 60])
    // Every part of the day's volume is somewhere: the page adds up as the service does.
    const counted = day.bars.reduce(
      (sum, [, , , , , unjudged, cells]) =>
        sum + unjudged + cells.reduce((all, [, sold, bought]) => all + sold + bought, 0),
      0
    )
    const gaps = day.gaps.reduce((sum, gap) => sum + gap.volume, 0)
    expect((day.before ?? 0) + counted + gaps + (day.after ?? 0)).toBe(day.volume)
  })

  it("a hold's answer is an update, and letting go is not", () => {
    expect(isUpdate(recorded.answers.watch.answer.data as unknown as Hold)).toBe(true)
    expect(isUpdate(recorded.answers.watch_let_go.answer.data as unknown as Hold)).toBe(false)
  })
})

describe('a push', () => {
  it('that follows the last closed minute replaces the forming one', () => {
    const day = withPush(held(), push({ bars: [minute(220, 13)] }), 0) as Day
    expect(starts(day)).toEqual([100, 160, 220])
    expect(day.bars[2][4]).toBe(13)
    expect(day.lacks).toBeNull()
  })

  it('after one that was lost says from where the day must be read, and keeps saying it', () => {
    // 220 closed in the lost push: the page holds it as it was half way.
    const one = withPush(
      held(),
      push({ prev: 220, forming: 280, bars: [minute(280, 14)] }),
      0
    ) as Day
    expect(one.lacks).toBe(160)
    expect(readFrom(one)).toBe(160)
    const later = push({
      now_ms: 240_000,
      prev: 280,
      forming: 340,
      bars: [minute(280, 14), minute(340, 15)],
    })
    const two = withPush(one, later, 0) as Day
    expect(two.lacks).toBe(160)
    const read = {
      ...answer,
      now_ms: 250_000,
      forming: 340,
      bars: [minute(220, 12.5, 650), minute(280, 14), minute(340, 16)],
    }
    const whole = withAnswer(two, read, 0, 160)
    expect(whole.lacks).toBeNull()
    expect(starts(whole)).toEqual([100, 160, 220, 280, 340])
    expect(whole.bars[2]).toEqual(minute(220, 12.5, 650))
  })

  it('to a page that holds nothing closed asks for the whole day', () => {
    const empty = held({ bars: [minute(220, 12)] })
    expect(lastClosed(empty)).toBeNull()
    expect((withPush(empty, push({ prev: 160 }), 0) as Day).lacks).toBe(0)
  })

  it('older than what is held changes nothing but a closed minute the page lacked', () => {
    const old = push({ now_ms: 210_000, last: 1, bars: [minute(40, 9), minute(220, 5)] })
    const day = withPush(held(), old, 0) as Day
    expect(starts(day)).toEqual([40, 100, 160, 220])
    expect(day.bars[3][4]).toBe(12)
    expect(day.last).toBe(answer.last)
  })

  it("after the server's clock was set back is taken", () => {
    const day = withPush(held({ now_ms: 100_000_000 }), push({ bars: [minute(220, 13)] }), 0) as Day
    expect(day.now_ms).toBe(230_000)
  })

  it("about another instrument or another day is not this day's", () => {
    expect(withPush(held(), push({ id: 'BANKNIFTY' }), 0)).toBeNull()
    expect(withPush(held(), push({ day: '2026-12-24' }), 0)).toBeNull()
  })
})

describe('an answer', () => {
  it('read while pushes came does not undo them', () => {
    const pushed = withPush(held(), push({ now_ms: 260_000, bars: [minute(220, 13)] }), 0) as Day
    const read = {
      ...answer,
      now_ms: 225_000,
      forming: 220,
      bars: [minute(160, 11), minute(220, 12)],
    }
    const day = withAnswer(pushed, read, 0, 100)
    expect(day.bars[2][4]).toBe(13)
    expect(day.now_ms).toBe(260_000)
  })

  it('read from after a hole that a push then showed leaves the hole to be read', () => {
    const day = withAnswer(held({ lacks: 100 }), { ...answer, now_ms: 230_000, bars: [] }, 0, 160)
    expect(day.lacks).toBe(100)
  })

  it('of another day takes the place of the one held', () => {
    const next = { ...answer, day: '2026-12-24', bars: [minute(900, 1)] }
    expect(starts(withAnswer(held(), next, 0, 160))).toEqual([900])
  })
})
