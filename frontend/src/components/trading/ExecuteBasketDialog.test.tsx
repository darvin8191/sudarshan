import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import axios, { AxiosError } from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { tradingApi } from '@/api/trading'
import type { StrategyLeg } from '@/lib/strategyMath'
import { useThemeStore } from '@/stores/themeStore'
import { forgetTurnForTests } from '@/sudarshan/books/namedMode'
import { axiosFailure } from '@/test/axiosAnswer'
import { showToast } from '@/utils/toast'
import { BASKET_NOT_CONFIRMED, ExecuteBasketDialog } from './ExecuteBasketDialog'

vi.mock('@/api/trading', async () => {
  const actual = await vi.importActual<typeof import('@/api/trading')>('@/api/trading')
  return {
    ...actual,
    tradingApi: {
      ...actual.tradingApi,
      placeBasketOrder: vi.fn(),
    },
  }
})

vi.mock('@/utils/toast', () => ({
  showToast: { error: vi.fn(), success: vi.fn(), warning: vi.fn() },
}))

const submitBasket = vi.mocked(tradingApi.placeBasketOrder)
const toast = vi.mocked(showToast)

function leg(overrides: Partial<StrategyLeg> = {}): StrategyLeg {
  return {
    id: 'leg-a',
    segment: 'OPTION',
    side: 'BUY',
    lots: 2,
    lotSize: 25,
    expiry: '28AUG26',
    strike: 25000,
    optionType: 'CE',
    price: 10.03,
    iv: 12,
    active: true,
    symbol: 'A',
    exchange: 'NFO',
    tickSize: 0.05,
    ...overrides,
  }
}

describe('ExecuteBasketDialog', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    submitBasket.mockReset()
    submitBasket.mockResolvedValue({ status: 'success', results: [] })
  })

  function executeOne(onOpenChange = vi.fn()) {
    render(
      <ExecuteBasketDialog
        open
        onOpenChange={onOpenChange}
        exchange="NFO"
        strategyName="One leg"
        apiKey="api-key"
        legs={[leg({ contractValid: true })]}
      />
    )
    fireEvent.click(screen.getByRole('button', { name: /Execute \(1\)/ }))
  }

  it("shows a refused basket in the server's own sentence, with nothing in front of it", async () => {
    // SUDARSHAN backlog 2d: it read "Basket order error: Request failed with status code 403".
    const sentence =
      'New orders are refused: the kill switch is on. Nothing in this basket was sent.'
    submitBasket.mockRejectedValue(
      await axiosFailure((adapter) => axios.post('/api/v1/basketorder', {}, { adapter }), 403, {
        status: 'error',
        message: sentence,
      })
    )
    executeOne()
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(sentence))
  })

  it('closes when the app was switched meanwhile: it was filled in for the other mode', async () => {
    // SUDARSHAN D22, v0.28.0
    const message = 'The app was switched to Live meanwhile. Nothing was sent.'
    const refusal = { status: 'error', message, mode_changed: true, platform_mode: 'live' }
    submitBasket.mockRejectedValue(
      await axiosFailure(
        (adapter) => axios.post('/api/v1/basketorder', {}, { adapter }),
        412,
        refusal
      )
    )
    const onOpenChange = vi.fn()
    executeOne(onOpenChange)
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false))
    expect(toast.error).toHaveBeenCalledWith(message)
  })

  it('sends nothing once the screen has turned under it, says so and closes', async () => {
    useThemeStore.getState().setAppMode('analyzer')
    const onOpenChange = vi.fn()
    render(
      <ExecuteBasketDialog
        open
        onOpenChange={onOpenChange}
        exchange="NFO"
        strategyName="One leg"
        apiKey="api-key"
        legs={[leg({ contractValid: true })]}
      />
    )
    act(() => useThemeStore.getState().setAppMode('live'))
    fireEvent.click(screen.getByRole('button', { name: /Execute \(1\)/ }))
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false))
    expect(submitBasket).not.toHaveBeenCalled()
    expect(toast.error).toHaveBeenCalledWith(
      'The app was switched to Live meanwhile. Nothing was sent.'
    )
    forgetTurnForTests()
  })

  it('never calls a leg failed whose answer was lost: it says how many went, and why', async () => {
    // It read "Basket partial: 0 ok, 1 failed".
    const message = 'Upstox did not answer in time, so this order may have been placed'
    submitBasket.mockResolvedValue({
      status: 'success',
      results: [{ symbol: 'A', status: 'error', message }],
    })
    executeOne()
    await waitFor(() => expect(toast.warning).toHaveBeenCalledTimes(1))
    expect(toast.warning).toHaveBeenCalledWith(
      `The order is not confirmed. ${message}. Look at Orders before you place any of them again.`
    )
    expect(toast.error).not.toHaveBeenCalled()
  })

  it("says a basket with no answer may have gone, never in the transport's words", async () => {
    submitBasket.mockRejectedValue(new AxiosError('timeout of 30000ms exceeded', 'ECONNABORTED'))
    executeOne()
    await waitFor(() => expect(toast.warning).toHaveBeenCalledWith(BASKET_NOT_CONFIRMED))
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('submits only validated open legs with their own lot and tick metadata', async () => {
    render(
      <ExecuteBasketDialog
        open
        onOpenChange={vi.fn()}
        exchange="NFO"
        strategyName="Canonical contracts"
        apiKey="api-key"
        legs={[
          leg({ contractValid: true }),
          leg({
            id: 'leg-b',
            symbol: 'B',
            side: 'SELL',
            lots: 1,
            lotSize: 25,
            price: 101.04,
            tickSize: 0.1,
            contractValid: true,
          }),
          leg({ id: 'closed', symbol: 'CLOSED_SYMBOL', exitPrice: 0, contractValid: true }),
          leg({ id: 'stale', symbol: 'STALE_SYMBOL' }),
        ]}
      />
    )

    expect(screen.queryByText('CLOSED_SYMBOL')).not.toBeInTheDocument()
    expect(screen.queryByText('STALE_SYMBOL')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Execute \(2\)/ }))

    await waitFor(() =>
      expect(submitBasket).toHaveBeenCalledWith('api-key', 'Canonical contracts', [
        {
          symbol: 'A',
          exchange: 'NFO',
          action: 'BUY',
          quantity: 50,
          pricetype: 'LIMIT',
          product: 'NRML',
          price: 10.05,
          trigger_price: 0,
        },
        {
          symbol: 'B',
          exchange: 'NFO',
          action: 'SELL',
          quantity: 25,
          pricetype: 'LIMIT',
          product: 'NRML',
          price: 101,
          trigger_price: 0,
        },
      ])
    )
  })

  it('disables execution when no executable leg remains', () => {
    render(
      <ExecuteBasketDialog
        open
        onOpenChange={vi.fn()}
        exchange="NFO"
        strategyName="No executable legs"
        apiKey="api-key"
        legs={[leg({ symbol: 'CLOSED_SYMBOL', exitPrice: 0, contractValid: true })]}
      />
    )

    expect(screen.queryByText('CLOSED_SYMBOL')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Execute \(0\)/ })).toBeDisabled()
  })

  it('excludes legs whose lots or lot size cannot produce an integer broker quantity', () => {
    render(
      <ExecuteBasketDialog
        open
        onOpenChange={vi.fn()}
        exchange="NFO"
        strategyName="Invalid quantities"
        apiKey="api-key"
        legs={[
          leg({ id: 'zero-lots', contractValid: true, symbol: 'ZERO_LOTS', lots: 0 }),
          leg({
            id: 'fractional-lots',
            contractValid: true,
            symbol: 'FRACTIONAL_LOTS',
            lots: 1.5,
          }),
          leg({
            id: 'zero-lot-size',
            contractValid: true,
            symbol: 'ZERO_LOT_SIZE',
            lotSize: 0,
          }),
          leg({
            id: 'fractional-lot-size',
            contractValid: true,
            symbol: 'FRACTIONAL_LOT_SIZE',
            lotSize: 12.5,
          }),
        ]}
      />
    )

    for (const symbol of ['ZERO_LOTS', 'FRACTIONAL_LOTS', 'ZERO_LOT_SIZE', 'FRACTIONAL_LOT_SIZE']) {
      expect(screen.queryByText(symbol)).not.toBeInTheDocument()
    }
    expect(screen.getByRole('button', { name: /Execute \(0\)/ })).toBeDisabled()
    expect(submitBasket).not.toHaveBeenCalled()
  })

  it('SB-18 uses contrast-safe colors for every order and instrument badge state', () => {
    render(
      <ExecuteBasketDialog
        open
        onOpenChange={vi.fn()}
        exchange="NFO"
        strategyName="Badge contrast"
        apiKey="api-key"
        legs={[
          leg({ contractValid: true, symbol: 'BUY_CALL' }),
          leg({
            id: 'sell-put',
            contractValid: true,
            symbol: 'SELL_PUT',
            side: 'SELL',
            optionType: 'PE',
          }),
          leg({
            id: 'future',
            contractValid: true,
            symbol: 'NIFTY28AUG26FUT',
            segment: 'FUTURE',
            strike: undefined,
            optionType: undefined,
          }),
        ]}
      />
    )

    // The chips take their colours from the theme tokens, whose pairs are
    // chosen for contrast in every look: sides are solid buy and sell fills under
    // on-fill text, and the instrument codes are neutral tags.
    expect(screen.getAllByText('B')[0]).toHaveClass('bg-buy', 'text-on-fill')
    expect(screen.getByText('S')).toHaveClass('bg-sell', 'text-on-fill')
    expect(screen.getByText('CE')).toHaveClass('bg-raised', 'text-text-2')
    expect(screen.getByText('PE')).toHaveClass('bg-raised', 'text-text-2')
    expect(screen.getByText('FUT')).toHaveClass('bg-raised', 'text-text-2')
  })

  it('preserves row and global choices when live metadata refreshes the same contracts', async () => {
    const props = {
      open: true,
      onOpenChange: vi.fn(),
      exchange: 'NFO',
      strategyName: 'Preserve choices',
      apiKey: 'api-key',
    }
    const initialLegs = [
      leg({ contractValid: true }),
      leg({ id: 'leg-b', symbol: 'B', contractValid: true }),
    ]
    const view = render(<ExecuteBasketDialog {...props} legs={initialLegs} />)

    fireEvent.change(screen.getAllByDisplayValue('2')[0], { target: { value: '3' } })
    fireEvent.change(screen.getAllByDisplayValue('10.05')[0], { target: { value: '12.34' } })
    fireEvent.click(screen.getByRole('button', { name: 'MIS' }))
    fireEvent.click(screen.getByRole('button', { name: 'MKT' }))
    fireEvent.click(screen.getAllByRole('checkbox')[1])

    view.rerender(
      <ExecuteBasketDialog
        {...props}
        legs={initialLegs.map((item) => ({ ...item, marketPrice: 99.5 }))}
      />
    )

    expect(screen.getByDisplayValue('3')).toBeInTheDocument()
    expect(screen.getByDisplayValue('12.34')).toBeInTheDocument()
    expect(screen.getAllByRole('checkbox')[1]).not.toBeChecked()
    expect(screen.getByRole('button', { name: /Execute \(1\)/ })).toBeEnabled()

    fireEvent.click(screen.getByRole('button', { name: /Execute \(1\)/ }))
    await waitFor(() =>
      expect(submitBasket).toHaveBeenCalledWith('api-key', 'Preserve choices', [
        expect.objectContaining({
          symbol: 'A',
          quantity: 75,
          pricetype: 'MARKET',
          product: 'MIS',
          price: 0,
        }),
      ])
    )
  })

  it('rounds decimal and scientific tick prices half-up without binary drift', async () => {
    render(
      <ExecuteBasketDialog
        open
        onOpenChange={vi.fn()}
        exchange="NFO"
        strategyName="Precise ticks"
        apiKey="api-key"
        legs={[
          leg({ contractValid: true, symbol: 'LARGE_TICK', price: 101.3, tickSize: 2.5 }),
          leg({
            id: 'decimal-half',
            contractValid: true,
            symbol: 'DECIMAL_HALF',
            price: 0.15,
            tickSize: 0.1,
          }),
          leg({
            id: 'cent-half',
            contractValid: true,
            symbol: 'CENT_HALF',
            price: 1.005,
            tickSize: 0.01,
          }),
          leg({
            id: 'small-tick',
            contractValid: true,
            symbol: 'SMALL_TICK',
            price: 1.5e-7,
            tickSize: 1e-7,
          }),
        ]}
      />
    )

    fireEvent.click(screen.getByRole('button', { name: /Execute \(4\)/ }))

    await waitFor(() =>
      expect(submitBasket).toHaveBeenCalledWith(
        'api-key',
        'Precise ticks',
        expect.arrayContaining([
          expect.objectContaining({ symbol: 'LARGE_TICK', price: 102.5 }),
          expect.objectContaining({ symbol: 'DECIMAL_HALF', price: 0.2 }),
          expect.objectContaining({ symbol: 'CENT_HALF', price: 1.01 }),
          expect.objectContaining({ symbol: 'SMALL_TICK', price: 2e-7 }),
        ])
      )
    )
  })

  it('does not submit a nonpositive price after tick normalization', () => {
    render(
      <ExecuteBasketDialog
        open
        onOpenChange={vi.fn()}
        exchange="NFO"
        strategyName="Invalid price"
        apiKey="api-key"
        legs={[leg({ contractValid: true, price: -1, tickSize: 0.1 })]}
      />
    )

    fireEvent.click(screen.getByRole('button', { name: /Execute \(1\)/ }))

    expect(submitBasket).not.toHaveBeenCalled()
  })

  it('says in words that nothing was sent when a typed limit price rounds to no price', () => {
    // SUDARSHAN v0.25.0: it read "NIFTY29DEC2625000CE: LIMIT needs a valid price".
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-12-21T10:00:00+05:30'))
    try {
      render(
        <ExecuteBasketDialog
          open
          onOpenChange={vi.fn()}
          exchange="NFO"
          strategyName="Below a tick"
          apiKey="api-key"
          legs={[leg({ contractValid: true, symbol: 'NIFTY29DEC2625000CE' })]}
        />
      )
      // Typed and sent before the box let go of it: 0.01 is below half a 0.05 tick.
      fireEvent.change(
        screen.getByRole('spinbutton', { name: 'Limit price for NIFTY29DEC2625000CE' }),
        {
          target: { value: '0.01' },
        }
      )
      fireEvent.click(screen.getByRole('button', { name: /Execute \(1\)/ }))

      expect(toast.error).toHaveBeenCalledWith(
        'Nothing was sent: enter a limit price for NIFTY 25,000 CE · 29 Dec, or choose MKT.'
      )
      expect(submitBasket).not.toHaveBeenCalled()
    } finally {
      vi.useRealTimers()
    }
  })

  it('blocks an overflowed tick price instead of submitting its off-tick source value', () => {
    render(
      <ExecuteBasketDialog
        open
        onOpenChange={vi.fn()}
        exchange="NFO"
        strategyName="Overflow price"
        apiKey="api-key"
        legs={[leg({ contractValid: true, price: 1.7e308, tickSize: 1e308 })]}
      />
    )

    // SUDARSHAN v0.26.0: it read "A: price is outside the supported tick range".
    expect(screen.getByRole('alert')).toHaveTextContent(
      'This leg has no limit price it can be sent with. Enter one above 0, or choose MKT.'
    )
    const execute = screen.getByRole('button', { name: /Execute \(1\)/ })
    expect(execute).toBeDisabled()
    fireEvent.click(execute)
    expect(submitBasket).not.toHaveBeenCalled()
  })

  // SUDARSHAN v0.26.0: a leg with no price yet said its price was wrong even in a market basket.
  it('asks for a limit price only while the basket needs one', () => {
    render(
      <ExecuteBasketDialog
        open
        onOpenChange={vi.fn()}
        exchange="NFO"
        strategyName="Unpriced leg"
        apiKey="api-key"
        legs={[leg({ contractValid: true, price: 0 })]}
      />
    )
    const price = screen.getByRole('spinbutton', { name: /^Limit price for/ })
    expect(screen.getByRole('alert')).toHaveTextContent('Enter one above 0, or choose MKT.')
    expect(price).toHaveAttribute('aria-invalid', 'true')

    fireEvent.click(screen.getByRole('button', { name: 'MKT' }))
    expect(screen.queryByRole('alert')).toBeNull()
    expect(price).toHaveAttribute('aria-invalid', 'false')
    expect(screen.getByRole('button', { name: /Execute \(1\)/ })).toBeEnabled()
  })
})
