/**
 * The F&O breadth on the page (M9.9): the service's own sentence, read once, kept by the push at
 * each minute's close, read again only after the socket was away, and never a reason to stop on:
 * without an answer there is no line.
 */
import { type QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen, waitFor } from '@testing-library/react'
import type { Socket } from 'socket.io-client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ breadth: vi.fn(), state: vi.fn(), runsSince: vi.fn() }))
vi.mock('./api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./api')>()),
  screenerApi: api,
}))

import { createQueryClient } from '@/app/providers'
import { fakeSocket, NOW, screenerState } from '@/test/screener'
import { ScreenerError } from './api'
import { BreadthLine } from './BreadthLine'
import { resetScreenerPushForTests, useScreenerPush } from './push'
import type { Breadth } from './types'

const answer = (minutes: number, n: number): Breadth => {
  const at = NOW + minutes * 60_000
  return {
    at,
    line: `F&O breadth, reading ${minutes}: ${n} of 205 above VWAP`,
    figures: [
      { what: 'above_vwap', label: 'F&O stocks above VWAP', n, of: 205, total: 209, pct: '50.00' },
    ],
  }
}

function Harness({ client, socket }: { client: QueryClient; socket: Socket }) {
  useScreenerPush(client, socket)
  return <BreadthLine enabled />
}

function open() {
  const room = fakeSocket()
  const client = createQueryClient()
  render(
    <QueryClientProvider client={client}>
      <Harness client={client} socket={room.socket as unknown as Socket} />
    </QueryClientProvider>
  )
  return { room, client }
}
async function settle() {
  await act(async () => {
    for (let i = 0; i < 10; i += 1) await Promise.resolve()
  })
}
const line = () => document.querySelector('[data-breadth]')?.textContent ?? null

beforeEach(() => {
  resetScreenerPushForTests()
  for (const fn of Object.values(api)) fn.mockReset()
  api.state.mockResolvedValue(screenerState())
  api.runsSince.mockResolvedValue({ runs: [], more: false })
})
afterEach(() => vi.useRealTimers())

describe('the F&O breadth line', () => {
  it('shows the sentence of the service, and the next minute from its push alone', async () => {
    api.breadth.mockResolvedValue(answer(0, 128))
    const { room } = open()
    expect(await screen.findByText(/reading 0: 128 of 205/)).toBeTruthy()
    act(() => room.fire('sudarshan_screener_breadth', answer(1, 131)))
    await waitFor(() => expect(line()).toContain('reading 1: 131 of 205'))
    act(() => room.fire('sudarshan_screener_breadth', answer(0, 128)))
    await act(() => new Promise((done) => setTimeout(done, 50)))
    expect(line()).toContain('reading 1') // an older minute that came late changes nothing
    expect(api.breadth).toHaveBeenCalledTimes(1)
  })

  it('goes when no screen follows the F&O stocks any more', async () => {
    api.breadth.mockResolvedValue(answer(0, 128))
    const { room } = open()
    await screen.findByText(/reading 0/)
    act(() => room.fire('sudarshan_screener_breadth', { at: null, line: null, figures: [] }))
    await waitFor(() => expect(line()).toBeNull())
  })

  it('is not there when the read fails, and nothing else says so', async () => {
    api.breadth.mockRejectedValue(new ScreenerError('The screener is not answering.', 'refused'))
    open()
    await settle()
    expect(line()).toBeNull()
    expect(document.body.textContent).toBe('')
  })

  it('is read again after the socket was away, not at the first join', async () => {
    api.breadth.mockResolvedValueOnce(answer(0, 128)).mockResolvedValue(answer(9, 90))
    const { room } = open()
    await screen.findByText(/reading 0/)
    act(() => room.emits[0].ack(null, { ok: true }))
    await settle()
    expect(api.breadth).toHaveBeenCalledTimes(1)
    act(() => room.fire('disconnect'))
    act(() => room.fire('connect'))
    act(() => room.emits[1].ack(null, { ok: true }))
    await waitFor(() => expect(line()).toContain('reading 9: 90 of 205'))
    expect(api.breadth).toHaveBeenCalledTimes(2)
  })
})
