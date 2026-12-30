/**
 * The Order flow page (M4.19, D17) in every state it can be in, on the answers of the real bridge in
 * front of the real service (bridge.answers.json): switched off, not the owner's, not answering,
 * before the open on the last day kept, the first minute, counting with pushes, a hole and what fills
 * it, the feed cut off, closed, an earlier day; and what the owner does: another instrument, view,
 * timeframe and day, adding and taking out. The chart engine is not drawn: what is handed to it is read.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation } from 'react-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

const request = vi.hoisted(() => vi.fn())
vi.mock('@/api/client', () => ({ webClient: { request } }))
const line = vi.hoisted(() => ({ socket: null as unknown }))
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket: line.socket }),
}))
const access = vi.hoisted(() => ({ now: { state: 'ready', apiKey: 'key' } as unknown }))
vi.mock('@/sudarshan/access', () => ({ usePriceAccess: () => access.now }))
const found = vi.hoisted(() => vi.fn())
vi.mock('@/sudarshan/chart/api', () => ({ searchSymbols: found }))
vi.mock('@/hooks/useSupportedExchanges', () => ({
  useSupportedExchanges: () => ({ isCrypto: false, exchanges: [], allExchanges: [] }),
}))
const drawn = vi.hoisted(() => ({ charts: [] as unknown[] }))
vi.mock('@/sudarshan/flow/flowChart', async (importOriginal) => {
  class FakeChart {
    view: string
    data: unknown = null
    destroyed = false
    opts: { view: string }
    constructor(opts: { view: string }) {
      this.opts = opts
      this.view = opts.view
      drawn.charts.push(this)
    }
    show(data: unknown) {
      this.data = data
    }
    setView(view: string) {
      this.view = view
    }
    setAppMode() {}
    toEnd = vi.fn()
    paneTops() {
      return [0, 200, 300]
    }
    destroy() {
      this.destroyed = true
    }
  }
  return { ...(await importOriginal<object>()), FlowChart: FakeChart }
})

import type { FlowChartData, FlowChartOptions } from '@/sudarshan/flow/flowChart'
import { DEFAULTS, readPrefs } from '@/sudarshan/flow/prefs'
import { WORDS } from '@/sudarshan/flow/types'
import { SOURCE_LINE } from '@/sudarshan/flow/words'
import {
  barsOf,
  flowSocket,
  inState,
  listOf,
  type Name,
  PUSHES,
  type Request,
  type Said,
  serve,
} from '@/test/flowAnswers'
import OrderFlow from './OrderFlow'

interface Chart {
  view: string
  data: FlowChartData
  destroyed: boolean
  opts: FlowChartOptions
  toEnd: ReturnType<typeof vi.fn>
}
const chart = () => drawn.charts[drawn.charts.length - 1] as Chart
/** The engine loads after the page: the chart once it was handed the day. */
const charted = async () => {
  await waitFor(() => expect(chart()?.data).toBeTruthy())
  return chart()
}

let room: ReturnType<typeof flowSocket>
let where = ''
function Where() {
  const { pathname, search } = useLocation()
  where = pathname + search
  return null
}

/** The bridge answering: the list, and a day (by its request), each a recorded answer. */
function bridge(day: (asked: Request) => Said, list: Said = 'list', watch: Said = 'watch') {
  return serve(request, (asked) => {
    if (asked.url === '/instruments') return asked.method === 'GET' ? list : 'list_saved'
    if (asked.url === '/watch') return asked.data?.id === null ? 'watch_let_go' : watch
    return day(asked)
  })
}
const reads = (asked: Request[]) => asked.filter((each) => each.url === '/bars')
const holds = (asked: Request[]) =>
  asked.filter((each) => each.url === '/watch').map((each) => each.data?.id)

function show(path = '/order-flow') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <OrderFlow />
        <Where />
      </MemoryRouter>
    </QueryClientProvider>
  )
}
const header = () => screen.getByRole('banner')
/** This phone's clock at a recorded moment of the server's, half a second later. */
const phoneAt = (name: Name) =>
  vi.useFakeTimers({ now: barsOf(name).now_ms + 500, toFake: ['Date'] })

// The chart's own module, once: its first import reads the whole engine.
beforeAll(async () => {
  await import('@/sudarshan/flow/flowChart')
})
beforeEach(() => {
  localStorage.clear()
  request.mockReset()
  found.mockReset()
  drawn.charts.length = 0
  room = flowSocket()
  line.socket = room.socket
  access.now = { state: 'ready', apiKey: 'key' }
})
afterEach(() => {
  vi.useRealTimers()
})

describe('order flow that cannot be shown', () => {
  it('switched off: says so, what it does, and where it is turned on; it asks for nothing more', async () => {
    const asked = bridge(() => 'bars', 'off')
    show()
    expect(await screen.findByText(WORDS.off)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open Features' })).toHaveAttribute(
      'href',
      '/system/switches'
    )
    expect(asked).toHaveLength(1)
    expect(room.asked).toHaveLength(0)
  })

  it('to anybody but the owner: refused in words, with nothing to press', async () => {
    bridge(() => 'bars', 'forbidden')
    show()
    expect(await screen.findByText(WORDS.forbidden)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull()
  })

  it('not answering: the sentence, and Try again reads again', { timeout: 15_000 }, async () => {
    bridge(() => 'bars', 'not_answering')
    show()
    await screen.findByText(WORDS.not_answering, {}, { timeout: 8_000 })
    bridge(() => 'bars')
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByTestId('flow-price')).toBeInTheDocument()
  })
})

describe('the day as it goes', () => {
  it('counting: the price, who is ahead in words, the newest bar, and Real-time once it is heard', async () => {
    phoneAt('bars')
    room.socket.grants = false
    const asked = bridge(() => 'bars')
    show()
    expect(await screen.findByTestId('flow-price')).toHaveTextContent('25,198.6')
    const day = barsOf('bars')
    const sum = day.bars.reduce(
      (all, bar) => bar[6].reduce((each, [, sold, bought]) => each + bought - sold, all),
      0
    )
    const words = `${sum > 0 ? 'Buyers' : 'Sellers'} ahead by ${Math.abs(sum).toLocaleString('en-IN')}`
    expect(screen.getByTestId('flow-ahead')).toHaveTextContent(words)
    expect(screen.getByText(SOURCE_LINE)).toBeInTheDocument()
    expect(header()).not.toHaveTextContent('Real-time')
    await waitFor(() => expect(room.asked).toHaveLength(1))
    act(() => room.asked[0].answer(true))
    await waitFor(() => expect(header()).toHaveTextContent('Real-time'))
    expect(screen.getByTestId('flow-bar')).toHaveTextContent('10:00 to 10:03, forming')
    await waitFor(() => expect(holds(asked)).toEqual(['NIFTY']))
    const { data } = await charted()
    expect(data.bars).toHaveLength(16) // 09:15 to 10:00, each of three minutes
    expect(data.gaps).toHaveLength(1)
    room.socket.grants = true
  })

  it('each push moves the price, the words and the forming bar; a new minute opens on its own', async () => {
    phoneAt('bars')
    const asked = bridge(() => 'bars')
    show('/order-flow?m=1')
    await waitFor(() => expect(holds(asked)).toHaveLength(1))
    const bars = (await charted()).data.bars.length
    for (const push of PUSHES) act(() => room.push(push))
    const last = PUSHES[PUSHES.length - 1]
    await waitFor(() =>
      expect(screen.getByTestId('flow-price')).toHaveTextContent(
        last.last?.toLocaleString('en-IN', { minimumFractionDigits: 1 }) as string
      )
    )
    expect(chart().data.bars).toHaveLength(bars + 1)
    expect(screen.getByTestId('flow-bar')).toHaveTextContent('10:03 to 10:04, forming')
    expect(reads(asked), 'nothing was asked for again').toHaveLength(1)
  })

  it('a push after a hole: the minutes it lacks are read, from the last one it is sure of', async () => {
    phoneAt('bars')
    const asked = bridge(({ params }) => (params?.after === undefined ? 'bars' : 'bars_after'))
    show('/order-flow?m=1')
    await waitFor(() => expect(holds(asked)).toHaveLength(1))
    const { bars } = barsOf('bars')
    const sure = bars[bars.length - 2][0]
    const lost = PUSHES[PUSHES.length - 1] // the push that closed 10:02 went to nobody
    act(() => room.push(lost))
    await waitFor(() => expect(reads(asked)).toHaveLength(2))
    expect(reads(asked)[1].params).toEqual({ id: 'NIFTY', after: sure })
  })

  it('before the open: the last day kept, when it opens, and no hold yet', async () => {
    phoneAt('bars_before')
    vi.setSystemTime(Date.now() - 10 * 60_000) // 08:59 on this phone and at the server
    const early = barsOf('bars_before')
    const asked = bridge(() => ({ data: { ...early, now_ms: early.now_ms - 10 * 60_000 } }))
    show()
    await screen.findByTestId('flow-price')
    expect(header()).toHaveTextContent('Market closed')
    expect(header()).toHaveTextContent('Opens 09:15')
    expect(screen.getByRole('button', { name: /22 Dec/ })).toBeInTheDocument()
    expect((await charted()).data.bars.length).toBeGreaterThan(0)
    expect(holds(asked)).toEqual([])
  })

  it("the first minute: waiting for the day's first price, then its first bar", async () => {
    phoneAt('bars_waiting')
    bridge(() => 'bars_waiting', 'list', inState('bars_waiting', 'waiting'))
    show()
    expect(await screen.findByText('Waiting for the first price of the day.')).toBeInTheDocument()
    expect(screen.getByTestId('flow-price')).toHaveTextContent('No price yet')
    await waitFor(() => expect(header()).toHaveTextContent('Waiting for prices'))
    const { bars, session } = barsOf('bars')
    const first = {
      ...PUSHES[0],
      session,
      now_ms: barsOf('bars_waiting').now_ms + 900,
      prev: null,
      forming: bars[0][0],
      gaps: [],
      bars: [bars[0]],
    }
    act(() => room.push(first))
    await waitFor(() =>
      expect(screen.getByTestId('flow-bar')).toHaveTextContent('09:15 to 09:18, forming')
    )
    expect(screen.queryByText('Waiting for the first price of the day.')).toBeNull()
  })

  it('the feed cut off from Upstox: Reconnecting, and what it means for the count', async () => {
    phoneAt('bars_no_feed')
    bridge(() => 'bars_no_feed', 'list', inState('bars_no_feed', 'no_feed'))
    show()
    await screen.findByTestId('flow-price')
    await waitFor(() => expect(header()).toHaveTextContent('Reconnecting'))
    expect(header()).not.toHaveTextContent('Real-time')
    expect(screen.getByText(/What trades until it is back is counted as not seen/)).toBeVisible()
  })

  it('closed: the day stays, with the next opening, and no hold', async () => {
    phoneAt('bars_closed')
    const asked = bridge(() => 'bars_closed')
    show()
    await screen.findByTestId('flow-price')
    expect(header()).toHaveTextContent('Market closed')
    expect(header()).toHaveTextContent('Opens Thu 09:15')
    expect(screen.getByTestId('flow-bar')).not.toHaveTextContent('forming')
    expect(holds(asked)).toEqual([])
  })

  it.each([
    ['expired', /This contract has expired/],
    ['unknown', /not in today's list of instruments/],
    ['refused', /The price feed would not take this instrument/],
  ] as const)('%s: said in words, and never Real-time', async (state, words) => {
    phoneAt('bars')
    bridge(() => inState('bars', state), 'list', inState('bars', state))
    show()
    expect(await screen.findByText(words)).toBeInTheDocument()
    expect(header()).not.toHaveTextContent('Real-time')
  })
})

describe('what the owner does', () => {
  it('another view and timeframe: in the address, and what the page opens with next time', async () => {
    phoneAt('bars')
    const asked = bridge(() => 'bars')
    const { unmount } = show()
    await screen.findByTestId('flow-price')
    await userEvent.click(screen.getByRole('tab', { name: 'Footprint' }))
    await userEvent.click(screen.getByRole('button', { name: '5 minutes a bar' }))
    expect(where).toBe('/order-flow?i=NIFTY&view=footprint&m=5')
    expect(chart().view).toBe('footprint')
    expect(chart().data.bars).toHaveLength(10)
    expect(reads(asked), 'the same minutes, summed here').toHaveLength(1)
    unmount()
    await waitFor(() => expect(holds(asked).at(-1)).toBeNull())
    await waitFor(() => expect(room.asked.at(-1)?.leave).toBe(true))
    expect(chart().destroyed).toBe(true)
    expect(readPrefs()).toEqual({ ...DEFAULTS, view: 'footprint', minutes: 5 })
  })

  it('a bar touched: its own figures, and the row under the finger', async () => {
    phoneAt('bars')
    bridge(() => 'bars')
    show('/order-flow?view=footprint&m=1')
    await screen.findByTestId('flow-price')
    const [bar] = (await charted()).data.bars
    const [row, sold, bought] = bar.cells[0]
    const height = chart().data.height as number
    act(() => chart().opts.onTouch({ time: bar.time, price: row * height + 1 }))
    const strip = screen.getByRole('region', { name: 'The bar you touched' })
    expect(strip).toHaveTextContent('09:15 to 09:16')
    expect(strip).not.toHaveTextContent('forming')
    expect(strip).toHaveTextContent(
      `sold ${sold.toLocaleString('en-IN')}, bought ${bought.toLocaleString('en-IN')}`
    )
    act(() => chart().opts.onTouch(null))
    expect(screen.getByRole('region', { name: 'The newest bar' })).toHaveTextContent('forming')
  })

  it('the newest bar out of sight: a way back to it', async () => {
    phoneAt('bars')
    bridge(() => 'bars')
    show()
    await screen.findByTestId('flow-price')
    const { opts } = await charted()
    act(() => opts.onView({ from: 0, to: 3, away: true }))
    await userEvent.click(screen.getByRole('button', { name: 'Newest' }))
    expect(chart().toEnd).toHaveBeenCalledTimes(1)
  })

  it('an earlier day: read by its date, never held, and not called Real-time', async () => {
    phoneAt('bars')
    const asked = bridge(({ params }) => (params?.day ? 'bars_kept_day' : 'bars'))
    show()
    await screen.findByTestId('flow-price')
    await waitFor(() => expect(holds(asked)).toEqual(['NIFTY']))
    await userEvent.click(screen.getByRole('button', { name: /choose the day/ }))
    await userEvent.click(await screen.findByRole('button', { name: 'Tue, 22 Dec' }))
    await waitFor(() => expect(header()).toHaveTextContent('An earlier day'))
    expect(where).toBe('/order-flow?i=NIFTY&view=delta&m=3&day=2026-12-22')
    expect(reads(asked).at(-1)?.params).toEqual({ id: 'NIFTY', day: '2026-12-22' })
    await waitFor(() => expect(holds(asked)).toEqual(['NIFTY', null]))
    // The day that goes on is one tap away.
    await userEvent.click(screen.getByRole('button', { name: /choose the day/ }))
    await userEvent.click(await screen.findByRole('button', { name: /^Today/ }))
    expect(where).toBe('/order-flow?i=NIFTY&view=delta&m=3')
  })

  it('how it is counted: every part of the volume, the gap in words, and a width of rows', async () => {
    phoneAt('bars')
    bridge(() => 'bars')
    show('/order-flow?view=footprint')
    await screen.findByTestId('flow-price')
    await userEvent.click(screen.getByRole('button', { name: /How it is counted/ }))
    const sheet = await screen.findByRole('dialog')
    const day = barsOf('bars')
    const units = (value: number) => value.toLocaleString('en-IN')
    expect(sheet).toHaveTextContent(
      `Traded before counting began at 09:15:01${units(day.before ?? 0)}`
    )
    expect(sheet).toHaveTextContent(`Not seen${units(day.gaps[0].volume)}`)
    expect(sheet).toHaveTextContent(units(day.volume ?? 0))
    expect(sheet).toHaveTextContent(/Not judged: no way to tell the side[\d,]+ \([\d.]+%\)/)
    expect(sheet).toHaveTextContent('traded while the price feed was not connected to Upstox.')
    await userEvent.click(within(sheet).getByRole('button', { name: '25' }))
    expect(chart().data.height).toBe(25)
    expect(readPrefs().width).toBe(5)
  })

  it('takes an instrument out: the whole list is sent, with the version it was read at', async () => {
    phoneAt('bars')
    const asked = bridge(() => 'bars')
    show()
    await screen.findByTestId('flow-price')
    await userEvent.click(screen.getByRole('button', { name: 'Edit list' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Take out SBIN' }))
    await waitFor(() => expect(asked.some((each) => each.method === 'PUT')).toBe(true))
    const { version } = listOf('list')
    expect(asked.find((each) => each.method === 'PUT')?.data).toEqual({
      version,
      items: [{ symbol: 'NIFTY29DEC2625000CE', exchange: 'NFO' }],
    })
  })

  it('without a login at Upstox today: the count goes on, and only the search is closed', async () => {
    phoneAt('bars')
    access.now = { state: 'upstox-logged-out', apiKey: null }
    bridge(() => 'bars')
    show()
    await waitFor(() => expect(header()).toHaveTextContent('Real-time'))
    await userEvent.click(screen.getByRole('button', { name: 'Edit list' }))
    expect(await screen.findByRole('button', { name: 'Add an instrument' })).toBeDisabled()
  })

  it('opened from the phone chart: a listed instrument is shown, one that is not is offered', async () => {
    phoneAt('bars')
    const asked = bridge(({ params }) => (params?.id === 'NSE:SBIN' ? 'bars_nothing_yet' : 'bars'))
    const { unmount } = show('/order-flow?symbol=SBIN&exchange=NSE')
    expect(await screen.findByRole('button', { name: 'SBIN' })).toHaveAttribute(
      'aria-pressed',
      'true'
    )
    unmount()
    show('/order-flow?symbol=RELIANCE&exchange=BSE')
    expect(await screen.findByText('RELIANCE is not in your order flow list.')).toBeInTheDocument()
    expect(
      asked.filter((each) => each.method === 'PUT'),
      'a link adds nothing'
    ).toEqual([])
    await userEvent.click(screen.getByRole('button', { name: 'Add it' }))
    const { version, items } = listOf('list')
    const added = items.filter((each) => !each.fixed)
    expect(asked.find((each) => each.method === 'PUT')?.data).toEqual({
      version,
      items: [
        ...added.map(({ symbol, exchange }) => ({ symbol, exchange })),
        { symbol: 'RELIANCE', exchange: 'BSE' },
      ],
    })
  })

  it('an instrument that is refused: the sentence, and the list as it was', async () => {
    phoneAt('bars')
    serve(request, ({ url, method }) =>
      url === '/instruments' ? (method === 'GET' ? 'list' : 'list_exchange') : 'bars'
    )
    show('/order-flow?symbol=GOLDM05JAN27FUT&exchange=MCX')
    await userEvent.click(await screen.findByRole('button', { name: 'Add it' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(WORDS.exchange)
    expect(screen.getAllByRole('button', { name: /FUT|SBIN|CE$/ })).toHaveLength(4)
  })
})
