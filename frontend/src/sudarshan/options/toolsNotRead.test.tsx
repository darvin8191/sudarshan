/**
 * OpenAlgo's option tools when a read fails (M11.5): the page says so where its chart would be,
 * Try again (and Refresh) reads what failed, and one expiry's figures never stay under another's
 * name. The pages, their clients and the words are the real ones; only the server is played, and
 * the two drawing engines are left out.
 */
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { InternalAxiosRequestConfig } from 'axios'
import type { ComponentType } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/Plot2D', () => ({ default: () => <i data-testid="drawn" /> }))
vi.mock('@/lib/Plot3D', () => ({ default: () => <i data-testid="drawn" /> }))
vi.mock('openalgo-charts', () => {
  // Every call on the engine answers with something that takes calls again.
  const anything: unknown = new Proxy(() => anything, { get: () => anything })
  return { createChart: () => anything, lightTheme: {}, darkTheme: {} }
})

import { webClient } from '@/api/client'
import { answer } from '@/test/axiosAnswer'

const NGINX = '<html><head><title>502 Bad Gateway</title></head><body>nginx/1.24.0</body></html>'
const served = webClient.defaults.adapter

/** The server: what each read is answered with, and every address asked. */
let expiries: () => [number, unknown]
let figures: () => [number, unknown]
let asked: string[]
const times = (part: string) => asked.filter((url) => url.includes(part)).length
const EXPIRIES = '/search/api/expiries'

beforeEach(() => {
  asked = []
  expiries = () => [200, { status: 'success', expiries: ['29-DEC-2026', '05-JAN-2027'] }]
  figures = () => [502, NGINX]
  // A read made with a POST asks for the page's token first.
  vi.stubGlobal('fetch', async () => new Response(JSON.stringify({ csrf_token: 'token' })))
  webClient.defaults.adapter = (config: InternalAxiosRequestConfig) => {
    const url = config.url ?? ''
    asked.push(url)
    const [status, body] = url.includes('/api/underlyings')
      ? [200, { status: 'success', underlyings: ['NIFTY', 'BANKNIFTY'] }]
      : url.includes(EXPIRIES)
        ? expiries()
        : url.includes('interval')
          ? [200, { status: 'success', data: { minutes: ['5m'], intervals: ['5m'] } }]
          : figures()
    return answer(status, body)(config)
  }
})

afterEach(() => {
  vi.unstubAllGlobals()
  webClient.defaults.adapter = served
})

const TOOLS: { name: string; load: () => Promise<{ default: ComponentType }>; unread: RegExp }[] = [
  {
    name: 'GEX',
    load: () => import('@/pages/GEXDashboard'),
    unread: /^GEX data could not be read/,
  },
  {
    name: 'Max Pain',
    load: () => import('@/pages/MaxPain'),
    unread: /^Max Pain could not be worked out/,
  },
  {
    name: 'IV Smile',
    load: () => import('@/pages/IVSmile'),
    unread: /^IV Smile data could not be read/,
  },
  {
    name: 'OI Tracker',
    load: () => import('@/pages/OITracker'),
    unread: /^OI data could not be read/,
  },
  {
    name: 'Strike Profile',
    load: () => import('@/pages/StrikeProfile'),
    unread: /^Strike profile could not be read/,
  },
  { name: 'OI Range', load: () => import('@/pages/OIRange'), unread: /^OI data could not be read/ },
  {
    name: 'Gamma Density',
    load: () => import('@/pages/GammaDensity'),
    unread: /^Gamma density could not be read/,
  },
  {
    name: 'OI Profile',
    load: () => import('@/pages/OIProfile'),
    unread: /^OI Profile data could not be read/,
  },
  {
    name: 'Option Greeks',
    load: () => import('@/pages/IVChart'),
    unread: /^IV and Greeks could not be read/,
  },
  {
    name: 'Straddle Chart',
    load: () => import('@/pages/StraddleChart'),
    unread: /^Straddle data could not be read/,
  },
]

async function open(load: () => Promise<{ default: ComponentType }>) {
  const { default: Page } = await load()
  render(<Page />)
}

describe.each(TOOLS)('$name', ({ load, unread }) => {
  it('says that the expiries were not read, and Try again reads them', async () => {
    expiries = () => [502, NGINX]
    await open(load)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(
      'Expiry dates could not be read just now. Try again in a moment.'
    )
    expect(screen.queryByText(/^Select an underlying/)).not.toBeInTheDocument()

    const before = times(EXPIRIES)
    expiries = () => [200, { status: 'success', expiries: ['29-DEC-2026'] }]
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(times(EXPIRIES)).toBe(before + 1))
    // The figures are asked for next, and this server has none: said the same way.
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(unread))
    for (const none of screen.queryAllByText(/^No .*(available|loaded|calculation)$/))
      expect(none).not.toBeVisible()

    // With an expiry chosen, Try again asks for the figures alone.
    const [expiryReads, all] = [times(EXPIRIES), asked.length]
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(asked.length).toBe(all + 1))
    expect(times(EXPIRIES)).toBe(expiryReads)
    await screen.findByRole('alert')
  })

  it('names the contract list when it has no expiry of the underlying', async () => {
    expiries = () => [200, { status: 'success', expiries: [] }]
    await open(load)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /^The contract list has no option expiry of NIFTY\. .*open Master Contract in the menu/
    )
  })
})

// These two read their figures on a press.
it.each([
  [
    'Vol Surface',
    () => import('@/pages/VolSurface'),
    'Load Surface',
    /^Vol surface data could not be read/,
  ],
  [
    'Straddle PnL',
    () => import('@/pages/CustomStraddle'),
    'Simulate',
    /^Simulation data could not be read/,
  ],
])('%s says it of the expiries, and of its figures after a press', async (_, load, button, unread) => {
  expiries = () => [502, NGINX]
  await open(load as () => Promise<{ default: ComponentType }>)
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Expiry dates could not be read just now.'
  )
  expiries = () => [200, { status: 'success', expiries: ['29-DEC-2026'] }]
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
  await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
  await waitFor(() => expect(screen.getByRole('button', { name: button })).toBeEnabled())
  await waitFor(() => expect(document.body).toHaveTextContent('29-DEC-2026'))
  fireEvent.click(screen.getByRole('button', { name: button }))
  await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(unread))
})

describe("one expiry's figures", () => {
  const CHAIN = [
    {
      strike: 25900,
      ce_oi: 1,
      pe_oi: 1,
      ce_gamma: 0,
      pe_gamma: 0,
      ce_gex: 1,
      pe_gex: 1,
      net_gex: 1,
    },
  ]
  const good = (body: object): [number, unknown] => [
    200,
    { status: 'success', spot_price: 25901, atm_strike: 25900, lot_size: 65, ...body },
  ]

  beforeEach(() => {
    // Radix opens its list on a pointer, which jsdom lacks.
    Element.prototype.hasPointerCapture = () => false
    Element.prototype.scrollIntoView = () => {}
  })

  it.each([
    ['GEX', () => import('@/pages/GEXDashboard'), { chain: CHAIN }],
    [
      'Max Pain',
      () => import('@/pages/MaxPain'),
      { pain_data: [{ strike: 25900, total_pain_cr: 1 }] },
    ],
    ['OI Tracker', () => import('@/pages/OITracker'), { chain: CHAIN }],
    ['OI Range', () => import('@/pages/OIRange'), { chain: CHAIN }],
  ])('%s leaves the page when another expiry is chosen and cannot be read', async (_, load, body) => {
    figures = () => good(body)
    await open(load as () => Promise<{ default: ComponentType }>)
    await waitFor(() => expect(screen.getAllByTestId('drawn').length).toBeGreaterThan(0))

    figures = () => [502, NGINX]
    const chooser = screen
      .getAllByRole('combobox')
      .find((box) => box.textContent?.includes('29-DEC-2026'))
    if (!chooser) throw new Error('no expiry chooser')
    act(() => chooser.focus())
    fireEvent.keyDown(chooser, { key: 'Enter' })
    fireEvent.click(await screen.findByRole('option', { name: '05-JAN-2027' }))
    await screen.findByRole('alert')
    expect(screen.queryByTestId('drawn')).not.toBeInTheDocument()
  })

  it('stay with their time when the same expiry cannot be read again', async () => {
    figures = () => good({ chain: CHAIN })
    await open(() => import('@/pages/GEXDashboard'))
    await waitFor(() => expect(screen.getAllByTestId('drawn')).toHaveLength(2))
    figures = () => [502, NGINX]
    const all = asked.length
    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }))
    await waitFor(() => expect(asked.length).toBe(all + 1))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Refresh' })).toBeEnabled())
    expect(screen.getAllByTestId('drawn')).toHaveLength(2)
    expect(screen.getByText(/^Updated \d\d:\d\d:\d\d/)).toBeInTheDocument()
  })
})
