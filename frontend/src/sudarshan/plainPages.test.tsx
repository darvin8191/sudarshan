/**
 * OpenAlgo's own pages when a read fails (M1.11): each says what happened and what to do next in a
 * trader's words, whatever stands in the server's place, and has the way on that it names. The
 * pages and the request clients are the real ones; only the server is played.
 */
import { QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/components/socket/SocketProvider', () => ({
  SocketProvider: ({ children }: { children: ReactNode }) => children,
  useSocketContext: () => ({ socket: null, playAlertSound: () => {} }),
}))
vi.mock('@/components/layout/AppChrome', () => ({
  AppChrome: ({ children }: { children: ReactNode }) => <main>{children}</main>,
}))

import { webClient } from '@/api/client'
import { createQueryClient } from '@/app/providers'
import AgentIndex from '@/pages/agent/AgentIndex'
import ConnectedDevices from '@/pages/ConnectedDevices'
import StrategyDetail from '@/pages/strategy/Detail'
import StrategyEdit from '@/pages/strategy/Edit'
import StrategyList from '@/pages/strategy/List'
import { answer } from '@/test/axiosAnswer'
import { NOT_ANSWERING, STRATEGY_NOT_READ } from './plainWords'

/** What the phone gets from the web server while OpenAlgo restarts. */
const NGINX =
  '<html>\r\n<head><title>502 Bad Gateway</title></head>\r\n<body><hr><center>nginx/1.24.0</center></body>\r\n</html>'

const served = webClient.defaults.adapter

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>
}

/** The app's own query client: a failed read is asked once more a second later, as on the phone. */
function open(path: string, route: string, page: ReactNode) {
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <Where />
        <Routes>
          <Route path={route} element={page} />
          <Route path="*" element={null} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>
  )
}

const pass = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)))

beforeEach(() => {
  vi.useFakeTimers()
  webClient.defaults.adapter = answer(502, NGINX)
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  webClient.defaults.adapter = served
})

describe('the strategy pages', () => {
  it('says that the list was not read, and reads it again by itself as it says', async () => {
    open('/strategy', '/strategy', <StrategyList />)
    await pass(2_000)
    expect(
      screen.getByText(
        'Your strategies could not be read just now. This page reads them again by itself every half minute.'
      )
    ).toBeInTheDocument()
    expect(document.body).not.toHaveTextContent(/backend|logs|502|<html/i)

    webClient.defaults.adapter = answer(200, { status: 'success', data: [] })
    await pass(30_000)
    expect(screen.getByText('No strategies yet.')).toBeInTheDocument()
    expect(screen.queryByText(/could not be read/)).not.toBeInTheDocument()
  })

  it.each([
    ['its page', '/strategy/12', '/strategy/:strategyId', <StrategyDetail key="page" />],
    ['its form', '/strategy/12/edit', '/strategy/:strategyId/edit', <StrategyEdit key="form" />],
  ])('says that a strategy was not read on %s, and goes back to the list', async (_, path, route, page) => {
    open(path, route, page)
    await pass(2_000)
    expect(screen.getByText(STRATEGY_NOT_READ)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Back to list' }))
    expect(screen.getByTestId('where')).toHaveTextContent(/^\/strategy$/)
  })
})

describe('the Agent, which nobody has set up', () => {
  it('says what it is and that nothing here needs it, with a button for a thumb', async () => {
    open('/agent', '/agent', <AgentIndex />)
    await pass(2_000)
    expect(
      screen.getByText(/^This is OpenAlgo's own chat with an AI model\. SUDARSHAN does not need it/)
    ).toBeInTheDocument()
    expect(document.body).not.toHaveTextContent(/API|database|configuration file|provider/)
    // 48 dp below 48rem: theme.css reads h-11 so (its width at 320 px: e2e/sd-upstream-words).
    expect(screen.getByRole('link', { name: 'Configure the agent' })).toHaveClass('max-md:h-11')
  })
})

describe('Connected devices', () => {
  const CATALOGUE = {
    status: 'success',
    scopes: [],
    device_auth_enabled: true,
    write_enabled: true,
    has_api_key: true,
  }
  const DEVICES = '/devices/api/list'
  const PERMISSIONS = '/devices/api/catalogue'
  let answers: Record<string, () => Response>
  const asked = vi.fn()
  const good = (body: object) => () => new Response(JSON.stringify(body))
  const bad = () => new Response(NGINX, { status: 502 })
  const times = (url: string) => asked.mock.calls.filter(([one]) => one === url).length

  beforeEach(() => {
    vi.useRealTimers()
    asked.mockClear()
    answers = {
      '/.well-known/openalgo-device': good({ device_sign_in: true }),
      [PERMISSIONS]: good(CATALOGUE),
      [DEVICES]: good({ status: 'success', active: [], recent: [] }),
    }
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        asked(url)
        return answers[url]()
      })
    )
  })

  const NOT_READ_DEVICES = 'Your devices could not be read just now. Try again in a moment.'

  it('says that the devices were not read, and Try again reads what failed', async () => {
    answers[PERMISSIONS] = bad
    open('/devices', '/devices', <ConnectedDevices />)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(NOT_READ_DEVICES)
    expect(screen.queryByText('No devices are signed in.')).not.toBeInTheDocument()

    answers[PERMISSIONS] = good(CATALOGUE)
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('No devices are signed in.')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(times(PERMISSIONS)).toBe(2)
  })

  it('reads the list alone again when only the list failed, as often as it fails', async () => {
    answers[DEVICES] = bad
    open('/devices', '/devices', <ConnectedDevices />)
    fireEvent.click(await screen.findByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(times(DEVICES)).toBe(2))
    fireEvent.click(await screen.findByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(times(DEVICES)).toBe(3))
    expect(await screen.findByRole('alert')).toHaveTextContent(NOT_READ_DEVICES)
    expect(times(PERMISSIONS)).toBe(1)
  })

  it("keeps OpenAlgo's own reason, and the words for no connection", async () => {
    answers[DEVICES] = () =>
      new Response(
        JSON.stringify({ status: 'error', reason: 'locked', message: 'Wait 15 minutes.' }),
        { status: 423 }
      )
    open('/devices', '/devices', <ConnectedDevices />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Wait 15 minutes.')

    answers[DEVICES] = () => {
      throw new TypeError('Failed to fetch')
    }
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent('Could not reach OpenAlgo.')
    )
  })
})

it('has the same words for a restart on every page', () => {
  expect(NOT_ANSWERING).toBe(
    'OpenAlgo is not answering just now. It may be starting again: try again in a minute.'
  )
})
