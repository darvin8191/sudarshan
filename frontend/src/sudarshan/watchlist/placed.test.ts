/** M8.3 N4.2: where a row dragged in today's list lands, against hand-typed vectors. */
import { describe, expect, it } from 'vitest'
import vectors from './placed.vectors.json'
import { placed } from './rows'

describe('a row dragged to its place (M8.3 N4.2)', () => {
  it.each(vectors.cases)('$name', (c) => {
    const items = c.ids.map((id) => ({ id, symbol: `S${id}`, exchange: 'NSE', position: id }))
    const out = placed(items, c.id, c.to)
    if (c.order === 'same') expect(out).toBe(items)
    else expect(out.map((item) => item.id)).toEqual(c.order)
    expect(items.map((item) => item.id)).toEqual(c.ids) // the list it was given is left alone
  })
})
