/** M11.1, v0.26.0: the lines of one frame are drawn together, the newest of each instrument. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { SymbolData } from '@/lib/MarketDataManager'
import { frames } from '@/test/frames'
import { framePacer } from './framePacer'

const line = (symbol: string, ltp: number): SymbolData => ({
  symbol,
  exchange: 'NFO',
  data: { ltp },
})

beforeEach(() => frames.install())
afterEach(() => vi.unstubAllGlobals())

describe('framePacer', () => {
  it('draws once a frame, with the newest line of each instrument', () => {
    const drawn: Array<Record<string, number | undefined>> = []
    const pacer = framePacer((lines) =>
      drawn.push(Object.fromEntries([...lines].map(([key, each]) => [key, each.data.ltp])))
    )
    pacer.add('A', line('A', 1))
    pacer.add('B', line('B', 5))
    pacer.add('A', line('A', 2))
    expect(drawn).toEqual([])
    frames.flush()
    expect(drawn).toEqual([{ A: 2, B: 5 }])
    frames.flush()
    expect(drawn).toHaveLength(1) // nothing came: nothing is drawn
    pacer.add('B', line('B', 6))
    frames.flush()
    expect(drawn[1]).toEqual({ B: 6 })
  })

  it('draws nothing once stopped, and starts clean after it', () => {
    const draw = vi.fn()
    const pacer = framePacer(draw)
    pacer.add('A', line('A', 1))
    pacer.stop()
    frames.flush()
    expect(draw).not.toHaveBeenCalled()
    pacer.add('B', line('B', 5))
    frames.flush()
    expect([...draw.mock.calls[0][0].keys()]).toEqual(['B'])
  })
})
