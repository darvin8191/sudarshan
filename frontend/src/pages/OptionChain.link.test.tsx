/**
 * SUDARSHAN M8.2: the watchlist's "Option chain" opens this page on the row's
 * underlying (/optionchain?exchange=NFO&underlying=SBIN). Without the link the
 * page keeps upstream's choice, the first default underlying of the exchange.
 * The link is used once: it leaves the address as soon as it is read, and
 * changing the exchange spends it.
 */
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const chain = vi.hoisted(() => ({
  getUnderlyings: vi.fn(),
  getExpiries: vi.fn(),
}))

vi.mock('@/api/oi-profile', () => ({ oiProfileApi: chain }))
vi.mock('@/components/trading', () => ({ PlaceOrderDialog: () => null }))
/** One object, as the real hook keeps its answers stable between renders. */
const live = vi.hoisted(() => ({
  data: null,
  isConnected: false,
  isStreaming: false,
  isPaused: false,
  error: null,
  lastUpdate: null,
  refetch: () => {},
  isLoading: false,
  streamingSymbols: 0,
  // The books' status line (M3.7) reads where the chain's feed stands.
  tickDirections: new Map(),
  feed: { lastTickAt: null, lastUpdateAt: null, due: 0, connected: false },
}))
vi.mock('@/hooks/useOptionChainLive', () => ({ useOptionChainLive: () => live }))

import { fakeScreen } from '@/test/screenWidth'
import OptionChain from './OptionChain'

function Where() {
  const location = useLocation()
  return <p data-testid="where">{`${location.pathname}${location.search}`}</p>
}

function open(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <OptionChain />
      <Where />
    </MemoryRouter>
  )
}

/** The exchange picker: the combobox that shows the exchange. */
const exchange = () => {
  const picker = screen
    .getAllByRole('combobox')
    .find((box) => /^(NFO|BFO|MCX)$/.test(box.textContent?.trim() ?? ''))
  if (!picker) throw new Error('no exchange picker')
  return picker
}

/** The underlying picker: the one combobox that opens a popover rather than a list box. */
const underlying = () => {
  const picker = screen
    .getAllByRole('combobox')
    .find((box) => box.getAttribute('aria-haspopup') === 'dialog')
  if (!picker) throw new Error('no underlying picker')
  return picker
}

beforeEach(() => {
  localStorage.clear()
  chain.getUnderlyings.mockReset()
  chain.getUnderlyings.mockImplementation(async (exchange: string) => ({
    status: 'success',
    underlyings: exchange === 'BFO' ? ['SENSEX', 'BANKEX'] : ['NIFTY', 'BANKNIFTY', 'SBIN'],
  }))
  chain.getExpiries.mockReset()
  chain.getExpiries.mockResolvedValue({ status: 'success', expiries: ['28-OCT-26'] })
})

describe('OptionChain opened from a link', () => {
  it('opens on the underlying the link names', async () => {
    open('/optionchain?exchange=NFO&underlying=SBIN')

    await waitFor(() => expect(chain.getExpiries).toHaveBeenCalledWith('NFO', 'SBIN'))
    expect(underlying()).toHaveTextContent('SBIN')
    // The page reads the stored preference's expiries on its first pass, as it
    // always has, and drops that answer; the last read is the linked one.
    expect(chain.getExpiries).toHaveBeenLastCalledWith('NFO', 'SBIN')
  })

  it('opens on the exchange the link names', async () => {
    open('/optionchain?exchange=BFO&underlying=SENSEX')

    await waitFor(() => expect(chain.getExpiries).toHaveBeenCalledWith('BFO', 'SENSEX'))
    expect(chain.getUnderlyings).toHaveBeenCalledWith('BFO')
  })

  it("falls back to the exchange's default for an underlying it does not list", async () => {
    open('/optionchain?exchange=NFO&underlying=NOSUCH')

    await waitFor(() => expect(underlying()).toHaveTextContent('NIFTY'))
  })

  it('takes the link out of the address once read, so a refresh opens the page as usual', async () => {
    open('/optionchain?exchange=NFO&underlying=SBIN')

    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent(/^\/optionchain$/))
    await waitFor(() => expect(underlying()).toHaveTextContent('SBIN'))
  })

  it('spends the link once the exchange is changed', async () => {
    const user = userEvent.setup()
    open('/optionchain?exchange=NFO&underlying=SBIN')
    await waitFor(() => expect(underlying()).toHaveTextContent('SBIN'))

    await user.click(exchange())
    await user.click(await screen.findByRole('option', { name: 'BFO' }))
    await waitFor(() => expect(underlying()).toHaveTextContent('SENSEX'))

    // Back on the linked exchange: its default, not the link's underlying.
    await user.click(exchange())
    await user.click(await screen.findByRole('option', { name: 'NFO' }))
    await waitFor(() => expect(underlying()).toHaveTextContent('NIFTY'))
    expect(chain.getExpiries).toHaveBeenLastCalledWith('NFO', 'NIFTY')
  })

  it('keeps the default without a link', async () => {
    open('/optionchain')

    await waitFor(() => expect(chain.getExpiries).toHaveBeenCalledWith('NFO', 'NIFTY'))
    expect(underlying()).toHaveTextContent('NIFTY')
  })
})

// SUDARSHAN M11.1 (v0.25.0, the owner's ask of 15 Dec): on a phone the phone's chain opens instead.
describe('OptionChain on a phone-width screen', () => {
  function route(path: string) {
    return render(
      <MemoryRouter initialEntries={['/tools', path]} initialIndex={1}>
        <Routes>
          <Route path="/optionchain" element={<OptionChain />} />
          <Route path="/options/*" element={<p>the phone chain</p>} />
          <Route path="/options" element={<p>the phone chain</p>} />
        </Routes>
        <Where />
      </MemoryRouter>
    )
  }
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('opens the phone chain on the underlying the link names, in place of this page', async () => {
    fakeScreen('phone')
    route('/optionchain?exchange=NFO&underlying=SBIN')
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/options/NFO/SBIN'))
    expect(screen.getByText('the phone chain')).toBeInTheDocument()
    expect(chain.getUnderlyings).not.toHaveBeenCalled()
  })

  it('opens the chain last used from the bare address (Tools > Option Chain)', async () => {
    fakeScreen('phone')
    route('/optionchain')
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent(/^\/options$/))
  })

  // v0.25.0 phone review M4: on its side a phone is wider than 48rem, and the wide table opened
  // there with its 17 columns drawn over each other (800 x 360, 915 x 412).
  it('opens the phone chain on a phone held on its side, as upright', async () => {
    fakeScreen('sideways')
    route('/optionchain')
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent(/^\/options$/))
    expect(screen.getByText('the phone chain')).toBeInTheDocument()
  })

  it('keeps the wide table on a tablet, which has no hover but is not a phone', async () => {
    fakeScreen('tablet')
    route('/optionchain?exchange=NFO&underlying=SBIN')
    await waitFor(() => expect(underlying()).toHaveTextContent('SBIN'))
    expect(screen.queryByText('the phone chain')).toBeNull()
  })

  it('keeps the wide table when it was asked for on purpose, and for MCX', async () => {
    fakeScreen('phone')
    route('/optionchain?exchange=NFO&underlying=SBIN&wide=1')
    await waitFor(() => expect(underlying()).toHaveTextContent('SBIN'))
    // The link is spent and leaves the address; the word that keeps the table here stays.
    await waitFor(() =>
      expect(screen.getByTestId('where')).toHaveTextContent(/^\/optionchain\?wide=1$/)
    )
    expect(screen.queryByText('the phone chain')).toBeNull()
  })

  it('keeps the wide table for an exchange the phone chain has none for, a reload included', async () => {
    fakeScreen('phone')
    route('/optionchain?exchange=MCX&underlying=CRUDEOIL')
    await waitFor(() => expect(chain.getUnderlyings).toHaveBeenCalled())
    expect(screen.queryByText('the phone chain')).toBeNull()
    // The spent link leaves the word that keeps the table, so a reload is not sent away.
    await waitFor(() =>
      expect(screen.getByTestId('where')).toHaveTextContent(/^\/optionchain\?wide=1$/)
    )
  })

  // v0.25.0 phone review 2, L1: the phone chain's "MCX options: open the wide option chain" opened
  // the wide table on NFO NIFTY, and MCX had to be picked again on its 36 px exchange list.
  it('opens the wide table on the exchange a link names alone, on its default underlying', async () => {
    fakeScreen('phone')
    chain.getUnderlyings.mockImplementation(async (exchange: string) => ({
      status: 'success',
      underlyings: exchange === 'MCX' ? ['CRUDEOIL', 'GOLDM'] : ['NIFTY', 'BANKNIFTY'],
    }))
    route('/optionchain?exchange=MCX&wide=1')
    await waitFor(() => expect(exchange()).toHaveTextContent('MCX'))
    await waitFor(() => expect(chain.getExpiries).toHaveBeenLastCalledWith('MCX', 'GOLDM'))
    expect(chain.getUnderlyings).toHaveBeenCalledWith('MCX')
    expect(chain.getUnderlyings).not.toHaveBeenCalledWith('NFO')
    // Spent like any link, the word that keeps the table on a phone stays.
    await waitFor(() =>
      expect(screen.getByTestId('where')).toHaveTextContent(/^\/optionchain\?wide=1$/)
    )
    expect(screen.queryByText('the phone chain')).toBeNull()
  })

  it('keeps the wide table on a wide screen', async () => {
    fakeScreen('wide')
    route('/optionchain?exchange=NFO&underlying=SBIN')
    await waitFor(() => expect(underlying()).toHaveTextContent('SBIN'))
    expect(screen.queryByText('the phone chain')).toBeNull()
  })
})
