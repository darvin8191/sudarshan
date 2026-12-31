/**
 * The line every page shows while the tab's connection is down (SIO1, rule 7): order events,
 * fills and alerts arrive on that connection, so while it is down, and while a refused connect
 * waits for its next try, the screens say "Order updates" with the app's own "Reconnecting" and
 * the age, in words and an icon. Nothing while it is up, nothing in the first seconds of a page's
 * first connect or of a drop, and it is in both shells.
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  acquireSharedSocket,
  releaseSharedSocket,
  setRefusalHandlersForTests,
  setSignInNeededForTests,
} from './sharedSocket'
import {
  FIRST_CONNECT_GRACE_MS,
  RECONNECT_GRACE_MS,
  STALE_AFTER_MS,
  UpdatesLine,
} from './UpdatesBanner'

type Handler = () => void

class Emitter {
  private handlers = new Map<string, Set<Handler>>()
  on(event: string, handler: Handler) {
    this.handlers.set(event, (this.handlers.get(event) ?? new Set()).add(handler))
    return this
  }
  off(event: string, handler: Handler) {
    this.handlers.get(event)?.delete(handler)
    return this
  }
  fire(event: string) {
    for (const handler of [...(this.handlers.get(event) ?? [])]) handler()
  }
}

class FakeSocket extends Emitter {
  connected = false
  active = true
  /** Socket.IO's manager, which tells of the server's pings and of everything else it sends. */
  io = new Emitter()
  connect() {
    return this
  }
  disconnect() {
    return this
  }
  up() {
    this.connected = true
    this.fire('connect')
  }
  drop() {
    this.connected = false
    this.fire('disconnect')
  }
}

const line = () => screen.queryByTestId('updates-banner')
const pass = (ms: number) =>
  act(() => {
    vi.advanceTimersByTime(ms)
  })

afterEach(() => {
  setRefusalHandlersForTests(null)
  vi.useRealTimers()
})

describe('the order updates line', () => {
  it('says Reconnecting with the age while the connection is down, and goes once it is back', () => {
    vi.useFakeTimers()
    const socket = new FakeSocket()
    socket.connected = true
    render(<UpdatesLine socket={socket as never} />)
    expect(line()).toBeNull()

    act(() => {
      socket.connected = false
      socket.fire('disconnect')
    })
    pass(12_000) // a refused connect waiting for its next try, say
    expect(line()?.textContent).toContain('Order updates')
    expect(line()?.textContent).toContain('Reconnecting · updated 12s ago')
    expect(line()?.querySelector('svg')).not.toBeNull() // an icon beside the words

    act(() => {
      socket.connected = true
      socket.fire('connect')
    })
    expect(line()).toBeNull()
  })

  it('takes the attention colour when the connection has been down a while', () => {
    vi.useFakeTimers()
    const socket = new FakeSocket()
    socket.connected = true
    render(<UpdatesLine socket={socket as never} />)
    act(() => {
      socket.connected = false
      socket.fire('disconnect')
    })
    pass(RECONNECT_GRACE_MS + 1_000)
    expect(line()?.innerHTML).not.toContain('warning-text')
    act(() => {
      vi.advanceTimersByTime(STALE_AFTER_MS + 1_000)
    })
    expect(line()?.innerHTML).toContain('warning-text')
  })

  it('gives a first connect a few seconds before it says Connecting', () => {
    vi.useFakeTimers()
    const socket = new FakeSocket() // never up yet
    render(<UpdatesLine socket={socket as never} />)
    expect(line()).toBeNull()
    act(() => {
      vi.advanceTimersByTime(FIRST_CONNECT_GRACE_MS + 1_000)
    })
    expect(line()?.textContent).toContain('Connecting')
    expect(line()?.textContent).not.toContain('Reconnecting')
  })

  // E79: it came for the second a phone needs to be back, and moved the page down and up again.
  it('says nothing of a drop that is over in a moment', () => {
    vi.useFakeTimers()
    const socket = new FakeSocket()
    socket.connected = true
    render(<UpdatesLine socket={socket as never} />)
    for (let wake = 0; wake < 3; wake += 1) {
      act(() => socket.drop())
      expect(line()).toBeNull()
      for (let waited = 0; waited < RECONNECT_GRACE_MS - 1_000; waited += 100) {
        pass(100)
        expect(line()).toBeNull()
      }
      act(() => socket.up())
      pass(60_000)
      expect(line()).toBeNull()
    }

    act(() => socket.drop())
    pass(RECONNECT_GRACE_MS + 1_000) // each drop has the seconds of its own
    expect(line()?.textContent).toContain('Reconnecting')
  })

  it("gives the age of the server's last word, not of the moment a phone that slept woke", () => {
    vi.useFakeTimers()
    const socket = new FakeSocket()
    const shared = acquireSharedSocket(() => socket as never)
    render(<UpdatesLine socket={shared} />)
    act(() => socket.up())
    pass(25_000)
    act(() => socket.io.fire('ping'))
    pass(240_000) // asleep: nothing is heard, and nothing says so
    act(() => socket.drop()) // awake, with no signal yet
    pass(RECONNECT_GRACE_MS + 1_000)
    expect(line()?.textContent).toContain('Reconnecting · updated 4m ago')
    expect(line()?.innerHTML).toContain('warning-text')

    act(() => {
      socket.up()
      socket.io.fire('packet')
    })
    expect(line()).toBeNull()
    releaseSharedSocket(shared)
  })

  it('goes on saying it on a page opened during the drop, at once and with the same age', () => {
    vi.useFakeTimers()
    const socket = new FakeSocket()
    const shared = acquireSharedSocket(() => socket as never)
    const first = render(<UpdatesLine socket={shared} />)
    act(() => socket.up())
    act(() => socket.drop())
    pass(10_000)
    first.unmount() // to the chart, which has the other shell
    render(<UpdatesLine socket={shared} />)
    expect(line()?.textContent).toContain('Reconnecting · updated 10s ago')
    releaseSharedSocket(shared)
  })

  it('asks the owner to sign in again when the tab may not go there by itself, with a button that does', () => {
    const toLogin = vi.fn()
    setRefusalHandlersForTests({ toLogin })
    const socket = new FakeSocket() // refused, so down
    render(<UpdatesLine socket={socket as never} />)
    expect(line()).toBeNull()

    act(() => {
      setSignInNeededForTests(true) // the session has ended and the tab went to log in a moment ago
    })
    expect(line()?.textContent).toContain('Order updates · Sign in again to get them')
    expect(line()?.querySelector('svg')).not.toBeNull() // an icon beside the words
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(toLogin).toHaveBeenCalledTimes(1)

    act(() => {
      socket.connected = true
      socket.fire('connect')
    })
    expect(line()).toBeNull()
  })

  it('shows nothing where there is no connection to watch', () => {
    render(<UpdatesLine socket={null} />)
    expect(line()).toBeNull()
  })

  it('is in both shells, beside the Analyze and kill switch banners', () => {
    const shells = join(process.cwd(), 'src', 'components', 'layout')
    for (const shell of ['Layout.tsx', 'FullWidthLayout.tsx']) {
      expect(readFileSync(join(shells, shell), 'utf8')).toContain('<UpdatesBanner />')
    }
  })

  it('has no dark styles', () => {
    const source = readFileSync(
      join(process.cwd(), 'src', 'sudarshan', 'books', 'UpdatesBanner.tsx'),
      'utf8'
    )
    expect(source).not.toMatch(/\bdark:/)
  })
})
