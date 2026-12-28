/**
 * SUDARSHAN M6.9 (v0.29.0): a stop the page could not read, save or remove is said, and what is set is
 * read again. The page shows a stop as set, or as gone, before the server has answered.
 */
import { act, render, renderHook, screen } from '@testing-library/react'
import { AxiosError, AxiosHeaders, type AxiosResponse } from 'axios'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const CALL = 'NIFTY29DEC2625900CE'
const NAME = 'NIFTY 25,900 CE · 29 Dec'
const { api, toasts } = vi.hoisted(() => ({
  api: { getSLStates: vi.fn(), saveSL: vi.fn(), deleteSL: vi.fn() },
  toasts: { success: vi.fn(), warning: vi.fn(), error: vi.fn(), info: vi.fn() },
}))
vi.mock('@/api/scalping', () => ({ scalpingApi: api }))
vi.mock('@/utils/toast', () => ({ showToast: toasts }))
vi.mock('./useOrderEventRefresh', () => ({ useOrderEventRefresh: () => {} }))

import { SetSLDialog } from '@/components/scalping/SetSLDialog'
import { POSITION_NOT_READ, STOPS_NOT_READ } from '@/sudarshan/books/stopWords'
import { type SLState, slKey, useTrailingSL } from './useTrailingSL'

const LEG = { symbol: CALL, exchange: 'NFO', product: 'NRML' as const }
const KEY = slKey(CALL, 'NFO', 'NRML')
const SAVED = {
  ...LEG,
  side: 'BUY',
  entry_price: 100,
  quantity: 65,
  initial_sl: 90,
  current_sl: 90,
}
const STOP: SLState = {
  ...LEG,
  side: 'BUY',
  entry: 100,
  quantity: 65,
  initialSl: 95,
  trailingEnabled: false,
  trailingStep: 0,
  highestPrice: 100,
  lowestPrice: 100,
  currentSl: 95,
  target: 0,
  active: true,
}

const none = { status: 'success', data: [] }
const one = { status: 'success', data: [SAVED] }

/** The app's own refusal, or no answer at all. */
function failed(message?: string): AxiosError {
  const headers = new AxiosHeaders()
  const response =
    message === undefined
      ? undefined
      : ({ data: { status: 'error', message }, status: 500, headers } as AxiosResponse)
  return new AxiosError('failed', undefined, undefined, undefined, response)
}

const said = () => toasts.error.mock.calls.map(([words]) => words)

async function shown(answer: unknown = none) {
  api.getSLStates.mockResolvedValue(answer)
  const hook = renderHook(({ mode }) => useTrailingSL(mode), { initialProps: { mode: 'live' } })
  await act(async () => {})
  return hook
}

beforeEach(() => {
  // NAME leaves the year out, as a contract's words do in the year it expires only.
  vi.useFakeTimers({ toFake: ['Date'], now: Date.UTC(2026, 11, 28, 5) })
  for (const each of [...Object.values(api), ...Object.values(toasts)]) each.mockReset()
})
afterEach(() => {
  vi.useRealTimers()
})

describe('stops that could not be read', () => {
  it.each([
    ['the server says so', () => Promise.reject(failed('Your stops could not be read just now.'))],
    ['nothing answers', () => Promise.reject(failed())],
    ['an answer that is no success', () => Promise.resolve({ status: 'error' })],
  ])('stay as they are on the page and it says so once, when %s', async (_when, answer) => {
    const hook = await shown(one)
    api.getSLStates.mockImplementation(answer)
    for (const mode of ['analyze', 'live']) {
      hook.rerender({ mode })
      await act(async () => {})
    }
    expect(Object.keys(hook.result.current.slMap)).toEqual([KEY])
    expect(said()).toEqual([STOPS_NOT_READ])
  })

  it('are said again when a read worked in between', async () => {
    const hook = await shown(one)
    for (const [at, reads] of [false, true, false].entries()) {
      if (reads) api.getSLStates.mockResolvedValueOnce(one)
      else api.getSLStates.mockRejectedValueOnce(failed())
      hook.rerender({ mode: `${at}` })
      await act(async () => {})
    }
    expect(said()).toEqual([STOPS_NOT_READ, STOPS_NOT_READ])
  })
})

describe('a stop that was not saved', () => {
  it.each([
    [
      'by the server’s word',
      failed('Failed to save SL state'),
      `Your stop on ${NAME} was not saved, so nothing watches it. Set it again.`,
    ],
    [
      'or perhaps',
      failed(),
      `Your stop on ${NAME} may not be saved: no answer came back. Look at its position on this page, and set it again if no stop shows there.`,
    ],
  ])('is said, and the page shows what is set: %s', async (_how, error, words) => {
    const hook = await shown()
    api.saveSL.mockRejectedValue(error)
    await act(async () => hook.result.current.setSL(STOP))
    expect(said()).toEqual([words])
    expect(hook.result.current.slMap).toEqual({})
  })
})

describe('a stop that was not removed', () => {
  it.each([
    [
      'by the server’s word',
      failed('The stop could not be removed just now.'),
      `Your stop on ${NAME} was not removed. It is still set, and closes the position when it is hit. Remove it again.`,
    ],
    [
      'or perhaps',
      failed(),
      `Your stop on ${NAME} may still be set: no answer came back. Look at its position on this page: while a stop shows there, it is set.`,
    ],
  ])('is said, and shows again: %s', async (_how, error, words) => {
    const hook = await shown(one)
    api.deleteSL.mockRejectedValue(error)
    await act(async () => hook.result.current.clearSL(CALL, 'NFO', 'NRML'))
    expect(said()).toEqual([words])
    expect(Object.keys(hook.result.current.slMap)).toEqual([KEY])
  })
})

it('one that was saved, or removed, is not talked about', async () => {
  const hook = await shown()
  api.saveSL.mockResolvedValue({ status: 'success' })
  api.deleteSL.mockResolvedValue({ status: 'success', deleted: true })
  await act(async () => hook.result.current.setSL(STOP))
  expect(Object.keys(hook.result.current.slMap)).toEqual([KEY])
  await act(async () => hook.result.current.clearSL(CALL, 'NFO', 'NRML'))
  expect([said(), hook.result.current.slMap]).toEqual([[], {}])
})

describe('the dialog that sets one', () => {
  const dialog = (quantity: number, notRead: boolean) =>
    render(
      <SetSLDialog
        open
        onOpenChange={() => {}}
        leg={{ ...LEG, optionType: 'CE', strike: 0, lotsize: 0, tickSize: 0 }}
        product="NRML"
        side="BUY"
        entryPrice={100}
        quantity={quantity}
        onSave={() => {}}
        notRead={notRead}
      />
    )

  it('never says that nothing is held when the positions were not read', () => {
    dialog(0, true)
    expect(screen.getByText(POSITION_NOT_READ)).toBeInTheDocument()
    expect(screen.queryByText(/No quantity for this leg/)).toBeNull()
  })

  it.each([
    [0, false, 1],
    [65, true, 0],
  ])('says it when they were, and nothing when it is held (%s, %s)', (quantity, unread, times) => {
    dialog(quantity, unread)
    expect(screen.queryAllByText(/No quantity for this leg/)).toHaveLength(times)
    expect(screen.queryByText(POSITION_NOT_READ)).toBeNull()
  })
})
