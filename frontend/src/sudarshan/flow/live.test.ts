import type { Socket } from 'socket.io-client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const request = vi.hoisted(() => vi.fn())
vi.mock('@/api/client', () => ({ webClient: { request } }))

import { flowSocket, PUSHES, type Request, serve } from '@/test/flowAnswers'
import {
  HOLD_RETRY_MS,
  Holder,
  holdRoom,
  JOIN_RETRY_MS,
  JOIN_WAIT_MS,
  RENEW_MS,
  screenName,
} from './live'
import { LEASE_MS } from './types'

const settle = () => vi.advanceTimersByTimeAsync(0)
beforeEach(() => {
  vi.useFakeTimers()
  request.mockReset()
})
afterEach(() => {
  expect(vi.getTimerCount(), 'a timer was left running').toBe(0)
  vi.useRealTimers()
})

describe("the owner's room", () => {
  const listen = (line = flowSocket()) => {
    const events = { onUpdate: vi.fn(), onRoom: vi.fn() }
    const stop = holdRoom(line.socket as unknown as Socket, events)
    return { ...line, ...events, stop }
  }

  it('is joined at once, heard, and left when the page closes', async () => {
    const page = listen()
    await settle()
    expect(page.onRoom.mock.calls).toEqual([['joined', false]])
    page.push(PUSHES[0])
    page.push({ id: 'NIFTY' }) // not an update: never taken
    expect(page.onUpdate.mock.calls).toEqual([[PUSHES[0]]])
    page.stop()
    await settle()
    expect(page.asked.map((each) => each.leave)).toEqual([false, true])
    expect(page.listeners()).toBe(0)
  })

  it('is asked for again after the connection was lost, and says that it was away', async () => {
    const page = listen()
    await settle()
    page.drop()
    expect(page.onRoom).toHaveBeenLastCalledWith('out', false)
    page.connect()
    await settle()
    expect(page.onRoom).toHaveBeenLastCalledWith('joined', true)
    page.stop()
    await settle()
  })

  it('is asked for again when it was refused or not answered, a few times', async () => {
    const line = flowSocket()
    line.socket.grants = false
    const page = listen(line)
    await settle()
    page.asked[0].answer(false)
    await settle()
    expect(page.onRoom).toHaveBeenLastCalledWith('out', false)
    await vi.advanceTimersByTimeAsync(JOIN_RETRY_MS[0])
    expect(page.asked).toHaveLength(2)
    await vi.advanceTimersByTimeAsync(JOIN_WAIT_MS + JOIN_RETRY_MS[1]) // no answer at all
    expect(page.asked).toHaveLength(3)
    page.asked[2].answer(true)
    await settle()
    expect(page.onRoom).toHaveBeenLastCalledWith('joined', false)
    line.socket.grants = true
    page.stop()
    await settle()
  })

  it('a page closed and opened again at once ends inside: each request waits for the one before', async () => {
    const line = flowSocket()
    line.socket.grants = false
    const first = listen(line)
    first.stop()
    const second = listen(line)
    await settle()
    expect(line.asked.map((each) => each.leave)).toEqual([false]) // the leave waits for the join
    line.asked[0].answer(true)
    await settle()
    line.asked[1].answer(true)
    await settle()
    line.asked[2].answer(true)
    await settle()
    expect(line.asked.map((each) => each.leave)).toEqual([false, true, false])
    expect(second.onRoom).toHaveBeenLastCalledWith('joined', false)
    line.socket.grants = true
    second.stop()
    await settle()
  })
})

describe('the hold of an instrument', () => {
  const wanted = (asked: Request[]) => asked.map((each) => each.data?.id)
  const made = () => {
    const onAnswer = vi.fn()
    const onProblem = vi.fn()
    return { holder: new Holder('page-0123456789', onAnswer, onProblem), onAnswer, onProblem }
  }

  it('is asked for again well before it ends, and let go once', async () => {
    const asked = serve(request, () => 'watch')
    const { holder, onAnswer } = made()
    holder.hold('NIFTY')
    await settle()
    expect(onAnswer).toHaveBeenCalledTimes(1)
    expect(RENEW_MS).toBeLessThan(LEASE_MS / 2)
    await vi.advanceTimersByTimeAsync(RENEW_MS * 2)
    expect(wanted(asked)).toEqual(['NIFTY', 'NIFTY', 'NIFTY'])
    expect(asked[0].data?.screen).toBe('page-0123456789')
    holder.hold(null)
    holder.hold(null)
    await vi.advanceTimersByTimeAsync(RENEW_MS * 3)
    expect(wanted(asked)).toEqual(['NIFTY', 'NIFTY', 'NIFTY', null])
    expect(onAnswer).toHaveBeenCalledTimes(3)
  })

  it('that was never asked for is not let go', async () => {
    const asked = serve(request, () => 'watch_let_go')
    made().holder.hold(null)
    await settle()
    expect(asked).toEqual([])
  })

  it('moves to another instrument after the answer on its way, never beside it', async () => {
    let answer: (() => void) | undefined
    const waiting = () =>
      new Promise<'watch'>((resolve) => {
        answer = () => resolve('watch')
      })
    const asked = serve(request, waiting)
    const { holder, onAnswer } = made()
    holder.hold('NIFTY')
    holder.hold('BANKNIFTY')
    holder.hold('NSE:SBIN')
    await settle()
    expect(wanted(asked)).toEqual(['NIFTY'])
    answer?.()
    await settle()
    expect(wanted(asked)).toEqual(['NIFTY', 'NSE:SBIN'])
    expect(onAnswer, 'the answer about an instrument the page has left').not.toHaveBeenCalled()
    holder.hold(null)
    answer?.()
    await settle()
    answer?.()
    await settle()
    expect(wanted(asked)).toEqual(['NIFTY', 'NSE:SBIN', null])
  })

  it('that fails says why, and is asked for again soon', async () => {
    let said: 'nothing' | 'watch' = 'nothing'
    const asked = serve(request, () => said)
    const { holder, onProblem } = made()
    holder.hold('NIFTY')
    await settle()
    expect(onProblem.mock.calls[0][0].code).toBe('unanswered')
    said = 'watch'
    await vi.advanceTimersByTimeAsync(HOLD_RETRY_MS)
    expect(asked).toHaveLength(2)
    expect(onProblem).toHaveBeenLastCalledWith(null)
    holder.hold(null)
    await settle()
  })

  it('carries a name the service takes, another for each page', () => {
    expect(screenName()).toMatch(/^[A-Za-z0-9_-]{8,40}$/)
    expect(screenName()).not.toBe(screenName())
  })
})
