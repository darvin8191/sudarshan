import { beforeEach, describe, expect, it, vi } from 'vitest'

const request = vi.hoisted(() => vi.fn())
vi.mock('@/api/client', () => ({ webClient: { request } }))

import { ANSWERS, type Name, serve } from '@/test/flowAnswers'
import { type FlowError, flowCall, PAGE_WORDS, problemOf, retryable } from './api'
import { ERROR_STATUS, WORDS } from './types'

const failed = async (call: Promise<unknown>): Promise<FlowError> =>
  call.then(
    () => {
      throw new Error('it was answered')
    },
    (error) => error as FlowError
  )
const refusal = (status: number, data: unknown) =>
  Object.assign(new Error('x'), { isAxiosError: true, response: { status, data } })

describe('order flow through the bridge', () => {
  beforeEach(() => {
    request.mockReset()
  })

  it('builds each request from the contract and hands back its data', async () => {
    const asked = serve(request, ({ url }) => (url === '/bars' ? 'bars_after' : 'list_saved'))
    const day = await flowCall('bars', { id: 'NIFTY', after: 100 })
    expect(day.bars).toHaveLength(1)
    const list = await flowCall('instruments_set', { version: 1, items: [] })
    expect(list.version).toBe(2)
    expect(asked.map(({ method, url, params, data }) => [method, url, params ?? data])).toEqual([
      ['GET', '/bars', { id: 'NIFTY', after: 100 }],
      ['PUT', '/instruments', { version: 1, items: [] }],
    ])
  })

  it('switched off is its own word, with the sentence of the service', async () => {
    serve(request, () => 'off')
    const said = await failed(flowCall('instruments_get'))
    expect([said.code, said.message]).toEqual(['off', WORDS.off])
    expect(retryable(said)).toBe(false)
  })

  it.each([
    ['forbidden', 'forbidden', WORDS.forbidden],
    ['unauthorized', 'unauthorized', WORDS.unauthorized],
    ['bad_request', 'bad_request', WORDS.bad_request],
    ['not_followed', 'not_found', WORDS.not_followed],
    ['list_index', 'refused', WORDS.index],
    ['list_full', 'refused', WORDS.full],
    ['list_conflict', 'version_conflict', WORDS.version_conflict],
    ['not_answering', 'unavailable', WORDS.not_answering],
  ] as Array<
    [Name, string, string]
  >)('%s: %s, in the words the bridge sent', async (name, code, words) => {
    serve(request, () => name)
    expect(ANSWERS[name].status).toBe(ERROR_STATUS[code])
    const said = await failed(flowCall('bars', { id: 'NIFTY' }))
    expect([said.code, said.message]).toEqual([code, words])
    expect(retryable(said)).toBe(code === 'unavailable')
  })

  it('no answer is said as such for a read, and never as a failure for the list', async () => {
    serve(request, () => 'nothing')
    expect((await failed(flowCall('instruments_get'))).message).toBe(PAGE_WORDS.unanswered)
    const said = await failed(flowCall('instruments_set', { version: 1, items: [] }))
    expect([said.code, said.message]).toEqual(['not_confirmed', WORDS.not_confirmed])
  })

  it("shows no text of an answer that is not one of the contract's sentences", () => {
    const strange = refusal(500, {
      status: 'error',
      error: { code: 'x', message: 'Traceback: key' },
    })
    expect(problemOf(strange).message).toBe(WORDS.not_answering)
    expect(problemOf(refusal(502, '<html>Bad gateway</html>')).message).toBe(WORDS.not_answering)
    expect(problemOf(refusal(502, '<html>'), 'write').code).toBe('not_confirmed')
    expect(problemOf(refusal(400, 'The CSRF token has expired.')).code).toBe('unauthorized')
    expect(problemOf(new TypeError('x is undefined')).message).toBe(PAGE_WORDS.unsent)
  })
})
