/**
 * What a Live order's toasts say (v0.26.0), with no code and no order id: an exit and a placed
 * order in the words the page that sent them uses, under one id with the server's own event; a
 * refused cancel or change with its cause and the next step; Cancel all for a screen that had no
 * words of its own.
 */
import { AxiosError, AxiosHeaders } from 'axios'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  exitAllSentWords,
  exitSentWords,
  liveCancelAll,
  liveCancelAllFailed,
  orderPlacedToast,
  orderToastId,
  refusedToast,
} from './liveToast'
import { NO_ANSWER, NOT_CONFIRMED } from './sendOutcome'

const CALL = 'NIFTY15DEC2625900CE'
const ID = '26121442317723'

function answered(status: number, data: unknown) {
  return new AxiosError('Request failed', 'ERR_BAD_RESPONSE', undefined, undefined, {
    status,
    statusText: '',
    headers: {},
    config: { headers: new AxiosHeaders() },
    data,
  })
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-14T11:43:00+05:30') })
})
afterEach(() => vi.useRealTimers())

describe('an exit of one position', () => {
  it('names what went and the contract in words', () => {
    const position = { symbol: CALL, exchange: 'NFO' }
    expect(exitSentWords({ ...position, sent: { action: 'SELL', quantity: 1950 } })).toBe(
      'Exit sent: sell 1,950 NIFTY 25,900 CE · 15 Dec'
    )
    // What went is not known: the contract alone, never a placeholder's side or 0.
    for (const sent of [null, undefined, { action: 'BUY', quantity: 0 }, { quantity: 65 }])
      expect(exitSentWords({ ...position, sent })).toBe('Exit sent: NIFTY 25,900 CE · 15 Dec')
  })
})

describe('Exit all in Live (v0.30.0)', () => {
  const SENT = 'Exit all sent. Each position shows as closed once its exit has filled.'

  it('says its exits went, never that the positions are closed: nothing has filled yet', () => {
    expect(exitAllSentWords('All Open Positions Squared Off')).toBe(SENT)
    // An event of an older server, or of a broker that says nothing, is the same.
    for (const said of [undefined, null, '', '  ']) expect(exitAllSentWords(said)).toBe(SENT)
  })

  it('keeps what the server could not check, and any other sentence as it came', () => {
    const note = 'Your open orders could not be read, so check Orders for one still working.'
    expect(exitAllSentWords(`All Open Positions Squared Off. ${note}`)).toBe(`${SENT} ${note}`)
    expect(exitAllSentWords('No position was open.')).toBe('No position was open.')
  })
})

describe("the server's word on an order it placed", () => {
  const event = {
    symbol: 'SBIN',
    exchange: 'NSE',
    action: 'SELL',
    orderid: ID,
    price_type: 'MARKET',
    product_type: 'CNC',
    mode: 'live',
  }

  it.each([
    [{ quantity: 10 }, 'Order placed: sell 10 SBIN at market'],
    [
      { quantity: 10, price_type: 'LIMIT', price: 802.1 },
      'Order placed: sell 10 SBIN, limit 802.10',
    ],
    [
      {
        symbol: CALL,
        exchange: 'NFO',
        quantity: 130,
        price_type: 'SL',
        trigger_price: 82.5,
        price: 81.65,
      },
      'Stop placed: sell 130 NIFTY 25,900 CE · 15 Dec if the price falls to 82.50, limit 81.65',
    ],
    // An older server's event: no quantity, never said as 0.
    [{}, 'Order placed: sell SBIN at market'],
    // A smart order: what it sent, and with that unknown no quantity (the request's is the alert's).
    [
      { smart: true, quantity: 50, sent: { action: 'BUY', quantity: 25, closes: false } },
      'Order placed: buy 25 SBIN at market',
    ],
    [
      { smart: true, sent: { action: 'BUY', quantity: 25, closes: true } },
      'Exit sent: buy 25 SBIN',
    ],
    [{ smart: true }, 'Order placed: sell SBIN at market'],
  ])('%j reads "%s"', (over, text) => {
    const said = orderPlacedToast({ ...event, ...over })
    // A sell is not a refusal: never in the error style. The id is shared, and never shown.
    expect(said).toEqual({ text, style: 'success', id: `live-order:${ID}` })
    expect(said?.text).not.toContain(ID)
  })

  it.each([
    [
      { action: '3/3 orders', orderid: 'basket_3', symbol: 'Basket', price_type: 'BASKET' },
      'Basket: 3 orders placed',
      'success',
    ],
    [
      { action: '2/3 orders', orderid: 'basket_2', symbol: 'Basket', price_type: 'BASKET' },
      'Basket: 2 of 3 orders placed. Check Orders for the rest.',
      'warning',
    ],
    [
      { action: 'BUY', orderid: '4/4 orders', symbol: CALL, exchange: 'NFO', price_type: 'MARKET' },
      'Split order, buy NIFTY 25,900 CE · 15 Dec: 4 orders placed',
      'success',
    ],
    [
      { action: 'Straddle', orderid: '0/2 legs', symbol: 'NIFTY', price_type: 'MULTI' },
      'Multi-leg order on NIFTY: 0 of 2 legs placed. Check Orders for the rest.',
      'error',
    ],
  ])('a batch %j says how many went', (over, text, style) => {
    expect(orderPlacedToast({ exchange: 'MULTI', batch_order: true, ...over })).toEqual({
      text,
      style,
    })
  })

  it('says nothing for an event that names no order', () => {
    expect(orderPlacedToast({ orderid: ID })).toBeNull()
    expect(orderToastId('')).toBeUndefined()
  })
})

describe('a cancel or a change that was refused', () => {
  const NEXT =
    'It may have filled or ended already. Your orders are being read again: if this one still works, cancel it again.'

  it("gives Upstox's reason without its code, and the next step", () => {
    const error = answered(400, { status: 'error', message: 'UDAPI100050: Order is complete' })
    expect(refusedToast('cancel', { error })).toEqual({
      text: 'Not cancelled: Order is complete.',
      detail: NEXT,
    })
    expect(
      refusedToast('cancel', { body: { status: 'error', message: 'Order is being modified.' } })
        .text
    ).toBe('Not cancelled: Order is being modified.')
    const change = answered(400, { status: 'error', message: 'Price is out of the day range' })
    expect(refusedToast('modify', { error: change })).toEqual({
      text: 'Not changed: Price is out of the day range.',
      detail:
        'The order stands as it was. Correct the figures and send it again, or check it in Orders: it may have filled or ended already.',
    })
  })

  it('says when Upstox gave no reason, never "Failed to cancel order"', () => {
    const error = answered(400, { status: 'error', message: 'Failed to cancel order' })
    expect(refusedToast('cancel', { error })).toEqual({
      text: 'Not cancelled: it was refused and no reason was given.',
      detail: NEXT,
    })
    expect(
      refusedToast('modify', { body: { status: 'error', message: 'Failed to modify order' } }).text
    ).toBe('Not changed: it was refused and no reason was given.')
  })

  it('says one that never left was not sent, and that the order still stands', () => {
    expect(refusedToast('cancel', { error: new Error('Failed to fetch CSRF token.') })).toEqual({
      text: 'Not cancelled: the cancel could not be sent.',
      detail: 'The order still stands. Check your connection, then cancel it again.',
    })
  })
})

describe('a Live Cancel all, for a screen with no words of its own', () => {
  const LONG = { id: 'sudarshan-cancel-all-result', duration: 12_000 }

  it.each([
    [
      { status: 'success', canceled_orders: ['1', '2'], failed_cancellations: [] },
      '2 orders cancelled.',
      'success',
    ],
    [
      { status: 'success', canceled_orders: [], failed_cancellations: [] },
      'No working orders to cancel.',
      'info',
    ],
    [{ status: 'info', message: 'No open orders' }, 'No working orders to cancel.', 'info'],
  ])('%j says "%s"', (body, text, style) => {
    expect(liveCancelAll(body)).toEqual({
      text,
      style,
      options: { id: 'sudarshan-cancel-all-result' },
    })
  })

  it('says what it left working, and stays long enough to read', () => {
    const left = liveCancelAll({
      status: 'success',
      canceled_orders: ['1'],
      failed_cancellations: [],
      skipped_orders: ['9'],
    })
    expect(left.text).toMatch(/^1 order cancelled\. 1 working order was not included\./)
    expect(left).toMatchObject({ style: 'warning', options: LONG })
    const refused = liveCancelAll({
      status: 'success',
      canceled_orders: ['1'],
      failed_cancellations: ['2'],
    })
    expect(refused).toMatchObject({
      text: '1 order cancelled; 1 could not be cancelled. Check Orders for it.',
      style: 'error',
      options: LONG,
    })
  })

  it('never calls one that may have gone a failure', () => {
    const unsure = {
      status: 'success',
      canceled_orders: [],
      failed_cancellations: ['1'],
      not_confirmed_cancellations: ['1'],
    }
    expect(liveCancelAll(unsure)).toMatchObject({
      text: NOT_CONFIRMED.cancelAll,
      style: 'warning',
      options: LONG,
    })
    const lost = liveCancelAllFailed(new AxiosError('timeout of 45000ms exceeded', 'ECONNABORTED'))
    expect(lost).toEqual({
      text: NO_ANSWER.cancelAll,
      style: 'warning',
      options: { duration: 12_000 }, // a toast of its own: the answer may still come
    })
  })

  it("gives a refusal's own sentence, or says it was not sent", () => {
    const message =
      'Nothing was cancelled: the orders could not be read from the broker. Check Orders and try again.'
    expect(liveCancelAllFailed(answered(424, { status: 'error', message }))).toEqual({
      text: message,
      style: 'error',
      options: LONG,
    })
    expect(liveCancelAllFailed(new Error('CSRF token is required')).text).toBe(
      'No order was cancelled. Check your connection, then try again.'
    )
  })
})
