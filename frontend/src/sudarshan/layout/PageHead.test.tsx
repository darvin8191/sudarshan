/**
 * A page of SUDARSHAN's own whose read failed (M1.11): it still says which page it is, what
 * happened, and has Try again and a way back; and the title stays while Try again reads.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ComponentType } from 'react'
import { MemoryRouter } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const read = vi.hoisted(() => ({
  automation: vi.fn(),
  risk: vi.fn(),
  system: vi.fn(),
  features: vi.fn(),
  autologin: vi.fn(),
}))
vi.mock('@/sudarshan/automation/api', async (original) => ({
  ...(await original<typeof import('@/sudarshan/automation/api')>()),
  automationApi: { list: read.automation, others: vi.fn(async () => ({ others: [] })) },
}))
vi.mock('@/api/risk', () => ({ riskApi: { status: read.risk, audit: vi.fn(async () => []) } }))
vi.mock('@/api/system', () => ({ systemApi: { status: read.system } }))
vi.mock('@/api/switches', () => ({ switchesApi: { state: read.features } }))
vi.mock('@/api/autologin', () => ({ autologinApi: { status: read.autologin } }))
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ socket: null, playAlertSound: () => {} }),
}))

import AutoLogin from '@/sudarshan/pages/AutoLogin'
import Automation from '@/sudarshan/pages/Automation'
import Risk from '@/sudarshan/pages/Risk'
import System from '@/sudarshan/pages/System'
import Features from '@/sudarshan/system/switches/Features'

const PAGES: {
  title: string
  Page: ComponentType
  read: ReturnType<typeof vi.fn>
  says: string
  back: [name: string, href: string]
}[] = [
  {
    title: 'Automation',
    Page: Automation,
    read: read.automation,
    says: 'SUDARSHAN could not finish this. Try again in a few seconds.',
    back: ['Back to Dashboard', '/dashboard'],
  },
  {
    title: 'Risk',
    Page: Risk,
    read: read.risk,
    says: 'The risk settings could not be read. Try again in a few seconds.',
    back: ['Back to Dashboard', '/dashboard'],
  },
  {
    title: 'System',
    Page: System,
    read: read.system,
    says: "The server's state could not be read.",
    back: ['Back to Dashboard', '/dashboard'],
  },
  {
    title: 'Features',
    Page: Features,
    read: read.features,
    says: 'Which features are on could not be read.',
    back: ['Back to System', '/system'],
  },
  {
    title: 'Auto login',
    Page: AutoLogin,
    read: read.autologin,
    says: 'Could not load the auto-login settings',
    back: ['Back to Dashboard', '/dashboard'],
  },
]

beforeEach(() => {
  for (const one of Object.values(read)) one.mockReset()
})

describe.each(PAGES)('$title, when its read fails', ({ title, Page, read, says, back }) => {
  it('keeps its title, says what happened, and has Try again and a way back', async () => {
    read.mockRejectedValueOnce(
      new Error('SUDARSHAN could not finish this. Try again in a few seconds.')
    )
    render(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <MemoryRouter>
          <Page />
        </MemoryRouter>
      </QueryClientProvider>
    )
    expect(await screen.findByRole('alert')).toHaveTextContent(says)
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(title)
    expect(screen.getByRole('link', { name: back[0] })).toHaveAttribute('href', back[1])
    expect(screen.getByRole('link', { name: back[0] })).toHaveClass('h-12')

    read.mockReturnValue(new Promise(() => {})) // the second read is still on its way
    const again = screen.getByRole('button', { name: 'Try again' })
    expect(again).toHaveClass('h-12')
    await userEvent.click(again)
    expect(await screen.findByRole('status')).toBeInTheDocument()
    expect(read).toHaveBeenCalledTimes(2)
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(title)
  })
})
