import { AxiosError, AxiosHeaders, type AxiosResponse } from 'axios'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { scalpingApi } from '@/api/scalping'
import { tradingApi } from '@/api/trading'
import { useThemeStore } from '@/stores/themeStore'
import { WAITS } from '@/sudarshan/books/approvalWords'
import { forgetTurnForTests, inThisMode } from '@/sudarshan/books/namedMode'
import {
  exitMark,
  isHeld,
  NO_ANSWER_HOLD_MS,
  resetSentForTests,
  sentMarksNow,
} from '@/sudarshan/books/sent'
import { manualClock } from '@/test/frames'
import type { Position } from '@/types/trading'
import { showToast } from '@/utils/toast'
import {
  ANSWER_MS,
  type Buy,
  type BuyOrder,
  buysNow,
  claimBuy,
  holdOf,
  resetBuysForTests,
} from './buys'
import { isHalf, resetHalvesForTests } from './halves'
import {
  exitHalf,
  exitPosition,
  exitPositions,
  HELD_READ_MS,
  MODE_MS,
  SEND_BY_MS,
  sendBuy,
} from './orders'
import { EXIT_WAITS_FOR_YOU, WAITS_FOR_YOU } from './words'

vi.mock('@/api/trading', async (original) => ({
  ...(await original<typeof import('@/api/trading')>()),
  tradingApi: { placeOrder: vi.fn(), closePosition: vi.fn(), getPositions: vi.fn() },
}))
vi.mock('@/api/scalping', () => ({ scalpingApi: { closeLeg: vi.fn() } }))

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
const position = (over: Partial<Position> = {}): Position => ({
  symbol: CE.symbol,
  exchange: 'NFO',
  product: 'MIS',
  quantity: 130,
  average_price: 100,
  ltp: 102,
  pnl: 260,
  pnlpercent: 2,
  ...over,
})
const idOf = (each: Position) => `${each.exchange}:${each.symbol}:${each.product}`

const place = vi.mocked(tradingApi.placeOrder)
const close = vi.mocked(tradingApi.closePosition)
const closeLeg = vi.mocked(scalpingApi.closeLeg)
/** Every toast of a test, in order. */
let said: () => string[]

/** What the server answers when it is asked for its mode. */
let mode: () => Promise<Response>
const analyze = (on: boolean) => async () =>
  new Response(JSON.stringify({ status: 'success', data: { analyze_mode: on } }), { status: 200 })
const tick = (ms = 0) => vi.advanceTimersByTimeAsync(ms)
const never = () => new Promise<never>(() => {})
/** An answer the test gives when it likes. */
function later<T>() {
  let answer: (value: T) => void = () => {}
  const promise = new Promise<T>((resolve) => {
    answer = resolve
  })
  return { promise, answer }
}
const answered = (status: number, data: unknown) =>
  new AxiosError('x', String(status), undefined, {}, {
    status,
    data,
    headers: {},
    config: { headers: new AxiosHeaders() },
  } as AxiosResponse)

const claim = (order = CE, sandbox = false) => claimBuy(order, { sandbox }) as Buy
const live = () => buysNow().live as Buy

beforeEach(() => {
  manualClock()
  vi.setSystemTime(NOW)
  resetBuysForTests()
  resetSentForTests()
  resetHalvesForTests()
  forgetTurnForTests()
  mode = analyze(false)
  vi.stubGlobal(
    'fetch',
    vi.fn((_url: string, init?: RequestInit) =>
      Promise.race([
        mode(),
        new Promise<never>((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () => reject(new Error('aborted')))
        }),
      ])
    )
  )
  useThemeStore.getState().setAppMode('live')
  for (const each of [place, close, closeLeg]) each.mockReset()
  vi.mocked(tradingApi.getPositions).mockReset()
  const words: string[] = []
  for (const kind of ['success', 'error', 'warning'] as const)
    vi.spyOn(showToast, kind).mockImplementation((text) => {
      words.push(text)
    })
  said = () => words
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe('a buy', () => {
  it('goes once, as the ticket sends it, after the server has said its mode', async () => {
    place.mockResolvedValue({ status: 'success', orderid: 'A2' } as never)
    const sent = sendBuy(claim(), 'k')
    expect(place).not.toHaveBeenCalled()
    await tick()
    expect(await sent).toBe(true)
    expect(place).toHaveBeenCalledTimes(1)
    expect(place).toHaveBeenCalledWith({
      apikey: 'k',
      strategy: 'Quick order',
      exchange: 'NFO',
      symbol: CE.symbol,
      action: 'BUY',
      quantity: 65,
      pricetype: 'LIMIT',
      product: 'MIS',
      price: 102.9,
      // The mode it was decided in: the server refuses it in the other one.
      expected_mode: 'live',
    })
    expect(live()).toMatchObject({ phase: 'sent', orderid: 'A2' })
  })

  it('at market names no price', async () => {
    place.mockResolvedValue({ status: 'success', orderid: 'A2' } as never)
    void sendBuy(claim({ ...CE, kind: 'MARKET', price: null }), 'k')
    await tick()
    expect(place.mock.calls[0][0]).toMatchObject({ pricetype: 'MARKET' })
    expect(place.mock.calls[0][0]).not.toHaveProperty('price')
  })

  it('with no answer says so after a while, holds, and its late answer still settles it', async () => {
    const { promise, answer } = later<unknown>()
    place.mockReturnValue(promise as never)
    const sent = sendBuy(claim(), 'k')
    await tick(ANSWER_MS - 1)
    expect(live().phase).toBe('sending')
    await tick(1)
    expect(live()).toMatchObject({ phase: 'unsure', noAnswer: true })
    expect(holdOf(buysNow(), false, Date.now())).toBe('unsure')
    await tick(60_000)
    expect(place).toHaveBeenCalledTimes(1) // never a second try by itself
    answer({ status: 'success', orderid: 'A2' })
    await tick()
    expect(await sent).toBe(true)
    expect(live()).toMatchObject({ phase: 'sent', orderid: 'A2' })
  })

  it('whose connection dropped may be at the broker: held, and not called failed', async () => {
    place.mockRejectedValue(new AxiosError('Network Error', 'ERR_NETWORK'))
    void sendBuy(claim(), 'k')
    await tick()
    expect(live()).toMatchObject({ phase: 'unsure', noAnswer: true })
    expect(holdOf(buysNow(), false, NOW + NO_ANSWER_HOLD_MS - 1)).toBe('unsure')
    expect(said()).toEqual([
      'No answer came for this order: it may still have reached Upstox. Check Orders before placing it again.',
    ])
    expect(place).toHaveBeenCalledTimes(1)
  })

  it('the app could not confirm is held for the shorter time', async () => {
    place.mockRejectedValue(answered(500, { status: 'error', message: 'Internal' }))
    void sendBuy(claim(), 'k')
    await tick()
    expect(live()).toMatchObject({ phase: 'unsure', noAnswer: false })
  })

  it('refused by the guard says the guard’s own words, without a code, and may be pressed again', async () => {
    place.mockRejectedValue(
      answered(403, { status: 'error', message: 'UDAPI100: The kill switch is on.' })
    )
    const sent = sendBuy(claim(), 'k')
    await tick()
    expect(await sent).toBe(false)
    expect(live()).toMatchObject({ phase: 'refused', said: 'The kill switch is on.' })
    expect(holdOf(buysNow(), false, NOW + 1_000)).toBeNull()
  })

  it('taken without naming an order is not called placed', async () => {
    place.mockResolvedValue({ status: 'success' } as never)
    void sendBuy(claim(), 'k')
    await tick()
    expect(live()).toMatchObject({ phase: 'unsure', noAnswer: false })
  })

  it('kept for the owner’s approval says that nothing went out', async () => {
    place.mockResolvedValue({ status: 'success', mode: 'semi_auto', pending_order_id: 4 } as never)
    void sendBuy(claim(), 'k')
    await tick()
    expect(live().phase).toBe('queued')
    expect(live().said).toBe(WAITS_FOR_YOU)
  })

  it.each([
    ['closes', WAITS.closeAtPrice], // a limit order
    ['not_compared', WAITS.notCompared],
  ])('and what its approval will do, when the server found it: %s', async (found, words) => {
    const answer = { status: 'success', mode: 'semi_auto', pending_order_id: 4, [found]: true }
    place.mockResolvedValue(answer as never)
    void sendBuy(claim(), 'k')
    await tick()
    expect(live()).toMatchObject({ phase: 'queued', said: words })
  })

  it('breaking inside the app is held too, never left without an end', async () => {
    place.mockImplementation(() => {
      throw new Error('boom')
    })
    void sendBuy(claim(), 'k')
    await tick()
    expect(live().phase).not.toBe('sending')
  })
})

describe('the app switched in the moment between the look at its mode and the send', () => {
  it('to Live: the buy is a real one, and that is said at once', async () => {
    useThemeStore.getState().setAppMode('analyzer')
    mode = analyze(true)
    place.mockResolvedValue({ status: 'success', orderid: 'A2' } as never) // Upstox's: no mode
    void sendBuy(claim(CE, true), 'k')
    await tick()
    expect(said()).toEqual([expect.stringMatching(/it is a real order at Upstox/)])
    expect(useThemeStore.getState().appMode).toBe('live')
    // Filed where it is: the screen now shows Live, and the buy is there, not lost with the sandbox.
    expect(buysNow().sandbox).toBeNull()
    expect(live()).toMatchObject({ phase: 'sent', orderid: 'A2', sandbox: false })
  })

  it('refused by the server because it was switched: said in its sentence, and the screen follows', async () => {
    useThemeStore.getState().setAppMode('analyzer')
    mode = analyze(true)
    const switched = {
      status: 'error',
      message: 'The app was switched to Live meanwhile. Nothing was sent.',
      mode_changed: true,
      platform_mode: 'live',
    }
    place.mockImplementation(async () => {
      mode = analyze(false) // switched as the order went
      throw answered(412, switched)
    })
    void sendBuy(claim(CE, true), 'k')
    await tick()
    expect(place.mock.calls[0][0]).toMatchObject({ expected_mode: 'analyze' })
    expect(buysNow().sandbox).toMatchObject({
      phase: 'refused',
      said: 'The app was switched to Live meanwhile. Nothing was sent.',
    })
    expect(useThemeStore.getState().appMode).toBe('live')
  })

  it('an exit refused for the same reason frees its row at once, and the screen follows', async () => {
    close.mockImplementation(async () => {
      mode = analyze(true)
      throw answered(412, {
        status: 'error',
        message: 'The app was switched to Analyze mode meanwhile. Nothing was sent.',
        mode_changed: true,
        platform_mode: 'analyze',
      })
    })
    const outcome = exitPosition(position(), false, () => {})
    await tick()
    expect(await outcome).toBe('refused')
    expect(said()).toEqual(['The app was switched to Analyze mode meanwhile. Nothing was sent.'])
    expect(exitMark(sentMarksNow(), false, idOf(position()))).toBeUndefined()
    await tick()
    expect(useThemeStore.getState().appMode).toBe('analyzer')
  })

  it('to Analyze: it is in the sandbox, and nothing is said when it went where it was meant to', async () => {
    place.mockResolvedValue({ status: 'success', orderid: 'A2', mode: 'analyze' } as never)
    void sendBuy(claim(), 'k')
    await tick()
    expect(said()).toEqual([expect.stringMatching(/in the sandbox, not at Upstox/)])
    expect(useThemeStore.getState().appMode).toBe('analyzer')
    resetBuysForTests()
    mode = analyze(true)
    void sendBuy(claim(CE, true), 'k')
    await tick()
    expect(place).toHaveBeenCalledTimes(2)
    expect(said()).toHaveLength(1)
  })
})

describe('nothing is sent', () => {
  const refused = async (words: RegExp) => {
    await tick(MODE_MS + 1)
    expect(place).not.toHaveBeenCalled()
    expect(live().phase).toBe('refused')
    expect(live().said).toMatch(words)
  }

  it('when the server is in the other mode, and the screen takes the server’s', async () => {
    mode = analyze(true)
    void sendBuy(claim(), 'k')
    await refused(/switched to Analyze mode/)
    expect(useThemeStore.getState().appMode).toBe('analyzer')
  })

  it('from a sandbox screen when the server has gone Live', async () => {
    useThemeStore.getState().setAppMode('analyzer')
    void sendBuy(claim(CE, true), 'k')
    await tick()
    expect(place).not.toHaveBeenCalled()
    expect(buysNow().sandbox).toMatchObject({ phase: 'refused' })
    expect(buysNow().sandbox?.said).toMatch(/switched to Live/)
    expect(useThemeStore.getState().appMode).toBe('live')
    // Its own look turned the screen, so every order button rests as after the server's refusal.
    const next = vi.fn(async () => ({ data: null }))
    await expect(inThisMode(next)).rejects.toThrow(/switched to Live, so nothing was sent/)
    expect(next).not.toHaveBeenCalled()
  })

  it('when the server does not say its mode in time, or says something else', async () => {
    mode = never
    void sendBuy(claim(), 'k')
    await refused(/did not answer/)
    resetBuysForTests()
    mode = async () => new Response('<html>', { status: 200 })
    void sendBuy(claim(), 'k')
    await refused(/did not answer/)
  })

  it('when the phone is offline', async () => {
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
    void sendBuy(claim(), 'k')
    await refused(/offline/)
    expect(fetch).not.toHaveBeenCalled()
  })

  it('when the phone slept between the press and the send', async () => {
    const { promise, answer } = later<Response>()
    mode = () => promise
    void sendBuy(claim(), 'k')
    await tick(200)
    vi.setSystemTime(NOW + SEND_BY_MS + 1) // locked: no timer ran meanwhile
    answer(await analyze(false)())
    await tick()
    expect(place).not.toHaveBeenCalled()
    expect(live().said).toMatch(/went to sleep/)
  })
})

describe('an exit', () => {
  const refresh = vi.fn()
  beforeEach(() => refresh.mockReset())

  it('is the app’s own, held from the press: a second press sends nothing', async () => {
    close.mockResolvedValue({ status: 'success', orderid: 'B1' } as never)
    const [first, second] = [
      exitPosition(position(), false, refresh),
      exitPosition(position(), false, refresh),
    ]
    await tick()
    expect(await first).toBe('sent')
    expect(await second).toBe('refused')
    void exitPosition(position(), false, refresh)
    await tick(500)
    expect(close).toHaveBeenCalledTimes(1)
    expect(close).toHaveBeenCalledWith(CE.symbol, 'NFO', 'MIS', 'live')
    expect(isHeld(exitMark(sentMarksNow(), false, idOf(position())))).toBe(true)
  })

  it('in Live goes when the server does not say its mode: it only ever closes', async () => {
    mode = never
    close.mockResolvedValue({ status: 'success', orderid: 'B1' } as never)
    void exitPosition(position(), false, refresh)
    await tick(5_000)
    expect(close).toHaveBeenCalledTimes(1)
  })

  it('in the sandbox does not go then: the same contract could be held in Live', async () => {
    mode = never
    useThemeStore.getState().setAppMode('analyzer')
    const whole = exitPosition(position(), true, refresh)
    const part = exitHalf(position({ symbol: 'NIFTY17NOV2625900PE' }), 65, true, refresh, 'k')
    await tick(5_000)
    expect(await whole).toBe('refused')
    expect(await part).toBe('refused')
    expect(close).not.toHaveBeenCalled()
    expect(closeLeg).not.toHaveBeenCalled()
    expect(said()[0]).toMatch(/did not answer, so nothing was sent/)
    expect(exitMark(sentMarksNow(), true, idOf(position()))).toBeUndefined()
  })

  it('does not go into the other book, and may be pressed again', async () => {
    mode = analyze(true)
    void exitPosition(position(), false, refresh)
    await tick()
    expect(close).not.toHaveBeenCalled()
    expect(said()[0]).toMatch(/switched to Analyze mode/)
    expect(exitMark(sentMarksNow(), false, idOf(position()))).toBeUndefined()
  })

  it('of several is one for each, and leaves the one already on its way', async () => {
    const put = position({ symbol: 'NIFTY17NOV2625900PE', quantity: 65 })
    close.mockResolvedValue({ status: 'success', orderid: 'B1' } as never)
    void exitPosition(position(), false, refresh)
    await tick()
    const all = exitPositions([position(), put], false, refresh)
    await tick()
    expect(await all).toEqual(['sent'])
    expect(close.mock.calls.map((call) => call[0])).toEqual([CE.symbol, put.symbol])
    expect(fetch).toHaveBeenCalledTimes(2) // one question of the mode for the whole Exit all
  })

  it('of several lets each go by its own answer', async () => {
    const put = position({ symbol: 'NIFTY17NOV2625900PE', quantity: 65 })
    close.mockImplementation((async (symbol: string) => {
      if (symbol === put.symbol) throw answered(400, { status: 'error', message: 'No position.' })
      return { status: 'success', orderid: 'B1' }
    }) as never)
    void exitPositions([position(), put], false, refresh)
    await tick()
    expect(isHeld(exitMark(sentMarksNow(), false, idOf(position())))).toBe(true)
    expect(exitMark(sentMarksNow(), false, idOf(put))).toBeUndefined()
  })
})

describe('an exit of half', () => {
  const refresh = vi.fn()
  beforeEach(() => refresh.mockReset())

  it('closes half in whole lots, on the closing side, held from the press', async () => {
    closeLeg.mockResolvedValue({ status: 'success', orderid: 'B1' })
    const three = position({ quantity: 195 })
    void exitHalf(three, 65, false, refresh, 'k')
    void exitHalf(three, 65, false, refresh, 'k')
    void exitPosition(three, false, refresh)
    await tick()
    expect(closeLeg).toHaveBeenCalledTimes(1)
    expect(closeLeg).toHaveBeenCalledWith({
      symbol: CE.symbol,
      exchange: 'NFO',
      action: 'SELL',
      quantity: 65,
      product: 'MIS',
      strategy: 'Quick order', // named after this screen, as its buys are (E31)
      expected_mode: 'live',
    })
    expect(close).not.toHaveBeenCalled()
    expect(isHalf(false, idOf(three))).toBe(true)
    expect(said()).toEqual(['Exit sent: sell 65 NIFTY 25,900 CE · 17 Nov'])
    // One toast with the server's own word on the order (hooks/useSocket.ts).
    expect(vi.mocked(showToast.success).mock.calls[0][2]).toEqual({ id: 'live-order:B1' })
  })

  it('buys back half of a short position', async () => {
    closeLeg.mockResolvedValue({ status: 'success', orderid: 'B1' })
    void exitHalf(position({ quantity: -130 }), 65, false, refresh, 'k')
    await tick()
    expect(closeLeg.mock.calls[0][0]).toMatchObject({ action: 'BUY', quantity: 65 })
  })

  it('that Semi-Auto refused says the server’s words and holds nothing', async () => {
    const words =
      'Semi-Auto is on: this exit would only wait for your approval in the Action Center, so it was not sent. Use Exit to close the whole position now, or switch to Auto, then press again.'
    closeLeg.mockRejectedValueOnce(
      answered(403, { status: 'error', message: words, nothing_sent: true })
    )
    void exitHalf(position({ quantity: 130 }), 65, false, refresh, 'k')
    await tick()
    expect(said()).toEqual([words])
    expect(exitMark(sentMarksNow(), false, idOf(position()))).toBeUndefined()
    expect(isHalf(false, idOf(position()))).toBe(false)
  })

  it('that the app queued for approval is said as waiting, never as sent, and holds nothing', async () => {
    closeLeg.mockResolvedValue({
      status: 'success',
      mode: 'semi_auto',
      pending_order_id: 7,
    } as never)
    const outcome = exitHalf(position({ quantity: 130 }), 65, false, refresh, 'k')
    await tick()
    expect(await outcome).toBe('refused')
    expect(said()).toEqual([EXIT_WAITS_FOR_YOU])
    expect(showToast.success).not.toHaveBeenCalled()
    expect(exitMark(sentMarksNow(), false, idOf(position()))).toBeUndefined()
    expect(isHalf(false, idOf(position()))).toBe(false)
  })

  it('of one lot, or of a lot size not known, is nothing', async () => {
    expect(await exitHalf(position({ quantity: 65 }), 65, false, refresh, 'k')).toBe('refused')
    expect(await exitHalf(position(), null, false, refresh, 'k')).toBe('refused')
    expect(closeLeg).not.toHaveBeenCalled()
  })

  it('refused says why and lets go; an earlier exit still at work holds the row', async () => {
    closeLeg.mockRejectedValueOnce(answered(400, { status: 'error', message: 'No margin.' }))
    void exitHalf(position(), 65, false, refresh, 'k')
    await tick()
    expect(said()).toEqual(['No margin.'])
    expect(exitMark(sentMarksNow(), false, idOf(position()))).toBeUndefined()
    expect(isHalf(false, idOf(position()))).toBe(false)
    closeLeg.mockRejectedValueOnce(
      answered(409, { status: 'error', message: 'Still working.', why: 'working' })
    )
    void exitHalf(position(), 65, false, refresh, 'k')
    await tick()
    expect(isHeld(exitMark(sentMarksNow(), false, idOf(position())))).toBe(true)
  })

  it('that Upstox’s books say is gone is a refusal, not an exit at work', async () => {
    closeLeg.mockRejectedValue(
      answered(409, { status: 'error', message: 'Nothing is left.', why: 'no_position' })
    )
    void exitHalf(position(), 65, false, refresh, 'k')
    await tick()
    expect(exitMark(sentMarksNow(), false, idOf(position()))).toBeUndefined()
  })

  it('without an answer in 45 s is held, not sent again', async () => {
    closeLeg.mockImplementation(never)
    void exitHalf(position(), 65, false, refresh, 'k')
    await tick(45_000)
    const mark = exitMark(sentMarksNow(), false, idOf(position()))
    expect(mark).toMatchObject({ state: 'unconfirmed', noAnswer: true })
    expect(said()[0]).toMatch(/No answer came for this exit/)
    expect(closeLeg).toHaveBeenCalledTimes(1)
  })

  it('in the sandbox first looks whether that much is still held', async () => {
    const read = vi.mocked(tradingApi.getPositions)
    useThemeStore.getState().setAppMode('analyzer')
    mode = analyze(true)
    closeLeg.mockResolvedValue({ status: 'success', orderid: 'B1' })
    read.mockResolvedValue({ status: 'success', data: [position({ quantity: 0 })] } as never)
    const gone = exitHalf(position(), 65, true, refresh, 'k')
    await tick()
    expect(await gone).toBe('refused')
    expect(closeLeg).not.toHaveBeenCalled()
    expect(said()[0]).toMatch(/This position has changed/)
    expect(exitMark(sentMarksNow(), true, idOf(position()))).toBeUndefined()
    // Still there, or not known: it goes.
    read.mockResolvedValue({ status: 'success', data: [position()] } as never)
    void exitHalf(position(), 65, true, refresh, 'k')
    await tick()
    expect(closeLeg).toHaveBeenCalledTimes(1)
    resetSentForTests()
    read.mockRejectedValue(new Error('no answer'))
    void exitHalf(position(), 65, true, refresh, 'k')
    await tick()
    expect(closeLeg).toHaveBeenCalledTimes(2)
  })

  it.each([
    ['in the sandbox', true],
    ['in Live', false],
  ])('%s never closes all that is left: half of 260 is not sent when 130 are held', async (_where, sandbox) => {
    const read = vi.mocked(tradingApi.getPositions)
    if (sandbox) {
      useThemeStore.getState().setAppMode('analyzer')
      mode = analyze(true)
    }
    closeLeg.mockResolvedValue({ status: 'success', orderid: 'B1' })
    // The row showed 260 and its button "Exit half 130"; the other 130 went from another tab.
    read.mockResolvedValue({ status: 'success', data: [position({ quantity: 130 })] } as never)
    const gone = exitHalf(position({ quantity: 260 }), 65, sandbox, refresh, 'k')
    await tick()
    expect(await gone).toBe('refused')
    expect(closeLeg).not.toHaveBeenCalled()
    expect(said()[0]).toMatch(/This position has changed/)
    expect(exitMark(sentMarksNow(), sandbox, idOf(position()))).toBeUndefined()
  })

  it('goes when more is held than the button named: its figure is then less than half', async () => {
    const read = vi.mocked(tradingApi.getPositions)
    closeLeg.mockResolvedValue({ status: 'success', orderid: 'B1' })
    read.mockResolvedValue({ status: 'success', data: [position({ quantity: 260 })] } as never)
    void exitHalf(position(), 65, false, refresh, 'k')
    await tick()
    expect(closeLeg).toHaveBeenCalledTimes(1)
    expect(closeLeg.mock.calls[0][0]).toMatchObject({ quantity: 65 })
  })

  it('in Live does not wait for a read of the positions that does not come', async () => {
    vi.mocked(tradingApi.getPositions).mockImplementation(never)
    closeLeg.mockResolvedValue({ status: 'success', orderid: 'B1' })
    void exitHalf(position(), 65, false, refresh, 'k')
    await tick(HELD_READ_MS - 100)
    expect(closeLeg).not.toHaveBeenCalled()
    await tick(200)
    expect(closeLeg).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['in Live', false, 'live'],
    ['in the sandbox', true, 'analyze'],
  ])('%s names the mode it was decided in, and so does a whole exit', async (_where, sandbox, named) => {
    if (sandbox) {
      useThemeStore.getState().setAppMode('analyzer')
      mode = analyze(true)
    }
    closeLeg.mockResolvedValue({ status: 'success', orderid: 'B1' })
    close.mockResolvedValue({ status: 'success', orderid: 'B2' } as never)
    void exitHalf(position(), 65, sandbox, refresh, 'k')
    void exitPosition(position({ symbol: 'NIFTY17NOV2625900PE' }), sandbox, refresh)
    await tick()
    expect(closeLeg.mock.calls[0][0]).toMatchObject({ expected_mode: named })
    expect(close).toHaveBeenCalledWith('NIFTY17NOV2625900PE', 'NFO', 'MIS', named)
  })

  it('split by the server counts the parts that went, and none of them is a refusal', async () => {
    closeLeg.mockResolvedValueOnce({
      status: 'success',
      results: [
        { status: 'error', message: 'No margin.' },
        { status: 'error', message: 'No margin.' },
      ],
    } as never)
    void exitHalf(position(), 65, false, refresh, 'k')
    await tick()
    expect(said()).toEqual(['No margin.'])
    expect(exitMark(sentMarksNow(), false, idOf(position()))).toBeUndefined()
  })
})
