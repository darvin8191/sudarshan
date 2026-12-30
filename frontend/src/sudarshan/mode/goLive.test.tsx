/**
 * E50: the switch beside the avatar asks before it goes Live, and names the mode it wants. Run
 * through the real store and the real header controls; every REST answer is made here.
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AccountModeActions } from '@/components/layout/AccountControls'
import { useThemeStore } from '@/stores/themeStore'
import { OPEN_GUARD } from '@/sudarshan/watchlist/openGuard'
import { cleanup, fireEvent, render, screen, waitFor } from '@/test/test-utils'
import { showToast } from '@/utils/toast'
import { GoLiveQuestion } from './GoLiveQuestion'
import { askGoLive } from './goLive'

const sent: Array<{ url: string; body: unknown }> = []
/** The mode the server holds, which another device may have changed. */
let server = true
const answers = (body: unknown) => new Response(JSON.stringify(body), { status: 200 })

beforeEach(() => {
  OPEN_GUARD.ms = 0
  sent.length = 0
  server = true
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url === '/auth/csrf-token') return answers({ csrf_token: 'c' })
      const body = JSON.parse(String(init?.body ?? '{}'))
      sent.push({ url, body })
      server = body.analyze_mode
      return answers({ status: 'success', data: { analyze_mode: server, message: 'x' } })
    })
  )
  for (const kind of ['success', 'error', 'warning'] as const)
    vi.spyOn(showToast, kind).mockImplementation(() => 'id' as never)
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  useThemeStore.setState({ appMode: 'live' })
})

const show = (appMode: 'live' | 'analyzer') => {
  useThemeStore.setState({ appMode, isTogglingMode: false })
  render(
    <>
      <GoLiveQuestion />
      <AccountModeActions />
    </>
  )
}
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))

describe('going Live', () => {
  it('asks first, and "Stay in Analyze" sends nothing and says nothing', async () => {
    show('analyzer')
    press('Switch to Live mode')
    const box = await screen.findByRole('dialog', { name: 'Switch to Live?' })
    expect(box).toHaveTextContent('From then on an order goes to your broker, with real money.')
    expect(sent).toEqual([])
    press('Stay in Analyze')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(sent).toEqual([])
    expect(useThemeStore.getState()).toMatchObject({ appMode: 'analyzer', isTogglingMode: false })
    expect(showToast.error).not.toHaveBeenCalled()
    // The next press asks again.
    press('Switch to Live mode')
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
  })

  it('goes on "Switch to Live", once', async () => {
    show('analyzer')
    press('Switch to Live mode')
    await screen.findByRole('dialog')
    press('Switch to Live')
    await waitFor(() => expect(useThemeStore.getState().appMode).toBe('live'))
    expect(sent).toEqual([{ url: '/auth/analyzer-toggle', body: { analyze_mode: false } }])
    expect(showToast.success).toHaveBeenCalledWith('Switched to Live mode')
  })

  it('takes no tap for its first half second, so a double tap is no yes', async () => {
    OPEN_GUARD.ms = 500
    show('analyzer')
    press('Switch to Live mode')
    await screen.findByRole('dialog')
    press('Switch to Live')
    await Promise.resolve()
    expect(sent).toEqual([])
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('a question that is asked already, or goes with its page, is no yes', async () => {
    const { unmount } = render(<GoLiveQuestion />)
    const first = askGoLive()
    await expect(askGoLive()).resolves.toBe(false)
    unmount()
    await expect(first).resolves.toBe(false)
  })
})

describe('going back to Analyze', () => {
  it('asks nothing and names the mode: a page left behind never turns the app Live', async () => {
    // Another phone has gone back to Analyze already; this page still shows Live.
    show('live')
    server = true
    press('Switch to Analyze mode')
    await waitFor(() => expect(useThemeStore.getState().appMode).toBe('analyzer'))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(sent).toEqual([{ url: '/auth/analyzer-toggle', body: { analyze_mode: true } }])
    expect(server).toBe(true)
  })
})

it('the question is drawn at the root of the app, over every page', () => {
  const app = readFileSync(join(process.cwd(), 'src/App.tsx'), 'utf8')
  const root = app.slice(app.indexOf('<BrowserRouter>'), app.indexOf('<Routes>'))
  expect(root).toContain('<GoLiveQuestion />')
})
