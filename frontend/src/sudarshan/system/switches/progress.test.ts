/** What a card says while its change runs, read after read (D25). */
import { describe, expect, it } from 'vitest'
import type { FeaturesState, PastChange, RunningChange } from '@/api/switches'
import {
  begin,
  follow,
  NO_ANSWER,
  QUIET_MS,
  RESTARTING,
  STARTING,
  type Track,
  WORKING,
} from './progress'

const state = (change: RunningChange | null, last: PastChange[] = []): FeaturesState => ({
  ready: true,
  installed: true,
  guide: { release: '', url: '' },
  market_until: '',
  switches: [],
  fixed: [],
  change,
  last,
})
const running = (id: string, step: string, text: string): RunningChange => ({
  id,
  switch: 'tax',
  to: 'on',
  title: 'Tax view and actual charges',
  step,
  text,
  at: 1,
})
const answer = (id: string, ok: boolean, text: string): PastChange => ({
  id,
  switch: 'tax',
  to: 'on',
  ok,
  waits: false,
  text,
  at: 2,
})
const MINE = begin('a1', 'tax', 'on')

describe('a change this phone asked for', () => {
  it('goes from the request to the answer, across a restart of the app', () => {
    const reads: [FeaturesState | null, string, null | { ok: boolean }][] = [
      [state(running('a1', 'waiting', 'The server is about to start.')), STARTING, null],
      [
        state(running('a1', 'restarting', 'Restarting the journal.')),
        'Restarting the journal.',
        null,
      ],
      [null, RESTARTING, null],
      [null, RESTARTING, null],
      [state(running('a1', 'checking', 'Waiting.')), 'Waiting.', null],
      [state(null), WORKING, null],
      [state(null, [answer('a1', true, 'It is on.')]), 'It is on.', { ok: true }],
    ]
    let track: Track | null = MINE
    let at = 1000
    for (const [read, text, done] of reads) {
      track = follow(track, { state: read, at })
      expect(track).toMatchObject({ id: 'a1', switch: 'tax', to: 'on', text, done })
      at += 2000
    }
  })

  it('says a change that was put back as one that failed', () => {
    const track = follow(MINE, { state: state(null, [answer('a1', false, 'Put back.')]), at: 1 })
    expect(track).toMatchObject({ text: 'Put back.', done: { ok: false } })
  })

  it('takes only its own answer, never the newest one', () => {
    const track = follow(MINE, { state: state(null, [answer('b2', true, 'Another.')]), at: 1 })
    expect(track).toMatchObject({ text: WORKING, done: null })
  })

  it('says when nobody on the server picked it up', () => {
    const track = follow(MINE, {
      state: state(running('a1', 'not_taken', 'Not picked up.')),
      at: 1,
    })
    expect(track).toMatchObject({ text: 'Not picked up.', done: { ok: false } })
  })

  it('is given up only after a while of reads that say nothing, not of a server that is away', () => {
    let track = follow(MINE, { state: state(null), at: 1000 })
    track = follow(track, { state: state(null), at: 1000 + QUIET_MS - 1 })
    expect(track?.done).toBeNull()
    track = follow(track, { state: null, at: 1000 + QUIET_MS }) // the app went away: start again
    track = follow(track, { state: state(null), at: 1000 + 3 * QUIET_MS })
    expect(track?.done).toBeNull()
    track = follow(track, { state: state(null), at: 1000 + 4 * QUIET_MS })
    expect(track).toMatchObject({ text: NO_ANSWER, done: { ok: false } })
  })

  it('stays as it ended until another one starts', () => {
    const ended = follow(MINE, { state: state(null, [answer('a1', true, 'It is on.')]), at: 1 })
    expect(follow(ended, { state: state(null), at: 2 })).toBe(ended)
    expect(follow(ended, { state: null, at: 3 })).toBe(ended)
    expect(follow(ended, { state: state(running('a1', 'checking', 'x')), at: 4 })).toBe(ended)
  })
})

describe('a change another phone asked for, or this one before the page was opened again', () => {
  it('is followed like its own', () => {
    let track = follow(null, {
      state: state(running('b2', 'saving', 'Saving the setting.')),
      at: 1,
    })
    expect(track).toMatchObject({ id: 'b2', text: 'Saving the setting.', done: null })
    track = follow(track, { state: state(null, [answer('b2', true, 'It is on.')]), at: 2 })
    expect(track).toMatchObject({ text: 'It is on.', done: { ok: true } })
  })

  it('is nothing when nothing runs', () => {
    expect(follow(null, { state: state(null, [answer('b2', true, 'Old.')]), at: 1 })).toBeNull()
    expect(follow(null, { state: null, at: 1 })).toBeNull()
  })
})
