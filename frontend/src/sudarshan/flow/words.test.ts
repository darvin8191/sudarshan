import { afterEach, describe, expect, it, vi } from 'vitest'
import { barsOf, listOf } from '@/test/flowAnswers'
import type { Day } from './day'
import { DEFAULTS, readPrefs, savePrefs } from './prefs'
import type { FlowState } from './types'
import {
  aheadWords,
  emptyWords,
  feedLine,
  gapWords,
  nameOf,
  opensWords,
  priceWords,
  signedWords,
  stateWords,
} from './words'

/** The recorded day in a state, held by a phone whose clock is 90 s behind the server's. */
const dayIn = (state: FlowState, more: Partial<Day> = {}): Day => ({
  ...barsOf('bars'),
  offset: 90_000,
  lacks: null,
  state,
  ...more,
})
const pictureAt = (barsOf('bars').at_ms as number) - 90_000 // on this phone's clock

describe('how fresh the figures are', () => {
  it('Real-time only in the room, while prices come', () => {
    const day = dayIn('counting')
    expect(feedLine(day, 'joined', pictureAt + 9_000)).toEqual({ kind: 'live' })
    expect(feedLine(day, 'joined', pictureAt + 11_000)).toEqual({
      kind: 'delayed',
      at: pictureAt,
      stale: true,
    })
    expect(feedLine(day, 'unknown', pictureAt)).toMatchObject({ kind: 'connecting', again: false })
    expect(feedLine(day, 'out', pictureAt)).toMatchObject({ kind: 'connecting', again: true })
  })

  it.each([
    ['waiting', 'waiting'],
    ['no_feed', 'connecting'],
    ['before', 'closed'],
    ['closed', 'closed'],
    ['expired', 'idle'],
    ['unknown', 'idle'],
    ['refused', 'idle'],
  ] as Array<[FlowState, string]>)('%s is never Real-time', (state, kind) => {
    expect(feedLine(dayIn(state), 'joined', pictureAt).kind).toBe(kind)
  })
})

describe('figures in words', () => {
  it('say who is ahead, and by how much', () => {
    expect(aheadWords(12_400)).toBe('Buyers ahead by 12,400')
    expect(aheadWords(-151_385)).toBe('Sellers ahead by 1,51,385')
    expect(aheadWords(0)).toBe('Buyers and sellers even')
    expect([signedWords(3_240), signedWords(-310), signedWords(0)]).toEqual(['+3,240', '−310', '0'])
  })

  it("write a price with its tick's decimals", () => {
    expect(priceWords(25_198.6, 0.1)).toBe('25,198.6')
    expect(priceWords(512.35, 0.05)).toBe('512.35')
    expect(priceWords(56_400, 0.2)).toBe('56,400.0')
    expect(priceWords(81_250, null)).toBe('81,250.00')
  })

  it('name a stretch that was not seen, with what traded in it', () => {
    const [gap] = barsOf('bars').gaps
    expect(gapWords(gap)).toMatch(
      /^Not seen 09:46 to 09:50: [\d,]+ traded while the price feed was not connected to Upstox\.$/
    )
    expect(gapWords({ ...gap, why: 'restart' })).toContain('the order flow service was restarted')
  })

  it('say when a session begins, with its day when it is not today', () => {
    const { session, now_ms } = barsOf('bars')
    const start = session?.start_ms as number
    expect(opensWords(start, now_ms)).toBe('Opens 09:15')
    expect(opensWords(start + 86_400_000, now_ms)).toBe('Opens Thu 09:15')
  })

  it('name an instrument as the books do', () => {
    const [nifty, , ...rest] = listOf('list').items
    expect(nameOf(nifty)).toEqual({ title: 'NIFTY FUT', detail: 'Expires 29 Dec' })
    expect(rest.map((item) => nameOf(item).title)).toEqual(['SBIN', 'NIFTY 25,000 CE'])
    expect(nameOf({ ...nifty, symbol: null, expiry: null }).title).toBe('NIFTY FUT')
  })
})

it('every state that stands in the way has its sentence, and every empty chart', () => {
  const states: FlowState[] = [
    'counting', 'waiting', 'no_feed', 'before', 'closed', 'expired', 'unknown', 'refused',
  ] // biome-ignore format: the eight states
  expect(states.filter((state) => stateWords(state) !== null)).toEqual([
    'no_feed',
    'expired',
    'unknown',
    'refused',
  ])
  for (const state of states) {
    expect(emptyWords(dayIn(state, { bars: [] }))).toMatch(/^[A-Z].*\.$/)
  }
  expect(emptyWords(dayIn('counting', { day: '2026-12-22' }))).toBe(
    'Nothing was counted on this day.'
  )
})

describe('what the page opens with', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
  })

  it('is kept on this phone, and nonsense there is not taken', () => {
    expect(readPrefs()).toEqual(DEFAULTS)
    savePrefs({ id: 'NSE:SBIN', view: 'footprint', minutes: 15, width: 2 })
    expect(readPrefs()).toEqual({ id: 'NSE:SBIN', view: 'footprint', minutes: 15, width: 2 })
    for (const kept of ['{', 'null', '7', '{"id":5,"view":"x","minutes":7,"width":13}']) {
      localStorage.setItem('sudarshan-order-flow', kept)
      expect(readPrefs(), kept).toEqual(DEFAULTS)
    }
  })

  it('is the usual when the browser refuses storage', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('refused')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('refused')
    })
    savePrefs(DEFAULTS)
    expect(readPrefs()).toEqual(DEFAULTS)
  })
})
