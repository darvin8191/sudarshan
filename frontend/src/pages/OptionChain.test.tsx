import { act } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useAuthStore } from '@/stores/authStore'
import { render, screen } from '@/test/test-utils'
import type { OptionChainResponse, OptionData, OptionStrike } from '@/types/option-chain'
import OptionChain from './OptionChain'

/**
 * The PCR card of the option chain page, worked from the chain it is served.
 * Calls 12,00,000 + 30,00,000 = 42,00,000 and puts 24,00,000 + 15,00,000 =
 * 39,00,000 give 0.9286, written 0.93.
 */

const useOptionChainLive = vi.fn()

vi.mock('@/hooks/useOptionChainLive', () => ({
  useOptionChainLive: (...a: unknown[]) => useOptionChainLive(...a),
}))
vi.mock('@/hooks/useSupportedExchanges', () => {
  const exchanges = [{ value: 'NFO', label: 'NFO' }]
  const value = {
    toolsFnoExchanges: exchanges,
    defaultToolsFnoExchange: 'NFO',
    defaultUnderlyings: { NFO: ['NIFTY'] },
  }
  return { useSupportedExchanges: () => value }
})
vi.mock('@/api/oi-profile', () => ({
  oiProfileApi: {
    getUnderlyings: vi.fn().mockResolvedValue({ status: 'success', underlyings: ['NIFTY'] }),
    getExpiries: vi.fn().mockResolvedValue({ status: 'success', expiries: ['29-DEC-26'] }),
  },
}))
vi.mock('@/components/trading', () => ({ PlaceOrderDialog: () => null }))
// SUDARSHAN v0.31.2: the day's history, where a previous close the quote lacks is read from.
const previousClose = vi.fn()
vi.mock('@/lib/trading/previousClose', async (importOriginal) => {
  const real = await importOriginal<typeof import('@/lib/trading/previousClose')>()
  return { ...real, previousClose: (...args: unknown[]) => previousClose(...args) }
})
vi.mock('@/utils/toast', () => ({
  showToast: { error: vi.fn(), success: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))

function leg(symbol: string, oi: number): OptionData {
  return {
    symbol,
    label: '',
    ltp: 100,
    bid: 99.95,
    ask: 100.05,
    bid_qty: 75,
    ask_qty: 75,
    open: 100,
    high: 100,
    low: 100,
    prev_close: 100,
    volume: 1_000,
    oi,
    lotsize: 75,
    tick_size: 0.05,
  }
}

function strike(at: number, callOi: number, putOi: number): OptionStrike {
  return {
    strike: at,
    ce: leg(`NIFTY29DEC26${at}CE`, callOi),
    pe: leg(`NIFTY29DEC26${at}PE`, putOi),
  }
}

function served(chain: OptionStrike[]): OptionChainResponse {
  return {
    status: 'success',
    underlying: 'NIFTY',
    underlying_symbol: 'NIFTY',
    underlying_exchange: 'NSE_INDEX',
    underlying_ltp: 25752.8,
    underlying_prev_close: 25700,
    expiry_date: '29DEC26',
    atm_strike: 25750,
    chain,
  }
}

function serve(chain: OptionStrike[], over: Partial<OptionChainResponse> = {}): void {
  useOptionChainLive.mockReturnValue({
    data: { ...served(chain), ...over },
    isLoading: false,
    isConnected: true,
    isStreaming: false,
    isPaused: false,
    error: null,
    lastUpdate: new Date(),
    streamingSymbols: 0,
    // SUDARSHAN: which way each price last moved, and how fresh they are.
    tickDirections: new Map(),
    feed: { lastTickAt: null, lastUpdateAt: Date.now(), due: 0, connected: true },
    countsFromTicks: false,
    refetch: vi.fn(),
  })
}

beforeEach(() => {
  useOptionChainLive.mockReset()
  previousClose.mockReset()
})

describe('Option chain PCR', () => {
  it('is put OI over call OI', () => {
    serve([strike(25700, 1_200_000, 2_400_000), strike(25750, 3_000_000, 1_500_000)])

    render(<OptionChain />)

    expect(screen.getByText('PCR: 0.93')).toBeInTheDocument()
  })

  it('reads as a dash with no call OI, not as a ratio of 0', () => {
    serve([strike(25700, 0, 2_400_000), strike(25750, 0, 1_500_000)])

    render(<OptionChain />)

    expect(screen.getByText('PCR: -')).toBeInTheDocument()
    expect(screen.queryByText('PCR: 0.00')).not.toBeInTheDocument()
  })
})

// SUDARSHAN v0.31.2: Upstox sends no previous close with an index's quote, and the caption under
// NIFTY's spot read "Prev Close: 0.00", a figure that was never the market's.
describe("the previous close under the spot's price", () => {
  beforeEach(() => {
    useAuthStore.setState({ apiKey: 'test-api-key' })
    return () => useAuthStore.setState({ apiKey: null })
  })

  it('is the quote’s own when it carries one', () => {
    serve([strike(25700, 1_200_000, 2_400_000)])
    render(<OptionChain />)
    expect(screen.getByText('Prev Close: 25700.00')).toBeInTheDocument()
    expect(previousClose).not.toHaveBeenCalled()
  })

  it('is read from the day’s history when the quote carries none, and is never 0.00', async () => {
    let settle: (value: number | null) => void = () => {}
    previousClose.mockReturnValue(
      new Promise<number | null>((resolve) => {
        settle = resolve
      })
    )
    serve([strike(25700, 1_200_000, 2_400_000)], { underlying_prev_close: 0 })
    render(<OptionChain />)
    expect(screen.getByText('Prev Close: --')).toBeInTheDocument()
    expect(screen.queryByText('Prev Close: 0.00')).not.toBeInTheDocument()
    expect(previousClose.mock.calls).toEqual([['test-api-key', 'NIFTY', 'NSE_INDEX', false]])
    await act(async () => settle(25_863.5))
    expect(screen.getByText('Prev Close: 25863.50')).toBeInTheDocument()
  })

  it('stays the missing mark when the history cannot say it', async () => {
    previousClose.mockResolvedValue(null)
    serve([strike(25700, 1_200_000, 2_400_000)], { underlying_prev_close: 0 })
    render(<OptionChain />)
    await act(async () => {})
    expect(previousClose).toHaveBeenCalledTimes(1)
    expect(screen.getByText('Prev Close: --')).toBeInTheDocument()
    expect(screen.queryByText('Prev Close: 0.00')).not.toBeInTheDocument()
  })
})
