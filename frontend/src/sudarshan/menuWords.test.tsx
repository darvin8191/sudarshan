/**
 * What the pages of the menu say about themselves (M1.11, v0.29.0): a trader reads what a page is
 * for and what to do on it. The pages are the real ones, drawn by an OpenAlgo with nothing in it
 * (`test/emptyAnswers.json`), and none of their own sentences speaks of endpoints, HTTP or file
 * descriptors. Names a trader meets elsewhere stay: API key, Webhook on the page that makes one.
 */
import { QueryClientProvider } from '@tanstack/react-query'
import { render, waitFor } from '@testing-library/react'
import type { InternalAxiosRequestConfig } from 'axios'
import type { ComponentType, ReactNode } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/components/socket/SocketProvider', () => ({
  SocketProvider: ({ children }: { children: ReactNode }) => children,
  useSocketContext: () => ({ socket: null, playAlertSound: () => {} }),
}))

import { webClient } from '@/api/client'
import { createQueryClient } from '@/app/providers'
import { answer } from '@/test/axiosAnswer'
import EMPTY from '@/test/emptyAnswers.json'

/** Read by whoever wrote the page, not by whoever trades with it. */
const DEVELOPER =
  /\b(?:back-?end|end-?points?|HTTP|JSON|REST|OAuth|LLM|payloads?|webhooks?|TCP|loopback|RSS|FDs?|file descriptors|probes?|cached?|in-memory|infrastructure|auto-ban|threat activity|tool-call|cURL|request body|critical system|exposed|injected|configurations)\b|Click to|Click on|Click "/i

type Page = () => Promise<{ default: ComponentType }>
/** Each page, and a line that is there once its answers are in. */
const PAGES: [string, Page, RegExp][] = [
  ['Logs', () => import('@/pages/LogsIndex'), /who tried to get in/i],
  ['Admin', () => import('@/pages/admin/AdminIndex'), /the most an exchange takes/i],
  ['Traffic', () => import('@/pages/monitoring/TrafficDashboard'), /No request to show/],
  ['Platforms', () => import('@/pages/Platforms'), /Set up TradingView/],
  ['API Key', () => import('@/pages/ApiKey'), /a real order while the app is in Live mode/],
  ['Master Contract', () => import('@/pages/MasterContract'), /Contracts at hand/],
  ['Telegram Bot', () => import('@/pages/telegram/TelegramIndex'), /Who is linked to the bot/],
  ['Sandbox', () => import('@/pages/Sandbox'), /What Analyze mode trades with/],
  ['Live Logs', () => import('@/pages/Logs'), /No logs found/],
  ['Sandbox Logs', () => import('@/pages/Analyzer'), /No requests found/],
  ['Security', () => import('@/pages/monitoring/SecurityDashboard'), /When an address is blocked/],
  ['Freeze Quantities', () => import('@/pages/admin/FreezeQty'), /a larger one is split/],
]

const served = webClient.defaults.adapter
function reply(url: string): [number, unknown] {
  const path = url.split('?')[0]
  const known = Object.entries(EMPTY)
    .filter(([each]) => path === each || path.startsWith(each))
    .sort(([a], [b]) => b.length - a.length)[0]
  return known ? [200, known[1]] : [404, { status: 'error', message: 'Not answered here.' }]
}

beforeEach(() => {
  webClient.defaults.adapter = (config: InternalAxiosRequestConfig) =>
    answer(...reply(config.url ?? ''))(config)
  vi.stubGlobal('fetch', async (url: string | URL) => {
    const [status, body] = reply(String(url))
    return new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    })
  })
})
afterEach(() => {
  vi.unstubAllGlobals()
  webClient.defaults.adapter = served
})

describe.each(PAGES)('%s', (_name, load, there) => {
  it('speaks to a trader', async () => {
    const { default: Page } = await load()
    const { container } = render(
      <QueryClientProvider client={createQueryClient()}>
        <MemoryRouter>
          <Page />
        </MemoryRouter>
      </QueryClientProvider>
    )
    await waitFor(() => expect(container).toHaveTextContent(there))
    const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT)
    const said: string[] = []
    for (let node = walker.nextNode(); node; node = walker.nextNode())
      if (node.textContent?.trim()) said.push(node.textContent.trim())
    expect(said.filter((line) => DEVELOPER.test(line))).toEqual([])
  })
})
