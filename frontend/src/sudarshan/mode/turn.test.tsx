/**
 * E53, from the independent review of 30 Dec 2026: a screen that hears of a switch made elsewhere
 * turns when nothing that asks is open on it, and ends in the mode the server is in. Through the
 * real store, the real dialog and the real senders; the server is made here.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const toast = vi.hoisted(() => ({
  success: vi.fn(),
  error: vi.fn(),
  warning: vi.fn(),
  info: vi.fn(),
  dismiss: vi.fn(),
}))
vi.mock('sonner', () => ({ toast, Toaster: () => null }))

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogContent,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { useThemeStore } from '@/stores/themeStore'
import { forgetTurnForTests, heardSwitch, inThisMode, named } from '@/sudarshan/books/namedMode'
import { act, cleanup, fireEvent, render, screen } from '@/test/test-utils'
import { LOOK_MS, SWITCHED, TURNED_HOLD_MS, turnWhenFree } from './turn'

/** The mode the server is in; null: it does not answer. */
let server: 'analyze' | 'live' | null = 'live'
let answers: Array<() => void> = []
let slow = false
const mode = () => useThemeStore.getState().appMode
const answer = (body: unknown) => new Response(JSON.stringify(body), { status: 200 })
const settle = (ms = 0) => act(() => vi.advanceTimersByTimeAsync(ms))
const switched = (to: 'analyze' | 'live') => {
  server = to
  act(() => heardSwitch({ analyze_mode: to === 'analyze' }))
}

beforeEach(() => {
  vi.useFakeTimers()
  for (const each of Object.values(toast)) each.mockClear()
  forgetTurnForTests()
  server = 'analyze'
  answers = []
  slow = false
  useThemeStore.setState({ appMode: 'analyzer', isTogglingMode: false })
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url === '/auth/csrf-token') return answer({ csrf_token: 'c' })
      if (init?.method === 'POST')
        server = JSON.parse(String(init.body)).analyze_mode ? 'analyze' : 'live'
      if (server === null) throw new TypeError('Failed to fetch')
      const said = answer({ status: 'success', data: { analyze_mode: server === 'analyze' } })
      if (slow) await new Promise<void>((go) => answers.push(go))
      return said
    })
  )
})
afterEach(() => {
  cleanup()
  document.body.replaceChildren()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

/** A question, asked in Analyze, that sends what its screen names. */
function Question({ sent }: { sent: (body: unknown) => Promise<{ data: unknown }> }) {
  return (
    <AlertDialog defaultOpen>
      <AlertDialogContent>
        <AlertDialogTitle>Close all positions?</AlertDialogTitle>
        <AlertDialogAction onClick={() => void inThisMode(() => sent(named({}))).catch(() => {})}>
          Close all
        </AlertDialogAction>
      </AlertDialogContent>
    </AlertDialog>
  )
}

describe('a turn under a question', () => {
  it('waits for it, and what is pressed in it is refused by the server as asked in the other mode', async () => {
    const sent = vi.fn(async () => ({
      data: { status: 'error', message: 'Switched.', mode_changed: true, platform_mode: 'live' },
    }))
    render(<Question sent={sent} />)
    switched('live')
    expect(toast.warning).toHaveBeenCalledOnce() // said at once, though the screen waits
    await settle(5_000)
    expect(mode()).toBe('analyzer')
    fireEvent.click(screen.getByRole('button', { name: 'Close all' }))
    await settle()
    expect(sent.mock.calls).toEqual([[{ expected_mode: 'analyze' }]])
    expect(mode()).toBe('live')
    // Its own turn is not made a second time.
    act(() => useThemeStore.getState().setAppMode('analyzer'))
    await settle(5_000)
    expect(mode()).toBe('analyzer')
  })

  it('comes as soon as the question has gone, and not at all once the app is back', async () => {
    const view = render(<Question sent={vi.fn()} />)
    switched('live')
    await settle(LOOK_MS)
    expect(mode()).toBe('analyzer')
    view.unmount()
    await settle(LOOK_MS)
    expect(mode()).toBe('live')

    render(<Question sent={vi.fn()} />)
    switched('analyze')
    switched('live') // back before anybody closed it
    cleanup()
    await settle(5_000)
    expect(mode()).toBe('live')
  })

  it('is not held back by one that is closing, nor by "Switch to Live?"', () => {
    const turn = vi.fn()
    for (const [name, value] of [
      ['data-state', 'closed'],
      ['data-mode-question', ''],
    ]) {
      const box = document.createElement('div')
      box.setAttribute('role', 'dialog')
      box.setAttribute(name, value)
      document.body.append(box)
    }
    turnWhenFree(turn)
    expect(turn).toHaveBeenCalledOnce()
  })

  it('is not held back by one that is in the page but not shown', () => {
    const turn = vi.fn()
    const box = document.createElement('div')
    box.setAttribute('role', 'dialog')
    let shown = true
    box.checkVisibility = () => shown
    document.body.append(box)
    turnWhenFree(turn)
    expect(turn).not.toHaveBeenCalled()
    shown = false
    turnWhenFree(turn)
    expect(turn).toHaveBeenCalledOnce()
  })

  it('waits the same when the page finds out by asking, as when the phone wakes', async () => {
    const view = render(<Question sent={vi.fn()} />)
    server = 'live'
    await act(() => useThemeStore.getState().syncAppMode())
    await settle(1_000)
    expect(mode()).toBe('analyzer')
    view.unmount()
    await settle(LOOK_MS)
    expect(mode()).toBe('live')
  })
})

describe('a turn found out by asking, as the connection comes back or the phone wakes', () => {
  it('is said, and a press on its way goes nowhere (review of 30 Dec 2026, H3)', async () => {
    server = 'live'
    await act(() => useThemeStore.getState().syncAppMode())
    expect(mode()).toBe('live')
    expect(toast.warning).toHaveBeenCalledWith(
      'The app is in Live mode now',
      expect.objectContaining({
        description: 'Switched on another device or in Telegram. Orders go to your broker.',
      })
    )
    const send = vi.fn(async () => ({ data: { status: 'success' } }))
    await expect(inThisMode(send)).rejects.toThrow(SWITCHED.live)
    expect(send).not.toHaveBeenCalled()
    await settle(TURNED_HOLD_MS)
    await inThisMode(send)
    expect(send).toHaveBeenCalledOnce()
  })

  it('as a page loads or a login ends, the way to Live is said, and to Analyze it is not', async () => {
    const opens = () => act(() => useThemeStore.getState().syncAppMode({ opening: true }))
    server = 'live' // the phone was left in practice, and the app went Live on the laptop
    await opens()
    expect(mode()).toBe('live')
    expect(toast.warning).toHaveBeenCalledOnce()
    await opens()
    expect(toast.warning).toHaveBeenCalledOnce()
    server = 'analyze' // a browser that never showed the app holds Live: no switch to tell of
    await opens()
    expect(mode()).toBe('analyzer')
    expect(toast.info).not.toHaveBeenCalled()
  })

  it('its words go as soon as they are no longer true', async () => {
    render(<Question sent={vi.fn()} />)
    switched('live')
    expect(toast.warning).toHaveBeenCalledOnce()
    await act(() => useThemeStore.getState().syncAppMode({ opening: true })) // Live still
    expect(toast.dismiss).not.toHaveBeenCalled()
    switched('analyze') // back before the question was closed: the screen never left Analyze
    const ids = () => [...new Set(toast.warning.mock.calls.map(([, options]) => options.id))]
    expect(ids()).toHaveLength(1)
    expect(toast.dismiss.mock.calls).toEqual([ids()])

    // Under an id of its own: the library takes the old words away only a frame or two later.
    switched('live')
    expect(ids()).toHaveLength(2)
    cleanup()
    await settle(LOOK_MS)
    expect(mode()).toBe('live')
    expect(toast.dismiss).toHaveBeenCalledOnce() // still true
    act(() => useThemeStore.getState().setAppMode('analyzer')) // this page's own switch back
    expect(toast.dismiss).toHaveBeenCalledTimes(2)
  })

  it('takes the answer of an earlier look when the later one gets none', async () => {
    slow = true
    server = 'live'
    const first = useThemeStore.getState().syncAppMode()
    await settle()
    server = null // the network is gone again
    await act(() => useThemeStore.getState().syncAppMode())
    for (const go of answers) go()
    await act(() => first)
    expect(mode()).toBe('live')
  })

  it('goes by the look that was asked last, whichever answers first', async () => {
    slow = true
    const first = useThemeStore.getState().syncAppMode() // the server says Analyze
    await settle()
    server = 'live'
    const second = useThemeStore.getState().syncAppMode()
    await settle()
    for (const go of answers.reverse()) go()
    await act(async () => {
      await Promise.all([first, second])
    })
    expect(mode()).toBe('live')
  })
})

describe('the mode a screen ends in', () => {
  it('is the one heard last, not that of an answer asked for before', async () => {
    slow = true
    const asked = useThemeStore.getState().syncAppMode()
    await settle()
    switched('live')
    expect(mode()).toBe('live')
    for (const go of answers) go()
    await act(() => asked)
    expect(mode()).toBe('live')
  })

  it('is asked for again when another device switched the app during this one’s own switch', async () => {
    useThemeStore.setState({ appMode: 'live' })
    server = 'live'
    slow = true
    const own = useThemeStore.getState().toggleAppMode()
    await settle()
    expect(server).toBe('analyze')
    switched('analyze') // its own switch, told
    switched('live') // the other device's, a moment later
    slow = false
    for (const go of answers) go()
    await act(() => own)
    expect(mode()).toBe('live')
  })

  it('asks nothing more after a switch of its own alone', async () => {
    useThemeStore.setState({ appMode: 'live' })
    server = 'live'
    slow = true
    const own = useThemeStore.getState().toggleAppMode()
    await settle()
    switched('analyze')
    for (const go of answers) go()
    await act(() => own)
    expect(mode()).toBe('analyzer')
    const asked = vi.mocked(fetch).mock.calls.filter(([url]) => url === '/auth/analyzer-mode')
    expect(asked).toHaveLength(0)
  })

  it('stays when the server does not say', async () => {
    server = null
    await act(() => useThemeStore.getState().syncAppMode())
    expect(mode()).toBe('analyzer')
  })
})
