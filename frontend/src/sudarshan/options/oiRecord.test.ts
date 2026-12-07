/**
 * The build-up board's reader of the screener's `oi_record` (M9.25, N6.1) through OpenAlgo's
 * screener bridge: each answer the bridge can give, read as what it is. No server is reached.
 */
import axios from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const get = vi.hoisted(() => vi.fn())
vi.mock('@/api/client', () => ({ webClient: { get } }))

import { readOiRecord } from './api'

const RECORD = {
  session: 20261204,
  expected: 20261204,
  rows: [{ symbol: 'ACME29DEC26FUT', exchange: 'NFO', oi: 1_000_000, at: 1_796_120_400_000 }],
  words: 'Open interest at the close of Fri 4 Dec, the session before today.',
}

beforeEach(() => {
  get.mockReset()
})

describe('readOiRecord', () => {
  it('asks the bridge once, with the board’s signal and a time limit', async () => {
    get.mockResolvedValue({ data: { status: 'success', enabled: true, data: RECORD } })
    const stop = new AbortController()
    expect(await readOiRecord(stop.signal)).toEqual({ state: 'ok', record: RECORD })
    expect(get).toHaveBeenCalledTimes(1)
    const [url, config] = get.mock.calls[0]
    expect(url).toBe('/sudarshan/screener/api/oi_record')
    expect(config).toMatchObject({ signal: stop.signal })
    expect(config.timeout).toBeGreaterThan(0)
  })

  it('reads the record and the screener both switched off as not kept', async () => {
    get.mockResolvedValue({
      data: {
        status: 'success',
        enabled: false,
        data: null,
        message: 'The screener is switched off on the server.',
      },
    })
    expect(await readOiRecord()).toEqual({ state: 'off' })
  })

  it('reads a refusal, a lost answer or an unreadable one as a failure, never as figures', async () => {
    get.mockRejectedValueOnce(
      Object.assign(new axios.AxiosError('refused'), { response: { status: 503, data: {} } })
    )
    expect(await readOiRecord()).toEqual({ state: 'failed' })
    get.mockRejectedValueOnce(new Error('network'))
    expect(await readOiRecord()).toEqual({ state: 'failed' })
    get.mockResolvedValueOnce({ data: { status: 'success', enabled: true, data: { rows: 'x' } } })
    expect(await readOiRecord()).toEqual({ state: 'failed' })
  })

  it('lets a cancelled read go as a cancel', async () => {
    get.mockRejectedValueOnce(new axios.CanceledError())
    await expect(readOiRecord()).rejects.toBeInstanceOf(axios.CanceledError)
  })
})
