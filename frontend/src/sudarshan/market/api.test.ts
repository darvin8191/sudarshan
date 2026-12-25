/** What the phone does with the server's answer and with none (D24): the last good figures stay. */
import { AxiosError, type AxiosResponse } from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const get = vi.fn()
vi.mock('@/api/client', () => ({ webClient: { get: (...args: unknown[]) => get(...args) } }))

import { type CashFigures, NO_ANSWER, readFlows, readIndexShares } from './api'

const cash = (fii: string, dii = fii): CashFigures => ({
  fii: { day: fii, bought: 10, sold: 30, net: -20 },
  dii: { day: dii, bought: 30, sold: 10, net: 20 },
  days: [],
  month: null,
})
const answered = (data: unknown) => ({ data: { status: 'success', data } })
const ok = (day: string) =>
  answered({ state: 'ok', words: null, awaited: null, figures: cash(day) })
const refused = (status: number, message?: string) =>
  new AxiosError('refused', 'ERR', undefined, undefined, {
    status,
    data: message ? { status: 'error', message } : '<html>',
  } as AxiosResponse)
const SIGN_IN = 'Sign in to Upstox.'

beforeEach(() => {
  window.localStorage.clear()
  get.mockReset()
})

describe('the FII and DII figures on the phone', () => {
  it.each([
    ['nothing answers', new AxiosError('down', 'ERR_NETWORK'), 'unavailable', NO_ANSWER],
    ['the server is starting', refused(502), 'unavailable', NO_ANSWER],
    ['the app login has ended', refused(401, 'Sign in again.'), 'signin', 'Sign in again.'],
    ['it is asked too often', refused(429, 'Too many.'), 'wait', 'Too many.'],
  ])('stay with their day when %s, with words and no code', async (_what, fault, state, words) => {
    get.mockResolvedValueOnce(ok('2026-12-22')).mockRejectedValueOnce(fault)
    await readFlows('cash')
    const answer = await readFlows('cash')
    expect(answer).toEqual({ state, words, awaited: null, figures: cash('2026-12-22') })
    expect(answer.words).not.toMatch(/\d{3}|ERR/)
  })

  it('stand in for a server that holds none after a restart, with its words while a newer day is due', async () => {
    get.mockResolvedValueOnce(ok('2026-12-21'))
    await readFlows('cash')
    const none = { state: 'signin', words: SIGN_IN, awaited: '2026-12-22', figures: null }
    get.mockResolvedValue(answered(none))
    expect(await readFlows('cash')).toEqual({ ...none, figures: cash('2026-12-21') })
  })

  it('need no words when they are of the due session already', async () => {
    get.mockResolvedValueOnce(ok('2026-12-22'))
    await readFlows('cash')
    const none = { state: 'signin', words: SIGN_IN, awaited: '2026-12-22', figures: null }
    get.mockResolvedValue(answered(none))
    expect(await readFlows('cash')).toMatchObject({ state: 'ok', words: null, awaited: null })
    // one side a day behind is not all of the session (on a phone that has no newer one)
    window.localStorage.clear()
    get.mockResolvedValueOnce(
      answered({ ...none, state: 'ok', figures: cash('2026-12-22', '2026-12-21') })
    )
    await readFlows('cash')
    expect(await readFlows('cash')).toMatchObject({ state: 'signin', words: SIGN_IN })
  })

  it('stand side by side: an answer without one side never takes it from the phone', async () => {
    const row = (day: string, fii: number | null, dii: number | null) => ({ day, fii, dii })
    const month = { month: '2026-12', fii: -5, dii: 5, fii_sessions: 9, dii_sessions: 9 }
    const before = { ...cash('2026-12-21'), days: [row('2026-12-21', -20, 20)], month }
    get.mockResolvedValueOnce(
      answered({ state: 'ok', words: null, awaited: null, figures: before })
    )
    await readFlows('cash')
    // after a restart FII's read failed and DII's came
    const half = {
      ...cash('2026-12-22'),
      fii: null,
      days: [row('2026-12-22', null, 20), row('2026-12-21', null, 20)],
      month: { month: '2026-12', fii: null, dii: 25, fii_sessions: 0, dii_sessions: 10 },
    }
    const failed = { state: 'unavailable', words: 'Not sent.', awaited: '2026-12-22' }
    get.mockResolvedValueOnce(answered({ ...failed, figures: half }))
    const wanted = {
      fii: before.fii,
      dii: half.dii,
      days: [row('2026-12-22', null, 20), row('2026-12-21', -20, 20)],
      month: { month: '2026-12', fii: -5, fii_sessions: 9, dii: 25, dii_sessions: 10 },
    }
    expect(await readFlows('cash')).toEqual({ ...failed, figures: wanted })
    get.mockRejectedValueOnce(refused(502)) // and it is what the phone keeps
    expect((await readFlows('cash')).figures).toEqual(wanted)
  })

  it('keep a kind of contract, and a month, that a later answer lacks', async () => {
    const kind = (name: string, day: string) => ({ kind: name, day, now: [], before: null })
    const say = (figures: unknown) =>
      get.mockResolvedValueOnce(answered({ state: 'ok', words: null, awaited: null, figures }))
    say([kind('index_futures', '2026-12-21'), kind('stock_options', '2026-12-21')])
    await readFlows('fo')
    say([kind('index_futures', '2026-12-22')])
    expect((await readFlows('fo')).figures).toEqual([
      kind('index_futures', '2026-12-22'),
      kind('stock_options', '2026-12-21'),
    ])
    say([{ month: '2026-11', fii: 1, dii: 2 }])
    await readFlows('months')
    say([
      { month: '2026-12', fii: 3, dii: 4 },
      { month: '2026-11', fii: null, dii: 2 },
    ])
    expect((await readFlows('months')).figures).toEqual([
      { month: '2026-12', fii: 3, dii: 4 },
      { month: '2026-11', fii: 1, dii: 2 },
    ])
  })

  it('are the newer ones as soon as the server has them, and an odd answer changes nothing', async () => {
    get.mockResolvedValueOnce(ok('2026-12-22')).mockResolvedValueOnce(ok('2026-12-23'))
    await readFlows('cash')
    expect((await readFlows('cash')).figures).toEqual(cash('2026-12-23'))
    get.mockResolvedValueOnce({ data: 'x' })
    expect(await readFlows('cash')).toMatchObject({ words: NO_ANSWER, figures: cash('2026-12-23') })
  })

  it('are read without a phone storage too', async () => {
    window.localStorage.setItem('sudarshan-market-flows', 'not json')
    get.mockRejectedValueOnce(refused(500))
    expect(await readFlows('fo')).toMatchObject({ state: 'unavailable', figures: null })
  })
})

describe("an index's shares", () => {
  it('come as the server typed them, and a failure is a sentence', async () => {
    const list = { name: 'NIFTY', shares: ['HDFCBANK'] }
    get.mockResolvedValueOnce(answered(list))
    expect(await readIndexShares('NIFTY')).toEqual(list)
    get.mockRejectedValueOnce(refused(503, 'The list could not be read.'))
    await expect(readIndexShares('NIFTY')).rejects.toThrow('The list could not be read.')
    get.mockResolvedValueOnce(answered({ shares: [] }))
    await expect(readIndexShares('NIFTY')).rejects.toThrow(NO_ANSWER)
  })
})
