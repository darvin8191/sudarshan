import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { RiskState } from '@/api/risk'
import type { Buy, BuyPhase, Seen } from './buys'
import { screenBlock, sideBlock } from './gate'
import {
  askWarnings,
  buyNews,
  kindWords,
  NOT_SURE,
  priceWarning,
  priceWords,
  roundRupees,
  slippageWords,
  strikeName,
  waitingWords,
  waitWords,
} from './words'

/** Mon 16 Nov 2026, 10:42:06 in India. */
const NOW = Date.UTC(2026, 10, 16, 5, 12, 6)

// A contract's words leave the year out in the year it expires only, so "today" is that day here.
beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: NOW })
})
afterEach(() => {
  vi.useRealTimers()
})

const buy = (phase: BuyPhase, over: Partial<Buy> = {}): Buy => ({
  id: 'x.1',
  sandbox: false,
  order: {
    symbol: 'NIFTY17NOV2625900CE',
    exchange: 'NFO',
    quantity: 130,
    lots: 2,
    product: 'MIS',
    kind: 'LIMIT',
    price: 102.9,
  },
  pressedAt: NOW,
  phase,
  answeredAt: NOW + 200,
  noAnswer: false,
  said: null,
  orderid: phase === 'sent' ? 'A2' : null,
  known: [],
  seen: null,
  missingAt: null,
  ...over,
})
const seen = (over: Partial<Seen>): Seen => ({
  status: 'open',
  average: null,
  filled: null,
  reason: '',
  ...over,
})

describe('what became of the last buy', () => {
  const news = (phase: BuyPhase, over: Partial<Buy> = {}, at = NOW + 1_000) =>
    buyNews(buy(phase, over), at)

  it('on its way cannot be put away', () => {
    expect(news('sending')).toMatchObject({
      title: 'Sending the buy',
      detail: '130 NIFTY 25,900 CE · 17 Nov, limit 102.90',
      done: false,
    })
  })

  it('without an answer: not sure, what was sent and when, how long Buy stays off, and Orders', () => {
    const held = news('unsure', { noAnswer: true, missingAt: NOW + 9_000 }, NOW + 70_000)
    expect(held).toMatchObject({ tone: 'warn', title: NOT_SURE, orders: true, done: false })
    expect(held.detail).toBe(
      'No word yet from Upstox on 130 NIFTY 25,900 CE · 17 Nov, sent at 10:42:06.'
    )
    expect(held.wait).toBe(
      'Not in Orders at 10:42:15. Buy waits until it is known, 1 min 20 s at most.'
    )
    expect(news('unsure', { noAnswer: true, sandbox: true }).detail).toContain('the sandbox')
  })

  it('never confirmed once its hold is over: look in Orders first', () => {
    const over = news('unsure', { noAnswer: true }, NOW + 150_000)
    expect(over).toMatchObject({ tone: 'warn', title: NOT_SURE, orders: true, done: true })
    expect(over.detail).toMatch(/never confirmed. Look in Orders before you buy again/)
  })

  it('is said as the order book has it', () => {
    const of = (over: Partial<Seen>) => news('sent', { seen: seen(over) })
    expect(news('sent').title).toBe('Buy sent')
    expect(of({}).title).toBe('Waiting to be filled')
    expect(of({ filled: 65 }).title).toBe('Bought 65 of 130 so far')
    expect(of({ status: 'complete', average: 102.35 })).toMatchObject({
      tone: 'good',
      title: 'Bought at 102.35',
    })
    // Nothing bought is said only when the book says 0 filled; Live's order book says nothing.
    expect(of({ status: 'cancelled', filled: 0 }).title).toBe('Cancelled, nothing bought')
    expect(of({ status: 'cancelled' })).toMatchObject({
      tone: 'warn',
      title: 'Cancelled. Check what is held.',
      orders: true,
    })
    expect(of({ status: 'open', filled: 0 }).title).toBe('Waiting to be filled')
    expect(of({ status: 'cancelled', filled: 65 }).title).toBe('Bought 65, the rest was cancelled')
    const no = of({ status: 'rejected', reason: 'Margin is short by ₹2,300.' })
    expect(no).toMatchObject({ tone: 'bad', title: 'Rejected by Upstox', orders: true })
    expect(no.detail).toMatch(/Margin is short by ₹2,300\.$/)
  })

  it('refused, or waiting for approval, says so in the app’s own words', () => {
    expect(news('refused', { said: 'The kill switch is on.' })).toMatchObject({
      tone: 'bad',
      title: 'Not placed',
      detail: 'The kill switch is on.',
    })
    expect(news('queued').detail).toMatch(/Action Center/)
  })
})

describe('the small words', () => {
  it('of an order’s kind, price and slippage', () => {
    expect(kindWords('LIMIT', 0.5)).toBe('Ask + 0.50')
    expect(kindWords('LIMIT', 0)).toBe('At the ask')
    expect(kindWords('MARKET', 0.5)).toBe('Market order')
    expect(priceWords('LIMIT', 102.9)).toBe('limit 102.90')
    expect(priceWords('MARKET', null)).toBe('at market')
    expect(slippageWords(32.5)).toBe('up to ₹32.50 more')
    expect(slippageWords(0)).toBe('nothing more')
    expect(slippageWords(null)).toBe('no ask now')
    expect(roundRupees(6_653.4)).toBe('₹6,653')
    expect(strikeName(25_900, 'pe')).toBe('25,900 PE')
  })

  it('of a wait', () => {
    expect(waitWords(80_000)).toBe('1 min 20 s')
    expect(waitWords(120_000)).toBe('2 min')
    expect(waitWords(1)).toBe('1 s')
  })

  it('of the buys an exit leaves waiting', () => {
    expect(waitingWords(0)).toBeNull()
    expect(waitingWords(1)).toMatch(/still waiting to be filled, and stays/)
    expect(waitingWords(2)).toMatch(/^2 buys are still waiting/)
  })

  it('of a price that is not current', () => {
    expect(priceWarning({ kind: 'ok' })).toBeNull()
    expect(priceWarning({ kind: 'old', at: NOW })).toBe(
      'These prices are from 10:42:06, not now. A buy asks first.'
    )
    expect(priceWarning({ kind: 'old', at: null })).toMatch(/not current/)
    expect(priceWarning({ kind: 'hours' })).toMatch(/hours could not be read/)
  })
})

describe('the confirmation’s warnings', () => {
  it('say each reason but the switch itself, the unconfirmed buy first', () => {
    const said = askWarnings(['earlier', 'old', 'moved', 'switch'], {
      earlier: buy('unsure'),
      price: { kind: 'old', at: NOW },
      contract: '25,950 CE',
    })
    expect(said).toEqual([
      'The buy of 130 NIFTY 25,900 CE · 17 Nov at 10:42:06 was never confirmed. If Orders shows it, this buys a second time.',
      'This price is from 10:42:06, not now.',
      'The screen changed just before your press: this is 25,950 CE.',
    ])
    const plain = { earlier: null, price: { kind: 'ok' } as const, contract: '25,950 CE' }
    expect(askWarnings(['switch'], plain)).toEqual([])
  })
})

describe('what stops a buy', () => {
  const risk = (over: Partial<RiskState> = {}, on = false): RiskState =>
    ({ stage: 'on', kill_switch: { known: true, on }, ...over }) as RiskState
  const facts = {
    settings: { reach: 'on' as const },
    mode: 'live' as const,
    risk: risk(),
    marketOpen: true as boolean | null,
    opensAt: null as number | null,
    stoppedAt: null as number | null,
    now: NOW,
  }

  it('is nothing in the market’s hours with everything well, or while the hours are not known', () => {
    expect(screenBlock(facts)).toBeNull()
    expect(screenBlock({ ...facts, risk: null, marketOpen: null })).toBeNull()
  })

  it('is the setting, in Live while it says Analyze only', () => {
    const only = { ...facts, settings: { reach: 'analyze' as const } }
    expect(screenBlock(only)).toMatchObject({ next: { to: 'settings' } })
    expect(screenBlock({ ...only, mode: 'analyzer' })).toBeNull()
  })

  it('is the guard, with the cause and the Risk page, before the clock', () => {
    const said = (state: RiskState) => screenBlock({ ...facts, risk: state, marketOpen: false })
    expect(said(risk({}, true))).toMatchObject({ next: { to: 'risk' } })
    expect(said(risk({}, true))?.why).toMatch(/kill switch is on/)
    const unread = risk({ kill_switch: { known: false, on: null } } as never)
    expect(said(unread)?.why).toMatch(/cannot be read/)
    const day = (each: object) => risk({ daily: { live: each } } as never)
    expect(said(day({ locked: true }))?.why).toMatch(/daily loss limit/)
    expect(said(day({ locked: false, unchecked: true, paused: true }))?.why).toMatch(/paused/)
  })

  it('is not a guard that does not act on this book', () => {
    const sandboxOnly = risk({ stage: 'sandbox' }, true)
    expect(screenBlock({ ...facts, risk: sandboxOnly })).toBeNull()
    expect(screenBlock({ ...facts, risk: sandboxOnly, mode: 'analyzer' })).not.toBeNull()
    expect(screenBlock({ ...facts, risk: risk({ stage: 'off' }, true) })).toBeNull()
  })

  it('is an expiry that has stopped trading, and a shut market with when it opens', () => {
    const stopped = screenBlock({ ...facts, stoppedAt: Date.UTC(2026, 10, 16, 10, 0) })
    expect(stopped).toEqual({
      why: 'This expiry stopped trading at 15:30. Pick the next one.',
      next: { to: 'expiry' },
    })
    const shut = { ...facts, marketOpen: false }
    expect(screenBlock({ ...shut, opensAt: Date.UTC(2026, 10, 17, 3, 45) })?.why).toBe(
      'The market is closed, and opens Tue 09:15. Nothing can be bought here until then.'
    )
    expect(screenBlock(shut)?.why).toBe(
      'The market is closed. Nothing can be bought here until then.'
    )
  })

  it('of one side only: no ask, or no lot size', () => {
    expect(sideBlock({ kind: 'none' }, 65)).toBe('No ask now')
    expect(sideBlock({ kind: 'ok' }, 0)).toBe('No lot size')
    expect(sideBlock({ kind: 'old', at: null }, 65)).toBeNull()
  })
})

describe('review v0.27.0: an order that is only like the buy', () => {
  const alike = (over: Partial<Seen>) =>
    buyNews(buy('sent', { alike: true, orderid: 'DESK7', seen: seen(over) }), NOW + 1_000)

  it('is never called bought: it may be one from another screen', () => {
    const said = alike({ status: 'complete', average: 102.35 })
    expect(said).toMatchObject({
      tone: 'warn',
      title: 'An order like it is in Orders',
      orders: true,
    })
    expect(said.detail).toMatch(
      /got no answer\. It is filled\. It may be this buy or one from another screen/
    )
    expect(said.title).not.toMatch(/Bought/)
  })

  it.each([
    ['open', 'It is waiting to be filled'],
    ['cancelled', 'It was cancelled'],
    ['rejected', 'It was rejected'],
  ])('says what the book says of it: %s', (status, words) => {
    expect(alike({ status }).detail).toContain(words)
  })
})
