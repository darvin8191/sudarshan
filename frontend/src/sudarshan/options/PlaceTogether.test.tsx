/** All the picked legs from one confirmation (M11.7): what it says, that one tap asks once, what
 * a stop, a refusal and a lost answer read, and that only the app's own Exit is offered. */
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const post = vi.hoisted(() => vi.fn())
const ask = vi.hoisted(() => vi.fn())
const get = vi.hoisted(() => vi.fn())
vi.mock('@/api/client', () => ({ apiClient: { post }, webClient: { post: ask, get } }))
const getPositions = vi.hoisted(() => vi.fn())
const closePosition = vi.hoisted(() => vi.fn())
vi.mock('@/api/trading', () => ({ tradingApi: { getPositions, closePosition } }))
vi.mock('@/components/trading/PlaceOrderDialog', async () => ({
  ...(await vi.importActual<object>('@/components/trading/PlaceOrderDialog')),
  PlaceOrderDialog: () => null,
}))

import { AxiosError, type AxiosResponse } from 'axios'
import { noteOrderFeatures } from '@/sudarshan/books/orderFeatures'
import { resetSentForTests } from '@/sudarshan/books/sent'
import { MARGIN_SETTLE_MS } from '@/sudarshan/ticket/MarginLine'
import { FOLLOW_FOR_MS, FOLLOW_MS, resetLegsRunForTests } from './legsRun'
import { PickedLegsTrade, resetTradeMemoryForTests } from './PayoffTrade'
import { legsOfPicks, type Pick } from './payoff'

const C = 'NIFTY17NOV2625900CE'
const SOLD = 'NIFTY17NOV2626000CE'
/** The sold leg was picked first: the bought one goes first all the same. */
const SPREAD: Pick[] = [
  { exchange: 'NFO', symbol: SOLD, side: -1, lots: 2 },
  { exchange: 'NFO', symbol: C, side: 1, lots: 1 },
]
const PRICES: Record<string, number> = { [C]: 102.43, [SOLD]: 58.2 }
const legsOf = (picks: Pick[], prices = PRICES) =>
  legsOfPicks(picks, (key) => ({ lot: 65, tick: 0.05, last: prices[key.split(':')[1]], iv: 12 }))
    .legs
const PATH = '/sudarshan/books/api/legs'

const view = (ui: ReactElement) => render(<MemoryRouter>{ui}</MemoryRouter>)
const trade = (sandbox = false, picks = SPREAD) => (
  <PickedLegsTrade apiKey="test-key" legs={legsOf(picks)} sandbox={sandbox} />
)
const settle = async (ms = 0) => {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}
const OPEN = { name: 'Place all 2 legs together' }
const PLACE = { name: /^Place 2 legs/ }
/** Open the confirmation once the positions have been read. */
async function question(sandbox = false) {
  view(trade(sandbox))
  await settle()
  fireEvent.click(screen.getByRole('button', OPEN))
  await settle(MARGIN_SETTLE_MS)
  return screen.getByRole('dialog', { name: 'Place 2 legs together?' })
}

const row = (symbol: string, state: string, more: Record<string, unknown> = {}) => ({
  exchange: 'NFO',
  symbol,
  action: symbol === SOLD ? 'SELL' : 'BUY',
  quantity: symbol === SOLD ? 130 : 65,
  product: 'MIS',
  pricetype: 'MARKET',
  price: 0,
  state,
  orderid: '1',
  filled: state === 'filled' ? (symbol === SOLD ? 130 : 65) : 0,
  average: state === 'filled' ? 102.4 : 0,
  over: ['filled', 'refused'].includes(state),
  said: '',
  ...more,
})
const told = (request: string, legs: unknown[], more: Record<string, unknown> = {}) => ({
  status: 'success',
  request,
  at: Date.now() / 1000,
  done: true,
  stopped: '',
  stopped_at: null,
  legs,
  ...more,
})
/** The server's answer for whatever id the page made. */
const answers = (legs: unknown[], more: Record<string, unknown> = {}) =>
  ask.mockImplementation(async (_path: string, body: { request: string }) => ({
    data: told(body.request, legs, more),
  }))
const failed = (status: number | null, data?: unknown) =>
  new AxiosError(
    'test only',
    undefined,
    undefined,
    {},
    status === null ? undefined : ({ status, data } as AxiosResponse)
  )
const states = () =>
  [...document.querySelectorAll('[data-set-leg]')].map((each) => [
    each.getAttribute('data-set-leg'),
    each.getAttribute('data-set-state'),
  ])
const held = (quantity: number, symbol = C, product = 'MIS') => ({
  status: 'success',
  data: [{ symbol, exchange: 'NFO', product, quantity }],
})

beforeEach(() => {
  vi.useFakeTimers()
  localStorage.clear()
  resetTradeMemoryForTests()
  resetLegsRunForTests()
  resetSentForTests()
  noteOrderFeatures({ legs_together: 'on' })
  getPositions.mockReset().mockResolvedValue({ status: 'success', data: [] })
  closePosition.mockReset().mockResolvedValue({ status: 'success', orderid: '9' })
  ask.mockReset()
  get.mockReset().mockRejectedValue(failed(null))
  post
    .mockReset()
    .mockImplementation(async (path: string) =>
      path === '/margin'
        ? { data: { status: 'success', data: { total_margin_required: 48_200 } } }
        : { data: { status: 'success', data: { availablecash: '120000.00', collateral: '0' } } }
    )
})
afterEach(() => {
  noteOrderFeatures(null)
  vi.useRealTimers()
})

describe('where it is offered', () => {
  it.each([
    ['off', false, false],
    ['off', true, false],
    ['sandbox', false, false],
    ['sandbox', true, true],
    ['on', false, true],
    ['on', true, true],
    ['yes', true, false],
  ])('stage %s, sandbox %s: %s', async (stage, sandbox, offered) => {
    noteOrderFeatures({ legs_together: stage })
    view(trade(sandbox))
    await settle()
    expect(screen.queryByRole('button', OPEN) !== null).toBe(offered)
    // The tickets one by one are always there.
    expect(screen.getByRole('button', { name: 'Trade the legs' })).toBeInTheDocument()
  })

  it('one leg is a ticket, not a set', async () => {
    view(trade(false, SPREAD.slice(1)))
    await settle()
    expect(screen.queryByRole('region', { name: 'Place the legs together' })).toBeNull()
  })
})

describe('the confirmation', () => {
  it('says every leg in the order it goes, its price rule, its product, the margin and what a stop does', async () => {
    const dialog = await question()
    const legs = within(dialog).getAllByRole('listitem').slice(0, 2)
    expect(legs[0]).toHaveTextContent('1. Buy 1 x 25,900 CE65 · MIS · last ₹102.43At market')
    expect(legs[1]).toHaveTextContent('2. Sell 2 x 26,000 CE130 · MIS · last ₹58.20At market')
    expect(dialog).toHaveTextContent(
      'Margin for all legs together ₹48,200.00 · available ₹1,20,000.00'
    )
    expect(dialog).toHaveTextContent('No sold leg goes until every bought one has filled.')
    expect(dialog).toHaveTextContent('nothing after it is sent')
    expect(dialog).toHaveTextContent('Nothing is undone by itself. You see what filled')
    expect(dialog).toHaveTextContent('Real orders go to Upstox. This cannot be undone.')
    expect(ask).not.toHaveBeenCalled()
  })

  it('says when the set needs more than is available, and holds nothing back', async () => {
    post.mockImplementation(async (path: string) =>
      path === '/margin'
        ? { data: { status: 'success', data: { total_margin_required: 148_200 } } }
        : { data: { status: 'success', data: { availablecash: '120000.00', collateral: '0' } } }
    )
    const dialog = await question()
    expect(dialog.querySelector('[data-margin-short]')).toHaveTextContent(
      'That is more than is available, so a leg may be refused after others have filled.'
    )
    expect(within(dialog).getByRole('button', PLACE)).toBeEnabled()
  })

  it('a leg already held goes in the product that holds it, whatever is picked for the others', async () => {
    getPositions.mockResolvedValue(held(-130, SOLD, 'NRML'))
    answers([row(C, 'filled'), row(SOLD, 'filled')])
    const dialog = await question()
    expect(within(dialog).getAllByRole('listitem')[1]).toHaveTextContent(
      'You hold −130 (NRML): it goes in NRML.'
    )
    fireEvent.click(within(dialog).getByRole('button', PLACE))
    await settle()
    expect(ask.mock.calls[0][1].legs.map((leg: { product: string }) => leg.product)).toEqual([
      'MIS',
      'NRML',
    ])
  })

  it('waits for the positions before it can be placed', async () => {
    getPositions.mockReturnValue(new Promise(() => {}))
    view(trade())
    await settle()
    fireEvent.click(screen.getByRole('button', OPEN))
    await settle()
    expect(screen.getByRole('button', PLACE)).toBeDisabled()
    expect(document.querySelector('[data-set-why]')).toHaveTextContent('still being read')
  })

  it('sends the limit prices as they are shown, on the tick', async () => {
    answers([row(C, 'filled'), row(SOLD, 'filled')])
    const dialog = await question()
    fireEvent.click(within(dialog).getByRole('radio', { name: /^Limit/ }))
    fireEvent.click(within(dialog).getByRole('radio', { name: /^NRML/ }))
    const first = within(dialog).getByLabelText('Limit price for Buy 1 x 25,900 CE')
    expect(first).toHaveValue('102.45') // the last price, on the tick
    fireEvent.change(first, { target: { value: '' } })
    expect(within(dialog).getByRole('button', PLACE)).toBeDisabled()
    expect(dialog).toHaveTextContent('Enter a limit price for Buy 1 x 25,900 CE.')
    fireEvent.change(first, { target: { value: '101.52' } })
    fireEvent.blur(first)
    expect(first).toHaveValue('101.50')
    fireEvent.click(within(dialog).getByRole('button', PLACE))
    await settle()
    expect(
      ask.mock.calls[0][1].legs.map(
        (leg: { pricetype: string; price: number; product: string }) => [
          leg.pricetype,
          leg.price,
          leg.product,
        ]
      )
    ).toEqual([
      ['LIMIT', 101.5, 'NRML'],
      ['LIMIT', 58.2, 'NRML'],
    ])
  })
})

describe('placing them', () => {
  it('one tap asks once, with the mode on screen, and says what each leg came to', async () => {
    answers([row(C, 'filled'), row(SOLD, 'filled')])
    const dialog = await question()
    const place = within(dialog).getByRole('button', PLACE)
    fireEvent.click(place)
    fireEvent.click(place)
    fireEvent.click(place)
    await settle()
    expect(ask).toHaveBeenCalledTimes(1)
    const [path, body] = ask.mock.calls[0]
    expect(path).toBe(PATH)
    expect(body).toMatchObject({ mode: 'live', again: false })
    expect(body.request).toMatch(/^[A-Za-z0-9-]{8,64}$/)
    expect(body.legs[0]).toEqual({
      exchange: 'NFO',
      symbol: C,
      action: 'BUY',
      quantity: 65,
      product: 'MIS',
      pricetype: 'MARKET',
      price: 0,
    })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(states()).toEqual([
      ['Buy 1 x 25,900 CE', 'filled'],
      ['Sell 2 x 26,000 CE', 'filled'],
    ])
    expect(screen.getByText('Every leg is filled.')).toBeInTheDocument()
    // Nothing stopped, so no exit is pushed at him.
    expect(screen.queryByRole('button', { name: /^Exit/ })).toBeNull()
  })

  it('in Analyze mode it asks the sandbox and says so', async () => {
    noteOrderFeatures({ legs_together: 'sandbox' })
    answers([row(C, 'filled'), row(SOLD, 'filled')])
    const dialog = await question(true)
    expect(dialog).toHaveTextContent('Analyze mode is on, so nothing goes to Upstox.')
    expect(dialog).not.toHaveTextContent('Real orders')
    fireEvent.click(within(dialog).getByRole('button', PLACE))
    await settle()
    expect(ask.mock.calls[0][1].mode).toBe('sandbox')
  })

  it('shows each leg as it goes, from the server’s record, while the answer is on its way', async () => {
    let finish: (value: unknown) => void = () => {}
    ask.mockReturnValue(
      new Promise((resolve) => {
        finish = resolve
      })
    )
    get.mockImplementation(async (path: string) => ({
      data: told(path.split('/').pop() as string, [row(C, 'filled'), row(SOLD, 'sending')], {
        done: false,
      }),
    }))
    const dialog = await question()
    fireEvent.click(within(dialog).getByRole('button', PLACE))
    await settle()
    expect(screen.getByText(/Placing the legs one after another/)).toBeInTheDocument()
    expect(states().map(([, state]) => state)).toEqual(['waiting', 'waiting'])
    await settle(FOLLOW_MS)
    expect(states().map(([, state]) => state)).toEqual(['filled', 'sending'])
    // Nothing else can be placed meanwhile.
    expect(screen.queryByRole('button', OPEN)).toBeNull()
    const { request } = ask.mock.calls[0][1]
    await act(async () => finish({ data: told(request, [row(C, 'filled'), row(SOLD, 'filled')]) }))
    expect(states().map(([, state]) => state)).toEqual(['filled', 'filled'])
    const asked = get.mock.calls.length
    await settle(FOLLOW_MS * 5)
    expect(get.mock.calls.length).toBe(asked) // followed no longer
  })

  it('a set that stopped says why, names what filled, and offers the app’s own Exit for it', async () => {
    answers([row(C, 'filled'), row(SOLD, 'refused', { said: 'UDAPI1150: Margin is short' })], {
      stopped: 'refused',
      stopped_at: 1,
    })
    const dialog = await question()
    getPositions.mockResolvedValue(held(65))
    fireEvent.click(within(dialog).getByRole('button', PLACE))
    await settle()
    expect(
      screen.getByText('Stopped: Sell 2 x 26,000 CE was refused, so nothing after it was sent.')
    ).toBeInTheDocument()
    expect(screen.getByText('Refused: Margin is short')).toBeInTheDocument()
    expect(
      screen.getByText(/Buy 1 x 25,900 CE is\s+filled and nothing is undone by itself\./)
    ).toBeInTheDocument()
    // Offered, never sent by itself.
    await settle(10_000)
    expect(closePosition).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Exit NIFTY 25,900 CE: sell 65' }))
    const question2 = screen.getByRole('dialog', { name: 'Exit NIFTY 25,900 CE?' })
    expect(question2).toHaveTextContent(
      'Sells 65 (MIS) at market price to close this position. This cannot be undone.'
    )
    fireEvent.click(within(question2).getByRole('button', { name: 'Exit' }))
    await settle()
    expect(closePosition).toHaveBeenCalledTimes(1)
    expect(closePosition).toHaveBeenCalledWith(C, 'NFO', 'MIS')
    expect(screen.getByRole('button', { name: 'Exit sent: NIFTY 25,900 CE' })).toBeDisabled()
  })

  it('an exit that would close more than the set bought says so', async () => {
    answers([row(C, 'filled'), row(SOLD, 'refused')], { stopped: 'refused', stopped_at: 1 })
    const dialog = await question()
    getPositions.mockResolvedValue(held(130))
    fireEvent.click(within(dialog).getByRole('button', PLACE))
    await settle()
    fireEvent.click(screen.getByRole('button', { name: 'Exit NIFTY 25,900 CE: sell 130' }))
    expect(screen.getByRole('dialog')).toHaveTextContent(
      'That is all you hold of it, more than the 65 of this set.'
    )
  })

  it('a filled leg the positions do not show yet links to Positions instead', async () => {
    answers([row(C, 'filled'), row(SOLD, 'refused')], { stopped: 'refused', stopped_at: 1 })
    const dialog = await question()
    fireEvent.click(within(dialog).getByRole('button', PLACE))
    await settle()
    expect(screen.getByText(/Positions does not show it yet/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Exit/ })).toBeNull()
  })
})

describe('an answer that is not one', () => {
  it('a refusal says the server’s sentence and that is all', async () => {
    ask.mockRejectedValue(
      failed(409, { status: 'error', message: 'Semi-Auto mode is on. Nothing was sent.' })
    )
    const dialog = await question()
    fireEvent.click(within(dialog).getByRole('button', PLACE))
    await settle()
    expect(screen.getByText('Semi-Auto mode is on. Nothing was sent.')).toBeInTheDocument()
    expect(states()).toEqual([])
    fireEvent.click(screen.getByRole('button', { name: 'Done' }))
    expect(screen.getByRole('button', OPEN)).toBeEnabled()
  })

  it('the same legs a moment ago: the next confirmation says so, and only then places them again', async () => {
    vi.setSystemTime(new Date(2026, 11, 23, 10, 42, 0))
    ask.mockRejectedValueOnce(
      failed(409, {
        status: 'error',
        message: 'These same legs were sent at 10:42:00. Nothing was sent.',
        earlier: told('request-0000', [row(C, 'filled'), row(SOLD, 'filled')]),
      })
    )
    const dialog = await question()
    fireEvent.click(within(dialog).getByRole('button', PLACE))
    await settle()
    expect(screen.getByText(/These same legs were sent at 10:42:00/)).toBeInTheDocument()
    expect(ask.mock.calls[0][1].again).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: 'Done' }))
    fireEvent.click(screen.getByRole('button', OPEN))
    await settle()
    expect(document.querySelector('[data-set-earlier]')).toHaveTextContent(
      'Buy 1 x 25,900 CE was placed at 10:42 already. Sell 2 x 26,000 CE was placed at 10:42 already. This places them a second time.'
    )
    answers([row(C, 'filled'), row(SOLD, 'filled')])
    fireEvent.click(screen.getByRole('button', PLACE))
    await settle()
    expect(ask.mock.calls[1][1].again).toBe(true)
  })

  it('no answer is followed in the server’s record, and nothing is sent again', async () => {
    ask.mockRejectedValue(failed(null))
    let reads = 0
    get.mockImplementation(async (path: string) => {
      reads += 1
      const request = path.split('/').pop() as string
      return {
        data:
          reads < 3
            ? told(request, [row(C, 'filled'), row(SOLD, 'sending')], { done: false })
            : told(request, [row(C, 'filled'), row(SOLD, 'filled')]),
      }
    })
    const dialog = await question()
    fireEvent.click(within(dialog).getByRole('button', PLACE))
    await settle(FOLLOW_MS * 3)
    expect(screen.getByText('Every leg is filled.')).toBeInTheDocument()
    expect(ask).toHaveBeenCalledTimes(1)
  })

  it('no answer and no record is not confirmed, never failed', async () => {
    ask.mockRejectedValue(failed(null))
    get.mockRejectedValue(failed(404, { status: 'error', message: 'no record' }))
    const dialog = await question()
    fireEvent.click(within(dialog).getByRole('button', PLACE))
    await settle(FOLLOW_MS)
    expect(
      screen.getByText(/No answer came for these legs: some may have gone/)
    ).toBeInTheDocument()
    expect(states().map(([, state]) => state)).toEqual(['unconfirmed', 'unconfirmed'])
    // Placing them again says first that they may have gone.
    fireEvent.click(screen.getByRole('button', { name: 'Done' }))
    fireEvent.click(screen.getByRole('button', OPEN))
    await settle()
    expect(document.querySelector('[data-set-earlier]')).toHaveTextContent(/not confirmed/)
  })

  it('no network at all ends as not confirmed after the wait, not before', async () => {
    ask.mockRejectedValue(failed(null))
    const dialog = await question()
    fireEvent.click(within(dialog).getByRole('button', PLACE))
    await settle(FOLLOW_FOR_MS - 5_000)
    expect(document.querySelector('[data-legs-run]')).toHaveAttribute('data-legs-run', 'placing')
    await settle(10_000)
    expect(document.querySelector('[data-legs-run]')).toHaveAttribute('data-legs-run', 'lost')
  })
})

describe('the question opens from a tap only', () => {
  it('asked of the sandbox, it is gone when the page is in Live (review of 30 Dec 2026, H2)', async () => {
    const page = view(trade(true))
    await settle()
    fireEvent.click(screen.getByRole('button', OPEN))
    await settle(MARGIN_SETTLE_MS)
    expect(screen.getByRole('dialog', { name: 'Place 2 legs together?' })).toBeInTheDocument()
    page.rerender(<MemoryRouter>{trade(false)}</MemoryRouter>)
    await settle()
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(ask).not.toHaveBeenCalled()
    // Live's own question opens as ever.
    fireEvent.click(screen.getByRole('button', OPEN))
    await settle(MARGIN_SETTLE_MS)
    expect(screen.getByRole('dialog', { name: 'Place 2 legs together?' })).toBeInTheDocument()
  })

  it('one restored with the page is closed at once', async () => {
    render(
      <MemoryRouter
        initialEntries={['/options', { pathname: '/options', state: { sheet: 'payoffSet' } }]}
      >
        {trade()}
      </MemoryRouter>
    )
    await settle()
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})
