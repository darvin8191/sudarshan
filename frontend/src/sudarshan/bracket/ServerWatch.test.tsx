/**
 * The server watch on a position's sheet (M5.20): nothing while its setting is off, what will
 * happen written out before it is asked, sent once, and "The server is watching" said only when
 * the server says so now.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AxiosError, type AxiosResponse } from 'axios'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { PositionCover } from '@/sudarshan/books/cards/PositionActions'
import { coverOfBooks } from '@/sudarshan/books/coverBooks'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@/test/test-utils'
import type { Order, Position } from '@/types/trading'
import { ServerWatch } from './ServerWatch'
import { noteWatchStage } from './stage'
import type { Watch, WatchState } from './types'
import { WATCHES_KEY } from './useWatches'
import { WatchLine } from './WatchLine'

const request = vi.hoisted(() => vi.fn())
/** The GTT book, read by the panel alone (`gtts.ts`). */
const book = vi.hoisted(() => vi.fn())
vi.mock('@/api/client', () => ({ webClient: { request }, apiClient: { post: book } }))
vi.mock('@/sudarshan/watchlist/api', () => ({
  contractOf: async () => ({ lotSize: 65, tickSize: 0.05 }),
}))
vi.mock('@/utils/toast', () => ({
  showToast: { error: vi.fn(), success: vi.fn(), warning: vi.fn() },
}))

const SYMBOL = 'NIFTY29DEC2625900CE'
const POSITION = {
  symbol: SYMBOL,
  exchange: 'NFO',
  product: 'NRML',
  quantity: 65,
  average_price: 110,
  ltp: 112,
  pnl: 130,
} as unknown as Position
const WATCH: Watch = {
  id: 7,
  version: 3,
  book: 'live',
  exchange: 'NFO',
  symbol: SYMBOL,
  product: 'NRML',
  side: 'long',
  quantity: 65,
  tick: 0.05,
  average: 110,
  average_now: 110,
  stop: 90,
  target: 140,
  trail: {
    gap_value: 10,
    gap_unit: 'points',
    start_value: 20,
    start_unit: 'points',
    gap: 10,
    start: 20,
  },
  stop_now: 90,
  best: 112,
  trailing: false,
  starts_at: 130,
  state: 'watching',
  note: null,
  ended: null,
  happened: [{ at_ms: 1_798_000_000_000, text: 'The server started to watch this position.' }],
  status: { code: 'watching', ok: true, text: 'The server is watching.', do: '' },
}
const FAULT = {
  code: 'feed_down',
  ok: false,
  text: 'The server is not watching: the price feed is not connected since 10:05.',
  do: 'It connects again by itself. Until then set a stop order at Upstox.',
}

function server(state: Partial<WatchState>) {
  const data: WatchState = { stage: 'on', watches: [], ended: [], max: 40, ...state }
  request.mockImplementation(async ({ method }: { method: string }) =>
    method === 'GET'
      ? { data: { status: 'success', enabled: true, data } }
      : { data: { status: 'success', enabled: true, data: WATCH } }
  )
  return data
}

function coverWith(orders: Order[]): PositionCover {
  return {
    orders: { rows: orders, at: 1, failed: false, refresh: async () => {} },
    state: 'ready',
    byInstrument: coverOfBooks([POSITION], orders, () => null),
  }
}

function show(
  more: { sandbox?: boolean; position?: Position; orders?: Order[]; client?: QueryClient } = {}
) {
  const { sandbox = false, position = POSITION, orders = [], client = new QueryClient() } = more
  return render(
    <QueryClientProvider client={client}>
      <ServerWatch
        position={position}
        ltp={112}
        apiKey="test-api-key"
        sandbox={sandbox}
        cover={coverWith(orders)}
      />
      <WatchLine exchange="NFO" symbol={SYMBOL} product="NRML" />
    </QueryClientProvider>
  )
}

const writes = () => request.mock.calls.map(([call]) => call).filter((c) => c.method !== 'GET')
const type = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }))

beforeEach(() => {
  request.mockReset()
  book.mockReset().mockResolvedValue({ data: { status: 'success', data: [] } })
  noteWatchStage('on')
})
afterEach(() => {
  cleanup()
  noteWatchStage(undefined)
})

describe('while the setting is off', () => {
  it.each([undefined, 'off', 'yes'])('shows nothing and reads nothing (%s)', async (said) => {
    server({ watches: [WATCH] })
    noteWatchStage(said)
    const { container } = show()
    await Promise.resolve()
    expect(container.textContent).toBe('')
    expect(request).not.toHaveBeenCalled()
    expect(book).not.toHaveBeenCalled()
  })

  it('offers it on a sandbox position only at the sandbox stage', () => {
    server({})
    noteWatchStage('sandbox')
    expect(show().container.textContent).toBe('')
    cleanup()
    show({ sandbox: true })
    expect(screen.getByRole('region', { name: 'Server watch' })).toBeTruthy()
  })

  it.each([
    ['closed', { quantity: 0 }],
    ['a commodity', { exchange: 'MCX' }],
    ['margin funded', { exchange: 'NSE', product: 'MTF' }],
  ])('offers nothing on a position it cannot watch: %s', (_name, more) => {
    server({})
    show({ position: { ...POSITION, ...more } as Position })
    expect(screen.queryByRole('region', { name: 'Server watch' })).toBeNull()
  })
})

describe('setting it', () => {
  it('writes out what will happen, asks, and sends it once', async () => {
    server({})
    show()
    const open = await screen.findByRole('button', { name: /Set stop, target or trail/ })
    await waitFor(() => expect(open.hasAttribute('disabled')).toBe(false))
    fireEvent.click(open)
    const start = screen.getByRole('button', { name: /Start watching/ })
    expect(start.hasAttribute('disabled')).toBe(true) // nothing set yet
    type('Stop at', '90')
    type('Target at', '1,40x')
    expect(start.hasAttribute('disabled')).toBe(true) // a box that cannot be read
    type('Target at', '140')
    fireEvent.click(screen.getByLabelText('Trail the stop behind the best price'))
    expect(start.hasAttribute('disabled')).toBe(true) // a trail without its distance
    type('How far behind', '10')
    type('From a profit of', '20')
    const said = [
      'Sells all 65 at market if the price falls to ₹90.00.',
      'From ₹130.00 the stop follows ₹10.00 behind the best price: first at ₹120.00.',
      'Sells all 65 at market if the price rises to ₹140.00.',
    ]
    const list = screen.getByRole('list', { name: 'What the server will do' })
    expect(
      within(list)
        .getAllByRole('listitem')
        .map((item) => item.textContent)
    ).toEqual(said)
    const form = screen.getByRole('dialog', { name: 'Server watch' })
    expect(within(form).getByText(/safer/).textContent).toContain('A stop order resting at Upstox')
    fireEvent.click(start)
    expect(writes()).toEqual([])
    const question = screen.getByRole('dialog', { name: 'Start the server watch?' })
    for (const line of said) expect(question.textContent).toContain(line)
    const yes = within(question).getByRole('button', { name: 'Start' })
    fireEvent.click(yes)
    fireEvent.click(yes)
    await waitFor(() => expect(screen.queryByLabelText('Stop at')).toBeNull())
    expect(writes()).toHaveLength(1)
    expect(writes()[0]).toMatchObject({
      method: 'POST',
      data: {
        book: 'live',
        symbol: SYMBOL,
        stop: 90,
        target: 140,
        trail: { gap_value: 10, gap_unit: 'points', start_value: 20, start_unit: 'points' },
      },
    })
  })

  it("keeps the form open with the server's reason and marks the box it is about", async () => {
    server({})
    show()
    const open = await screen.findByRole('button', { name: /Set stop, target or trail/ })
    await waitFor(() => expect(open.hasAttribute('disabled')).toBe(false))
    const read = request.getMockImplementation()
    request.mockImplementation(async (call: { method: string }) => {
      if (call.method === 'GET') return read?.(call)
      const data = {
        status: 'error',
        error: { code: 'refused', message: 'The stop is on the wrong side.', field: 'stop' },
      }
      throw new AxiosError('x', undefined, undefined, undefined, {
        status: 422,
        data,
      } as AxiosResponse)
    })
    fireEvent.click(open)
    type('Stop at', '120')
    press(/Start watching/)
    fireEvent.click(
      within(screen.getByRole('dialog', { name: 'Start the server watch?' })).getByRole('button', {
        name: 'Start',
      })
    )
    expect((await screen.findByRole('alert')).textContent).toBe('The stop is on the wrong side.')
    expect(screen.getByLabelText('Stop at').getAttribute('aria-invalid')).toBe('true')
    type('Stop at', '90')
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('says it buys back a short, and that a sandbox watch stays in the sandbox', async () => {
    server({})
    show({ sandbox: true, position: { ...POSITION, quantity: -65 } as Position })
    const open = await screen.findByRole('button', { name: /Set stop, target or trail/ })
    await waitFor(() => expect(open.hasAttribute('disabled')).toBe(false))
    fireEvent.click(open)
    type('Stop at', '130')
    expect(screen.getByRole('list', { name: 'What the server will do' }).textContent).toBe(
      'Buys back all 65 at market if the price rises to ₹130.00.'
    )
    expect(document.body.textContent).toContain('In the sandbox this server keeps both kinds')
    press(/Start watching/)
    expect(screen.getByRole('dialog', { name: 'Start the server watch?' }).textContent).toContain(
      'nothing goes to Upstox'
    )
  })
})

describe('while it is watched', () => {
  it('says so, with every level and what each would book', async () => {
    server({ watches: [WATCH] })
    show()
    const status = await screen.findByRole('status')
    expect(status.textContent).toBe('The server is watching.')
    const panel = screen.getByRole('region', { name: 'Server watch' }).textContent
    expect(panel).toContain('Stop₹90.00')
    expect(panel).toContain('Trail₹10.00 behind, from ₹130.00')
    expect(panel).toContain('Target₹140.00')
    expect(panel).toContain('Kept by this server, not at Upstox')
    expect(screen.getByText(/^Server watch: stop/).textContent).toBe(
      'Server watch: stop ₹90.00 · target ₹140.00 · trails from ₹130.00'
    )
  })

  it('shows the stop the trail has moved', async () => {
    server({ watches: [{ ...WATCH, trailing: true, stop_now: 125.5, best: 135.5 }] })
    show()
    await screen.findByRole('status')
    const panel = screen.getByRole('region', { name: 'Server watch' }).textContent
    expect(panel).toContain('Trailing stop₹125.50')
    expect(panel).toContain('Best price₹135.50 · ₹10.00 behind')
  })

  it('says when it is not watching, and what to do', async () => {
    server({ watches: [{ ...WATCH, status: FAULT }] })
    show()
    const status = await screen.findByRole('status')
    expect(status.textContent).toContain('The server is not watching')
    expect(status.textContent).toContain('set a stop order at Upstox')
    expect(screen.getByText(/NOT watching/)).toBeTruthy()
    expect(document.body.textContent).not.toContain('The server is watching.')
  })

  it.each([
    ['first_price', 'Server watch: waiting for the first price today.'],
    ['next_price', 'Server watch: waiting for the next price.'],
    ['checking', 'Server watch: checking your position.'],
  ])('shows no levels on the card as if kept while it is %s', async (code, line) => {
    const status = { code, ok: false, text: 'Not judging yet.', do: '' }
    server({ watches: [{ ...WATCH, status }] })
    show()
    const said = await screen.findByText(line)
    expect(said.parentElement?.getAttribute('data-server-watch')).toBe('waiting')
    expect(document.body.textContent).not.toContain('Server watch: stop')
  })

  it('never goes on saying "watching" once the state cannot be read', async () => {
    server({ watches: [WATCH] })
    show()
    await screen.findByText('The server is watching.')
    const down = 'The server watch is not answering, so nothing is being watched.'
    request.mockRejectedValue(
      new AxiosError('x', undefined, undefined, undefined, {
        status: 503,
        data: { status: 'error', error: { code: 'unavailable', message: down } },
      } as AxiosResponse)
    )
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe(down), {
      timeout: 6_000,
    })
    expect(document.body.textContent).not.toContain('The server is watching.')
    expect(screen.getByText(/NOT watching/)).toBeTruthy()
  }, 10_000)

  it('does not repeat an answer from before the phone was locked as if it were now', async () => {
    const data = server({ watches: [WATCH] })
    const client = new QueryClient()
    client.setQueryData(WATCHES_KEY, data, { updatedAt: Date.now() - 3_600_000 })
    let answer: () => void = () => {}
    const read = request.getMockImplementation()
    request.mockImplementation(async (call: { method: string }) => {
      await new Promise<void>((resolve) => {
        answer = resolve
      })
      return read?.(call)
    })
    show({ client })
    expect((await screen.findByRole('status')).textContent).toBe('Asking the server again.')
    expect(screen.getByText('Server watch: asking the server again.')).toBeTruthy()
    expect(document.body.textContent).not.toContain('The server is watching.')
    await waitFor(() => expect(request).toHaveBeenCalled())
    answer()
    expect(await screen.findByText('The server is watching.')).toBeTruthy()
  })

  it('removes it after a question, on the version shown', async () => {
    server({ watches: [WATCH] })
    show()
    await screen.findByRole('status')
    press('Remove')
    const question = screen.getByRole('dialog', { name: 'Stop the server watch?' })
    expect(question.textContent).toContain('The position itself stays open')
    fireEvent.click(within(question).getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(writes()).toHaveLength(1))
    expect(writes()[0]).toMatchObject({
      method: 'DELETE',
      url: '/sudarshan/bracket/api/watches/7?version=3',
    })
  })

  it('opens the form with what is set, and offers no change while an exit is out', async () => {
    const data = server({ watches: [WATCH] })
    show()
    await screen.findByRole('status')
    press('Change')
    expect((screen.getByLabelText('Stop at') as HTMLInputElement).value).toBe('90')
    expect((screen.getByLabelText('How far behind') as HTMLInputElement).value).toBe('10')
    cleanup()
    data.watches = [
      {
        ...WATCH,
        state: 'exiting',
        status: { code: 'exiting', ok: false, text: 'An exit is on its way.', do: '' },
      },
    ]
    show()
    await screen.findByText('An exit is on its way.')
    expect(screen.getByRole('button', { name: 'Change' }).hasAttribute('disabled')).toBe(true)
    expect(screen.getByText('Server watch: exit sent. Check Orders.')).toBeTruthy()
  })

  it.each([
    ['set', [WATCH]],
    ['not set yet', []],
  ])("names the owner's own closing order that rests beside it: %s", async (_name, watches) => {
    server({ watches })
    const stop = {
      orderid: '1',
      symbol: SYMBOL,
      exchange: 'NFO',
      product: 'NRML',
      action: 'SELL',
      pricetype: 'SL',
      quantity: 65,
      pending_quantity: 65,
      price: 87,
      trigger_price: 88,
      order_status: 'trigger pending',
    } as unknown as Order
    show({ orders: [stop] })
    const said = (await screen.findByText(/Your own closing order also rests at Upstox/))
      .textContent
    expect(said).toContain('the server cancels your order and then closes the position')
    expect(said).toContain('the server sends nothing beside it and tells you to cancel')
  })

  const GTT = {
    trigger_id: 'GTT-1',
    trigger_type: 'single',
    status: 'active',
    symbol: SYMBOL,
    exchange: 'NFO',
    trigger_prices: [88],
    last_price: 0,
    legs: [{ action: 'SELL', quantity: 65, price: 88, pricetype: 'LIMIT', product: 'NRML' }],
  }
  const leg = (more: object) => ({ ...GTT, legs: [{ ...GTT.legs[0], ...more }] })
  const gtts = (...rows: object[]) =>
    book.mockResolvedValue({ data: { status: 'success', data: rows } })

  it.each([
    ['set', [WATCH]],
    ['not set yet', []],
  ])('names his GTT that waits at Upstox: %s', async (_name, watches) => {
    server({ watches })
    gtts(GTT)
    show()
    const said = (await screen.findByText(/Your GTT to sell 65 at ₹88.00 also waits at Upstox/))
      .textContent
    expect(said).toContain('the server cancels your GTT and then closes the position')
    expect(said).toContain('the server sends nothing beside it and tells you to cancel')
    expect(book).toHaveBeenCalledTimes(1)
  })

  it('names a stop with a target as one, and in the sandbox where it waits', async () => {
    server({})
    gtts({ ...GTT, trigger_type: 'two-leg', trigger_prices: [140, 88] })
    show({ sandbox: true })
    await screen.findByText(/Your GTT to sell 65 at ₹88.00 or ₹140.00 also waits in the sandbox/)
  })

  it('says that one for more than is held is left there, and what to do', async () => {
    server({ watches: [WATCH] })
    gtts(leg({ quantity: 130 }))
    show()
    const said = await screen.findByText(/Your GTT to sell 130 at ₹88.00 is for more than you hold/)
    expect(said.textContent).toContain('left there it can open a new position')
    expect(screen.queryByText(/also waits/)).toBeNull()
  })

  it.each([
    ['another contract’s', { ...GTT, symbol: 'NIFTY29DEC2626000CE' }],
    ['one that buys more', leg({ action: 'BUY' })],
    ['one in another product', leg({ product: 'MIS' })],
    ['one that has ended', { ...GTT, status: 'cancelled' }],
  ])('says nothing of %s', async (_name, row) => {
    server({ watches: [WATCH] })
    gtts(row)
    show()
    await screen.findByText('The server is watching.')
    await waitFor(() => expect(book).toHaveBeenCalled())
    expect(screen.queryByText(/Your GTT/)).toBeNull()
  })

  it('does not read it for a position for delivery: a Protect there is the holding’s', async () => {
    server({})
    gtts(leg({ product: 'CNC', quantity: 10 }))
    show({ position: { ...POSITION, exchange: 'NSE', symbol: 'SBIN', product: 'CNC' } as Position })
    await screen.findByRole('button', { name: /Set stop, target or trail/ })
    expect(book).not.toHaveBeenCalled()
  })

  it('says so when the GTT book cannot be read, never that there is none', async () => {
    server({ watches: [WATCH] })
    book.mockRejectedValue(new Error('down'))
    show()
    await screen.findByText(/Your GTTs could not be read just now/)
  })

  it('says why the last one ended', async () => {
    const text = 'The position was closed elsewhere, so the server sent nothing.'
    server({
      ended: [
        { ...WATCH, state: 'ended', ended: { code: 'closed', text, at_ms: 1_798_000_000_000 } },
      ],
    })
    show()
    expect(await screen.findByText(new RegExp(text))).toBeTruthy()
    expect(screen.getByRole('button', { name: /Set stop, target or trail/ })).toBeTruthy()
  })
})
