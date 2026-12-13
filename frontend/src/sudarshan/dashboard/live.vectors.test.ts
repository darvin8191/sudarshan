/**
 * N16.1 (decision O3): a price connection whose first connect has not come in 10 s is its own
 * state. The vectors in live.vectors.json are the contract: each states how long the screen has
 * waited, what it holds and what the line must be, and the words each such line says.
 */
import { describe, expect, it } from 'vitest'
import { feedWords } from './LiveLine'
import { type FeedLine, FIRST_CONNECT_MS, feedLine, sameFeedState } from './live'
import vectors from './live.vectors.json'

type LineInput = Parameters<typeof feedLine>[0]

describe('the feed line before a first connect (vectors)', () => {
  it('gives the first connect ten seconds', () => {
    expect(FIRST_CONNECT_MS).toBe(10_000)
  })

  it.each(vectors.lines.map((each) => [each.name, each] as const))('%s', (_name, each) => {
    expect(feedLine(each.input as LineInput)).toEqual(each.line)
  })

  it.each(vectors.words.map((each) => [each.name, each] as const))('says %s', (_name, each) => {
    const line = each.line as Exclude<FeedLine, { kind: 'live' } | { kind: 'idle' }>
    expect(feedWords(line, each.now)).toBe(each.words)
  })

  it('tells not connected from connecting, so a screen draws the change', () => {
    const connecting: FeedLine = { kind: 'connecting', at: null, stale: true, again: false }
    expect(sameFeedState(connecting, { ...connecting, unreached: true })).toBe(false)
    expect(
      sameFeedState({ ...connecting, unreached: true }, { ...connecting, at: 1, unreached: true })
    ).toBe(true)
  })
})
