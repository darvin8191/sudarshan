/**
 * When the books are read again (M6.1 to M6.4): after every order event
 * including the broker's own fills (`order_update`), one read per burst, once
 * more when the broker's book may have trailed its own push or this app's own
 * send (shared by all that come close together), on a Socket.IO reconnect but not the first connect, on coming
 * back after 15 seconds, and every 45 seconds only while a market is open.
 * Nothing while the page is hidden; one read when it is seen again. And a late
 * answer never replaces a newer one, nor does a hung read hold up the next.
 */
import { act, render, renderHook, screen } from '@testing-library/react'
import { useEffect, useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const socket = vi.hoisted(() => {
  const handlers = new Map<string, Set<(...args: unknown[]) => void>>()
  return {
    on(event: string, handler: (...args: unknown[]) => void) {
      handlers.set(event, (handlers.get(event) ?? new Set()).add(handler))
      return this
    },
    off(event: string, handler: (...args: unknown[]) => void) {
      handlers.get(event)?.delete(handler)
      return this
    },
    fire(event: string, ...args: unknown[]) {
      for (const handler of [...(handlers.get(event) ?? [])]) handler(...args)
    },
    listeners: (event: string) => handlers.get(event)?.size ?? 0,
    clear: () => handlers.clear(),
  }
})
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket }),
}))

import { RESYNC_MS } from '@/sudarshan/dashboard/live'
import { notePushedFrame, resetOrderMemoryForTests } from './orderFold'
import {
  BOOK_CHANGED,
  BOOK_EVERY_MS,
  CONFIRM_MS,
  CONFIRM_SLACK_MS,
  holdingsMayChange,
  MAX_WAIT_MS,
  READ_TIMEOUT_MS,
  SETTLE_MS,
  useBookSync,
  useLatestRead,
} from './useBookSync'

async function pass(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

function setVisibility(state: 'visible' | 'hidden') {
  Object.defineProperty(document, 'visibilityState', { value: state, configurable: true })
  document.dispatchEvent(new Event('visibilitychange'))
}

beforeEach(() => {
  vi.useFakeTimers()
  socket.clear()
  resetOrderMemoryForTests()
})

afterEach(() => {
  Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true })
  vi.useRealTimers()
})

describe('useBookSync', () => {
  it("reads after the broker's order update, and once more in case its book trailed the push", async () => {
    const read = vi.fn()
    renderHook(() => useBookSync(read))
    expect(socket.listeners('order_update')).toBe(1)

    act(() => socket.fire('order_update', { orderid: '1', order_status: 'complete' }))
    await pass(SETTLE_MS)
    expect(read).toHaveBeenCalledTimes(1)

    await pass(CONFIRM_MS + CONFIRM_SLACK_MS - SETTLE_MS - 1)
    expect(read).toHaveBeenCalledTimes(1)
    await pass(1)
    expect(read).toHaveBeenCalledTimes(2)
  })

  it('lets fills a few seconds apart confirm each other: one confirm read at the end, not one per fill', async () => {
    const read = vi.fn()
    renderHook(() => useBookSync(read, { resyncMs: null }))
    for (let i = 0; i < 10; i++) {
      act(() => socket.fire('order_update', { orderid: String(i), order_status: 'complete' }))
      await pass(3_000)
    }
    // One read for each fill...
    expect(read).toHaveBeenCalledTimes(10)
    // ...and one more once the broker's books have caught up with the last.
    await pass(CONFIRM_MS + CONFIRM_SLACK_MS)
    expect(read).toHaveBeenCalledTimes(11)
    await pass(60_000)
    expect(read).toHaveBeenCalledTimes(11)
  })

  it.each([
    'order_event',
    'close_position_event',
    'cancel_order_event',
    'modify_order_event',
  ])('reads once more after an own send (%s) whose push never comes: the page is not left on the old book', async (event) => {
    const read = vi.fn()
    renderHook(() => useBookSync(read, { resyncMs: null }))
    act(() => socket.fire(event, {}))
    await pass(SETTLE_MS)
    expect(read).toHaveBeenCalledTimes(1)
    await pass(CONFIRM_MS + CONFIRM_SLACK_MS - SETTLE_MS)
    expect(read).toHaveBeenCalledTimes(2)
    await pass(60_000)
    expect(read).toHaveBeenCalledTimes(2)
  })

  it("lets the broker's push take that read over: an exit and its fill cost no read more than before", async () => {
    const read = vi.fn()
    renderHook(() => useBookSync(read, { resyncMs: null }))
    act(() => socket.fire('close_position_event', {}))
    await pass(200)
    act(() => socket.fire('order_update', { orderid: '1', order_status: 'complete' }))
    await pass(SETTLE_MS)
    expect(read).toHaveBeenCalledTimes(1)
    // The one confirm read waits for the push's own time, not the send's.
    await pass(CONFIRM_MS + CONFIRM_SLACK_MS - SETTLE_MS - 1)
    expect(read).toHaveBeenCalledTimes(1)
    await pass(1)
    expect(read).toHaveBeenCalledTimes(2)
    await pass(60_000)
    expect(read).toHaveBeenCalledTimes(2)
  })

  it('reads after the events the page already listened to', async () => {
    const read = vi.fn()
    renderHook(() => useBookSync(read))
    for (const event of ['order_event', 'analyzer_update', 'close_position_event']) {
      act(() => socket.fire(event, {}))
      await pass(SETTLE_MS)
    }
    expect(read).toHaveBeenCalledTimes(3)
  })

  it('answers a burst with one read, never later than a second after it began', async () => {
    const read = vi.fn()
    renderHook(() => useBookSync(read, { events: ['order_event'] }))

    // Five events 300 ms apart: each restarts the quiet wait, but the burst
    // is answered a second after its first event all the same.
    for (let i = 0; i < 5; i++) {
      act(() => socket.fire('order_event', {}))
      await pass(300)
    }
    expect(read).toHaveBeenCalledTimes(1)
    await pass(MAX_WAIT_MS)
    expect(read).toHaveBeenCalledTimes(2)
  })

  it('reads one at a time: what asks during a read becomes one read after it', async () => {
    let finish: () => void = () => {}
    const read = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          finish = resolve
        })
    )
    const { result } = renderHook(() => useBookSync(read, { events: ['order_event'] }))

    void result.current()
    expect(read).toHaveBeenCalledTimes(1)
    void result.current()
    void result.current()
    expect(read).toHaveBeenCalledTimes(1)

    await act(async () => finish())
    expect(read).toHaveBeenCalledTimes(2)
    await act(async () => finish())
    expect(read).toHaveBeenCalledTimes(2)
  })

  it('reads when the Socket.IO connection comes back, not on its first connect', async () => {
    const read = vi.fn()
    renderHook(() => useBookSync(read))

    // The app has just loaded and read its books: nothing was missed.
    act(() => socket.fire('connect'))
    await pass(0)
    expect(read).not.toHaveBeenCalled()

    act(() => socket.fire('disconnect'))
    act(() => socket.fire('connect'))
    await pass(0)
    expect(read).toHaveBeenCalledTimes(1)
  })

  it('reads nothing while the page is hidden, and once when it is seen again', async () => {
    const read = vi.fn()
    renderHook(() => useBookSync(read, { marketOpen: () => true }))

    act(() => setVisibility('hidden'))
    for (let i = 0; i < 5; i++) {
      act(() => socket.fire('order_update', { orderid: String(i), order_status: 'complete' }))
      act(() => socket.fire('order_event', {}))
      await pass(2_000)
    }
    await pass(RESYNC_MS)
    expect(read).not.toHaveBeenCalled()

    act(() => setVisibility('visible'))
    await pass(0)
    expect(read).toHaveBeenCalledTimes(1)
    await pass(CONFIRM_MS + CONFIRM_SLACK_MS)
    expect(read).toHaveBeenCalledTimes(1)

    // A glance away with nothing missed reads nothing...
    act(() => setVisibility('hidden'))
    await pass(5_000)
    act(() => setVisibility('visible'))
    await pass(0)
    expect(read).toHaveBeenCalledTimes(1)
    // ...and one with a fill missed reads once, however short.
    act(() => setVisibility('hidden'))
    act(() => socket.fire('order_update', { orderid: '7', order_status: 'complete' }))
    await pass(5_000)
    act(() => setVisibility('visible'))
    await pass(0)
    expect(read).toHaveBeenCalledTimes(2)
  })

  it('tells the page when coming back starts a read, and when it ends', async () => {
    let finish: () => void = () => {}
    const read = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          finish = resolve
        })
    )
    const returned = vi.fn()
    renderHook(() => useBookSync(read, { onReturnRead: returned }))

    act(() => setVisibility('hidden'))
    await pass(20_000)
    act(() => setVisibility('visible'))
    expect(returned).toHaveBeenCalledTimes(1)
    let done = false
    void (returned.mock.calls[0][0] as Promise<void>).then(() => {
      done = true
    })
    await pass(0)
    expect(done).toBe(false)
    await act(async () => finish())
    expect(done).toBe(true)
  })

  it('does not answer an analyzer update that only reports a read', async () => {
    const read = vi.fn()
    renderHook(() => useBookSync(read, { resyncMs: null }))
    for (const api_type of ['orderstatus', 'orderbook', 'positionbook', 'holdings', 'funds']) {
      act(() => socket.fire('analyzer_update', { request: { api_type }, response: {} }))
    }
    await pass(MAX_WAIT_MS)
    expect(read).not.toHaveBeenCalled()

    act(() =>
      socket.fire('analyzer_update', {
        request: { api_type: 'placeorder' },
        response: { status: 'success' },
      })
    )
    await pass(MAX_WAIT_MS)
    expect(read).toHaveBeenCalledTimes(1)
  })

  it('ignores analyzer updates that only report a read, and frames the page says cannot change it', async () => {
    const read = vi.fn()
    renderHook(() => useBookSync(read, { accept: holdingsMayChange, resyncMs: null }))

    act(() => socket.fire('analyzer_update', { request: { api_type: 'orderbook' }, response: {} }))
    act(() =>
      socket.fire('order_update', {
        orderid: '1',
        exchange: 'NFO',
        product: 'NRML',
        order_status: 'complete',
        filled_quantity: 65,
      })
    )
    act(() => socket.fire('order_event', {}))
    await pass(CONFIRM_MS + CONFIRM_SLACK_MS + MAX_WAIT_MS)
    expect(read).not.toHaveBeenCalled()

    // An equity delivery fill can change the holdings.
    act(() =>
      socket.fire('order_update', {
        orderid: '2',
        exchange: 'NSE',
        product: 'CNC',
        order_status: 'complete',
        filled_quantity: 10,
      })
    )
    await pass(SETTLE_MS)
    expect(read).toHaveBeenCalledTimes(1)
    // The sandbox engine's own update (a fill, the T+1 settlement) carries no request type.
    act(() => socket.fire('analyzer_update', { request: {}, response: {} }))
    await pass(SETTLE_MS)
    expect(read).toHaveBeenCalledTimes(2)
  })

  it('reads once more when the broker has caught up, when the page opens just after a push', async () => {
    notePushedFrame({ orderid: '9', order_status: 'complete' }, Date.now())
    await pass(1_000)
    const read = vi.fn()
    renderHook(() => useBookSync(read, { resyncMs: null }))
    expect(read).not.toHaveBeenCalled()

    await pass(CONFIRM_MS - 1_000)
    expect(read).toHaveBeenCalledTimes(1)
  })

  it('does not owe that read for a push long gone, or one this page would not answer', async () => {
    notePushedFrame({ orderid: '9', order_status: 'complete', exchange: 'NFO', product: 'NRML' })
    const read = vi.fn()
    renderHook(() => useBookSync(read, { resyncMs: null, accept: holdingsMayChange }))
    await pass(CONFIRM_MS * 2)
    expect(read).not.toHaveBeenCalled()

    await pass(10_000)
    renderHook(() => useBookSync(read, { resyncMs: null }))
    await pass(CONFIRM_MS * 2)
    expect(read).not.toHaveBeenCalled()
  })

  it('does not let a read that never answers hold up the next one', async () => {
    const read = vi.fn(() => new Promise<void>(() => {}))
    const { result } = renderHook(() => useBookSync(read, { resyncMs: null }))

    void result.current()
    void result.current()
    expect(read).toHaveBeenCalledTimes(1)
    await pass(READ_TIMEOUT_MS)
    expect(read).toHaveBeenCalledTimes(2)
  })

  it('reads on coming back after more than 15 seconds, not after a glance away', async () => {
    const read = vi.fn()
    renderHook(() => useBookSync(read, { resyncMs: null }))

    act(() => setVisibility('hidden'))
    await pass(5_000)
    act(() => setVisibility('visible'))
    expect(read).not.toHaveBeenCalled()

    act(() => setVisibility('hidden'))
    await pass(16_000)
    act(() => setVisibility('visible'))
    await pass(0)
    expect(read).toHaveBeenCalledTimes(1)
  })

  it('re-syncs every 45 seconds while a market is open or not known to be shut, never while all are', async () => {
    const read = vi.fn()
    let open: boolean | null = false
    renderHook(() => useBookSync(read, { marketOpen: () => open }))

    await pass(RESYNC_MS * 3)
    expect(read).not.toHaveBeenCalled()

    open = true
    await pass(RESYNC_MS)
    expect(read).toHaveBeenCalledTimes(1)

    open = null
    await pass(RESYNC_MS)
    expect(read).toHaveBeenCalledTimes(2)
  })

  it('stops listening when the page goes', async () => {
    const read = vi.fn()
    const { unmount } = renderHook(() => useBookSync(read))
    unmount()
    expect(socket.listeners('order_update')).toBe(0)
    expect(socket.listeners('connect')).toBe(0)
    act(() => socket.fire('order_update', {}))
    await pass(RESYNC_MS + CONFIRM_MS)
    expect(read).not.toHaveBeenCalled()
  })
})

describe('useLatestRead', () => {
  it('drops an answer a newer read has overtaken', async () => {
    const answers: Array<(value: string) => void> = []
    function Book() {
      const begin = useLatestRead()
      const [shown, setShown] = useState('none')
      const [reads, setReads] = useState(0)
      useEffect(() => {
        if (reads === 0) return
        const isLatest = begin()
        new Promise<string>((resolve) => answers.push(resolve)).then((value) => {
          if (isLatest()) setShown(value)
        })
      }, [reads, begin])
      return (
        <>
          <button type="button" onClick={() => setReads((n) => n + 1)}>
            read
          </button>
          <output>{shown}</output>
        </>
      )
    }
    render(<Book />)
    act(() => screen.getByRole('button').click())
    act(() => screen.getByRole('button').click())

    await act(async () => answers[1]('newer'))
    await act(async () => answers[0]('older, late'))
    expect(screen.getByRole('status')).toHaveTextContent('newer')
  })
})

describe("Upstox's word that a book changed (D27)", () => {
  const book = (name: string) => act(() => socket.fire(BOOK_CHANGED, { book: name }))
  const positions = { books: ['positions'] as const, resyncMs: null }

  it('reads the book it names a moment later and once when its REST has caught up', async () => {
    const read = vi.fn()
    renderHook(() => useBookSync(read, positions))
    book('positions')
    await pass(SETTLE_MS - 1)
    expect(read).toHaveBeenCalledTimes(0)
    await pass(1)
    expect(read).toHaveBeenCalledTimes(1)
    await pass(CONFIRM_MS - SETTLE_MS)
    expect(read).toHaveBeenCalledTimes(2)
    await pass(60_000)
    expect(read).toHaveBeenCalledTimes(2)
  })

  it('answers only for a book the page shows, and only on a page that names one', async () => {
    const named = vi.fn()
    const other = vi.fn()
    renderHook(() => useBookSync(named, positions))
    renderHook(() => useBookSync(other, { resyncMs: null }))
    expect(socket.listeners(BOOK_CHANGED)).toBe(1)
    for (const name of ['holdings', 'gtt', '']) book(name)
    act(() => socket.fire(BOOK_CHANGED))
    act(() => socket.fire(BOOK_CHANGED, { book: 7 }))
    await pass(60_000)
    expect(named).not.toHaveBeenCalled()
    book('positions')
    await pass(60_000)
    expect(named).toHaveBeenCalledTimes(2)
    expect(other).not.toHaveBeenCalled()
  })

  it('never reads more often than once in two seconds, however many words come', async () => {
    const at: number[] = []
    renderHook(() => useBookSync(() => at.push(Date.now()), positions))
    for (let i = 0; i < 100; i++) {
      book('positions')
      await pass(100)
    }
    await pass(10_000)
    const gaps = at.slice(1).map((t, i) => t - at[i])
    expect(Math.min(...gaps)).toBeGreaterThanOrEqual(BOOK_EVERY_MS)
    // 10 s of words: a read each 2 s and the last one after the end of them
    expect(at.length).toBeLessThanOrEqual(7)
    expect(at[at.length - 1]).toBeGreaterThanOrEqual(at[0] - SETTLE_MS + 9_900 + CONFIRM_MS)
  })

  it('costs a fill nothing: the reads its order event makes count, and are made as they were', async () => {
    const reads = async (wordAfter: number | null) => {
      socket.clear()
      const at: number[] = []
      const start = Date.now()
      const { unmount } = renderHook(() =>
        useBookSync(() => at.push(Date.now() - start), positions)
      )
      act(() => socket.fire('order_update', { orderid: '1', order_status: 'complete' }))
      await pass(wordAfter ?? 0)
      if (wordAfter !== null) book('positions')
      await pass(30_000)
      unmount()
      return at
    }
    const alone = await reads(null)
    expect(alone).toEqual([SETTLE_MS, CONFIRM_MS + CONFIRM_SLACK_MS])
    for (const after of [0, 50, SETTLE_MS]) expect(await reads(after)).toEqual(alone)
    // A word that comes after the first read is one read more, and moves none of the event's own.
    expect(await reads(600)).toEqual([alone[0], 600 + SETTLE_MS, alone[1]])
  })

  it('reads once when a hidden page is seen again, and nothing after it is gone', async () => {
    const read = vi.fn()
    const { unmount } = renderHook(() => useBookSync(read, positions))
    setVisibility('hidden')
    book('positions')
    await pass(10_000)
    expect(read).not.toHaveBeenCalled()
    setVisibility('visible')
    await pass(0)
    expect(read).toHaveBeenCalledTimes(1)
    book('positions')
    unmount()
    await pass(10_000)
    expect(read).toHaveBeenCalledTimes(1)
    expect(socket.listeners(BOOK_CHANGED)).toBe(0)
  })
})
