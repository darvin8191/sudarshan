/**
 * Futures and options in the owner's own tab (M7.20, v0.26.0): a class of its own whose open
 * positions move with ticks, whose expired contracts wait for the settlement the owner confirms,
 * and where a figure that is not known is words, never a zero.
 */
import { QueryClientProvider } from '@tanstack/react-query'
import { act, configure, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/MarketDataManager', () => import('@/test/marketDataHarness'))
const api = vi.hoisted(() => ({
  get: vi.fn(),
  add: vi.fn(),
  change: vi.fn(),
  remove: vi.fn(),
  settle: vi.fn(),
  search: vi.fn(),
}))
vi.mock('../api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api')>()),
  getFo: api.get,
  addFo: api.add,
  changeFo: api.change,
  deleteFo: api.remove,
  settleFo: api.settle,
}))
vi.mock('@/components/socket/SocketProvider', () => ({
  useSocketContext: () => ({ playAlertSound: () => {}, socket: null }),
}))
vi.mock('@/sudarshan/access', () => ({ usePriceAccess: () => ({ apiKey: 'k' }) }))
vi.mock('@/sudarshan/watchlist/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/sudarshan/watchlist/api')>()),
  searchSymbols: api.search,
}))
vi.mock('@/sudarshan/watchlist/openGuard', () => ({
  useOpenGuard: () => ({ settling: false, handlers: {} }),
}))

import { createQueryClient } from '@/app/providers'
import { feed } from '@/test/marketDataHarness'
import { PortfolioError } from '../api'
import type { Account, FoBook, FoContract, FoPosition } from '../types'
import { APART, FoCard } from './FoCard'

// A sheet that opens, searches and saves can take over the usual second on a busy machine; what is
// waited for is named each time, so a longer wait hides nothing.
configure({ asyncUtilTimeout: 5000 })

const P = 10_000
const READ_AT = Date.now() - 60_000
const ACCOUNTS = [
  { id: 1, name: 'Upstox', system: true },
  { id: 4, name: 'Demat', system: false },
] as Account[]
const CALL: FoContract = {
  id: 7,
  exchange: 'NFO',
  underlying: 'NIFTY',
  expiry: 20261224,
  strike_u: 24000 * P,
  option_type: 'CE',
  symbol: 'NIFTY24DEC2624000CE',
  name: 'NIFTY 24 Dec 2026 24,000 CE',
  lot_size: 65,
  listed: true,
  settle_price_u: null,
  settled_at: null,
  version: 3,
}
const POSITION: FoPosition = {
  contract_id: 7,
  account_id: 4,
  side: 'long',
  qty_u: 65_000_000,
  lots: 1,
  opened_paise: 780_000,
  avg_price_u: 120 * P,
  since: 20261220,
  state: 'open',
  price: {
    price_u: 1_355_000,
    prev_close_u: null,
    day: 20261222,
    at: READ_AT,
    source: 'feed',
    basis: 'last',
    late: false,
  },
  fresh: { state: 'fresh', words: null },
  pnl_paise: 100_750,
  suggested_u: null,
}
const BOOK: FoBook = {
  tab_id: 2,
  today: 20261222,
  read_at: READ_AT,
  contracts: [CALL],
  positions: [POSITION],
  closed: [],
  entries: [
    {
      id: 31,
      contract_id: 7,
      account_id: 4,
      side: 'BUY',
      trade_date: 20261220,
      lots: 1,
      qty_u: 65_000_000,
      price_u: 120 * P,
      amount_paise: 780_000,
      charges_paise: 4_000,
      note: 'hedge',
      version: 2,
    },
  ],
  pnl_paise: 100_750,
  unpriced: 0,
  to_settle: 0,
  booked_paise: null,
  charges_paise: 4_000,
}
const EMPTY: FoBook = {
  ...BOOK,
  contracts: [],
  positions: [],
  entries: [],
  pnl_paise: null,
  charges_paise: 0,
}

function show(book: FoBook) {
  api.get.mockResolvedValue({ enabled: true, data: book })
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <FoCard tabId={2} accounts={ACCOUNTS} marketOpen={() => true} />
    </QueryClientProvider>
  )
}
const card = () => screen.findByRole('region', { name: 'Futures and options' })

beforeEach(() => {
  for (const mock of Object.values(api)) mock.mockReset()
  feed.reset()
})

describe('what is open', () => {
  it('is priced as read, then moves with a tick, and only then says real-time', async () => {
    show(BOOK)
    const box = within(await card())
    expect(box.getByText('NIFTY 24 Dec 2026 24,000 CE')).toBeTruthy()
    expect(box.getByText('Long · 1 lot of 65')).toBeTruthy()
    expect(box.getAllByText('+₹1,007.50')).toHaveLength(2) // the position and the total
    expect(box.queryByText('Real-time')).toBeNull()
    expect(box.getByText(APART)).toBeTruthy()
    expect(feed.live()).toEqual(['NFO:NIFTY24DEC2624000CE:LTP'])
    act(() => feed.push('NIFTY24DEC2624000CE', 'NFO', { ltp: 110 }))
    // 65 x (110 - 120): a loss now, told by its sign.
    await waitFor(() => expect(box.getAllByText('−₹650.00')).toHaveLength(2))
    expect(box.getByText('Real-time')).toBeTruthy()
  })

  it('has no figure without a price: words, and nothing like a zero', async () => {
    show({
      ...BOOK,
      contracts: [{ ...CALL, listed: false }],
      positions: [
        {
          ...POSITION,
          price: { ...POSITION.price, price_u: null, day: null, at: null },
          fresh: { state: 'old', words: 'No price yet' },
          pnl_paise: null,
        },
      ],
      pnl_paise: null,
      unpriced: 1,
    })
    const box = within(await card())
    expect(box.getAllByText('Not known yet')).toHaveLength(2)
    expect(box.getByText(/No price yet/)).toBeTruthy()
    expect(box.getByText(/not in today’s list of contracts/)).toBeTruthy()
    expect((await card()).textContent).not.toMatch(/₹0\.00|Real-time/)
  })

  it('an empty tab says so in a line and offers the first trade', async () => {
    show(EMPTY)
    const box = within(await card())
    expect(box.getByText(/None in this tab/)).toBeTruthy()
    expect(box.getByRole('button', { name: 'Add an F&O trade' }).className).toContain('min-h-12')
  })

  it('says why it cannot be read, and reads again', async () => {
    api.get.mockRejectedValue(
      new PortfolioError({ code: 'unavailable', message: 'Try again in a minute.', entryId: null })
    )
    render(
      <QueryClientProvider client={createQueryClient()}>
        <FoCard tabId={2} accounts={ACCOUNTS} marketOpen={() => true} />
      </QueryClientProvider>
    )
    const box = within(await card())
    expect(box.getByText('Try again in a minute.')).toBeTruthy()
    api.get.mockResolvedValue({ enabled: true, data: EMPTY })
    await userEvent.click(box.getByRole('button', { name: 'Read F&O again' }))
    expect(await box.findByText(/None in this tab/)).toBeTruthy()
  })
})

describe('the settlement', () => {
  const EXPIRED: FoBook = {
    ...BOOK,
    contracts: [{ ...CALL, listed: false }],
    positions: [{ ...POSITION, state: 'to_settle', pnl_paise: null, suggested_u: 123_500 }],
    pnl_paise: null,
    to_settle: 1,
  }

  it('is asked for in words, and 0 is the owner’s own tap', async () => {
    api.settle.mockResolvedValue({ enabled: true, data: { ...CALL, settle_price_u: 0 } })
    show(EXPIRED)
    const box = within(await card())
    expect(box.getByText(/not known until you enter the settlement/)).toBeTruthy()
    expect(box.queryByText('Open now')).toBeNull() // nothing open has a figure to add up
    await userEvent.click(box.getByRole('button', { name: 'Enter the settlement' }))
    const sheet = within(await screen.findByRole('dialog'))
    const confirm = sheet.getByRole('button', { name: 'Confirm' }) as HTMLButtonElement
    expect(confirm.disabled).toBe(true) // nothing is filled in for him
    await userEvent.click(sheet.getByRole('button', { name: 'Last price that day: ₹12.35' }))
    expect((sheet.getByLabelText(/Settlement price/) as HTMLInputElement).value).toBe('12.35')
    await userEvent.click(sheet.getByRole('button', { name: 'Expired worthless: 0' }))
    await userEvent.click(confirm)
    await waitFor(() => expect(api.settle).toHaveBeenCalledWith({ id: 7, version: 3, price_u: 0 }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('of a future is never 0, and one already kept can be taken back', async () => {
    api.settle.mockResolvedValue({ enabled: true, data: CALL })
    const future: FoContract = {
      ...CALL,
      underlying: 'RELIANCE',
      name: 'RELIANCE 24 Dec 2026 FUT',
      option_type: 'FUT',
      settle_price_u: 1520 * P,
      listed: false,
    }
    show({
      ...BOOK,
      contracts: [future],
      positions: [],
      closed: [
        {
          contract_id: 7,
          account_id: 4,
          pnl_paise: 1_000_000,
          qty_u: 500_000_000,
          last_day: 20261224,
        },
      ],
      booked_paise: 1_000_000,
    })
    const box = within(await card())
    await userEvent.click(box.getByRole('button', { name: 'Closed contracts (1)' }))
    await userEvent.click(box.getByRole('button', { name: 'Settled at ₹1,520.00. Change' }))
    const sheet = within(await screen.findByRole('dialog'))
    expect(sheet.queryByRole('button', { name: /worthless/ })).toBeNull()
    expect(sheet.getByText(/settles by delivery/)).toBeTruthy() // a share's contract
    const box2 = sheet.getByLabelText(/Settlement price/)
    await userEvent.clear(box2)
    await userEvent.type(box2, '0')
    expect((sheet.getByRole('button', { name: 'Confirm' }) as HTMLButtonElement).disabled).toBe(
      true
    )
    await userEvent.click(sheet.getByRole('button', { name: 'Take it back' }))
    await waitFor(() =>
      expect(api.settle).toHaveBeenCalledWith({ id: 7, version: 3, price_u: null })
    )
  })
})

describe('a trade', () => {
  it('is entered from the search, with the lot size the list has', async () => {
    api.search.mockResolvedValue([
      { symbol: 'NIFTY', exchange: 'NSE_INDEX' },
      { symbol: 'NIFTY24DEC2624000PE', exchange: 'NFO', lotsize: 65 },
    ])
    api.add.mockResolvedValue({ enabled: true, data: BOOK })
    show(EMPTY)
    await userEvent.click(within(await card()).getByRole('button', { name: 'Add an F&O trade' }))
    const sheet = within(await screen.findByRole('dialog'))
    expect(sheet.getByText('A record of a trade you made. No order is placed.')).toBeTruthy()
    await userEvent.type(sheet.getByLabelText('Find the contract'), 'nifty 24000')
    await userEvent.click(await sheet.findByRole('button', { name: /NIFTY24DEC2624000PE/ }))
    expect(sheet.queryByRole('button', { name: /^NIFTY\b.*INDEX/ })).toBeNull()
    expect(sheet.getByRole('button', { name: 'Put' }).getAttribute('aria-pressed')).toBe('true')
    expect((sheet.getByLabelText('Expiry') as HTMLInputElement).value).toBe('2026-12-24')
    await userEvent.click(sheet.getByRole('button', { name: 'Sold' }))
    await userEvent.type(sheet.getByLabelText('Price of one unit (₹)'), '88.50')
    await userEvent.click(sheet.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(api.add).toHaveBeenCalledTimes(1))
    const sent = api.add.mock.calls[0][0]
    expect(sent).toMatchObject({
      id: 2,
      contract: {
        exchange: 'NFO',
        underlying: 'NIFTY',
        expiry: 20261224,
        option_type: 'PE',
        strike_u: 24000 * P,
        lot_size: 65,
      },
      entry: { side: 'SELL', lots: 1, price_u: 885_000, account_id: 4, charges_paise: 0 },
    })
    expect(sent.request_id).toMatch(/^[0-9a-f-]{36}$/)
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('keeps the sheet open with the service’s sentence when it is refused', async () => {
    const said = 'This contract is not in today’s list. Enter the lot size from your contract note.'
    api.change.mockRejectedValue(
      new PortfolioError({ code: 'bad_request', message: said, entryId: null })
    )
    show(BOOK)
    const box = within(await card())
    await userEvent.click(box.getByRole('button', { name: 'Trades (1)' }))
    await userEvent.click(box.getByRole('button', { name: /Change the trade of 20 Dec 2026/ }))
    const sheet = within(await screen.findByRole('dialog'))
    expect(sheet.queryByLabelText('Find the contract')).toBeNull() // its contract stays
    await userEvent.clear(sheet.getByLabelText('Lots'))
    await userEvent.type(sheet.getByLabelText('Lots'), '3')
    await userEvent.click(sheet.getByRole('button', { name: 'Save' }))
    expect((await sheet.findByRole('alert')).textContent).toBe(said)
    expect(api.change.mock.calls[0][0]).toMatchObject({
      id: 31,
      version: 2,
      entry: { side: 'BUY', lots: 3, price_u: 120 * P, charges_paise: 4_000, note: 'hedge' },
    })
  })

  it('is deleted only after a second tap', async () => {
    api.remove.mockResolvedValue({ enabled: true, data: EMPTY })
    show(BOOK)
    const box = within(await card())
    await userEvent.click(box.getByRole('button', { name: 'Trades (1)' }))
    await userEvent.click(box.getByRole('button', { name: /Change the trade of/ }))
    const sheet = within(await screen.findByRole('dialog'))
    await userEvent.click(sheet.getByRole('button', { name: 'Delete' }))
    expect(api.remove).not.toHaveBeenCalled()
    expect(sheet.getByText(/It cannot be brought back/)).toBeTruthy()
    await userEvent.click(sheet.getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(api.remove).toHaveBeenCalledWith({ id: 31, version: 2 }))
  })
})
