/** M8.4 N4.1: where a symbol dragged in v2's edit mode lands, against hand-typed vectors. */
import { describe, expect, it } from 'vitest'
import { type Draft, dropTarget, inGroup, placeRow } from './arrange'
import vectors from './place.vectors.json'

const draft = vectors.draft as Draft
const groups = (d: Draft) => ({
  none: inGroup(d, null).map((row) => row.id),
  '10': inGroup(d, 10).map((row) => row.id),
  '11': inGroup(d, 11).map((row) => row.id),
})

describe('a symbol put in its place (M8.4 N4.1)', () => {
  it.each(vectors.place)('$name', (c) => {
    const out = placeRow(draft, c.id, c.section, c.before)
    if (c.groups === 'same') expect(out).toBe(draft)
    else expect(groups(out)).toEqual(c.groups)
    expect(groups(draft)).toEqual({ none: [1, 5], '10': [2, 3], '11': [4] }) // the draft given is left alone
  })
})

describe('where a symbol let go lands (M8.4 N4.1)', () => {
  it.each(vectors.drop)('$name', (c) => {
    expect(dropTarget(draft, c.id, c.index)).toEqual({ section: c.section, before: c.before })
  })
})
