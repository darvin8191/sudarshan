/**
 * The words of a sandbox order's toast (v0.25.0): what the event leaves out is left out, never
 * said as 0; a smart order never names the alert's quantity; a refusal keeps its sentence.
 * The toasts themselves, through the socket handler, are in hooks/useSocket.analyzer.test.tsx.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fakeScreen } from '@/test/screenWidth'
import {
  CANCEL_ALL_READ_MS,
  CANCEL_ALL_TOAST,
  cancelAllToast,
  cancelAllToastOptions,
  cancelReasons,
  changeSentToast,
  notIncluded,
  placedToast,
  refusalToastId,
  sandboxOrderToast,
  sandboxRefusal,
  sandboxToastId,
} from './sandboxToast'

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
    // alert's own. v0.25.0 review M2: the answer names the order it placed (an answer naming
    // neither that nor what it sent placed nothing; see below).
    expect(
      sandboxOrderToast(
        { ...alert, action: 'BUY', quantity: 65, position_size: 130, pricetype: 'MARKET' },
        { status: 'success', orderid: 'S1' }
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

describe('a smart order the sandbox sent nothing for (v0.25.0 review M2)', () => {
  // A TradingView exit alert from flat, as services/place_smart_order_service.py passes it on.
  const exit = {
    api_type: 'placesmartorder',
    strategy: 'TradingView',
    symbol: CALL,
    exchange: 'NFO',
    action: 'SELL',
    quantity: '65',
    position_size: '0',
    product: 'NRML',
    pricetype: 'MARKET',
  }

  it("says the sandbox's own sentence in the info style, the contract under it, never placed", () => {
    // It read "Sandbox: exit placed for NIFTY 25,900 CE · 15 Dec": the sandbox sent nothing.
    expect(
      sandboxOrderToast(exit, {
        status: 'success',
        message: 'No open position found. Not placing exit order.',
        mode: 'analyze',
      })
    ).toEqual({
      text: 'No open position found. Not placing exit order.',
      detail: IN_WORDS,
      style: 'info',
    })
    // The app's own Exit from flat, and a size already held, say theirs the same way.
    expect(
      sandboxOrderToast(
        { ...exit, strategy: 'UI Exit Position', action: 'BUY', quantity: '0' },
        { status: 'success', message: 'No OpenPosition Found. Not placing Exit order.' }
      )
    ).toEqual({
      text: 'No OpenPosition Found. Not placing Exit order.',
      detail: IN_WORDS,
      style: 'info',
    })
    expect(
      sandboxOrderToast(
        { ...exit, action: 'BUY', position_size: '65' },
        { status: 'success', message: 'Positions Already Matched. No Action needed.' }
      )
    ).toEqual({
      text: 'Positions Already Matched. No Action needed.',
      detail: IN_WORDS,
      style: 'info',
    })
  })

  it('says that nothing was sent when the answer has no sentence either', () => {
    expect(sandboxOrderToast(exit, { status: 'success' })).toEqual({
      text: `Sandbox: nothing was sent for ${IN_WORDS}`,
      style: 'info',
    })
    expect(sandboxOrderToast({ api_type: 'placesmartorder' }, { status: 'success' })).toBeNull()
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
    expect(sandboxOrderToast(split, { status: 'success' })).toEqual({ text })
  })

  it('says no order was placed, in the refusal style, when none went (v0.25.0 review L4)', () => {
    // The server answers success even then (services/split_order_service.py): it showed a green
    // "Sandbox: split order, ..." over "No order was placed".
    const none = `Sandbox: split order not placed, buy 130 ${IN_WORDS} at market`
    expect(sandboxOrderToast(split, answered('error', 'error'))).toEqual({
      text: none,
      detail: 'No order was placed',
      style: 'error',
    })
    expect(
      sandboxOrderToast(split, {
        status: 'success',
        results: [
          { status: 'error', message: 'UDAPI1100: Insufficient funds. Add funds and try again.' },
          { status: 'error', message: 'Insufficient funds. Add funds and try again.' },
        ],
      })
    ).toEqual({
      text: none,
      detail: 'No order was placed: Insufficient funds. Add funds and try again.',
      style: 'error',
    })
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

describe('one toast for a change, a cancel, Cancel all and the app’s Exit (v0.25.0)', () => {
  it("keys the page's own answer and the sandbox's event alike", () => {
    expect(sandboxToastId({ api_type: 'cancelorder', orderid: 'S1', strategy: 'Python' })).toBe(
      'sandbox-cancel:S1'
    )
    expect(sandboxToastId({ api_type: 'modifyorder', orderid: 'S1', symbol: CALL })).toBe(
      'sandbox-change:S1'
    )
    expect(sandboxToastId({ api_type: 'cancelallorder' })).toBe(CANCEL_ALL_TOAST)
    // The app's own Exit as blueprints/orders.py sends it to the sandbox (the product as
    // product_type), and as the page knows it from its row.
    const server = {
      api_type: 'placesmartorder',
      strategy: 'UI Exit Position',
      exchange: 'NFO',
      symbol: CALL,
      action: 'BUY',
      product_type: 'NRML',
      quantity: '0',
      position_size: '0',
    }
    const page = {
      api_type: 'placesmartorder',
      strategy: 'UI Exit Position',
      exchange: 'nfo',
      symbol: CALL,
      product: 'nrml',
    }
    expect(sandboxToastId(server)).toBe(`sandbox-exit:NFO:${CALL}:NRML`)
    expect(sandboxToastId(page)).toBe(sandboxToastId(server))
    // Another product, a TradingView exit, a plain order or a cancel naming no order keeps a
    // toast of its own.
    expect(sandboxToastId({ ...server, product_type: 'MIS' })).not.toBe(sandboxToastId(server))
    expect(sandboxToastId({ ...server, strategy: 'TradingView' })).toBeUndefined()
    expect(sandboxToastId({ api_type: 'placeorder', symbol: CALL, orderid: 'S1' })).toBeUndefined()
    expect(sandboxToastId({ api_type: 'cancelorder' })).toBeUndefined()
    // A change and a cancel of one order are two results, two toasts.
    expect(sandboxToastId({ api_type: 'cancelorder', orderid: 'S1' })).not.toBe(
      sandboxToastId({ api_type: 'modifyorder', orderid: 'S1' })
    )
  })
})

describe('Cancel all’s one toast (v0.25.0)', () => {
  it('counts what it cancelled, in the words the sandbox answers with', () => {
    expect(
      cancelAllToast({
        status: 'success',
        message: '2 orders cancelled.',
        canceled_orders: ['S1', 'S2'],
        failed_cancellations: [],
        mode: 'analyze',
      })
    ).toEqual({ text: '2 orders cancelled.', style: 'success' })
    // The Orders page's own answer for the same result.
    expect(
      cancelAllToast({
        status: 'success',
        message: 'Successfully canceled 1 orders',
        canceled_orders: ['S1'],
        failed_cancellations: [],
      })
    ).toEqual({ text: '1 order cancelled.', style: 'success' })
  })

  it('says there was nothing to cancel in a neutral style, never as a success', () => {
    // The sandbox's answer showed "No open orders to cancel" in the success style.
    expect(
      cancelAllToast({
        status: 'success',
        message: 'No working orders to cancel.',
        canceled_orders: [],
        failed_cancellations: [],
        mode: 'analyze',
      })
    ).toEqual({ text: 'No working orders to cancel.', style: 'info' })
    // The Orders page answers "info" with no lists when none was working.
    expect(cancelAllToast({ status: 'info', message: 'No open orders to cancel' })).toEqual({
      text: 'No working orders to cancel.',
      style: 'info',
    })
  })

  it('says a cancel that could not be done in the refusal style', () => {
    expect(
      cancelAllToast({
        status: 'success',
        canceled_orders: ['S1'],
        failed_cancellations: [{ orderid: 'S2', message: 'This order was already cancelled.' }],
      })
    ).toEqual({
      text: '1 order cancelled; 1 could not be cancelled. Check Orders for it.',
      style: 'error',
    })
    // The Orders page's 400 for the same result carries the same lists.
    expect(
      cancelAllToast({
        status: 'error',
        message: 'Cancel all did not cancel every order. ...',
        canceled_orders: [],
        failed_cancellations: ['S2', 'S3'],
      })
    ).toEqual({
      text: 'No order was cancelled: 2 could not be. Check Orders for them.',
      style: 'error',
    })
  })

  it('says nothing of an answer that counts nothing', () => {
    expect(cancelAllToast({ status: 'error', message: 'Invalid API key' })).toBeNull()
    expect(cancelAllToast({ status: 'success' })).toBeNull()
    expect(cancelAllToast('<html>Bad gateway</html>')).toBeNull()
    expect(cancelAllToast(undefined)).toBeNull()
  })
})

describe("a page's own toast for a change it sent in Live (v0.25.0)", () => {
  it('names the order as it now stands, never its id first', () => {
    // It read "Order modified: A1".
    expect(
      changeSentToast({
        api_type: 'modifyorder',
        orderid: 'A1',
        symbol: CALL,
        exchange: 'NFO',
        action: 'SELL',
        product: 'NRML',
        pricetype: 'SL',
        quantity: 130,
        price: 81.65,
        trigger_price: 82.5,
      })
    ).toEqual({
      text: `Change sent: sell 130 ${IN_WORDS} if the price falls to 82.50, limit 81.65`,
    })
    expect(
      changeSentToast({
        symbol: 'SBIN',
        exchange: 'NSE',
        action: 'BUY',
        quantity: 10,
        pricetype: 'LIMIT',
        price: 790,
      })
    ).toEqual({ text: 'Change sent: buy 10 SBIN, limit 790.00' })
    expect(changeSentToast({ orderid: 'A1' })).toEqual({
      text: 'Change sent',
      detail: 'Order ID A1',
    })
  })
})

/**
 * v0.25.0 (livecancel): Live Cancel all's answer names the working orders Upstox's own Cancel all
 * sent no cancel for (`skipped_orders`, an after-market order say), and with the server's switch
 * on, the reason for each cancel Upstox refused (`refusals`). The toast said "2 orders cancelled."
 * or "No working orders to cancel." while those orders still worked.
 */
describe('Live Cancel all’s toast says what it left working (v0.25.0)', () => {
  const ONE =
    '1 working order was not included. Cancel it on its own in Orders, or wait a moment if it was placed, changed or cancelled just now.'
  const THREE =
    '3 working orders were not included. Cancel them one by one in Orders, or wait a moment for any placed, changed or cancelled just now.'

  it('words one and several as the server words them', () => {
    expect(notIncluded(1)).toBe(ONE)
    expect(notIncluded(3)).toBe(THREE)
  })

  it('says the orders it left after what it cancelled, as a warning', () => {
    expect(
      cancelAllToast({
        status: 'success',
        canceled_orders: ['A1', 'A2'],
        failed_cancellations: [],
        skipped_orders: ['A3'],
      })
    ).toEqual({ text: `2 orders cancelled. ${ONE}`, style: 'warning' })
  })

  it('with only such orders working says none was cancelled, never that none was working', () => {
    expect(
      cancelAllToast({
        status: 'info',
        message: `No order was cancelled. ${THREE}`,
        canceled_orders: [],
        failed_cancellations: [],
        skipped_orders: ['A1', 'A2', 'A3'],
      })
    ).toEqual({ text: `No order was cancelled. ${THREE}`, style: 'warning' })
  })

  it('names the orders Cancel all had no time for, in the server’s own sentence (v0.26.0)', () => {
    const note =
      'Cancel all ran out of time before it reached 2 working orders, so they are still open: BUY 65 NIFTY 25900 CE and SELL 30 BANKNIFTY FUT. Cancel them in Orders, or send Cancel all again.'
    const answer = {
      status: 'success',
      canceled_orders: ['A1'],
      failed_cancellations: [],
      skipped_orders: ['A2', 'A3'],
      note,
    }
    expect(cancelAllToast(answer)).toEqual({ text: `1 order cancelled. ${note}`, style: 'warning' })
    expect(
      cancelAllToast({ ...answer, canceled_orders: [], failed_cancellations: ['A1'] })
    ).toEqual({
      text: `No order was cancelled: 1 could not be. Check Orders for it. ${note}`,
      style: 'error',
    })
  })

  it('gives each refusal’s reason once, without its code, and still counts', () => {
    const answer = {
      status: 'error',
      canceled_orders: ['A1'],
      failed_cancellations: ['A2', 'A3', 'A4'],
      skipped_orders: ['A5'],
      refusals: [
        { orderid: 'A2', message: 'UDAPI000001: Order is being modified. Try again later.' },
        { orderid: 'A3', message: 'Order is being modified. Try again later.' },
        { orderid: 'A4', message: 'Order cancellation is already in progress' },
      ],
    }
    expect(cancelReasons(answer)).toBe(
      'Reasons: Order is being modified. Try again later. Order cancellation is already in progress.'
    )
    expect(cancelAllToast(answer)).toEqual({
      style: 'error',
      text:
        '1 order cancelled; 3 could not be cancelled. Reasons: Order is being modified. Try again ' +
        `later. Order cancellation is already in progress. Check Orders for them. ${ONE}`,
    })
    expect(
      cancelAllToast({
        canceled_orders: [],
        failed_cancellations: ['A2'],
        refusals: [{ orderid: 'A2', message: 'Upstox refused this cancel and gave no reason.' }],
      })
    ).toEqual({
      style: 'error',
      text: 'No order was cancelled: 1 could not be. Reason: Upstox refused this cancel and gave no reason. Check Orders for it.',
    })
  })

  it('says nothing more for an answer without them (the sandbox’s, Live with the switch off)', () => {
    expect(cancelReasons({ failed_cancellations: [{ orderid: 'S2', message: 'Gone.' }] })).toBe('')
    expect(cancelReasons({ refusals: [{ orderid: 'S2' }, 'x', null] })).toBe('')
    expect(cancelReasons(undefined)).toBe('')
  })
})

/**
 * v0.25.0 phone review 2, M1: Cancel all's warning was gone in the toaster's 3 s, and on a phone
 * lay over the Cancel all button it talks about. One set of options for every sender of the one
 * toast: a warning or a refusal stays 12 s and, on a phone, rises from the screen's foot.
 */
describe('Cancel all’s toast options (phone review 2, M1)', () => {
  afterEach(() => vi.restoreAllMocks())

  it('keeps a warning or a refusal 12 s; a success or nothing working as before', () => {
    fakeScreen('wide')
    expect(CANCEL_ALL_READ_MS).toBe(12_000)
    expect(cancelAllToastOptions('warning')).toEqual({ id: CANCEL_ALL_TOAST, duration: 12_000 })
    expect(cancelAllToastOptions('error')).toEqual({ id: CANCEL_ALL_TOAST, duration: 12_000 })
    expect(cancelAllToastOptions('success')).toEqual({ id: CANCEL_ALL_TOAST })
    expect(cancelAllToastOptions('info')).toEqual({ id: CANCEL_ALL_TOAST })
  })

  it('over the wide Order Book, from the foot too: its Cancel All lies in the toaster’s corner', () => {
    fakeScreen('wide')
    const button = document.createElement('button')
    button.setAttribute('data-cancel-all', 'true')
    document.body.append(button)
    try {
      expect(cancelAllToastOptions('warning')).toEqual({
        id: CANCEL_ALL_TOAST,
        duration: 12_000,
        position: 'bottom-center',
      })
      expect(cancelAllToastOptions('success')).toEqual({ id: CANCEL_ALL_TOAST })
    } finally {
      button.remove()
    }
    // Any other wide page, and the /trading dock: the toaster's own corner.
    expect(cancelAllToastOptions('warning')).toEqual({ id: CANCEL_ALL_TOAST, duration: 12_000 })
  })

  it('on a phone, from the screen’s foot, clear of the Cancel all button at its top', () => {
    fakeScreen('phone')
    expect(cancelAllToastOptions('warning')).toEqual({
      id: CANCEL_ALL_TOAST,
      duration: 12_000,
      position: 'bottom-center',
    })
    expect(cancelAllToastOptions('success')).toEqual({ id: CANCEL_ALL_TOAST })
    // A toast of its own (no answer came at all): no shared id, the same time and place.
    expect(cancelAllToastOptions('warning', false)).toEqual({
      duration: 12_000,
      position: 'bottom-center',
    })
  })
})
