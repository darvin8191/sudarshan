/**
 * The words of a sandbox order's toast (v0.25.0): what the event leaves out is left out, never
 * said as 0; a smart order never names the alert's quantity; a refusal keeps its sentence.
 * The toasts themselves, through the socket handler, are in hooks/useSocket.analyzer.test.tsx.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { sandboxOrderToast, sandboxRefusal } from './sandboxToast'

const CALL = 'NIFTY15DEC2625900CE'
const IN_WORDS = 'NIFTY 25,900 CE · 15 Dec'

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-14T11:43:00+05:30') })
})
afterEach(() => vi.useRealTimers())

describe('a placed order', () => {
  it('leaves out a quantity or a trigger the event does not carry', () => {
    expect(
      sandboxOrderToast(
        { symbol: CALL, exchange: 'NFO', action: 'buy', pricetype: 'MARKET' },
        { status: 'success' }
      )
    ).toEqual({ text: `Sandbox: order placed, buy ${IN_WORDS} at market` })
    expect(
      sandboxOrderToast(
        { symbol: CALL, exchange: 'NFO', action: 'SELL', quantity: 0, pricetype: 'SL-M' },
        { status: 'success' }
      )
    ).toEqual({ text: `Sandbox: stop placed, sell ${IN_WORDS}` })
  })

  it("prices a currency contract in its exchange's four decimals", () => {
    expect(
      sandboxOrderToast(
        {
          symbol: 'USDINR26DEC2683.5CE',
          exchange: 'CDS',
          action: 'BUY',
          quantity: '1000',
          pricetype: 'LIMIT',
          price: 0.1225,
        },
        { status: 'success' }
      )
    ).toEqual({ text: 'Sandbox: order placed, buy 1,000 USDINR 83.5 CE · 26 Dec, limit 0.1225' })
  })

  it('names the order by its id, small, only when it names no side or contract', () => {
    expect(sandboxOrderToast({ orderid: 'S1' }, { status: 'success' })).toEqual({
      text: 'Sandbox: order placed',
      detail: 'Order ID S1',
    })
    expect(sandboxOrderToast({ symbol: CALL }, { status: 'success' })).toBeNull()
  })

  it('says a change it cannot describe with the order id under it', () => {
    expect(
      sandboxOrderToast({ api_type: 'modifyorder', orderid: 'S1' }, { status: 'success' })
    ).toEqual({ text: 'Sandbox: order changed', detail: 'Order ID S1' })
    expect(sandboxOrderToast({ api_type: 'cancelorder' }, { status: 'success' })).toEqual({
      text: 'Sandbox: order cancelled',
    })
  })
})

describe('a smart order (a TradingView alert)', () => {
  const alert = { api_type: 'placesmartorder', symbol: CALL, exchange: 'NFO' }

  it('names no quantity when the answer does not say what was sent', () => {
    expect(
      sandboxOrderToast(
        { ...alert, action: 'BUY', quantity: 65, position_size: 130, pricetype: 'MARKET' },
        { status: 'success' }
      )
    ).toEqual({ text: `Sandbox: order placed, buy ${IN_WORDS} at market, for a position of 130` })
    // A size-0 alert is only ever an exit.
    expect(
      sandboxOrderToast(
        { ...alert, action: 'SELL', quantity: 65, position_size: '0', pricetype: 'MARKET' },
        { status: 'success', sent: { action: 'SELL' } }
      )
    ).toEqual({ text: `Sandbox: exit placed, sell ${IN_WORDS} at market` })
  })

  it('names no limit or stop: the sandbox places it at market whatever it asked', () => {
    expect(
      sandboxOrderToast(
        {
          ...alert,
          action: 'SELL',
          quantity: 130,
          position_size: -65,
          pricetype: 'LIMIT',
          price: 90,
        },
        { status: 'success', sent: { action: 'SELL', quantity: 130, closes: false } }
      )
    ).toEqual({ text: `Sandbox: order placed, sell 130 ${IN_WORDS}, for a short position of 65` })
  })
})

describe('a split order', () => {
  const split = {
    api_type: 'splitorder',
    symbol: CALL,
    exchange: 'NFO',
    action: 'BUY',
    quantity: 130,
    pricetype: 'MARKET',
  }
  const answered = (...statuses: string[]) => ({
    status: 'success',
    results: statuses.map((status) => ({ status })),
  })

  it('counts the orders it placed', () => {
    const text = `Sandbox: split order, buy 130 ${IN_WORDS} at market`
    expect(sandboxOrderToast(split, answered('success', 'success'))).toEqual({
      text,
      detail: '2 orders placed',
    })
    expect(sandboxOrderToast(split, answered('success'))).toEqual({
      text,
      detail: '1 order placed',
    })
    expect(sandboxOrderToast(split, answered('error', 'error'))).toEqual({
      text,
      detail: 'No order was placed',
    })
    expect(sandboxOrderToast(split, { status: 'success' })).toEqual({ text })
  })
})

describe('a refusal', () => {
  const order = { api_type: 'placeorder', symbol: CALL, exchange: 'NFO', action: 'BUY' }

  it('adds no contract a sentence already names, in code or in words', () => {
    expect(
      sandboxRefusal(order, { status: 'error', message: `Symbol ${CALL} not found on NFO` })
    ).toEqual({ text: `Symbol ${CALL} not found on NFO` })
    expect(
      sandboxRefusal(order, { status: 'error', message: `${IN_WORDS} stopped trading at 15:30.` })
    ).toEqual({ text: `${IN_WORDS} stopped trading at 15:30.` })
  })

  it('says the contract alone when the sandbox gave no sentence, and nothing with neither', () => {
    expect(sandboxRefusal(order, { status: 'error', message: '' })).toEqual({ text: IN_WORDS })
    expect(sandboxRefusal(order, { status: 'error', message: { code: 1 } })).toEqual({
      text: IN_WORDS,
    })
    expect(sandboxRefusal({ api_type: 'cancelorder' }, { status: 'error' })).toBeNull()
  })
})

describe('a smart order whose answer names no side', () => {
  it('falls back to its order id, never to the alert quantity', () => {
    expect(
      sandboxOrderToast(
        {
          api_type: 'placesmartorder',
          symbol: CALL,
          exchange: 'NFO',
          action: 'BUY',
          quantity: 65,
          position_size: 130,
          pricetype: 'MARKET',
        },
        { status: 'success', orderid: 'S1', sent: { action: 'HOLD', quantity: 130 } }
      )
    ).toEqual({ text: 'Sandbox: order placed', detail: 'Order ID S1' })
  })
})
