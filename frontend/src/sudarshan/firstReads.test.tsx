/**
 * OpenAlgo's own pages when their first read fails (M1.11): each says what it could not read, and
 * none of them draws the failure as an empty answer ("No strategies yet", "currently disabled", a
 * count of 0). Try again reads it, and once it came the page is itself, empty or not. The pages and
 * the request clients are the real ones; the server is played, first as the web server in front of
 * an OpenAlgo that restarts, then as an OpenAlgo with nothing in it (`test/emptyAnswers.json`).
 */
import { QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { InternalAxiosRequestConfig } from 'axios'
import type { ComponentType, ReactNode } from 'react'
import { MemoryRouter } from 'react-router'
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
import { answer } from '@/test/axiosAnswer'
import EMPTY from '@/test/emptyAnswers.json'

const NGINX = '<html><head><title>502 Bad Gateway</title></head><body>nginx/1.24.0</body></html>'
const served = webClient.defaults.adapter
let down: boolean
/** The longest address of the table a request begins with: its answer. */
function reply(url: string): [number, unknown] {
  if (down) return [502, NGINX]
  const path = url.split('?')[0]
  const known = Object.entries(EMPTY)
    .filter(([each]) => path === each || path.startsWith(each))
    .sort(([a], [b]) => b.length - a.length)[0]
  return known ? [200, known[1]] : [404, { status: 'error', message: `not answered: ${path}` }]
}

beforeEach(() => {
  down = true
  webClient.defaults.adapter = (config: InternalAxiosRequestConfig) =>
    answer(...reply(config.url ?? ''))(config)
  vi.stubGlobal('fetch', async (url: string | URL) => {
    const [status, body] = reply(String(url))
    const page = typeof body === 'string'
    return new Response(page ? body : JSON.stringify(body), {
      status,
      headers: { 'Content-Type': page ? 'text/html' : 'application/json' },
    })
  })
  vi.stubGlobal(
    'EventSource',
    class {
      close() {}
    }
  )
})
afterEach(() => {
  vi.unstubAllGlobals()
  webClient.defaults.adapter = served
})

type Page = () => Promise<{ default: ComponentType }>
/** The page, what it says when the read failed, and what it says of nothing, which must wait. */
const PAGES: [string, Page, RegExp, RegExp][] = [
  [
    'Strategy Portfolio',
    () => import('@/pages/StrategyPortfolio'),
    /^Your strategies in MyTrades could not be read/,
    /No strategies in MyTrades yet/,
  ],
  [
    'Python Strategies',
    () => import('@/pages/python-strategy/PythonStrategyIndex'),
    /^Your Python strategies could not be read/,
    /No Python Strategies/,
  ],
  ['Live Logs', () => import('@/pages/Logs'), /^The logs could not be read/, /No logs found/],
  [
    'Sandbox requests',
    () => import('@/pages/Analyzer'),
    /^The sandbox's requests could not be read/,
    /No requests found/,
  ],
  [
    'Security',
    () => import('@/pages/monitoring/SecurityDashboard'),
    /^Who is banned and what was tried could not be read/,
    /No banned IPs/,
  ],
  [
    'Traffic',
    () => import('@/pages/monitoring/TrafficDashboard'),
    /^The traffic log could not be read/,
    /No traffic logs found/,
  ],
  [
    'Freeze Quantities',
    () => import('@/pages/admin/FreezeQty'),
    /^The freeze quantities could not be read/,
    /No freeze quantities configured/,
  ],
  [
    'Market Holidays',
    () => import('@/pages/admin/Holidays'),
    /^The holidays of \d{4} could not be read/,
    /No holidays configured/,
  ],
  [
    'Market Timings',
    () => import('@/pages/admin/MarketTimings'),
    /^The market timings could not be read/,
    /Markets are closed today/,
  ],
  [
    'Diagnostics',
    () => import('@/pages/admin/Diagnostics'),
    /^The diagnostics could not be read/,
    /No errors recorded/,
  ],
  [
    'Remote MCP',
    () => import('@/pages/admin/RemoteMcp'),
    /^Whether Remote MCP is on could not be read/,
    /currently disabled/,
  ],
  [
    'Telegram Users',
    () => import('@/pages/telegram/TelegramUsers'),
    /^The bot's users could not be read/,
    /No users registered yet/,
  ],
  [
    'Telegram Bot',
    () => import('@/pages/telegram/TelegramIndex'),
    /^The Telegram bot's state could not be read/,
    /Bot is|Not configured|bot token/i,
  ],
  [
    'Bot Analytics',
    () => import('@/pages/telegram/TelegramAnalytics'),
    /^What the bot was asked could not be read/,
    /No users registered yet/,
  ],
  [
    'WhatsApp Bot',
    () => import('@/pages/whatsapp/WhatsAppIndex'),
    /^Whether a phone is paired could not be read/,
    /No device linked yet/,
  ],
  [
    'Master Contract',
    () => import('@/pages/MasterContract'),
    /^The state of the contract list could not be read/,
    /No exchange statistics available/,
  ],
  [
    'Sandbox P&L',
    () => import('@/pages/SandboxPnL'),
    /^The sandbox's profit and loss could not be read/,
    /No daily P&L data yet/,
  ],
  [
    'Sandbox settings',
    () => import('@/pages/Sandbox'),
    /^The sandbox's settings could not be read/,
    /Configure sandbox environment settings/,
  ],
  // The one that did harm: a new key ends every link that holds the old one.
  [
    'API Key',
    () => import('@/pages/ApiKey'),
    /^Your API key could not be read just now\. Nothing about it has changed, so do not make a new one/,
    /could not be found\. Please generate a new one/,
  ],
  [
    'Chartink',
    () => import('@/pages/chartink/ChartinkIndex'),
    /^Your Chartink strategies could not be read/,
    /No Chartink Strategies/,
  ],
  // Its form stood on OpenAlgo's own defaults, and Save would have kept them.
  [
    'Bot Configuration',
    () => import('@/pages/telegram/TelegramConfig'),
    /^The bot's settings could not be read/,
    /Broadcast Messages/,
  ],
  [
    'Historify',
    () => import('@/pages/Historify'),
    /^The download list could not be read/,
    /No symbols in the download list/,
  ],
]

describe.each(PAGES)('%s', (_name, load, says, nothing) => {
  it('says that it could not be read, and Try again reads it', async () => {
    const { default: Page } = await load()
    render(
      <QueryClientProvider client={createQueryClient()}>
        <MemoryRouter>
          <Page />
        </MemoryRouter>
      </QueryClientProvider>
    )
    const said = await screen.findByText(says)
    expect(said.closest('[role="alert"]')).not.toBeNull()
    expect(document.body).not.toHaveTextContent(nothing)

    down = false
    const box = said.closest<HTMLElement>('[role="alert"]')
    const again = [...(box?.querySelectorAll('button') ?? [])].find(
      (b) => b.textContent === 'Try again'
    )
    if (!again) throw new Error('no Try again beside the sentence')
    fireEvent.click(again)
    await waitFor(() => expect(screen.queryByText(says)).not.toBeInTheDocument())
    await waitFor(() => expect(document.body).toHaveTextContent(nothing))
  })
})
