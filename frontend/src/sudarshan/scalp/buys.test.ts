import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { BookOrder } from '@/sudarshan/books/orderFold'
import { NO_ANSWER_HOLD_MS, SENT_HOLD_MS } from '@/sudarshan/books/sent'
import {
  type Buy,
  type BuyOrder,
  buysNow,
  claimBuy,
  dismissBuy,
  heldUntil,
  holdOf,
  moveBuy,
  noteBuyBook,
  orderMoment,
  QUIET_MS,
  reloadBuysForTests,
  resetBuysForTests,
  settleBuy,
  unproven,
} from './buys'

/** Mon 16 Nov 2026, 10:42:06 in India. */
const NOW = Date.UTC(2026, 10, 16, 5, 12, 6)
const CE: BuyOrder = {
  symbol: 'NIFTY17NOV2625900CE',
  exchange: 'NFO',
  quantity: 65,
  lots: 1,
  product: 'MIS',
  kind: 'LIMIT',
  price: 102.9,
}
const PE: BuyOrder = { ...CE, symbol: 'NIFTY17NOV2625900PE', price: 98.15 }

const row = (over: Partial<BookOrder> = {}): BookOrder =>
  ({
    symbol: CE.symbol,
    exchange: 'NFO',
    action: 'BUY',
    quantity: 65,
    price: 102.9,
    trigger_price: 0,
    pricetype: 'LIMIT',
    product: 'MIS',
    orderid: 'A2',
    order_status: 'complete',
    timestamp: '2026-11-16 10:42:06',
    average_price: 102.4,
    ...over,
  }) as BookOrder

const live = () => buysNow().live as Buy
const claim = (now = NOW, order = CE, known: string[] | null = ['A1']) =>
  claimBuy(order, { sandbox: false, known, now })

beforeEach(() => resetBuysForTests())

describe('one press, one order', () => {
  it('claims before anything awaits: ten presses in one turn make one buy', () => {
    const claimed = Array.from({ length: 10 }, () => claim())
    expect(claimed.filter(Boolean)).toHaveLength(1)
    expect(live()).toMatchObject({ phase: 'sending', order: CE, pressedAt: NOW })
  })

  it('claims nothing while an answer is outstanding, whichever button and however long', () => {
    claim()
    expect(claim(NOW + 5_000)).toBeNull()
    expect(claim(NOW + 5_000, PE)).toBeNull()
    expect(claim(NOW + 60 * 60_000)).toBeNull()
    expect(holdOf(buysNow(), false, NOW + 5_000)).toBe('sending')
  })

  it('claims nothing inside a second of a press, though the answer came in between', () => {
    const buy = claim() as Buy
    settleBuy(buy.id, { phase: 'sent', orderid: 'A2' }, NOW + 90)
    expect(claim(NOW + 200)).toBeNull()
    expect(claim(NOW + 200, PE)).toBeNull()
    expect(claim(NOW + QUIET_MS - 1)).toBeNull()
    expect(claim(NOW + QUIET_MS)).not.toBeNull()
  })

  it('claims nothing inside a second of a press that was refused either', () => {
    const buy = claim() as Buy
    settleBuy(buy.id, { phase: 'refused', said: 'No margin.' }, NOW + 50)
    expect(claim(NOW + 300)).toBeNull()
    expect(claim(NOW + QUIET_MS)).not.toBeNull()
  })

  it('keeps the two books apart, but a press in one quiets the other too', () => {
    claim()
    expect(claimBuy(CE, { sandbox: true, now: NOW + 400 })).toBeNull()
    expect(claimBuy(CE, { sandbox: true, now: NOW + QUIET_MS })).not.toBeNull()
    expect(live().phase).toBe('sending')
  })

  it('is not held an hour by a clock set back', () => {
    const buy = claim() as Buy
    settleBuy(buy.id, { phase: 'sent', orderid: 'A2' }, NOW + 90)
    expect(claim(NOW - 3_600_000)).not.toBeNull()
  })
})

describe('a send without an answer', () => {
  it('holds every buy in its book for 150 s from the press, then one may be claimed again', () => {
    const buy = claim() as Buy
    settleBuy(buy.id, { phase: 'unsure', noAnswer: true, said: null }, NOW + 8_000)
    expect(holdOf(buysNow(), false, NOW + 100_000)).toBe('unsure')
    expect(claim(NOW + NO_ANSWER_HOLD_MS - 1)).toBeNull()
    expect(claim(NOW + NO_ANSWER_HOLD_MS - 1, PE)).toBeNull()
    expect(unproven(buysNow(), false, NOW + NO_ANSWER_HOLD_MS - 1)).toBeNull()
    expect(unproven(buysNow(), false, NOW + NO_ANSWER_HOLD_MS)?.id).toBe(buy.id)
    expect(claim(NOW + NO_ANSWER_HOLD_MS)).not.toBeNull()
  })

  it('holds 15 s after an answer the app could not confirm', () => {
    const buy = claim() as Buy
    settleBuy(buy.id, { phase: 'unsure', noAnswer: false, said: 'Not confirmed.' }, NOW + 2_000)
    expect(heldUntil(live())).toBe(NOW + 2_000 + SENT_HOLD_MS)
    expect(claim(NOW + 2_000 + SENT_HOLD_MS - 1)).toBeNull()
    expect(claim(NOW + 2_000 + SENT_HOLD_MS)).not.toBeNull()
  })

  it('takes its answer when it comes late, whatever it is', () => {
    const buy = claim() as Buy
    settleBuy(buy.id, { phase: 'unsure', noAnswer: true, said: null }, NOW + 8_000)
    settleBuy(buy.id, { phase: 'sent', orderid: 'A2' }, NOW + 12_000)
    expect(live()).toMatchObject({ phase: 'sent', orderid: 'A2', noAnswer: false })
    expect(claim(NOW + 12_001)).not.toBeNull()
  })

  it('is let go by a late refusal: nothing was sent', () => {
    const buy = claim() as Buy
    settleBuy(buy.id, { phase: 'unsure', noAnswer: true, said: null }, NOW + 8_000)
    settleBuy(buy.id, { phase: 'refused', said: 'No margin.' }, NOW + 12_000)
    expect(live()).toMatchObject({ phase: 'refused', said: 'No margin.' })
  })

  it('never takes the answer to an earlier buy for its own', () => {
    const first = claim() as Buy
    settleBuy(first.id, { phase: 'unsure', noAnswer: true, said: null }, NOW + 8_000)
    const second = claim(NOW + NO_ANSWER_HOLD_MS) as Buy
    settleBuy(first.id, { phase: 'refused', said: 'Too late.' }, NOW + NO_ANSWER_HOLD_MS + 50)
    expect(live()).toMatchObject({ id: second.id, phase: 'sending' })
  })
})

describe('what the order book says of it', () => {
  const unsure = (known: string[] | null = ['A1']) => {
    const buy = claim(NOW, CE, known) as Buy
    settleBuy(buy.id, { phase: 'unsure', noAnswer: true, said: null }, NOW + 8_000)
    return buy
  }

  it('settles it the moment it lists the order, and the next buy may go', () => {
    unsure()
    noteBuyBook(false, [row({ orderid: 'A1' }), row()], NOW + 8_100)
    expect(live()).toMatchObject({
      phase: 'sent',
      orderid: 'A2',
      seen: { status: 'complete', average: 102.4, reason: '' },
    })
    expect(claim(NOW + 8_200)).not.toBeNull()
  })

  it('does not take an order for ours that it listed before the press, or that is another’s', () => {
    unsure()
    const others = [
      row({ orderid: 'A1' }),
      row({ symbol: PE.symbol }),
      row({ exchange: 'BFO' }),
      row({ action: 'SELL' }),
      row({ quantity: 130 }),
      row({ product: 'NRML' }),
      row({ orderid: '' }),
      row({ timestamp: '2026-11-16 10:40:30' }),
    ]
    for (const each of others) noteBuyBook(false, [each], NOW + 8_100)
    expect(live()).toMatchObject({ phase: 'unsure', missingAt: NOW + 8_100 })
    expect(claim(NOW + 9_000)).toBeNull()
  })

  it('goes by the order’s own time when no book had been read before the press', () => {
    unsure(null)
    noteBuyBook(false, [row({ timestamp: 'just now' })], NOW + 8_100)
    expect(live().phase).toBe('unsure')
    noteBuyBook(false, [row({ timestamp: '2026-11-16 09:20:00' })], NOW + 8_200)
    expect(live().phase).toBe('unsure')
    noteBuyBook(false, [row()], NOW + 8_300)
    expect(live()).toMatchObject({ phase: 'sent', orderid: 'A2' })
  })

  it('never takes an earlier like buy of this screen’s own for it', () => {
    const first = claim() as Buy
    settleBuy(first.id, { phase: 'sent', orderid: 'A2' }, NOW + 90)
    const second = claim(NOW + 4_000) as Buy // the book was not read in between: it knows only A1
    settleBuy(second.id, { phase: 'unsure', noAnswer: true, said: null }, NOW + 12_000)
    noteBuyBook(false, [row({ orderid: 'A1' }), row()], NOW + 12_100)
    expect(live()).toMatchObject({ id: second.id, phase: 'unsure' })
    noteBuyBook(false, [row(), row({ orderid: 'A3' })], NOW + 12_200)
    expect(live()).toMatchObject({ id: second.id, phase: 'sent', orderid: 'A3' })
  })

  it('knows an earlier buy’s order by its late answer, though another buy took its place', () => {
    const first = unsure()
    const at = NOW + NO_ANSWER_HOLD_MS
    const second = claim(at) as Buy
    settleBuy(first.id, { phase: 'sent', orderid: 'A2' }, at + 50)
    settleBuy(second.id, { phase: 'unsure', noAnswer: true, said: null }, at + 8_000)
    noteBuyBook(false, [row({ timestamp: '2026-11-16 10:44:36' })], at + 8_100)
    expect(live()).toMatchObject({ id: second.id, phase: 'unsure' })
  })

  it('learns nothing from a book asked for before the press, or from the other book', () => {
    unsure()
    noteBuyBook(false, [row()], NOW - 1)
    noteBuyBook(true, [row()], NOW + 8_100)
    expect(live()).toMatchObject({ phase: 'unsure', missingAt: null })
  })

  it('does not settle a buy still on its way: its own answer does', () => {
    claim()
    noteBuyBook(false, [row()], NOW + 300)
    expect(live()).toMatchObject({ phase: 'sending', orderid: null })
  })

  it('follows a placed order by its id: open, filled, rejected with the broker’s reason', () => {
    const buy = claim() as Buy
    settleBuy(buy.id, { phase: 'sent', orderid: 'A2' }, NOW + 90)
    noteBuyBook(false, [row({ order_status: 'open', average_price: 0 } as never)], NOW + 500)
    expect(live().seen).toEqual({ status: 'open', average: null, filled: null, reason: '' })
    const reason = 'Order price is out of range'
    noteBuyBook(
      false,
      [row({ order_status: 'rejected', average_price: 0, rejection_reason: reason } as never)],
      NOW + 900
    )
    expect(live().seen).toMatchObject({ status: 'rejected', reason })
  })

  it('tells its readers only of what is new', () => {
    const buy = claim() as Buy
    settleBuy(buy.id, { phase: 'sent', orderid: 'A2' }, NOW + 90)
    noteBuyBook(false, [row()], NOW + 500)
    const before = buysNow()
    noteBuyBook(false, [row()], NOW + 900)
    noteBuyBook(false, [], NOW + 1_300)
    expect(buysNow()).toBe(before)
  })
})

describe('a reload', () => {
  it('keeps the hold, and one on its way when the page went has lost its answer', () => {
    claim()
    reloadBuysForTests(NOW + 3_000)
    expect(live()).toMatchObject({ phase: 'unsure', noAnswer: true, order: CE })
    expect(claim(NOW + 60_000)).toBeNull()
    expect(claim(NOW + NO_ANSWER_HOLD_MS)).not.toBeNull()
  })

  it('keeps the quiet second after a press', () => {
    const buy = claim() as Buy
    settleBuy(buy.id, { phase: 'sent', orderid: 'A2' }, NOW + 90)
    reloadBuysForTests(NOW + 500)
    expect(claim(NOW + 600)).toBeNull()
  })

  it('brings back nothing from another day, and nothing it cannot read', () => {
    claim()
    reloadBuysForTests(NOW + 9 * 60 * 60_000)
    expect(buysNow().live).toBeNull()
    sessionStorage.setItem('sudarshan-quick-buys-v1', '{"live":{"id":3},"pressedAt":"x"}')
    reloadBuysForTests(NOW)
    expect(buysNow()).toEqual({ live: null, sandbox: null, pressedAt: null, ids: [] })
  })

  it('holds in memory where the tab’s storage is refused', () => {
    const refused = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('refused')
    })
    claim()
    expect(claim(NOW + 5_000)).toBeNull()
    refused.mockRestore()
  })
})

describe('putting the line away', () => {
  it('is for a buy that is settled, never for one that holds', () => {
    const buy = claim() as Buy
    dismissBuy(false, NOW + 100)
    expect(live()).not.toBeNull()
    settleBuy(buy.id, { phase: 'unsure', noAnswer: true, said: null }, NOW + 8_000)
    dismissBuy(false, NOW + 9_000)
    expect(live()).not.toBeNull()
    settleBuy(buy.id, { phase: 'refused', said: 'No margin.' }, NOW + 9_500)
    dismissBuy(false, NOW + 9_600)
    expect(buysNow().live).toBeNull()
  })
})

describe('an order’s own time', () => {
  it('is read as the clock in India, and as nothing in any other shape', () => {
    expect(orderMoment('2026-11-16 10:42:06')).toBe(NOW)
    expect(orderMoment('2026-11-16T10:42:06')).toBe(NOW)
    expect(orderMoment('10:42:06')).toBeNull()
    expect(orderMoment(undefined)).toBeNull()
  })
})

describe('review v0.26.0: what the order book proves, and what it only suggests', () => {
  const noAnswer = () => {
    const buy = claim() as Buy
    settleBuy(buy.id, { phase: 'unsure', noAnswer: true, said: null }, NOW + 8_000)
    return buy
  }

  it('a filled quantity the book does not state is not known, and 0 is 0', () => {
    const buy = claim() as Buy
    settleBuy(buy.id, { phase: 'sent', orderid: 'A2' }, NOW + 90)
    // Upstox's order book as OpenAlgo maps it: no filled quantity at all.
    noteBuyBook(false, [row({ order_status: 'cancelled', average_price: 0 } as never)], NOW + 500)
    expect(live().seen).toMatchObject({ status: 'cancelled', filled: null })
    // The sandbox's states it.
    const stated = row({ order_status: 'cancelled', filled_quantity: 0 } as never)
    noteBuyBook(false, [stated], NOW + 900)
    expect(live().seen).toMatchObject({ status: 'cancelled', filled: 0 })
  })

  it('a market order, or a limit at another price, from another device is not this limit buy', () => {
    noAnswer()
    const market = row({ orderid: 'DESK7', pricetype: 'MARKET', price: 0 } as never)
    const other = row({ orderid: 'DESK8', price: 104 })
    noteBuyBook(false, [market, other], NOW + 8_100)
    expect(live()).toMatchObject({ phase: 'unsure', orderid: null })
  })

  it('a limit order is not this market buy', () => {
    const buy = claim(NOW, { ...CE, kind: 'MARKET', price: null }) as Buy
    settleBuy(buy.id, { phase: 'unsure', noAnswer: true, said: null }, NOW + 8_000)
    noteBuyBook(false, [row()], NOW + 8_100)
    expect(live().phase).toBe('unsure')
    noteBuyBook(false, [row({ pricetype: 'MARKET', price: 0 } as never)], NOW + 8_200)
    expect(live()).toMatchObject({ phase: 'sent', orderid: 'A2', alike: true })
  })

  it('an order of the same kind and price ends the wait, marked as only like it', () => {
    noAnswer()
    noteBuyBook(false, [row()], NOW + 8_100)
    expect(live()).toMatchObject({ phase: 'sent', orderid: 'A2', alike: true })
    // Read again, it is still only like it.
    noteBuyBook(false, [row({ order_status: 'open' } as never)], NOW + 9_000)
    expect(live()).toMatchObject({ alike: true, seen: { status: 'open' } })
  })

  it('an order named by the answer is this buy, and not marked', () => {
    const buy = claim() as Buy
    settleBuy(buy.id, { phase: 'sent', orderid: 'A2' }, NOW + 90)
    noteBuyBook(false, [row()], NOW + 500)
    expect(live().alike).toBeFalsy()
  })

  it('the late answer names the real order, and the one only like it gives way', () => {
    const buy = noAnswer()
    noteBuyBook(false, [row({ orderid: 'DESK7' })], NOW + 8_100)
    expect(live()).toMatchObject({ orderid: 'DESK7', alike: true })
    settleBuy(buy.id, { phase: 'sent', orderid: 'A2' }, NOW + 20_000)
    expect(live()).toMatchObject({ phase: 'sent', orderid: 'A2', alike: false, seen: null })
    // An answer after an order known by its id still changes nothing.
    settleBuy(buy.id, { phase: 'refused', said: 'late' }, NOW + 21_000)
    expect(live().phase).toBe('sent')
  })
})

describe('review v0.26.0: a buy the server took in the other book', () => {
  it('is filed there, in the phase it had', () => {
    const buy = claimBuy(CE, { sandbox: true, now: NOW }) as Buy
    settleBuy(buy.id, { phase: 'sent', orderid: 'L9' }, NOW + 90)
    moveBuy(buy.id, false, NOW + 100)
    expect(buysNow().sandbox).toBeNull()
    expect(live()).toMatchObject({ id: buy.id, sandbox: false, phase: 'sent', orderid: 'L9' })
  })

  it('never pushes out a buy that is held there', () => {
    const held = claim() as Buy
    settleBuy(held.id, { phase: 'unsure', noAnswer: true, said: null }, NOW + 8_000)
    const buy = claimBuy(CE, { sandbox: true, now: NOW + 9_000 }) as Buy
    settleBuy(buy.id, { phase: 'sent', orderid: 'L9' }, NOW + 9_090)
    moveBuy(buy.id, false, NOW + 9_100)
    expect(live().id).toBe(held.id)
    expect(buysNow().sandbox?.id).toBe(buy.id)
  })
})
