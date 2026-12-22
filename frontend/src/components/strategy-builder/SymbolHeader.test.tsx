import { act, fireEvent, render, screen } from '@testing-library/react'
import { beforeAll, describe, expect, it, vi } from 'vitest'
import { SymbolHeader } from './SymbolHeader'

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn()
})

describe('SymbolHeader selectors', () => {
  it('SB-17 reflows the selector group instead of clipping it on narrow screens', () => {
    render(
      <SymbolHeader
        exchanges={[{ value: 'NFO', label: 'NFO' }]}
        selectedExchange="NFO"
        onExchangeChange={vi.fn()}
        underlyings={['NIFTY']}
        selectedUnderlying="NIFTY"
        onUnderlyingChange={vi.fn()}
        underlyingOpen={false}
        onUnderlyingOpenChange={vi.fn()}
        expiries={['13AUG26']}
        selectedExpiry="13AUG26"
        onExpiryChange={vi.fn()}
        spotPrice={24_600}
        futuresPrice={24_620}
        lotSize={75}
        atmIv={12.5}
        daysToExpiry={2}
        onRefresh={vi.fn()}
        isRefreshing={false}
        connectionStatus="stale"
      />
    )

    const header = screen.getByTestId('symbol-header')
    const selectors = screen.getByTestId('symbol-selectors')
    expect(header).not.toHaveClass('overflow-hidden')
    // The three selectors share one phone row whose columns are fractions of
    // the width, so each shrinks rather than clips; from md they take their own
    // widths. Panels have no radius, and the metrics band does not clip its
    // cells.
    expect(selectors).toHaveClass('grid', 'w-full', 'min-w-0', 'md:w-auto')
    expect(selectors.className).toMatch(/(^| )grid-cols-\[\d+fr_\d+fr_\d+fr\]/)
    expect(selectors).not.toHaveClass('overflow-hidden')
    for (const trigger of [
      screen.getByRole('combobox', { name: /exchange/i }),
      screen.getByRole('combobox', { name: /option expiry/i }),
    ]) {
      expect(trigger).toHaveClass('w-full', 'min-w-0')
    }
    expect(screen.getByTestId('symbol-metrics')).toHaveClass('min-w-0')
    expect(screen.getByTestId('symbol-metrics')).not.toHaveClass('overflow-hidden')
    for (const name of ['Derivative exchange', 'Underlying', 'Option expiry']) {
      expect(screen.getByRole('combobox', { name })).toHaveClass('w-full', 'min-w-0')
    }
  })

  it('exposes the strategy identity controls by their trading meaning', async () => {
    const onExpiryChange = vi.fn()

    render(
      <SymbolHeader
        exchanges={[
          { value: 'NFO', label: 'NFO' },
          { value: 'BFO', label: 'BFO' },
        ]}
        selectedExchange="NFO"
        onExchangeChange={vi.fn()}
        underlyings={['NIFTY', 'BANKNIFTY']}
        selectedUnderlying="NIFTY"
        onUnderlyingChange={vi.fn()}
        underlyingOpen={false}
        onUnderlyingOpenChange={vi.fn()}
        expiries={['13AUG26', '18AUG26']}
        selectedExpiry="13AUG26"
        onExpiryChange={onExpiryChange}
        spotPrice={24_600}
        futuresPrice={24_620}
        lotSize={75}
        atmIv={12.5}
        daysToExpiry={2}
        onRefresh={vi.fn()}
        isRefreshing={false}
        connectionStatus="stale"
      />
    )

    expect(screen.getByRole('combobox', { name: 'Derivative exchange' })).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Underlying' })).toHaveTextContent('NIFTY')

    fireEvent.keyDown(screen.getByRole('combobox', { name: 'Option expiry' }), {
      key: 'ArrowDown',
    })
    fireEvent.click(await screen.findByRole('option', { name: '18AUG26' }))

    expect(onExpiryChange).toHaveBeenCalledWith('18AUG26')
  })

  it('renders every live connection transition explicitly', () => {
    const props = {
      exchanges: [{ value: 'NFO', label: 'NFO' }],
      selectedExchange: 'NFO',
      onExchangeChange: vi.fn(),
      underlyings: ['NIFTY'],
      selectedUnderlying: 'NIFTY',
      onUnderlyingChange: vi.fn(),
      underlyingOpen: false,
      onUnderlyingOpenChange: vi.fn(),
      expiries: ['13AUG26'],
      selectedExpiry: '13AUG26',
      onExpiryChange: vi.fn(),
      spotPrice: 24_600,
      futuresPrice: 24_620,
      lotSize: 75,
      atmIv: 12.5,
      daysToExpiry: 2,
      onRefresh: vi.fn(),
      isRefreshing: false,
    }

    const { rerender } = render(<SymbolHeader {...props} connectionStatus="idle" />)
    expect(screen.getByText('Idle')).toBeInTheDocument()

    rerender(<SymbolHeader {...props} connectionStatus="refreshing" isRefreshing />)
    expect(screen.getByText('Loading')).toBeInTheDocument() // a first read, not a reconnect
    expect(screen.queryByText('Reconnecting')).toBeNull()

    rerender(<SymbolHeader {...props} connectionStatus="stale" />)
    expect(screen.getByText('Delayed')).toBeInTheDocument()

    vi.useFakeTimers()
    try {
      vi.setSystemTime(Date.UTC(2026, 10, 9, 5, 0, 0))
      const at = new Date(Date.UTC(2026, 10, 9, 4, 59, 48))
      rerender(<SymbolHeader {...props} connectionStatus="stale" figuresAt={at} />)
      expect(screen.getByText('Delayed')).toBeInTheDocument()
      expect(screen.getByText('· updated 12s ago')).toBeInTheDocument() // with the figures' age
      act(() => vi.advanceTimersByTime(3_000))
      expect(screen.getByText('· updated 15s ago')).toBeInTheDocument()
      // on a phone held upright too: the line is never hidden by the screen's width
      expect(screen.getByText('Delayed').parentElement).not.toHaveClass('hidden')
    } finally {
      vi.useRealTimers()
    }

    rerender(<SymbolHeader {...props} connectionStatus="live" />)
    expect(screen.getByText('Real-time')).toBeInTheDocument()
    expect(screen.queryByText('Live')).toBeNull()
  })

  it('writes spot, futures, basis and lot size with Indian grouping', () => {
    render(
      <SymbolHeader
        exchanges={[{ value: 'BFO', label: 'BFO' }]}
        selectedExchange="BFO"
        onExchangeChange={vi.fn()}
        underlyings={['SENSEX']}
        selectedUnderlying="SENSEX"
        onUnderlyingChange={vi.fn()}
        underlyingOpen={false}
        onUnderlyingOpenChange={vi.fn()}
        expiries={['13AUG26']}
        selectedExpiry="13AUG26"
        onExpiryChange={vi.fn()}
        spotPrice={81_234.5}
        futuresPrice={82_520}
        lotSize={1250}
        atmIv={12.5}
        daysToExpiry={2}
        onRefresh={vi.fn()}
        isRefreshing={false}
        connectionStatus="live"
      />
    )
    const metrics = screen.getByTestId('symbol-metrics')
    expect(metrics).toHaveTextContent('81,234.50')
    expect(metrics).toHaveTextContent('82,520.00')
    expect(metrics).toHaveTextContent('+1,285.50')
    expect(metrics).toHaveTextContent('1,250')
  })
})
