/**
 * The words of a sandbox order's toast (v0.25.0): what the event leaves out is left out, never
 * said as 0; a smart order never names the alert's quantity; a refusal keeps its sentence.
 * The toasts themselves, through the socket handler, are in hooks/useSocket.analyzer.test.tsx.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { placedToast, refusalToastId, sandboxOrderToast, sandboxRefusal } from './sandboxToast'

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

  it('names neither side nor quantity when the answer does not say what was sent', () => {
    // The request's side may be a placeholder (the app's Exit sends "BUY"), its quantity the
    // alert's own.
    expect(
      sandboxOrderToast(
        { ...alert, action: 'BUY', quantity: 65, position_size: 130, pricetype: 'MARKET' },
        { status: 'success' }
      )
    ).toEqual({ text: `Sandbox: order placed for ${IN_WORDS}, for a position of 130` })
    expect(
      sandboxOrderToast(
        { ...alert, action: 'BUY', quantity: '0', position_size: '0', pricetype: 'MARKET' },
        { status: 'success', sent: { action: 'HOLD', quantity: 130 } }
      )
    ).toEqual({ text: `Sandbox: exit placed for ${IN_WORDS}` })
    // A size-0 alert is only ever an exit; a side the answer names is said without a quantity.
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

  it('writes a contract the sentence names as a code in words, and adds none under it', () => {
    expect(
      sandboxRefusal(order, { status: 'error', message: `Symbol ${CALL} not found on NFO` })
    ).toEqual({ text: `Symbol ${IN_WORDS} not found on NFO` })
    expect(
      sandboxRefusal(order, { status: 'error', message: `${IN_WORDS} stopped trading at 15:30.` })
    ).toEqual({ text: `${IN_WORDS} stopped trading at 15:30.` })
  })

  it('never rewrites a longer symbol that ends with this one', () => {
    const sentence = `Margin is blocked by FIN${CALL}.`
    expect(sandboxRefusal(order, { status: 'error', message: sentence })).toEqual({
      text: sentence,
      detail: IN_WORDS,
    })
  })

  it('says the contract alone when the sandbox gave no sentence, and nothing with neither', () => {
    expect(sandboxRefusal(order, { status: 'error', message: '' })).toEqual({ text: IN_WORDS })
    expect(sandboxRefusal(order, { status: 'error', message: { code: 1 } })).toEqual({
      text: IN_WORDS,
    })
    expect(sandboxRefusal({ api_type: 'cancelorder' }, { status: 'error' })).toBeNull()
  })
})

describe('one toast for one refusal (v0.25.0)', () => {
  it("keys the ticket's order and the request the server passes on alike", () => {
    // The ticket's order as it posts it, and the same order as place_order_service hands it to
    // the socket: read by the schema (a whole quantity, a missing price as 0), with no api_type.
    const ticket = {
      exchange: 'NFO',
      symbol: CALL,
      action: 'SELL',
      quantity: 130,
      pricetype: 'MARKET',
      product: 'NRML',
    }
    const server = {
      ...ticket,
      strategy: 'Holdings',
      quantity: 130,
      price: 0.0,
      trigger_price: 0.0,
      disclosed_quantity: 0,
      underlying_ltp: null,
    }
    expect(refusalToastId(ticket)).toBe(`sandbox-refusal:NFO:${CALL}:SELL:130`)
    expect(refusalToastId(server)).toBe(refusalToastId(ticket))
    expect(refusalToastId({ ...server, quantity: '130', action: 'sell', exchange: 'nfo' })).toBe(
      refusalToastId(ticket)
    )
    // Another side, size or contract is another toast.
    for (const other of [{ action: 'BUY' }, { quantity: 65 }, { symbol: 'NIFTY15DEC2625900PE' }]) {
      expect(refusalToastId({ ...ticket, ...other })).not.toBe(refusalToastId(ticket))
    }
  })
})

describe("a page's own toast for an order it placed in Live (v0.25.0)", () => {
  it('names the order in the words the sandbox uses, a stop as a stop, never its id', () => {
    const sell = { symbol: 'SBIN', exchange: 'NSE', action: 'SELL', quantity: 10, product: 'CNC' }
    expect(placedToast({ ...sell, pricetype: 'MARKET' })).toEqual({
      text: 'Order placed: sell 10 SBIN at market',
    })
    expect(
      placedToast({ ...sell, action: 'BUY', quantity: 1, pricetype: 'LIMIT', price: 803 })
    ).toEqual({
      text: 'Order placed: buy 1 SBIN, limit 803.00',
    })
    expect(placedToast({ ...sell, pricetype: 'SL', price: 789, trigger_price: 790 })).toEqual({
      text: 'Stop placed: sell 10 SBIN if the price falls to 790.00, limit 789.00',
    })
    expect(
      placedToast({ ...sell, exchange: 'NFO', symbol: CALL, quantity: 130, pricetype: 'MARKET' })
    ).toEqual({
      text: `Order placed: sell 130 ${IN_WORDS} at market`,
    })
    expect(placedToast({ exchange: 'NSE', action: 'SELL' })).toBeNull()
  })
})
