/** The legs placed together, in words (M11.7): what is asked, and what each answer says. */
import { describe, expect, it } from 'vitest'
import {
  endWords,
  filledLegs,
  type LegState,
  mayHaveGone,
  readTold,
  type SetTold,
  setOf,
  stateWords,
  type ToldLeg,
} from './legsTogether'
import { legsOfPicks, type Pick } from './payoff'

const C = 'NIFTY17NOV2625900CE'
const SOLD = 'NIFTY17NOV2626000CE'
const PICKS: Pick[] = [
  { exchange: 'NFO', symbol: SOLD, side: -1, lots: 2 },
  { exchange: 'NFO', symbol: C, side: 1, lots: 1 },
]
const LEGS = legsOfPicks(PICKS, () => ({ lot: 65, tick: 0.05, last: 100, iv: 12 })).legs

const row = (symbol: string, state: string, more: Record<string, unknown> = {}) => ({
  exchange: 'NFO',
  symbol,
  action: symbol === SOLD ? 'SELL' : 'BUY',
  quantity: symbol === SOLD ? 130 : 65,
  product: 'NRML',
  pricetype: 'MARKET',
  price: 0,
  state,
  orderid: '1',
  filled: 0,
  average: 0,
  over: false,
  said: '',
  ...more,
})
const answer = (stopped: string, at: number | null, legs: unknown[]) => ({
  status: 'success',
  request: 'request-0001',
  at: 1_766_400_100,
  done: true,
  stopped,
  stopped_at: at,
  legs,
})
const told = (stopped: string, at: number | null, legs: unknown[]) =>
  readTold(answer(stopped, at, legs)) as SetTold

describe('what is asked', () => {
  it('bought legs first, each with its side, units, product and price rule', () => {
    expect(
      setOf(
        LEGS,
        'MARKET',
        () => 'NRML',
        () => 9
      )
    ).toEqual([
      {
        exchange: 'NFO',
        symbol: C,
        action: 'BUY',
        quantity: 65,
        product: 'NRML',
        pricetype: 'MARKET',
        price: 0,
      },
      {
        exchange: 'NFO',
        symbol: SOLD,
        action: 'SELL',
        quantity: 130,
        product: 'NRML',
        pricetype: 'MARKET',
        price: 0,
      },
    ])
    const limits = setOf(
      LEGS,
      'LIMIT',
      (leg) => (leg.symbol === C ? 'MIS' : 'NRML'),
      (leg) => (leg.symbol === C ? 102.4 : 58.2)
    )
    expect(limits.map((leg) => [leg.product, leg.pricetype, leg.price])).toEqual([
      ['MIS', 'LIMIT', 102.4],
      ['NRML', 'LIMIT', 58.2],
    ])
  })
})

describe('the answer', () => {
  it('is read whole or not at all: an unknown state is never read as nothing sent', () => {
    expect(told('', null, [row(C, 'filled')])).toMatchObject({
      at: 1_766_400_100_000,
      done: true,
      stoppedAt: null,
    })
    for (const bad of [
      null,
      'a page',
      {},
      { status: 'error', legs: [] },
      answer('', null, [row(C, 'something new')]),
      { ...answer('', null, []), request: 5 },
      { ...answer('', null, []), legs: null },
      { ...answer('', null, []), legs: [null] },
    ])
      expect(readTold(bad)).toBeNull()
  })

  const WORDS: Array<[LegState, Record<string, unknown>, string]> = [
    ['waiting', {}, 'Waiting for its turn'],
    ['sending', {}, 'Sending'],
    ['sent', {}, 'Sent: Orders does not show it yet'],
    ['working', {}, 'In Orders, not filled yet'],
    ['working', { pricetype: 'LIMIT', price: 102.4 }, 'In Orders, waiting for ₹102.40'],
    ['part', { filled: 30 }, 'Filled 30 of 65 so far'],
    ['part', { filled: 30, over: true }, 'Filled 30 of 65, the rest has ended'],
    ['filled', { filled: 65, average: 102.4 }, 'Filled at ₹102.40'],
    ['filled', { filled: 65 }, 'Filled'],
    ['refused', { said: 'UDAPI1150: Margin is short' }, 'Refused: Margin is short'],
    ['refused', {}, 'Refused'],
    ['cancelled', {}, 'Cancelled before it filled'],
    ['unconfirmed', {}, 'Not confirmed: it may have reached Upstox'],
    ['not_sent', {}, 'Not sent'],
  ]
  it.each(WORDS)('%s %j reads "%s"', (state, more, words) => {
    const [leg] = told('', null, [row(C, state, more)]).legs
    expect(stateWords(leg, false)).toBe(words)
  })

  it('names the sandbox where nothing reaches Upstox', () => {
    const [leg] = told('', null, [row(C, 'unconfirmed')]).legs
    expect(stateWords(leg, true)).toBe('Not confirmed: it may have reached the sandbox')
  })

  const legs = (first: string, second: string) => [
    row(C, first, first === 'filled' ? { filled: 65 } : {}),
    row(SOLD, second),
  ]
  const ENDS: Array<[string, number | null, string, string, string]> = [
    ['', null, 'filled', 'filled', 'Every leg is filled.'],
    [
      '',
      null,
      'filled',
      'working',
      'Every leg was sent. Sell 2 x 26,000 CE has not filled whole yet: see Orders.',
    ],
    [
      'refused',
      1,
      'filled',
      'refused',
      'Stopped: Sell 2 x 26,000 CE was refused, so nothing after it was sent.',
    ],
    [
      'cancelled',
      0,
      'cancelled',
      'not_sent',
      'Stopped: Buy 1 x 25,900 CE ended before it filled whole, so nothing after it was sent.',
    ],
    [
      'unconfirmed',
      0,
      'unconfirmed',
      'not_sent',
      'Stopped: Buy 1 x 25,900 CE is not confirmed. It may have reached Upstox, so nothing after it was sent. Check Orders before placing it again.',
    ],
    [
      'unconfirmed',
      null,
      'filled',
      'not_sent',
      'This set is not confirmed: some of it may have reached Upstox. Check Orders before placing any leg again.',
    ],
    [
      'not_filled',
      0,
      'working',
      'not_sent',
      'Stopped: Buy 1 x 25,900 CE has not filled whole, so no sold leg was sent. Its order still waits: change it or cancel it in Orders.',
    ],
    [
      'not_read',
      0,
      'sent',
      'not_sent',
      'Stopped: Orders did not show Buy 1 x 25,900 CE in time, so nothing after it was sent. Check Orders before placing any leg again.',
    ],
    [
      'too_slow',
      1,
      'filled',
      'not_sent',
      'Stopped: Upstox took too long, so Sell 2 x 26,000 CE and the legs after it were not sent.',
    ],
    [
      'exiting',
      1,
      'filled',
      'not_sent',
      'Stopped: an exit of one of these contracts was sent meanwhile, so Sell 2 x 26,000 CE and the legs after it were not sent.',
    ],
    [
      'limits',
      null,
      'not_sent',
      'not_sent',
      'Your risk limits refused these legs. Nothing was sent.',
    ],
    ['later word', 0, 'filled', 'not_sent', 'Stopped before every leg was sent. Check Orders.'],
  ]
  it.each(ENDS)('a set stopped by "%s" at %s', (stopped, at, first, second, words) => {
    expect(endWords(told(stopped, at, legs(first, second)), LEGS, false)).toBe(words)
  })

  it('knows which legs hold something, and which may be at the broker', () => {
    const set = told('refused', 1, [
      row(C, 'part', { filled: 30, over: true }),
      row(SOLD, 'refused'),
    ])
    expect(filledLegs(set).map((leg) => leg.symbol)).toEqual([C])
    const gone = (state: LegState) => mayHaveGone({ state } as ToldLeg)
    expect(
      (['waiting', 'not_sent', 'refused', 'sending', 'sent', 'unconfirmed'] as LegState[]).map(gone)
    ).toEqual([false, false, false, true, true, true])
  })
})
