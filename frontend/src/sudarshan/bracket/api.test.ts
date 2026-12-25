/** The page's half of the bridge (M5.20): what is sent, once, and the words for every failure. */
import { AxiosError, type AxiosResponse } from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { changeWatch, PAGE_WORDS, readWatches, removeWatch, setWatch, WatchProblem } from './api'
import type { Watch } from './types'

const request = vi.hoisted(() => vi.fn())
vi.mock('@/api/client', () => ({ webClient: { request } }))

const POSITION = { exchange: 'NFO', symbol: 'NIFTY29DEC2625900CE', product: 'NRML' }
const LEVELS = { stop: 90, target: null, trail: null }
const WATCH = { id: 7, version: 3, book: 'live', ...POSITION } as Watch
const refusal = (status: number, data: unknown) =>
  new AxiosError('x', undefined, undefined, undefined, { status, data } as AxiosResponse)

beforeEach(() => {
  request.mockReset() // in braces: vitest would call what a hook returns
})

describe('the server watch from the page', () => {
  it('sends the position, the book and the levels, and never what is held', async () => {
    request.mockResolvedValue({ data: { status: 'success', enabled: true, data: WATCH } })
    await setWatch('live', POSITION, LEVELS)
    await changeWatch(WATCH, LEVELS)
    await removeWatch(WATCH)
    expect(request.mock.calls.map(([{ method, url, data }]) => [method, url, data])).toEqual([
      ['POST', '/sudarshan/bracket/api/watches', { book: 'live', ...POSITION, ...LEVELS }],
      [
        'PATCH',
        '/sudarshan/bracket/api/watches/7',
        { version: 3, book: 'live', ...POSITION, ...LEVELS },
      ],
      ['DELETE', '/sudarshan/bracket/api/watches/7?version=3', undefined],
    ])
  })

  it("shows the server's own sentence and the box it is about", async () => {
    const said = 'The stop is on the wrong side of the price: it would close the position at once.'
    request.mockRejectedValue(
      refusal(422, { status: 'error', error: { code: 'refused', message: said, field: 'stop' } })
    )
    await expect(setWatch('live', POSITION, LEVELS)).rejects.toMatchObject({
      message: said,
      field: 'stop',
    })
  })

  it.each([
    ['no answer to a write', new AxiosError('Network Error'), true, PAGE_WORDS.notConfirmed],
    ['no answer to a read', new AxiosError('Network Error'), false, PAGE_WORDS.unanswered],
    ['a page of HTML after a write', refusal(502, '<html>'), true, PAGE_WORDS.notConfirmed],
    ['a page of HTML after a read', refusal(502, '<html>'), false, PAGE_WORDS.failed],
    ['a refusal without words', refusal(400, 'The CSRF token'), true, PAGE_WORDS.failed],
  ])('never shows a code or an exception: %s', async (_name, error, write, said) => {
    request.mockRejectedValue(error)
    const call = write ? setWatch('live', POSITION, LEVELS) : readWatches()
    const problem = await call.catch((caught: unknown) => caught)
    expect(problem).toBeInstanceOf(WatchProblem)
    expect((problem as WatchProblem).message).toBe(said)
    expect(request).toHaveBeenCalledTimes(1)
  })

  it('says why when the server has it switched off under an open page', async () => {
    const said = 'The server watch is switched off.'
    request.mockResolvedValue({
      data: { status: 'success', enabled: false, data: null, message: said },
    })
    await expect(readWatches()).rejects.toThrow(said)
    await expect(setWatch('live', POSITION, LEVELS)).rejects.toThrow(said)
  })
})
